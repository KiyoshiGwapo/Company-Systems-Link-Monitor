import threading

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QHBoxLayout, QLabel,
                               QPushButton)

from components.data_table import DataTable
from components.formatting import DASH, format_ms, format_ts
from core.status_manager import Status
from database.errors import DatabaseError
from Pages.base_page import BasePage

LIMIT = 1000


class MonitoringHistoryPage(BasePage):
    """Historical check results. Searches run in a worker thread so the window
    stays responsive even when the history sheet is large."""

    results_ready = Signal(int, object)   # (search sequence number, (rows, total) | Exception)

    def __init__(self, context=None, parent=None):
        super().__init__("Monitoring History",
                         "Stored check results (changes and periodic samples)", parent)
        self.ctx = context
        self._seq = 0
        self._systems: dict[str, dict] = {}
        self._categories: dict[str, str] = {}

        bar = QHBoxLayout()
        self.system_filter = QComboBox()
        self.category_filter = QComboBox()
        self.status_filter = QComboBox()
        self.status_filter.addItem("All statuses", None)
        for st in Status:
            self.status_filter.addItem(st.value, st.value)
        self.use_dates = QCheckBox("Date range")
        self.date_from = QDateEdit(QDate.currentDate().addDays(-7))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in (self.date_from, self.date_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
        self.search_btn = QPushButton("Search")
        for w in (self.system_filter, self.category_filter, self.status_filter,
                  self.use_dates, self.date_from, self.date_to, self.search_btn):
            bar.addWidget(w)
        bar.addStretch(1)
        self.root.addLayout(bar)

        self.summary = QLabel("")
        self.summary.setObjectName("MutedText")
        self.root.addWidget(self.summary)
        self.table = DataTable(["Time", "System", "Category", "Status", "Response",
                                "HTTP Code", "Error", "Method"], status_column=3)
        self.root.addWidget(self.table, 1)

        self.search_btn.clicked.connect(self.search)
        self.results_ready.connect(self._on_results)

    # ---- filters ----
    def refresh(self):
        if not self.ctx:
            return
        systems = self.ctx.systems.list()
        cats = self.ctx.categories.list()
        self._systems = {s["system_id"]: s for s in systems}
        self._categories = {c["category_id"]: c["category_name"] for c in cats}
        self._fill(self.system_filter, "All systems",
                   [(s["system_name"], s["system_id"]) for s in systems])
        self._fill(self.category_filter, "All categories",
                   [(c["category_name"], c["category_id"]) for c in cats])
        self.search()

    @staticmethod
    def _fill(combo: QComboBox, all_label: str, items):
        keep = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(all_label, None)
        for text, data in items:
            combo.addItem(text, data)
        combo.setCurrentIndex(max(combo.findData(keep), 0))
        combo.blockSignals(False)

    def _filters(self) -> dict:
        f = dict(system_id=self.system_filter.currentData(),
                 category_id=self.category_filter.currentData(),
                 status=self.status_filter.currentData(), limit=LIMIT)
        if self.use_dates.isChecked():
            f["date_from"] = self.date_from.date().toPython()
            f["date_to"] = self.date_to.date().toPython()
        return f

    # ---- searching ----
    def query_now(self):
        """Synchronous search (used by tests and small databases)."""
        self._seq += 1
        try:
            self._show(*self.ctx.history.search(**self._filters()))
        except DatabaseError as e:
            self.summary.setText(f"Could not read history: {e}")

    def search(self):
        """Asynchronous search; only the latest request's result is shown."""
        if not self.ctx:
            return
        self._seq += 1
        seq, filters = self._seq, self._filters()
        self.summary.setText("Loading…")

        def work():
            try:
                self.results_ready.emit(seq, self.ctx.history.search(**filters))
            except Exception as e:   # reported in the UI, never raised in the thread
                self.results_ready.emit(seq, e)
        threading.Thread(target=work, name="history-search", daemon=True).start()

    def _on_results(self, seq: int, payload):
        if seq != self._seq:
            return   # a newer search superseded this one
        if isinstance(payload, Exception):
            self.summary.setText(f"Could not read history: {payload}")
            return
        self._show(*payload)

    def _show(self, rows: list[dict], total: int):
        def sysname(sid):
            s = self._systems.get(sid)
            return s["system_name"] if s else sid

        def catname(sid):
            s = self._systems.get(sid)
            return self._categories.get(s["category_id"], "?") if s else DASH
        self.table.set_rows([
            [format_ts(r["checked_at"]), sysname(r["system_id"]),
             catname(r["system_id"]), r["status"], format_ms(r["response_ms"]),
             DASH if r["http_code"] is None else r["http_code"],
             r["error_message"], r["check_type"]] for r in rows])
        if not rows:
            self.summary.setText("No history records match the filters.")
        else:
            self.summary.setText(
                f"Showing {len(rows)} of {total} matching records (newest first).")
