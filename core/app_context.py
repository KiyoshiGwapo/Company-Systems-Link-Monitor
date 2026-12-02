"""Shared services handed to every page."""
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.event_manager import EventManager
from database.backup_manager import BackupManager
from database.category_repository import CategoryRepository
from database.errors import DatabaseError
from database.excel_manager import ExcelManager
from database.history_repository import HistoryRepository
from database.settings_repository import SettingsRepository
from database.system_repository import SystemRepository


@dataclass
class AppContext:
    manager: ExcelManager
    categories: CategoryRepository
    systems: SystemRepository
    settings: SettingsRepository
    history: HistoryRepository
    events: EventManager
    backups: BackupManager
    base_dir: Path
    monitor: Any = None   # MonitorService, attached by MainWindow
    autostart: Any = None  # AutoStart, attached by main.py (None = unsupported)

    @classmethod
    def create(cls, database_path: Path, base_dir: Path | None = None) -> "AppContext":
        database_path = Path(database_path)
        if base_dir is None:   # data/<file> -> app folder; anything else -> its folder
            base_dir = (database_path.parent.parent
                        if database_path.parent.name == "data" else database_path.parent)
        manager = ExcelManager(database_path)
        manager.initialize()
        events = EventManager(manager)
        settings = SettingsRepository(manager)

        # The backup folder is a setting stored INSIDE the database, so it is
        # unreadable exactly when a restore is needed. The last known location is
        # therefore also kept in a pointer file next to the database.
        pointer = database_path.parent / "backup_location.txt"

        def backup_location() -> Path:
            try:
                p = Path(settings.get("backup_location"))
            except DatabaseError:
                try:
                    saved = pointer.read_text(encoding="utf-8").strip()
                except OSError:
                    saved = ""
                return Path(saved) if saved else base_dir / "backups"
            loc = p if p.is_absolute() else base_dir / p
            try:
                if not pointer.exists() or pointer.read_text(encoding="utf-8").strip() != str(loc):
                    pointer.write_text(str(loc), encoding="utf-8")
            except OSError:
                pass
            return loc
        return cls(manager, CategoryRepository(manager),
                   SystemRepository(manager, events), settings,
                   HistoryRepository(manager), events,
                   BackupManager(manager, backup_location), base_dir)
