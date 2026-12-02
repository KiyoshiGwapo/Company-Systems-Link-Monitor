from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from components.data_table import DataTable
from components.formatting import DASH, format_ms, format_ts
from components.system_card import StatCard
from core.status_manager import Status
from database.errors import DatabaseError
from Pages.base_page import BasePage

COUNTED = (Status.ONLINE, Status.DEGRADED, Status.OFFLINE, Status.UNREACHABLE)


class DashboardPage(BasePage):
    """Dashboard. Shows real values only; zeros/dashes until monitoring runs.

    Availability = (ONLINE + DEGRADED) / systems with a known status
    (ONLINE, DEGRADED, OFFLINE, UNREACHABLE). DISABLED, UNKNOWN and CHECKING
    systems are excluded, since they have no result to judge.
    """

    def __init__(self, context=None, parent=None):
        super().__init__("Dashboard", "Live overview of all monitored systems", parent)
        self.ctx = context
        self._systems: list[dict] = []
        self._categories: dict[str, str] = {}

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {
            "total": StatCard("Total Systems", "0"),
            "online": StatCard("Online", "0", Status.ONLINE),
            "offline": StatCard("Offline", "0", Status.OFFLINE),
            "degraded": StatCard("Degraded", "0", Status.DEGRADED),
            "unreachable": StatCard("Unreachable", "0", Status.UNREACHABLE),
            "availability": StatCard("Overall Availability", DASH),
        }
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)
        self.root.addLayout(grid)

        cycle = QHBoxLayout()
        self.last_cycle = QLabel(f"Last successful cycle: {DASH}")
        self.next_cycle = QLabel(f"Next cycle: {DASH}")
        for lbl in (self.last_cycle, self.next_cycle):
            lbl.setObjectName("MutedText")
            cycle.addWidget(lbl)
        cycle.addStretch(1)
        self.root.addLayout(cycle)

        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.addWidget(self._section("Live Monitoring"))
        self.live_table = DataTable(
            ["System", "Category", "Status", "Response", "Last Checked"],
            status_column=2)
        self.live_table.setMinimumHeight(220)
        left.addWidget(self.live_table)
        body.addLayout(left, 3)

        right = QVBoxLayout()
        right.addWidget(self._section("Status by Category"))
        self.category_list = QLabel("No systems registered yet.")
        self.category_list.setObjectName("MutedText")
        self.category_list.setWordWrap(True)
        right.addWidget(self.category_list)
        right.addSpacing(8)
        right.addWidget(self._section("Latest Outage & Recovery Events"))
        self.events_list = QLabel("No events recorded yet.")
        self.events_list.setObjectName("MutedText")
        self.events_list.setWordWrap(True)
        right.addWidget(self.events_list)
        right.addStretch(1)
        body.addLayout(right, 2)
        self.root.addLayout(body, 1)

        monitor = getattr(context, "monitor", None)
        if monitor is not None:
            monitor.states_changed.connect(self.on_states)
            monitor.cycle_finished.connect(self._on_cycle_finished)
            monitor.events_changed.connect(self.refresh_events)

    @staticmethod
    def _section(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("SectionTitle")
        return lbl

    def availability_text(self) -> str:
        return self.cards["availability"].value_text()

    def refresh(self):
        if not self.ctx:
            return
        self._systems = self.ctx.systems.list()
        self._categories = {c["category_id"]: c["category_name"]
                            for c in self.ctx.categories.list()}
        monitor = getattr(self.ctx, "monitor", None)
        self.on_states(monitor.snapshot() if monitor else {})
        self.refresh_events()

    def refresh_events(self):
        """Latest outage and recovery events (not enable/disable changes)."""
        if not self.ctx:
            return
        try:
            events = self.ctx.events.latest_outage_events(5)
        except DatabaseError:
            return
        lines = [f"{format_ts(e['occurred_at'])}  {e['description']}" for e in events]
        self.events_list.setText("\n".join(lines) if lines
                                 else "No events recorded yet.")

    def _on_cycle_finished(self, summary):
        self.last_cycle.setText(
            f"Last successful cycle: {format_ts(summary.finished_at)}")
        nxt = self.ctx.monitor.next_run_at
        self.next_cycle.setText(
            f"Next cycle: {nxt.strftime('%H:%M:%S') if nxt else DASH}")

    def on_states(self, states: dict):
        if not self.ctx:
            return
        if any(sid not in {s["system_id"] for s in self._systems} for sid in states):
            self.refresh_systems_only()
        counts = {s: 0 for s in Status}
        per_cat: dict[str, list[int]] = {}   # category_id -> [online-ish, known]
        rows = []
        for s in self._systems:
            st = states.get(s["system_id"])
            if not s["is_enabled"]:
                status = Status.DISABLED
            else:
                status = st.status if st else Status.UNKNOWN
            counts[status] += 1
            if status in COUNTED:
                tally = per_cat.setdefault(s["category_id"], [0, 0])
                tally[1] += 1
                if status in (Status.ONLINE, Status.DEGRADED):
                    tally[0] += 1
            if s["is_enabled"]:
                rows.append([s["system_name"],
                             self._categories.get(s["category_id"], "?"),
                             status.value,
                             format_ms(st.response_ms) if st else DASH,
                             format_ts(st.last_checked) if st else DASH])

        known = sum(counts[s] for s in COUNTED)
        up = counts[Status.ONLINE] + counts[Status.DEGRADED]
        self.cards["total"].set_value(str(len(self._systems)))
        self.cards["online"].set_value(str(counts[Status.ONLINE]))
        self.cards["offline"].set_value(str(counts[Status.OFFLINE]))
        self.cards["degraded"].set_value(str(counts[Status.DEGRADED]))
        self.cards["unreachable"].set_value(str(counts[Status.UNREACHABLE]))
        self.cards["availability"].set_value(
            f"{up / known * 100:.1f}%" if known else DASH)
        self.live_table.set_rows(rows)

        lines = []
        totals: dict[str, int] = {}
        for s in self._systems:
            totals[s["category_id"]] = totals.get(s["category_id"], 0) + 1
        for cid, total in totals.items():
            ok, kn = per_cat.get(cid, [0, 0])
            lines.append(f"{self._categories.get(cid, '?')}: {ok}/{total} up"
                         + ("" if kn == total else f" ({total - kn} not checked)"))
        self.category_list.setText("\n".join(lines) if lines
                                   else "No systems registered yet.")

    def refresh_systems_only(self):
        self._systems = self.ctx.systems.list()
