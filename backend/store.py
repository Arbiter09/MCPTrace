"""SQLite persistence layer for MCPTrace trace entries."""

import json
import os
from pathlib import Path
from typing import List, Optional

from sqlmodel import Session, SQLModel, create_engine, select

from backend.models import TraceEntry


def _make_engine(database_url: Optional[str] = None):
    url = database_url or os.getenv("DATABASE_URL", "sqlite:///./mcptrace.db")
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


class TraceStore:
    """Manages persistence of TraceEntry records to SQLite via SQLModel."""

    def __init__(self, database_url: Optional[str] = None) -> None:
        self.engine = _make_engine(database_url)
        SQLModel.metadata.create_all(self.engine)

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def save(self, entry: TraceEntry) -> TraceEntry:
        """Persist a TraceEntry and return it."""
        with Session(self.engine) as session:
            session.add(entry)
            session.commit()
            session.refresh(entry)
            return entry

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get_all(self) -> List[TraceEntry]:
        """Return all trace entries ordered by timestamp ascending."""
        with Session(self.engine) as session:
            return list(session.exec(select(TraceEntry).order_by(TraceEntry.timestamp)).all())

    def get_by_tool(self, tool_name: str) -> List[TraceEntry]:
        """Return all trace entries for a specific tool."""
        with Session(self.engine) as session:
            return list(
                session.exec(
                    select(TraceEntry)
                    .where(TraceEntry.tool_name == tool_name)
                    .order_by(TraceEntry.timestamp)
                ).all()
            )

    def get_by_id(self, trace_id: str) -> Optional[TraceEntry]:
        """Return a single entry by trace_id, or None."""
        with Session(self.engine) as session:
            return session.get(TraceEntry, trace_id)

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def clear(self) -> None:
        """Delete all trace entries."""
        with Session(self.engine) as session:
            entries = session.exec(select(TraceEntry)).all()
            for entry in entries:
                session.delete(entry)
            session.commit()

    # ------------------------------------------------------------------
    # Export / Import
    # ------------------------------------------------------------------

    def export_snapshot(self, path: str) -> None:
        """Write all traces to a JSON snapshot file."""
        entries = self.get_all()
        data = [
            {
                "trace_id": e.trace_id,
                "tool_name": e.tool_name,
                "arguments": json.loads(e.arguments) if e.arguments else {},
                "response": json.loads(e.response) if e.response else None,
                "latency_ms": e.latency_ms,
                "timestamp": e.timestamp.isoformat(),
                "status": e.status,
                "error_message": e.error_message,
            }
            for e in entries
        ]
        Path(path).write_text(json.dumps(data, indent=2))

    def load_snapshot(self, path: str) -> List[TraceEntry]:
        """Load a JSON snapshot file and return TraceEntry objects (not persisted)."""
        data = json.loads(Path(path).read_text())
        entries = []
        for item in data:
            entry = TraceEntry(
                trace_id=item.get("trace_id", ""),
                tool_name=item["tool_name"],
                arguments=json.dumps(item.get("arguments", {})),
                response=json.dumps(item["response"]) if item.get("response") is not None else None,
                latency_ms=item.get("latency_ms"),
                status=item.get("status", "success"),
                error_message=item.get("error_message"),
            )
            entries.append(entry)
        return entries
