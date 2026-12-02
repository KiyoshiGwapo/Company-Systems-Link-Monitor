from components.data_table import DataTable
from components.formatting import DASH, format_ms, format_ts
from core.status_manager import Status
from Pages.base_page import BasePage


class LiveMonitoringPage(BasePage):
    def __init__(self, context=None, parent=None):
        super().__init__("Live Monitoring",
                         "Current status of all enabled systems", parent)
        self.ctx = context
        self._systems: list[dict] = []
        self.table = DataTable(
            ["System", "Address", "Method", "Status", "Response Time",
             "HTTP Code", "Last Checked", "Latest Error"], status_column=3)
        self.root.addWidget(self.table, 1)

        monitor = getattr(context, "monitor", None)
        if monitor is not None:
            monitor.states_changed.connect(self.on_states)

    def refresh(self):
        if not self.ctx:
            return
        self._systems = [s for s in self.ctx.systems.list() if s["is_enabled"]]
        monitor = getattr(self.ctx, "monitor", None)
        self.on_states(monitor.snapshot() if monitor else {})

    def on_states(self, states: dict):
        if not self.ctx:
            return
        known = {s["system_id"] for s in self._systems}
        if any(sid not in known for sid in states):
            self._systems = [s for s in self.ctx.systems.list() if s["is_enabled"]]
        rows = []
        for s in self._systems:
            st = states.get(s["system_id"])
            rows.append([
                s["system_name"], s["address"], s["check_type"],
                st.status.value if st else Status.UNKNOWN.value,
                format_ms(st.response_ms) if st else DASH,
                st.http_code if st and st.http_code is not None else DASH,
                format_ts(st.last_checked) if st else DASH,
                st.error_message if st else "",
            ])
        self.table.set_rows(rows)
