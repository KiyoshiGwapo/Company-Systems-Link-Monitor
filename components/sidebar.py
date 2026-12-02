from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QLabel, QPushButton, QVBoxLayout, QWidget

from core.app_config import APP_NAME


class Sidebar(QWidget):
    """Vertical navigation. Emits the index of the selected page."""

    page_selected = Signal(int)

    def __init__(self, titles: list[str], parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(220)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(2)
        title = QLabel(APP_NAME)
        title.setObjectName("SidebarTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []
        for i, text in enumerate(titles):
            btn = QPushButton(text)
            btn.setObjectName("SidebarButton")
            btn.setCheckable(True)
            btn.setCursor(btn.cursor())
            self._group.addButton(btn, i)
            layout.addWidget(btn)
            self._buttons.append(btn)
        layout.addStretch(1)
        self._group.idClicked.connect(self.page_selected.emit)

    def count(self) -> int:
        return len(self._buttons)

    def current_index(self) -> int:
        return self._group.checkedId()

    def select(self, index: int):
        self._buttons[index].setChecked(True)
        self.page_selected.emit(index)
