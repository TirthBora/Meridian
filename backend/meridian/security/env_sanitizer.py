"""Explicit child-process environments.

An agent process never inherits the parent environment wholesale. Its env is
built from a small allow-list of OS essentials plus the adapter's explicit
additions. Parent-session variables (CLAUDECODE, CLAUDE_CODE_*,
CLAUDE_CONFIG_DIR, ANTHROPIC_*, ...) and credential-looking variables are
never copied from the source, which is what stops a Meridian launched inside a
``cpro`` session from turning a Gemini-backed ``claude`` into Claude Pro.

Recovered and hardened from uncommitted work found in the
claude-backend-orchestration worktree (original author session unverified).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

BASE_ALLOWLIST: tuple[str, ...] = (
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC",
    "USERPROFILE", "USERNAME", "HOMEDRIVE", "HOMEPATH", "HOME",
    "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "COMMONPROGRAMFILES", "TEMP", "TMP", "OS", "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL", "TERM",
)

BLOCKED_PREFIXES: tuple[str, ...] = (
    "CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_CONFIG_DIR", "CLAUDE_PID", "ANTHROPIC_",
    "OPENAI_", "GEMINI_", "GOOGLE_", "VERTEX", "LITELLM_", "AWS_", "AZURE_",
    "GITHUB_", "GH_", "NPM_", "PYPI_", "MERIDIAN_",
)
BLOCKED_SUBSTRINGS: tuple[str, ...] = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "APIKEY", "CREDENTIAL")


def is_blocked(name: str) -> bool:
    upper = name.upper()
    return upper.startswith(BLOCKED_PREFIXES) or any(s in upper for s in BLOCKED_SUBSTRINGS)


class EnvSanitizer:
    def __init__(self, allowlist: tuple[str, ...] = BASE_ALLOWLIST) -> None:
        self.allowlist = allowlist

    def build_env(
        self,
        source_env: Mapping[str, str] | None = None,
        extra_env: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        """Allow-listed essentials from ``source_env`` plus explicit ``extra_env``.

        ``extra_env`` is trusted: it is the adapter deliberately adding e.g.
        ``CLAUDE_CONFIG_DIR`` or routing variables, so it bypasses the blocklist.
        """
        source = os.environ if source_env is None else source_env
        by_upper = {k.upper(): v for k, v in source.items()}
        env: dict[str, str] = {}
        for name in self.allowlist:
            value = by_upper.get(name.upper())
            if value is not None and not is_blocked(name):
                env[name] = value
        for key, value in (extra_env or {}).items():
            env[key] = value
        return env
