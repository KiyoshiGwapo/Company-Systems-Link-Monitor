import time
from datetime import datetime, timedelta

import pytest

from checkers.common import CheckResult
from core.app_context import AppContext
from core.monitor_engine import MonitorEngine
from core.monitor_service import MonitorService
from core.status_manager import Status as S
from database.errors import WorkbookUnavailableError


def wait_for(qapp, cond, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def sysdict(cat, name, enabled=True):
    return dict(system_name=name, description="", category_id=cat, address="h.local",
                check_type="PING", port=None, health_path="", expected_status=200,
                timeout_seconds=5, check_interval=30, is_enabled=enabled)


@pytest.fixture
def ctx(tmp_path):
    return AppContext.create(tmp_path / "db.xlsx")


def make_system(ctx, name="Flaky"):
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(sysdict(cat, name))
    # honour-per-system-interval: make it due every tick (validation needs >= 5 s)
    ctx.manager.update_row("Systems", "system_id", s["system_id"], {"check_interval": 1})
    return s["system_id"]


def make_service(ctx, statuses, interval=0.1):
    it = iter(statuses)

    def fn(system, warn_ms=None):
        return CheckResult(next(it, S.ONLINE), "PING", 5, error_message="boom")
    return MonitorService(ctx, engine=MonitorEngine(check_fn=fn),
                          interval_fn=lambda: interval)


# ---------------- engine ----------------

def test_engine_summary_contains_one_history_row_per_check():
    def fn(system, warn_ms=None):
        return CheckResult(S.ONLINE, "TCP", 12, None, "")
    e = MonitorEngine(check_fn=fn)
    s = [dict(system_id="A", is_enabled=True, check_type="TCP", check_interval=30),
         dict(system_id="B", is_enabled=False, check_type="TCP", check_interval=30)]
    summary = e.run_cycle(s, force=True)
    assert len(summary.results) == 1            # disabled system is not checked
    r = summary.results[0]
    assert (r["system_id"], r["status"], r["response_ms"], r["check_type"]) == \
        ("A", "ONLINE", 12, "TCP")
    assert r["checked_at"]


# ---------------- service ----------------

def test_service_records_outage_and_recovery_exactly_once(qapp, ctx):
    sid = make_system(ctx)
    svc = make_service(ctx, [S.ONLINE] + [S.OFFLINE] * 5 + [S.ONLINE])
    changed = []
    svc.events_changed.connect(lambda: changed.append(1))
    svc.start()
    try:
        assert wait_for(qapp, lambda: len(ctx.events.list(system_id=sid)) >= 2)
        time.sleep(0.5)                          # more cycles: must not add events
    finally:
        svc.stop()
    types = [e["event_type"] for e in reversed(ctx.events.list(system_id=sid))]
    assert types == ["WENT_OFFLINE", "RECOVERED"]
    assert changed


def test_service_saves_history_with_sampling_and_flushes_on_stop(qapp, ctx):
    sid = make_system(ctx)
    svc = make_service(ctx, [S.ONLINE] * 100)
    svc.start()
    time.sleep(0.8)                              # ~8 cycles
    svc.stop()
    rows = ctx.history.query(system_id=sid)
    assert len(rows) == 1                        # unchanged ONLINE, sampled once
    assert rows[0]["status"] == "ONLINE"


def test_service_history_records_status_changes(qapp, ctx):
    sid = make_system(ctx)
    svc = make_service(ctx, [S.ONLINE, S.ONLINE, S.OFFLINE, S.OFFLINE, S.ONLINE])
    svc.start()
    # rows stay buffered until stop(), so wait for the three expected changes
    assert wait_for(qapp, lambda: svc.recorder.pending >= 3, 10)
    svc.stop()
    statuses = [r["status"] for r in reversed(ctx.history.query(system_id=sid))]
    assert statuses[:3] == ["ONLINE", "OFFLINE", "ONLINE"]


def test_service_retries_events_after_workbook_was_locked(qapp, ctx, monkeypatch):
    sid = make_system(ctx)
    real = ctx.events.record_transitions
    calls = {"n": 0}

    def flaky(items):
        calls["n"] += 1
        if calls["n"] == 1:
            raise WorkbookUnavailableError("locked")
        return real(items)
    monkeypatch.setattr(ctx.events, "record_transitions", flaky)
    svc = make_service(ctx, [S.ONLINE, S.OFFLINE, S.OFFLINE] + [S.OFFLINE] * 20)
    svc.start()
    try:
        assert wait_for(qapp, lambda: len(ctx.events.list(system_id=sid)) == 1)
    finally:
        svc.stop()
    assert calls["n"] >= 2


def test_service_prunes_history_older_than_retention(qapp, ctx):
    make_system(ctx)
    old = (datetime.now() - timedelta(days=200)).replace(microsecond=0).isoformat()
    ctx.history.add_results([dict(system_id="OLD", checked_at=old, status="ONLINE")])
    ctx.settings.set("history_retention_days", 90)
    svc = make_service(ctx, [S.ONLINE] * 50)
    done = []
    svc.cycle_finished.connect(done.append)
    svc.start()
    try:
        assert wait_for(qapp, lambda: done)
        assert wait_for(qapp, lambda: ctx.history.count(system_id="OLD") == 0)
    finally:
        svc.stop()


# ---------------- pages ----------------

def _two_systems(ctx):
    c1, c2 = ctx.categories.list()[:2]
    a = ctx.systems.add(sysdict(c1["category_id"], "Alpha"))["system_id"]
    b = ctx.systems.add(sysdict(c2["category_id"], "Beta"))["system_id"]
    now = datetime.now().replace(microsecond=0)
    ctx.history.add_results([
        dict(system_id=a, checked_at=(now - timedelta(minutes=5)).isoformat(),
             status="ONLINE", response_ms=10, check_type="PING"),
        dict(system_id=a, checked_at=(now - timedelta(minutes=1)).isoformat(),
             status="OFFLINE", error_message="refused", check_type="PING"),
        dict(system_id=b, checked_at=now.isoformat(), status="ONLINE",
             response_ms=20, http_code=200, check_type="HTTP"),
    ])
    return a, b, c1, c2


def test_history_page_lists_newest_first_with_names(qapp, ctx):
    from Pages.Monitoring_History.monitoring_history_page import MonitoringHistoryPage
    _two_systems(ctx)
    page = MonitoringHistoryPage(ctx)
    page.refresh()
    page.query_now()
    assert page.table.rowCount() == 3
    assert page.table.item(0, 1).text() == "Beta"           # newest first, name not id
    assert "3" in page.summary.text()


def test_history_page_filters(qapp, ctx):
    from Pages.Monitoring_History.monitoring_history_page import MonitoringHistoryPage
    a, b, c1, c2 = _two_systems(ctx)
    page = MonitoringHistoryPage(ctx)
    page.refresh()
    page.system_filter.setCurrentIndex(page.system_filter.findData(a))
    page.query_now()
    assert page.table.rowCount() == 2
    page.status_filter.setCurrentText("OFFLINE")
    page.query_now()
    assert page.table.rowCount() == 1 and page.table.item(0, 3).text() == "OFFLINE"
    page.system_filter.setCurrentIndex(0)
    page.status_filter.setCurrentIndex(0)
    page.category_filter.setCurrentIndex(page.category_filter.findData(c2["category_id"]))
    page.query_now()
    assert page.table.rowCount() == 1 and page.table.item(0, 1).text() == "Beta"


def test_history_page_date_range(qapp, ctx):
    from PySide6.QtCore import QDate
    from Pages.Monitoring_History.monitoring_history_page import MonitoringHistoryPage
    _two_systems(ctx)
    page = MonitoringHistoryPage(ctx)
    page.refresh()
    page.use_dates.setChecked(True)
    y = QDate.currentDate().addDays(-10)
    page.date_from.setDate(y)
    page.date_to.setDate(y)
    page.query_now()
    assert page.table.rowCount() == 0
    page.date_to.setDate(QDate.currentDate().addDays(1))
    page.query_now()
    assert page.table.rowCount() == 3


def test_history_page_async_search_does_not_block(qapp, ctx):
    from Pages.Monitoring_History.monitoring_history_page import MonitoringHistoryPage
    _two_systems(ctx)
    page = MonitoringHistoryPage(ctx)
    page.refresh()
    page.search()
    assert wait_for(qapp, lambda: page.table.rowCount() == 3)


def test_history_page_empty_state(qapp, ctx):
    from Pages.Monitoring_History.monitoring_history_page import MonitoringHistoryPage
    page = MonitoringHistoryPage(ctx)
    page.refresh()
    page.query_now()
    assert page.table.rowCount() == 0 and "No" in page.summary.text()


def test_events_page_lists_newest_first_and_filters(qapp, ctx):
    from Pages.Events.events_page import EventsPage
    ctx.events.record_transition("S1", "Alpha", S.ONLINE, S.OFFLINE)
    ctx.events.record_transition("S1", "Alpha", S.OFFLINE, S.ONLINE)
    page = EventsPage(ctx)
    page.refresh()
    assert page.table.rowCount() == 2
    assert page.table.item(0, 2).text() == "Recovered"
    page.type_filter.setCurrentIndex(page.type_filter.findData("WENT_OFFLINE"))
    assert page.table.rowCount() == 1


def test_events_page_updates_when_service_reports_events(qapp, ctx):
    from Pages.Events.events_page import EventsPage
    sid = make_system(ctx)
    svc = make_service(ctx, [S.ONLINE, S.OFFLINE, S.OFFLINE] + [S.OFFLINE] * 30)
    ctx.monitor = svc
    page = EventsPage(ctx)
    svc.start()
    try:
        assert wait_for(qapp, lambda: page.table.rowCount() >= 1)
    finally:
        svc.stop()
    assert page.table.item(0, 2).text() == "Went offline"


def test_dashboard_shows_latest_outage_and_recovery_events(qapp, ctx):
    from Pages.Dashboard.dashboard_page import DashboardPage
    ctx.events.record_transition("S1", "Alpha", S.ONLINE, S.OFFLINE)
    ctx.events.record_transition("S1", "Alpha", S.OFFLINE, S.ONLINE)
    ctx.events.record_monitoring_changed("S1", "Alpha", False)   # not an outage event
    page = DashboardPage(ctx)
    page.refresh()
    text = page.events_list.text()
    assert "recovered" in text and "went offline" in text
    assert "Monitoring disabled" not in text
    assert text.index("recovered") < text.index("went offline")  # newest first
