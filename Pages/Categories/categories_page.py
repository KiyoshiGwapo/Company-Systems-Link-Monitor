from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPushButton

from components.data_table import DataTable
from database.errors import DatabaseError
from Pages.base_page import BasePage
from Pages.Categories.category_dialog import CategoryDialog


class CategoriesPage(BasePage):
    def __init__(self, context=None, parent=None):
        super().__init__("Categories / Modules",
                         "Organise systems into categories", parent)
        self.ctx = context
        self._rows: list[dict] = []

        bar = QHBoxLayout()
        self.add_btn = QPushButton("Add Category")
        self.edit_btn = QPushButton("Edit")
        self.delete_btn = QPushButton("Delete")
        for b in (self.add_btn, self.edit_btn, self.delete_btn):
            bar.addWidget(b)
        bar.addStretch(1)
        self.root.addLayout(bar)

        self.table = DataTable(["Category", "Description", "Systems"])
        self.root.addWidget(self.table, 1)

        self.add_btn.clicked.connect(self.add_category)
        self.edit_btn.clicked.connect(self.edit_selected)
        self.delete_btn.clicked.connect(self.delete_selected)
        self.table.doubleClicked.connect(lambda *_: self.edit_selected())
        self.refresh()

    def refresh(self):
        if not self.ctx:
            return
        counts: dict[str, int] = {}
        for s in self.ctx.systems.list():
            counts[s["category_id"]] = counts.get(s["category_id"], 0) + 1
        self._rows = self.ctx.categories.list()
        self.table.set_rows([[c["category_name"], c["description"],
                              counts.get(c["category_id"], 0)]
                             for c in self._rows])

    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            return self._rows[row]
        QMessageBox.information(self, "Select a category", "Select a category first.")
        return None

    def _fail(self, e: Exception):
        QMessageBox.warning(self, "Cannot complete", str(e))

    def add_category(self):
        dlg = CategoryDialog(parent=self)
        if dlg.exec():
            try:
                self.ctx.categories.add(dlg.get_data())
            except DatabaseError as e:
                self._fail(e)
            self.refresh()

    def edit_selected(self):
        c = self._selected()
        if not c:
            return
        dlg = CategoryDialog(c, parent=self)
        if dlg.exec():
            try:
                self.ctx.categories.update(c["category_id"], dlg.get_data())
            except DatabaseError as e:
                self._fail(e)
            self.refresh()

    def delete_selected(self):
        c = self._selected()
        if not c:
            return
        ok = QMessageBox.question(self, "Delete category",
                                  f"Delete category '{c['category_name']}'?")
        if ok == QMessageBox.Yes:
            try:
                self.ctx.categories.delete(c["category_id"])
            except DatabaseError as e:
                self._fail(e)
            self.refresh()
