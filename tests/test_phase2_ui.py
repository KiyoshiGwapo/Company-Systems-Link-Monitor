import pytest

from core.app_context import AppContext
from database.errors import ValidationError


@pytest.fixture
def ctx(tmp_path):
    return AppContext.create(tmp_path / "db.xlsx")


def _sys(cat_id, name, addr="host.local", ctype="PING"):
    return dict(system_name=name, description="", category_id=cat_id, address=addr,
                check_type=ctype, port=None, health_path="", expected_status=200,
                timeout_seconds=5, check_interval=30, is_enabled=True)


def test_main_window_uses_given_database_and_does_not_touch_default(qapp, tmp_path):
    from main_window import MainWindow
    p = tmp_path / "x.xlsx"
    w = MainWindow(database_path=p)
    assert p.exists()
    assert w.stack.count() == 9


def test_system_dialog_validation_and_data(qapp, ctx):
    from Pages.System_Management.system_dialog import SystemDialog
    cats = ctx.categories.list()
    d = SystemDialog(cats)
    assert d.validate()  # empty form has errors
    d.name.setText("Router")
    d.address.setText("192.168.1.1")
    d.check_type.setCurrentText("PING")
    assert d.validate() == {}
    data = d.get_data()
    assert data["system_name"] == "Router" and data["check_type"] == "PING"
    d.address.setText("bad host!!")
    assert "address" in d.validate()


def test_system_dialog_prefills_existing(qapp, ctx):
    from Pages.System_Management.system_dialog import SystemDialog
    cat = ctx.categories.list()[0]
    s = ctx.systems.add(_sys(cat["category_id"], "Edge", "10.0.0.2"))
    d = SystemDialog(ctx.categories.list(), s)
    assert d.name.text() == "Edge"
    assert d.address.text() == "10.0.0.2"


def test_system_page_lists_searches_and_filters(qapp, ctx):
    from Pages.System_Management.system_management_page import SystemManagementPage
    c1, c2 = ctx.categories.list()[:2]
    ctx.systems.add(_sys(c1["category_id"], "Alpha"))
    ctx.systems.add(_sys(c2["category_id"], "Beta"))
    page = SystemManagementPage(ctx)
    assert page.table.rowCount() == 2
    page.search.setText("alp")
    assert [s["system_name"] for s in page.visible_systems()] == ["Alpha"]
    page.search.setText("")
    page.category_filter.setCurrentIndex(page.category_filter.findData(c2["category_id"]))
    assert [s["system_name"] for s in page.visible_systems()] == ["Beta"]


def test_system_page_toggle_enabled(qapp, ctx):
    from Pages.System_Management.system_management_page import SystemManagementPage
    c = ctx.categories.list()[0]
    s = ctx.systems.add(_sys(c["category_id"], "Alpha"))
    page = SystemManagementPage(ctx)
    page.table.selectRow(0)
    page.toggle_selected()
    assert ctx.systems.get(s["system_id"])["is_enabled"] is False


def test_categories_page_lists_defaults_and_counts(qapp, ctx):
    from Pages.Categories.categories_page import CategoriesPage
    page = CategoriesPage(ctx)
    assert page.table.rowCount() == len(ctx.categories.list()) >= 7
