"""Only one copy of the monitor may run: two copies would both check systems and
both write the workbook (the write lock is per process)."""
from pathlib import Path

from PySide6.QtCore import QLockFile


class SingleInstance:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = QLockFile(str(self.path))

    def acquire(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return True   # cannot create the folder: do not block startup over it
        return self._lock.tryLock(0)

    def release(self) -> None:
        self._lock.unlock()
