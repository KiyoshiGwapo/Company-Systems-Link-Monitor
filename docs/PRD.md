# Product Requirements: Company Systems Link Monitor

Source of truth: `System Plan.txt`. This is a short restatement.

## Purpose
A Windows desktop app that continuously monitors the company's internal
systems (websites, IPs, servers, services, modules) from one dedicated PC and
shows whether each is ONLINE, DEGRADED, OFFLINE or UNREACHABLE.

## Users
IT staff on the monitoring PC. Single user at a time; not a multi-user server.

## Must have
- Python 3.12 only, PySide6 UI, packaged as a standalone `.exe` (PyInstaller).
- Excel `.xlsx` is the only database. No SQL, no web frontend, no Docker, no cloud.
- Works offline on the local network.
- Checks: HTTP/HTTPS (status code, response time, health path), TCP port, ping.
- Statuses: ONLINE, DEGRADED, OFFLINE, UNREACHABLE, CHECKING, DISABLED, UNKNOWN.
- Concurrent checks, default 30 s cycle, never overlapping, UI never freezes.
- Failure confirmation (default 2 consecutive failures) to reduce false alarms.
- A failed ping never alone means "application offline".
- 9 pages: Dashboard, System Management, Categories, Live Monitoring, History,
  Reports & Analytics, Events & Notifications, Database & Backups, Settings.
- History retention (default 90 days), automatic backups, Excel report export.
- System tray, configurable auto-start.

## Must not
- Modify monitored systems (checks are read-only).
- Store credentials or API keys in the workbook.
- Generate fake monitoring data.
- Use real company IPs in tests.

## Success criteria
A reliable EXE that shows real-time operational status of registered systems,
survives network drops and a locked/missing workbook, and shuts down cleanly.

## Phases
1 UI shell | 2 Excel DB + CRUD | 3 Checkers | 4 Engine + scheduler |
5 History + events | 6 Reports, backups, settings | 7 Tray, auto-start, EXE.
Progress is tracked in `TASK.md`.
