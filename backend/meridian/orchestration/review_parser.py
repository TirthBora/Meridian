"""Extracting a verdict, findings and finding resolutions from agent output.

The verdict is taken only from an explicit verdict word on the first
non-empty line. Anything else yields PENDING: Meridian never infers approval
from vague wording.

Findings: ``- [SEVERITY] message (file:line)`` with SEVERITY one of
CRITICAL, HIGH, MEDIUM, LOW, INFO (INFORMATIONAL; legacy warning/error are
mapped), optionally followed by indented ``Evidence:``, ``Impact:``,
``Reproduction:`` and ``Recommendation:`` lines.

Resolutions (author's revision / reviewer's verification):
``ACCEPTED|REJECTED|FIXED: finding N [- note]`` and
``RESOLVED|UNRESOLVED: finding N [- note]``.
"""

from __future__ import annotations

import re

from meridian.schemas.enums import ReviewDecision
from meridian.schemas.reviews import SEVERITY_ALIASES, ReviewFinding

_VERDICTS = {
    "APPROVED": ReviewDecision.APPROVED,
    "CHANGES_REQUESTED": ReviewDecision.CHANGES_REQUESTED,
    "REJECTED": ReviewDecision.REJECTED,
}
_SEVERITIES = "critical|high|medium|low|info|informational|warning|error"
_FINDING = re.compile(rf"^\s*[-*]\s*\[({_SEVERITIES})\]\s*(.+)$", re.IGNORECASE)
_DETAIL = re.compile(r"^\s+(evidence|impact|reproduction|repro|recommendation|fix|suggestion)\s*:\s*(.+)$", re.IGNORECASE)
_LOCATION = re.compile(r"([\w./\-]+\.\w+):(\d+)")
_RESOLUTION = re.compile(
    r"^\s*[-*]?\s*(ACCEPTED|REJECTED|FIXED|RESOLVED|UNRESOLVED)\b\s*[:\-]?\s*(?:finding\s*)?#?(\d+)\b\s*[:\-]?\s*(.*)$",
    re.IGNORECASE,
)
_DETAIL_FIELD = {"evidence": "evidence", "impact": "impact", "reproduction": "reproduction", "repro": "reproduction",
                 "recommendation": "recommendation", "fix": "recommendation", "suggestion": "recommendation"}
RESOLUTION_MAP = {"accepted": "accepted", "rejected": "rejected", "fixed": "fixed", "resolved": "verified",
                  "unresolved": "unresolved"}


def parse_review(output: str) -> tuple[ReviewDecision, list[ReviewFinding]]:
    raw_lines = (output or "").splitlines()
    lines = [ln for ln in raw_lines if ln.strip()]
    decision = ReviewDecision.PENDING
    if lines:
        first = re.sub(r"[^A-Z_ ]", "", lines[0].upper()).strip()
        token = first.split()[0] if first.split() else ""
        decision = _VERDICTS.get(token, ReviewDecision.PENDING)
    findings: list[dict] = []
    for line in lines[1:]:
        match = _FINDING.match(line)
        if match:
            message = match.group(2).strip()[:1000]
            loc = _LOCATION.search(message)
            sev = match.group(1).lower()
            findings.append({
                "severity": SEVERITY_ALIASES.get(sev, sev), "message": message,
                "file": loc.group(1) if loc else None,
                "line": int(loc.group(2)) if loc and int(loc.group(2)) > 0 else None,
            })
            continue
        detail = _DETAIL.match(line)
        if detail and findings:
            findings[-1][_DETAIL_FIELD[detail.group(1).lower()]] = detail.group(2).strip()[:1000]
    return decision, [ReviewFinding(**f) for f in findings]


def parse_resolutions(output: str) -> dict[int, tuple[str, str]]:
    """{finding number (1-based): (resolution, note)} from a revision or verification."""
    out: dict[int, tuple[str, str]] = {}
    for line in (output or "").splitlines():
        m = _RESOLUTION.match(line)
        if m:
            out[int(m.group(2))] = (RESOLUTION_MAP[m.group(1).lower()], m.group(3).strip()[:500])
    return out
