from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel

from components.data_table import DataTable
from components.formatting import DASH, format_ts
from core.event_manager import EVENT_LABELS
from database.errors import DatabaseError
from Pages.base_page import BasePage


class EventsPage(BasePage):
    """Status changes only: one event per outage/recovery, never one per check."""

    def __init__(self, context=None, parent=None):
        super().__init__("Events & Notifications",
                         "Outages, recoveries and monitoring changes", parent)
        self.ctx = context
        self._names: dict[str, str] = {}

        bar = QHBoxLayout()
        self.type_filter = QComboBox()
        self.type_filter.addItem("All events", None)
        for key, label in EVENT_LABELS.items():
            self.type_filter.addItem(label, key)
        bar.addWidget(self.type_filter)
        bar.addStretch(1)
        self.root.addLayout(bar)

        self.empty_label = QLabel("")
        self.empty_label.setObjectName("MutedText")
        self.root.addWidget(self.empty_label)
        self.table = DataTable(["Time", "System", "Event", "From", "To",
                                "Description"])
        self.root.addWidget(self.table, 1)

        self.type_filter.currentIndexChanged.connect(self.refresh_table)
        monitor = getattr(context, "monitor", None)
        if monitor is not None:
            monitor.events_changed.connect(self.refresh)

    def refresh(self):
        if not self.ctx:
            return
        try:
            self._names = {s["system_id"]: s["system_name"]
                           for s in self.ctx.systems.list()}
        except DatabaseError:
            pass
        self.refresh_table()

    def refresh_table(self):
        if not self.ctx:
            return
        try:
            events = self.ctx.events.list(event_type=self.type_filter.currentData(),
                                          limit=500)
        except DatabaseError as e:
            self.empty_label.setText(f"Could not read events: {e}")
            return
        self.table.set_rows([
            [format_ts(e["occurred_at"]), self._names.get(e["system_id"], e["system_id"]),
             EVENT_LABELS.get(e["event_type"], e["event_type"]),
             e["previous_status"] or DASH, e["new_status"] or DASH, e["description"]]
            for e in events])
        self.empty_label.setText("" if events else "No events recorded yet.")
