import threading
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout)

from components.charts import AvailabilityChart
from components.data_table import DataTable
from components.formatting import DASH
from components.system_card import StatCard
from core.report_export import export_report
from core.reports import EXPLANATION, Report, build_report, format_duration, max_extend
from database.errors import DatabaseError
from Pages.base_page import BasePage

PERIODS = [("Daily (last 24 hours)", 1), ("Weekly (last 7 days)", 7),
           ("Monthly (last 30 days)", 30)]


def _pct(v) -> str:
    return DASH if v is None else f"{v:.1f}%"


class ReportsPage(BasePage):
    """Uptime and availability reports. Computed in a worker thread."""

    results_ready = Signal(int, object)   # (sequence, Report | Exception)

    def __init__(self, context=None, parent=None):
        super().__init__("Reports & Analytics",
                         "Uptime, downtime and response times from stored history", parent)
        self.ctx = context
        self.report: Report | None = None
        self._seq = 0

        bar = QHBoxLayout()
        self.period = QComboBox()
        for text, days in PERIODS:
            self.period.addItem(text, days)
        self.refresh_btn = QPushButton("Generate")
        self.export_btn = QPushButton("Export to Excel")
        bar.addWidget(self.period)
        bar.addWidget(self.refresh_btn)
        bar.addWidget(self.export_btn)
        bar.addStretch(1)
        self.root.addLayout(bar)

        self.status_label = QLabel("")
        self.status_label.setObjectName("MutedText")
        self.status_label.setWordWrap(True)
        self.root.addWidget(self.status_label)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {"uptime": StatCard("Overall Uptime", DASH),
                      "downtime": StatCard("Total Downtime", DASH),
                      "response": StatCard("Average Response Time", DASH),
                      "outages": StatCard("Outages", DASH)}
        for i, c in enumerate(self.cards.values()):
            grid.addWidget(c, 0, i)
        self.root.addLayout(grid)

        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.addWidget(self._section("Availability by day"))
        self.chart = AvailabilityChart(self._theme())
        self.chart.setMaximumHeight(230)
        left.addWidget(self.chart)
        left.addWidget(self._section("Uptime by system"))
        self.system_table = DataTable(["System", "Category", "Uptime", "Downtime",
                                       "Avg Response", "Outages", "Samples"])
        self.system_table.setMinimumHeight(170)
        left.addWidget(self.system_table, 1)
        body.addLayout(left, 3)
        right = QVBoxLayout()
        right.addWidget(self._section("Most frequently unavailable"))
        self.worst_table = DataTable(["#", "System", "Outages", "Downtime"])
        self.worst_table.setMinimumHeight(160)
        right.addWidget(self.worst_table)
        right.addWidget(self._section("How uptime is calculated"))
        self.explanation = QLabel(EXPLANATION)
        self.explanation.setObjectName("MutedText")
        self.explanation.setWordWrap(True)
        right.addWidget(self.explanation)
        right.addStretch(1)
        body.addLayout(right, 2)
        self.root.addLayout(body, 1)

        self.refresh_btn.clicked.connect(self.refresh)
        self.period.currentIndexChanged.connect(self.refresh)
        self.export_btn.clicked.connect(self.export_clicked)
        self.results_ready.connect(self._on_results)

    @staticmethod
    def _section(text):
        lbl = QLabel(text)
        lbl.setObjectName("SectionTitle")
        return lbl

    def _theme(self) -> str:
        try:
            return self.ctx.settings.get("theme") if self.ctx else "dark"
        except DatabaseError:
            return "dark"

    # ---- computing ----
    def _compute(self, days: int) -> Report:
        end = datetime.now().replace(microsecond=0)
        start = end - timedelta(days=days)
        interval = self.ctx.settings.get("history_record_interval_seconds")
        lookback = timedelta(seconds=max_extend(interval))
        rows, _ = self.ctx.history.search(date_from=start - lookback, date_to=end,
                                          limit=None)
        cats = {c["category_id"]: c["category_name"] for c in self.ctx.categories.list()}
        return build_report(rows, self.ctx.systems.list(), cats, start, end, interval)

    def generate_now(self):
        """Synchronous (tests, small databases)."""
        self._seq += 1
        try:
            self._show(self._compute(self.period.currentData()))
        except DatabaseError as e:
            self.status_label.setText(f"Could not build the report: {e}")

    def refresh(self):
        if not self.ctx:
            return
        self._seq += 1
        seq, days = self._seq, self.period.currentData()
        self.status_label.setText("Calculating…")

        def work():
            try:
                self.results_ready.emit(seq, self._compute(days))
            except Exception as e:
                self.results_ready.emit(seq, e)
        threading.Thread(target=work, name="report", daemon=True).start()

    def _on_results(self, seq, payload):
        if seq != self._seq:
            return
        if isinstance(payload, Exception):
            self.status_label.setText(f"Could not build the report: {payload}")
            return
        self._show(payload)

    # ---- display ----
    def _show(self, rep: Report):
        self.report = rep
        o = rep.overall
        has_data = o.monitored_seconds > 0
        self.cards["uptime"].set_value(_pct(o.uptime_pct))
        self.cards["downtime"].set_value(
            format_duration(o.down_seconds) if has_data else DASH)
        self.cards["response"].set_value(
            f"{o.avg_response_ms:.0f} ms" if o.avg_response_ms is not None else DASH)
        self.cards["outages"].set_value(str(o.outages) if has_data else DASH)

        self.system_table.set_rows([
            [s.name, s.category, _pct(s.stats.uptime_pct),
             format_duration(s.stats.down_seconds) if s.stats.monitored_seconds else DASH,
             f"{s.stats.avg_response_ms:.0f} ms" if s.stats.avg_response_ms is not None else DASH,
             s.stats.outages if s.stats.monitored_seconds else DASH, s.stats.checks]
            for s in rep.per_system])
        self.worst_table.set_rows([
            [i, s.name, s.stats.outages, format_duration(s.stats.down_seconds)]
            for i, s in enumerate(rep.most_unavailable, 1)])
        self.chart.set_theme(self._theme())
        self.chart.set_data([d.strftime("%m-%d") for d, _ in rep.daily],
                            [v for _, v in rep.daily])
        self.status_label.setText(
            f"Report for {rep.start:%Y-%m-%d %H:%M} to {rep.end:%Y-%m-%d %H:%M}."
            if has_data else "No monitoring data in this period.")

    # ---- export ----
    def export_clicked(self):
        name = f"uptime_report_{datetime.now():%Y%m%d_%H%M}.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, "Export report", name,
                                              "Excel workbook (*.xlsx)")
        if path:
            self.export_to(path)

    def export_to(self, path):
        if self.report is None:
            self.status_label.setText("No report to export. Generate one first.")
            return
        try:
            export_report(self.report, Path(path))
        except OSError as e:
            self.status_label.setText(f"Could not export the report: {e}")
            return
        self.status_label.setText(f"Exported to {path}")
