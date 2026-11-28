"""Antigravity CLI adapter with mock execution fallback."""

import asyncio
import time
from typing import Any

from meridian.adapters.base import (
    AgentEvent,
    AgentProbeResult,
    AgentRunResult,
    BaseAdapter,
    EventCallback,
)
from meridian.schemas.agents import AgentHealth, AgentId


class AntigravityAdapter(BaseAdapter):
    """Adapter for Antigravity (`agy`) with optional mock execution support."""

    agent_id = AgentId.ANTIGRAVITY
    cli_command = "agy"
    default_capabilities = ["frontend", "ui", "dashboard", "nextjs", "css", "chart"]

    def __init__(self, *args: Any, allow_mock: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.allow_mock = allow_mock

    def build_command(self, prompt: str) -> list[str]:
        """Build non-interactive Antigravity CLI command."""
        return [self.cli_command, "run", "--prompt", prompt, "--format", "json"]

    async def probe(self, timeout_seconds: float = 10.0) -> AgentProbeResult:
        result = await super().probe(timeout_seconds=timeout_seconds)
        if not result.available and self.allow_mock:
            return AgentProbeResult(
                agent_id=self.agent_id,
                available=True,
                health=AgentHealth.READY,
                cli_version="agy-mock-0.1.0",
                capabilities=list(self.default_capabilities),
                detail="Mock mode enabled",
            )
        return result

    async def run(
        self,
        prompt: str,
        on_event: EventCallback | None = None,
        timeout_seconds: float = 300.0,
    ) -> AgentRunResult:
        exe = self.resolve_executable()
        if exe or not self.allow_mock:
            return await super().run(
                prompt=prompt, on_event=on_event, timeout_seconds=timeout_seconds
            )

        start_ns = time.monotonic_ns()
        output = self.redactor.redact(f"[antigravity-mock] Processed prompt: {prompt[:200]}")
        if on_event:
            maybe = on_event(AgentEvent(event_type="text", message=output, level="info"))
            if asyncio.iscoroutine(maybe):
                await maybe
        duration_ms = int((time.monotonic_ns() - start_ns) / 1_000_000)
        return AgentRunResult(
            agent_id=self.agent_id,
            exit_code=0,
            output_text=output,
            duration_ms=duration_ms,
            input_tokens=0,
            output_tokens=0,
            estimated_cost_usd=0.0,
            model="antigravity-mock",
        )
