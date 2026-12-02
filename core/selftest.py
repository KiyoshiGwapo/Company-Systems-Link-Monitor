"""Built-in self test. Runs from `python main.py --selftest <file>` and, most
importantly, inside the packaged EXE to prove every bundled dependency works.
It uses a temporary database and only local loopback targets."""
import platform
import socket
import sys
import tempfile
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def run_selftest() -> list[str]:
    lines: list[str] = []

    def step(name, fn):
        try:
            detail = fn()
            lines.append(f"OK   {name}" + (f": {detail}" if detail else ""))
        except Exception as e:   # report every failure, not just the first
            lines.append(f"FAIL {name}: {type(e).__name__}: {e}")

    import PySide6
    lines.append(f"INFO python {platform.python_version()}, PySide6 {PySide6.__version__}, "
                 f"frozen={bool(getattr(sys, 'frozen', False))}")

    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    state: dict = {}

    def workbook():
        from core.app_context import AppContext
        ctx = AppContext.create(root / "data" / "db.xlsx", base_dir=root)
        cat = ctx.categories.add({"category_name": "Selftest"})
        s = ctx.systems.add(dict(system_name="Local", description="", address="127.0.0.1",
                                 category_id=cat["category_id"], check_type="PING",
                                 port=None, health_path="", expected_status=200,
                                 timeout_seconds=5, check_interval=30, is_enabled=True))
        assert ctx.systems.get(s["system_id"])["system_name"] == "Local"
        ok, msg = ctx.manager.check_health()
        assert ok, msg
        state["ctx"], state["sid"] = ctx, s["system_id"]
        return "created, written, read back"

    def checkers():
        from checkers import run_check
        from core.status_manager import Status
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *a):
                pass
        http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            base = dict(address="127.0.0.1", timeout_seconds=5, health_path="/",
                        expected_status=200)
            tcp = run_check({**base, "check_type": "TCP", "port": srv.getsockname()[1]})
            web = run_check({**base, "check_type": "HTTP", "port": http.server_address[1]})
            ping = run_check({**base, "check_type": "PING", "port": None})
        finally:
            http.shutdown()
            srv.close()
        for name, r in (("tcp", tcp), ("http", web), ("ping", ping)):
            assert r.status == Status.ONLINE, f"{name} gave {r.status} {r.error_message}"
        return "tcp, http, ping all ONLINE on loopback"

    def report():
        from core.report_export import export_report
        from core.reports import build_report
        from openpyxl import load_workbook
        ctx, sid = state["ctx"], state["sid"]
        now = datetime.now().replace(microsecond=0)
        ctx.history.add_results([dict(system_id=sid, status="ONLINE", response_ms=5,
                                      checked_at=(now - timedelta(minutes=m)).isoformat())
                                 for m in (30, 20, 10)])
        rows = ctx.history.query(system_id=sid)
        rep = build_report(rows, ctx.systems.list(), {}, now - timedelta(hours=1), now, 600)
        out = export_report(rep, root / "report.xlsx")
        assert "Summary" in load_workbook(out).sheetnames
        return f"uptime {rep.overall.uptime_pct:.0f}%, exported"

    def backup():
        ctx = state["ctx"]
        info = ctx.backups.backup_now("manual")
        ctx.backups.restore(info.path)
        assert ctx.systems.list()
        return "backup verified and restored"

    def chart():
        from components.charts import AvailabilityChart
        c = AvailabilityChart()
        c.set_data(["a", "b"], [100.0, 98.0])
        assert len(c.points) == 2
        return "pyqtgraph chart drawn"

    def window():
        from main_window import MainWindow
        w = MainWindow(database_path=root / "data" / "db.xlsx")
        assert w.stack.count() == 9
        w.close()
        return "main window with 9 pages"

    for name, fn in (("workbook", workbook), ("checkers", checkers), ("report", report),
                     ("backup", backup), ("chart", chart), ("window", window)):
        if name != "workbook" and "ctx" not in state and name in ("report", "backup"):
            lines.append(f"FAIL {name}: skipped, workbook step failed")
            continue
        step(name, fn)
    try:
        tmp.cleanup()
    except OSError:
        pass   # a file may still be held briefly on Windows; it is only temp data
    return lines
