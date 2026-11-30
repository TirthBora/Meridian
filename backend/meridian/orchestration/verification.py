"""Meridian-run verification after workspace-edit work (Phase 5.8).

An agent saying "tests pass" is not evidence. When a task asks for
verification, Meridian itself runs the checks affected by the files the agent
changed, in the agent's worktree, and the execution fails if any check fails.

- Selection: changed Python files under ``backend/`` -> the matching
  ``tests/test_<module>.py`` files (plus changed test files), or the whole
  backend suite when nothing maps; changed TypeScript under ``frontend/`` ->
  ``tsc --noEmit`` and ``vitest run``.
- Execution: fixed argv (never a shell string), the sanitised environment,
  job-object/process-group containment and a timeout via ProcessRunner.
- Results: one ``test_result`` message per check (command, exit code,
  duration, runner summary lines), redacted.
"""

from __future__ import annotations

import shutil
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from meridian.adapters.process import LaunchSpec, ProcessRunner
from meridian.security.env_sanitizer import EnvSanitizer
from meridian.security.redactor import SecretRedactor

SUMMARY_LINES = 12


@dataclass
class Check:
    name: str
    argv: list[str]
    cwd: Path


@dataclass
class CheckResult:
    name: str
    command: str
    exit_code: int | None
    duration_ms: int
    passed: bool
    timed_out: bool = False
    summary: list[str] = field(default_factory=list)
    error: str | None = None


def _python_for(backend: Path) -> str:
    for candidate in (backend / ".venv" / "Scripts" / "python.exe", backend / ".venv" / "bin" / "python"):
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _node_tool(frontend: Path, name: str) -> list[str] | None:
    """Run the JS tool's entry script with node (never a .cmd shim)."""
    node = shutil.which("node")
    entry = {"tsc": frontend / "node_modules" / "typescript" / "bin" / "tsc",
             "vitest": frontend / "node_modules" / "vitest" / "vitest.mjs"}[name]
    return [node, str(entry)] if node and entry.is_file() else None


def select_checks(worktree: Path, changed: list[str]) -> list[Check]:
    worktree = Path(worktree)
    checks: list[Check] = []
    norm = [c.replace("\\", "/").lstrip("./") for c in changed]
    backend = worktree / "backend"
    py = [c for c in norm if c.endswith(".py") and c.startswith("backend/")]
    if py and (backend / "tests").is_dir():
        tests: list[str] = []
        for c in py:
            rel = c[len("backend/"):]
            if rel.startswith("tests/") and Path(rel).name.startswith("test_"):
                tests.append(rel)
                continue
            candidate = Path("tests") / f"test_{Path(rel).stem}.py"
            if (backend / candidate).is_file():
                tests.append(candidate.as_posix())
        tests = [t for t in dict.fromkeys(tests) if (backend / t).is_file()]
        checks.append(Check("pytest (affected)" if tests else "pytest (full)",
                            [_python_for(backend), "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests], backend))
    frontend = worktree / "frontend"
    ts = [c for c in norm if c.startswith("frontend/") and c.endswith((".ts", ".tsx"))]
    if ts:
        for name, extra in (("tsc", ["--noEmit", "-p", "."]), ("vitest", ["run"])):
            tool = _node_tool(frontend, name)
            if tool:
                checks.append(Check(name, [*tool, *extra], frontend))
    return checks


async def run_checks(checks: list[Check], *, runner: ProcessRunner, key_prefix: str,
                     timeout_sec: float = 900.0) -> list[CheckResult]:
    redactor = SecretRedactor()
    env = EnvSanitizer().build_env()
    results: list[CheckResult] = []
    for i, check in enumerate(checks):
        tail: deque[str] = deque(maxlen=200)

        async def on_line(_stream: str, line: str) -> None:
            if line.strip():
                tail.append(line.rstrip())

        outcome = await runner.run(LaunchSpec(argv=check.argv, env=env, cwd=check.cwd), key=f"{key_prefix}:verify:{i}",
                                   on_line=on_line, timeout_sec=timeout_sec, max_bytes=8_000_000, max_line_chars=4000)
        summary = [redactor.redact(ln) for ln in list(tail)[-SUMMARY_LINES:]]
        results.append(CheckResult(
            name=check.name, command=" ".join([Path(check.argv[0]).name, *check.argv[1:]])[:500],
            exit_code=outcome.exit_code, duration_ms=outcome.duration_ms,
            passed=outcome.exit_code == 0 and not outcome.timed_out and not outcome.spawn_error,
            timed_out=outcome.timed_out, summary=summary, error=outcome.spawn_error))
    return results
