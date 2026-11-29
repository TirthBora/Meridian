"""Idempotent, transaction-neutral seeding of the agent registry.

``seed_agents`` only adds/updates rows in the caller's session. It never
commits, rolls back or flushes, so the caller decides the transaction
boundary. Static definition fields are kept in sync with the code; live probe
state (availability, health, version, identity, last_probed_at) is preserved.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.config import MeridianSettings
from meridian.db.models import AgentModel
from meridian.schemas.enums import AgentId


@dataclass(frozen=True)
class AgentDefinition:
    id: AgentId
    name: str
    role: str
    cli_command: str
    branch: str
    worktree_dir: str
    capabilities: tuple[str, ...]


AGENT_DEFINITIONS: tuple[AgentDefinition, ...] = (
    AgentDefinition(
        id=AgentId.CLAUDE,
        name="Claude Pro",
        role="Lead architect, backend, orchestration, MCP, integration",
        cli_command="cpro",
        branch="agent/claude-backend-orchestration",
        worktree_dir="claude-backend-orchestration",
        capabilities=("backend", "orchestration", "code", "database", "mcp", "integration"),
    ),
    AgentDefinition(
        id=AgentId.GEMINI,
        name="Gemini-backed Claude Code",
        role="Research, security, independent review, validation, optimization",
        cli_command="claude",
        branch="agent/gemini-research-security-validation",
        worktree_dir="gemini-research-security-validation",
        capabilities=("research", "security", "review", "validation", "testing", "performance"),
    ),
    AgentDefinition(
        id=AgentId.ANTIGRAVITY,
        name="Antigravity",
        role="Frontend, UI/UX, dashboard, frontend integration",
        cli_command="agy",
        branch="agent/antigravity-frontend-dashboard",
        worktree_dir="antigravity-frontend-dashboard",
        capabilities=("frontend", "ui", "ux", "dashboard", "nextjs", "testing"),
    ),
)

DEFINITIONS_BY_ID: dict[AgentId, AgentDefinition] = {d.id: d for d in AGENT_DEFINITIONS}


def worktree_for(defn: AgentDefinition, settings: MeridianSettings) -> Path:
    return Path(settings.worktree_root) / defn.worktree_dir


async def seed_agents(session: AsyncSession, settings: MeridianSettings) -> list[AgentModel]:
    rows: list[AgentModel] = []
    for defn in AGENT_DEFINITIONS:
        static = {
            "name": defn.name,
            "role": defn.role,
            "cli_command": defn.cli_command,
            "branch": defn.branch,
            "worktree_path": str(worktree_for(defn, settings)),
        }
        row = await session.get(AgentModel, defn.id.value)
        if row is None:
            row = AgentModel(id=defn.id.value, **static)
            row.capabilities = list(defn.capabilities)
            session.add(row)
        else:
            for key, value in static.items():
                if getattr(row, key) != value:
                    setattr(row, key, value)
            if not row.capabilities:
                row.capabilities = list(defn.capabilities)
        rows.append(row)
    return rows
