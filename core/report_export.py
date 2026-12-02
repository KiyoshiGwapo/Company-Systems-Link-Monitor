"""Export an uptime report to a standalone Excel file (never the database)."""
import os
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from core.reports import EXPLANATION, Report, format_duration


def _pct(v):
    return None if v is None else round(v, 2)


def export_report(report: Report, path) -> Path:
    path = Path(path)
    wb = Workbook()
    bold = Font(bold=True)

    ws = wb.active
    ws.title = "Summary"
    o = report.overall
    rows = [
        ("Company Systems Link Monitor: uptime report", None),
        ("Period start", report.start.strftime("%Y-%m-%d %H:%M:%S")),
        ("Period end", report.end.strftime("%Y-%m-%d %H:%M:%S")),
        ("Generated at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Overall uptime %", _pct(o.uptime_pct)),
        ("Monitored time", format_duration(o.monitored_seconds)),
        ("Total downtime", format_duration(o.down_seconds)),
        ("Total downtime (seconds)", round(o.down_seconds)),
        ("Degraded time", format_duration(o.degraded_seconds)),
        ("Average response time (ms)",
         None if o.avg_response_ms is None else round(o.avg_response_ms, 1)),
        ("Outages", o.outages),
        ("Stored check samples", o.checks),
    ]
    for r in rows:
        ws.append(list(r))
    ws["A1"].font = bold
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 24

    ws = wb.create_sheet("Per System")
    ws.append(["System", "Category", "Uptime %", "Downtime", "Downtime (seconds)",
               "Degraded time", "Average response (ms)", "Outages", "Samples"])
    for s in report.per_system:
        st = s.stats
        ws.append([s.name, s.category, _pct(st.uptime_pct),
                   format_duration(st.down_seconds), round(st.down_seconds),
                   format_duration(st.degraded_seconds),
                   None if st.avg_response_ms is None else round(st.avg_response_ms, 1),
                   st.outages, st.checks])

    ws = wb.create_sheet("Most Unavailable")
    ws.append(["Rank", "System", "Outages", "Downtime"])
    for i, s in enumerate(report.most_unavailable, 1):
        ws.append([i, s.name, s.stats.outages, format_duration(s.stats.down_seconds)])

    ws = wb.create_sheet("Daily Availability")
    ws.append(["Date", "Uptime %"])
    for day, pct in report.daily:
        ws.append([day.isoformat(), _pct(pct)])

    ws = wb.create_sheet("How uptime is calculated")
    for line in EXPLANATION.split(". "):
        ws.append([line.strip().rstrip(".") + "."])
    ws.column_dimensions["A"].width = 120

    for sheet in ("Per System", "Most Unavailable", "Daily Availability"):
        for cell in wb[sheet][1]:
            cell.font = bold
        for col in wb[sheet].columns:
            wb[sheet].column_dimensions[col[0].column_letter].width = 22

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        wb.save(tmp)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    return path
