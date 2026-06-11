"""MCP proxy/interceptor: forwards tool calls to a real MCP server and records them."""

import json
import time
import uuid
from datetime import datetime
from typing import Any, Dict

import httpx

from backend.models import TraceEntry
from backend.store import TraceStore


class MCPProxy:
    """Transparent proxy that intercepts tool calls, records them, and forwards them."""

    def __init__(self, target_url: str, store: TraceStore) -> None:
        self._target_url = target_url.rstrip("/")
        self._store = store

    async def call(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        event_bus: Any = None,
    ) -> Dict[str, Any]:
        """
        Forward a tool call to the real MCP server, record the full trace, and return
        the response as-is. Raises the original exception on network/HTTP errors after
        recording the failure.
        """
        trace_id = str(uuid.uuid4())
        start = time.perf_counter()
        entry = TraceEntry(
            trace_id=trace_id,
            tool_name=tool_name,
            arguments=json.dumps(arguments),
            timestamp=datetime.utcnow(),
            status="success",
        )

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{self._target_url}/call/{tool_name}",
                    json={"arguments": arguments},
                    timeout=60.0,
                )
                resp.raise_for_status()
                response_data: Dict[str, Any] = resp.json()

            elapsed = (time.perf_counter() - start) * 1000
            entry.response = json.dumps(response_data)
            entry.latency_ms = round(elapsed, 2)
            entry.status = "success"

        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            entry.latency_ms = round(elapsed, 2)
            entry.status = "error"
            entry.error_message = str(exc)
            self._store.save(entry)
            if event_bus is not None:
                await event_bus.publish(entry)
            raise

        self._store.save(entry)
        if event_bus is not None:
            await event_bus.publish(entry)

        return response_data
