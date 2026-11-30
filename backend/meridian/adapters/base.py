"""The single adapter contract every agent environment implements.

An adapter knows how to (1) build an isolated launch spec for its CLI,
(2) parse that CLI's NDJSON stream into ``AgentEvent``s, (3) report usage
honestly, and (4) probe its environment. Process supervision (spawning,
bounds, timeouts, cancellation, tree cleanup) lives in ``ProcessRunner`` and
is shared, so every adapter gets the same guarantees.
"""

from __future__ import annotations

import re

import inspect
import json
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from meridian.adapters.process import LaunchSpec, ProcessRunner
from meridian.adapters.workspace import WorkspaceError, WorktreeLock, lock_path_for, validate_workspace
from meridian.config import MeridianSettings
from meridian.schemas.enums import AgentHealth, AgentId, CostBasis, PermissionProfile
from meridian.security.env_sanitizer import EnvSanitizer
from meridian.security.redactor import SecretRedactor
from meridian.security.stream_redactor import DeltaRedactor, LineRedactor

EventKind = Literal["text", "thinking", "tool", "status", "result", "error", "stderr"]

PROBE_PROMPT = "Reply with exactly the text MERIDIAN_ADAPTER_OK and nothing else. Do not use any tools."
PROBE_TOKEN = "MERIDIAN_ADAPTER_OK"


SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{7,63}")


@dataclass(frozen=True)
class RunOptions:
    """Per-step execution flags (permissions, session resumption, approval)."""

    permission_profile: PermissionProfile = PermissionProfile.READ_ONLY
    sensitive_approved: bool = False
    resume_session_id: str | None = None

    def __post_init__(self) -> None:
        # A CLI session id is a UUID-like token; anything else (flags, paths) is refused.
        if self.resume_session_id is not None and not SESSION_ID.fullmatch(self.resume_session_id):
            raise ValueError("invalid session id")


@dataclass
class AgentEvent:
    """A normalized, already-redacted event from an agent's output stream."""

    kind: EventKind
    text: str = ""
    data: dict[str, Any] = field(default_factory=dict)


# Called for every event, in order. May be sync or async.
StreamCallback = Callable[[AgentEvent], Awaitable[None] | None]


@dataclass
class UsageReport:
    """Only what the CLI actually reported. Never estimated by Meridian."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    thinking_tokens: int = 0
    cost_usd: float = 0.0
    reported_cost_usd: float | None = None
    cost_basis: CostBasis = CostBasis.UNAVAILABLE
    reported: bool = False


@dataclass
class ExecutionResult:
    success: bool
    output: str
    exit_code: int | None
    duration_ms: int
    error_message: str | None = None
    usage: UsageReport = field(default_factory=UsageReport)
    model: str | None = None  # as reported by the CLI stream, else None
    session_id: str | None = None
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False


@dataclass
class ProbeResult:
    agent_id: AgentId
    available: bool
    health: AgentHealth
    cli_version: str | None = None
    provider: str | None = None
    model: str | None = None
    model_verified: bool = False
    auth_profile: str | None = None
    detail: str | None = None


@dataclass
class ParseState:
    """Accumulates what an adapter learns while parsing one run's stream."""

    text_parts: list[str] = field(default_factory=list)
    final_text: str | None = None
    model: str | None = None
    session_id: str | None = None
    usage: UsageReport = field(default_factory=UsageReport)
    result_seen: bool = False
    result_error: str | None = None


class BaseAgentAdapter(ABC):
    agent_id: AgentId
    display_name: str
    provider: str | None = None

    def __init__(
        self,
        settings: MeridianSettings,
        workspace: Path,
        expected_branch: str,
        runner: ProcessRunner | None = None,
        sanitizer: EnvSanitizer | None = None,
    ) -> None:
        self.settings = settings
        self.workspace = Path(workspace)
        self.expected_branch = expected_branch
        self.runner = runner or ProcessRunner()
        self.sanitizer = sanitizer or EnvSanitizer()
        self.redactor = SecretRedactor()

    # ---- provider-specific hooks ------------------------------------------
    @abstractmethod
    def executable(self) -> list[str]:
        """argv prefix for this environment's CLI (resolved, never a .cmd/.bat)."""

    @abstractmethod
    def build_args(
        self,
        prompt: str,
        options: RunOptions | None = None,
        session_id: str | None = None,
    ) -> list[str]:
        """Arguments after the executable for a non-interactive streaming run."""

    @abstractmethod
    def extra_env(self) -> dict[str, str]:
        """Explicit environment additions for this environment (may hold secrets)."""

    @abstractmethod
    def parse_line(self, line: str, state: ParseState) -> list[AgentEvent]:
        """Translate one stdout line into events, updating ``state``."""

    def version_args(self) -> list[str]:
        return ["--version"]

    def auth_profile(self) -> str | None:
        return None

    async def health_check(self) -> tuple[bool, str | None]:
        """Provider-specific readiness beyond 'binary exists' (e.g. a proxy)."""
        return True, None

    def secret_literals(self) -> list[str]:
        """Values from extra_env that must be redacted wherever they appear."""
        return []

    # ---- shared behaviour ---------------------------------------------------
    def launch_spec(
        self,
        prompt: str,
        options: RunOptions | None = None,
        session_id: str | None = None,
    ) -> LaunchSpec:
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt is empty")
        if len(prompt) > self.settings.max_prompt_chars:
            raise ValueError(
                f"prompt is {len(prompt)} chars; limit is {self.settings.max_prompt_chars}"
            )
        if prompt.startswith("-"):
            prompt = " " + prompt  # never let a prompt be parsed as a CLI option
        extra = self.extra_env()
        for literal in self.secret_literals():
            self.redactor.add_literal(literal)
        opts = options or (RunOptions(resume_session_id=session_id) if session_id else RunOptions())
        return LaunchSpec(
            argv=[*self.executable(), *self.build_args(prompt, options=opts)],
            env=self.sanitizer.build_env(extra_env=extra),
            cwd=self.workspace,
        )

    async def validate_workspace(self) -> None:
        if self.settings.validate_workspaces:
            await validate_workspace(self.workspace, self.expected_branch)

    async def execute(
        self,
        prompt: str,
        *,
        execution_key: str,
        options: RunOptions | None = None,
        session_id: str | None = None,
        stream_callback: StreamCallback | None = None,
        on_spawn: Callable[[int], None] | None = None,
        timeout_sec: float | None = None,
    ) -> ExecutionResult:
        if self.settings.is_paused(self.agent_id):
            return ExecutionResult(
                success=False,
                output="",
                exit_code=None,
                duration_ms=0,
                error_message=f"agent '{self.agent_id.value}' is paused ({self.settings.paused_reason})",
            )
        started = time.monotonic()
        lock: WorktreeLock | None = None
        try:
            await self.validate_workspace()
            spec = self.launch_spec(prompt, options=options, session_id=session_id)
            # Cross-process exclusion: one agent run per worktree across all
            # Meridian processes (the scheduler's asyncio locks are per-process).
            lock = WorktreeLock(await lock_path_for(
                self.workspace, use_git=self.settings.validate_workspaces,
                fallback_dir=self.settings.home / "locks"))
            lock.acquire()
        except (WorkspaceError, ValueError, FileNotFoundError) as exc:
            return ExecutionResult(
                success=False,
                output="",
                exit_code=None,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_message=self.redactor.redact(str(exc)),
            )

        state = ParseState()
        stderr_tail: list[str] = []
        # SEC-03: plain-text lines go through a per-stream LineRedactor (multi-line
        # private-key blocks); JSON lines are parsed first (redacting raw JSON can
        # corrupt it) and every event text is redacted; text deltas are coalesced
        # by a DeltaRedactor so a secret split across deltas is redacted whole.
        line_redactor = LineRedactor(self.redactor)
        deltas = DeltaRedactor(self.redactor)

        async def emit(event: AgentEvent) -> None:
            if stream_callback is None:
                return
            outcome = stream_callback(event)
            if inspect.isawaitable(outcome):
                await outcome

        async def flush_text() -> None:
            rest = deltas.flush()
            if rest:
                await emit(AgentEvent(kind="text", text=rest))

        async def on_line(stream: str, raw_line: str) -> None:
            if stream == "stderr":
                line = line_redactor.feed("stderr", raw_line)
                if line is None:
                    return
                stderr_tail.append(line)
                del stderr_tail[:-50]
                await emit(AgentEvent(kind="stderr", text=line))
                return
            if raw_line.lstrip().startswith("{"):
                events = self.parse_line(raw_line, state)
            else:
                line = line_redactor.feed("stdout", raw_line)
                if line is None:
                    return
                events = self.parse_line(line, state)
            for event in events:
                if event.kind == "text":
                    safe = deltas.push(event.text)
                    if safe:
                        await emit(AgentEvent(kind="text", text=safe, data=event.data))
                    continue
                await flush_text()
                event.text = self.redactor.redact(event.text)
                await emit(event)

        try:
            outcome = await self.runner.run(
                spec,
                key=execution_key,
                on_line=on_line,
                timeout_sec=timeout_sec or self.settings.default_step_timeout_sec,
                max_bytes=self.settings.max_output_bytes,
                max_line_chars=self.settings.max_line_chars,
                on_spawn=on_spawn,
            )
        finally:
            lock.release()
        await flush_text()
        output = state.final_text if state.final_text is not None else "".join(state.text_parts)
        output = self.redactor.redact(output)
        success = (
            outcome.exit_code == 0
            and not outcome.timed_out
            and not outcome.cancelled
            and state.result_seen
            and state.result_error is None
        )
        error = None
        if not success:
            if outcome.cancelled:
                error = "cancelled"
            elif outcome.timed_out:
                error = f"timed out after {timeout_sec or self.settings.default_step_timeout_sec}s"
            elif outcome.spawn_error:
                error = outcome.spawn_error
            elif state.result_error:
                error = state.result_error
            elif not state.result_seen:
                error = "no result event in CLI output"
            else:
                error = f"exit code {outcome.exit_code}"
            if stderr_tail:
                error += " | stderr: " + " / ".join(stderr_tail[-5:])
            error = self.redactor.redact(error)
        return ExecutionResult(
            success=success,
            output=output,
            exit_code=outcome.exit_code,
            duration_ms=outcome.duration_ms,
            error_message=error,
            usage=state.usage,
            model=state.model,
            session_id=state.session_id,
            timed_out=outcome.timed_out,
            cancelled=outcome.cancelled,
            truncated=outcome.truncated,
        )

    async def cancel(self, execution_key: str) -> bool:
        return await self.runner.cancel(execution_key)

    async def probe(self, deep: bool = False, timeout_sec: float = 20.0) -> ProbeResult:
        """Cheap probe: binary resolves and reports a version, provider health OK.
        Deep probe additionally runs the harmless PROBE_PROMPT (spends tokens)."""
        base = ProbeResult(
            agent_id=self.agent_id,
            available=False,
            health=AgentHealth.UNAVAILABLE,
            provider=self.provider,
            auth_profile=self.auth_profile(),
        )
        try:
            argv = [*self.executable(), *self.version_args()]
        except FileNotFoundError as exc:
            base.detail = str(exc)
            return base
        lines: list[str] = []

        async def collect(_stream: str, line: str) -> None:
            lines.append(line)

        spec = LaunchSpec(argv=argv, env=self.sanitizer.build_env(), cwd=Path.home())
        outcome = await self.runner.run(
            spec, key=f"probe-version-{self.agent_id.value}", on_line=collect,
            timeout_sec=timeout_sec, max_bytes=20_000, max_line_chars=500,
        )
        if outcome.exit_code != 0:
            base.detail = outcome.spawn_error or f"--version exited {outcome.exit_code}"
            return base
        base.cli_version = next((ln.strip() for ln in lines if ln.strip()), None)
        base.available = True
        ok, detail = await self.health_check()
        base.health = AgentHealth.READY if ok else AgentHealth.DEGRADED
        base.detail = detail
        if not ok or not deep:
            return base
        result = await self.execute(PROBE_PROMPT, execution_key=f"probe-{self.agent_id.value}",
                                    timeout_sec=max(timeout_sec, 120.0))
        if result.success and PROBE_TOKEN in result.output:
            base.model = result.model
            base.model_verified = result.model is not None
            base.detail = "deep probe replied " + PROBE_TOKEN + (
                "" if result.model else "; model not reported by CLI (unverified)"
            )
        else:
            base.health = AgentHealth.DEGRADED
            base.detail = "deep probe failed: " + (result.error_message or "unexpected reply")
        return base


def load_json(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


__all__ = [
    "AgentEvent",
    "BaseAgentAdapter",
    "ExecutionResult",
    "ParseState",
    "ProbeResult",
    "StreamCallback",
    "UsageReport",
    "PROBE_PROMPT",
    "PROBE_TOKEN",
]
