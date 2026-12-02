from database import schemas
from database.errors import ValidationError
from database.excel_manager import ExcelManager
from database.workbook_initializer import now_iso

SHEET, KEY = "Settings", "setting_key"
THEMES = ("dark", "light")

# key -> (type, min, max); bool/str have no range.
RULES = {
    "monitoring_interval_seconds": (int, 5, 86400),
    "default_timeout_seconds": (int, 1, 300),
    "failure_confirmation_count": (int, 1, 10),
    "response_time_warning_ms": (int, 0, 600000),
    "history_retention_days": (int, 1, 3650),
    "history_record_interval_seconds": (int, 30, 86400),
    "theme": (str, None, None),
    "backup_location": (str, None, None),
    "auto_backup_enabled": (bool, None, None),
    "backup_interval_hours": (int, 1, 720),
    "backup_keep_count": (int, 1, 1000),
    "notifications_enabled": (bool, None, None),
    "minimize_to_tray": (bool, None, None),
}


class SettingsRepository:
    def __init__(self, manager: ExcelManager):
        self.m = manager

    @staticmethod
    def _coerce(key: str, value):
        if key not in RULES:
            raise ValidationError({key: "Unknown setting."})
        typ, lo, hi = RULES[key]
        try:
            if typ is bool:
                if isinstance(value, str):
                    return value.strip().lower() in ("true", "1", "yes")
                return bool(value)
            if typ is int:
                if isinstance(value, bool):
                    raise ValueError
                n = int(str(value).strip()) if not isinstance(value, int) else value
                if not lo <= n <= hi:
                    raise ValueError
                return n
            text = str(value).strip()
            if not text:
                raise ValueError
            if key == "theme" and text not in THEMES:
                raise ValidationError(
                    {key: f"Theme must be one of {', '.join(THEMES)}."})
            return text
        except (ValueError, TypeError):
            rng = f" from {lo} to {hi}" if lo is not None else ""
            raise ValidationError({key: f"Invalid value; expected {typ.__name__}{rng}."})

    def get_all(self) -> dict:
        stored = {r["setting_key"]: r["setting_value"] for r in self.m.read_rows(SHEET)}
        out = {}
        for key, default in schemas.DEFAULT_SETTINGS.items():
            try:
                out[key] = self._coerce(key, stored.get(key, default))
            except ValidationError:
                out[key] = default   # a hand-edited bad value falls back to default
        return out

    def get(self, key: str):
        return self.get_all()[key]

    def set(self, key: str, value) -> None:
        value = self._coerce(key, value)
        with self.m._lock:
            rows = {r["setting_key"] for r in self.m.read_rows(SHEET)}
            if key in rows:
                self.m.update_row(SHEET, KEY, key,
                                  {"setting_value": value, "updated_at": now_iso()})
            else:
                self.m.append_row(SHEET, {"setting_key": key, "setting_value": value,
                                          "updated_at": now_iso()})

    def set_many(self, values: dict) -> None:
        """Validate ALL values first (reporting every problem), then write them
        with a single workbook save. Nothing is written if any value is invalid."""
        clean, errors = {}, {}
        for key, value in values.items():
            try:
                clean[key] = self._coerce(key, value)
            except ValidationError as e:
                errors.update(e.errors)
        if errors:
            raise ValidationError(errors)
        ts = now_iso()
        self.m.upsert_rows(SHEET, KEY, [
            {"setting_key": k, "setting_value": v, "updated_at": ts}
            for k, v in clean.items()])

    def monitoring_config(self) -> dict:
        return self.get_all()
