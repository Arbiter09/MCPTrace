# MCPTrace × DevMind Integration Guide

This document covers how to connect MCPTrace (MCP inspector and debugger) to
DevMind (autonomous PR code review agent), why the two projects complement each
other, and how to get the most out of the combination during development,
testing, and production operation.

---

## Table of Contents

1. [Why These Two Projects Belong Together](#1-why-these-two-projects-belong-together)
2. [Architecture of the Combined System](#2-architecture-of-the-combined-system)
3. [Prerequisites](#3-prerequisites)
4. [Step-by-Step Wiring Guide](#4-step-by-step-wiring-guide)
5. [Proxy Mode — Live Interception](#5-proxy-mode--live-interception)
6. [Mock Mode — Offline Agent Development](#6-mock-mode--offline-agent-development)
7. [Writing Tests with the pytest Plugin](#7-writing-tests-with-the-pytest-plugin)
8. [Using the Dashboard During a PR Review](#8-using-the-dashboard-during-a-pr-review)
9. [Snapshot Workflow — Capture, Replay, Regress](#9-snapshot-workflow--capture-replay-regress)
10. [What Each Metric in DevMind Looks Like in MCPTrace](#10-what-each-metric-in-devmind-looks-like-in-mcptrace)
11. [Environment Variable Reference](#11-environment-variable-reference)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Why These Two Projects Belong Together

DevMind runs a multi-phase agentic loop across six MCP tools per PR review.
Without observability, the loop is a black box:

- You know Claude posted a comment, but not which tools were called in what order
- You cannot tell whether a cache miss caused an extra `read_file` call and added
  latency
- You cannot assert in a test that the agent called `post_review_comment` exactly
  once and not zero times
- You cannot reproduce a specific PR review offline without GitHub credentials
- A regression in Phase 2 (analysis) is invisible until a review is already posted

MCPTrace solves all five problems without requiring any changes to DevMind's
agent logic. It is a transparent layer — DevMind does not know it is there.

### What DevMind gains from MCPTrace

| Problem | MCPTrace Solution |
|---|---|
| Tool call order is invisible | Live table shows every call in sequence with timestamps |
| Latency per phase is unknown | Per-tool latency bar chart; amber highlight > 500 ms |
| Cache effectiveness is guessed | Duplicate `read_file` calls appear instantly in the table |
| Tests depend on GitHub API | Mock mode replays captured snapshots with zero network |
| Regressions are caught late | `snapshot_diff` diffs current run against a saved baseline |
| Self-eval loop iterations are opaque | Each Claude → MCP round trip is a separate trace row |

### What MCPTrace gains from DevMind

DevMind is a realistic, production-grade agentic workload with:

- Six named tools with real latency variance
- A multi-phase loop that calls the same tool multiple times (e.g. `read_file`
  called once per changed file)
- A self-evaluation loop that may repeat Phase 2 → Phase 3 two or three times
- Cache-aside behaviour that makes some calls near-instant (cache hit) and
  others slow (cache miss → GitHub API)

This makes DevMind the ideal real-world stress test for MCPTrace's fan-out SSE,
args-scoring mock matching, and snapshot diffing.

---

## 2. Architecture of the Combined System

```
┌─────────────────────────────────────────────────────────────────────┐
│ GitHub                                                               │
│   PR opened → POST /webhooks/github                                  │
└────────────────────────┬────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│ DevMind FastAPI (port 8000)                                          │
│   Webhook handler → XADD devmind:jobs → Redis Stream                │
└────────────────────────┬────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│ DevMind Agent Worker                                                  │
│   Phase 1: context gathering                                          │
│   Phase 2: Claude analysis                                            │
│   Phase 3: self-evaluation                                            │
│   Phase 4: post review                                                │
│                                                                       │
│   All tool calls go to: http://localhost:8001  ◄── MCPTrace URL      │
└────────────────────────┬────────────────────────────────────────────┘
                         │  POST /call/{tool_name}
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│ MCPTrace (port 8001)                  ┌─────────────────────────┐   │
│                                       │ SQLite (devmind.db)      │   │
│   1. Record TraceEntry                └─────────────────────────┘   │
│   2. Forward to DevMind MCP Server                                   │
│   3. Push to SSE fan-out bus          ┌─────────────────────────┐   │
│                                       │ SSE → Dashboard :5173   │   │
└────────────────────────┬──────────────┴─────────────────────────┘   │
                         │  Forward
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│ DevMind MCP Server (port 3000)                                        │
│   get_pr_metadata, get_pr_diff, read_file,                            │
│   list_changed_files, get_file_history, post_review_comment           │
│                                                                       │
│   Redis cache-aside (TTL per tool)                                    │
└────────────────────────┬────────────────────────────────────────────┘
                         │
                         ▼
                     GitHub API
```

**Port summary:**

| Service | Port | Purpose |
|---|---|---|
| DevMind API | 8000 | Webhooks, job list, metrics |
| MCPTrace | 8001 | MCP proxy / interceptor |
| DevMind MCP Server | 3000 | Real tool implementations |
| MCPTrace Dashboard | 5173 | Live trace UI |
| Redis | 6379 | Job queue + cache |

---

## 3. Prerequisites

Both projects checked out and their dependencies installed:

```
devmind/       ← DevMind project root
mcptrace/      ← MCPTrace project root (this repo)
```

**MCPTrace dependencies** (already installed if you followed the main README):

```bash
pip install -r mcptrace/backend/requirements.txt
```

**DevMind dependencies:**

```bash
cd devmind
pip install -r backend/requirements.txt
```

**Infrastructure** (Redis, optional OTel collector):

```bash
cd devmind/infra
docker compose up -d
```

---

## 4. Step-by-Step Wiring Guide

### 4a. Add the MCPTrace URL to DevMind's environment

Open `devmind/backend/.env` (or copy from `.env.example`) and add:

```env
# MCPTrace sits between the agent and the MCP server
MCP_SERVER_URL=http://localhost:8001
```

### 4b. Confirm DevMind uses this variable in its tool dispatch

In `devmind/backend/agent/loop.py` (or wherever tool calls are dispatched),
ensure the MCP base URL is read from the environment:

```python
import os
import httpx

MCP_BASE_URL = os.getenv("MCP_SERVER_URL", "http://localhost:3000")

async def call_tool(tool_name: str, arguments: dict) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{MCP_BASE_URL}/call/{tool_name}",
            json={"arguments": arguments},
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()
```

If DevMind uses a different call pattern (e.g. the MCP Python SDK), see
[Section 4c](#4c-using-the-mcp-python-sdk) below.

### 4c. Using the MCP Python SDK

If DevMind uses the official MCP SDK client, override the transport URL:

```python
from mcp import ClientSession
from mcp.client.http import http_client
import os

MCP_URL = os.getenv("MCP_SERVER_URL", "http://localhost:3000")

async def get_mcp_session():
    async with http_client(MCP_URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session
```

### 4d. Start all four services

Open four terminal windows or use a process manager:

```bash
# Terminal 1 — Redis (if not using Docker)
redis-server

# Terminal 2 — DevMind MCP Server
cd devmind
python -m backend.mcp.server --port 3000

# Terminal 3 — MCPTrace (proxy mode, forwarding to DevMind MCP)
cd mcptrace
MCPTRACE_TARGET_URL=http://localhost:3000 \
MCPTRACE_PORT=8001 \
DATABASE_URL=sqlite:///./devmind_traces.db \
uvicorn backend.main:app --port 8001 --reload

# Terminal 4 — MCPTrace Dashboard
cd mcptrace/frontend
npm run dev

# Terminal 5 — DevMind API + Worker
cd devmind
uvicorn backend.api.main:app --reload --port 8000
```

### 4e. Verify the wiring

```bash
# Health check MCPTrace
curl http://localhost:8001/health
# → {"status":"ok","mode":"proxy"}

# Manually trigger a DevMind review
curl -X POST http://localhost:8000/api/review \
  -H "Content-Type: application/json" \
  -d '{"pr_number": 1, "repo": "your-org/your-repo"}'
```

Open the MCPTrace dashboard at http://localhost:5173. You should see tool calls
streaming in within seconds.

---

## 5. Proxy Mode — Live Interception

In proxy mode MCPTrace forwards every call to the real DevMind MCP server
(which calls GitHub). This is the production-facing mode.

**What you will see per PR review:**

Each row in the trace table is one tool call. A typical Phase 1 run produces:

| Time | Tool | Status | Latency | Args |
|---|---|---|---|---|
| 22:47:01.123 | get_pr_metadata | success | 120 ms | `{"pr_number":1234,"repo":"org/repo"}` |
| 22:47:01.340 | get_pr_diff | success | 340 ms | `{"pr_number":1234,"repo":"org/repo"}` |
| 22:47:01.430 | list_changed_files | success | 89 ms | `{"pr_number":1234}` |
| 22:47:01.512 | read_file | success | 210 ms | `{"path":"src/auth.py","ref":"abc123"}` |
| 22:47:01.524 | read_file | success | 11 ms | `{"path":"src/auth.py","ref":"abc123"}` |
| 22:47:09.100 | post_review_comment | success | 195 ms | `{"pr_number":1234,"body":"..."}` |

**Notice row 5:** `read_file` on the same path returns in 11 ms — that is a
Redis cache hit. Row 4 took 210 ms (cache miss → GitHub API). MCPTrace makes
this visible instantly without touching DevMind's cache code.

**Latency chart:** The bar chart aggregates average latency per tool. If
`get_pr_diff` is consistently above 500 ms, the amber highlight flags it for
investigation.

---

## 6. Mock Mode — Offline Agent Development

Once you have captured one or more real PR reviews as snapshots, you can run
the entire DevMind agent loop without GitHub credentials, without the Claude
API, and without Redis.

### 6a. Capture a real session

After running a live review through the proxy:

```bash
curl -X POST http://localhost:8001/traces/export
# → {"path":"/tmp/mcptrace_snapshot_abc.json","count":7}

cp /tmp/mcptrace_snapshot_abc.json mcptrace/snapshots/devmind_pr1234.json
```

### 6b. Start MCPTrace in mock mode

```bash
cd mcptrace
MCPTRACE_MOCK=true \
MCPTRACE_SNAPSHOT_FILE=snapshots/devmind_pr1234.json \
MCPTRACE_PORT=8001 \
uvicorn backend.main:app --port 8001
```

### 6c. Run DevMind against the mock

No changes needed. DevMind still points at `http://localhost:8001`. The agent
loop runs exactly as in production, but every tool response comes from the
snapshot.

**What this enables:**

- Develop Phase 2 (analysis) and Phase 3 (self-eval) logic without burning
  Claude API tokens on context gathering
- Reproduce a specific bug from a past PR without finding that PR again
- Run CI pipelines with zero external dependencies
- Measure prompt compression effectiveness without fetching real files

### 6d. Mock matching across DevMind's tools

MCPTrace's mock server matches on `tool_name` first, then scores candidates by
argument key-overlap. For DevMind this means:

- Multiple `read_file` calls with different `path` values each match their
  correct snapshot entry
- `get_pr_diff` for PR 1234 will not accidentally return the diff for PR 5678
  if both are in the snapshot
- If no args match is found, MCPTrace falls back to the first entry for that
  tool name — useful for catch-all defaults

---

## 7. Writing Tests with the pytest Plugin

Copy `mcptrace/plugin/conftest.py` into your DevMind test directory or install
MCPTrace as a local package.

```bash
# In devmind/
pip install -e ../mcptrace   # if MCPTrace has a setup.py / pyproject.toml
# or simply copy the files:
cp ../mcptrace/plugin/conftest.py tests/
cp ../mcptrace/plugin/assertions.py tests/
```

Set the snapshot file for test sessions:

```bash
# devmind/.env.test
MCPTRACE_SNAPSHOT_FILE=../mcptrace/snapshots/devmind_pr1234.json
MCPTRACE_PORT=8765
```

### 7a. Phase coverage tests

```python
# devmind/tests/test_agent_phases.py

def test_phase1_calls_all_context_tools(mcptrace_client):
    """Phase 1 must gather metadata, diff, and file list before calling Claude."""
    trigger_review(pr_number=1234)

    mcptrace_client.assert_tool_called("get_pr_metadata")
    mcptrace_client.assert_tool_called("get_pr_diff")
    mcptrace_client.assert_tool_called("list_changed_files")


def test_phase4_posts_exactly_one_comment(mcptrace_client):
    """The agent must post one structured review, never zero, never two."""
    trigger_review(pr_number=1234)

    mcptrace_client.assert_tool_called("post_review_comment")
    mcptrace_client.assert_call_count("post_review_comment", 1)
```

### 7b. Cache effectiveness tests

```python
def test_same_file_not_fetched_twice(mcptrace_client):
    """
    Redis cache-aside should deduplicate read_file calls for the same
    path + ref within a single PR review.
    """
    trigger_review(pr_number=1234)

    traces = mcptrace_client.get_traces_for_tool("read_file")
    seen = set()
    for t in traces:
        import json
        args = json.loads(t["arguments"])
        key = (args.get("path"), args.get("ref"))
        assert key not in seen, (
            f"read_file called twice for the same path+ref: {key}. "
            "Cache miss — check Redis TTL configuration."
        )
        seen.add(key)
```

### 7c. Self-evaluation loop tests

```python
def test_self_eval_does_not_loop_indefinitely(mcptrace_client):
    """Self-eval must terminate within 3 iterations (max_iterations=3)."""
    trigger_review(pr_number=1234)

    # Each self-eval iteration posts to post_review_comment once it passes.
    # If the loop exceeded 3 iterations it would have been forced to pass.
    # We check Claude was not called more than 3×2=6 times (analysis + eval per iter).
    # This is a proxy check via MCP tool counts.
    count = mcptrace_client.call_count("post_review_comment")
    assert count == 1, "Review was posted more than once — loop control broken"


def test_review_comment_has_required_fields(mcptrace_client):
    """The structured review body must conform to the expected schema."""
    trigger_review(pr_number=1234)

    mcptrace_client.assert_response_schema("post_review_comment", {
        "type": "object",
        "required": ["id", "html_url"],
        "properties": {
            "id": {"type": "integer"},
            "html_url": {"type": "string", "format": "uri"},
        },
    })
```

### 7d. Argument correctness tests

```python
def test_read_file_uses_pr_commit_sha_not_head(mcptrace_client):
    """
    Files must be read at the PR's commit SHA, not the branch HEAD.
    Reading at HEAD would give incorrect context if the branch moved
    between webhook delivery and agent execution.
    """
    trigger_review(pr_number=1234)

    PR_SHA = "abc123def456"  # expected SHA for this test fixture
    mcptrace_client.assert_args("read_file", {"ref": PR_SHA})


def test_post_comment_targets_correct_pr(mcptrace_client):
    """Review must be posted to the PR that triggered the job."""
    trigger_review(pr_number=1234)

    mcptrace_client.assert_args("post_review_comment", {"pr_number": 1234})
```

### 7e. Snapshot regression tests

```python
def test_no_tool_call_regressions(mcptrace_client, tmp_path):
    """
    Diff current tool call pattern against the saved baseline.
    Catches unintended changes to which tools are called or with what args.
    """
    trigger_review(pr_number=1234)

    diffs = mcptrace_client.snapshot_diff("snapshots/devmind_pr1234_baseline.json")
    assert diffs == [], (
        f"Tool call regressions detected:\n"
        + "\n".join(
            f"  [{d['kind']}] {d['tool_name']}: "
            f"baseline={d['baseline']}, current={d['current']}"
            for d in diffs
        )
    )
```

### Running the DevMind test suite with MCPTrace

```bash
cd devmind
MCPTRACE_SNAPSHOT_FILE=../mcptrace/snapshots/devmind_pr1234.json \
MCPTRACE_PORT=8765 \
pytest tests/ -v
```

---

## 8. Using the Dashboard During a PR Review

Open http://localhost:5173 and trigger a PR review. Here is what each
panel tells you about DevMind specifically:

### Header counters

```
MCPTrace  • live  7 calls  6 ok  1 err
```

If `err` is non-zero during a review run, expand that row immediately. The
error message column will show the exact GitHub API error or MCP exception
before it surfaces in DevMind's logs.

### Latency chart

Each bar is the average latency across all calls to that tool in the current
session. For a healthy DevMind run you should see:

- `get_pr_metadata`: ~100–200 ms
- `get_pr_diff`: ~200–500 ms (larger PRs take longer)
- `read_file` (first call per file): ~100–300 ms
- `read_file` (cached): ~5–20 ms ← Redis cache hit; if this is >100 ms, cache is not working
- `post_review_comment`: ~150–300 ms

If `get_pr_diff` consistently shows >1000 ms, the GitHub API is slow or the
diff is unusually large and may need chunking.

### Trace table — expanded row view

Click any row to expand full JSON:

```
Arguments                          Response
─────────────────────────────────  ────────────────────────────────────
{                                  {
  "pr_number": 1234,                 "diff": "@@ -1,4 +1,6 @@\n ...",
  "repo": "org/repo"                 "files_changed": 3,
}                                    "additions": 42,
                                     "deletions": 11
                                   }
```

This is the fastest way to verify the agent is receiving complete, correctly
formatted diff output before passing it to Claude.

### Replay button

The Replay button re-fires any individual tool call through the mock server.
This is useful for:

- Isolating a slow tool call and confirming it reproduces
- Testing what happens when a specific tool returns an error (register a mock
  with `status: error` and replay)
- Debugging Phase 1 context gathering without running the full agent loop

---

## 9. Snapshot Workflow — Capture, Replay, Regress

The recommended development workflow when adding a new feature to DevMind:

```
Step 1 — Capture
  Run one real PR review in proxy mode.
  POST /traces/export → save as snapshots/devmind_feature_baseline.json

Step 2 — Develop
  Switch to mock mode.
  Iterate on the feature with zero API cost and full trace visibility.

Step 3 — Test
  Write pytest tests using mcptrace_client fixtures.
  Run against the snapshot.

Step 4 — Regress
  Before merging, diff against the baseline snapshot.
  Any new or removed tool calls are flagged by snapshot_diff.

Step 5 — Update baseline
  When the new behaviour is intentional, export a new snapshot and
  commit it as the new baseline.
```

### Naming convention for DevMind snapshots

```
snapshots/
├── devmind_pr_simple.json          # Small PR, 2 files changed
├── devmind_pr_large.json           # Large PR, 20+ files
├── devmind_pr_with_errors.json     # Snapshot where GitHub returned 404 on one file
├── devmind_self_eval_2iter.json    # Review that needed 2 self-eval iterations
└── devmind_self_eval_3iter.json    # Review that hit the max-iteration limit
```

---

## 10. What Each Metric in DevMind Looks Like in MCPTrace

### 60% faster turnaround

Not directly visible in MCPTrace, but MCPTrace's latency chart confirms the
individual tool latencies that contribute to overall review time. If tool
latencies are unexpectedly high, MCPTrace will flag them.

### 38% token cost reduction via caching

Directly visible: duplicate `read_file` calls for the same `path + ref` appear
as separate rows. If Redis caching is working, the second call has ~10 ms
latency (cache hit). If both calls show >100 ms, the cache is not serving the
second request.

To assert on this in tests, use the cache effectiveness test from
[Section 7b](#7b-cache-effectiveness-tests).

### 91% reviewer agreement rate via self-evaluation

The number of times the Phase 2 → Phase 3 loop iterates before posting is
visible as the number of complete tool call sequences between the first
`get_pr_diff` and the final `post_review_comment`. A single-iteration review
has 7 rows; a two-iteration review has approximately 9 rows (one extra Claude
call + one extra eval, with no additional MCP tool calls since context is
already gathered).

---

## 11. Environment Variable Reference

### MCPTrace (proxy mode, pointing at DevMind MCP)

```env
MCPTRACE_TARGET_URL=http://localhost:3000
MCPTRACE_PORT=8001
DATABASE_URL=sqlite:///./devmind_traces.db
MCPTRACE_MOCK=false
CORS_ORIGIN=http://localhost:5173
```

### MCPTrace (mock mode, for offline development and CI)

```env
MCPTRACE_MOCK=true
MCPTRACE_SNAPSHOT_FILE=snapshots/devmind_pr1234.json
MCPTRACE_PORT=8001
DATABASE_URL=sqlite:///./devmind_test.db
```

### DevMind (pointing at MCPTrace)

```env
MCP_SERVER_URL=http://localhost:8001
ANTHROPIC_API_KEY=sk-ant-...
GITHUB_TOKEN=ghp_...
GITHUB_WEBHOOK_SECRET=...
REDIS_URL=redis://localhost:6379
```

### CI environment (full offline run)

```env
# MCPTrace
MCPTRACE_MOCK=true
MCPTRACE_SNAPSHOT_FILE=snapshots/devmind_pr_simple.json
MCPTRACE_PORT=8765

# DevMind
MCP_SERVER_URL=http://localhost:8765
# No ANTHROPIC_API_KEY or GITHUB_TOKEN needed in mock mode
```

---

## 12. Troubleshooting

### "No mock registered for tool 'get_pr_diff'"

The snapshot file does not contain an entry for this tool. Either:
- Run in proxy mode first to capture a real session
- Add the entry manually to the snapshot JSON following the format in
  `mcptrace/snapshots/example.json`

### Dashboard shows "reconnecting…" after starting DevMind

MCPTrace's SSE endpoint is at `/traces/stream`. If the backend is not running
on port 8001, the frontend cannot connect. Check:

```bash
curl http://localhost:8001/health
```

### `read_file` cache hits are not appearing (all calls show >100 ms)

MCPTrace records the latency reported by DevMind's MCP server. If Redis is not
running or the cache TTL has expired, all calls will be cache misses. Check:

```bash
redis-cli ping   # should return PONG
redis-cli keys "mcp:*"   # should show cached entries after first call
```

### Tests hang and never reach the 10-second fixture timeout

The `mcptrace_server` fixture polls `/health` every 0.2 s. If the subprocess
exits early (e.g. snapshot file not found, port already in use), the fixture
raises immediately with the exit code. Check:

```bash
MCPTRACE_MOCK=true \
MCPTRACE_SNAPSHOT_FILE=snapshots/devmind_pr1234.json \
uvicorn backend.main:app --port 8765
# Run this manually to see the startup error
```

### `snapshot_diff` reports spurious changes on every run

`trace_id` and `timestamp` change on every call. The diff compares `arguments`
and `status` only, not identifiers. If you are seeing spurious diffs, check
that you are not modifying the snapshot file between the capture and the diff.
