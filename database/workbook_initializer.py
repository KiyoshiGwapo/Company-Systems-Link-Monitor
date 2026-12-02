"""Creates the workbook on first launch and repairs structure without ever
overwriting existing user records."""
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

from database import schemas


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def new_workbook() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    ts = now_iso()
    for name, cols in schemas.SHEETS.items():
        ws = wb.create_sheet(name)
        ws.append(cols)
    from uuid import uuid4
    for cat in schemas.DEFAULT_CATEGORIES:
        wb["Categories"].append([f"CAT-{uuid4().hex[:8]}", cat, "", ts])
    for key, value in schemas.DEFAULT_SETTINGS.items():
        wb["Settings"].append([key, value, ts])
    return wb


def repair_workbook(wb: Workbook) -> bool:
    """Add missing sheets/headers/default settings. Returns True if changed."""
    changed = False
    ts = now_iso()
    for name, cols in schemas.SHEETS.items():
        if name not in wb.sheetnames:
            wb.create_sheet(name).append(cols)
            changed = True
            if name == "Settings":
                for key, value in schemas.DEFAULT_SETTINGS.items():
                    wb[name].append([key, value, ts])
            continue
        ws = wb[name]
        if ws.max_row == 1 and all(c.value is None for c in ws[1]):
            for i, col in enumerate(cols, start=1):
                ws.cell(row=1, column=i, value=col)
            changed = True
    ws = wb["Settings"]
    existing = {r[0].value for r in ws.iter_rows(min_row=2) if r[0].value}
    for key, value in schemas.DEFAULT_SETTINGS.items():
        if key not in existing:
            ws.append([key, value, ts])
            changed = True
    return changed


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
