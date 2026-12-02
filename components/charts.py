"""Charts (PyQtGraph)."""
import pyqtgraph as pg

from components.theme import get_palette
from core.status_manager import STATUS_COLORS, Status


def _bar_color(value: float | None) -> str:
    if value is None:
        return STATUS_COLORS[Status.UNKNOWN]
    if value >= 99.0:
        return STATUS_COLORS[Status.ONLINE]
    if value >= 95.0:
        return STATUS_COLORS[Status.DEGRADED]
    return STATUS_COLORS[Status.OFFLINE]


class AvailabilityChart(pg.PlotWidget):
    """Bar chart of uptime % per period. A period with no monitored time has no
    bar (it is shown as a gap, not as 0% or 100%)."""

    def __init__(self, theme: str = "dark", parent=None):
        super().__init__(parent)
        self.points: list[tuple[str, float | None]] = []
        self._bars = None
        self.setMinimumHeight(200)
        self.set_theme(theme)
        self.setMouseEnabled(False, False)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.setYRange(0, 100, padding=0)
        self.setLabel("left", "Uptime %")
        self.showGrid(y=True, alpha=0.2)

    def set_theme(self, theme: str):
        p = get_palette(theme)
        self.setBackground(p["card"])
        for axis in ("left", "bottom"):
            self.getAxis(axis).setPen(p["text_muted"])
            self.getAxis(axis).setTextPen(p["text_muted"])

    def set_data(self, labels: list[str], values: list[float | None]):
        self.points = list(zip(labels, values))
        if self._bars is not None:
            self.removeItem(self._bars)
            self._bars = None
        if not self.points:
            self.getAxis("bottom").setTicks([[]])
            return
        xs = list(range(len(values)))
        heights = [v if v is not None else 0 for v in values]
        self._bars = pg.BarGraphItem(
            x=xs, height=heights, width=0.6,
            brushes=[_bar_color(v) for v in values], pen=None)
        self.addItem(self._bars)
        step = max(1, len(labels) // 12)   # keep the axis readable for long ranges
        self.getAxis("bottom").setTicks(
            [[(i, labels[i]) for i in range(0, len(labels), step)]])
        self.setXRange(-0.6, len(values) - 0.4, padding=0)
        self.setYRange(0, 100, padding=0)
