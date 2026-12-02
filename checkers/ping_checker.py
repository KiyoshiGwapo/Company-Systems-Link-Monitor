"""ICMP check using the Windows ping command (no raw sockets, no admin rights)."""
import re
import subprocess
import sys

from checkers.common import CheckResult, apply_threshold, invalid, split_host
from core.status_manager import Status

_TIME = re.compile(r"time\s*([=<])\s*(\d+)\s*ms", re.IGNORECASE)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BLOCKED_HINT = ("No ICMP reply. ICMP may be blocked by a firewall; "
                "this alone does not mean the application is down")


def _command(host: str, timeout: float) -> list[str]:
    ms = max(1, int(timeout * 1000))
    if sys.platform.startswith("win"):
        return ["ping", "-n", "1", "-w", str(ms), host]
    return ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host]


def check_ping(address, timeout=5, warn_ms=None) -> CheckResult:
    host = split_host(address)
    if not host or host.startswith("-") or " " in host:
        return invalid("PING", "address is empty or malformed")
    try:
        proc = subprocess.run(
            _command(host, timeout), capture_output=True, text=True,
            timeout=timeout + 3, creationflags=_NO_WINDOW,
            stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return CheckResult(Status.UNREACHABLE, "PING", error_message=BLOCKED_HINT)
    except OSError as e:
        return CheckResult(Status.UNKNOWN, "PING",
                           error_message=f"Could not run ping command: {e}")

    out = (proc.stdout or "") + (proc.stderr or "")
    low = out.lower()
    if "could not find host" in low or "unknown host" in low or "name or service" in low:
        return CheckResult(Status.UNREACHABLE, "PING",
                           error_message="Host name could not be resolved")
    # Windows exits 0 for "Destination host unreachable" replies, so a real
    # echo reply is identified by TTL=, not by the exit code.
    if "ttl=" not in low or "unreachable" in low:
        return CheckResult(Status.UNREACHABLE, "PING", error_message=BLOCKED_HINT)

    m = _TIME.search(out)
    ms = None
    if m:
        ms = int(m.group(2))
        if m.group(1) == "<":
            ms = max(ms, 1)
    return apply_threshold(CheckResult(Status.ONLINE, "PING", ms), warn_ms)
