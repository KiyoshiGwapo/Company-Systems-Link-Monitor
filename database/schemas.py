"""Worksheet layouts and defaults for the Excel database."""
from core import app_config

SHEETS: dict[str, list[str]] = {
    "Systems": [
        "system_id", "system_name", "description", "category_id", "address",
        "check_type", "port", "health_path", "expected_status",
        "timeout_seconds", "check_interval", "is_enabled", "created_at",
        "updated_at",
    ],
    "Monitoring_History": [
        "history_id", "system_id", "checked_at", "status", "response_ms",
        "http_code", "error_message", "check_type",
    ],
    "Categories": ["category_id", "category_name", "description", "created_at"],
    "Settings": ["setting_key", "setting_value", "updated_at"],
    "Events": [
        "event_id", "system_id", "event_type", "previous_status", "new_status",
        "description", "occurred_at",
    ],
}

CHECK_TYPES = ("HTTP", "HTTPS", "TCP", "PING")

DEFAULT_CATEGORIES = [
    "Internal Web Applications", "Production Systems", "Inventory Systems",
    "Database Servers", "File Servers", "Network Infrastructure",
    "Other Services",
]

DEFAULT_SETTINGS = {
    "monitoring_interval_seconds": app_config.DEFAULT_CHECK_INTERVAL_SECONDS,
    "default_timeout_seconds": app_config.DEFAULT_TIMEOUT_SECONDS,
    "failure_confirmation_count": app_config.DEFAULT_FAILURE_CONFIRMATION,
    "response_time_warning_ms": 2000,
    "history_retention_days": app_config.DEFAULT_HISTORY_RETENTION_DAYS,
    "history_record_interval_seconds": 600,
    "theme": "dark",
    "backup_location": "backups",   # relative paths resolve against the app folder
    "auto_backup_enabled": True,
    "backup_interval_hours": 24,
    "backup_keep_count": 30,
    "notifications_enabled": True,
    "minimize_to_tray": True,
}

BOOL_COLUMNS = {"is_enabled"}
INT_COLUMNS = {"port", "expected_status", "timeout_seconds", "check_interval",
               "http_code"}
