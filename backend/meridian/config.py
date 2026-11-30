"""Meridian runtime configuration.

All Meridian state lives under ``MERIDIAN_HOME`` (default ``~/.meridian``).
Meridian never writes to any agent's configuration directory, to Catalyst, or
to global environment variables. Settings come only from ``MERIDIAN_*``
process environment variables; no ``.env`` file is auto-loaded, so a stray
``.env`` in the working directory can't silently change behaviour.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from meridian import __version__


def _home() -> Path:
    return Path.home()


class MeridianSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MERIDIAN_", case_sensitive=False, extra="ignore")

    service_name: str = "meridian-backend"
    version: str = __version__
    host: str = "127.0.0.1"
    port: int = 8000

    home: Path = Field(default_factory=lambda: _home() / ".meridian")
    db_path: Path | None = None
    # Explicit dashboard origins. Used for CORS, the HTTP Origin guard and the
    # WebSocket Origin check. Wildcards are rejected at startup.
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    # Host headers accepted (blocks DNS rebinding). Ports are not part of the match.
    allowed_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "localhost", "[::1]", "test"])
    ws_ticket_ttl_sec: float = 60.0

    # ---- execution limits -------------------------------------------------
    default_step_timeout_sec: float = 900.0
    max_concurrent_executions: int = 3
    cancel_grace_sec: float = 3.0
    max_output_bytes: int = 2_000_000  # per step, after which output is truncated
    max_line_chars: int = 64_000  # longer lines are truncated before parsing
    max_prompt_chars: int = 24_000  # argv limit safety margin on Windows (32k)

    # ---- workspaces --------------------------------------------------------
    worktree_root: Path = Field(default_factory=lambda: _home() / "meridian-worktrees")
    validate_workspaces: bool = True  # require cwd is a git worktree on the expected branch

    # ---- Agent "claude" -> Claude Pro (cpro) --------------------------------
    # cpro's wrapper sets CLAUDE_CONFIG_DIR and clears all routing variables, then
    # runs Claude Code. Meridian reproduces that environment and calls the
    # Claude Code binary directly (never through cmd.exe, which would re-parse
    # the prompt). See docs/CLI_VERIFICATION.md.
    claude_code_executable: Path | None = None  # auto-resolved when unset
    cpro_config_dir: Path = Field(default_factory=lambda: _home() / ".claude-pro")
    cpro_model: str | None = None  # None -> the profile's own default
    cpro_effort: str | None = None

    # ---- Agent "gemini" -> Gemini-backed Claude Code (claude via LiteLLM) ---
    # Routing (ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY) is read at launch from the
    # user's persistent (User-scope) environment, never from this process, so a
    # Meridian started inside a cpro session can't leak Claude Pro identity.
    gemini_model: str | None = "gemini-3.8-flash"
    gemini_effort: str | None = "high"

    # ---- Agent "antigravity" -> agy -----------------------------------------
    agy_executable: str = "agy"
    agy_model: str | None = None
    agy_effort: str | None = None

    # ---- Paused agents --------------------------------------------------------
    # Agents listed here keep their adapter, worktree and dashboard panel, but
    # Meridian never dispatches to them, never deep-probes them, and default
    # agent sets (parallel / consensus / collaborative / pipeline) skip them.
    # Reactivate by restarting with MERIDIAN_PAUSED_AGENTS='[]'.
    # Antigravity is paused (quota unavailable) until the operator reactivates it explicitly:
    # MERIDIAN_PAUSED_AGENTS='[]' (docs/OPERATIONS.md). Never reactivated automatically.
    paused_agents: list[str] = Field(default_factory=lambda: ["antigravity"])
    paused_reason: str = "quota unavailable"
    # A pending approval request expires after this many hours (its execution is cancelled).
    approval_ttl_hours: float = 24.0
    # Resource bounds: mutating requests per client per minute, and executions that may be
    # queued or running at once (beyond max_concurrent_executions they wait in QUEUED).
    rate_limit_per_minute: int = 240
    max_active_executions: int = 20

    # ---- Display-only account labels (never read from the CLI profiles) ------
    # Shown on the dashboard panels; empty by default so no personal data is
    # embedded in code. Example: MERIDIAN_CPRO_ACCOUNT_LABEL="me@example.com (Claude Pro)".
    cpro_account_label: str = ""
    gemini_account_label: str = ""
    agy_account_label: str = ""

    # ---- Approval gates -------------------------------------------------------
    # Upgrading an existing database is a migration: it needs explicit approval
    # (MERIDIAN_APPROVE_MIGRATIONS=1 for one start, or `python -m meridian.db.migrate
    # --approve`). A brand-new database is created without asking.
    approve_migrations: bool = False

    def is_paused(self, agent_id: object) -> bool:
        value = getattr(agent_id, "value", agent_id)
        return str(value) in {a.strip().lower() for a in self.paused_agents}

    @property
    def resolved_db_path(self) -> Path:
        return self.db_path if self.db_path is not None else self.home / "meridian.db"

    @property
    def database_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.resolved_db_path.resolve().as_posix()}"

    def ensure_directories(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "logs").mkdir(exist_ok=True)
        self.resolved_db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> MeridianSettings:
    settings = MeridianSettings()
    settings.ensure_directories()
    return settings


def display_path(path: Path | str) -> str:
    """Render a path for API output without exposing the local home directory."""
    p = Path(path)
    try:
        return "~/" + p.resolve().relative_to(_home().resolve()).as_posix()
    except ValueError:
        return p.name or str(p)
