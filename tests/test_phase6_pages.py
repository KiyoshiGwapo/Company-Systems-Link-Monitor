import os
import time
from datetime import datetime, timedelta

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from components.theme import build_stylesheet
from core.app_context import AppContext
from database.errors import BackupError, ValidationError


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


def add_system_with_history(ctx, name="Alpha"):
    cat = ctx.categories.list()[0]["category_id"]
    sid = ctx.systems.add(dict(system_name=name, description="", category_id=cat,
                               address="h.local", check_type="PING", port=None,
                               health_path="", expected_status=200, timeout_seconds=5,
                               check_interval=30, is_enabled=True))["system_id"]
    now = datetime.now().replace(microsecond=0)
    ctx.history.add_results([
        dict(system_id=sid, checked_at=(now - timedelta(minutes=m)).isoformat(),
             status=st, response_ms=ms)
        for m, st, ms in ((50, "ONLINE", 10), (40, "ONLINE", 10), (30, "OFFLINE", None),
                          (20, "ONLINE", 10), (10, "ONLINE", 10))])
    return sid


# ---------------- Reports page ----------------

def test_reports_page_shows_real_numbers(qapp, ctx):
    from Pages.Reports.reports_page import ReportsPage
    add_system_with_history(ctx)
    page = ReportsPage(ctx)
    page.generate_now()
    assert page.cards["uptime"].value_text() == "80.0%"
    assert page.cards["downtime"].value_text() == "10m"
    assert page.cards["outages"].value_text() == "1"
    assert page.system_table.rowCount() == 1
    assert page.system_table.item(0, 0).text() == "Alpha"
    assert page.system_table.item(0, 2).text() == "80.0%"
    assert page.worst_table.rowCount() == 1
    assert "monitoring was not running" in page.explanation.text()
    assert len(page.chart.points) >= 1


def test_reports_page_period_selection(qapp, ctx):
    from Pages.Reports.reports_page import ReportsPage
    page = ReportsPage(ctx)
    assert [page.period.itemText(i) for i in range(3)] == [
        "Daily (last 24 hours)", "Weekly (last 7 days)", "Monthly (last 30 days)"]
    page.period.setCurrentIndex(2)
    page.generate_now()
    assert len(page.chart.points) in (30, 31)


def test_reports_page_without_history_shows_dashes_not_zeros(qapp, ctx):
    from Pages.Reports.reports_page import ReportsPage
    page = ReportsPage(ctx)
    page.generate_now()
    assert page.cards["uptime"].value_text() == "—"
    assert page.cards["downtime"].value_text() == "—"
    assert "No monitoring data" in page.status_label.text()


def test_reports_page_async_refresh(qapp, ctx):
    from Pages.Reports.reports_page import ReportsPage
    add_system_with_history(ctx)
    page = ReportsPage(ctx)
    page.refresh()
    assert wait_for(qapp, lambda: page.cards["uptime"].value_text() == "80.0%")


def test_reports_page_export_and_failure(qapp, ctx, tmp_path, monkeypatch):
    from openpyxl import load_workbook
    from Pages.Reports import reports_page
    from Pages.Reports.reports_page import ReportsPage
    add_system_with_history(ctx)
    page = ReportsPage(ctx)
    page.generate_now()
    out = tmp_path / "r.xlsx"
    page.export_to(out)
    assert "Per System" in load_workbook(out).sheetnames
    assert str(out) in page.status_label.text()

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(reports_page, "export_report", boom)
    page.export_to(tmp_path / "x.xlsx")
    assert "Could not" in page.status_label.text() and "disk full" in page.status_label.text()


def test_reports_page_export_before_any_report_is_refused_cleanly(qapp, ctx, tmp_path):
    from Pages.Reports.reports_page import ReportsPage
    page = ReportsPage(ctx)
    page.export_to(tmp_path / "x.xlsx")
    assert not (tmp_path / "x.xlsx").exists()
    assert "Generate" in page.status_label.text() or "No report" in page.status_label.text()


# ---------------- Settings page ----------------

def test_settings_page_loads_current_values(qapp, ctx):
    from Pages.Settings.settings_page import SettingsPage
    ctx.settings.set("monitoring_interval_seconds", 45)
    page = SettingsPage(ctx)
    page.refresh()
    assert page.get_field("monitoring_interval_seconds") == 45
    assert page.get_field("failure_confirmation_count") == 2
    assert page.get_field("theme") == "dark"
    assert page.get_field("auto_backup_enabled") is True


def test_settings_page_saves_all_values_with_a_single_workbook_write(qapp, ctx, monkeypatch):
    from Pages.Settings.settings_page import SettingsPage
    page = SettingsPage(ctx)
    page.refresh()
    page.set_field("monitoring_interval_seconds", 60)
    page.set_field("default_timeout_seconds", 8)
    page.set_field("failure_confirmation_count", 3)
    page.set_field("response_time_warning_ms", 1500)
    page.set_field("history_retention_days", 30)
    page.set_field("notifications_enabled", False)
    saves = []
    real = ctx.manager._save
    monkeypatch.setattr(ctx.manager, "_save", lambda wb: (saves.append(1), real(wb))[1])
    assert page.save() == {}
    assert len(saves) == 1
    s = ctx.settings.get_all()
    assert (s["monitoring_interval_seconds"], s["default_timeout_seconds"],
            s["failure_confirmation_count"], s["response_time_warning_ms"],
            s["history_retention_days"], s["notifications_enabled"]) == (60, 8, 3, 1500, 30, False)
    assert "saved" in page.status_label.text().lower()


def test_settings_page_invalid_backup_location_saves_nothing(qapp, ctx, tmp_path):
    from Pages.Settings.settings_page import SettingsPage
    afile = tmp_path / "afile"
    afile.write_text("x")
    page = SettingsPage(ctx)
    page.refresh()
    page.set_field("monitoring_interval_seconds", 90)
    page.set_field("backup_location", str(afile))
    errors = page.save()
    assert "backup_location" in errors
    assert ctx.settings.get("monitoring_interval_seconds") == 30      # untouched
    assert page.status_label.text().startswith("Not saved")


def test_settings_page_applies_theme_immediately(qapp, ctx):
    from Pages.Settings.settings_page import SettingsPage
    page = SettingsPage(ctx)
    page.refresh()
    page.set_field("theme", "light")
    assert page.save() == {}
    assert QApplication.instance().styleSheet() == build_stylesheet("light")
    page.set_field("theme", "dark")
    page.save()
    assert QApplication.instance().styleSheet() == build_stylesheet("dark")


def test_set_many_validates_everything_before_writing(ctx):
    with pytest.raises(ValidationError) as e:
        ctx.settings.set_many({"monitoring_interval_seconds": 60, "backup_keep_count": 0})
    assert "backup_keep_count" in e.value.errors
    assert ctx.settings.get("monitoring_interval_seconds") == 30


def test_system_dialog_uses_default_timeout_and_interval(qapp, ctx):
    from Pages.System_Management.system_dialog import SystemDialog
    d = SystemDialog(ctx.categories.list(), defaults={"timeout_seconds": 9,
                                                       "check_interval": 45})
    assert d.timeout.value() == 9 and d.interval.value() == 45


# ---------------- Database & Backups page ----------------

def test_backups_page_shows_status_path_and_empty_history(qapp, ctx):
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    page = DatabaseBackupsPage(ctx)
    page.refresh()
    assert str(ctx.manager.path) in page.path_label.text()
    assert "OK" in page.status_label.text()
    assert "No backup" in page.last_backup_label.text()
    assert page.table.rowCount() == 0
    assert str(ctx.backups.location()) in page.location_label.text()


def test_backups_page_back_up_now_adds_a_row(qapp, ctx):
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    page = DatabaseBackupsPage(ctx)
    page.refresh()
    page.backup_now()
    assert page.table.rowCount() == 1
    assert page.table.item(0, 2).text() == "manual"
    assert "No backup" not in page.last_backup_label.text()


def test_backups_page_reports_backup_failure_without_crashing(qapp, ctx, monkeypatch):
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    page = DatabaseBackupsPage(ctx)
    monkeypatch.setattr(ctx.backups, "backup_now",
                        lambda *a, **k: (_ for _ in ()).throw(BackupError("disk full")))
    page.backup_now()
    assert "disk full" in page.message_label.text()


def test_backups_page_restore_selected(qapp, ctx, monkeypatch):
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    ctx.categories.add({"category_name": "Kept"})
    page = DatabaseBackupsPage(ctx)
    page.refresh()
    page.backup_now()
    ctx.categories.add({"category_name": "Lost"})
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    page.table.selectRow(0)
    page.restore_selected()
    names = {c["category_name"] for c in ctx.categories.list()}
    assert "Kept" in names and "Lost" not in names
    assert "pre-restore" in {page.table.item(r, 2).text()
                             for r in range(page.table.rowCount())}


def test_backups_page_restore_declined_changes_nothing(qapp, ctx, monkeypatch):
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    page = DatabaseBackupsPage(ctx)
    page.refresh()
    page.backup_now()
    ctx.categories.add({"category_name": "Stay"})
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    page.table.selectRow(0)
    page.restore_selected()
    assert "Stay" in {c["category_name"] for c in ctx.categories.list()}


def test_backups_page_survives_a_corrupt_database(qapp, ctx):
    from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
    ctx.backups.backup_now("manual")
    ctx.manager.path.write_bytes(b"corrupt")
    page = DatabaseBackupsPage(ctx)
    page.refresh()
    assert "OK" not in page.status_label.text()
    assert page.table.rowCount() == 1                # backups still listed for restore
    assert page.restore_btn.isEnabled()
