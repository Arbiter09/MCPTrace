"""Application configuration loaded from environment variables."""

from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All runtime configuration for MCPTrace, sourced from environment variables."""

    # Target MCP server to proxy calls to (required in proxy mode)
    mcptrace_target_url: Optional[str] = None

    # SQLite database URL
    database_url: str = "sqlite:///./mcptrace.db"

    # Port the MCPTrace server listens on
    mcptrace_port: int = 8000

    # When True, replay responses from a snapshot file instead of forwarding
    mcptrace_mock: bool = False

    # Path to the JSON snapshot file used in mock mode
    mcptrace_snapshot_file: Optional[str] = None

    # CORS origin for the Vite dev server
    cors_origin: str = "http://localhost:5173"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
