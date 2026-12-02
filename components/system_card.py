from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from core.status_manager import Status, STATUS_COLORS


class StatCard(QFrame):
    """Rounded summary card: a title and a large value, tinted by status."""

    def __init__(self, title: str, value: str = "0", status: Status | None = None,
                 parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumHeight(88)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)
        self._title = QLabel(title)
        self._title.setObjectName("CardTitle")
        self._value = QLabel(value)
        self._value.setObjectName("CardValue")
        if status is not None:
            self._value.setStyleSheet(f"color: {STATUS_COLORS[status]};")
        layout.addWidget(self._title)
        layout.addWidget(self._value)
        layout.addStretch(1)

    def set_value(self, value: str):
        self._value.setText(value)

    def value_text(self) -> str:
        return self._value.text()
