"""
Integration tests for MCPTrace's proxy recording, mock replay, and assertion helpers.

These tests use the session-scoped mcptrace_server fixture (from plugin/conftest.py)
to start MCPTrace in mock mode pointing at snapshots/example.json.

Run with:
    MCPTRACE_SNAPSHOT_FILE=snapshots/example.json pytest tests/
"""

import json
import os

import httpx
import pytest

from plugin.assertions import MCPTraceClient
from plugin.conftest import mcptrace_client, mcptrace_server  # noqa: F401


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SNAPSHOT_FILE = os.getenv("MCPTRACE_SNAPSHOT_FILE", "snapshots/example.json")


def call_tool(base_url: str, tool_name: str, arguments: dict) -> httpx.Response:
    """Fire a tool call through the MCPTrace proxy."""
    return httpx.post(
        f"{base_url}/call/{tool_name}",
        json={"arguments": arguments},
        timeout=10.0,
    )


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

class TestHealth:
    def test_health_returns_ok(self, mcptrace_server: str):
        resp = httpx.get(f"{mcptrace_server}/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["mode"] == "mock"


# ---------------------------------------------------------------------------
# Mock replay — basic dispatch
# ---------------------------------------------------------------------------

class TestMockReplay:
    def test_search_web_returns_results(self, mcptrace_server: str, mcptrace_client: MCPTraceClient):
        resp = call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data
        assert len(data["results"]) > 0

    def test_read_file_returns_content(self, mcptrace_server: str, mcptrace_client: MCPTraceClient):
        resp = call_tool(mcptrace_server, "read_file", {"path": "/tmp/notes.txt"})
        assert resp.status_code == 200
        assert "content" in resp.json()

    def test_error_tool_returns_502(self, mcptrace_server: str, mcptrace_client: MCPTraceClient):
        """Tools recorded with status='error' should propagate as HTTP 502."""
        resp = call_tool(mcptrace_server, "run_shell", {"command": "cat /etc/passwd"})
        assert resp.status_code == 502

    def test_unknown_tool_returns_404(self, mcptrace_server: str, mcptrace_client: MCPTraceClient):
        resp = call_tool(mcptrace_server, "nonexistent_tool", {})
        assert resp.status_code == 404

    def test_mock_args_scoring_picks_best_match(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        """When two snapshot entries share a tool name, args scoring picks the right one."""
        resp = call_tool(mcptrace_server, "search_web", {"query": "MCP protocol spec"})
        assert resp.status_code == 200
        results = resp.json().get("results", [])
        assert any("modelcontextprotocol" in r.get("url", "") for r in results)


# ---------------------------------------------------------------------------
# Trace recording
# ---------------------------------------------------------------------------

class TestTraceRecording:
    def test_successful_call_is_recorded(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        assert mcptrace_client.tool_was_called("search_web")

    def test_error_call_is_recorded_with_error_status(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "run_shell", {"command": "cat /etc/passwd"})
        traces = mcptrace_client.get_traces_for_tool("run_shell")
        assert len(traces) >= 1
        assert traces[-1]["status"] == "error"
        assert traces[-1]["error_message"] is not None

    def test_call_count_increments(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "read_file", {"path": "/tmp/notes.txt"})
        call_tool(mcptrace_server, "read_file", {"path": "/tmp/notes.txt"})
        assert mcptrace_client.call_count("read_file") == 2

    def test_latency_is_recorded(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "read_file", {"path": "/tmp/notes.txt"})
        traces = mcptrace_client.get_traces_for_tool("read_file")
        assert traces[0]["latency_ms"] is not None


# ---------------------------------------------------------------------------
# Assertion helpers
# ---------------------------------------------------------------------------

class TestAssertionHelpers:
    def test_assert_tool_called_passes(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        mcptrace_client.assert_tool_called("search_web")

    def test_assert_tool_not_called_passes_initially(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        mcptrace_client.assert_tool_not_called("search_web")

    def test_assert_tool_called_raises_when_missing(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        with pytest.raises(AssertionError, match="was not"):
            mcptrace_client.assert_tool_called("search_web")

    def test_assert_call_count(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        mcptrace_client.assert_call_count("search_web", 2)

    def test_assert_call_count_fails_on_mismatch(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        with pytest.raises(AssertionError, match="1 time"):
            mcptrace_client.assert_call_count("search_web", 3)

    def test_assert_args_partial_match(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news", "lang": "en"})
        # Partial match — only checks 'query'
        mcptrace_client.assert_args("search_web", {"query": "latest AI news"})

    def test_assert_args_fails_when_no_match(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        with pytest.raises(AssertionError):
            mcptrace_client.assert_args("search_web", {"query": "completely different query"})

    def test_assert_response_schema(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})
        schema = {
            "type": "object",
            "properties": {
                "results": {"type": "array"}
            },
            "required": ["results"],
        }
        mcptrace_client.assert_response_schema("search_web", schema)

    def test_assert_response_schema_fails_on_mismatch(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient
    ):
        call_tool(mcptrace_server, "read_file", {"path": "/tmp/notes.txt"})
        schema = {
            "type": "object",
            "properties": {
                "results": {"type": "array"}  # read_file returns 'content', not 'results'
            },
            "required": ["results"],
        }
        with pytest.raises(AssertionError):
            mcptrace_client.assert_response_schema("read_file", schema)


# ---------------------------------------------------------------------------
# Snapshot diff
# ---------------------------------------------------------------------------

class TestSnapshotDiff:
    def test_diff_finds_no_changes_when_identical(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient, tmp_path
    ):
        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})

        # Export current traces as the baseline
        traces = mcptrace_client.get_traces()
        baseline_path = str(tmp_path / "baseline.json")
        with open(baseline_path, "w") as f:
            json.dump(traces, f)

        diffs = mcptrace_client.snapshot_diff(baseline_path)
        assert diffs == [], f"Expected no diffs, got: {diffs}"

    def test_diff_detects_new_tool_call(
        self, mcptrace_server: str, mcptrace_client: MCPTraceClient, tmp_path
    ):
        # Save an empty baseline
        baseline_path = str(tmp_path / "baseline.json")
        with open(baseline_path, "w") as f:
            json.dump([], f)

        call_tool(mcptrace_server, "search_web", {"query": "latest AI news"})

        diffs = mcptrace_client.snapshot_diff(baseline_path)
        added = [d for d in diffs if d["kind"] == "added"]
        assert len(added) >= 1
        assert added[0]["tool_name"] == "search_web"
