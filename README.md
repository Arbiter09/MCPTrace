# MCPTrace

A transparent inspection and debugging layer for MCP (Model Context Protocol) tool calls in agentic AI systems.

MCPTrace sits between your AI agent and your MCP server. Every tool call that passes through is intercepted, logged, timed, and streamed to a live terminal-style dashboard — no more manual print-debugging across long agentic loops.

---

## Features

- **Transparent proxy** — agents work identically with or without MCPTrace in front
- **Mock/replay mode** — replay captured responses offline, decoupled from live APIs
- **Real-time dashboard** — React terminal UI with live SSE streaming, latency charts, and error highlighting
- **pytest integration** — session-scoped fixtures, rich assertion helpers, snapshot diffing for regression detection
- **SQLite persistence** — all traces stored locally; export/import as JSON snapshots

---

## Project Structure

```
mcptrace/
├── backend/
│   ├── main.py          # FastAPI app, all routes
│   ├── proxy.py         # Forwarding interceptor
│   ├── mock_server.py   # Snapshot replay with args-scoring
│   ├── models.py        # TraceEntry SQLModel schema
│   ├── store.py         # SQLite persistence
│   ├── stream.py        # SSE fan-out event bus
│   ├── config.py        # Pydantic Settings (env vars)
│   └── requirements.txt
├── plugin/
│   ├── conftest.py      # pytest session-scoped fixtures
│   └── assertions.py    # MCPTraceClient assertion helpers
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── types.ts
│   │   ├── components/
│   │   │   ├── TraceTable.tsx
│   │   │   ├── TraceRow.tsx
│   │   │   ├── LatencyChart.tsx
│   │   │   └── FilterBar.tsx
│   │   └── hooks/
│   │       └── useTraceStream.ts
│   └── vite.config.ts
├── snapshots/
│   └── example.json     # Demo snapshot (includes error entries)
├── tests/
│   └── test_tool_assertions.py
├── docker-compose.yml
└── .env.example
```

---

## Quick Start

### 1. Install backend dependencies

```bash
cd mcptrace
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — set MCPTRACE_TARGET_URL to your real MCP server
```

### 3. Run in proxy mode

```bash
uvicorn backend.main:app --reload --port 8000
```

Point your agent at `http://localhost:8000/call/{tool_name}` instead of your MCP server.

### 4. Run in mock mode

```bash
MCPTRACE_MOCK=true \
MCPTRACE_SNAPSHOT_FILE=snapshots/example.json \
uvicorn backend.main:app --reload --port 8000
```

### 5. Start the React dashboard

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

---

## Docker Compose

Runs the backend and frontend together:

```bash
# For proxy mode, set MCPTRACE_TARGET_URL in .env.docker
docker compose up --build
```

- Backend: `http://localhost:8000`
- Dashboard: `http://localhost:5173`

---

## API Reference

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Service health + operating mode |
| `POST` | `/call/{tool_name}` | Dispatch a tool call (proxy or mock) |
| `GET` | `/traces` | List all recorded traces |
| `GET` | `/traces/stream` | SSE stream of live trace events |
| `DELETE` | `/traces` | Clear all traces |
| `POST` | `/traces/export` | Export traces to a JSON snapshot |
| `POST` | `/traces/{trace_id}/replay` | Re-fire a recorded call via mock |

### Request body for `/call/{tool_name}`

```json
{
  "arguments": {
    "query": "latest AI news"
  }
}
```

---

## pytest Integration

### Setup

Copy `plugin/conftest.py` into your test suite (or import it as a package).

Set the snapshot file:

```bash
export MCPTRACE_SNAPSHOT_FILE=snapshots/example.json
```

### Fixtures

| Fixture | Scope | Description |
|---------|-------|-------------|
| `mcptrace_server` | session | Starts MCPTrace subprocess in mock mode; yields base URL |
| `mcptrace_client` | function | `MCPTraceClient` with clean trace state per test |

### Assertion helpers

```python
def test_agent_calls_search(mcptrace_client):
    run_my_agent()

    # Was the tool called at all?
    mcptrace_client.assert_tool_called("search_web")

    # Called exactly twice?
    mcptrace_client.assert_call_count("search_web", 2)

    # At least one call had these args (partial match)?
    mcptrace_client.assert_args("search_web", {"query": "AI news"})

    # All responses match a JSON schema?
    mcptrace_client.assert_response_schema("search_web", {
        "type": "object",
        "required": ["results"]
    })

    # Regression: diff against a saved baseline
    diffs = mcptrace_client.snapshot_diff("snapshots/baseline.json")
    assert diffs == [], f"Trace regressions detected: {diffs}"
```

### Running the tests

```bash
MCPTRACE_SNAPSHOT_FILE=snapshots/example.json pytest tests/ -v
```

---

## Snapshot Format

```json
[
  {
    "tool_name": "search_web",
    "arguments": { "query": "latest AI news" },
    "response": { "results": [...] },
    "latency_ms": 342,
    "status": "success"
  },
  {
    "tool_name": "run_shell",
    "arguments": { "command": "cat /etc/passwd" },
    "response": null,
    "latency_ms": 45,
    "status": "error",
    "error_message": "Permission denied"
  }
]
```

Export a live session to a snapshot:

```bash
curl -X POST http://localhost:8000/traces/export
# Returns: { "path": "/tmp/mcptrace_snapshot_xxx.json", "count": 42 }
```

---

## Dashboard

The terminal-style React UI provides:

- **Live trace table** — streams updates via SSE; expandable rows show full JSON
- **Status badges** — green for success, red for error; error rows are visually distinct
- **Latency chart** — average latency per tool; bars turn amber above 500 ms
- **Filter bar** — filter by tool name, status, or time range
- **Replay button** — re-fires any recorded call through the mock server

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MCPTRACE_TARGET_URL` | — | Real MCP server URL (required in proxy mode) |
| `DATABASE_URL` | `sqlite:///./mcptrace.db` | SQLite database path |
| `MCPTRACE_PORT` | `8000` | Server listen port |
| `MCPTRACE_MOCK` | `false` | Enable mock/replay mode |
| `MCPTRACE_SNAPSHOT_FILE` | — | Snapshot file path (required in mock mode) |
| `CORS_ORIGIN` | `http://localhost:5173` | Allowed CORS origin |
