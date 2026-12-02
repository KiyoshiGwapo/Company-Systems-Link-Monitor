"""Decides which check results are stored, and saves them in batches.

Why not store every check: at 30 s per check, 20 systems produce ~58k rows a
day, and openpyxl needs several seconds to load/save a 100k-row sheet. A row is
stored when the status differs from the last stored one for that system, or
when `min_interval` seconds passed since the last stored row. Rows are buffered
and written in one save every `flush_interval` seconds (or when the buffer is
full), and on shutdown.
"""
import logging
import time

from database.errors import DatabaseError, ValidationError

log = logging.getLogger(__name__)


class HistoryRecorder:
    def __init__(self, repo, min_interval: float = 600, flush_interval: float = 300,
                 max_buffer: int = 500, hard_cap: int = 20000, clock=time.monotonic):
        self.repo = repo
        self.min_interval = min_interval
        self.flush_interval = flush_interval
        self.max_buffer = max_buffer
        self.hard_cap = hard_cap
        self.clock = clock
        self.dropped = 0
        self._buf: list[dict] = []
        self._last: dict[str, tuple[str, float]] = {}
        self._last_flush = clock()

    @property
    def pending(self) -> int:
        return len(self._buf)

    def offer(self, row: dict) -> bool:
        """Buffer the row if it should be stored. Returns True if buffered."""
        sid, status, now = row["system_id"], row["status"], self.clock()
        last = self._last.get(sid)
        if last and last[0] == status and now - last[1] < self.min_interval:
            return False
        self._last[sid] = (status, now)
        self._buf.append(row)
        return True

    def flush(self, force: bool = False) -> bool:
        """Write buffered rows if due. False means a write failed and the rows
        were kept for the next attempt."""
        if not self._buf:
            return True
        now = self.clock()
        due = (force or len(self._buf) >= self.max_buffer
               or now - self._last_flush >= self.flush_interval)
        if not due:
            return True
        try:
            self.repo.add_results(list(self._buf))
        except ValidationError:
            log.exception("Discarding %d history rows that failed validation",
                          len(self._buf))
            self.dropped += len(self._buf)
            self._buf.clear()
            return False
        except DatabaseError as e:
            log.warning("History not saved (%d rows kept for retry): %s",
                        len(self._buf), e)
            excess = len(self._buf) - self.hard_cap
            if excess > 0:
                del self._buf[:excess]
                self.dropped += excess
                log.error("History buffer full; dropped %d oldest rows", excess)
            return False
        self._buf.clear()
        self._last_flush = now
        return True
