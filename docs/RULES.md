# Rules

Mandatory rules, taken from section 13 of `System Plan.txt`.

1. Inspect the existing project before creating or modifying files.
2. Preserve useful existing work; never overwrite files unnecessarily.
3. Keep code modular and readable.
4. No SQL or other database engine. Excel (`openpyxl`) only.
5. No web frontend (no React, JavaScript, Node.js, browser UI).
6. Do not install unnecessary packages.
7. Never make changes to monitored company systems. Checks are read-only.
8. Never use real company IP addresses in tests unless explicitly supplied and approved.
9. Do not claim a feature is complete unless it is implemented and tested.
10. Do not create fake monitoring data that could be mistaken for real results.

## Additional project rules
- Python only; PySide6 UI; packaged with PyInstaller.
- Never store credentials or API keys in the workbook.
- Never silently delete records; never overwrite user records at startup.
- Do not assume systems answer ping.
- The UI must never freeze; stop workers safely on shutdown.
- Build phase by phase; run tests after each phase and fix before continuing.
