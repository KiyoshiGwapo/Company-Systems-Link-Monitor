from uuid import uuid4

from core.validation import validate_system
from database.errors import NotFoundError, ValidationError
from database.excel_manager import ExcelManager
from database.workbook_initializer import now_iso

SHEET, ID = "Systems", "system_id"


class SystemRepository:
    def __init__(self, manager: ExcelManager, events=None):
        self.m = manager
        self.events = events   # optional EventManager: records enable/disable

    def list(self) -> list[dict]:
        return self.m.read_rows(SHEET)

    def get(self, system_id: str) -> dict:
        for s in self.list():
            if s[ID] == system_id:
                return s
        raise NotFoundError(f"System not found: {system_id}")

    def _require_category(self, category_id: str):
        ids = {c["category_id"] for c in self.m.read_rows("Categories")}
        if category_id not in ids:
            raise ValidationError({"category_id": "Category does not exist."})

    def add(self, data: dict) -> dict:
        clean = validate_system(data)
        with self.m._lock:
            self._require_category(clean["category_id"])
            ts = now_iso()
            row = {ID: f"SYS-{uuid4().hex[:8]}", **clean,
                   "created_at": ts, "updated_at": ts}
            self.m.append_row(SHEET, row)
        return row

    def update(self, system_id: str, data: dict) -> dict:
        clean = validate_system(data)
        with self.m._lock:
            old = self.get(system_id)
            self._require_category(clean["category_id"])
            self.m.update_row(SHEET, ID, system_id,
                              {**clean, "updated_at": now_iso()})
            if self.events and bool(old["is_enabled"]) != clean["is_enabled"]:
                self.events.record_monitoring_changed(
                    system_id, clean["system_name"], clean["is_enabled"])
        return self.get(system_id)

    def set_enabled(self, system_id: str, enabled: bool):
        with self.m._lock:
            old = self.get(system_id)
            self.m.update_row(SHEET, ID, system_id,
                              {"is_enabled": bool(enabled), "updated_at": now_iso()})
            if self.events and bool(old["is_enabled"]) != bool(enabled):
                self.events.record_monitoring_changed(
                    system_id, old["system_name"], bool(enabled))

    def delete(self, system_id: str):
        with self.m._lock:
            self.get(system_id)
            self.m.delete_row(SHEET, ID, system_id)
