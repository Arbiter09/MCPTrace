"""FastAPI application entry point — routes, middleware, and app lifecycle."""

import json
import tempfile
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Path
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.config import settings
from backend.mock_server import MockServer
from backend.models import TraceEntry, TraceEntryRead
from backend.proxy import MCPProxy
from backend.store import TraceStore
from backend.stream import TraceEventBus, event_bus


# ---------------------------------------------------------------------------
# Application state
# ---------------------------------------------------------------------------

_store: TraceStore
_mock_server: Optional[MockServer] = None
_proxy: Optional[MCPProxy] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise backend services on startup; clean up on shutdown."""
    global _store, _mock_server, _proxy

    _store = TraceStore(database_url=settings.database_url)

    if settings.mcptrace_mock:
        _mock_server = MockServer(
            snapshot_file=settings.mcptrace_snapshot_file,
            store=_store,
        )
    else:
        if not settings.mcptrace_target_url:
            raise RuntimeError(
                "MCPTRACE_TARGET_URL must be set when not running in mock mode."
            )
        _proxy = MCPProxy(target_url=settings.mcptrace_target_url, store=_store)

    yield


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="MCPTrace",
    description="Transparent MCP tool call inspector and debugger.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origin, "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------

def get_store() -> TraceStore:
    return _store


def get_event_bus() -> TraceEventBus:
    return event_bus


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class CallRequest(BaseModel):
    """Request body for POST /call/{tool_name}."""

    arguments: Dict[str, Any] = {}


class ExportResponse(BaseModel):
    path: str
    count: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", tags=["meta"])
async def health() -> Dict[str, str]:
    """Return service health and current operating mode."""
    mode = "mock" if settings.mcptrace_mock else "proxy"
    return {"status": "ok", "mode": mode}


@app.post("/call/{tool_name}", tags=["proxy"])
async def call_tool(
    tool_name: str = Path(..., description="Name of the MCP tool to invoke"),
    body: CallRequest = CallRequest(),
    store: TraceStore = Depends(get_store),
    bus: TraceEventBus = Depends(get_event_bus),
) -> Dict[str, Any]:
    """
    Dispatch a tool call through the proxy or mock server.

    The agent sends requests here; MCPTrace intercepts, records, and either
    forwards to the real MCP server or replays a snapshot response.
    """
    try:
        if settings.mcptrace_mock:
            if _mock_server is None:
                raise HTTPException(status_code=503, detail="Mock server not initialised")
            result = await _mock_server.call(tool_name, body.arguments, event_bus=bus)
        else:
            if _proxy is None:
                raise HTTPException(status_code=503, detail="Proxy not initialised")
            result = await _proxy.call(tool_name, body.arguments, event_bus=bus)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return result


@app.get("/traces", response_model=List[TraceEntryRead], tags=["traces"])
async def list_traces(store: TraceStore = Depends(get_store)) -> List[TraceEntry]:
    """Return all recorded trace entries."""
    return store.get_all()


@app.get("/traces/stream", tags=["traces"])
async def stream_traces(bus: TraceEventBus = Depends(get_event_bus)) -> StreamingResponse:
    """
    SSE endpoint. Clients connect here to receive real-time TraceEntry events.
    Each event is a JSON-serialized TraceEntry on a `data:` line.
    """
    return StreamingResponse(
        bus.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.delete("/traces", tags=["traces"])
async def clear_traces(store: TraceStore = Depends(get_store)) -> Dict[str, str]:
    """Delete all trace entries from the store."""
    store.clear()
    return {"status": "cleared"}


@app.post("/traces/export", response_model=ExportResponse, tags=["traces"])
async def export_traces(
    path: Optional[str] = None,
    store: TraceStore = Depends(get_store),
) -> ExportResponse:
    """
    Export all traces to a JSON snapshot file.

    If no path is provided, a temp file is created and its path returned.
    """
    if path is None:
        with tempfile.NamedTemporaryFile(
            suffix=".json", prefix="mcptrace_snapshot_", delete=False
        ) as tmp:
            path = tmp.name

    store.export_snapshot(path)
    return ExportResponse(path=path, count=len(store.get_all()))


@app.post("/traces/{trace_id}/replay", tags=["traces"])
async def replay_trace(
    trace_id: str = Path(..., description="UUID of the trace entry to replay"),
    store: TraceStore = Depends(get_store),
    bus: TraceEventBus = Depends(get_event_bus),
) -> Dict[str, Any]:
    """
    Re-fire a recorded trace through the mock server.

    Looks up the original arguments and dispatches them again, producing a
    new trace entry. The mock server must be loaded with a matching snapshot.
    """
    entry = store.get_by_id(trace_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Trace '{trace_id}' not found")

    arguments = json.loads(entry.arguments) if entry.arguments else {}

    if _mock_server is None:
        raise HTTPException(
            status_code=400,
            detail="Replay requires mock mode. Start MCPTrace with MCPTRACE_MOCK=true.",
        )

    try:
        result = await _mock_server.call(entry.tool_name, arguments, event_bus=bus)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return result
