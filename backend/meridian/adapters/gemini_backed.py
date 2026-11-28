"""Agent ``gemini``: the user's Gemini-backed Claude Code environment (``claude``).

This is Claude Code (not Gemini CLI) with its default config dir
(``~/.claude``) and routing from the user's persistent environment:
``ANTHROPIC_BASE_URL`` -> a local LiteLLM proxy that maps model names to
Vertex AI Gemini. The routing values are read at launch from the User-scope
environment (HKCU\\Environment), never inherited from this process, and the
key is redacted from all output. Nothing is written anywhere.

Default model ``gemini-3.8-flash`` with effort ``high`` (configurable via
MERIDIAN_GEMINI_MODEL / MERIDIAN_GEMINI_EFFORT); the proxy exposes that name
directly. Claude Code prices every model at Anthropic rates, so its
``total_cost_usd`` is wrong for Gemini and is not stored (CostBasis.UNRELIABLE).
"""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from meridian.adapters.claude_code import ClaudeCodeAdapter
from meridian.adapters.executables import user_scope_env
from meridian.schemas.enums import AgentId, CostBasis

ROUTING_VARS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


class GeminiBackedClaudeAdapter(ClaudeCodeAdapter):
    agent_id = AgentId.GEMINI
    display_name = "Gemini-backed Claude Code"
    provider = "vertex_ai (via LiteLLM)"
    cost_basis = CostBasis.UNRELIABLE

    def routing(self) -> dict[str, str]:
        return user_scope_env(ROUTING_VARS)

    def model(self) -> str | None:
        return self.settings.gemini_model

    def effort(self) -> str | None:
        return self.settings.gemini_effort

    def extra_env(self) -> dict[str, str]:
        routing = self.routing()
        if "ANTHROPIC_BASE_URL" not in routing:
            raise ValueError("Gemini routing not configured: ANTHROPIC_BASE_URL is not set for this user")
        return routing  # no CLAUDE_CONFIG_DIR: Claude Code's default (~/.claude)

    def secret_literals(self) -> list[str]:
        routing = self.routing()
        return [routing[k] for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN") if k in routing]

    def auth_profile(self) -> str | None:
        url = self.routing().get("ANTHROPIC_BASE_URL")
        host = urlparse(url).netloc if url else "unconfigured"
        return f"default Claude Code profile (~/.claude) via proxy {host}"

    async def health_check(self) -> tuple[bool, str | None]:
        url = self.routing().get("ANTHROPIC_BASE_URL")
        if not url:
            return False, "ANTHROPIC_BASE_URL not set in the user environment"
        target = url.rstrip("/") + "/health/liveliness"
        try:
            async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
                response = await client.get(target)
            if response.status_code == 200:
                return True, f"proxy {urlparse(url).netloc} alive"
            return False, f"proxy {urlparse(url).netloc} returned HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            return False, f"proxy {urlparse(url).netloc} unreachable: {type(exc).__name__}"
