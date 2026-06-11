"""SQLModel schema for MCPTrace trace entries."""

import uuid
from datetime import datetime
from typing import Literal, Optional

from sqlmodel import Field, SQLModel


class TraceEntry(SQLModel, table=True):
    """A single recorded MCP tool call, capturing the full request/response lifecycle."""

    __tablename__ = "trace_entries"

    trace_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        primary_key=True,
        index=True,
    )
    tool_name: str = Field(index=True)
    arguments: str = Field(description="JSON-serialized arguments dict")
    response: Optional[str] = Field(default=None, description="JSON-serialized response dict")
    latency_ms: Optional[float] = Field(default=None)
    timestamp: datetime = Field(default_factory=datetime.utcnow, index=True)
    status: str = Field(default="success", description='"success" or "error"')
    error_message: Optional[str] = Field(default=None)


class TraceEntryRead(SQLModel):
    """Pydantic read schema for TraceEntry — safe to serialize over the wire."""

    trace_id: str
    tool_name: str
    arguments: str
    response: Optional[str] = None
    latency_ms: Optional[float] = None
    timestamp: datetime
    status: str
    error_message: Optional[str] = None
