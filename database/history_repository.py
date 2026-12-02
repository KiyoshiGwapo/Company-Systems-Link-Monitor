from datetime import date, datetime, timedelta
from uuid import uuid4

from core.status_manager import Status
from database.errors import ValidationError
from database.excel_manager import ExcelManager
from database.schemas import CHECK_TYPES
from database.workbook_initializer import now_iso

SHEET = "Monitoring_History"
_STATUSES = {s.value for s in Status}


def _bound(value, end: bool) -> str | None:
    """Normalise a date/datetime/ISO string to an ISO string for comparison.
    A plain date means the whole day (start or end depending on `end`)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, date):
        return f"{value.isoformat()}T23:59:59" if end else f"{value.isoformat()}T00:00:00"
    return str(value)


class HistoryRepository:
    def __init__(self, manager: ExcelManager):
        self.m = manager

    # ---- writing ----
    @staticmethod
    def _clean(r: dict) -> dict:
        errors = {}
        sid = str(r.get("system_id") or "").strip()
        if not sid:
            errors["system_id"] = "required"
        status = str(r.get("status") or "").strip()
        if status not in _STATUSES:
            errors["status"] = f"must be one of {sorted(_STATUSES)}"
        ctype = str(r.get("check_type") or "").strip().upper()
        if ctype and ctype not in CHECK_TYPES:
            errors["check_type"] = "unknown check type"
        at = r.get("checked_at") or now_iso()
        try:
            datetime.fromisoformat(str(at))
        except ValueError:
            errors["checked_at"] = "not an ISO date-time"
        out = {}
        for k in ("response_ms", "http_code"):
            v = r.get(k)
            try:
                out[k] = None if v in (None, "") else int(v)
            except (TypeError, ValueError):
                errors[k] = "must be a whole number"
        if errors:
            raise ValidationError(errors)
        return {"history_id": f"H-{uuid4().hex[:12]}", "system_id": sid,
                "checked_at": str(at), "status": status,
                "error_message": str(r.get("error_message") or "")[:500],
                "check_type": ctype, **out}

    def add_results(self, rows: list[dict]) -> int:
        """Validate everything first, then write all rows with a single save."""
        if not rows:
            return 0
        clean = [self._clean(r) for r in rows]
        self.m.append_rows(SHEET, clean)
        return len(clean)

    # ---- reading ----
    def _matcher(self, system_id, category_id, status, date_from, date_to):
        ids = None
        if system_id:
            ids = {system_id} if isinstance(system_id, str) else set(system_id)
        if category_id:
            in_cat = {s["system_id"] for s in self.m.read_rows("Systems")
                      if s["category_id"] == category_id}
            ids = in_cat if ids is None else ids & in_cat
        lo, hi = _bound(date_from, False), _bound(date_to, True)

        def match(r):
            if ids is not None and r["system_id"] not in ids:
                return False
            if status and r["status"] != status:
                return False
            at = str(r["checked_at"])
            return not ((lo and at < lo) or (hi and at > hi))
        return match

    def search(self, system_id=None, category_id=None, status=None,
               date_from=None, date_to=None, limit: int | None = 1000):
        """Return (newest-first rows limited to `limit`, total matching rows)."""
        match = self._matcher(system_id, category_id, status, date_from, date_to)
        rows = self.m.read_rows(SHEET, where=match)
        # Rows are stored chronologically. Reverse first so that rows sharing a
        # timestamp (1 s resolution) stay newest-stored-first after the stable sort.
        rows.reverse()
        rows.sort(key=lambda r: str(r["checked_at"]), reverse=True)
        return (rows[:limit] if limit else rows), len(rows)

    def query(self, **filters) -> list[dict]:
        return self.search(**filters)[0]

    def count(self, **filters) -> int:
        return self.search(limit=1, **filters)[1]

    # ---- retention ----
    def prune(self, retention_days: int, now: datetime | None = None) -> int:
        """Delete rows older than the retention period. Returns rows removed.
        This is the configured retention policy, never done implicitly."""
        if retention_days < 1:
            raise ValidationError({"retention_days": "must be at least 1"})
        cutoff = ((now or datetime.now()) - timedelta(days=retention_days)
                  ).replace(microsecond=0).isoformat()
        return self.m.delete_where(SHEET, lambda r: str(r["checked_at"]) < cutoff)
