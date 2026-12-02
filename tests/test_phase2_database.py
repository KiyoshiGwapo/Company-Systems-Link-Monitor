import threading

import pytest
from openpyxl import Workbook, load_workbook

from database import schemas
from database.errors import (DuplicateError, InUseError, NotFoundError,
                             ValidationError, WorkbookCorruptError,
                             WorkbookUnavailableError)
from database.excel_manager import ExcelManager
from database.category_repository import CategoryRepository
from database.system_repository import SystemRepository


@pytest.fixture
def manager(tmp_path):
    m = ExcelManager(tmp_path / "data" / "company_monitor_database.xlsx")
    m.initialize()
    return m


@pytest.fixture
def cats(manager):
    return CategoryRepository(manager)


@pytest.fixture
def systems(manager):
    return SystemRepository(manager)


def valid_system(category_id, **over):
    d = dict(system_name="Intranet", description="Portal", category_id=category_id,
             address="intranet.local", check_type="HTTP", port=8080,
             health_path="/health", expected_status=200, timeout_seconds=5,
             check_interval=30, is_enabled=True)
    d.update(over)
    return d


# ---------- workbook initialization ----------

def test_initialize_creates_workbook_with_all_sheets_and_headers(manager):
    wb = load_workbook(manager.path)
    assert set(wb.sheetnames) == set(schemas.SHEETS)
    for name, cols in schemas.SHEETS.items():
        assert [c.value for c in wb[name][1]][:len(cols)] == cols


def test_initialize_is_idempotent_and_never_overwrites_user_rows(manager, cats):
    cat = cats.add({"category_name": "Mine", "description": "x"})
    manager.initialize()
    manager.initialize()
    assert any(c["category_id"] == cat["category_id"] for c in cats.list())


def test_initialize_adds_missing_sheet_keeping_existing_data(tmp_path):
    p = tmp_path / "db.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Categories"
    ws.append(schemas.SHEETS["Categories"])
    ws.append(["CAT-keep", "Keep Me", "", "2026-01-01T00:00:00"])
    wb.save(p)
    m = ExcelManager(p)
    m.initialize()
    assert set(load_workbook(p).sheetnames) == set(schemas.SHEETS)
    assert CategoryRepository(m).get("CAT-keep")["category_name"] == "Keep Me"


def test_corrupt_workbook_raises_and_is_not_overwritten(tmp_path):
    p = tmp_path / "db.xlsx"
    p.write_bytes(b"this is not an excel file")
    m = ExcelManager(p)
    with pytest.raises(WorkbookCorruptError):
        m.initialize()
    assert p.read_bytes() == b"this is not an excel file"


def test_locked_workbook_raises_unavailable(manager, monkeypatch):
    import os
    def boom(*a, **k):
        raise PermissionError("locked")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(WorkbookUnavailableError):
        manager.append_row("Categories", {"category_id": "C1", "category_name": "A"})


def test_default_settings_seeded(manager):
    rows = {r["setting_key"]: r["setting_value"] for r in manager.read_rows("Settings")}
    assert str(rows["monitoring_interval_seconds"]) == "30"
    assert str(rows["failure_confirmation_count"]) == "2"
    assert str(rows["history_retention_days"]) == "90"


# ---------- categories ----------

def test_category_crud(cats):
    c = cats.add({"category_name": "Printers", "description": "Office printers"})
    assert c["category_id"].startswith("CAT-")
    cats.update(c["category_id"], {"category_name": "Printers 2", "description": "d"})
    assert cats.get(c["category_id"])["category_name"] == "Printers 2"
    cats.delete(c["category_id"])
    with pytest.raises(NotFoundError):
        cats.get(c["category_id"])


def test_category_name_required_and_unique(cats):
    with pytest.raises(ValidationError):
        cats.add({"category_name": "  "})
    cats.add({"category_name": "Unique"})
    with pytest.raises(DuplicateError):
        cats.add({"category_name": "unique"})


def test_category_delete_blocked_when_systems_use_it(cats, systems):
    c = cats.add({"category_name": "Used"})
    systems.add(valid_system(c["category_id"]))
    with pytest.raises(InUseError):
        cats.delete(c["category_id"])


# ---------- systems ----------

def test_system_crud_and_persistence(manager, cats, systems):
    c = cats.add({"category_name": "Web"})
    s = systems.add(valid_system(c["category_id"]))
    assert s["system_id"].startswith("SYS-")
    assert s["is_enabled"] is True
    # persistence: brand-new manager/repo reads the same file
    again = SystemRepository(ExcelManager(manager.path)).get(s["system_id"])
    assert again["system_name"] == "Intranet"
    assert again["port"] == 8080
    systems.update(s["system_id"], valid_system(c["category_id"], system_name="Intranet 2"))
    assert systems.get(s["system_id"])["system_name"] == "Intranet 2"
    assert systems.get(s["system_id"])["updated_at"] >= s["updated_at"]
    systems.delete(s["system_id"])
    assert systems.list() == []


def test_set_enabled_toggles(cats, systems):
    c = cats.add({"category_name": "Web"})
    s = systems.add(valid_system(c["category_id"]))
    systems.set_enabled(s["system_id"], False)
    assert systems.get(s["system_id"])["is_enabled"] is False


def test_unknown_system_raises(systems):
    with pytest.raises(NotFoundError):
        systems.get("SYS-nope")
    with pytest.raises(NotFoundError):
        systems.delete("SYS-nope")


def test_system_requires_existing_category(systems):
    with pytest.raises(ValidationError) as e:
        systems.add(valid_system("CAT-missing"))
    assert "category_id" in e.value.errors


@pytest.mark.parametrize("over,field", [
    ({"system_name": ""}, "system_name"),
    ({"address": ""}, "address"),
    ({"address": "not a host!!"}, "address"),
    ({"address": "999.1.1.1"}, "address"),
    ({"check_type": "FTP"}, "check_type"),
    ({"port": 0}, "port"),
    ({"port": 70000}, "port"),
    ({"port": "abc"}, "port"),
    ({"check_type": "TCP", "port": None}, "port"),
    ({"expected_status": 99}, "expected_status"),
    ({"expected_status": 700}, "expected_status"),
    ({"timeout_seconds": 0}, "timeout_seconds"),
    ({"timeout_seconds": -3}, "timeout_seconds"),
    ({"check_interval": 1}, "check_interval"),
    ({"health_path": "no-slash"}, "health_path"),
    ({"check_type": "TCP", "port": 80, "address": "http://x.local"}, "address"),
])
def test_invalid_system_values_rejected(cats, systems, over, field):
    c = cats.add({"category_name": "Web"})
    with pytest.raises(ValidationError) as e:
        systems.add(valid_system(c["category_id"], **over))
    assert field in e.value.errors
    assert systems.list() == []


@pytest.mark.parametrize("addr,ctype", [
    ("192.168.1.10", "PING"), ("server-01", "TCP"), ("app.company.local", "HTTP"),
    ("https://portal.local/app", "HTTPS"), ("http://10.0.0.5:8080", "HTTP"),
])
def test_valid_addresses_accepted(cats, systems, addr, ctype):
    c = cats.add({"category_name": "X" + addr})
    port = 22 if ctype == "TCP" else None
    s = systems.add(valid_system(c["category_id"], address=addr, check_type=ctype,
                                 port=port, health_path=""))
    assert s["address"] == addr


def test_invalid_input_does_not_change_workbook(manager, cats, systems):
    c = cats.add({"category_name": "Web"})
    before = manager.read_rows("Systems")
    with pytest.raises(ValidationError):
        systems.add(valid_system(c["category_id"], port=0))
    assert manager.read_rows("Systems") == before


# ---------- serialized writes ----------

def test_concurrent_writes_are_serialized_and_lose_nothing(cats, systems):
    c = cats.add({"category_name": "Web"})
    errors = []

    def worker(i):
        try:
            systems.add(valid_system(c["category_id"], system_name=f"Sys {i}"))
        except Exception as ex:  # pragma: no cover
            errors.append(ex)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    rows = systems.list()
    assert len(rows) == 20
    assert len({r["system_id"] for r in rows}) == 20
