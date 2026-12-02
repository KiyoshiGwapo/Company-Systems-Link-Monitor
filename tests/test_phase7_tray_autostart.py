import sys
import time
import winreg
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from core.app_context import AppContext
from core.autostart import AutoStart, AutoStartError, build_command
from core.single_instance import SingleInstance

TEST_KEY = r"Software\CompanySystemsLinkMonitorTests\Run"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def autostart():
    a = AutoStart(TEST_KEY, "TestValue")
    yield a
    for key in (TEST_KEY, r"Software\CompanySystemsLinkMonitorTests"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass


@pytest.fixture
def ctx(tmp_path):
    return AppContext.create(tmp_path / "data" / "db.xlsx", base_dir=tmp_path)


def wait_for(qapp, cond, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


# ---------------- auto-start ----------------

def test_build_command_for_packaged_exe():
    cmd = build_command(True, r"C:\Apps\Monitor\CompanySystemsMonitor.exe", None)
    assert cmd == r'"C:\Apps\Monitor\CompanySystemsMonitor.exe" --minimized'


def test_build_command_for_python_script_has_quoted_paths():
    cmd = build_command(False, sys.executable, r"C:\My Apps\main.py")
    assert cmd.endswith(r'"C:\My Apps\main.py" --minimized')
    assert cmd.startswith('"')


def test_autostart_enable_disable_roundtrip(autostart):
    assert autostart.is_enabled() is False
    autostart.enable(r'"C:\x\app.exe" --minimized')
    assert autostart.is_enabled() is True
    assert autostart.command() == r'"C:\x\app.exe" --minimized'
    autostart.disable()
    assert autostart.is_enabled() is False


def test_autostart_enable_is_idempotent_and_disable_when_off_is_fine(autostart):
    autostart.disable()
    autostart.enable("a")
    autostart.enable(r'"C:\y\app.exe" --minimized')
    assert autostart.command() == r'"C:\y\app.exe" --minimized'
    autostart.disable()
    autostart.disable()


def test_autostart_uses_only_the_current_user_hive(autostart):
    autostart.enable("a")
    # nothing may be written under the machine-wide hive
    with pytest.raises(OSError):
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, TEST_KEY)


def test_autostart_failure_raises_clean_error(monkeypatch, autostart):
    def boom(*a, **k):
        raise OSError("denied")
    monkeypatch.setattr(winreg, "CreateKey", boom)
    with pytest.raises(AutoStartError):
        autostart.enable("a")


# ---------------- single instance ----------------

def test_single_instance_blocks_a_second_copy_until_released(qapp, tmp_path):
    p = tmp_path / "data" / ".monitor.lock"
    a, b = SingleInstance(p), SingleInstance(p)
    assert a.acquire() is True
    assert b.acquire() is False
    a.release()
    assert b.acquire() is True
    b.release()


# ---------------- tray helpers ----------------

def test_app_icon_is_drawn_not_loaded_from_disk(qapp):
    from components.tray import make_app_icon
    pm = make_app_icon().pixmap(64, 64)
    assert not pm.isNull() and pm.width() == 64


def test_icon_file_for_the_exe_exists():
    ico = ROOT / "assets" / "icons" / "app.ico"
    assert ico.exists() and ico.stat().st_size > 500


def test_notification_mapping_outage_recovery_and_ignored_types():
    from components.tray import notification_for
    off = notification_for({"event_type": "WENT_OFFLINE", "description": "Web went offline"})
    assert off and off[2] == "critical" and "Web went offline" in off[1]
    rec = notification_for({"event_type": "RECOVERED", "description": "Web recovered"})
    assert rec and rec[2] == "info"
    deg = notification_for({"event_type": "BECAME_DEGRADED", "description": "x"})
    assert deg and deg[2] == "warning"
    assert notification_for({"event_type": "MONITORING_DISABLED", "description": "x"}) is None


def test_tray_without_system_tray_is_a_safe_noop(qapp, ctx):
    from components.tray import AppTray
    from main_window import MainWindow
    w = MainWindow(database_path=ctx.manager.path)
    t = AppTray(w, w.context)           # offscreen: no system tray exists
    assert t.available is False
    t.notify_events([{"event_type": "WENT_OFFLINE", "description": "x"}])   # no crash
    t.hide()


def test_tray_notifications_respect_the_preference(qapp, ctx, monkeypatch):
    from components import tray as tray_mod
    from components.tray import AppTray
    from main_window import MainWindow
    w = MainWindow(database_path=ctx.manager.path)
    t = AppTray(w, w.context)
    shown = []
    t.available = True
    monkeypatch.setattr(t, "_show", lambda title, msg, kind: shown.append((title, kind)))
    ev = [{"event_type": "WENT_OFFLINE", "description": "Web went offline"}]
    w.context.settings.set("notifications_enabled", True)
    t.notify_events(ev)
    assert shown and shown[0][1] == "critical"
    shown.clear()
    w.context.settings.set("notifications_enabled", False)
    t.notify_events(ev)
    assert shown == []


# ---------------- service: events payload ----------------

def test_service_emits_created_events_for_notifications(qapp, ctx):
    from checkers.common import CheckResult
    from core.monitor_engine import MonitorEngine
    from core.monitor_service import MonitorService
    from core.status_manager import Status as S
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(dict(system_name="Web", description="", category_id=cat,
                             address="h.local", check_type="PING", port=None,
                             health_path="", expected_status=200, timeout_seconds=5,
                             check_interval=30, is_enabled=True))
    ctx.manager.update_row("Systems", "system_id", s["system_id"], {"check_interval": 1})
    seq = iter([S.ONLINE] + [S.OFFLINE] * 40)
    svc = MonitorService(ctx, engine=MonitorEngine(
        check_fn=lambda sy, w=None: CheckResult(next(seq), "PING", None, error_message="x")),
        interval_fn=lambda: 0.1)
    got = []
    svc.events_created.connect(got.extend)
    svc.start()
    try:
        assert wait_for(qapp, lambda: got)
    finally:
        svc.stop()
    assert got[0]["event_type"] == "WENT_OFFLINE" and "Web" in got[0]["description"]


# ---------------- window close behaviour ----------------

def _window(tmp_path, tray_active, minimize=True):
    from checkers.common import CheckResult
    from core.status_manager import Status as S
    from main_window import MainWindow
    w = MainWindow(database_path=tmp_path / "db.xlsx", autostart_monitoring=True,
                   check_fn=lambda s, wm=None: CheckResult(S.ONLINE, "PING", 1))
    w.context.settings.set("minimize_to_tray", minimize)
    w._tray_active = tray_active
    return w


def test_closing_hides_to_tray_and_monitoring_keeps_running(qapp, tmp_path):
    w = _window(tmp_path, tray_active=True)
    try:
        w.show()
        w.close()
        assert w.isHidden()
        assert w.context.monitor.scheduler.is_alive()
    finally:
        w.quit_app(quit_application=False)
    assert not w.context.monitor.scheduler.is_alive()


def test_quit_really_stops_monitoring(qapp, tmp_path):
    w = _window(tmp_path, tray_active=True)
    w.show()
    w.quit_app(quit_application=False)
    assert not w.context.monitor.scheduler.is_alive()


def test_close_with_minimize_to_tray_off_exits(qapp, tmp_path):
    w = _window(tmp_path, tray_active=True, minimize=False)
    w.show()
    w.close()
    assert not w.context.monitor.scheduler.is_alive()


def test_close_without_a_tray_exits_instead_of_hiding_forever(qapp, tmp_path):
    w = _window(tmp_path, tray_active=False)
    w.show()
    w.close()
    assert not w.context.monitor.scheduler.is_alive()


# ---------------- settings page ----------------

def test_minimize_to_tray_setting_default_and_field(qapp, ctx):
    from Pages.Settings.settings_page import SettingsPage
    assert ctx.settings.get("minimize_to_tray") is True
    page = SettingsPage(ctx)
    page.refresh()
    assert page.get_field("minimize_to_tray") is True


def test_settings_page_toggles_autostart_in_the_registry(qapp, ctx, autostart):
    from Pages.Settings.settings_page import SettingsPage
    ctx.autostart = autostart
    page = SettingsPage(ctx)
    page.refresh()
    assert page.get_field("auto_start") is False
    page.set_field("auto_start", True)
    assert page.save() == {}
    assert autostart.is_enabled() is True
    page.refresh()
    assert page.get_field("auto_start") is True
    page.set_field("auto_start", False)
    page.save()
    assert autostart.is_enabled() is False


def test_settings_page_autostart_failure_is_reported_not_raised(qapp, ctx, monkeypatch, autostart):
    from Pages.Settings.settings_page import SettingsPage

    def boom(*a, **k):
        raise AutoStartError("denied")
    monkeypatch.setattr(autostart, "enable", boom)
    ctx.autostart = autostart
    page = SettingsPage(ctx)
    page.refresh()
    page.set_field("auto_start", True)
    page.set_field("monitoring_interval_seconds", 77)
    errors = page.save()
    assert "auto_start" in errors
    assert ctx.settings.get("monitoring_interval_seconds") == 77     # rest was saved
    assert "auto-start" in page.status_label.text().lower()


def test_settings_page_without_autostart_support_disables_the_checkbox(qapp, ctx):
    from Pages.Settings.settings_page import SettingsPage
    ctx.autostart = None
    page = SettingsPage(ctx)
    page.refresh()
    assert page.fields["auto_start"].isEnabled() is False


# ---------------- self test (also runs inside the built EXE) ----------------

def test_selftest_passes(qapp):
    from core.selftest import run_selftest
    lines = run_selftest()
    assert lines and all(not l.startswith("FAIL") for l in lines)
    joined = "\n".join(lines)
    for part in ("workbook", "checkers", "report", "backup", "chart", "window"):
        assert part in joined


# ---------------- thread safety of service signals ----------------

def test_service_signals_reach_pages_on_the_gui_thread(qapp, ctx):
    """Signals are emitted from the monitoring thread. A page must handle them on
    the GUI thread; touching widgets from another thread can crash Qt."""
    import threading
    from checkers.common import CheckResult
    from core.monitor_engine import MonitorEngine
    from core.monitor_service import MonitorService
    from core.status_manager import Status as S
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    ctx.monitor = MonitorService(ctx, engine=MonitorEngine(
        check_fn=lambda s, w=None: CheckResult(S.ONLINE, "PING", 1)))
    page = DatabaseBackupsPage(ctx)
    seen = []
    page.refresh = lambda: seen.append(threading.current_thread())
    t = threading.Thread(target=lambda: ctx.monitor.backup_created.emit(object()))
    t.start()
    t.join()
    assert wait_for(qapp, lambda: seen)
    assert seen[0] is threading.main_thread()
