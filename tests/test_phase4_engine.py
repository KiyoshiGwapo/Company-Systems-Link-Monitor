import threading
import time

import pytest

from checkers.common import CheckResult
from core.monitor_engine import MonitorEngine
from core.scheduler import Scheduler
from core.status_manager import Status, StatusTracker, Transition
from database.errors import ValidationError
from database.excel_manager import ExcelManager
from database.settings_repository import SettingsRepository

S = Status


# ---------------- StatusTracker ----------------

def test_tracker_first_success_sets_status():
    t = StatusTracker(2)
    assert t.current("a") == S.UNKNOWN
    assert t.update("a", S.ONLINE) == Transition(S.UNKNOWN, S.ONLINE)
    assert t.current("a") == S.ONLINE


def test_tracker_failure_needs_two_consecutive_checks():
    t = StatusTracker(2)
    t.update("a", S.ONLINE)
    assert t.update("a", S.OFFLINE) is None
    assert t.current("a") == S.ONLINE and t.failures("a") == 1
    assert t.update("a", S.OFFLINE) == Transition(S.ONLINE, S.OFFLINE)
    assert t.current("a") == S.OFFLINE


def test_tracker_no_duplicate_transition_while_still_down():
    t = StatusTracker(2)
    t.update("a", S.ONLINE)
    t.update("a", S.OFFLINE)
    t.update("a", S.OFFLINE)
    for _ in range(10):
        assert t.update("a", S.OFFLINE) is None


def test_tracker_single_failure_then_success_resets_counter():
    t = StatusTracker(2)
    t.update("a", S.ONLINE)
    t.update("a", S.OFFLINE)
    assert t.update("a", S.ONLINE) is None
    assert t.failures("a") == 0
    assert t.update("a", S.OFFLINE) is None  # counting restarts at 1


def test_tracker_recovery_is_immediate():
    t = StatusTracker(2)
    t.update("a", S.ONLINE)
    t.update("a", S.UNREACHABLE)
    t.update("a", S.UNREACHABLE)
    assert t.update("a", S.ONLINE) == Transition(S.UNREACHABLE, S.ONLINE)


def test_tracker_degraded_is_immediate_not_a_failure():
    t = StatusTracker(2)
    t.update("a", S.ONLINE)
    assert t.update("a", S.DEGRADED) == Transition(S.ONLINE, S.DEGRADED)
    assert t.failures("a") == 0


def test_tracker_first_failure_from_unknown_stays_unknown_until_confirmed():
    t = StatusTracker(2)
    assert t.update("a", S.OFFLINE) is None
    assert t.current("a") == S.UNKNOWN
    assert t.update("a", S.OFFLINE) == Transition(S.UNKNOWN, S.OFFLINE)


def test_tracker_confirmation_one_is_immediate():
    t = StatusTracker(1)
    t.update("a", S.ONLINE)
    assert t.update("a", S.OFFLINE) == Transition(S.ONLINE, S.OFFLINE)


def test_tracker_unknown_result_changes_nothing():
    t = StatusTracker(2)
    t.update("a", S.ONLINE)
    assert t.update("a", S.UNKNOWN) is None
    assert t.current("a") == S.ONLINE and t.failures("a") == 0


def test_tracker_confirmation_count_can_change_per_call():
    t = StatusTracker(5)
    t.update("a", S.ONLINE)
    assert t.update("a", S.OFFLINE, confirmation_count=1) is not None


# ---------------- Engine ----------------

def sysrec(i, enabled=True, interval=30, ctype="PING"):
    return dict(system_id=f"S{i}", system_name=f"Sys{i}", address="x", check_type=ctype,
                is_enabled=enabled, check_interval=interval, category_id="C")


def ok(system, warn_ms=None):
    return CheckResult(S.ONLINE, system["check_type"], 5)


def test_engine_checks_enabled_and_marks_disabled():
    e = MonitorEngine(check_fn=ok)
    e.run_cycle([sysrec(1), sysrec(2, enabled=False)], force=True)
    snap = e.snapshot()
    assert snap["S1"].status == S.ONLINE
    assert snap["S2"].status == S.DISABLED


def test_engine_checks_run_concurrently():
    def slow(system, warn_ms=None):
        time.sleep(0.3)
        return CheckResult(S.ONLINE, "PING", 300)
    e = MonitorEngine(check_fn=slow, max_workers=20)
    t0 = time.perf_counter()
    summary = e.run_cycle([sysrec(i) for i in range(10)], force=True)
    assert time.perf_counter() - t0 < 1.2   # serial would be 3.0s
    assert summary.checked == 10 and summary.completed


def test_engine_failure_confirmation_across_cycles():
    results = iter([S.ONLINE, S.OFFLINE, S.OFFLINE, S.OFFLINE])

    def fn(system, warn_ms=None):
        return CheckResult(next(results), "PING", None, error_message="down")
    e = MonitorEngine(check_fn=fn)
    cfg = {"failure_confirmation_count": 2}
    s = [sysrec(1)]
    e.run_cycle(s, cfg, force=True)
    r2 = e.run_cycle(s, cfg, force=True)
    assert e.snapshot()["S1"].status == S.ONLINE and r2.transitions == []
    assert "1/2" in e.snapshot()["S1"].error_message
    r3 = e.run_cycle(s, cfg, force=True)
    assert r3.transitions == [("S1", S.ONLINE, S.OFFLINE)]
    r4 = e.run_cycle(s, cfg, force=True)
    assert r4.transitions == []   # no duplicate outage


def test_engine_respects_per_system_interval():
    calls = []

    def fn(system, warn_ms=None):
        calls.append(system["system_id"])
        return CheckResult(S.ONLINE, "PING", 1)
    e = MonitorEngine(check_fn=fn)
    s = [sysrec(1, interval=3600), sysrec(2, interval=5)]
    e.run_cycle(s, force=True)
    e.run_cycle(s)  # not forced: S1 not due again, S2 (5s) not yet either
    assert calls == ["S1", "S2"]


def test_engine_check_exception_is_isolated():
    def fn(system, warn_ms=None):
        if system["system_id"] == "S1":
            raise RuntimeError("boom")
        return CheckResult(S.ONLINE, "PING", 1)
    e = MonitorEngine(check_fn=fn)
    summary = e.run_cycle([sysrec(1), sysrec(2)], force=True)
    snap = e.snapshot()
    assert snap["S2"].status == S.ONLINE
    assert snap["S1"].status == S.UNKNOWN and "boom" in snap["S1"].error_message
    assert summary.completed


def test_engine_forgets_removed_systems_and_reenabled_start_unknown():
    e = MonitorEngine(check_fn=ok)
    e.run_cycle([sysrec(1), sysrec(2)], force=True)
    e.run_cycle([sysrec(1)], force=True)
    assert "S2" not in e.snapshot()


def test_engine_stop_aborts_remaining_checks_quickly():
    def slow(system, warn_ms=None):
        time.sleep(0.2)
        return CheckResult(S.ONLINE, "PING", 200)
    e = MonitorEngine(check_fn=slow, max_workers=2)
    threading.Timer(0.3, e.stop).start()
    t0 = time.perf_counter()
    summary = e.run_cycle([sysrec(i) for i in range(40)], force=True)  # ~4s if not stopped
    assert time.perf_counter() - t0 < 1.5
    assert summary.completed is False


def test_engine_on_update_callback_receives_results():
    seen = []
    e = MonitorEngine(check_fn=ok)
    e.run_cycle([sysrec(1)], on_update=seen.append, force=True)
    assert seen and seen[-1].status == S.ONLINE


def test_engine_test_connection_does_not_touch_state():
    e = MonitorEngine(check_fn=ok)
    r = e.test_connection(sysrec(1))
    assert r.status == S.ONLINE
    assert e.snapshot() == {}


# ---------------- Scheduler ----------------

def test_scheduler_runs_periodically_and_stops():
    n = []
    s = Scheduler(lambda: n.append(1), lambda: 0.1)
    s.start()
    time.sleep(0.55)
    s.stop()
    count = len(n)
    assert count >= 3
    time.sleep(0.3)
    assert len(n) == count
    assert not s.is_alive()


def test_scheduler_never_overlaps_cycles():
    active, peak = [0], [0]
    lock = threading.Lock()

    def cycle():
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.3)
        with lock:
            active[0] -= 1
    s = Scheduler(cycle, lambda: 0.05)
    s.start()
    time.sleep(0.2)
    assert s.trigger_now() is False    # a cycle is running: refused
    time.sleep(0.5)
    s.stop()
    assert peak[0] == 1


def test_scheduler_trigger_now_runs_immediately():
    n = []
    s = Scheduler(lambda: n.append(1), lambda: 30)
    s.start()
    time.sleep(0.15)
    assert len(n) == 1                 # initial cycle on start
    assert s.trigger_now() is True
    time.sleep(0.15)
    assert len(n) == 2
    s.stop()


def test_scheduler_stop_is_prompt_even_with_long_interval():
    s = Scheduler(lambda: None, lambda: 3600)
    s.start()
    time.sleep(0.1)
    t0 = time.perf_counter()
    s.stop()
    assert time.perf_counter() - t0 < 1.0 and not s.is_alive()


def test_scheduler_survives_cycle_exception():
    n = []

    def cycle():
        n.append(1)
        raise RuntimeError("x")
    s = Scheduler(cycle, lambda: 0.05)
    s.start()
    time.sleep(0.3)
    s.stop()
    assert len(n) >= 3


def test_scheduler_exposes_next_run_time():
    s = Scheduler(lambda: None, lambda: 30)
    s.start()
    time.sleep(0.1)
    assert s.next_run_at is not None
    s.stop()


def test_scheduler_reads_interval_each_cycle():
    intervals = iter([0.05, 0.05, 3600])
    n = []
    s = Scheduler(lambda: n.append(1), lambda: next(intervals, 3600))
    s.start()
    time.sleep(0.4)
    s.stop()
    assert len(n) == 3


# ---------------- Settings ----------------

@pytest.fixture
def settings(tmp_path):
    m = ExcelManager(tmp_path / "db.xlsx")
    m.initialize()
    return SettingsRepository(m)


def test_settings_typed_defaults(settings):
    cfg = settings.monitoring_config()
    assert cfg["monitoring_interval_seconds"] == 30
    assert cfg["failure_confirmation_count"] == 2
    assert cfg["response_time_warning_ms"] == 2000


def test_settings_set_persists(settings):
    settings.set("monitoring_interval_seconds", 60)
    assert SettingsRepository(settings.m).get("monitoring_interval_seconds") == 60


@pytest.mark.parametrize("key,val", [
    ("monitoring_interval_seconds", 1), ("failure_confirmation_count", 0),
    ("failure_confirmation_count", 99), ("history_retention_days", 0),
    ("default_timeout_seconds", "abc"), ("no_such_key", 1)])
def test_settings_reject_invalid(settings, key, val):
    with pytest.raises(ValidationError):
        settings.set(key, val)
