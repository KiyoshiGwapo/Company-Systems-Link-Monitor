import socket
import time

from checkers.common import CheckResult, apply_threshold, invalid, split_host
from core.status_manager import Status


def check_tcp(address, port, timeout=5, warn_ms=None) -> CheckResult:
    try:
        if isinstance(port, bool) or port is None:
            raise ValueError
        port = int(port)
        if not 1 <= port <= 65535:
            raise ValueError
    except (TypeError, ValueError):
        return invalid("TCP", "port must be a whole number from 1 to 65535")
    host = split_host(address)
    if not host or " " in host:
        return invalid("TCP", "address is empty or malformed")

    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            elapsed = int((time.perf_counter() - start) * 1000)
    except ConnectionRefusedError:
        return CheckResult(Status.OFFLINE, "TCP",
                           error_message=f"Connection refused on port {port}")
    except (socket.timeout, TimeoutError):
        return CheckResult(Status.UNREACHABLE, "TCP",
                           error_message=f"Timed out after {timeout}s")
    except socket.gaierror:
        return CheckResult(Status.UNREACHABLE, "TCP",
                           error_message="Host name could not be resolved")
    except OSError as e:
        # WinError 10061 can surface as a plain OSError on some stacks.
        if getattr(e, "winerror", None) == 10061 or "refused" in str(e).lower():
            return CheckResult(Status.OFFLINE, "TCP",
                               error_message=f"Connection refused on port {port}")
        return CheckResult(Status.UNREACHABLE, "TCP",
                           error_message=f"Host cannot be reached: {e}"[:300])
    return apply_threshold(CheckResult(Status.ONLINE, "TCP", elapsed), warn_ms)
