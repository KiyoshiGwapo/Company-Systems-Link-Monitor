from __future__ import annotations
"""Records meaningful status changes as events (never one per check)."""
from uuid import uuid4

from core.status_manager import Status
from database.excel_manager import ExcelManager
from database.workbook_initializer import now_iso

SHEET = "Events"

WENT_OFFLINE = "WENT_OFFLINE"
WENT_UNREACHABLE = "WENT_UNREACHABLE"
BECAME_DEGRADED = "BECAME_DEGRADED"
RECOVERED = "RECOVERED"
MONITORING_DISABLED = "MONITORING_DISABLED"
MONITORING_ENABLED = "MONITORING_ENABLED"

OUTAGE_TYPES = (WENT_OFFLINE, WENT_UNREACHABLE, BECAME_DEGRADED, RECOVERED)
EVENT_LABELS = {
    WENT_OFFLINE: "Went offline", WENT_UNREACHABLE: "Became unreachable",
    BECAME_DEGRADED: "Became degraded", RECOVERED: "Recovered",
    MONITORING_DISABLED: "Monitoring disabled",
    MONITORING_ENABLED: "Monitoring enabled",
}
_FAULTY = (Status.OFFLINE.value, Status.UNREACHABLE.value, Status.DEGRADED.value)


class EventManager:
    def __init__(self, manager: ExcelManager):
        self.m = manager

    def record_transition(self, system_id, name, previous, new) -> dict | None:
        created = self.record_transitions([(system_id, name, previous, new)])
        return created[0] if created else None

    def record_transitions(self, items) -> list[dict]:
        """items: (system_id, system_name, previous, new). One save for all.

        An event is only created when the new status differs from the status in
        the system's most recent status event, so repeated failures, or an app
        restart while a system is still down, never create duplicates.
        """
        with self.m._lock:
            last: dict[str, dict] = {}
            for e in self.m.read_rows(SHEET):
                if e["event_type"] in OUTAGE_TYPES:
                    last[e["system_id"]] = e
            created = []
            for sid, name, prev, new in items:
                ev = self._make(sid, name, Status(prev), Status(new), last)
                if ev:
                    created.append(ev)
                    last[sid] = ev
            if created:
                self.m.append_rows(SHEET, created)
            return created

    @staticmethod
    def _make(sid, name, prev: Status, new: Status, last: dict) -> dict | None:
        if prev == new or new in (Status.UNKNOWN, Status.CHECKING, Status.DISABLED):
            return None
        last_new = (last.get(sid) or {}).get("new_status")
        if new.value == last_new:
            return None
        from_status = prev.value
        if new == Status.ONLINE:
            if prev in (Status.OFFLINE, Status.UNREACHABLE, Status.DEGRADED):
                etype = RECOVERED
            elif prev == Status.UNKNOWN and last_new in _FAULTY:
                etype, from_status = RECOVERED, last_new   # recovered across a restart
            else:
                return None
            desc = f"{name} recovered (was {from_status})"
        else:
            # the very first status of a system has no meaningful "was"
            was = "" if prev == Status.UNKNOWN else f" (was {prev.value})"
            if new == Status.OFFLINE:
                etype, desc = WENT_OFFLINE, f"{name} went offline{was}"
            elif new == Status.UNREACHABLE:
                etype, desc = WENT_UNREACHABLE, f"{name} became unreachable{was}"
            else:
                etype, desc = BECAME_DEGRADED, f"{name} became degraded{was}"
        return {"event_id": f"EVT-{uuid4().hex[:12]}", "system_id": sid,
                "event_type": etype, "previous_status": from_status,
                "new_status": new.value, "description": desc,
                "occurred_at": now_iso()}

    def record_monitoring_changed(self, system_id, name, enabled: bool) -> dict:
        etype = MONITORING_ENABLED if enabled else MONITORING_DISABLED
        ev = {"event_id": f"EVT-{uuid4().hex[:12]}", "system_id": system_id,
              "event_type": etype, "previous_status": "", "new_status": "",
              "description": f"Monitoring {'enabled' if enabled else 'disabled'} for {name}",
              "occurred_at": now_iso()}
        self.m.append_row(SHEET, ev)
        return ev

    def list(self, system_id=None, event_type=None, limit: int | None = 500) -> list[dict]:
        def match(e):
            return ((not system_id or e["system_id"] == system_id)
                    and (not event_type or e["event_type"] == event_type))
        rows = self.m.read_rows(SHEET, where=match)
        rows.reverse()                       # appended chronologically -> newest first
        rows.sort(key=lambda e: str(e["occurred_at"]), reverse=True)
        return rows[:limit] if limit else rows

    def latest_outage_events(self, n: int = 5) -> list[dict]:
        rows = [e for e in self.list(limit=None) if e["event_type"] in OUTAGE_TYPES]
        return rows[:n]
