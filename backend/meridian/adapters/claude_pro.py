"""Agent ``claude``: the user's Claude Pro environment (``cpro``).

``cpro`` is a wrapper (claude-pro.cmd) that sets
``CLAUDE_CONFIG_DIR=%USERPROFILE%\\.claude-pro``, clears every
``ANTHROPIC_*``/Vertex/Bedrock/Foundry/LiteLLM variable, and runs Claude Code.
This adapter reproduces exactly that environment and calls the Claude Code
binary directly with an argv list, because launching the .cmd wrapper would
send the prompt through cmd.exe parsing. Authentication stays in the user's
``.claude-pro`` profile; Meridian never reads or writes it.
"""

from __future__ import annotations

from meridian.adapters.claude_code import ClaudeCodeAdapter
from meridian.config import display_path
from meridian.schemas.enums import AgentId, CostBasis


class ClaudeProAdapter(ClaudeCodeAdapter):
    agent_id = AgentId.CLAUDE
    display_name = "Claude Pro"
    provider = "anthropic"
    # Billed by the Claude Pro subscription. Claude Code's total_cost_usd is an
    # API-list-price figure; it is kept as reported_cost_usd, never as spend.
    cost_basis = CostBasis.SUBSCRIPTION

    def model(self) -> str | None:
        return self.settings.cpro_model

    def effort(self) -> str | None:
        return self.settings.cpro_effort

    def extra_env(self) -> dict[str, str]:
        return {"CLAUDE_CONFIG_DIR": str(self.settings.cpro_config_dir)}

    def auth_profile(self) -> str | None:
        return f"claude-pro profile ({display_path(self.settings.cpro_config_dir)})"
