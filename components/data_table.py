from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from core.status_manager import Status, STATUS_COLORS


class DataTable(QTableWidget):
    """Read-only styled table. Optional status column is coloured by status."""

    def __init__(self, headers: list[str], status_column: int | None = None,
                 parent=None):
        super().__init__(0, len(headers), parent)
        self._status_column = status_column
        self.setHorizontalHeaderLabels(headers)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def set_rows(self, rows: list[list]):
        self.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                item = QTableWidgetItem("" if value is None else str(value))
                if c == self._status_column:
                    try:
                        item.setForeground(QColor(STATUS_COLORS[Status(str(value))]))
                    except ValueError:
                        pass
                    item.setTextAlignment(Qt.AlignCenter)
                self.setItem(r, c, item)
