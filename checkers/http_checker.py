"""HTTP/HTTPS checker. Issues a single read-only GET request."""
import time
from urllib.parse import urlparse

import requests
import urllib3

from checkers.common import CheckResult, apply_threshold, invalid
from core.status_manager import Status

# Internal systems often use self-signed certificates; reachability and
# health matter here, not certificate trust.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

USER_AGENT = "CompanySystemsLinkMonitor/1.0"


def build_url(address: str, port, health_path: str, scheme: str) -> str:
    address = (address or "").strip()
    if "://" in address:
        u = urlparse(address)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError("not a valid http(s) URL")
        host = u.hostname
        scheme = u.scheme
        port = u.port or port
        path = health_path or u.path or "/"
        if u.query and not health_path:
            path += "?" + u.query
    else:
        host, path = address, health_path or "/"
        if address.count(":") == 1:
            host, p = address.split(":")
            port = port or p
    if not host or " " in host:
        raise ValueError("empty or malformed host")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{int(port)}" if port else host
    return f"{scheme}://{netloc}{path}"


def _classify_connection_error(msg: str) -> tuple[Status, str]:
    low = msg.lower()
    if "refused" in low or "10061" in low:
        return Status.OFFLINE, "Connection refused (host reachable, service not listening)"
    if "reset" in low or "forcibly closed" in low or "aborted" in low:
        return Status.OFFLINE, "Connection closed by the remote service"
    return Status.UNREACHABLE, "Host cannot be reached (DNS failure or no route)"


def check_http(address, port=None, health_path="", expected_status=200,
               timeout=5, warn_ms=None, scheme="http") -> CheckResult:
    ctype = scheme.upper()
    try:
        url = build_url(address, port, health_path or "", scheme)
    except (ValueError, TypeError) as e:
        return invalid(ctype, str(e))

    expected = int(expected_status or 200)
    start = time.perf_counter()
    try:
        resp = requests.get(url, timeout=timeout, allow_redirects=True,
                            verify=False, stream=True,
                            headers={"User-Agent": USER_AGENT})
        elapsed = int((time.perf_counter() - start) * 1000)
        code = resp.status_code
        resp.close()
    except requests.exceptions.Timeout:
        return CheckResult(Status.UNREACHABLE, ctype,
                           error_message=f"Timed out after {timeout}s")
    except requests.exceptions.SSLError as e:
        return CheckResult(Status.OFFLINE, ctype, error_message=f"TLS/SSL error: {e}"[:300])
    except (requests.exceptions.InvalidURL, requests.exceptions.MissingSchema,
            requests.exceptions.InvalidSchema):
        return invalid(ctype, "malformed URL")
    except requests.exceptions.ConnectionError as e:
        status, msg = _classify_connection_error(str(e))
        return CheckResult(status, ctype, error_message=msg)
    except requests.exceptions.RequestException as e:
        return CheckResult(Status.OFFLINE, ctype, error_message=str(e)[:300])

    if code == expected:
        return apply_threshold(CheckResult(Status.ONLINE, ctype, elapsed, code), warn_ms)
    status = Status.OFFLINE if code >= 500 else Status.DEGRADED
    return CheckResult(status, ctype, elapsed, code,
                       f"HTTP {code} returned, expected {expected}")
