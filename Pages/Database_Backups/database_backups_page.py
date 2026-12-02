from datetime import datetime

from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton

from components.data_table import DataTable
from database.errors import DatabaseError
from Pages.base_page import BasePage


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


class DatabaseBackupsPage(BasePage):
    def __init__(self, context=None, parent=None):
        super().__init__("Database & Backups",
                         "The Excel database, its status and its backups", parent)
        self.ctx = context
        self._backups: list = []

        self.path_label = QLabel("")
        self.status_label = QLabel("")
        self.last_backup_label = QLabel("")
        self.location_label = QLabel("")
        for lbl in (self.path_label, self.status_label, self.last_backup_label,
                    self.location_label):
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(lbl.textInteractionFlags()
                                        | lbl.textInteractionFlags().TextSelectableByMouse)
            self.root.addWidget(lbl)

        bar = QHBoxLayout()
        self.backup_btn = QPushButton("Back Up Now")
        self.restore_btn = QPushButton("Restore Selected…")
        bar.addWidget(self.backup_btn)
        bar.addWidget(self.restore_btn)
        bar.addStretch(1)
        self.root.addLayout(bar)

        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        self.root.addWidget(self.message_label)

        history = QLabel("Backup history")
        history.setObjectName("SectionTitle")
        self.root.addWidget(history)
        self.table = DataTable(["Created", "File", "Type", "Size"])
        self.root.addWidget(self.table, 1)

        self.backup_btn.clicked.connect(self.backup_now)
        self.restore_btn.clicked.connect(self.restore_selected)
        monitor = getattr(context, "monitor", None)
        if monitor is not None:
            # bound method of a QObject: delivered on the GUI thread, and
            # disconnected automatically when the page is destroyed
            monitor.backup_created.connect(self._on_backup_created)

    def _on_backup_created(self, _info):
        self.refresh()

    def refresh(self):
        if not self.ctx:
            return
        m = self.ctx.manager
        self.path_label.setText(f"Database file: {m.path}")
        ok, msg = m.check_health()
        if ok:
            st = m.path.stat()
            self.status_label.setText(
                f"Status: OK — {human_size(st.st_size)}, last modified "
                f"{datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M:%S}")
        else:
            self.status_label.setText(f"Status: PROBLEM — {msg}")
        self.location_label.setText(
            f"Backup location: {self.ctx.backups.location()}  (change it in Settings)")
        self._backups = self.ctx.backups.list_backups()
        last = self.ctx.backups.last_backup()
        self.last_backup_label.setText(
            "Last successful backup: No backup yet" if not last else
            f"Last successful backup: {last.created_at:%Y-%m-%d %H:%M:%S} "
            f"({last.kind}, {human_size(last.size)})")
        self.table.set_rows([[f"{b.created_at:%Y-%m-%d %H:%M:%S}", b.name, b.kind,
                              human_size(b.size)] for b in self._backups])
        self.restore_btn.setEnabled(bool(self._backups))

    def backup_now(self):
        try:
            info = self.ctx.backups.backup_now("manual")
            self.message_label.setText(f"Backup created: {info.name}")
        except DatabaseError as e:
            self.message_label.setText(f"Backup failed: {e}")
        self.refresh()

    def restore_selected(self):
        row = self.table.currentRow()
        if not 0 <= row < len(self._backups):
            self.message_label.setText("Select a backup first.")
            return
        info = self._backups[row]
        answer = QMessageBox.question(
            self, "Restore backup",
            f"Replace the current database with {info.name}?\n\n"
            "The current database is saved first as a 'pre-restore' backup. "
            "Changes made since this backup was taken will be lost from the "
            "active database.")
        if answer != QMessageBox.Yes:
            return
        try:
            safety = self.ctx.backups.restore(info.path)
            self.message_label.setText(
                f"Restored from {info.name}."
                + (f" The previous database was saved as {safety.name}." if safety else ""))
            if self.ctx.monitor is not None:
                self.ctx.monitor.trigger_now()
        except DatabaseError as e:
            self.message_label.setText(f"Restore failed: {e}")
        self.refresh()
