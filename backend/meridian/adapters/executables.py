"""Locating agent executables and the user's persistent routing configuration.

Nothing here writes anything. Values read from the user's environment are
returned to the adapter that needs them and never logged.
"""

from __future__ import annotations

import os
import shutil
import sys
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


def user_scope_env(names: tuple[str, ...]) -> dict[str, str]:
    """Read variables from the user's persistent environment.

    On Windows this is HKCU\\Environment (what a freshly opened shell sees),
    deliberately *not* this process's environment, which may belong to a
    different agent session (e.g. Meridian started from inside cpro).
    Elsewhere there is no such store, so the process environment is used.
    """
    found: dict[str, str] = {}
    if sys.platform == "win32":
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
    for name in names:
        if os.environ.get(name):
            found[name] = os.environ[name]
    return found
