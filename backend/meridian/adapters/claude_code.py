"""Shared parsing for Claude Code's ``--output-format stream-json`` NDJSON.

Both the Claude Pro and the Gemini-backed environments run Claude Code, so
they share this parser, but they are separate adapters with separate
executables configuration, environments, auth and cost semantics.

Event shapes verified 2026-11-28 (docs/CLI_VERIFICATION.md):
``system`` (init / thinking_tokens), ``assistant`` (message.content[] of
text / thinking / tool_use, message.model), ``user`` (tool results),
``rate_limit_event``, and a final ``result`` (result, is_error, usage,
total_cost_usd, session_id).
"""

from __future__ import annotations

from abc import abstractmethod
from typing import Any

from meridian.adapters.base import (
    AgentEvent,
    BaseAgentAdapter,
    ParseState,
    as_int,
    load_json,
)
from meridian.adapters.executables import resolve_claude_code
from meridian.schemas.enums import CostBasis


class ClaudeCodeAdapter(BaseAgentAdapter):
    cost_basis: CostBasis

    def executable(self) -> list[str]:
        return [str(resolve_claude_code(self.settings.claude_code_executable))]

    @abstractmethod
    def model(self) -> str | None: ...

    @abstractmethod
    def effort(self) -> str | None: ...

    def build_args(self, prompt: str) -> list[str]:
        args = ["-p", "--output-format", "stream-json", "--verbose"]
        if self.model():
            args += ["--model", self.model()]  # type: ignore[list-item]
        if self.effort():
            args += ["--effort", self.effort()]  # type: ignore[list-item]
        return [*args, prompt]

    def parse_line(self, line: str, state: ParseState) -> list[AgentEvent]:
        payload = load_json(line)
        if payload is None:
            return [AgentEvent(kind="status", text=line)] if line.strip() else []
        kind = payload.get("type")
        state.session_id = payload.get("session_id") or state.session_id
        if kind == "assistant":
            return self._assistant(payload, state)
        if kind == "user":
            return [AgentEvent(kind="tool", text="tool result received")]
        if kind == "result":
            return self._result(payload, state)
        if kind == "system":
            subtype = payload.get("subtype")
            if subtype == "init":
                return [AgentEvent(kind="status", text="session started")]
            return []
        return []

    def _assistant(self, payload: dict[str, Any], state: ParseState) -> list[AgentEvent]:
        message = payload.get("message") or {}
        if isinstance(message.get("model"), str) and message["model"]:
            state.model = message["model"]
        events: list[AgentEvent] = []
        for block in message.get("content") or []:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text" and block.get("text"):
                state.text_parts.append(block["text"])
                events.append(AgentEvent(kind="text", text=block["text"]))
            elif btype == "thinking":
                events.append(AgentEvent(kind="thinking", text="(thinking)"))
            elif btype == "tool_use":
                events.append(AgentEvent(kind="tool", text=f"tool: {block.get('name', '?')}"))
        return events

    def _result(self, payload: dict[str, Any], state: ParseState) -> list[AgentEvent]:
        state.result_seen = True
        if isinstance(payload.get("result"), str):
            state.final_text = payload["result"]
        if payload.get("is_error") or payload.get("subtype") not in (None, "success"):
            state.result_error = (
                f"CLI reported error ({payload.get('subtype') or 'is_error'}): "
                f"{str(payload.get('result') or '')[:500]}"
            )
        usage = payload.get("usage") or {}
        report = state.usage
        report.reported = bool(usage)
        report.input_tokens = as_int(usage.get("input_tokens"))
        report.output_tokens = as_int(usage.get("output_tokens"))
        report.cache_read_tokens = as_int(usage.get("cache_read_input_tokens"))
        report.cache_write_tokens = as_int(usage.get("cache_creation_input_tokens"))
        report.cost_basis = self.cost_basis
        if self.cost_basis == CostBasis.ESTIMATED:
            try:
                report.cost_usd = float(payload.get("total_cost_usd") or 0.0)
            except (TypeError, ValueError):
                report.cost_usd = 0.0
        else:
            report.cost_usd = 0.0  # a figure we know is wrong is not stored
        level_text = "completed" if state.result_error is None else "failed"
        return [AgentEvent(kind="result", text=f"run {level_text}")]
