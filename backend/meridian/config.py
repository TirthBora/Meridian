"""Configuration management for Meridian.

Provides isolated path resolution under ~/.meridian/ and environment overrides.
Never touches or reads external project settings (e.g. Catalyst or Claude Code config).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MeridianSettings(BaseSettings):
    """Runtime configuration for Meridian orchestration backend."""

    model_config = SettingsConfigDict(
        env_prefix="MERIDIAN_",
        case_sensitive=False,
        extra="ignore",
    )

    # Core service settings
    app_name: str = "Meridian Unified Intelligence Infrastructure"
    version: str = "0.1.0"
    host: str = "127.0.0.1"
    port: int = 8000
    debug: bool = False

    # Isolation & filesystem boundaries
    home_dir: Path = Field(
        default_factory=lambda: Path(os.environ.get("MERIDIAN_HOME", Path.home() / ".meridian"))
    )

    # CORS origins
    cors_origins: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # Database configuration
    db_filename: str = "meridian.db"
    echo_sql: bool = False

    # Scheduler and execution limits
    max_concurrent_agents: int = 4
    default_step_timeout_sec: int = 300
    keep_process_alive_sec: int = 60

    # Agent CLI commands (invoked with existing host authentication)
    claude_cmd: str = "claude"
    gemini_cmd: str = "gemini"
    antigravity_cmd: str = "antigravity"

    def ensure_directories(self) -> None:
        """Create required runtime directories under meridian home."""
        self.home_dir.mkdir(parents=True, exist_ok=True)
        (self.home_dir / "db").mkdir(parents=True, exist_ok=True)
        (self.home_dir / "logs").mkdir(parents=True, exist_ok=True)
        (self.home_dir / "workspaces").mkdir(parents=True, exist_ok=True)
        (self.home_dir / "reviews").mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> Path:
        """Path to SQLite database file."""
        return self.home_dir / self.db_filename

    @property
    def db_url(self) -> str:
        """Async SQLAlchemy SQLite connection URL."""
        return f"sqlite+aiosqlite:///{self.db_path.as_posix()}"

    @property
    def sync_db_url(self) -> str:
        """Sync SQLAlchemy SQLite connection URL (for migrations/inspection)."""
        return f"sqlite:///{self.db_path.as_posix()}"


# Global cached settings instance
_settings: MeridianSettings | None = None


def get_settings() -> MeridianSettings:
    """Get or initialize Meridian settings with runtime directories verified."""
    global _settings
    if _settings is None:
        _settings = MeridianSettings()
        _settings.ensure_directories()
    return _settings
