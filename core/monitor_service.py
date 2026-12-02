"""Qt bridge: runs the scheduler/engine off the UI thread and reports via signals.

Signals are emitted from worker threads; Qt queues them to receivers living in
the UI thread, so pages can update widgets directly in their slots.
"""
import logging
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from core.history_recorder import HistoryRecorder
from core.monitor_engine import MonitorEngine
from core.scheduler import Scheduler
from database.errors import DatabaseError

log = logging.getLogger(__name__)

EMIT_INTERVAL = 0.25   # throttle for per-result UI updates (seconds)


class MonitorService(QObject):
    states_changed = Signal(object)    # dict[system_id, SystemState]
    cycle_started = Signal()
    cycle_finished = Signal(object)    # CycleSummary (only for completed cycles)
    test_finished = Signal(str, object)  # system_id, CheckResult
    backup_created = Signal(object)    # BackupInfo of an automatic backup
    events_created = Signal(object)    # list of the new event dicts (for notifications)
    events_changed = Signal()          # new outage/recovery events were saved
    error = Signal(str)

    def __init__(self, context, engine: MonitorEngine | None = None,
                 interval_fn=None, recorder: HistoryRecorder | None = None,
                 parent=None):
        super().__init__(parent)
        self.ctx = context
        self.engine = engine or MonitorEngine()
        self.scheduler = Scheduler(self._run_cycle, interval_fn or self._interval)
        self.recorder = recorder or HistoryRecorder(context.history)
        self.last_success: datetime | None = None
        self._pending_transitions: list = []
        self._last_prune: float | None = None
        self._last_backup_check: float | None = None
        self._first_cycle = True
        self._last_emit = 0.0
        self._threads: list[threading.Thread] = []

    # ---- lifecycle ----
    def start(self):
        self.engine.resume()
        self._first_cycle = True
        self.scheduler.start()

    def stop(self):
        """Stop scheduling, abort the running cycle and wait for the workers."""
        self.engine.stop()
        self.scheduler.stop()
        for t in self._threads:
            t.join(timeout=5)
        self._threads = [t for t in self._threads if t.is_alive()]
        # Nothing buffered may be lost on shutdown.
        self._flush_events()
        self.recorder.flush(force=True)

    def trigger_now(self) -> bool:
        return self.scheduler.trigger_now()

    @property
    def next_run_at(self) -> datetime | None:
        return self.scheduler.next_run_at

    def snapshot(self) -> dict:
        return self.engine.snapshot()

    def reset_system(self, system_id: str):
        """Forget a system's history so its next cycle re-checks it from scratch."""
        self.engine.reset_system(system_id)

    # ---- manual single check (does not change monitoring state) ----
    def test_connection(self, system: dict):
        warn = self._safe_setting("response_time_warning_ms")

        def work():
            result = self.engine.test_connection(system, warn or None)
            self.test_finished.emit(str(system.get("system_id", "")), result)
        t = threading.Thread(target=work, name="test-connection", daemon=True)
        self._threads.append(t)
        t.start()

    # ---- internals ----
    def _safe_setting(self, key, default=None):
        try:
            return self.ctx.settings.get(key)
        except DatabaseError:
            return default

    def _interval(self) -> float:
        return self._safe_setting("monitoring_interval_seconds", 30)

    def _on_update(self, _state):
        now = time.monotonic()
        if now - self._last_emit >= EMIT_INTERVAL:
            self._last_emit = now
            self.states_changed.emit(self.engine.snapshot())

    def _run_cycle(self):
        try:
            systems = self.ctx.systems.list()
            config = self.ctx.settings.monitoring_config()
        except DatabaseError as e:
            log.warning("Cycle skipped, database unavailable: %s", e)
            self.error.emit(str(e))
            return
        self.recorder.min_interval = config["history_record_interval_seconds"]
        self._maybe_prune(config["history_retention_days"])
        self.cycle_started.emit()
        force, self._first_cycle = self._first_cycle, False
        summary = self.engine.run_cycle(systems, config, on_update=self._on_update,
                                        force=force)
        self.states_changed.emit(self.engine.snapshot())
        self._persist(summary, {s["system_id"]: s["system_name"] for s in systems})
        self._maybe_backup(config)
        if summary.completed:
            self.last_success = datetime.now()
            self.cycle_finished.emit(summary)

    # ---- persistence of results and events ----
    def _persist(self, summary, names: dict):
        for row in summary.results:
            self.recorder.offer(row)
        for sid, prev, new in summary.transitions:
            self._pending_transitions.append((sid, names.get(sid, sid), prev, new))
        self._flush_events()
        self.recorder.flush()

    def _flush_events(self):
        if not self._pending_transitions:
            return
        try:
            created = self.ctx.events.record_transitions(self._pending_transitions)
        except DatabaseError as e:
            log.warning("Events not saved, will retry: %s", e)
            del self._pending_transitions[:-1000]
            return
        self._pending_transitions.clear()
        if created:
            self.events_changed.emit()
            self.events_created.emit(list(created))

    def _maybe_prune(self, retention_days: int):
        now = time.monotonic()
        if self._last_prune is not None and now - self._last_prune < 86400:
            return
        try:
            removed = self.ctx.history.prune(retention_days)
        except DatabaseError as e:
            log.warning("History pruning skipped: %s", e)
            return
        self._last_prune = now
        if removed:
            log.info("Retention: removed %d history rows older than %d days",
                     removed, retention_days)

    def _maybe_backup(self, config: dict):
        """Automatic backup when due (checked at most every 10 minutes)."""
        if not config.get("auto_backup_enabled"):
            return
        now = time.monotonic()
        if self._last_backup_check is not None and now - self._last_backup_check < 600:
            return
        self._last_backup_check = now
        try:
            if self.ctx.backups.is_due(config["backup_interval_hours"]):
                info = self.ctx.backups.backup_now("auto")
                self.ctx.backups.prune_auto(config["backup_keep_count"])
                self.backup_created.emit(info)
        except DatabaseError as e:
            log.warning("Automatic backup failed: %s", e)
