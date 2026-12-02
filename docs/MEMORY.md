# Project Memory (decisions and lessons)

Running log so decisions are not re-litigated. Newest at the bottom.

## Decisions
- **Status mapping:** HTTP 5xx, connection refused/reset and TLS errors are
  OFFLINE; wrong non-5xx status or slow response is DEGRADED; all timeouts, DNS
  failures and no-route are UNREACHABLE (follows the plan literally).
- **Invalid configuration returns UNKNOWN**, so a typo is never reported as an outage.
- **TLS certificates are not verified** in HTTP checks: internal systems often
  use self-signed certs and the goal is reachability/health.
- **UNREACHABLE is orange** to distinguish it from OFFLINE red.
- **Deleting a system keeps its history** (never delete silently).
- **Check interval:** the scheduler ticks at the global interval (default 30 s).
  A system with a longer interval is skipped until due; a shorter one still runs
  at the global tick.
- **Dashboard availability** = (ONLINE + DEGRADED) / systems with a known
  status, excluding DISABLED, UNKNOWN and CHECKING. Final uptime rules are
  documented with the reports in Phase 6.
- **CHECKING** is shown only for a system's first check (status UNKNOWN), to
  avoid every row flashing blue each cycle.
- **Test Connection** shows the raw result and does not change monitoring state.

- **History stores raw check results**, sampled: on status change or every
  `history_record_interval_seconds` (600 s) per system. Events carry the
  confirmed transitions, so a single unconfirmed failed check appears in history
  but creates no event.
- **Events rules:** an event is created only when the confirmed status differs
  from the status in the system's latest status event. UNKNOWN to ONLINE is not
  an event unless the last event was a fault (then it is RECOVERED, across a restart).
- **Retention** (`history_retention_days`) is the one place records are removed
  automatically; it runs daily, is logged, and is user-configured.
- **Writes are buffered:** history flushes at most every 5 min (or 500 rows) and on
  shutdown; on a locked workbook rows are kept and retried (cap 20,000, oldest dropped
  and logged). Events are retried too.

- **Uptime rules** (Phase 6) are documented in `core/reports.py` and the README: gaps in
  monitoring are excluded, DEGRADED counts as up, no data shows a dash.
- **Backup folder pointer:** the backup location is a setting stored inside the workbook, which is
  unreadable exactly when a restore is needed, so it is mirrored in `data/backup_location.txt`
  (found by a failing test, not by design review).
- **Settings save** validates all values first and writes them in one workbook save; nothing is
  written if any value is invalid.
- **Bug fixed:** history rows with identical timestamps were returned oldest-first; now
  newest-stored-first (regression test added).
- **Storage question still open:** the history-in-its-own-workbook option was not chosen; Phase 6
  kept history in the main workbook per the plan. Reports read it on a background thread.

- **Packaging:** one-file EXE (74 MB), windowed, icon generated from code (`tools/make_icon.py`).
  Writable folders resolve next to the EXE (`core/app_config.py`), never inside the bundle.
- **EXE self test:** `main.py --selftest <file>` exercises workbook, checkers (loopback), report export,
  backup/restore, chart and window; `build.bat` fails unless the BUILT exe passes it.
- **Auto-start** uses HKCU Run (no admin). It is read from the registry, not stored in the workbook.
- **Single instance** via QLockFile; verified that a lock left by a killed process does not block restart.
- **Test hygiene lesson:** windows left in reference cycles were destroyed by Python's GC on a monitoring
  thread, aborting Qt at random. `tests/conftest.py` now collects on the GUI thread after each test.
- **Event wording:** a system's first status says "went offline", not "(was UNKNOWN)".

## Scale limit (measured 2026-12-02)
Excel reads of small sheets are fast because reads are read-only (0.02 s at 100k
history rows). Every write loads and saves the whole workbook:
| History rows | Save | Edit a system (2 saves) |
|---|---|---|
| 20k | ~1 s | ~3 s |
| 100k | ~12 s | ~26 s |
Sampling reaches ~100k rows for 20 systems in ~5 weeks (~260k at 90 days).
Editing a system on the UI thread then freezes the window for the duration.
Options: (a) history in its own workbook, (b) monthly archive workbooks,
(c) lower retention/raise sampling interval. Not decided yet.

## Lessons
- Windows closed-port connect retries ~2 s (see DEVELOPEMENT_GUIDE.md).
- Windows `ping` returns exit code 0 on "Destination host unreachable".
- The offscreen Qt renderer has no fonts: screenshots show boxes for text.

## Not yet done
See `TASK.md`.
