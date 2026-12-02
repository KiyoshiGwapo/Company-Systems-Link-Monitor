import time

import pytest

from checkers.common import CheckResult
from core.app_context import AppContext
from core.monitor_engine import MonitorEngine, SystemState
from core.monitor_service import MonitorService
from core.status_manager import Status as S


def wait_for(qapp, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def sysdict(cat_id, name, enabled=True, addr="svc.local", ctype="PING"):
    return dict(system_name=name, description="", category_id=cat_id, address=addr,
                check_type=ctype, port=None, health_path="", expected_status=200,
                timeout_seconds=5, check_interval=30, is_enabled=enabled)


@pytest.fixture
def ctx(tmp_path):
    return AppContext.create(tmp_path / "db.xlsx")


def make_service(ctx, check_fn, interval=0.2):
    eng = MonitorEngine(check_fn=check_fn)
    return MonitorService(ctx, engine=eng, interval_fn=lambda: interval)


def ok(system, warn_ms=None):
    return CheckResult(S.ONLINE, system["check_type"], 7)


# ---------------- service ----------------

def test_service_runs_cycle_and_emits_signals(qapp, ctx):
    cat = ctx.categories.list()[0]["category_id"]
    a = ctx.systems.add(sysdict(cat, "A"))
    b = ctx.systems.add(sysdict(cat, "B", enabled=False))
    svc = make_service(ctx, ok)
    snaps, finished = [], []
    svc.states_changed.connect(snaps.append)
    svc.cycle_finished.connect(finished.append)
    svc.start()
    try:
        assert wait_for(qapp, lambda: finished)
        last = snaps[-1]
        assert last[a["system_id"]].status == S.ONLINE
        assert last[b["system_id"]].status == S.DISABLED
        assert svc.last_success is not None and svc.next_run_at is not None
    finally:
        svc.stop()


def test_service_stop_is_graceful(qapp, ctx):
    svc = make_service(ctx, ok)
    svc.start()
    time.sleep(0.2)
    svc.stop()
    assert not svc.scheduler.is_alive()


def test_service_picks_up_new_and_changed_systems_next_cycle(qapp, ctx):
    cat = ctx.categories.list()[0]["category_id"]
    svc = make_service(ctx, ok, interval=0.15)
    snaps = []
    svc.states_changed.connect(snaps.append)
    svc.start()
    try:
        assert wait_for(qapp, lambda: snaps)
        s = ctx.systems.add(sysdict(cat, "Late"))
        assert wait_for(qapp, lambda: snaps and s["system_id"] in snaps[-1]
                        and snaps[-1][s["system_id"]].status == S.ONLINE)
        ctx.systems.set_enabled(s["system_id"], False)
        assert wait_for(qapp, lambda: snaps[-1][s["system_id"]].status == S.DISABLED)
    finally:
        svc.stop()


def test_service_applies_failure_confirmation_from_settings(qapp, ctx):
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(sysdict(cat, "Flaky"))
    # Per-system interval is honoured, so let this system be due every tick.
    # (Written directly: validation requires >= 5 s, far too slow for a test.)
    ctx.manager.update_row("Systems", "system_id", s["system_id"], {"check_interval": 1})
    seq = iter([S.ONLINE] + [S.OFFLINE] * 50)
    svc = make_service(ctx, lambda sysd, w=None: CheckResult(next(seq), "PING", None, error_message="down"),
                       interval=0.15)
    snaps = []
    svc.states_changed.connect(snaps.append)
    svc.start()
    try:
        assert wait_for(qapp, lambda: snaps and snaps[-1][s["system_id"]].status == S.OFFLINE, 6)
        # it must have been ONLINE (held) after the first failure, never skipped straight over
        history = [x[s["system_id"]].status for x in snaps if s["system_id"] in x]
        assert history.index(S.OFFLINE) > history.index(S.ONLINE)
    finally:
        svc.stop()


def test_service_test_connection_is_async_and_leaves_state_alone(qapp, ctx):
    svc = make_service(ctx, ok)
    got = []
    svc.test_finished.connect(lambda sid, r: got.append((sid, r)))
    svc.test_connection({"system_id": "X", "check_type": "PING", "address": "a"})
    assert wait_for(qapp, lambda: got)
    assert got[0][0] == "X" and got[0][1].status == S.ONLINE
    assert svc.engine.snapshot() == {}


def test_service_survives_database_error(qapp, ctx, monkeypatch):
    from database.errors import WorkbookUnavailableError
    svc = make_service(ctx, ok, interval=0.1)
    errors = []
    svc.error.connect(errors.append)

    def boom():
        raise WorkbookUnavailableError("locked")
    monkeypatch.setattr(ctx.systems, "list", boom)
    svc.start()
    try:
        assert wait_for(qapp, lambda: len(errors) >= 2)   # kept running
    finally:
        svc.stop()


# ---------------- pages ----------------

def _state(sid, status, ms=None, code=None, err="", ts="2026-12-02T10:00:00"):
    return SystemState(sid, status, status, "PING", ms, code, err, ts)


def test_dashboard_counts_and_availability(qapp, ctx):
    from Pages.Dashboard.dashboard_page import DashboardPage
    cat = ctx.categories.list()[0]["category_id"]
    ids = [ctx.systems.add(sysdict(cat, n, enabled=(n != "F")))["system_id"]
           for n in "ABCDEF"]
    page = DashboardPage(ctx)
    page.refresh()
    page.on_states({
        ids[0]: _state(ids[0], S.ONLINE, 5), ids[1]: _state(ids[1], S.ONLINE, 6),
        ids[2]: _state(ids[2], S.DEGRADED, 3000), ids[3]: _state(ids[3], S.OFFLINE),
        ids[4]: _state(ids[4], S.UNREACHABLE),
        ids[5]: _state(ids[5], S.DISABLED),
    })
    c = {k: v.value_text() for k, v in page.cards.items()}
    assert c["total"] == "6" and c["online"] == "2" and c["offline"] == "1"
    assert c["degraded"] == "1" and c["unreachable"] == "1"
    assert c["availability"] == "60.0%"          # (2 online + 1 degraded) / 5 known
    assert page.live_table.rowCount() == 5       # disabled system not listed


def test_dashboard_availability_dash_when_nothing_known(qapp, ctx):
    from Pages.Dashboard.dashboard_page import DashboardPage
    page = DashboardPage(ctx)
    page.on_states({})
    assert page.availability_text() == "—"


def test_dashboard_groups_by_category(qapp, ctx):
    from Pages.Dashboard.dashboard_page import DashboardPage
    c1, c2 = ctx.categories.list()[:2]
    a = ctx.systems.add(sysdict(c1["category_id"], "A"))
    b = ctx.systems.add(sysdict(c1["category_id"], "B"))
    page = DashboardPage(ctx)
    page.refresh()
    page.on_states({a["system_id"]: _state(a["system_id"], S.ONLINE),
                    b["system_id"]: _state(b["system_id"], S.OFFLINE)})
    text = page.category_list.text()
    assert c1["category_name"] in text and "1/2" in text
    assert c2["category_name"] not in text      # no systems -> not listed


def test_dashboard_cycle_labels(qapp, ctx):
    from Pages.Dashboard.dashboard_page import DashboardPage
    svc = make_service(ctx, ok)
    ctx.monitor = svc
    page = DashboardPage(ctx)
    assert "—" in page.last_cycle.text()
    svc.start()
    try:
        assert wait_for(qapp, lambda: "—" not in page.last_cycle.text())
        assert "—" not in page.next_cycle.text()
    finally:
        svc.stop()


def test_live_monitoring_table_columns_and_updates(qapp, ctx):
    from Pages.Live_Monitoring.live_monitoring_page import LiveMonitoringPage
    cat = ctx.categories.list()[0]["category_id"]
    a = ctx.systems.add(sysdict(cat, "Web", addr="web.local", ctype="HTTP"))
    off = ctx.systems.add(sysdict(cat, "Off", enabled=False))
    page = LiveMonitoringPage(ctx)
    page.refresh()
    assert page.table.columnCount() == 8
    page.on_states({a["system_id"]: _state(a["system_id"], S.DEGRADED, 2500, 503,
                                           "HTTP 503 returned")})
    assert page.table.rowCount() == 1            # only enabled systems
    row = [page.table.item(0, c).text() for c in range(8)]
    assert row[0] == "Web" and row[1] == "web.local" and row[3] == "DEGRADED"
    assert row[4] == "2500 ms" and row[5] == "503" and "503" in row[7]


def test_live_monitoring_shows_unknown_before_first_result(qapp, ctx):
    from Pages.Live_Monitoring.live_monitoring_page import LiveMonitoringPage
    cat = ctx.categories.list()[0]["category_id"]
    ctx.systems.add(sysdict(cat, "New"))
    page = LiveMonitoringPage(ctx)
    page.refresh()
    page.on_states({})
    assert page.table.item(0, 3).text() == "UNKNOWN"
    assert page.table.item(0, 4).text() == "—"


def test_main_window_starts_and_stops_monitoring_cleanly(qapp, tmp_path):
    from main_window import MainWindow
    w = MainWindow(database_path=tmp_path / "db.xlsx", autostart_monitoring=True,
                   check_fn=ok)
    try:
        assert w.context.monitor.scheduler.is_alive()
    finally:
        w.close()
    assert not w.context.monitor.scheduler.is_alive()


def test_main_window_does_not_start_monitoring_by_default(qapp, tmp_path):
    from main_window import MainWindow
    w = MainWindow(database_path=tmp_path / "db.xlsx")
    assert not w.context.monitor.scheduler.is_alive()


# ---------------- end to end (real checkers, local mock servers only) ----------------

def _free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_end_to_end_real_checkers_through_the_window(qapp, tmp_path):
    import socket
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    from main_window import MainWindow

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), H)
    http.daemon_threads = True
    threading.Thread(target=http.serve_forever, daemon=True).start()
    tcp = socket.socket()
    tcp.bind(("127.0.0.1", 0))
    tcp.listen(5)
    closed = _free_port()

    w = MainWindow(database_path=tmp_path / "db.xlsx")
    ctx = w.context
    ctx.settings.set("failure_confirmation_count", 1)
    ctx.settings.set("monitoring_interval_seconds", 5)
    cat = ctx.categories.list()[0]["category_id"]

    def add(name, ctype, port, path=""):
        d = sysdict(cat, name, addr="127.0.0.1", ctype=ctype)
        d.update(port=port, health_path=path, timeout_seconds=5)
        return ctx.systems.add(d)["system_id"]
    web = add("Web", "HTTP", http.server_address[1], "/")
    up = add("TcpUp", "TCP", tcp.getsockname()[1])
    down = add("TcpDown", "TCP", closed)
    ping = add("Ping", "PING", None)

    snaps = []
    ctx.monitor.states_changed.connect(snaps.append)
    ctx.monitor.start()
    try:
        done = lambda: snaps and all(
            snaps[-1].get(i) and snaps[-1][i].status not in (S.UNKNOWN, S.CHECKING)
            for i in (web, up, down, ping))
        assert wait_for(qapp, done, 15)
        st = snaps[-1]
        assert st[web].status == S.ONLINE and st[web].http_code == 200
        assert st[up].status == S.ONLINE
        assert st[down].status == S.OFFLINE
        assert st[ping].status == S.ONLINE
        w.sidebar.select(3)   # Live Monitoring page shows them
        live = w.stack.currentWidget()
        names = {live.table.item(r, 0).text(): live.table.item(r, 3).text()
                 for r in range(live.table.rowCount())}
        assert names["Web"] == "ONLINE" and names["TcpDown"] == "OFFLINE"
    finally:
        w.close()
        http.shutdown()
        tcp.close()
    assert not ctx.monitor.scheduler.is_alive()


def test_system_page_test_connection_button(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from main_window import MainWindow
    w = MainWindow(database_path=tmp_path / "db.xlsx", check_fn=ok)
    cat = w.context.categories.list()[0]["category_id"]
    w.context.systems.add(sysdict(cat, "Alpha"))
    shown = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda *a, **k: shown.append(a[2]))
    page = w.stack.widget(1)
    page.refresh()
    assert page.test_btn.isEnabled()
    page.table.selectRow(0)
    page.test_selected()
    assert wait_for(qapp, lambda: shown)
    assert "ONLINE" in shown[0]
    assert page.test_btn.isEnabled()
    assert w.context.monitor.engine.snapshot() == {}   # state untouched
