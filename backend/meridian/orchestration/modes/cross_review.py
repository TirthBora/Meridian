"""Cross-review execution mode enforcing independent inter-agent review invariant."""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from meridian.adapters.base import BaseAgentAdapter, ExecutionResult, StreamCallback
from meridian.schemas.enums import AgentId, ReviewDecision
from meridian.schemas.reviews import ReviewFinding

logger = logging.getLogger("meridian.orchestration.cross_review")


def parse_review_decision(review_output: str) -> Tuple[ReviewDecision, List[ReviewFinding]]:
    """Parse text output from reviewer agent to extract decision and findings."""
    lower = review_output.lower()
    decision = ReviewDecision.APPROVED

    if "reject" in lower or "fatal" in lower:
        decision = ReviewDecision.REJECTED
    elif "changes_requested" in lower or "change request" in lower or "issue" in lower or "defect" in lower:
        decision = ReviewDecision.CHANGES_REQUESTED
    elif "approve" in lower or "verified" in lower or "passed" in lower:
        decision = ReviewDecision.APPROVED

    findings: List[ReviewFinding] = []
    # Extract any bullet points or numbered lists as findings
    lines = review_output.split("\n")
    for line in lines:
        stripped = line.strip()
        if re.match(r"^[-*•\d+.]\s+", stripped) and len(stripped) > 5:
            content = re.sub(r"^[-*•\d+.]\s+", "", stripped)
            severity = "warning"
            if any(err_word in content.lower() for err_word in ["security", "fail", "error", "leak", "bug"]):
                severity = "error"
            findings.append(
                ReviewFinding(
                    category="general",
                    severity=severity,
                    description=content[:200],
                )
            )

    return decision, findings


async def run_cross_review_mode(
    author_adapter: BaseAgentAdapter,
    reviewer_adapter: BaseAgentAdapter,
    task_title: str,
    task_prompt: str,
    context: Optional[Dict[str, Any]] = None,
    stream_callback: Optional[Callable[[AgentId, str, str, bool], None]] = None,
    timeout_per_step_sec: int = 300,
) -> Tuple[ExecutionResult, Optional[ExecutionResult], ReviewDecision, List[ReviewFinding]]:
    """Execute author agent, then invoke independent reviewer agent to evaluate author's work."""
    # Invariant enforcement
    if author_adapter.agent_id == reviewer_adapter.agent_id:
        raise ValueError(
            f"Cross-review invariant violation: Author ({author_adapter.agent_id}) "
            f"and Reviewer ({reviewer_adapter.agent_id}) cannot be the same agent."
        )

    logger.info(
        "Executing cross-review: Author=%s, Reviewer=%s for task '%s'",
        author_adapter.agent_id,
        reviewer_adapter.agent_id,
        task_title,
    )

    # 1. Author Step
    def author_callback(line: str, is_stderr: bool):
        if stream_callback:
            stream_callback(author_adapter.agent_id, "author", line, is_stderr)

    author_result = await author_adapter.execute(
        prompt=task_prompt,
        context=context,
        stream_callback=author_callback,
        timeout_sec=timeout_per_step_sec,
    )

    if not author_result.success:
        logger.warning("Author step failed; cross-review aborted.")
        return author_result, None, ReviewDecision.REJECTED, []

    # 2. Reviewer Step
    review_prompt = (
        f"You are conducting a strict, independent engineering and security review of work produced by "
        f"agent '{author_adapter.agent_id}'.\n\n"
        f"Task: {task_title}\n"
        f"Original Prompt: {task_prompt}\n\n"
        f"=== Author ({author_adapter.agent_id}) Output ===\n"
        f"{author_result.output}\n\n"
        f"=== Instructions ===\n"
        f"1. Evaluate correctness, security boundaries, edge case handling, and style.\n"
        f"2. Explicitly state your verdict on the first line: APPROVED, CHANGES_REQUESTED, or REJECTED.\n"
        f"3. Provide a bulleted list of any specific findings or recommendations.\n"
    )

    def reviewer_callback(line: str, is_stderr: bool):
        if stream_callback:
            stream_callback(reviewer_adapter.agent_id, "reviewer", line, is_stderr)

    reviewer_result = await reviewer_adapter.execute(
        prompt=review_prompt,
        context=context,
        stream_callback=reviewer_callback,
        timeout_sec=timeout_per_step_sec,
    )

    decision, findings = parse_review_decision(reviewer_result.output)
    return author_result, reviewer_result, decision, findings
