from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QMessageBox,
                               QPushButton)

from components.data_table import DataTable
from database.errors import DatabaseError
from Pages.base_page import BasePage
from Pages.System_Management.system_dialog import SystemDialog


class SystemManagementPage(BasePage):
    def __init__(self, context=None, parent=None):
        super().__init__("System Management",
                         "Register and manage monitored systems", parent)
        self.ctx = context
        self._visible: list[dict] = []

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, address or description…")
        self.category_filter = QComboBox()
        self.add_btn = QPushButton("Add System")
        self.edit_btn = QPushButton("Edit")
        self.delete_btn = QPushButton("Delete")
        self.toggle_btn = QPushButton("Enable / Disable")
        self.details_btn = QPushButton("Details")
        self.test_btn = QPushButton("Test Connection")
        self._monitor = getattr(context, "monitor", None)
        self._pending_test: str | None = None
        self.test_btn.setEnabled(self._monitor is not None)
        self.test_btn.setToolTip("Run one check now. Does not change monitoring state.")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.category_filter)
        for b in (self.add_btn, self.edit_btn, self.delete_btn, self.toggle_btn,
                  self.details_btn, self.test_btn):
            bar.addWidget(b)
        self.root.addLayout(bar)

        self.table = DataTable(["Name", "Category", "Address", "Method", "Port",
                                "Monitoring"])
        self.root.addWidget(self.table, 1)

        self.search.textChanged.connect(self.refresh_table)
        self.category_filter.currentIndexChanged.connect(self.refresh_table)
        self.add_btn.clicked.connect(self.add_system)
        self.edit_btn.clicked.connect(self.edit_selected)
        self.delete_btn.clicked.connect(self.delete_selected)
        self.toggle_btn.clicked.connect(self.toggle_selected)
        self.details_btn.clicked.connect(self.show_details)
        self.table.doubleClicked.connect(lambda *_: self.edit_selected())
        self.test_btn.clicked.connect(self.test_selected)
        if self._monitor is not None:
            self._monitor.test_finished.connect(self._on_test_finished)

        self.refresh()

    # ---- data ----
    def refresh(self):
        if not self.ctx:
            return
        current = self.category_filter.currentData()
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("All categories", None)
        for c in self.ctx.categories.list():
            self.category_filter.addItem(c["category_name"], c["category_id"])
        i = self.category_filter.findData(current)
        self.category_filter.setCurrentIndex(max(i, 0))
        self.category_filter.blockSignals(False)
        self.refresh_table()

    def _category_names(self) -> dict:
        return {c["category_id"]: c["category_name"]
                for c in self.ctx.categories.list()}

    def visible_systems(self) -> list[dict]:
        return list(self._visible)

    def refresh_table(self):
        if not self.ctx:
            return
        names = self._category_names()
        text = self.search.text().strip().lower()
        cat = self.category_filter.currentData()
        self._visible = []
        for s in self.ctx.systems.list():
            if cat and s["category_id"] != cat:
                continue
            hay = " ".join(str(s.get(k) or "") for k in
                           ("system_name", "address", "description")).lower()
            if text and text not in hay:
                continue
            self._visible.append(s)
        self.table.set_rows([
            [s["system_name"], names.get(s["category_id"], "?"), s["address"],
             s["check_type"], s["port"] or "",
             "Enabled" if s["is_enabled"] else "Disabled"]
            for s in self._visible])

    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._visible):
            return self._visible[row]
        QMessageBox.information(self, "Select a system", "Select a system first.")
        return None

    def _fail(self, e: Exception):
        QMessageBox.warning(self, "Database error", str(e))

    def _changed(self, system_id: str | None = None, recheck: bool = False):
        """Tell the monitor the registry changed so it is picked up promptly."""
        if self._monitor is None:
            return
        if recheck and system_id:
            self._monitor.reset_system(system_id)
        self._monitor.trigger_now()

    def test_selected(self):
        s = self._selected()
        if not s or self._monitor is None:
            return
        self._pending_test = s["system_id"]
        self.test_btn.setEnabled(False)
        self.test_btn.setText("Testing…")
        self._monitor.test_connection(s)

    def _on_test_finished(self, system_id: str, result):
        if system_id != self._pending_test:
            return
        self._pending_test = None
        self.test_btn.setEnabled(True)
        self.test_btn.setText("Test Connection")
        lines = [f"Status: {result.status.value}",
                 f"Response time: {result.response_ms if result.response_ms is not None else '—'} ms",
                 f"HTTP code: {result.http_code if result.http_code is not None else '—'}"]
        if result.error_message:
            lines.append(f"Detail: {result.error_message}")
        QMessageBox.information(self, "Test Connection", "\n".join(lines))

    # ---- actions ----
    def add_system(self):
        try:
            s = self.ctx.settings.get_all()
            defaults = {"timeout_seconds": s["default_timeout_seconds"],
                        "check_interval": s["monitoring_interval_seconds"]}
        except DatabaseError:
            defaults = None
        dlg = SystemDialog(self.ctx.categories.list(), parent=self, defaults=defaults)
        if dlg.exec():
            try:
                self.ctx.systems.add(dlg.get_data())
                self._changed()
            except DatabaseError as e:
                self._fail(e)
            self.refresh_table()

    def edit_selected(self):
        s = self._selected()
        if not s:
            return
        dlg = SystemDialog(self.ctx.categories.list(), s, parent=self)
        if dlg.exec():
            try:
                self.ctx.systems.update(s["system_id"], dlg.get_data())
                self._changed(s["system_id"], recheck=True)
            except DatabaseError as e:
                self._fail(e)
            self.refresh_table()

    def delete_selected(self):
        s = self._selected()
        if not s:
            return
        ok = QMessageBox.question(
            self, "Delete system",
            f"Delete '{s['system_name']}'? Its monitoring history is kept.")
        if ok == QMessageBox.Yes:
            try:
                self.ctx.systems.delete(s["system_id"])
                self._changed()
            except DatabaseError as e:
                self._fail(e)
            self.refresh_table()

    def toggle_selected(self):
        s = self._selected()
        if not s:
            return
        try:
            self.ctx.systems.set_enabled(s["system_id"], not s["is_enabled"])
            self._changed()
        except DatabaseError as e:
            self._fail(e)
        self.refresh_table()

    def show_details(self):
        s = self._selected()
        if not s:
            return
        lines = "\n".join(f"{k}: {'' if v is None else v}" for k, v in s.items())
        QMessageBox.information(self, s["system_name"], lines)
