"""Compact prompt construction.

Token economy: agents get the task, a one-line role preamble, and only the
*relevant* prior output (truncated), never the whole repository or full
transcripts. Shared-context notes for the execution are included, newest
first, within a fixed budget.
"""

from __future__ import annotations

from meridian.db.seed import DEFINITIONS_BY_ID
from meridian.schemas.enums import AgentId, StepType

PRIOR_OUTPUT_CHARS = 6_000
CONTEXT_CHARS = 2_000

REVIEW_INSTRUCTIONS = (
    "Review the work above independently. Check correctness, security boundaries and "
    "edge cases. On the FIRST line write exactly one verdict word: APPROVED, "
    "CHANGES_REQUESTED or REJECTED. Then list findings as '- [severity] message' "
    "lines (severity: info, warning or error), citing file:line where relevant."
)


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit // 2] + "\n[... clipped by Meridian ...]\n" + text[-limit // 2 :]


def preamble(agent_id: AgentId) -> str:
    defn = DEFINITIONS_BY_ID[agent_id]
    return (
        f"[Meridian] You are the {defn.name} agent ({defn.role}). "
        f"Work only inside your current directory and branch {defn.branch}."
    )


def build_step_prompt(
    *,
    agent_id: AgentId,
    step_type: StepType,
    task_title: str,
    task_prompt: str,
    prior: list[tuple[AgentId, str]],
    context_notes: list[tuple[str, str, str]],
) -> str:
    """``prior``: (author agent, output) of dependency steps.
    ``context_notes``: (author, topic, content) from the shared context bus."""
    parts = [preamble(agent_id), f"Task: {task_title}", task_prompt.strip()]
    if context_notes:
        budget, lines = CONTEXT_CHARS, []
        for author, topic, content in context_notes:
            line = f"- {author}/{topic}: {_clip(content, 400)}"
            if len(line) > budget:
                break
            budget -= len(line)
            lines.append(line)
        parts.append("Shared context:\n" + "\n".join(lines))
    per_item = PRIOR_OUTPUT_CHARS // max(len(prior), 1)
    for author, output in prior:
        parts.append(f"=== Output from {author.value} ===\n{_clip(output, per_item)}")
    if step_type == StepType.REVIEW:
        parts.append(REVIEW_INSTRUCTIONS)
    elif step_type == StepType.SYNTHESIZE:
        parts.append(
            "Compare the independent outputs above. State where they agree, where they "
            "differ, and give one recommended result with reasons."
        )
    return "\n\n".join(p for p in parts if p)
