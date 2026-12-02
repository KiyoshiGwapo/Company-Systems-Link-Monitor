"""System tray icon, menu and desktop notifications (all local, no services)."""
from PySide6.QtCore import QObject, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from core.app_config import APP_NAME
from database.errors import DatabaseError

MAX_POPUPS_PER_BATCH = 3


def make_app_icon() -> QIcon:
    """The app icon, drawn in code so no image file has to be bundled."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        m = size * 0.04
        p.setBrush(QColor("#1e2631"))
        p.setPen(QPen(QColor("#3b82f6"), max(1.0, size * 0.05)))
        p.drawRoundedRect(QRectF(m, m, size - 2 * m, size - 2 * m), size * 0.22, size * 0.22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2ecc71"))
        d = size * 0.42
        p.drawEllipse(QRectF((size - d) / 2, (size - d) / 2, d, d))
        p.end()
        icon.addPixmap(pm)
    return icon


def notification_for(event: dict):
    """(title, message, kind) for events worth a popup, else None."""
    kinds = {"WENT_OFFLINE": ("System offline", "critical"),
             "WENT_UNREACHABLE": ("System unreachable", "critical"),
             "BECAME_DEGRADED": ("System degraded", "warning"),
             "RECOVERED": ("System recovered", "info")}
    entry = kinds.get(event.get("event_type"))
    if not entry:
        return None
    return entry[0], event.get("description", ""), entry[1]


class AppTray(QObject):
    def __init__(self, window, context):
        super().__init__(window)
        self.window = window
        self.ctx = context
        self.icon = None
        self._hint_shown = False
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        if not self.available:
            return
        self.icon = QSystemTrayIcon(make_app_icon(), self)
        self.icon.setToolTip(APP_NAME)
        menu = QMenu()
        open_a = QAction("Open", menu)
        open_a.triggered.connect(window.show_window)
        check_a = QAction("Check now", menu)
        check_a.triggered.connect(self._check_now)
        quit_a = QAction("Quit (stops monitoring)", menu)
        quit_a.triggered.connect(window.quit_app)
        for a in (open_a, check_a):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(quit_a)
        self._menu = menu                       # keep a reference alive
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._on_activated)
        self.icon.show()

    def _on_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.window.show_window()

    def _check_now(self):
        if self.ctx.monitor is not None:
            self.ctx.monitor.trigger_now()

    def _show(self, title: str, message: str, kind: str):
        if self.icon is None:
            return
        level = {"critical": QSystemTrayIcon.Critical, "warning": QSystemTrayIcon.Warning,
                 "info": QSystemTrayIcon.Information}[kind]
        self.icon.showMessage(title, message, level, 8000)

    def _notifications_enabled(self) -> bool:
        try:
            return bool(self.ctx.settings.get("notifications_enabled"))
        except DatabaseError:
            return True

    def notify_events(self, events: list[dict]):
        """Popups for new outage/recovery events, if the user wants them."""
        if not self.available or not self._notifications_enabled():
            return
        items = [n for n in map(notification_for, events) if n]
        if len(items) > MAX_POPUPS_PER_BATCH:   # avoid a popup storm
            self._show("Status changes", f"{len(items)} systems changed status. "
                       "Open the Events page for details.", "warning")
            return
        for title, message, kind in items:
            self._show(title, message, kind)

    def first_hide_hint(self):
        if not self._hint_shown:
            self._hint_shown = True
            self._show(APP_NAME, "Still monitoring in the system tray. "
                       "Right-click the icon and choose Quit to stop.", "info")

    def hide(self):
        if self.icon is not None:
            self.icon.hide()
