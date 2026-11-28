"""Secret redaction applied before anything is streamed, logged, stored or returned.

Recovered and extended from uncommitted work found in the
claude-backend-orchestration worktree (original author session unverified).
"""

from __future__ import annotations

import re

REPLACEMENT = "[REDACTED]"

_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
)
# Keep the label, hide the value.
_LABELLED: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9\-._~+/]{8,}=*"),
    re.compile(r"(?i)(\b(?:x-api-key|authorization)\s*[:=]\s*)[^\s\"',;]{8,}"),
    re.compile(
        r"""(?i)(\b[A-Z0-9_]*(?:API_KEY|APIKEY|TOKEN|SECRET|PASSWORD|PASSWD)\b["']?\s*[:=]\s*["']?)[^\s"',;]{6,}"""
    ),
    re.compile(r"([a-z][a-z0-9+.\-]*://[^\s:/@]+:)[^\s@/]{3,}(@)"),
)


class SecretRedactor:
    def __init__(self, literals: list[str] | None = None) -> None:
        self._literals: set[str] = set()
        for value in literals or []:
            self.add_literal(value)

    def add_literal(self, value: str | None) -> None:
        """Redact this exact value wherever it appears (e.g. a loaded API key)."""
        if value and len(value) >= 6:
            self._literals.add(value)

    def redact(self, text: str) -> str:
        if not text:
            return text
        out = text
        for literal in sorted(self._literals, key=len, reverse=True):
            out = out.replace(literal, REPLACEMENT)
        for pattern in _PATTERNS:
            out = pattern.sub(REPLACEMENT, out)
        for pattern in _LABELLED:
            out = pattern.sub(
                lambda m: m.group(1) + REPLACEMENT + (m.group(2) if m.lastindex and m.lastindex >= 2 else ""),
                out,
            )
        return out
