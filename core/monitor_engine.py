"""Runs monitoring cycles: concurrent checks, confirmed statuses, state."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from datetime import datetime

from checkers import run_check
from checkers.common import CheckResult
from core.status_manager import Status, StatusTracker

log = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


@dataclass
class SystemState:
    system_id: str
    status: Status = Status.UNKNOWN          # confirmed status shown to users
    raw_status: Status | None = None         # result of the latest check
    check_type: str = ""
    response_ms: int | None = None
    http_code: int | None = None
    error_message: str = ""
    last_checked: str = ""


@dataclass
class CycleSummary:
    started_at: str = ""
    finished_at: str = ""
    checked: int = 0
    completed: bool = True
    transitions: list = field(default_factory=list)  # (system_id, previous, new)
    results: list = field(default_factory=list)      # one history row per check


class MonitorEngine:
    def __init__(self, check_fn=None, max_workers: int = 20):
        self._check_fn = check_fn or run_check
        self._max_workers = max_workers
        self._tracker = StatusTracker()
        self._states: dict[str, SystemState] = {}
        self._last_run: dict[str, float] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()

    # ---- control ----
    def stop(self):
        self._stop.set()

    def resume(self):
        self._stop.clear()

    def reset_system(self, system_id: str):
        with self._lock:
            self._last_run.pop(system_id, None)
            self._tracker.forget(system_id)
            self._states.pop(system_id, None)

    def snapshot(self) -> dict[str, SystemState]:
        with self._lock:
            return {k: replace(v) for k, v in self._states.items()}

    # ---- single checks ----
    def test_connection(self, system: dict, warn_ms=None) -> CheckResult:
        """Run one check without touching monitoring state."""
        return self._safe_check(system, warn_ms)

    def _safe_check(self, system: dict, warn_ms) -> CheckResult:
        try:
            return self._check_fn(system, warn_ms)
        except Exception as e:   # one bad check must never break a cycle
            log.exception("Check crashed for %s", system.get("system_id"))
            return CheckResult(Status.UNKNOWN, str(system.get("check_type") or ""),
                               error_message=f"Check error: {e}"[:300])

    # ---- cycle ----
    def _is_due(self, system: dict) -> bool:
        last = self._last_run.get(system["system_id"])
        if last is None:
            return True
        interval = system.get("check_interval") or 30
        return time.monotonic() - last >= interval - 1.0

    def run_cycle(self, systems: list[dict], config: dict | None = None,
                  on_update=None, force: bool = False) -> CycleSummary:
        config = config or {}
        warn_ms = config.get("response_time_warning_ms") or None
        confirm = config.get("failure_confirmation_count") or 2
        summary = CycleSummary(started_at=_now_iso())

        def publish(state):
            if on_update:
                try:
                    on_update(replace(state))
                except Exception:
                    log.exception("on_update callback failed")

        ids = {s["system_id"] for s in systems}
        due: list[dict] = []
        with self._lock:
            for gone in set(self._states) - ids:
                self._states.pop(gone, None)
                self._last_run.pop(gone, None)
                self._tracker.forget(gone)
            for s in systems:
                sid = s["system_id"]
                state = self._states.setdefault(sid, SystemState(sid))
                if not s.get("is_enabled"):
                    if state.status != Status.DISABLED:
                        state.status = Status.DISABLED
                        state.error_message = ""
                        self._tracker.forget(sid)
                        self._last_run.pop(sid, None)
                        publish(state)
                    continue
                if state.status == Status.DISABLED:   # just re-enabled
                    state.status = Status.UNKNOWN
                state.check_type = str(s.get("check_type") or "")
                if force or self._is_due(s):
                    due.append(s)

        executor = ThreadPoolExecutor(max_workers=self._max_workers,
                                      thread_name_prefix="check")
        futures = {}
        try:
            for s in due:
                if self._stop.is_set():
                    break
                with self._lock:
                    self._last_run[s["system_id"]] = time.monotonic()
                    st = self._states[s["system_id"]]
                    if st.status == Status.UNKNOWN:   # first check: show CHECKING
                        st.status = Status.CHECKING
                        publish(st)
                futures[executor.submit(self._safe_check, s, warn_ms)] = s

            for fut in as_completed(futures):
                s = futures[fut]
                if fut.cancelled():
                    continue
                self._apply(s, fut.result(), confirm, summary, publish)
                if self._stop.is_set():
                    break
        finally:
            executor.shutdown(wait=True, cancel_futures=True)

        with self._lock:   # a CHECKING state left by an aborted cycle -> UNKNOWN
            for st in self._states.values():
                if st.status == Status.CHECKING:
                    st.status = Status.UNKNOWN
        summary.completed = not self._stop.is_set()
        summary.finished_at = _now_iso()
        return summary

    def _apply(self, system, result, confirm, summary, publish):
        sid = system["system_id"]
        with self._lock:
            transition = self._tracker.update(sid, result.status, confirm)
            state = self._states.setdefault(sid, SystemState(sid))
            state.status = self._tracker.current(sid)
            state.raw_status = result.status
            state.check_type = result.check_type or state.check_type
            state.response_ms = result.response_ms
            state.http_code = result.http_code
            state.last_checked = _now_iso()
            msg = result.error_message
            n = self._tracker.failures(sid)
            if result.status in (Status.OFFLINE, Status.UNREACHABLE) and transition is None \
                    and state.status != result.status:
                msg = f"{msg} (failure {n}/{confirm}, awaiting confirmation)"
            state.error_message = msg
            summary.checked += 1
            summary.results.append({
                "system_id": sid, "checked_at": state.last_checked,
                "status": result.status.value, "response_ms": result.response_ms,
                "http_code": result.http_code,
                "error_message": result.error_message,
                "check_type": state.check_type})
            if transition:
                summary.transitions.append((sid, transition.previous, transition.new))
        publish(state)
