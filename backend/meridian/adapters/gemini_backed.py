"""Agent ``gemini``: the user's Gemini-backed Claude Code environment (``claude``).

This is Claude Code (not Gemini CLI) with its default config dir
(``~/.claude``) and routing from the user's persistent environment:
``ANTHROPIC_BASE_URL`` -> a local LiteLLM proxy that maps model names to
Vertex AI Gemini. The routing values are resolved at launch by
``resolve_routing``: the user's persistent environment (HKCU\\Environment)
first, otherwise routing variables explicitly set in Meridian's process
environment; always one source as a set, only the three routing names, never
general inheritance. The key is redacted from all output. Nothing is written.

Default model ``gemini-3.8-flash`` with effort ``high`` (configurable via
MERIDIAN_GEMINI_MODEL / MERIDIAN_GEMINI_EFFORT); the proxy exposes that name
directly. Claude Code prices every model at Anthropic rates, so its
``total_cost_usd`` is wrong for Gemini and is not stored (CostBasis.UNRELIABLE).
"""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from meridian.adapters.claude_code import ClaudeCodeAdapter
from meridian.adapters.executables import Routing, resolve_routing
from meridian.schemas.enums import AgentId, CostBasis

ROUTING_VARS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


class GeminiBackedClaudeAdapter(ClaudeCodeAdapter):
    agent_id = AgentId.GEMINI
    display_name = "Gemini-backed Claude Code"
    provider = "vertex_ai (via LiteLLM)"
    cost_basis = CostBasis.UNRELIABLE

    def resolved_routing(self) -> Routing:
        return resolve_routing(ROUTING_VARS)

    def routing(self) -> dict[str, str]:
        return self.resolved_routing().values

    def routing_source(self) -> str:
        try:
            return self.resolved_routing().source
        except ValueError:
            return "invalid"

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
        try:
            routing = self.resolved_routing()
        except ValueError as exc:
            return f"default Claude Code profile (~/.claude); routing invalid: {exc}"
        url = routing.values.get("ANTHROPIC_BASE_URL")
        host = urlparse(url).hostname if url else "unconfigured"
        port = f":{urlparse(url).port}" if url and urlparse(url).port else ""
        return f"default Claude Code profile (~/.claude) via proxy {host}{port} (routing from {routing.source})"

    async def health_check(self) -> tuple[bool, str | None]:
        try:
            url = self.routing().get("ANTHROPIC_BASE_URL")
        except ValueError as exc:
            return False, f"routing invalid: {exc}"
        if not url:
            return False, "ANTHROPIC_BASE_URL not set in the user or process environment"
        target = url.rstrip("/") + "/health/liveliness"
        try:
            async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
                response = await client.get(target)
            if response.status_code == 200:
                return True, f"proxy {urlparse(url).netloc} alive"
            return False, f"proxy {urlparse(url).netloc} returned HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            return False, f"proxy {urlparse(url).netloc} unreachable: {type(exc).__name__}"
