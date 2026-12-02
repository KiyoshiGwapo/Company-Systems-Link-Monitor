# Tasks

Status legend: [x] done and tested, [~] in progress, [ ] not started.

## Phase 1: UI shell
- [x] Project skeleton, main window, sidebar (9 pages)
- [x] Dark theme, StatusBadge, StatCard, DataTable
- [x] Dashboard layout (real values only, empty until data exists)

## Phase 2: Excel database
- [x] Workbook initializer (non-destructive), corrupt/locked handling
- [x] Serialized, atomic ExcelManager
- [x] System and Category CRUD, validation
- [x] System Management and Categories pages

## Phase 3: Checkers
- [x] HTTP/HTTPS (status code, time, health path, expected status, timeout)
- [x] TCP, Ping, dispatcher `run_check`
- [x] Tests with local mock servers

## Phase 4: Monitoring engine
- [x] StatusTracker (failure confirmation)
- [x] MonitorEngine (concurrent cycle), Scheduler (no overlap, 30 s)
- [x] SettingsRepository (validated)
- [x] MonitorService (Qt signals), wired to Dashboard and Live Monitoring
- [x] Test Connection button, graceful shutdown on close
- [x] End-to-end test with real checkers against local mock servers

## Phase 5: History and events
- [x] Monitoring_History: sampled, buffered batch writes, flush on shutdown, retention prune
- [x] Event manager (no duplicate outage events, restart-safe)
- [x] Enable/disable monitoring events
- [x] Monitoring History page (filters: system, category, status, date range; async)
- [x] Events page and Dashboard latest-events panel
- [x] Desktop notifications honouring `notifications_enabled` (tray)
- [ ] Decide on history storage for large databases (see MEMORY.md, scale limit)

## Phase 6: Reports, backups, settings
- [x] Uptime reports (daily/weekly/monthly, downtime, avg response, most unavailable), chart, Excel export
- [x] Backup (manual + automatic) and restore, Database & Backups page
- [x] Settings page (validated, single-save, live theme)

## Phase 7: Packaging
- [x] System tray (menu, popups for events, close-to-tray), single instance, auto-start (HKCU Run key)
- [x] `build.bat`, `CompanySystemsMonitor.spec`, `CompanySystemsMonitor.exe` (74 MB, one file), move-to-another-PC instructions
- [x] Final testing on Windows: EXE self test, clean-folder run, restart after forced kill
- [ ] Not verified: a real interactive tray icon and Windows popups (tests run offscreen), and a run on a second PC
