"""Extracting a verdict and findings from a reviewer agent's output.

The verdict is taken only from an explicit verdict word on the first
non-empty line. Anything else yields PENDING: Meridian never infers approval
from vague wording (the previous parser defaulted to APPROVED).
"""

from __future__ import annotations

import re

from meridian.schemas.enums import ReviewDecision
from meridian.schemas.reviews import ReviewFinding

_VERDICTS = {
    "APPROVED": ReviewDecision.APPROVED,
    "CHANGES_REQUESTED": ReviewDecision.CHANGES_REQUESTED,
    "REJECTED": ReviewDecision.REJECTED,
}
_FINDING = re.compile(r"^\s*[-*]\s*\[(info|warning|error)\]\s*(.+)$", re.IGNORECASE)
_LOCATION = re.compile(r"([\w./\\-]+\.\w+):(\d+)")


def parse_review(output: str) -> tuple[ReviewDecision, list[ReviewFinding]]:
    lines = [ln for ln in (output or "").splitlines() if ln.strip()]
    decision = ReviewDecision.PENDING
    if lines:
        first = re.sub(r"[^A-Z_ ]", "", lines[0].upper()).strip()
        token = first.split()[0] if first.split() else ""
        decision = _VERDICTS.get(token, ReviewDecision.PENDING)
    findings: list[ReviewFinding] = []
    for line in lines[1:]:
        match = _FINDING.match(line)
        if not match:
            continue
        message = match.group(2).strip()[:1000]
        loc = _LOCATION.search(message)
        findings.append(
            ReviewFinding(
                severity=match.group(1).lower(),
                message=message,
                file=loc.group(1) if loc else None,
                line=int(loc.group(2)) if loc and int(loc.group(2)) > 0 else None,
            )
        )
    return decision, findings
