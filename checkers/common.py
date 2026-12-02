from dataclasses import dataclass

from core.status_manager import Status


@dataclass
class CheckResult:
    status: Status
    check_type: str
    response_ms: int | None = None
    http_code: int | None = None
    error_message: str = ""


def invalid(check_type: str, message: str) -> CheckResult:
    """The check could not be run because the configuration is unusable.
    UNKNOWN (not a failure) so a typo is never reported as an outage."""
    return CheckResult(Status.UNKNOWN, check_type,
                       error_message=f"Invalid configuration: {message}")


def split_host(address: str) -> str:
    """Host part of a bare address ('host' or 'host:port')."""
    address = (address or "").strip()
    if address.count(":") == 1:
        return address.split(":")[0]
    return address


def apply_threshold(result: CheckResult, warn_ms) -> CheckResult:
    """A responding service slower than the warning threshold is DEGRADED."""
    if (result.status == Status.ONLINE and warn_ms
            and result.response_ms is not None and result.response_ms > warn_ms):
        result.status = Status.DEGRADED
        result.error_message = (f"Slow response: {result.response_ms} ms "
                                f"exceeds threshold of {warn_ms} ms")
    return result
