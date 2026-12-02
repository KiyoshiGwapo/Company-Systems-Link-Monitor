# Development Guide

## Setup
```
python --version          # 3.12
pip install -r requirements.txt
python main.py
```

## Tests
```
python -m pytest tests -q
```
Tests set `QT_QPA_PLATFORM=offscreen` (see `tests/conftest.py`). They use
temporary workbooks and local mock servers only. Never point a test at a real
company system. Use RFC 5737 addresses (`192.0.2.x`) or `*.invalid` names for
"unreachable" cases.

## Workflow (per phase, from the plan)
1. Write tests first and watch them fail.
2. Implement until they pass.
3. Run the whole suite; fix regressions before continuing.
4. Update `README.md` and `docs/TASK.md`.
5. Summarise what is done and what remains.

## Conventions
- Modular: one responsibility per file, as in `PROJECT_STRUCTURE.md`.
- Pages take `(context=None, parent=None)` and expose `refresh()` if they show data.
- Network and disk work never runs on the UI thread.
- Workbook access only through `ExcelManager` / repositories.
- Validate at the boundary (`core/validation.py`); checkers treat bad config as
  UNKNOWN, never as an outage.
- No SQL, no web frontend, no unnecessary packages.

## Known platform notes
- Windows retries a closed loopback port for about 2 s before reporting
  "connection refused". With a timeout under about 2 s a closed local port can
  appear as a timeout (UNREACHABLE). On a LAN the refusal is immediate.
- `ping` exit code 0 does not prove a reply (Windows returns 0 for
  "Destination host unreachable"); a reply is detected by `TTL=`.

## Build
`build.bat` = install requirements, run tests, generate icon, PyInstaller
(`CompanySystemsMonitor.spec`), then self-test the built EXE. Output:
`dist\CompanySystemsMonitor.exe`. The data folder stays external.
Never run tests or the app against the real `data\` folder by accident: tests use temp folders, and
the real workbook is created the first time `main.py` or the EXE runs.

## Qt and threads
- Connect service signals to **bound methods of QObjects** so they are delivered on the GUI thread and
  disconnected when the object is destroyed (not to lambdas).
- Never create or destroy widgets off the GUI thread. In tests the autouse fixture in `conftest.py`
  runs the garbage collector on the GUI thread after each test for this reason.
