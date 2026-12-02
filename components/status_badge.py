from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from core.status_manager import Status, STATUS_COLORS


class StatusBadge(QLabel):
    """Small rounded pill showing a status in its colour."""

    def __init__(self, status: Status = Status.UNKNOWN, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.set_status(status)

    def set_status(self, status: Status):
        status = Status(status)
        color = STATUS_COLORS[status]
        self.setText(status.value)
        self.setStyleSheet(
            f"background-color: {color}26; color: {color};"
            f" border: 1px solid {color}; border-radius: 9px;"
            " padding: 2px 10px; font-size: 11px; font-weight: 600;"
        )
