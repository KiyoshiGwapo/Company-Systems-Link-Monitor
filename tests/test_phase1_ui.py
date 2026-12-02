from core.status_manager import Status, STATUS_COLORS
from core import app_config


def test_all_seven_statuses_defined_with_colors():
    names = {s.name for s in Status}
    assert names == {"ONLINE", "DEGRADED", "OFFLINE", "UNREACHABLE",
                     "CHECKING", "DISABLED", "UNKNOWN"}
    for s in Status:
        assert STATUS_COLORS[s].startswith("#")


def test_status_color_rules_from_plan():
    assert STATUS_COLORS[Status.ONLINE] != STATUS_COLORS[Status.OFFLINE]
    assert STATUS_COLORS[Status.UNKNOWN] == STATUS_COLORS[Status.DISABLED]


def test_default_interval_is_30_seconds():
    assert app_config.DEFAULT_CHECK_INTERVAL_SECONDS == 30


def test_data_dir_is_external_path():
    assert app_config.DATABASE_PATH.name == "company_monitor_database.xlsx"
    assert app_config.DATABASE_PATH.parent.name == "data"


def test_status_badge_updates(qapp):
    from components.status_badge import StatusBadge
    b = StatusBadge(Status.UNKNOWN)
    assert b.text() == "UNKNOWN"
    b.set_status(Status.ONLINE)
    assert b.text() == "ONLINE"
    assert STATUS_COLORS[Status.ONLINE] in b.styleSheet()


def test_stat_card_value(qapp):
    from components.system_card import StatCard
    c = StatCard("Online", "0", Status.ONLINE)
    c.set_value("5")
    assert c.value_text() == "5"


def test_data_table_set_rows(qapp):
    from components.data_table import DataTable
    t = DataTable(["Name", "Status"], status_column=1)
    t.set_rows([["A", "ONLINE"], ["B", "OFFLINE"]])
    assert t.rowCount() == 2
    t.set_rows([])
    assert t.rowCount() == 0


def test_sidebar_emits_page_selected(qapp):
    from components.sidebar import Sidebar
    sb = Sidebar(["One", "Two", "Three"])
    got = []
    sb.page_selected.connect(got.append)
    sb.select(2)
    assert got == [2]
    assert sb.current_index() == 2


def test_main_window_has_nine_pages_and_navigates(qapp, tmp_path):
    from main_window import MainWindow
    w = MainWindow(database_path=tmp_path / "db.xlsx")
    assert w.stack.count() == 9
    assert w.sidebar.count() == 9
    w.sidebar.select(3)
    assert w.stack.currentIndex() == 3


def test_page_titles_match_plan(qapp):
    from Pages import PAGE_TITLES
    assert PAGE_TITLES == [
        "Dashboard", "System Management", "Categories / Modules",
        "Live Monitoring", "Monitoring History", "Reports & Analytics",
        "Events & Notifications", "Database & Backups", "Settings",
    ]


def test_dashboard_shows_no_fake_data(qapp):
    from Pages.Dashboard.dashboard_page import DashboardPage
    d = DashboardPage()
    assert d.cards["total"].value_text() == "0"
    assert d.cards["online"].value_text() == "0"
    assert d.live_table.rowCount() == 0
    assert d.availability_text() == "—"
