# Company Systems Link Monitor

Windows desktop app (Python, PySide6) that monitors internal company systems.
Excel `.xlsx` is the only database. See `System Plan.txt` for the full spec.

## Run (development)

```
pip install -r requirements.txt
python main.py
```

## Test

```
python -m pytest tests -q
```

## Status

| Phase | Scope | State |
|-------|-------|-------|
| 1 | Main window, sidebar, dashboard layout, theme, components | Done, 11 tests passing |
| 2 | Excel database, system/category CRUD, validation | Done |
| 3 | HTTP/HTTPS/TCP/Ping checkers | Done |
| 4 | Monitoring engine, scheduler, live updates, failure confirmation | Done, 131 tests passing |
| 5 | History and events | Done, 171 tests passing |
| 6 | Reports, backups, settings | Done, 237 tests passing |
| 7 | Tray, auto-start, EXE packaging | Done (EXE built and self-tested) |

Pages not yet built (History, Reports, Events, Database & Backups, Settings) are
placeholders. Nothing shows sample data: values stay at 0 / "—" until real
checks produce results.

## Monitoring behaviour
- One cycle every 30 s (Settings: `monitoring_interval_seconds`); cycles never overlap.
- A failure is confirmed after 2 consecutive failed checks (`failure_confirmation_count`);
  recovery and DEGRADED are shown immediately.
- A system's own check interval is honoured when longer than the cycle interval.
- Dashboard availability = (ONLINE + DEGRADED) / systems with a known status;
  DISABLED, UNKNOWN and CHECKING systems are excluded.
- Test Connection runs one check without changing monitoring state.
- History: a row is stored when a system's status changes, or at most every 10 minutes
  per system (`history_record_interval_seconds`), buffered and saved in batches and on
  shutdown. Rows older than `history_retention_days` (90) are removed once a day.
- Events: one event per confirmed outage, degradation or recovery, never one per check.
  An app restart while a system is still down does not repeat the outage event.
- **Scale limit:** every Excel write rewrites the whole workbook. Measured with 100k
  history rows: reads stay fast (0.02 s), a history save takes ~12 s and editing a
  system ~26 s. 20 systems reach 100k rows in about 5 weeks at the default sampling.

## Uptime calculation (Reports & Analytics)
History is sampled, so each stored row describes a system from its timestamp until the next row.
- A row is trusted for at most (record interval + 60 s). A longer gap means monitoring was not
  running (PC off, app closed, monitoring disabled) and is **excluded**: it counts as neither up nor down.
- **Up** = ONLINE or DEGRADED. **Down** = OFFLINE or UNREACHABLE. UNKNOWN/CHECKING/DISABLED are not
  monitored time. DEGRADED time is also shown separately.
- **Uptime %** = up / (up + down). No monitored time gives a dash, never 0% or 100%.
- **Daily / Weekly / Monthly** = rolling last 24 hours / 7 days / 30 days.
- **Average response time** = mean of stored samples of responding checks.
- **Outage** = a run of down samples starting inside the period.
- Reports export to Excel (`.xlsx`) with the same explanation on its own sheet.

## Backups
- Backups are verified copies of the workbook named `company_monitor_database_<date>_<time>_<type>.xlsx`
  (`auto`, `manual`, `pre-restore`) in the backup folder (default `backups/`, configurable).
- Automatic backup runs when the last one is older than `backup_interval_hours` (24); only the oldest
  **automatic** backups beyond `backup_keep_count` (30) are removed. Manual and pre-restore backups are
  never removed automatically.
- Restore first saves the current database as a `pre-restore` backup, then replaces it. It works even if
  the current workbook is corrupt. The backup folder is also remembered in `data/backup_location.txt`
  because the setting itself lives inside the (possibly unreadable) workbook.

## System tray, auto-start, single instance
- The app shows a tray icon (Open, Check now, Quit). Closing the window keeps monitoring running in the
  tray (setting **Closing the window keeps monitoring running in the tray**, on by default). **Quit** in the
  tray menu stops monitoring and exits; buffered history is saved first.
- Outage, degraded and recovery events raise a Windows popup when **Notify on outages and recoveries** is on
  (several events at once become a single summary popup). Local only, no external service.
- **Start automatically when I sign in to Windows** (Settings) adds the app to the current user's
  `Run` key and starts it minimized in the tray. No administrator rights are needed. Monitoring only runs
  while that user is signed in, so on an unattended monitoring PC enable Windows automatic sign-in
  (or keep the user signed in and lock the screen instead of signing out).
- Only one copy can run (`data\.monitor.lock`); a second launch tells you to use the tray icon. A lock left
  by a crash or power loss is recognised as stale and ignored.

## Building the EXE
On the build PC (Python 3.12 required, only there):
```
build.bat
```
It installs the requirements, runs all tests, generates the icon, builds `dist\CompanySystemsMonitor.exe`
with PyInstaller (one file, no console), then **runs the EXE's built-in self test** (`--selftest`) and only
reports success if it passes. The self test uses a temporary database and loopback targets only.

## Moving to another PC
The EXE does not need Python or any installer.
1. Create a folder on the **local drive** of the monitoring PC, e.g. `C:\CompanySystemsMonitor`.
2. Copy `CompanySystemsMonitor.exe` into it. (To keep existing data, also copy the old PC's `data` folder, and
   optionally `backups`, next to the EXE. Close the app on the old PC first.)
3. Run the EXE. It creates `data\`, `backups\` and `logs\` next to itself on first start.
4. Allow it through Windows Defender SmartScreen if asked ("More info", then "Run anyway"): the EXE is not
   code-signed. In **Settings**, enable auto-start if wanted.
5. The monitoring PC must be able to reach the monitored systems (same network/VLAN, firewall allows
   HTTP/HTTPS/TCP to them, ICMP allowed only if you use ping checks).
Updating the app: close it (tray, Quit), replace the EXE, start it again. `data\` is never part of the EXE,
so the database and history survive updates. To move only the data, restore a backup from the
**Database & Backups** page.

Command line: `--minimized` start in the tray; `--selftest <file>` write a self-test report and exit.

See `docs/` for architecture, rules, security and the task list.
