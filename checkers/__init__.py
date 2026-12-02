"""Checker dispatch. Every check is read-only toward the monitored system."""
from checkers.common import CheckResult, invalid
from checkers.http_checker import check_http
from checkers.https_checker import check_https
from checkers.ping_checker import check_ping
from checkers.tcp_checker import check_tcp
from core.validation import validate_address


def run_check(system: dict, warn_ms: int | None = None) -> CheckResult:
    """Run the check configured on a system record."""
    ctype = str(system.get("check_type") or "").upper()
    address = system.get("address")
    timeout = system.get("timeout_seconds") or 5
    port = system.get("port")

    if ctype not in ("HTTP", "HTTPS", "TCP", "PING"):
        return invalid(ctype or "?", "unknown check type")
    err = validate_address(address, ctype)
    if err:
        return invalid(ctype, err)

    if ctype == "HTTP":
        return check_http(address, port, system.get("health_path") or "",
                          system.get("expected_status") or 200, timeout, warn_ms)
    if ctype == "HTTPS":
        return check_https(address, port, system.get("health_path") or "",
                           system.get("expected_status") or 200, timeout, warn_ms)
    if ctype == "TCP":
        return check_tcp(address, port, timeout, warn_ms)
    return check_ping(address, timeout, warn_ms)
