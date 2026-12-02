"""Application constants and path resolution.

When packaged with PyInstaller the writable folders (data, backups, logs) live
next to the .exe, never inside the bundle, so they persist across updates.
"""
import sys
from pathlib import Path

APP_NAME = "Company Systems Link Monitor"
APP_EXE_NAME = "CompanySystemsMonitor"

DEFAULT_CHECK_INTERVAL_SECONDS = 30
DEFAULT_TIMEOUT_SECONDS = 5
DEFAULT_FAILURE_CONFIRMATION = 2
DEFAULT_HISTORY_RETENTION_DAYS = 90

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    BUNDLE_DIR = BASE_DIR

DATA_DIR = BASE_DIR / "data"
BACKUP_DIR = BASE_DIR / "backups"
LOG_DIR = BASE_DIR / "logs"
ASSETS_DIR = BUNDLE_DIR / "assets"
DATABASE_PATH = DATA_DIR / "company_monitor_database.xlsx"
