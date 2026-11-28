"""Registry for Meridian agent adapters and live capability probing."""

import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from meridian.adapters.antigravity import AntigravityAdapter
from meridian.adapters.base import AgentProbeResult, BaseAdapter
from meridian.adapters.claude import ClaudeAdapter
from meridian.adapters.gemini import GeminiAdapter
from meridian.config import MeridianSettings, get_settings
from meridian.db.models import AgentModel
from meridian.schemas.agents import AgentId


class AdapterRegistry:
    """Central registry resolving AgentId to concrete BaseAdapter instances."""

    def __init__(self, settings: MeridianSettings | None = None) -> None:
        self.settings = settings or get_settings()
        root = Path(self.settings.worktree_root)
        self._adapters: dict[AgentId, BaseAdapter] = {
            AgentId.CLAUDE: ClaudeAdapter(
                worktree_path=root / "claude-backend-orchestration"
            ),
            AgentId.GEMINI: GeminiAdapter(
                worktree_path=root / "gemini-research-security-validation"
            ),
            AgentId.ANTIGRAVITY: AntigravityAdapter(
                worktree_path=root / "antigravity-frontend-dashboard"
            ),
        }

    def get(self, agent_id: AgentId | str) -> BaseAdapter:
        """Return the adapter for agent_id, raising KeyError if unknown."""
        key = agent_id if isinstance(agent_id, AgentId) else AgentId(agent_id)
        return self._adapters[key]

    def register(self, agent_id: AgentId, adapter: BaseAdapter) -> None:
        """Register or override an adapter instance (useful for testing)."""
        self._adapters[agent_id] = adapter

    def all(self) -> list[BaseAdapter]:
        """Return all registered adapters."""
        return list(self._adapters.values())

    async def probe_agent(self, agent_id: AgentId | str, db: Session) -> AgentProbeResult:
        """Probe an agent's CLI and persist the result in the agents table."""
        adapter = self.get(agent_id)
        probe_result = await adapter.probe()
        row = db.get(AgentModel, adapter.agent_id.value)
        if row is not None:
            row.available = probe_result.available
            row.health = probe_result.health.value
            row.cli_version = probe_result.cli_version
            row.capabilities_json = json.dumps(probe_result.capabilities)
            row.last_probed_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(row)
        return probe_result

    async def probe_all(self, db: Session) -> list[AgentProbeResult]:
        """Probe all registered agents and update database status."""
        results: list[AgentProbeResult] = []
        for adapter in self.all():
            results.append(await self.probe_agent(adapter.agent_id, db))
        return results
