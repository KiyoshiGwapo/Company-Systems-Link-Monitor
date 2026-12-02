"""Backups and restore of the Excel database."""
import logging
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from database import schemas
from database.errors import BackupError, WorkbookUnavailableError

log = logging.getLogger(__name__)

KINDS = ("auto", "manual", "pre-restore")
PREFIX = "company_monitor_database_"
_NAME = re.compile(
    r"^" + PREFIX + r"(\d{8}_\d{6})_(auto|manual|pre-restore)(?:_(\d+))?\.xlsx$")


@dataclass
class BackupInfo:
    path: Path
    kind: str
    created_at: datetime
    size: int

    @property
    def name(self) -> str:
        return self.path.name


class BackupManager:
    def __init__(self, manager, location_fn):
        self.m = manager
        self._location_fn = location_fn

    def location(self) -> Path:
        return Path(self._location_fn())

    # ---- helpers ----
    @staticmethod
    def _verify(path: Path, required) -> None:
        try:
            wb = load_workbook(path, read_only=True)
        except Exception as e:   # zip/xml/IO errors all mean "not a usable workbook"
            raise BackupError(f"Not a readable Excel workbook: {path.name} ({e})")
        try:
            missing = set(required) - set(wb.sheetnames)
        finally:
            wb.close()
        if missing:
            raise BackupError(
                f"Workbook {path.name} is missing worksheets: {', '.join(sorted(missing))}")

    def validate_location(self, path) -> str | None:
        """Return a problem description, or None if backups can be written there."""
        if path is None or not str(path).strip():
            return "Backup location is required."
        p = Path(path)
        try:
            if p.exists() and not p.is_dir():
                return "Backup location is a file, not a folder."
            p.mkdir(parents=True, exist_ok=True)
            probe = p / ".write_test.tmp"
            probe.write_text("ok")
            probe.unlink()
        except OSError as e:
            return f"Cannot write to this location: {e}"
        return None

    # ---- create ----
    def backup_now(self, kind: str = "manual", verify: bool = True) -> BackupInfo:
        if kind not in KINDS:
            raise ValueError(f"unknown backup kind: {kind}")
        with self.m._lock:
            src = self.m.path
            if not src.exists():
                raise WorkbookUnavailableError(f"Database not found: {src}")
            loc = self.location()
            try:
                loc.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise BackupError(f"Cannot create backup folder {loc}: {e}")
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            dest, n = loc / f"{PREFIX}{stamp}_{kind}.xlsx", 1
            while dest.exists():
                n += 1
                dest = loc / f"{PREFIX}{stamp}_{kind}_{n}.xlsx"
            # leading dot + .xlsx: openpyxl needs the extension, and list_backups ignores it
            tmp = dest.with_name("." + dest.name + ".partial.xlsx")
            try:
                shutil.copy2(src, tmp)
                if verify:
                    self._verify(tmp, schemas.SHEETS)
                os.replace(tmp, dest)
            except BackupError:
                tmp.unlink(missing_ok=True)
                raise
            except OSError as e:
                tmp.unlink(missing_ok=True)
                raise BackupError(f"Backup failed: {e}")
        log.info("Backup created: %s", dest)
        return self._info(dest)

    # ---- inspect ----
    @staticmethod
    def _info(path: Path) -> BackupInfo | None:
        m = _NAME.match(path.name)
        if not m:
            return None
        return BackupInfo(path, m.group(2),
                          datetime.strptime(m.group(1), "%Y%m%d_%H%M%S"),
                          path.stat().st_size)

    def list_backups(self) -> list[BackupInfo]:
        loc = self.location()
        if not loc.is_dir():
            return []
        infos = [i for p in loc.iterdir() if p.is_file() and (i := self._info(p))]
        infos.sort(key=lambda i: (i.created_at, i.path.stat().st_mtime_ns), reverse=True)
        return infos

    def last_backup(self) -> BackupInfo | None:
        """Most recent real backup (safety copies made before a restore don't count)."""
        return next((b for b in self.list_backups() if b.kind != "pre-restore"), None)

    def is_due(self, interval_hours: float) -> bool:
        last = self.last_backup()
        return last is None or (datetime.now() - last.created_at).total_seconds() \
            >= interval_hours * 3600

    # ---- maintenance ----
    def prune_auto(self, keep: int) -> int:
        """Remove the oldest AUTOMATIC backups beyond `keep`. Manual and
        pre-restore backups are never removed automatically."""
        autos = [b for b in self.list_backups() if b.kind == "auto"]
        removed = 0
        for b in autos[keep:]:
            try:
                b.path.unlink()
                removed += 1
            except OSError as e:
                log.warning("Could not remove old backup %s: %s", b.path, e)
        if removed:
            log.info("Removed %d old automatic backups", removed)
        return removed

    # ---- restore ----
    def restore(self, backup_path) -> BackupInfo | None:
        """Replace the database with a backup. The current database is first
        saved as a 'pre-restore' backup (even if it is corrupt)."""
        src = Path(backup_path)
        self._verify(src, {"Systems", "Categories"})
        with self.m._lock:
            safety = None
            if self.m.path.exists():
                safety = self.backup_now("pre-restore", verify=False)
            tmp = self.m.path.with_name("." + self.m.path.name + ".restore.xlsx")
            try:
                shutil.copy2(src, tmp)
                os.replace(tmp, self.m.path)
            except PermissionError as e:
                tmp.unlink(missing_ok=True)
                raise WorkbookUnavailableError(f"Database is locked: {e}")
            except OSError as e:
                tmp.unlink(missing_ok=True)
                raise BackupError(f"Restore failed: {e}")
            self.m.initialize()   # add anything newer than the backup knew about
        log.info("Database restored from %s", src)
        return safety
