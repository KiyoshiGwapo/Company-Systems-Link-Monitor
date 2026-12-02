"""Single serialized access point to the Excel database.

Every operation takes one process-wide lock, loads the workbook fresh from
disk, applies the change and saves atomically (temp file + replace). Monitoring
may run concurrently; database access never does.
"""
import logging
import os
import threading
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from database import schemas
from database.errors import (NotFoundError, WorkbookCorruptError,
                             WorkbookUnavailableError)
from database.workbook_initializer import (ensure_parent, new_workbook,
                                           repair_workbook)

log = logging.getLogger(__name__)

# One lock per workbook path, shared by every manager instance.
_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def _lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve()).lower()
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


class ExcelManager:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = _lock_for(self.path)

    # ---- low level ----
    def _load(self, read_only: bool = False):
        try:
            if read_only:
                return load_workbook(self.path, read_only=True, data_only=True)
            return load_workbook(self.path)
        except FileNotFoundError:
            raise WorkbookUnavailableError(f"Workbook not found: {self.path}")
        except PermissionError as e:
            raise WorkbookUnavailableError(f"Workbook is locked: {e}")
        except (BadZipFile, InvalidFileException, KeyError, ValueError) as e:
            raise WorkbookCorruptError(f"Workbook cannot be read: {e}")

    def _save(self, wb):
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            wb.save(tmp)
            os.replace(tmp, self.path)
        except PermissionError as e:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise WorkbookUnavailableError(f"Workbook is locked: {e}")

    def initialize(self):
        with self._lock:
            ensure_parent(self.path)
            if not self.path.exists():
                self._save(new_workbook())
                log.info("Created new workbook at %s", self.path)
                return
            wb = self._load()
            if repair_workbook(wb):
                self._save(wb)

    def check_health(self) -> tuple[bool, str]:
        """Cheap integrity check: file exists, opens, has every worksheet."""
        with self._lock:
            if not self.path.exists():
                return False, f"Database file not found: {self.path}"
            try:
                wb = self._load(read_only=True)
            except (WorkbookCorruptError, WorkbookUnavailableError) as e:
                return False, str(e)
            try:
                names = set(wb.sheetnames)
            finally:
                wb.close()
        missing = set(schemas.SHEETS) - names
        if missing:
            return False, "Missing worksheets: " + ", ".join(sorted(missing))
        return True, "OK"

    # ---- row helpers ----
    @staticmethod
    def _convert(column: str, value):
        if value is None or value == "":
            return None if column in schemas.INT_COLUMNS else value
        if column in schemas.BOOL_COLUMNS:
            if isinstance(value, str):
                return value.strip().lower() in ("true", "1", "yes")
            return bool(value)
        if column in schemas.INT_COLUMNS:
            try:
                return int(value)
            except (TypeError, ValueError):
                return value
        return value

    def _headers(self, ws):
        return [c.value for c in ws[1]]

    def read_rows(self, sheet: str, where=None) -> list[dict]:
        """Read a sheet. Opened read-only so only this sheet is parsed (fast even
        when the history sheet is large) and no file handle is left open.
        `where(row_dict)` filters while streaming, so unmatched rows are never kept."""
        with self._lock:
            wb = self._load(read_only=True)
            try:
                it = wb[sheet].iter_rows(values_only=True)
                headers = next(it, None) or ()
                rows = []
                for r in it:
                    if all(v is None for v in r):
                        continue
                    d = {h: self._convert(h, v) for h, v in zip(headers, r) if h}
                    if where is None or where(d):
                        rows.append(d)
                return rows
            finally:
                wb.close()

    def append_row(self, sheet: str, row: dict):
        self.append_rows(sheet, [row])

    def append_rows(self, sheet: str, rows: list[dict]):
        """Append several rows with a single save (batch write)."""
        with self._lock:
            wb = self._load()
            ws = wb[sheet]
            headers = self._headers(ws)
            for row in rows:
                ws.append([row.get(h) for h in headers])
            self._save(wb)

    def _find_row(self, ws, id_column: str, record_id: str) -> int:
        headers = self._headers(ws)
        col = headers.index(id_column) + 1
        for r in range(2, ws.max_row + 1):
            if ws.cell(row=r, column=col).value == record_id:
                return r
        raise NotFoundError(f"{sheet_label(ws)} record not found: {record_id}")

    def update_row(self, sheet: str, id_column: str, record_id: str, values: dict):
        with self._lock:
            wb = self._load()
            ws = wb[sheet]
            r = self._find_row(ws, id_column, record_id)
            for i, h in enumerate(self._headers(ws), start=1):
                if h in values:
                    ws.cell(row=r, column=i, value=values[h])
            self._save(wb)

    def upsert_rows(self, sheet: str, id_column: str, rows: list[dict]):
        """Update rows matching id_column (or append new ones), with one save."""
        with self._lock:
            wb = self._load()
            ws = wb[sheet]
            headers = self._headers(ws)
            col = headers.index(id_column) + 1
            index = {ws.cell(row=r, column=col).value: r
                     for r in range(2, ws.max_row + 1)}
            for row in rows:
                r = index.get(row[id_column])
                if r is None:
                    ws.append([row.get(h) for h in headers])
                    index[row[id_column]] = ws.max_row
                else:
                    for i, h in enumerate(headers, start=1):
                        if h in row:
                            ws.cell(row=r, column=i, value=row[h])
            self._save(wb)

    def delete_where(self, sheet: str, predicate) -> int:
        """Delete every row for which predicate(row_dict) is true, with one save.
        Returns how many rows were removed."""
        with self._lock:
            wb = self._load()
            ws = wb[sheet]
            headers = self._headers(ws)
            keep, removed = [], 0
            for r in ws.iter_rows(min_row=2, values_only=True):
                if all(v is None for v in r):
                    continue
                d = {h: self._convert(h, v) for h, v in zip(headers, r) if h}
                if predicate(d):
                    removed += 1
                else:
                    keep.append(r)
            if removed:
                ws.delete_rows(2, ws.max_row)
                for r in keep:
                    ws.append(list(r))
                self._save(wb)
            return removed

    def delete_row(self, sheet: str, id_column: str, record_id: str):
        with self._lock:
            wb = self._load()
            ws = wb[sheet]
            ws.delete_rows(self._find_row(ws, id_column, record_id))
            self._save(wb)


def sheet_label(ws) -> str:
    return ws.title
