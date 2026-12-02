from checkers.http_checker import check_http
from checkers.common import CheckResult


def check_https(address, port=None, health_path="", expected_status=200,
                timeout=5, warn_ms=None) -> CheckResult:
    return check_http(address, port, health_path, expected_status, timeout,
                      warn_ms, scheme="https")
