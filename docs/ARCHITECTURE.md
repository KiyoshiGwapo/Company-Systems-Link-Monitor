# Architecture

```
PySide6 UI (main thread)
  MainWindow -> Sidebar + QStackedWidget -> Pages/*
        ^ Qt signals (queued across threads)
MonitorService (QObject)               core/monitor_service.py   [Phase 4]
  Scheduler (one background thread)    core/scheduler.py
    -> MonitorEngine.run_cycle()       core/monitor_engine.py
         ThreadPoolExecutor (concurrent checks)
           -> checkers.run_check()     checkers/*
         StatusTracker (confirmation)  core/status_manager.py
        |
Repositories (systems, categories, settings, history)   database/*
        |
ExcelManager: one lock, load -> change -> atomic save   database/excel_manager.py
        |
data/company_monitor_database.xlsx  (external, local drive)
```

## Key decisions
- **Concurrent checks, serialized writes.** Checks run in a thread pool; every
  workbook access goes through one per-path lock. Saves write a temp file then
  `os.replace`, so a crash never leaves a half-written workbook.
- **No overlapping cycles.** A single scheduler thread runs cycles one after
  another; `trigger_now()` is refused while a cycle is running.
- **UI never blocks.** All network work runs off the main thread; results reach
  the UI through Qt signals.
- **Checkers are pure and read-only.** `run_check(system)` returns a
  `CheckResult`; it never raises for network problems.
- **Failure confirmation lives in `StatusTracker`.** Raw results are separate
  from the confirmed status shown to users.
- **Pages get an `AppContext`** (repositories, settings, monitor service) instead
  of reaching for globals.

## Status mapping
| Situation | Status |
|---|---|
| Responds and passes health check | ONLINE |
| Responds, wrong status code (non-5xx) or slower than threshold | DEGRADED |
| HTTP 5xx, connection refused, connection reset, TLS error | OFFLINE |
| Timeout, DNS failure, no route, no ICMP reply | UNREACHABLE |
| Invalid configuration (cannot run the check) | UNKNOWN |

## Packaging
Writable folders (`data`, `backups`, `logs`) are resolved next to the `.exe`
(`core/app_config.py`), never inside the PyInstaller bundle.
