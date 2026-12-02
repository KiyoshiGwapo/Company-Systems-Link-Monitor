from Pages.Dashboard.dashboard_page import DashboardPage
from Pages.System_Management.system_management_page import SystemManagementPage
from Pages.Categories.categories_page import CategoriesPage
from Pages.Live_Monitoring.live_monitoring_page import LiveMonitoringPage
from Pages.Monitoring_History.monitoring_history_page import MonitoringHistoryPage
from Pages.Reports.reports_page import ReportsPage
from Pages.Events.events_page import EventsPage
from Pages.Database_Backups.database_backups_page import DatabaseBackupsPage
from Pages.Settings.settings_page import SettingsPage

PAGES = [
    ("Dashboard", DashboardPage),
    ("System Management", SystemManagementPage),
    ("Categories / Modules", CategoriesPage),
    ("Live Monitoring", LiveMonitoringPage),
    ("Monitoring History", MonitoringHistoryPage),
    ("Reports & Analytics", ReportsPage),
    ("Events & Notifications", EventsPage),
    ("Database & Backups", DatabaseBackupsPage),
    ("Settings", SettingsPage),
]

PAGE_TITLES = [title for title, _ in PAGES]
