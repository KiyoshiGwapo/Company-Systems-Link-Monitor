# Database Setup (Excel)

File: `data/company_monitor_database.xlsx`, created automatically on first
launch. Keep it on the monitoring PC's **local drive** (not a network share).

## Worksheets
| Sheet | Columns |
|---|---|
| Systems | system_id, system_name, description, category_id, address, check_type, port, health_path, expected_status, timeout_seconds, check_interval, is_enabled, created_at, updated_at |
| Monitoring_History | history_id, system_id, checked_at, status, response_ms, http_code, error_message, check_type |
| Categories | category_id, category_name, description, created_at |
| Settings | setting_key, setting_value, updated_at |
| Events | event_id, system_id, event_type, previous_status, new_status, description, occurred_at |

## Behaviour
- First launch creates all sheets, 7 example categories and default settings.
- Later launches only add missing sheets or settings. Existing rows are never
  overwritten.
- IDs are unique: `SYS-xxxxxxxx`, `CAT-xxxxxxxx`.
- Timestamps are ISO 8601 local time. Booleans are TRUE/FALSE.
- A category cannot be deleted while systems use it.
- Corrupt workbook: the app reports it and leaves the file untouched.
- Workbook open in Excel (locked): the app reports "unavailable" and retries on
  the next operation; close Excel to continue.
- Do not edit the workbook by hand while the app is running.

## Default settings
| Key | Default |
|---|---|
| monitoring_interval_seconds | 30 |
| default_timeout_seconds | 5 |
| failure_confirmation_count | 2 |
| response_time_warning_ms | 2000 |
| history_retention_days | 90 |
| history_record_interval_seconds | 600 |
| theme | dark |
| backup_location | `backups` (relative to the app folder) |
| auto_backup_enabled | TRUE |
| backup_interval_hours | 24 |
| backup_keep_count | 30 |
| notifications_enabled | TRUE |

Allowed ranges are enforced by `database/settings_repository.py`.

## History and events
- `Monitoring_History` holds raw check results, sampled (status change or every
  `history_record_interval_seconds` per system). It is not one row per check.
- Rows older than `history_retention_days` are deleted once a day (logged).
- `Events` holds status changes and monitoring enable/disable only.
- Size matters: every write rewrites the whole file. See `MEMORY.md` (scale limit).

## Rules
Never store credentials or API keys here. Never delete records silently.
Backups: see README. A restore replaces the workbook after saving the current one as
`..._pre-restore.xlsx`. `data/backup_location.txt` stores the last known backup folder so
backups can be found even when the workbook cannot be read.
