"""Centralized scheduler: one background thread, one cycle at a time."""
import logging
import threading
import time
from datetime import datetime, timedelta

log = logging.getLogger(__name__)


class Scheduler:
    """Runs `cycle_fn` every `interval_fn()` seconds (start to start).

    Cycles run serially on a single thread, so they can never overlap. If a
    cycle takes longer than the interval the next one starts as soon as it
    ends. `interval_fn` is read before every cycle so setting changes apply
    without a restart.
    """

    def __init__(self, cycle_fn, interval_fn, run_immediately: bool = True):
        self._cycle_fn = cycle_fn
        self._interval_fn = interval_fn
        self._run_immediately = run_immediately
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._running = threading.Event()
        self._thread: threading.Thread | None = None
        self.next_run_at: datetime | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._loop, name="monitor-scheduler",
                                        daemon=True)
        self._thread.start()

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def cycle_in_progress(self) -> bool:
        return self._running.is_set()

    def trigger_now(self) -> bool:
        """Request an immediate cycle. Refused (False) while one is running."""
        if self._running.is_set() or not self.is_alive():
            return False
        self._wake.set()
        return True

    def stop(self, timeout: float = 15.0):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)

    def _interval(self) -> float:
        try:
            return max(0.01, float(self._interval_fn()))
        except Exception:
            log.exception("interval_fn failed; using 30 s")
            return 30.0

    def _loop(self):
        first = self._run_immediately
        deadline = time.monotonic()
        while not self._stop.is_set():
            if not first:
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    self._wake.wait(remaining)
                if self._stop.is_set():
                    break
            first = False
            self._wake.clear()
            interval = self._interval()
            started = time.monotonic()
            deadline = started + interval
            self.next_run_at = datetime.now() + timedelta(seconds=interval)
            self._running.set()
            try:
                self._cycle_fn()
            except Exception:
                log.exception("Monitoring cycle failed")
            finally:
                self._running.clear()
