import os
from datetime import datetime, timedelta

import pytest

from core.app_context import AppContext
from core.event_manager import EventManager
from core.history_recorder import HistoryRecorder
from core.status_manager import Status as S
from database.errors import (ValidationError, WorkbookUnavailableError)
from database.excel_manager import ExcelManager
from database.history_repository import HistoryRepository
from database.settings_repository import SettingsRepository


@pytest.fixture
def ctx(tmp_path):
    return AppContext.create(tmp_path / "db.xlsx")


def iso(dt):
    return dt.replace(microsecond=0).isoformat()


def row(sid="SYS-1", status="ONLINE", at=None, ms=10, code=200, err="", ctype="HTTP"):
    return dict(system_id=sid, checked_at=at or iso(datetime.now()), status=status,
                response_ms=ms, http_code=code, error_message=err, check_type=ctype)


def sysdict(cat, name, enabled=True):
    return dict(system_name=name, description="", category_id=cat, address="h.local",
                check_type="PING", port=None, health_path="", expected_status=200,
                timeout_seconds=5, check_interval=30, is_enabled=enabled)


# ---------------- ExcelManager additions ----------------

def test_reads_do_not_keep_the_file_locked(ctx):
    ctx.manager.read_rows("Systems")
    ctx.manager.read_rows("Categories")
    os.remove(ctx.manager.path)           # fails on Windows if a handle is left open


def test_read_rows_still_converts_types(ctx):
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(sysdict(cat, "A"))
    got = ctx.systems.get(s["system_id"])
    assert got["is_enabled"] is True and got["check_interval"] == 30


def test_delete_where_removes_matching_rows_only(ctx):
    ctx.history.add_results([row(status="ONLINE"), row(status="OFFLINE"),
                             row(status="OFFLINE")])
    n = ctx.manager.delete_where("Monitoring_History",
                                 lambda r: r["status"] == "OFFLINE")
    assert n == 2
    assert [r["status"] for r in ctx.manager.read_rows("Monitoring_History")] == ["ONLINE"]


# ---------------- HistoryRepository ----------------

def test_add_results_batch_unique_ids_and_persisted(ctx):
    ctx.history.add_results([row(), row(), row()])
    rows = HistoryRepository(ExcelManager(ctx.manager.path)).query()
    assert len(rows) == 3
    assert len({r["history_id"] for r in rows}) == 3


def test_add_results_rejects_invalid_and_writes_nothing(ctx):
    with pytest.raises(ValidationError):
        ctx.history.add_results([row(), row(status="BANANA")])
    assert ctx.history.query() == []


def test_query_filters_order_and_limit(ctx):
    cat1, cat2 = [c["category_id"] for c in ctx.categories.list()[:2]]
    a = ctx.systems.add(sysdict(cat1, "A"))["system_id"]
    b = ctx.systems.add(sysdict(cat2, "B"))["system_id"]
    now = datetime(2026, 12, 2, 12, 0, 0)
    ctx.history.add_results([
        row(a, "ONLINE", iso(now - timedelta(days=3))),
        row(a, "OFFLINE", iso(now - timedelta(days=1))),
        row(b, "ONLINE", iso(now - timedelta(hours=1))),
        row(b, "DEGRADED", iso(now)),
    ])
    h = ctx.history
    assert [r["checked_at"] for r in h.query()] == sorted(
        [r["checked_at"] for r in h.query()], reverse=True)          # newest first
    assert {r["system_id"] for r in h.query(system_id=a)} == {a}
    assert {r["status"] for r in h.query(status="ONLINE")} == {"ONLINE"}
    assert {r["system_id"] for r in h.query(category_id=cat2)} == {b}
    got = h.query(date_from=now - timedelta(days=2), date_to=now - timedelta(minutes=30))
    assert len(got) == 2
    assert len(h.query(limit=1)) == 1
    assert h.count(status="ONLINE") == 2


def test_query_date_only_bounds_are_inclusive_of_whole_day(ctx):
    ctx.history.add_results([row(at="2026-12-01T23:59:59"), row(at="2026-12-02T00:00:00"),
                             row(at="2026-12-03T00:00:01")])
    from datetime import date
    got = ctx.history.query(date_from=date(2026, 12, 2), date_to=date(2026, 12, 2))
    assert [r["checked_at"] for r in got] == ["2026-12-02T00:00:00"]


def test_prune_removes_only_rows_older_than_retention(ctx):
    now = datetime(2026, 12, 2)
    ctx.history.add_results([row(at=iso(now - timedelta(days=100))),
                             row(at=iso(now - timedelta(days=91))),
                             row(at=iso(now - timedelta(days=89)))])
    assert ctx.history.prune(90, now=now) == 2
    assert len(ctx.history.query()) == 1
    assert ctx.history.prune(90, now=now) == 0


# ---------------- HistoryRecorder ----------------

class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def rec(ctx):
    clock = Clock()
    r = HistoryRecorder(ctx.history, min_interval=600, flush_interval=300,
                        max_buffer=100, clock=clock)
    r.clock = clock
    return r


def test_recorder_records_first_result_then_skips_unchanged_within_interval(rec):
    assert rec.offer(row()) is True
    rec.clock.t += 30
    assert rec.offer(row()) is False
    assert rec.pending == 1


def test_recorder_records_on_status_change_and_after_interval(rec):
    rec.offer(row(status="ONLINE"))
    rec.clock.t += 30
    assert rec.offer(row(status="OFFLINE")) is True       # change
    rec.clock.t += 30
    assert rec.offer(row(status="OFFLINE")) is False
    rec.clock.t += 600
    assert rec.offer(row(status="OFFLINE")) is True       # interval elapsed


def test_recorder_tracks_systems_independently(rec):
    rec.offer(row("A"))
    assert rec.offer(row("B")) is True


def test_recorder_flush_batches_and_honours_flush_interval(rec, ctx):
    rec.offer(row())
    assert rec.flush() is True and ctx.history.count() == 0   # too soon: still buffered
    rec.clock.t += 301
    assert rec.flush() is True
    assert ctx.history.count() == 1 and rec.pending == 0
    rec.offer(row(status="OFFLINE"))
    rec.flush(force=True)
    assert ctx.history.count() == 2


def test_recorder_keeps_buffer_when_workbook_unavailable_then_retries(rec, ctx, monkeypatch):
    rec.offer(row())
    calls = {"n": 0}
    real = ctx.history.add_results

    def flaky(rows):
        calls["n"] += 1
        if calls["n"] == 1:
            raise WorkbookUnavailableError("locked")
        return real(rows)
    monkeypatch.setattr(ctx.history, "add_results", flaky)
    assert rec.flush(force=True) is False and rec.pending == 1
    assert rec.flush(force=True) is True and ctx.history.count() == 1


def test_recorder_flushes_when_buffer_full(rec, ctx):
    for i in range(100):
        rec.offer(row(f"S{i}"))
    rec.flush()                      # no time elapsed, but buffer is at the cap
    assert ctx.history.count() == 100


def test_recorder_drops_oldest_beyond_hard_cap_without_crashing(ctx, monkeypatch):
    r = HistoryRecorder(ctx.history, max_buffer=10, hard_cap=20, clock=Clock())
    monkeypatch.setattr(ctx.history, "add_results",
                        lambda rows: (_ for _ in ()).throw(WorkbookUnavailableError("x")))
    for i in range(30):
        r.offer(row(f"S{i}"))
        r.flush()
    assert r.pending == 20 and r.dropped == 10


# ---------------- EventManager ----------------

@pytest.fixture
def ev(ctx):
    return ctx.events


def test_outage_event_then_recovery_event(ev):
    e1 = ev.record_transition("S1", "Web", S.ONLINE, S.OFFLINE)
    assert e1["event_type"] == "WENT_OFFLINE"
    assert (e1["previous_status"], e1["new_status"]) == ("ONLINE", "OFFLINE")
    assert "Web" in e1["description"]
    e2 = ev.record_transition("S1", "Web", S.OFFLINE, S.ONLINE)
    assert e2["event_type"] == "RECOVERED"
    assert [e["event_type"] for e in ev.list()] == ["RECOVERED", "WENT_OFFLINE"]


def test_unreachable_and_degraded_event_types(ev):
    assert ev.record_transition("S1", "W", S.ONLINE, S.UNREACHABLE)["event_type"] == "WENT_UNREACHABLE"
    assert ev.record_transition("S2", "W2", S.ONLINE, S.DEGRADED)["event_type"] == "BECAME_DEGRADED"
    assert ev.record_transition("S2", "W2", S.DEGRADED, S.ONLINE)["event_type"] == "RECOVERED"


def test_no_duplicate_outage_event(ev):
    ev.record_transition("S1", "Web", S.ONLINE, S.OFFLINE)
    assert ev.record_transition("S1", "Web", S.ONLINE, S.OFFLINE) is None
    assert ev.record_transition("S1", "Web", S.UNKNOWN, S.OFFLINE) is None
    assert len(ev.list()) == 1


def test_restart_while_still_down_creates_no_new_outage_event(ev):
    ev.record_transition("S1", "Web", S.ONLINE, S.OFFLINE)
    # after an app restart the tracker starts from UNKNOWN
    assert ev.record_transition("S1", "Web", S.UNKNOWN, S.OFFLINE) is None


def test_restart_then_recovery_is_recorded(ev):
    ev.record_transition("S1", "Web", S.ONLINE, S.OFFLINE)
    e = ev.record_transition("S1", "Web", S.UNKNOWN, S.ONLINE)
    assert e["event_type"] == "RECOVERED" and e["previous_status"] == "OFFLINE"


def test_first_ever_online_is_not_an_event(ev):
    assert ev.record_transition("S1", "Web", S.UNKNOWN, S.ONLINE) is None
    assert ev.list() == []


def test_down_system_stays_down_for_many_cycles_one_event(ev):
    ev.record_transition("S1", "Web", S.ONLINE, S.OFFLINE)
    for _ in range(50):
        ev.record_transition("S1", "Web", S.OFFLINE, S.OFFLINE)
    assert len(ev.list()) == 1


def test_event_filters_and_latest(ev):
    ev.record_transition("S1", "A", S.ONLINE, S.OFFLINE)
    ev.record_transition("S2", "B", S.ONLINE, S.DEGRADED)
    ev.record_monitoring_changed("S2", "B", False)
    assert len(ev.list(system_id="S2")) == 2
    assert [e["event_type"] for e in ev.list(event_type="WENT_OFFLINE")] == ["WENT_OFFLINE"]
    assert all(e["event_type"] != "MONITORING_DISABLED" for e in ev.latest_outage_events(5))
    assert len(ev.list(limit=1)) == 1


def test_enable_disable_events_via_system_repository(ctx):
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(sysdict(cat, "Box"))
    ctx.systems.set_enabled(s["system_id"], False)
    ctx.systems.set_enabled(s["system_id"], False)         # unchanged: no event
    ctx.systems.set_enabled(s["system_id"], True)
    types = [e["event_type"] for e in ctx.events.list(system_id=s["system_id"])]
    assert types == ["MONITORING_ENABLED", "MONITORING_DISABLED"]


def test_editing_enabled_flag_via_update_records_event(ctx):
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(sysdict(cat, "Box"))
    ctx.systems.update(s["system_id"], sysdict(cat, "Box", enabled=False))
    ctx.systems.update(s["system_id"], sysdict(cat, "Box 2", enabled=False))
    types = [e["event_type"] for e in ctx.events.list(system_id=s["system_id"])]
    assert types == ["MONITORING_DISABLED"]


def test_new_setting_history_record_interval_default_and_validation(ctx):
    assert ctx.settings.get("history_record_interval_seconds") == 600
    with pytest.raises(ValidationError):
        ctx.settings.set("history_record_interval_seconds", 5)


def test_query_same_timestamp_rows_come_back_newest_stored_first(ctx):
    at = "2026-12-02T10:00:00"
    ctx.history.add_results([row(at=at, status="ONLINE"), row(at=at, status="OFFLINE"),
                             row(at=at, status="DEGRADED")])
    assert [r["status"] for r in ctx.history.query()] == ["DEGRADED", "OFFLINE", "ONLINE"]


def test_first_ever_outage_description_does_not_say_was_unknown(ev):
    e = ev.record_transition("S1", "Web", S.UNKNOWN, S.OFFLINE)
    assert e["description"] == "Web went offline"
    e2 = ev.record_transition("S1", "Web", S.OFFLINE, S.ONLINE)
    assert e2["description"] == "Web recovered (was OFFLINE)"
