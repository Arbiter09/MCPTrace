"""Mock replay server: serves pre-recorded responses from a snapshot file."""

import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.models import TraceEntry
from backend.store import TraceStore


class MockEntry:
    """A single entry in the mock registry."""

    def __init__(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        response: Any,
        latency_ms: float = 0.0,
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> None:
        self.tool_name = tool_name
        self.arguments = arguments
        self.response = response
        self.latency_ms = latency_ms
        self.status = status
        self.error_message = error_message


def _args_overlap_score(a: Dict[str, Any], b: Dict[str, Any]) -> int:
    """
    Score how closely two argument dicts match.

    Counts keys present in both dicts whose values are equal.
    Higher is a better match.
    """
    if not a or not b:
        return 0
    return sum(1 for k, v in a.items() if k in b and b[k] == v)


class MockServer:
    """
    Replays responses from a snapshot file or dynamically registered entries.

    Matching strategy:
      1. Filter candidates by tool_name.
      2. Score each candidate by key-overlap with the incoming arguments.
      3. Return the highest-scoring candidate; tie-break by insertion order.
      4. Fall back to the first tool_name match when no overlap exists.
    """

    def __init__(self, snapshot_file: Optional[str] = None, store: Optional[TraceStore] = None) -> None:
        self._entries: List[MockEntry] = []
        self._store = store
        if snapshot_file:
            self.load_snapshot(snapshot_file)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_snapshot(self, path: str) -> None:
        """Load mock entries from a JSON snapshot file, replacing any existing entries."""
        data = json.loads(Path(path).read_text())
        self._entries = []
        for item in data:
            self._entries.append(
                MockEntry(
                    tool_name=item["tool_name"],
                    arguments=item.get("arguments", {}),
                    response=item.get("response"),
                    latency_ms=item.get("latency_ms", 0.0),
                    status=item.get("status", "success"),
                    error_message=item.get("error_message"),
                )
            )

    def register(
        self,
        tool_name: str,
        response: Any,
        arguments: Optional[Dict[str, Any]] = None,
        latency_ms: float = 0.0,
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> None:
        """Dynamically register a mock response (used in tests)."""
        self._entries.append(
            MockEntry(
                tool_name=tool_name,
                arguments=arguments or {},
                response=response,
                latency_ms=latency_ms,
                status=status,
                error_message=error_message,
            )
        )

    def clear(self) -> None:
        """Remove all registered mock entries."""
        self._entries = []

    # ------------------------------------------------------------------
    # Resolution
    # ------------------------------------------------------------------

    def _find_best_match(self, tool_name: str, arguments: Dict[str, Any]) -> Optional[MockEntry]:
        candidates = [e for e in self._entries if e.tool_name == tool_name]
        if not candidates:
            return None

        scored = [(e, _args_overlap_score(arguments, e.arguments)) for e in candidates]
        best_score = max(s for _, s in scored)

        if best_score > 0:
            # Return the highest-scoring match (first in insertion order on ties)
            return next(e for e, s in scored if s == best_score)

        # No args overlap — fall back to first tool_name match
        return candidates[0]

    async def call(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        event_bus: Any = None,
    ) -> Dict[str, Any]:
        """
        Resolve the best-matching mock entry and return its response.
        Records the simulated call to the store and publishes to the event bus.
        Raises ValueError if no mock is registered for the given tool_name.
        """
        mock = self._find_best_match(tool_name, arguments)
        if mock is None:
            raise ValueError(f"No mock registered for tool '{tool_name}'")

        trace_id = str(uuid.uuid4())
        entry = TraceEntry(
            trace_id=trace_id,
            tool_name=tool_name,
            arguments=json.dumps(arguments),
            response=json.dumps(mock.response) if mock.response is not None else None,
            latency_ms=mock.latency_ms,
            timestamp=datetime.utcnow(),
            status=mock.status,
            error_message=mock.error_message,
        )

        if self._store is not None:
            self._store.save(entry)

        if event_bus is not None:
            await event_bus.publish(entry)

        if mock.status == "error":
            raise RuntimeError(mock.error_message or f"Mock error for tool '{tool_name}'")

        return mock.response if mock.response is not None else {}
