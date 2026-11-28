"""Gemini CLI adapter with graceful unavailable handling."""

from typing import Any

from meridian.adapters.base import AgentEvent, BaseAdapter
from meridian.schemas.agents import AgentId


class GeminiAdapter(BaseAdapter):
    """Adapter for the Gemini CLI (`gemini`), gracefully handling missing binaries."""

    agent_id = AgentId.GEMINI
    cli_command = "gemini"
    default_capabilities = ["research", "security", "review", "audit", "test", "docs"]

    def build_command(self, prompt: str) -> list[str]:
        """Build non-interactive Gemini CLI streaming command."""
        return [
            self.cli_command,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
        ]

    def _normalize_json_event(self, payload: dict[str, Any]) -> AgentEvent:
        event = super()._normalize_json_event(payload)
        if payload.get("type") == "error":
            event.level = "error"
        return event
