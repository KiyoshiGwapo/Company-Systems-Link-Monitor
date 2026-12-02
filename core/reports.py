"""Uptime and availability calculations.

HOW UPTIME IS CALCULATED
------------------------
History is sampled: a row is stored when a system's status changes, and at least
every `history_record_interval_seconds` (default 600 s) while monitoring runs. So
each row describes the state of a system from its timestamp until the next row.

* A row is trusted for at most `max_extend` = record interval + 60 s. If the next
  row is later than that, monitoring was not running (the PC was off, the app was
  closed, or monitoring was disabled) and that gap is EXCLUDED: it counts neither
  as up nor as down.
* Up = ONLINE or DEGRADED (the service responds). DEGRADED time is also reported
  separately. Down = OFFLINE or UNREACHABLE. UNKNOWN, CHECKING and DISABLED are
  not monitored time.
* Uptime % = up time / (up time + down time). With no monitored time there is no
  percentage (shown as a dash), never 0% or 100%.
* Total downtime = time spent in OFFLINE or UNREACHABLE.
* Average response time = mean of the stored response times of ONLINE/DEGRADED rows.
  Stored rows are samples, so this is an average of samples, not of every check.
* An outage = a run of down rows starting inside the period.
* History rows hold the raw result of a check. A single failed check that was never
  confirmed (see failure confirmation) is stored but lasts only until the next check
  (about one monitoring cycle), so it adds a few seconds of downtime at most.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

UP = {"ONLINE", "DEGRADED"}
DOWN = {"OFFLINE", "UNREACHABLE"}
EXPLANATION = (
    "Uptime = time up / (time up + time down). Up means ONLINE or DEGRADED; down "
    "means OFFLINE or UNREACHABLE. Time when monitoring was not running (PC off, app "
    "closed, monitoring disabled) is excluded, not counted as down. Without any "
    "monitored time no percentage is shown. Average response time is the mean of the "
    "stored samples.")


def max_extend(record_interval: float) -> float:
    """Seconds a stored row is trusted before the gap counts as 'not monitored'."""
    return float(record_interval) + 60.0


@dataclass
class UptimeStats:
    up_seconds: float = 0.0
    down_seconds: float = 0.0
    degraded_seconds: float = 0.0
    checks: int = 0
    outages: int = 0
    response_sum: float = 0.0
    response_n: int = 0

    @property
    def monitored_seconds(self) -> float:
        return self.up_seconds + self.down_seconds

    @property
    def uptime_pct(self) -> float | None:
        m = self.monitored_seconds
        return None if m <= 0 else self.up_seconds / m * 100.0

    @property
    def avg_response_ms(self) -> float | None:
        return None if not self.response_n else self.response_sum / self.response_n

    def add(self, other: "UptimeStats") -> None:
        for f in ("up_seconds", "down_seconds", "degraded_seconds", "checks",
                  "outages", "response_sum", "response_n"):
            setattr(self, f, getattr(self, f) + getattr(other, f))


def _parse(rows) -> tuple[list, list]:
    parsed = []
    for r in rows:
        try:
            t = datetime.fromisoformat(str(r["checked_at"]))
        except (ValueError, KeyError):
            continue
        parsed.append((t, str(r["status"]), r.get("response_ms")))
    parsed.sort(key=lambda x: x[0])
    return parsed, [p[0] for p in parsed]


def _compute(parsed, times, start: datetime, end: datetime, extend: float) -> UptimeStats:
    s = UptimeStats()
    if not parsed or end <= start:
        return s
    ext = timedelta(seconds=extend)
    lo = max(bisect_left(times, start - ext) - 1, 0)
    hi = min(bisect_right(times, end) + 1, len(parsed))

    prev_down = False
    for t, status, _ in reversed(parsed[:lo]):       # state before the slice
        if status in DOWN:
            prev_down = True
            break
        if status in UP:
            break

    for i in range(lo, hi):
        t, status, ms = parsed[i]
        in_window = start <= t <= end
        if in_window:
            s.checks += 1
            if status in UP and ms is not None:
                s.response_sum += ms
                s.response_n += 1
            if status in DOWN and not prev_down:
                s.outages += 1
        if status in DOWN:
            prev_down = True
        elif status in UP:
            prev_down = False

        if status not in UP and status not in DOWN:
            continue
        seg_start = max(t, start)
        seg_end = min(t + ext, end)
        if i + 1 < len(parsed):
            seg_end = min(seg_end, parsed[i + 1][0])
        secs = (seg_end - seg_start).total_seconds()
        if secs <= 0:
            continue
        if status in UP:
            s.up_seconds += secs
            if status == "DEGRADED":
                s.degraded_seconds += secs
        else:
            s.down_seconds += secs
    return s


def compute_uptime(rows, start: datetime, end: datetime, extend: float) -> UptimeStats:
    """Uptime statistics for ONE system's history rows over [start, end]."""
    parsed, times = _parse(rows)
    return _compute(parsed, times, start, end, extend)


@dataclass
class SystemReport:
    system_id: str
    name: str
    category: str
    stats: UptimeStats


@dataclass
class Report:
    start: datetime
    end: datetime
    overall: UptimeStats
    per_system: list[SystemReport] = field(default_factory=list)
    most_unavailable: list[SystemReport] = field(default_factory=list)
    daily: list[tuple[date, float | None]] = field(default_factory=list)


def build_report(rows, systems, categories: dict, start: datetime, end: datetime,
                 record_interval: float, top_n: int = 5) -> Report:
    extend = max_extend(record_interval)
    by_system: dict[str, list] = {}
    for r in rows:
        by_system.setdefault(r["system_id"], []).append(r)
    info = {s["system_id"]: s for s in systems}
    parsed = {sid: _parse(rs) for sid, rs in by_system.items()}

    per_system = []
    overall = UptimeStats()
    ids = set(by_system) | set(info)
    for sid in ids:
        p, t = parsed.get(sid, ([], []))
        stats = _compute(p, t, start, end, extend)
        s = info.get(sid)
        name = s["system_name"] if s else f"{sid} (deleted)"
        cat = categories.get(s["category_id"], "?") if s else "—"
        per_system.append(SystemReport(sid, name, cat, stats))
        overall.add(stats)

    per_system.sort(key=lambda x: (x.stats.uptime_pct is None,
                                   x.stats.uptime_pct or 0.0, x.name.lower()))
    worst = [x for x in per_system if x.stats.outages > 0]
    worst.sort(key=lambda x: (-x.stats.outages, -x.stats.down_seconds, x.name.lower()))

    daily = []
    day = start.date()
    while datetime.combine(day, datetime.min.time()) < end:
        d0 = datetime.combine(day, datetime.min.time())
        ds, de = max(start, d0), min(end, d0 + timedelta(days=1))
        total = UptimeStats()
        for sid, (p, t) in parsed.items():
            total.add(_compute(p, t, ds, de, extend))
        daily.append((day, total.uptime_pct))
        day += timedelta(days=1)
    return Report(start, end, overall, per_system, worst[:top_n], daily)


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds <= 0:
        return "0s"
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    parts = [(d, "d"), (h, "h"), (m, "m"), (s, "s")]
    return " ".join(f"{v}{u}" for v, u in parts if v)
