import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from openpyxl import load_workbook

from core.app_context import AppContext
from core.reports import build_report, format_duration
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


# ---------------- format_duration ----------------

@pytest.mark.parametrize("secs,text", [(0, "0s"), (45, "45s"), (600, "10m"),
                                       (3725, "1h 2m 5s"), (90061, "1d 1h 1m 1s")])
def test_format_duration(secs, text):
    assert format_duration(secs) == text


# ---------------- BackupManager ----------------

def test_default_backup_location_is_under_the_app_folder_not_the_real_repo(ctx, tmp_path):
    assert ctx.backups.location() == tmp_path / "backups"


def test_backup_now_creates_verified_copy(ctx):
    info = ctx.backups.backup_now("manual")
    assert info.path.exists() and info.kind == "manual" and info.size > 0
    assert set(load_workbook(info.path, read_only=True).sheetnames) >= {"Systems", "Events"}
    assert ctx.backups.last_backup().path == info.path


def test_backup_contains_data_at_time_of_backup(ctx):
    ctx.categories.add({"category_name": "Before"})
    info = ctx.backups.backup_now()
    ctx.categories.add({"category_name": "After"})
    names = {r["category_name"] for r in
             _rows(info.path, "Categories")}
    assert "Before" in names and "After" not in names


def _rows(path, sheet):
    wb = load_workbook(path, read_only=True)
    it = wb[sheet].iter_rows(values_only=True)
    headers = next(it)
    out = [dict(zip(headers, r)) for r in it if any(v is not None for v in r)]
    wb.close()
    return out


def test_two_backups_in_the_same_second_do_not_overwrite(ctx):
    a = ctx.backups.backup_now("manual")
    b = ctx.backups.backup_now("manual")
    assert a.path != b.path and a.path.exists() and b.path.exists()


def test_list_backups_newest_first_with_kinds(ctx):
    ctx.backups.backup_now("auto")
    time.sleep(1.1)
    ctx.backups.backup_now("manual")
    kinds = [b.kind for b in ctx.backups.list_backups()]
    assert kinds == ["manual", "auto"]


def test_backup_creates_missing_location(ctx, tmp_path):
    ctx.settings.set("backup_location", str(tmp_path / "does" / "not" / "exist"))
    info = ctx.backups.backup_now()
    assert info.path.parent == tmp_path / "does" / "not" / "exist"


def test_backup_when_database_missing_raises_without_creating_junk(ctx):
    os.remove(ctx.manager.path)
    with pytest.raises(Exception):
        ctx.backups.backup_now()
    assert ctx.backups.list_backups() == []


def test_restore_returns_database_to_backup_state_and_keeps_safety_copy(ctx):
    ctx.categories.add({"category_name": "Kept"})
    good = ctx.backups.backup_now("manual")
    ctx.categories.add({"category_name": "Lost After Backup"})
    safety = ctx.backups.restore(good.path)
    names = {c["category_name"] for c in ctx.categories.list()}
    assert "Kept" in names and "Lost After Backup" not in names
    assert safety is not None and safety.kind == "pre-restore"
    assert "Lost After Backup" in {r["category_name"]
                                   for r in _rows(safety.path, "Categories")}


def test_restore_invalid_file_is_rejected_and_database_untouched(ctx, tmp_path):
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a workbook")
    before = {c["category_name"] for c in ctx.categories.list()}
    with pytest.raises(BackupError):
        ctx.backups.restore(bad)
    assert {c["category_name"] for c in ctx.categories.list()} == before


def test_restore_can_recover_from_corrupt_current_database(ctx):
    good = ctx.backups.backup_now("manual")
    ctx.manager.path.write_bytes(b"corrupted")
    ctx.backups.restore(good.path)
    assert ctx.categories.list()


def test_restore_of_old_backup_gets_new_sheets_and_settings_repaired(ctx, tmp_path):
    from openpyxl import Workbook
    old = tmp_path / "old.xlsx"
    wb = Workbook()
    wb.active.title = "Systems"
    from database import schemas
    for name, cols in schemas.SHEETS.items():
        ws = wb["Systems"] if name == "Systems" else wb.create_sheet(name)
        ws.append(cols)
    wb.save(old)
    ctx.backups.restore(old)
    assert ctx.settings.get("monitoring_interval_seconds") == 30


def test_prune_auto_keeps_newest_n_and_never_touches_manual(ctx):
    paths = []
    for i in range(4):
        paths.append(ctx.backups.backup_now("auto").path)
        time.sleep(1.05)
    manual = ctx.backups.backup_now("manual")
    removed = ctx.backups.prune_auto(keep=2)
    assert removed == 2
    left = {b.path for b in ctx.backups.list_backups()}
    assert manual.path in left and paths[-1] in left and paths[-2] in left
    assert paths[0] not in left and paths[1] not in left


def test_is_due(ctx):
    assert ctx.backups.is_due(24) is True            # no backup yet
    ctx.backups.backup_now("auto")
    assert ctx.backups.is_due(24) is False
    assert ctx.backups.is_due(0.0000001) is True


def test_validate_location(ctx, tmp_path):
    assert ctx.backups.validate_location(tmp_path / "ok") is None
    f = tmp_path / "afile"
    f.write_text("x")
    assert ctx.backups.validate_location(f) is not None
    assert ctx.backups.validate_location("") is not None


def test_check_health_reports_ok_and_problems(ctx):
    ok, msg = ctx.manager.check_health()
    assert ok and "OK" in msg
    ctx.manager.path.write_bytes(b"junk")
    ok, msg = ctx.manager.check_health()
    assert not ok and msg
    os.remove(ctx.manager.path)
    ok, msg = ctx.manager.check_health()
    assert not ok and "not found" in msg.lower()


# ---------------- new settings ----------------

def test_new_backup_settings_defaults_and_validation(ctx):
    assert ctx.settings.get("auto_backup_enabled") is True
    assert ctx.settings.get("backup_interval_hours") == 24
    assert ctx.settings.get("backup_keep_count") == 30
    with pytest.raises(ValidationError):
        ctx.settings.set("backup_interval_hours", 0)
    with pytest.raises(ValidationError):
        ctx.settings.set("backup_keep_count", 0)


def test_theme_setting_only_accepts_known_themes(ctx):
    ctx.settings.set("theme", "light")
    assert ctx.settings.get("theme") == "light"
    with pytest.raises(ValidationError):
        ctx.settings.set("theme", "neon")


# ---------------- service auto-backup ----------------

def test_service_makes_an_automatic_backup_once_when_due(qapp, ctx):
    from checkers.common import CheckResult
    from core.monitor_engine import MonitorEngine
    from core.monitor_service import MonitorService
    from core.status_manager import Status as S
    svc = MonitorService(ctx, engine=MonitorEngine(
        check_fn=lambda s, w=None: CheckResult(S.ONLINE, "PING", 1)),
        interval_fn=lambda: 0.1)
    made = []
    svc.backup_created.connect(made.append)
    svc.start()
    try:
        assert wait_for(qapp, lambda: made)
        time.sleep(0.6)                      # several more cycles
    finally:
        svc.stop()
    autos = [b for b in ctx.backups.list_backups() if b.kind == "auto"]
    assert len(autos) == 1


def test_service_skips_backup_when_disabled(qapp, ctx):
    from checkers.common import CheckResult
    from core.monitor_engine import MonitorEngine
    from core.monitor_service import MonitorService
    from core.status_manager import Status as S
    ctx.settings.set("auto_backup_enabled", False)
    svc = MonitorService(ctx, engine=MonitorEngine(
        check_fn=lambda s, w=None: CheckResult(S.ONLINE, "PING", 1)),
        interval_fn=lambda: 0.1)
    svc.start()
    time.sleep(0.5)
    svc.stop()
    assert ctx.backups.list_backups() == []


# ---------------- theme ----------------

def test_light_and_dark_stylesheets_differ_and_unknown_falls_back():
    from components.theme import build_stylesheet
    dark, light = build_stylesheet("dark"), build_stylesheet("light")
    assert dark != light
    assert build_stylesheet("nonsense") == dark


# ---------------- charts ----------------

def test_availability_chart_accepts_data_and_gaps(qapp):
    from components.charts import AvailabilityChart
    c = AvailabilityChart()
    c.set_data(["12-01", "12-02", "12-03"], [100.0, 97.5, None])
    assert c.points == [("12-01", 100.0), ("12-02", 97.5), ("12-03", None)]
    c.set_data([], [])
    assert c.points == []


# ---------------- Excel export ----------------

def _report(ctx):
    cat = ctx.categories.list()[0]["category_id"]
    s = ctx.systems.add(dict(system_name="Alpha", description="", category_id=cat,
                             address="h.local", check_type="PING", port=None,
                             health_path="", expected_status=200, timeout_seconds=5,
                             check_interval=30, is_enabled=True))["system_id"]
    now = datetime.now().replace(microsecond=0)
    rows = [dict(system_id=s, checked_at=(now - timedelta(minutes=m)).isoformat(),
                 status=st, response_ms=ms)
            for m, st, ms in ((50, "ONLINE", 10), (40, "ONLINE", 10), (30, "OFFLINE", None),
                              (20, "ONLINE", 10), (10, "ONLINE", 10))]
    cats = {c["category_id"]: c["category_name"] for c in ctx.categories.list()}
    return build_report(rows, ctx.systems.list(), cats, now - timedelta(hours=1), now, 600)


def test_export_report_writes_all_sheets_and_methodology(ctx, tmp_path):
    from core.report_export import export_report
    rep = _report(ctx)
    out = tmp_path / "out" / "report.xlsx"
    export_report(rep, out)
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Per System", "Most Unavailable",
                             "Daily Availability", "How uptime is calculated"]
    per = [[c.value for c in row] for row in wb["Per System"].iter_rows()]
    assert per[0][0] == "System" and per[1][0] == "Alpha"
    assert "monitoring was not running" in " ".join(
        str(c.value) for row in wb["How uptime is calculated"].iter_rows() for c in row)
    assert not list(out.parent.glob("*.tmp"))


def test_export_does_not_touch_the_database(ctx, tmp_path):
    from core.report_export import export_report
    rep = _report(ctx)                      # (this helper itself adds a system)
    before = ctx.manager.path.read_bytes()
    export_report(rep, tmp_path / "r.xlsx")
    assert ctx.manager.path.read_bytes() == before


def test_export_to_unwritable_location_raises_clean_error(ctx, tmp_path):
    from core.report_export import export_report
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(OSError):
        export_report(_report(ctx), blocker / "sub" / "r.xlsx")


def test_backups_are_still_found_when_the_database_is_unreadable(ctx, tmp_path):
    custom = tmp_path / "elsewhere" / "bk"
    ctx.settings.set("backup_location", str(custom))
    info = ctx.backups.backup_now("manual")
    ctx.manager.path.write_bytes(b"corrupted")             # settings can no longer be read
    assert [b.path for b in ctx.backups.list_backups()] == [info.path]
    ctx.backups.restore(info.path)
    assert ctx.settings.get("backup_location") == str(custom)


def test_unreadable_database_without_pointer_falls_back_to_default_folder(tmp_path):
    c = AppContext.create(tmp_path / "data" / "db.xlsx", base_dir=tmp_path)
    (tmp_path / "data" / "backup_location.txt").unlink(missing_ok=True)
    c.manager.path.write_bytes(b"corrupted")
    assert c.backups.location() == tmp_path / "backups"
