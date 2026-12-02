class DatabaseError(Exception):
    """Base class for database problems."""


class WorkbookCorruptError(DatabaseError):
    """The workbook exists but cannot be read. It is never overwritten."""


class WorkbookUnavailableError(DatabaseError):
    """The workbook is temporarily inaccessible (e.g. open in Excel)."""


class NotFoundError(DatabaseError):
    pass


class DuplicateError(DatabaseError):
    pass


class InUseError(DatabaseError):
    """Record cannot be removed because other records reference it."""


class ValidationError(DatabaseError):
    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))


class BackupError(DatabaseError):
    """A backup could not be created, verified or restored."""
