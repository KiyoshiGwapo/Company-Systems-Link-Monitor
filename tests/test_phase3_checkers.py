import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from checkers import run_check
from checkers.http_checker import check_http
from checkers.https_checker import check_https
from checkers.ping_checker import check_ping
from checkers.tcp_checker import check_tcp
from core.status_manager import Status


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        code = {"/ok": 200, "/health": 200, "/created": 201, "/missing": 404,
                "/error": 500, "/slow": 200, "/delay": 200}.get(self.path, 404)
        if self.path == "/slow":
            time.sleep(1.5)
        if self.path == "/delay":
            time.sleep(0.3)
        self.send_response(code)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def http_server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv.server_address[1]
    srv.shutdown()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# ---------------- HTTP ----------------

def test_http_200_is_online_with_code_and_time(http_server):
    r = check_http("127.0.0.1", http_server, "/ok", 200, timeout=3)
    assert r.status == Status.ONLINE
    assert r.http_code == 200
    assert r.response_ms is not None and r.response_ms >= 0
    assert r.check_type == "HTTP"


def test_http_health_path_and_url_address(http_server):
    r = check_http(f"http://127.0.0.1:{http_server}", None, "/health", 200, timeout=3)
    assert r.status == Status.ONLINE


def test_http_expected_status_other_than_200(http_server):
    assert check_http("127.0.0.1", http_server, "/created", 201, 3).status == Status.ONLINE
    assert check_http("127.0.0.1", http_server, "/created", 200, 3).status == Status.DEGRADED


def test_http_404_when_expecting_200_is_degraded(http_server):
    r = check_http("127.0.0.1", http_server, "/missing", 200, 3)
    assert r.status == Status.DEGRADED
    assert r.http_code == 404
    assert "404" in r.error_message


def test_http_500_is_offline(http_server):
    r = check_http("127.0.0.1", http_server, "/error", 200, 3)
    assert r.status == Status.OFFLINE
    assert r.http_code == 500


def test_http_slow_response_over_threshold_is_degraded(http_server):
    r = check_http("127.0.0.1", http_server, "/delay", 200, 3, warn_ms=50)
    assert r.status == Status.DEGRADED
    assert "slow" in r.error_message.lower() or "threshold" in r.error_message.lower()


def test_http_timeout_is_unreachable(http_server):
    r = check_http("127.0.0.1", http_server, "/slow", 200, timeout=0.4)
    assert r.status == Status.UNREACHABLE
    assert "timed out" in r.error_message.lower()


def test_http_connection_refused_is_offline():
    r = check_http("127.0.0.1", free_port(), "/", 200, 5)  # Windows retries ~2s before RST
    assert r.status == Status.OFFLINE
    assert "refused" in r.error_message.lower()


def test_http_dns_failure_is_unreachable():
    r = check_http("no-such-host.invalid", None, "/", 200, 3)
    assert r.status == Status.UNREACHABLE


def test_http_invalid_url_is_unknown_not_a_crash():
    r = check_http("http://", None, "", 200, 2)
    assert r.status == Status.UNKNOWN
    assert "invalid" in r.error_message.lower()


def test_https_against_plain_http_server_does_not_report_online(http_server):
    r = check_https("127.0.0.1", http_server, "/ok", 200, timeout=2)
    assert r.status != Status.ONLINE
    assert r.check_type == "HTTPS"


# ---------------- TCP ----------------

def test_tcp_open_port_is_online():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    try:
        r = check_tcp("127.0.0.1", srv.getsockname()[1], timeout=2)
        assert r.status == Status.ONLINE
        assert r.response_ms is not None
        assert r.check_type == "TCP"
    finally:
        srv.close()


def test_tcp_closed_port_is_offline_refused():
    r = check_tcp("127.0.0.1", free_port(), timeout=5)  # Windows retries ~2s before RST
    assert r.status == Status.OFFLINE
    assert "refused" in r.error_message.lower()


def test_tcp_timeout_or_no_route_is_unreachable():
    # 192.0.2.0/24 is TEST-NET-1 (RFC 5737): reserved, never a real host.
    r = check_tcp("192.0.2.1", 80, timeout=0.5)
    assert r.status == Status.UNREACHABLE


@pytest.mark.parametrize("port", [0, -1, 70000, "abc", None])
def test_tcp_invalid_port_is_unknown(port):
    r = check_tcp("127.0.0.1", port, timeout=1)
    assert r.status == Status.UNKNOWN
    assert "invalid" in r.error_message.lower()


# ---------------- Ping ----------------

def test_ping_localhost_real():
    r = check_ping("127.0.0.1", timeout=2)
    assert r.status == Status.ONLINE
    assert r.response_ms is not None
    assert r.check_type == "PING"


WIN_OK = ("Pinging 10.0.0.1 with 32 bytes of data:\r\n"
          "Reply from 10.0.0.1: bytes=32 time=12ms TTL=64\r\n")
WIN_FAST = "Reply from 10.0.0.1: bytes=32 time<1ms TTL=128\r\n"
WIN_TIMEOUT = "Pinging 10.0.0.9 with 32 bytes of data:\r\nRequest timed out.\r\n"
WIN_DEST_UNREACH = "Reply from 10.0.0.5: Destination host unreachable.\r\n"


def fake_run(output, code=0):
    def _run(*a, **k):
        return subprocess.CompletedProcess(a, code, stdout=output, stderr="")
    return _run


def test_ping_success_parses_time(monkeypatch):
    monkeypatch.setattr(subprocess, "run", fake_run(WIN_OK))
    r = check_ping("10.0.0.1", timeout=2)
    assert (r.status, r.response_ms) == (Status.ONLINE, 12)


def test_ping_sub_millisecond(monkeypatch):
    monkeypatch.setattr(subprocess, "run", fake_run(WIN_FAST))
    assert check_ping("10.0.0.1", 2).response_ms == 1


def test_ping_failure_mentions_icmp_may_be_blocked(monkeypatch):
    monkeypatch.setattr(subprocess, "run", fake_run(WIN_TIMEOUT, code=1))
    r = check_ping("10.0.0.9", 2)
    assert r.status == Status.UNREACHABLE
    assert "icmp" in r.error_message.lower()


def test_ping_destination_unreachable_reply_is_failure_even_with_exit_0(monkeypatch):
    monkeypatch.setattr(subprocess, "run", fake_run(WIN_DEST_UNREACH, code=0))
    assert check_ping("10.0.0.5", 2).status == Status.UNREACHABLE


def test_ping_subprocess_timeout_is_unreachable(monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("ping", 1)
    monkeypatch.setattr(subprocess, "run", boom)
    assert check_ping("10.0.0.9", 1).status == Status.UNREACHABLE


def test_ping_rejects_option_injection():
    r = check_ping("-t", timeout=1)
    assert r.status == Status.UNKNOWN


# ---------------- dispatcher ----------------

def sysrec(**over):
    d = dict(address="127.0.0.1", check_type="HTTP", port=None, health_path="/ok",
             expected_status=200, timeout_seconds=3)
    d.update(over)
    return d


def test_run_check_dispatches_by_type(http_server):
    assert run_check(sysrec(port=http_server)).status == Status.ONLINE
    assert run_check(sysrec(check_type="PING")).check_type == "PING"
    r = run_check(sysrec(check_type="TCP", port=free_port()))
    assert r.check_type == "TCP" and r.status == Status.OFFLINE


def test_run_check_invalid_config_is_unknown():
    assert run_check(sysrec(address="bad host!!")).status == Status.UNKNOWN
    assert run_check(sysrec(check_type="TCP", port=None)).status == Status.UNKNOWN
    assert run_check(sysrec(check_type="WHAT")).status == Status.UNKNOWN
