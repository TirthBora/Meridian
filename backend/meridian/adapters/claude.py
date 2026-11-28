"""Claude Code CLI adapter with stream-json parsing and env isolation."""

from pathlib import Path
from typing import Any

from meridian.adapters.base import AgentEvent, BaseAdapter
from meridian.schemas.agents import AgentId


class ClaudeAdapter(BaseAdapter):
    """Adapter for the Claude Code CLI (`claude`)."""

    agent_id = AgentId.CLAUDE
    cli_command = "claude"
    default_capabilities = ["backend", "orchestration", "code", "refactor", "mcp"]

    def __init__(
        self,
        worktree_path: Path | str,
        config_dir: Path | str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(worktree_path=worktree_path, **kwargs)
        self.config_dir = Path(config_dir) if config_dir else None

    def _extra_env(self) -> dict[str, str]:
        if self.config_dir is not None:
            return {"CLAUDE_CONFIG_DIR": str(self.config_dir)}
        return {}

    def build_command(self, prompt: str) -> list[str]:
        """Build non-interactive Claude Code stream-json command."""
        return [
            self.cli_command,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
        ]

    def _extract_text_from_json(self, payload: dict[str, Any]) -> str:
        """Extract assistant or result text from Claude stream-json events."""
        if payload.get("type") == "assistant":
            message = payload.get("message", {})
            if isinstance(message, dict):
                content = message.get("content", [])
                if isinstance(content, list):
                    parts = [
                        item.get("text", "")
                        for item in content
                        if isinstance(item, dict) and item.get("type") == "text"
                    ]
                    joined = "".join(parts)
                    if joined:
                        return joined
        return super()._extract_text_from_json(payload)

    def _normalize_json_event(self, payload: dict[str, Any]) -> AgentEvent:
        event = super()._normalize_json_event(payload)
        if payload.get("type") == "result" and payload.get("is_error"):
            event.level = "error"
        return event
