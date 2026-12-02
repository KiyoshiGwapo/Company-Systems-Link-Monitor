from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QVBoxLayout)

from core.validation import validate_category
from database.errors import ValidationError


class CategoryDialog(QDialog):
    def __init__(self, category: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Category" if category else "Add Category")
        self.setMinimumWidth(380)
        self.name = QLineEdit(category["category_name"] if category else "")
        self.description = QLineEdit(
            (category.get("description") or "") if category else "")
        form = QFormLayout()
        form.addRow("Category name *", self.name)
        form.addRow("Description", self.description)
        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #e74c3c;")
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.error_label)
        layout.addWidget(buttons)

    def get_data(self) -> dict:
        return {"category_name": self.name.text(),
                "description": self.description.text()}

    def _on_save(self):
        try:
            validate_category(self.get_data())
        except ValidationError as e:
            self.error_label.setText("\n".join(e.errors.values()))
            return
        self.accept()
