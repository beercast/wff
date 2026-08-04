from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from threading import Thread


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SMOKE_TEST_HELPER = (
    PROJECT_ROOT / "scripts" / "host" / "vagrant" / "smoke_test_python.sh"
)


def _run_readiness_check(
    url: str, *, timeout_seconds: str, poll_interval: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"; wait_for_api_ready "$2" "$3" "$4" "$5"',
            "bash",
            str(SMOKE_TEST_HELPER),
            sys.executable,
            url,
            timeout_seconds,
            poll_interval,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_readiness_check_retries_until_api_returns_200() -> None:
    class DelayedReadyHandler(BaseHTTPRequestHandler):
        request_count = 0

        def do_GET(self) -> None:
            type(self).request_count += 1
            status = 200 if type(self).request_count >= 3 else 503
            self.send_response(status)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), DelayedReadyHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        result = _run_readiness_check(
            f"http://127.0.0.1:{server.server_port}/commands",
            timeout_seconds="3",
            poll_interval="0.05",
        )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    assert result.returncode == 0, result.stderr
    assert DelayedReadyHandler.request_count >= 3


def test_readiness_check_fails_before_smoke_tests_when_timeout_expires() -> None:
    class UnavailableHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(503)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), UnavailableHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        result = _run_readiness_check(
            f"http://127.0.0.1:{server.server_port}/commands",
            timeout_seconds="0.2",
            poll_interval="0.05",
        )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    assert result.returncode == 1
    assert "API readiness check timed out after 0.2 seconds" in result.stderr
    assert "Last readiness result: HTTP 503" in result.stderr
