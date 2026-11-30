"""Agent ``antigravity``: the user's Antigravity Pro environment (``agy``).

Uses ``agy -p <prompt> --output-format stream-json`` (flags verified from
``agy --help`` and live probes, docs/CLI_VERIFICATION.md). agy keeps its own
authentication; Meridian adds nothing to its environment.

Stream events use an ``event`` key: ``init``, ``step_update``
(state/step_type/text_delta, usage on completion) and ``result``
(status, response, usage). agy reports tokens but neither model nor cost, so
the model is always recorded as unverified and cost as unavailable.
"""

from __future__ import annotations

from typing import Any

from meridian.adapters.base import AgentEvent, BaseAgentAdapter, ParseState, as_int, load_json
from meridian.adapters.executables import resolve_plain
from meridian.schemas.enums import AgentId, CostBasis


class AntigravityAdapter(BaseAgentAdapter):
    agent_id = AgentId.ANTIGRAVITY
    display_name = "Antigravity"
    provider = "antigravity"

    def executable(self) -> list[str]:
        return [str(resolve_plain(self.settings.agy_executable))]

    def build_args(
        self,
        prompt: str,
        options: Any | None = None,
        session_id: str | None = None,
    ) -> list[str]:
        # agy has no equivalent of Claude Code's permission rules, so Meridian cannot
        # enforce a profile on it: workspace-edit work is refused outright, and read-only
        # work relies on agy's own defaults (documented limitation, KNOWN_ISSUES KI-012).
        profile = getattr(options, "permission_profile", None)
        if profile is not None and getattr(profile, "value", profile) == "workspace_edit":
            raise ValueError("antigravity cannot enforce the workspace_edit permission boundary; use claude or gemini")
        # Unlike Claude Code (boolean -p + positional prompt), agy's -p takes the
        # prompt as its value; anything else after -p would be consumed as the
        # prompt (verified live 2026-11-28). So -p and the prompt stay adjacent.
        args = ["--output-format", "stream-json"]
        if self.settings.agy_model:
            args += ["--model", self.settings.agy_model]
        if self.settings.agy_effort:
            args += ["--effort", self.settings.agy_effort]
        return [*args, "-p", prompt]

    def extra_env(self) -> dict[str, str]:
        return {}

    def auth_profile(self) -> str | None:
        return "antigravity own login"

    def parse_line(self, line: str, state: ParseState) -> list[AgentEvent]:
        payload = load_json(line)
        if payload is None:
            return [AgentEvent(kind="status", text=line)] if line.strip() else []
        event = payload.get("event")
        if event == "init":
            init = payload.get("init") or {}
            state.session_id = payload.get("conversation_id") or init.get("conversation_id")
            return [AgentEvent(kind="status", text="session started")]
        if event == "step_update":
            return self._step(payload.get("step_update") or {}, state)
        if event == "result":
            return self._result(payload.get("result") or {}, state)
        return []

    def _step(self, step: dict[str, Any], state: ParseState) -> list[AgentEvent]:
        state.session_id = step.get("conversation_id") or state.session_id
        delta = step.get("text_delta")
        if step.get("step_type") == "agent_response" and isinstance(delta, str) and delta:
            state.text_parts.append(delta)
            return [AgentEvent(kind="text", text=delta)]
        if step.get("state") == "ACTIVE" and step.get("step_type") not in (None, "user_input", "agent_response"):
            return [AgentEvent(kind="tool", text=f"step: {step.get('step_type')}")]
        return []

    def _result(self, result: dict[str, Any], state: ParseState) -> list[AgentEvent]:
        state.result_seen = True
        state.session_id = result.get("conversation_id") or state.session_id
        if isinstance(result.get("response"), str):
            state.final_text = result["response"]
        status = result.get("status")
        if status != "SUCCESS":
            state.result_error = f"agy reported status {status!r}"
        usage = result.get("usage") or {}
        report = state.usage
        report.reported = bool(usage)
        report.input_tokens = as_int(usage.get("input_tokens"))
        report.output_tokens = as_int(usage.get("output_tokens"))
        report.thinking_tokens = as_int(usage.get("thinking_tokens"))
        report.cache_read_tokens = as_int(usage.get("cache_read_tokens"))
        report.cost_basis = CostBasis.UNAVAILABLE
        report.cost_usd = 0.0
        return [AgentEvent(kind="result", text="run " + ("completed" if status == "SUCCESS" else "failed"))]
