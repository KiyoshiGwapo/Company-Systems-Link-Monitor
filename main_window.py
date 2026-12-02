from pathlib import Path

from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from components.sidebar import Sidebar
from components.tray import AppTray, make_app_icon
from core.app_config import APP_NAME, DATABASE_PATH
from core.app_context import AppContext
from core.monitor_engine import MonitorEngine
from core.monitor_service import MonitorService
from database.errors import DatabaseError
from Pages import PAGES, PAGE_TITLES


class MainWindow(QMainWindow):
    def __init__(self, database_path: Path | None = None,
                 autostart_monitoring: bool = False, check_fn=None,
                 use_tray: bool = False):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_app_icon())
        self.resize(1280, 780)
        self.setMinimumSize(900, 600)
        self._quitting = False

        self.context = AppContext.create(database_path or DATABASE_PATH)
        self.context.monitor = MonitorService(
            self.context, engine=MonitorEngine(check_fn=check_fn))

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar(PAGE_TITLES)
        self.stack = QStackedWidget()
        for _, page_cls in PAGES:
            self.stack.addWidget(page_cls(self.context))

        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.sidebar.page_selected.connect(self._show_page)
        self.sidebar.select(0)

        self.tray = AppTray(self, self.context) if use_tray else None
        self._tray_active = bool(self.tray and self.tray.available)
        if self.tray:
            self.context.monitor.events_created.connect(self.tray.notify_events)

        if autostart_monitoring:
            self.context.monitor.start()

    @property
    def tray_active(self) -> bool:
        return self._tray_active

    def _show_page(self, index: int):
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        if hasattr(page, "refresh"):
            page.refresh()

    # ---- tray / lifecycle ----
    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _minimize_to_tray(self) -> bool:
        try:
            return bool(self.context.settings.get("minimize_to_tray"))
        except DatabaseError:
            return True

    def quit_app(self, quit_application: bool = True):
        """Really exit: stop monitoring (saving buffered history) and close."""
        self._quitting = True
        self.close()
        if quit_application:
            QApplication.quit()

    def closeEvent(self, event):
        if self._tray_active and not self._quitting and self._minimize_to_tray():
            event.ignore()           # keep monitoring; the tray icon stays
            self.hide()
            if self.tray:
                self.tray.first_hide_hint()
            return
        # Stop workers safely before the window (and the app) goes away.
        self.context.monitor.stop()
        if self.tray:
            self.tray.hide()
        event.accept()
