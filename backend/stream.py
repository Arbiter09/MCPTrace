"""SSE event bus with per-consumer queue fan-out for real-time trace streaming."""

import asyncio
import json
from typing import AsyncGenerator, List

from backend.models import TraceEntry


class TraceEventBus:
    """
    Fan-out SSE broadcaster.

    Each SSE consumer gets its own asyncio.Queue. When a new TraceEntry is
    published, it is put into every active consumer queue. Consumers subscribe
    via subscribe(), which creates a queue, yields events from it, and
    removes the queue on disconnect/cancellation.
    """

    def __init__(self) -> None:
        self._queues: List[asyncio.Queue] = []

    async def publish(self, entry: TraceEntry) -> None:
        """Push a TraceEntry to all currently connected consumers."""
        payload = _serialize(entry)
        for queue in list(self._queues):
            await queue.put(payload)

    async def subscribe(self) -> AsyncGenerator[str, None]:
        """
        Async generator that yields SSE-formatted strings.

        Creates a dedicated queue, registers it, then yields events until the
        client disconnects (GeneratorExit or asyncio.CancelledError), after
        which the queue is removed from the fan-out list.
        """
        queue: asyncio.Queue = asyncio.Queue()
        self._queues.append(queue)
        try:
            while True:
                payload = await queue.get()
                yield f"data: {payload}\n\n"
        except (GeneratorExit, asyncio.CancelledError):
            pass
        finally:
            self._queues.remove(queue)


def _serialize(entry: TraceEntry) -> str:
    """Convert a TraceEntry to a JSON string suitable for an SSE data line."""
    return json.dumps(
        {
            "trace_id": entry.trace_id,
            "tool_name": entry.tool_name,
            "arguments": entry.arguments,
            "response": entry.response,
            "latency_ms": entry.latency_ms,
            "timestamp": entry.timestamp.isoformat(),
            "status": entry.status,
            "error_message": entry.error_message,
        }
    )


# Module-level singleton shared across the FastAPI app
event_bus = TraceEventBus()
