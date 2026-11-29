"""Locating agent executables and the user's persistent routing configuration.

Nothing here writes anything. Values read from the user's environment are
returned to the adapter that needs them and never logged.
"""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

_BATCH = {".cmd", ".bat", ".ps1"}


def resolve_claude_code(configured: Path | None) -> Path:
    """The real Claude Code binary (both `claude` and `cpro` run it).

    npm installs `claude`/`cpro` as .cmd/.ps1 shims; those must not be launched
    directly (cmd.exe would re-parse the prompt). The binary lives next to them
    at node_modules/@anthropic-ai/claude-code/bin/claude(.exe).
    """
    if configured is not None:
        path = Path(configured)
        if path.is_file() and path.suffix.lower() not in _BATCH:
            return path
        raise FileNotFoundError(f"configured Claude Code executable not usable: {path.name}")
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    for shim in filter(None, (shutil.which("claude"), shutil.which("cpro"))):
        candidate = Path(shim).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / exe
        if candidate.is_file():
            return candidate
    direct = shutil.which(exe)
    if direct and Path(direct).suffix.lower() not in _BATCH:
        return Path(direct)
    raise FileNotFoundError("Claude Code binary not found (looked beside the claude/cpro shims)")


def resolve_plain(command: str) -> Path:
    """Resolve a native executable on PATH, refusing script shims."""
    found = shutil.which(command)
    if not found:
        raise FileNotFoundError(f"{command} not found on PATH")
    path = Path(found)
    if path.suffix.lower() in _BATCH:
        exe = shutil.which(command + ".exe")
        if exe:
            return Path(exe)
        raise FileNotFoundError(f"{command} resolves only to a script shim ({path.suffix})")
    return path


#: The only variables that may ever be resolved for the Gemini-backed agent.
ROUTING_ALLOWLIST: frozenset[str] = frozenset(
    {"ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"}
)
BASE_URL = "ANTHROPIC_BASE_URL"


def user_scope_env(names: tuple[str, ...]) -> dict[str, str]:
    """Read variables from HKCU\\Environment (what a freshly opened shell sees).

    Windows only; returns {} elsewhere or if the key cannot be read. Read-only.
    """
    found: dict[str, str] = {}
    if sys.platform != "win32":
        return found
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            for name in names:
                try:
                    value, kind = winreg.QueryValueEx(key, name)
                except FileNotFoundError:
                    continue
                if kind == winreg.REG_EXPAND_SZ:
                    value = os.path.expandvars(value)
                if isinstance(value, str) and value:
                    found[name] = value
    except OSError:
        return {}
    return found


@dataclass(frozen=True)
class Routing:
    values: dict[str, str]
    source: str  # "user-registry" | "process" | "none"


def resolve_routing(
    names: tuple[str, ...],
    *,
    process_env: Mapping[str, str] | None = None,
    registry_reader: Callable[[tuple[str, ...]], dict[str, str]] = user_scope_env,
) -> Routing:
    """Resolve the Gemini-backed agent's LiteLLM routing (ADP-01).

    1. The user's persistent environment (HKCU\\Environment on Windows).
    2. Otherwise the variables explicitly set in this process's environment
       (e.g. ``$env:ANTHROPIC_BASE_URL`` in the shell that started Meridian).

    Guarantees:
    - Only names in ROUTING_ALLOWLIST can be requested; anything else (e.g.
      CLAUDE_CONFIG_DIR) raises, so this can never widen into general
      inheritance.
    - The whole set comes from ONE source, chosen by where ANTHROPIC_BASE_URL is
      found; a key is never paired with a URL from a different place.
    - A base URL with embedded credentials or a non-http(s) scheme is refused.
    - Only routing values are returned; the caller adds them to the Gemini
      agent's env alone (the Claude Pro env never receives them).
    """
    blocked = set(names) - ROUTING_ALLOWLIST
    if blocked:
        raise ValueError(f"not routing variables, refusing to resolve: {sorted(blocked)}")
    candidates = [("user-registry", registry_reader(names))]
    env = os.environ if process_env is None else process_env
    candidates.append(("process", {n: env[n] for n in names if env.get(n)}))
    for source, values in candidates:
        if values.get(BASE_URL):
            _check_base_url(values[BASE_URL])
            return Routing({k: v for k, v in values.items() if k in ROUTING_ALLOWLIST}, source)
    return Routing({}, "none")


def _check_base_url(url: str) -> None:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("ANTHROPIC_BASE_URL must be an http(s) URL")
    if parts.username or parts.password:
        raise ValueError("ANTHROPIC_BASE_URL must not embed credentials")
