"""AgentId -> adapter instances, each bound to its own worktree and branch."""

from __future__ import annotations

from meridian.adapters.antigravity import AntigravityAdapter
from meridian.adapters.base import BaseAgentAdapter
from meridian.adapters.claude_pro import ClaudeProAdapter
from meridian.adapters.gemini_backed import GeminiBackedClaudeAdapter
from meridian.adapters.process import ProcessRunner
from meridian.config import MeridianSettings
from meridian.db.seed import DEFINITIONS_BY_ID, worktree_for
from meridian.schemas.enums import AgentId

ADAPTER_CLASSES: dict[AgentId, type[BaseAgentAdapter]] = {
    AgentId.CLAUDE: ClaudeProAdapter,
    AgentId.GEMINI: GeminiBackedClaudeAdapter,
    AgentId.ANTIGRAVITY: AntigravityAdapter,
}


class AdapterRegistry:
    def __init__(self, settings: MeridianSettings, runner: ProcessRunner | None = None) -> None:
        self.settings = settings
        # Separate runners: one agent's bookkeeping can never touch another's processes.
        self._adapters: dict[AgentId, BaseAgentAdapter] = {}
        for agent_id, cls in ADAPTER_CLASSES.items():
            defn = DEFINITIONS_BY_ID[agent_id]
            self._adapters[agent_id] = cls(
                settings=settings,
                workspace=worktree_for(defn, settings),
                expected_branch=defn.branch,
                runner=runner or ProcessRunner(grace_sec=settings.cancel_grace_sec),
            )

    def get(self, agent_id: AgentId | str) -> BaseAgentAdapter:
        return self._adapters[AgentId(agent_id)]

    def register(self, adapter: BaseAgentAdapter) -> None:
        """Replace an adapter (tests inject fakes here)."""
        self._adapters[adapter.agent_id] = adapter

    def all(self) -> list[BaseAgentAdapter]:
        return list(self._adapters.values())
