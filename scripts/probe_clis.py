#!/usr/bin/env python3
"""Safe CLI capability and version prober for Meridian.

Probes installed agent and runtime CLIs (claude, gemini, agy, python, node, pnpm)
using ``subprocess.run(..., shell=False)`` and emits structured JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from typing import Sequence

DEFAULT_TARGETS: tuple[str, ...] = (
    "claude",
    "gemini",
    "agy",
    "python",
    "node",
    "pnpm",
)

# Explicit minimal allowlist for probing subprocesses (ADR-003 / SECURITY.md).
PROBE_ENV_ALLOWLIST: tuple[str, ...] = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOME",
    "LANG",
    "LC_ALL",
)


@dataclass(frozen=True)
class CliProbeResult:
    """Result of probing a single CLI binary."""

    name: str
    available: bool
    resolved_path: str | None
    version: str | None
    status: str  # "ready" | "unavailable" | "degraded"
    latency_ms: float
    error: str | None = None


def build_safe_probe_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return a sanitized environment dictionary containing only allowlisted keys."""
    source = os.environ if base_env is None else base_env
    return {k: v for k, v in source.items() if k in PROBE_ENV_ALLOWLIST}


def resolve_cli_executable(name: str) -> str | None:
    """Resolve a CLI executable path without invoking a shell.

    On Windows, if ``python`` resolves to the Microsoft Store App Execution
    Alias (``WindowsApps\\python.EXE``), fall back to ``sys.executable``.
    """
    if not name or any(sep in name for sep in ("/", "\\", "..")):
        return None
    resolved = shutil.which(name)
    if (
        name == "python"
        and resolved is not None
        and "WindowsApps" in resolved
        and sys.executable
    ):
        return sys.executable
    if name == "python" and resolved is None and sys.executable:
        return sys.executable
    return resolved


def _extract_version_line(stdout: str, stderr: str) -> str | None:
    """Extract the first non-empty version line from process output."""
    for stream in (stdout, stderr):
        for raw_line in stream.splitlines():
            line = raw_line.strip()
            if line:
                return line[:200]
    return None


def probe_cli(
    name: str,
    timeout_seconds: float = 5.0,
    env: dict[str, str] | None = None,
) -> CliProbeResult:
    """Probe a single CLI binary safely with ``shell=False``."""
    start = time.perf_counter()
    resolved = resolve_cli_executable(name)
    if resolved is None:
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return CliProbeResult(
            name=name,
            available=False,
            resolved_path=None,
            version=None,
            status="unavailable",
            latency_ms=elapsed_ms,
            error=f"Executable '{name}' not found on PATH",
        )

    safe_env = build_safe_probe_env(env)
    try:
        completed = subprocess.run(
            [resolved, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
            env=safe_env,
            check=False,
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        version = _extract_version_line(completed.stdout, completed.stderr)
        if completed.returncode == 0 and version:
            return CliProbeResult(
                name=name,
                available=True,
                resolved_path=resolved,
                version=version,
                status="ready",
                latency_ms=elapsed_ms,
            )
        return CliProbeResult(
            name=name,
            available=True,
            resolved_path=resolved,
            version=version,
            status="degraded",
            latency_ms=elapsed_ms,
            error=f"Non-zero exit code ({completed.returncode}) or empty version output",
        )
    except subprocess.TimeoutExpired:
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return CliProbeResult(
            name=name,
            available=True,
            resolved_path=resolved,
            version=None,
            status="degraded",
            latency_ms=elapsed_ms,
            error=f"Timed out after {timeout_seconds}s",
        )
    except OSError as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return CliProbeResult(
            name=name,
            available=False,
            resolved_path=resolved,
            version=None,
            status="unavailable",
            latency_ms=elapsed_ms,
            error=str(exc),
        )


def probe_all(
    targets: Sequence[str] = DEFAULT_TARGETS,
    timeout_seconds: float = 5.0,
) -> dict[str, object]:
    """Probe all requested CLI targets and return a JSON-serializable report."""
    results = [probe_cli(target, timeout_seconds=timeout_seconds) for target in targets]
    return {
        "platform": platform.system().lower(),
        "python_version": platform.python_version(),
        "summary": {
            "total": len(results),
            "ready": sum(1 for r in results if r.status == "ready"),
            "degraded": sum(1 for r in results if r.status == "degraded"),
            "unavailable": sum(1 for r in results if r.status == "unavailable"),
        },
        "clis": [asdict(r) for r in results],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely probe installed Meridian agent and runtime CLIs."
    )
    parser.add_argument(
        "targets",
        nargs="*",
        default=list(DEFAULT_TARGETS),
        help="CLI executable names to probe (default: claude gemini agy python node pnpm)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        help="Per-CLI probe timeout in seconds (default: 5.0)",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit compact single-line JSON instead of indented JSON",
    )
    args = parser.parse_args(argv)

    report = probe_all(args.targets, timeout_seconds=args.timeout)
    indent = None if args.compact else 2
    print(json.dumps(report, indent=indent))
    return 0


if __name__ == "__main__":
    sys.exit(main())
