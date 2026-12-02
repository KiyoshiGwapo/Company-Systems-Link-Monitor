# Security

## Principles
- **Read-only monitoring.** HTTP checks send a single GET, TCP checks only
  open and close a connection, ping sends one echo request. Nothing is written
  to monitored systems.
- **No secrets stored.** The workbook never holds credentials or API keys.
  (Authenticated health checks are out of scope.)
- **Local only.** No cloud, no telemetry, no outbound calls except to the
  systems the user registers.

## Input handling
- All addresses, ports, timeouts and settings are validated before use or storage.
- Ping rejects addresses beginning with `-` and runs without a shell
  (argument list), so input cannot become a command-line option or injected command.
- Invalid configuration yields UNKNOWN rather than an exception or outage.

## Known trade-offs
- **TLS certificates are not verified** during HTTPS checks (internal systems
  commonly use self-signed certs). A check proves the service responds, not that
  its certificate is trusted. Certificate-expiry monitoring is not included.
- **The workbook is not encrypted.** Protect the monitoring PC and `data/`
  with Windows file permissions. It lists internal hostnames and IPs.

## Data integrity
- Atomic saves (temp file + replace); a corrupt workbook is never overwritten.
- Single serialized writer; automatic backups arrive in Phase 6.
- Logs go to `logs/` next to the app and should not contain secrets.

## Backups and exports
Backups and Excel reports contain the same internal host names and IPs as the database and are not
encrypted. Keep the backup folder on the monitoring PC (or an access-controlled location) and treat
exported reports as internal documents.

## Startup and instances
- Auto-start writes one value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (current user
  only, no admin rights) and can be switched off in Settings.
- A lock file prevents two copies from writing the workbook at once.
- The EXE is not code-signed, so Windows SmartScreen may warn on first run. Sign it with a company
  certificate if policy requires.

## Deployment
Run the EXE under a normal user account; no admin rights are required.
