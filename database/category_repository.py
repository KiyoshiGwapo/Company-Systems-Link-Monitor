from uuid import uuid4

from core.validation import validate_category
from database.errors import DuplicateError, InUseError, NotFoundError
from database.excel_manager import ExcelManager
from database.workbook_initializer import now_iso

SHEET, ID = "Categories", "category_id"


class CategoryRepository:
    def __init__(self, manager: ExcelManager):
        self.m = manager

    def list(self) -> list[dict]:
        return self.m.read_rows(SHEET)

    def get(self, category_id: str) -> dict:
        for c in self.list():
            if c[ID] == category_id:
                return c
        raise NotFoundError(f"Category not found: {category_id}")

    def _check_unique(self, name: str, ignore_id: str | None = None):
        for c in self.list():
            if c[ID] != ignore_id and (c["category_name"] or "").lower() == name.lower():
                raise DuplicateError(f"Category already exists: {name}")

    def add(self, data: dict) -> dict:
        clean = validate_category(data)
        with self.m._lock:
            self._check_unique(clean["category_name"])
            row = {ID: f"CAT-{uuid4().hex[:8]}", **clean, "created_at": now_iso()}
            self.m.append_row(SHEET, row)
        return row

    def update(self, category_id: str, data: dict) -> dict:
        clean = validate_category(data)
        with self.m._lock:
            self.get(category_id)
            self._check_unique(clean["category_name"], ignore_id=category_id)
            self.m.update_row(SHEET, ID, category_id, clean)
        return self.get(category_id)

    def delete(self, category_id: str):
        with self.m._lock:
            self.get(category_id)
            used = [s for s in self.m.read_rows("Systems")
                    if s["category_id"] == category_id]
            if used:
                raise InUseError(
                    f"Category is used by {len(used)} system(s). "
                    "Move or delete them first.")
            self.m.delete_row(SHEET, ID, category_id)
