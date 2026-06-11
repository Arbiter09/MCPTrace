"""MCPTraceClient — assertion helpers for verifying MCP tool call behaviour in tests."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import jsonschema


class MCPTraceClient:
    """
    HTTP client for asserting on recorded trace entries.

    Wraps the MCPTrace REST API to provide ergonomic assertion helpers
    for use in pytest tests.
    """

    def __init__(self, base_url: str = "http://localhost:8000") -> None:
        self._base_url = base_url.rstrip("/")

    # ------------------------------------------------------------------
    # Raw data access
    # ------------------------------------------------------------------

    def get_traces(self) -> List[Dict[str, Any]]:
        """Fetch all recorded trace entries from the server."""
        resp = httpx.get(f"{self._base_url}/traces", timeout=10.0)
        resp.raise_for_status()
        return resp.json()

    def get_traces_for_tool(self, tool_name: str) -> List[Dict[str, Any]]:
        """Return all recorded traces for a specific tool."""
        return [t for t in self.get_traces() if t["tool_name"] == tool_name]

    def clear(self) -> None:
        """Delete all traces from the server (used in fixture teardown)."""
        httpx.delete(f"{self._base_url}/traces", timeout=10.0).raise_for_status()

    # ------------------------------------------------------------------
    # Boolean checks
    # ------------------------------------------------------------------

    def tool_was_called(self, tool_name: str) -> bool:
        """Return True if the given tool was called at least once."""
        return len(self.get_traces_for_tool(tool_name)) > 0

    # ------------------------------------------------------------------
    # Count assertions
    # ------------------------------------------------------------------

    def call_count(self, tool_name: str) -> int:
        """Return the total number of times the tool was called."""
        return len(self.get_traces_for_tool(tool_name))

    def assert_call_count(self, tool_name: str, expected: int) -> None:
        """Assert the tool was called exactly `expected` times."""
        actual = self.call_count(tool_name)
        assert actual == expected, (
            f"Expected '{tool_name}' to be called {expected} time(s), "
            f"but it was called {actual} time(s)."
        )

    # ------------------------------------------------------------------
    # Tool-called assertions
    # ------------------------------------------------------------------

    def assert_tool_called(self, tool_name: str) -> None:
        """Assert the tool was called at least once."""
        assert self.tool_was_called(tool_name), (
            f"Expected tool '{tool_name}' to have been called, but it was not."
        )

    def assert_tool_not_called(self, tool_name: str) -> None:
        """Assert the tool was never called."""
        assert not self.tool_was_called(tool_name), (
            f"Expected tool '{tool_name}' to NOT have been called, but it was."
        )

    # ------------------------------------------------------------------
    # Argument assertions
    # ------------------------------------------------------------------

    def assert_args(self, tool_name: str, expected_partial_args: Dict[str, Any]) -> None:
        """
        Assert that at least one call to `tool_name` contained all key/value pairs
        in `expected_partial_args` (partial match — extra keys are ignored).
        """
        traces = self.get_traces_for_tool(tool_name)
        assert traces, f"Tool '{tool_name}' was never called."

        for trace in traces:
            actual_args: Dict[str, Any] = (
                json.loads(trace["arguments"]) if isinstance(trace["arguments"], str)
                else trace["arguments"] or {}
            )
            if all(actual_args.get(k) == v for k, v in expected_partial_args.items()):
                return

        raise AssertionError(
            f"No call to '{tool_name}' matched expected args {expected_partial_args}.\n"
            f"Actual calls:\n"
            + "\n".join(
                f"  {json.loads(t['arguments']) if isinstance(t['arguments'], str) else t['arguments']}"
                for t in traces
            )
        )

    # ------------------------------------------------------------------
    # Response schema assertions
    # ------------------------------------------------------------------

    def assert_response_schema(self, tool_name: str, json_schema: Dict[str, Any]) -> None:
        """
        Assert that every recorded response for `tool_name` validates against
        the provided JSON Schema.
        """
        traces = self.get_traces_for_tool(tool_name)
        assert traces, f"Tool '{tool_name}' was never called."

        for trace in traces:
            if trace.get("response") is None:
                continue
            response_data = (
                json.loads(trace["response"])
                if isinstance(trace["response"], str)
                else trace["response"]
            )
            try:
                jsonschema.validate(instance=response_data, schema=json_schema)
            except jsonschema.ValidationError as exc:
                raise AssertionError(
                    f"Response from '{tool_name}' (trace {trace['trace_id']}) "
                    f"failed schema validation:\n{exc.message}"
                ) from exc

    # ------------------------------------------------------------------
    # Snapshot diff
    # ------------------------------------------------------------------

    def snapshot_diff(self, baseline_path: str) -> List[Dict[str, Any]]:
        """
        Compare the current traces against a baseline snapshot file.

        Returns a list of diff entries — dicts with keys:
          - "tool_name": str
          - "kind": "added" | "removed" | "changed"
          - "baseline": dict | None
          - "current": dict | None

        An empty list means no regressions.
        """
        baseline_raw = json.loads(Path(baseline_path).read_text())
        # Normalise: key by (tool_name, index) within each tool
        baseline_by_tool: Dict[str, List[Dict]] = {}
        for item in baseline_raw:
            baseline_by_tool.setdefault(item["tool_name"], []).append(item)

        current_traces = self.get_traces()
        current_by_tool: Dict[str, List[Dict]] = {}
        for trace in current_traces:
            current_by_tool.setdefault(trace["tool_name"], []).append(trace)

        all_tools = set(baseline_by_tool) | set(current_by_tool)
        diffs: List[Dict[str, Any]] = []

        for tool in sorted(all_tools):
            baseline_list = baseline_by_tool.get(tool, [])
            current_list = current_by_tool.get(tool, [])
            max_len = max(len(baseline_list), len(current_list))

            for i in range(max_len):
                b = baseline_list[i] if i < len(baseline_list) else None
                c = current_list[i] if i < len(current_list) else None

                if b is None:
                    diffs.append({"tool_name": tool, "kind": "added", "baseline": None, "current": c})
                elif c is None:
                    diffs.append({"tool_name": tool, "kind": "removed", "baseline": b, "current": None})
                else:
                    b_args = json.loads(b["arguments"]) if isinstance(b.get("arguments"), str) else b.get("arguments")
                    c_args = json.loads(c["arguments"]) if isinstance(c.get("arguments"), str) else c.get("arguments")
                    if b_args != c_args or b.get("status") != c.get("status"):
                        diffs.append({"tool_name": tool, "kind": "changed", "baseline": b, "current": c})

        return diffs
