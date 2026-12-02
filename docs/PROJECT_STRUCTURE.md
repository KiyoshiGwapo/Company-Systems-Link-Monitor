# Project Structure

```
Company Systems Link Monitor/
├── main.py                  entry point, logging, startup error dialog
├── main_window.py           window, sidebar, page stack, service wiring
├── requirements.txt  README.md  build.bat  CompanySystemsMonitor.spec
├── tools/make_icon.py       generates assets/icons/app.ico
├── System Plan.txt          original specification
├── core/
│   ├── app_config.py        constants, external data/backup/log paths
│   ├── app_context.py       repositories + monitor service handed to pages
│   ├── status_manager.py    Status enum, colours, StatusTracker
│   ├── validation.py        system/category/address validation
│   ├── monitor_engine.py    concurrent cycle, state, transitions     [Phase 4]
│   ├── scheduler.py         single-thread, non-overlapping scheduler [Phase 4]
│   ├── monitor_service.py   Qt bridge (signals) over engine+scheduler [Phase 4]
│   ├── event_manager.py     outage/recovery events                   [Phase 5]
│   ├── history_recorder.py  sampling + batched history writes        [Phase 5]
│   ├── reports.py           uptime calculation (documented rules)    [Phase 6]
│   ├── report_export.py     Excel report export                      [Phase 6]
│   ├── autostart.py         HKCU Run key start-with-Windows          [Phase 7]
│   ├── single_instance.py   one running copy (QLockFile)             [Phase 7]
│   └── selftest.py          built-in self test (used by the EXE)     [Phase 7]
├── checkers/                http, https, tcp, ping, common, run_check()
├── database/
│   ├── schemas.py  errors.py  workbook_initializer.py  excel_manager.py
│   ├── system_repository.py  category_repository.py
│   ├── settings_repository.py                                       [Phase 4]
│   ├── history_repository.py                                        [Phase 5]
│   └── backup_manager.py    verified backups, restore, pruning      [Phase 6]
├── Pages/                   one folder per page (see plan section 6)
│   └── base_page.py         shared page scaffold + placeholder
├── components/              theme, sidebar, status_badge, system_card,
│                            data_table, charts, tray, formatting
├── assets/{icons,images}/   bundled resources
├── data/  backups/  logs/   writable, external to the EXE
├── tests/                   pytest suite, one file per phase
├── docs/                    this documentation (+ superpowers/)
└── dist/                    PyInstaller output
```

`docs/superpowers/` is reserved for working notes produced by the superpowers
workflow (plans, specs). It is intentionally empty until those exist.
