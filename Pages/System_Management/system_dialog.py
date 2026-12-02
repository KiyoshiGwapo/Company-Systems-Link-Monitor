from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QLabel, QLineEdit, QSpinBox,
                               QVBoxLayout)

from core.validation import validate_system
from database.errors import ValidationError
from database.schemas import CHECK_TYPES


class SystemDialog(QDialog):
    """Add / edit form for a monitored system."""

    def __init__(self, categories: list[dict], system: dict | None = None,
                 parent=None, defaults: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Edit System" if system else "Add System")
        self.setMinimumWidth(460)

        self.name = QLineEdit()
        self.description = QLineEdit()
        self.category = QComboBox()
        for c in categories:
            self.category.addItem(c["category_name"], c["category_id"])
        self.address = QLineEdit()
        self.address.setPlaceholderText("IP, host name, or http(s):// URL")
        self.check_type = QComboBox()
        self.check_type.addItems(CHECK_TYPES)
        self.port = QLineEdit()
        self.port.setPlaceholderText("Required for TCP; optional for HTTP/HTTPS")
        self.health_path = QLineEdit()
        self.health_path.setPlaceholderText("/health (optional)")
        self.expected_status = QLineEdit("200")
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 300)
        self.timeout.setValue(5)
        self.timeout.setSuffix(" s")
        self.interval = QSpinBox()
        self.interval.setRange(5, 86400)
        self.interval.setValue(30)
        self.interval.setSuffix(" s")
        self.enabled = QCheckBox("Monitoring enabled")
        self.enabled.setChecked(True)

        form = QFormLayout()
        form.addRow("System name *", self.name)
        form.addRow("Description", self.description)
        form.addRow("Category *", self.category)
        form.addRow("IP address or URL *", self.address)
        form.addRow("Monitoring method *", self.check_type)
        form.addRow("Port", self.port)
        form.addRow("Health check path", self.health_path)
        form.addRow("Expected HTTP status", self.expected_status)
        form.addRow("Timeout", self.timeout)
        form.addRow("Check interval", self.interval)
        form.addRow("", self.enabled)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #e74c3c;")
        self.error_label.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.error_label)
        layout.addWidget(buttons)

        if defaults and not system:
            self.timeout.setValue(int(defaults.get("timeout_seconds", 5)))
            self.interval.setValue(int(defaults.get("check_interval", 30)))
        if system:
            self._fill(system)

    def _fill(self, s: dict):
        self.name.setText(s.get("system_name") or "")
        self.description.setText(s.get("description") or "")
        i = self.category.findData(s.get("category_id"))
        if i >= 0:
            self.category.setCurrentIndex(i)
        self.address.setText(s.get("address") or "")
        self.check_type.setCurrentText(s.get("check_type") or "HTTP")
        self.port.setText("" if s.get("port") is None else str(s["port"]))
        self.health_path.setText(s.get("health_path") or "")
        self.expected_status.setText(str(s.get("expected_status") or 200))
        self.timeout.setValue(int(s.get("timeout_seconds") or 5))
        self.interval.setValue(int(s.get("check_interval") or 30))
        self.enabled.setChecked(bool(s.get("is_enabled", True)))

    def get_data(self) -> dict:
        return {
            "system_name": self.name.text(),
            "description": self.description.text(),
            "category_id": self.category.currentData() or "",
            "address": self.address.text(),
            "check_type": self.check_type.currentText(),
            "port": self.port.text(),
            "health_path": self.health_path.text(),
            "expected_status": self.expected_status.text(),
            "timeout_seconds": self.timeout.value(),
            "check_interval": self.interval.value(),
            "is_enabled": self.enabled.isChecked(),
        }

    def validate(self) -> dict[str, str]:
        try:
            validate_system(self.get_data())
            return {}
        except ValidationError as e:
            return e.errors

    def _on_save(self):
        errors = self.validate()
        if errors:
            self.error_label.setText("\n".join(errors.values()))
            return
        self.accept()
