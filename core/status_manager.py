"""Status definitions shared by the monitoring engine and the UI."""
import threading
from enum import Enum
from typing import NamedTuple


class Status(str, Enum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    UNREACHABLE = "UNREACHABLE"
    CHECKING = "CHECKING"
    DISABLED = "DISABLED"
    UNKNOWN = "UNKNOWN"


STATUS_COLORS = {
    Status.ONLINE: "#2ecc71",       # green
    Status.OFFLINE: "#e74c3c",      # red
    Status.DEGRADED: "#f1c40f",     # yellow
    Status.UNREACHABLE: "#e67e22",  # orange (network target cannot be reached)
    Status.CHECKING: "#3498db",     # blue
    Status.UNKNOWN: "#7f8c8d",      # gray
    Status.DISABLED: "#7f8c8d",     # gray
}


class Transition(NamedTuple):
    previous: Status
    new: Status


FAILURE_STATUSES = {Status.OFFLINE, Status.UNREACHABLE}


class StatusTracker:
    """Turns raw check results into confirmed statuses.

    A failure (OFFLINE/UNREACHABLE) only becomes the confirmed status after
    `confirmation_count` consecutive failed checks. Recovery and DEGRADED are
    applied immediately. `update` returns a Transition only when the confirmed
    status actually changes, so a system that stays down never produces
    repeated transitions.
    """

    def __init__(self, confirmation_count: int = 2):
        self.confirmation_count = confirmation_count
        self._status: dict[str, Status] = {}
        self._failures: dict[str, int] = {}
        self._lock = threading.Lock()

    def current(self, system_id: str) -> Status:
        return self._status.get(system_id, Status.UNKNOWN)

    def failures(self, system_id: str) -> int:
        return self._failures.get(system_id, 0)

    def forget(self, system_id: str) -> None:
        with self._lock:
            self._status.pop(system_id, None)
            self._failures.pop(system_id, None)

    def update(self, system_id: str, raw: Status,
               confirmation_count: int | None = None) -> Transition | None:
        needed = confirmation_count or self.confirmation_count
        with self._lock:
            previous = self._status.get(system_id, Status.UNKNOWN)
            if raw == Status.UNKNOWN:
                return None
            if raw in FAILURE_STATUSES:
                n = self._failures.get(system_id, 0) + 1
                self._failures[system_id] = n
                if n < needed:
                    return None
            else:
                self._failures[system_id] = 0
            self._status[system_id] = raw
            return Transition(previous, raw) if raw != previous else None
