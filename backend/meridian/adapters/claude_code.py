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

import json

from abc import abstractmethod
from typing import Any

from meridian.adapters.base import (
    AgentEvent,
    BaseAgentAdapter,
    ParseState,
    RunOptions,
    as_int,
    load_json,
)
from meridian.adapters.executables import resolve_claude_code
from meridian.schemas.enums import CostBasis, PermissionProfile

# Shell commands no Meridian step may run, whatever its profile or approval.
ALWAYS_DENIED_COMMANDS = (
    "git push", "git reset", "git rebase", "git checkout", "git switch", "git branch", "git stash",
    "git clean", "git worktree", "git remote", "git config", "git filter-branch", "git update-ref",
    "rm", "rmdir", "del", "erase", "rd", "Remove-Item", "Move-Item", "format", "shutdown", "Stop-Process",
    "taskkill", "curl", "wget", "Invoke-WebRequest", "Invoke-RestMethod", "ssh", "scp",
)
# Mutating commands allowed only after a human approved the execution.
APPROVAL_REQUIRED_COMMANDS = (
    "git commit", "git merge", "git cherry-pick", "git tag", "git apply", "git am",
    "pip install", "pip uninstall", "npm install", "npm uninstall", "pnpm install", "pnpm add", "pnpm remove",
    "yarn add", "alembic",
)
# Credential stores and Meridian's own secrets: never readable by an agent.
DENIED_READS = (
    "Read(~/.claude-pro/.credentials.json)", "Read(~/.claude/.credentials.json)", "Read(~/.meridian/auth/**)",
    "Read(~/.config/litellm/**)", "Read(~/.config/gcloud/**)", "Read(~/.ssh/**)", "Read(~/.git-credentials)",
    "Read(**/.env)", "Read(**/.env.*)",
)
# Shell reads of secret files (the Read-tool rules above do not cover shell readers).
SECRET_PATH_GLOBS = ("*.env*", "*credentials*", "*api_token*", "*.meridian*auth*", "*litellm*", "*.ssh*")
SHELL_READERS = ("cat", "type", "more", "less", "head", "tail", "Get-Content", "gc", "Select-String", "findstr", "grep")


def _secret_read_rules() -> list[str]:
    return [f"{tool}({reader} {glob})" for reader in SHELL_READERS for glob in SECRET_PATH_GLOBS
            for tool in ("Bash", "PowerShell")]


# Read-only steps may inspect history without a prompt.
READ_ONLY_ALLOWED_COMMANDS = ("git status", "git diff", "git log", "git show", "git blame")
# Read-only steps: no file-writing tools at all.
READ_ONLY_DENIED_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
# Workspace-edit steps may run tests and inspection commands without a prompt.
WORKSPACE_ALLOWED_COMMANDS = (
    "git status", "git diff", "git log", "git show", "python -m pytest", "pytest", "npx tsc", "npx vitest",
    "pnpm test", "npm test", "pnpm run build", "npm run build", "ruff", "mypy",
)


def _shell_rules(commands: tuple[str, ...]) -> list[str]:
    """Each rule for both shell tools Claude Code exposes (Bash and PowerShell): the exact
    command and the command followed by arguments (``Tool(cmd)`` / ``Tool(cmd *)``)."""
    return [f"{tool}({cmd}{suffix})" for cmd in commands for tool in ("Bash", "PowerShell") for suffix in ("", " *")]


def permission_rules(options: RunOptions) -> tuple[str, dict[str, list[str]]]:
    """(permission mode, {"allow": [...], "deny": [...]}) for the step's profile.

    READ_ONLY: ``dontAsk`` - anything not explicitly allowed is refused without a
    prompt; only read/search tools and read-only git inspection are allowed, and
    file-writing tools are denied outright. WORKSPACE_EDIT: ``acceptEdits`` inside
    the worktree plus tests/inspection commands; commit/merge/install/alembic only
    after approval. Destructive commands and credential reads are always denied.
    """
    deny = [*_shell_rules(ALWAYS_DENIED_COMMANDS), *DENIED_READS, *_secret_read_rules()]
    if options.permission_profile == PermissionProfile.WORKSPACE_EDIT:
        allow = _shell_rules(WORKSPACE_ALLOWED_COMMANDS)
        if options.sensitive_approved:
            allow += _shell_rules(APPROVAL_REQUIRED_COMMANDS)
        else:
            deny += _shell_rules(APPROVAL_REQUIRED_COMMANDS)
        return "acceptEdits", {"allow": allow, "deny": deny}
    allow = ["Read", "Grep", "Glob", *_shell_rules(READ_ONLY_ALLOWED_COMMANDS)]
    deny = [*READ_ONLY_DENIED_TOOLS, *deny, *_shell_rules(APPROVAL_REQUIRED_COMMANDS)]
    return "dontAsk", {"allow": allow, "deny": deny}


def permission_args(options: RunOptions) -> list[str]:
    """CLI flags enforcing the step's permission boundary.

    The rules travel as a ``--settings`` JSON document, not as
    ``--allowedTools``/``--disallowedTools``: those flags split their values on
    spaces, so a rule such as ``Bash(rm *)`` silently became two junk tokens and
    ``rm`` ran in a real acceptEdits session (verified, Phase 4 review).
    """
    mode, rules = permission_rules(options)
    return ["--permission-mode", mode, "--settings", json.dumps({"permissions": rules}, separators=(",", ":"))]


class ClaudeCodeAdapter(BaseAgentAdapter):
    cost_basis: CostBasis

    def executable(self) -> list[str]:
        return [str(resolve_claude_code(self.settings.claude_code_executable))]

    @abstractmethod
    def model(self) -> str | None: ...

    @abstractmethod
    def effort(self) -> str | None: ...

    def build_args(
        self,
        prompt: str,
        options: RunOptions | None = None,
        session_id: str | None = None,
    ) -> list[str]:
        opts = options or RunOptions()
        perm = permission_args(opts)
        args = ["-p", "--output-format", "stream-json", "--verbose"]
        resume = opts.resume_session_id or session_id
        if resume:
            args += ["--resume", resume]
        if self.model():
            args += ["--model", self.model()]  # type: ignore[list-item]
        if self.effort():
            args += ["--effort", self.effort()]  # type: ignore[list-item]
        return [*perm, *args, prompt]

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
        parsed_cost = 0.0
        try:
            parsed_cost = float(payload.get("total_cost_usd") or 0.0)
        except (TypeError, ValueError):
            parsed_cost = 0.0

        if self.cost_basis == CostBasis.ESTIMATED:
            report.cost_usd = parsed_cost
            report.reported_cost_usd = parsed_cost
        elif self.cost_basis == CostBasis.SUBSCRIPTION:
            report.cost_usd = 0.0
            report.reported_cost_usd = parsed_cost
        else:
            report.cost_usd = 0.0
            report.reported_cost_usd = None
        level_text = "completed" if state.result_error is None else "failed"
        return [AgentEvent(kind="result", text=f"run {level_text}")]
