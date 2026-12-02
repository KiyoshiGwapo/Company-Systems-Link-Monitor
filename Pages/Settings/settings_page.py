from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QWidget)

from components.theme import apply_theme
from core.autostart import AutoStartError
from database.errors import DatabaseError, ValidationError
from database.settings_repository import RULES, THEMES
from Pages.base_page import BasePage

# (key, label, section)
FIELDS = [
    ("monitoring_interval_seconds", "Monitoring interval (seconds)", "Monitoring"),
    ("default_timeout_seconds", "Default timeout for new systems (seconds)", "Monitoring"),
    ("failure_confirmation_count", "Failed checks before a failure is confirmed", "Monitoring"),
    ("response_time_warning_ms", "Slow-response warning threshold (ms, 0 = off)", "Monitoring"),
    ("history_retention_days", "Keep history for (days)", "History"),
    ("history_record_interval_seconds", "Store an unchanged result every (seconds)", "History"),
    ("backup_location", "Backup folder", "Backups"),
    ("auto_backup_enabled", "Automatic backups", "Backups"),
    ("backup_interval_hours", "Back up every (hours)", "Backups"),
    ("backup_keep_count", "Keep this many automatic backups", "Backups"),
    ("theme", "Theme", "Appearance"),
    ("notifications_enabled", "Notify on outages and recoveries", "Notifications"),
    ("minimize_to_tray", "Closing the window keeps monitoring running in the tray",
     "Startup & tray"),
    ("auto_start", "Start automatically when I sign in to Windows", "Startup & tray"),
]

# Not stored in the workbook: the source of truth is the Windows Run key.
NON_SETTINGS = {"auto_start"}


class SettingsPage(BasePage):
    def __init__(self, context=None, parent=None):
        super().__init__("Settings", "Monitoring, history, backups and appearance", parent)
        self.ctx = context
        self.fields: dict[str, QWidget] = {}

        form = QFormLayout()
        form.setVerticalSpacing(10)
        section = None
        for key, label, sec in FIELDS:
            if sec != section:
                section = sec
                title = QLabel(sec)
                title.setObjectName("SectionTitle")
                form.addRow(title)
            form.addRow(label, self._make(key))
        self.root.addLayout(form)

        note = QLabel("Interval, timeout and confirmation changes apply from the next "
                      "monitoring cycle. Desktop notifications arrive with the system "
                      "tray; this preference is stored now.")
        note.setObjectName("MutedText")
        note.setWordWrap(True)
        self.root.addWidget(note)

        row = QHBoxLayout()
        self.save_btn = QPushButton("Save settings")
        self.save_btn.clicked.connect(self.save)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        self.root.addLayout(row)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.root.addWidget(self.status_label)
        self.root.addStretch(1)

    # ---- widgets ----
    def _make(self, key: str) -> QWidget:
        if key in NON_SETTINGS:
            w = QCheckBox()
            self.fields[key] = w
            return w
        typ, lo, hi = RULES[key]
        if typ is bool:
            w = QCheckBox()
        elif typ is int:
            w = QSpinBox()
            w.setRange(lo, hi)
        elif key == "theme":
            w = QComboBox()
            w.addItems(THEMES)
        else:
            w = QLineEdit()
        self.fields[key] = w
        if key == "backup_location":
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            browse = QPushButton("Browse…")
            browse.clicked.connect(self._browse)
            h.addWidget(w, 1)
            h.addWidget(browse)
            return box
        return w

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Choose backup folder",
                                             self.fields["backup_location"].text())
        if d:
            self.fields["backup_location"].setText(d)

    def get_field(self, key: str):
        w = self.fields[key]
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QSpinBox):
            return w.value()
        if isinstance(w, QComboBox):
            return w.currentText()
        return w.text().strip()

    def set_field(self, key: str, value):
        w = self.fields[key]
        if isinstance(w, QCheckBox):
            w.setChecked(bool(value))
        elif isinstance(w, QSpinBox):
            w.setValue(int(value))
        elif isinstance(w, QComboBox):
            w.setCurrentText(str(value))
        else:
            w.setText(str(value))

    # ---- load / save ----
    def refresh(self):
        if not self.ctx:
            return
        auto = getattr(self.ctx, "autostart", None)
        self.fields["auto_start"].setEnabled(auto is not None)
        self.fields["auto_start"].setChecked(bool(auto and auto.is_enabled()))
        try:
            for key, value in self.ctx.settings.get_all().items():
                if key in self.fields:
                    self.set_field(key, value)
        except DatabaseError as e:
            self.status_label.setText(f"Could not read settings: {e}")

    def save(self) -> dict:
        """Validate everything, then write it with one save. Returns {} on
        success or {setting: problem}; nothing is written on any error."""
        values = {key: self.get_field(key) for key, _, _ in FIELDS
                  if key not in NON_SETTINGS}
        errors: dict[str, str] = {}
        loc = Path(values["backup_location"] or "")
        if values["backup_location"] and not loc.is_absolute():
            loc = self.ctx.base_dir / loc
        problem = self.ctx.backups.validate_location(loc if values["backup_location"] else "")
        if problem:
            errors["backup_location"] = problem
        try:
            if not errors:
                self.ctx.settings.set_many(values)
        except ValidationError as e:
            errors.update(e.errors)
        except DatabaseError as e:
            errors["database"] = str(e)
        if errors:
            self.status_label.setText("Not saved: " + "; ".join(errors.values()))
            return errors
        apply_theme(values["theme"])
        auto = getattr(self.ctx, "autostart", None)
        if auto is not None:
            want = self.get_field("auto_start")
            try:
                if want != auto.is_enabled():
                    auto.enable() if want else auto.disable()
            except AutoStartError as e:
                self.status_label.setText(
                    f"Settings saved, but auto-start could not be changed: {e}")
                return {"auto_start": str(e)}
        self.status_label.setText("Settings saved.")
        return {}
