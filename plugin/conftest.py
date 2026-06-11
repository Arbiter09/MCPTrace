"""
pytest fixtures for MCPTrace.

Usage
-----
Copy or import this conftest.py into your test suite, or install the plugin
package and pytest will discover it automatically.

Required environment variables
-------------------------------
MCPTRACE_SNAPSHOT_FILE  Path to the snapshot JSON file to use in mock mode.
MCPTRACE_PORT           Port for the test server (default: 8765).
"""

import os
import subprocess
import sys
import time
from typing import Generator, Optional

import httpx
import pytest

from plugin.assertions import MCPTraceClient

_DEFAULT_PORT = int(os.getenv("MCPTRACE_PORT", "8765"))
_HEALTH_TIMEOUT_S = 10.0
_HEALTH_POLL_INTERVAL_S = 0.2


@pytest.fixture(scope="session")
def mcptrace_server() -> Generator[str, None, None]:
    """
    Session-scoped fixture that starts MCPTrace in mock mode as a subprocess.

    Polls GET /health every 0.2 s with a hard 10-second timeout.
    Raises RuntimeError if the server does not become healthy in time.
    Yields the base URL of the running server.
    Tears down the subprocess after all tests in the session complete.
    """
    port = _DEFAULT_PORT
    snapshot_file = os.getenv("MCPTRACE_SNAPSHOT_FILE", "snapshots/example.json")

    env = {
        **os.environ,
        "MCPTRACE_MOCK": "true",
        "MCPTRACE_SNAPSHOT_FILE": snapshot_file,
        "MCPTRACE_PORT": str(port),
        "DATABASE_URL": f"sqlite:///./mcptrace_test_{port}.db",
    }

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    base_url = f"http://127.0.0.1:{port}"
    _wait_for_health(base_url, proc)

    yield base_url

    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()

    # Clean up the test database file
    db_file = f"mcptrace_test_{port}.db"
    if os.path.exists(db_file):
        os.remove(db_file)


@pytest.fixture
def mcptrace_client(mcptrace_server: str) -> Generator[MCPTraceClient, None, None]:
    """
    Function-scoped fixture that provides an MCPTraceClient pointed at the
    running test server.

    Clears all traces before each test so assertions start from a clean state.
    """
    client = MCPTraceClient(base_url=mcptrace_server)
    client.clear()
    yield client
    # Teardown: clear traces so the next test starts clean
    client.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wait_for_health(base_url: str, proc: subprocess.Popen) -> None:
    """
    Poll GET /health until the server responds with 200 or the timeout expires.

    Raises RuntimeError with a clear message if the server is not ready in time,
    rather than hanging the test suite indefinitely.
    """
    deadline = time.monotonic() + _HEALTH_TIMEOUT_S
    last_exc: Optional[Exception] = None

    while time.monotonic() < deadline:
        # Fail fast if the subprocess died unexpectedly
        if proc.poll() is not None:
            raise RuntimeError(
                f"MCPTrace subprocess exited early with code {proc.returncode}. "
                "Check that all dependencies are installed and the snapshot file exists."
            )
        try:
            resp = httpx.get(f"{base_url}/health", timeout=1.0)
            if resp.status_code == 200:
                return
        except Exception as exc:
            last_exc = exc

        time.sleep(_HEALTH_POLL_INTERVAL_S)

    raise RuntimeError(
        f"MCPTrace server at {base_url} did not become healthy within "
        f"{_HEALTH_TIMEOUT_S}s. Last error: {last_exc}"
    )
