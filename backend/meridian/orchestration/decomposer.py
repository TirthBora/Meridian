"""Task decomposition engine breaking high-level engineering tasks into discrete steps."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from meridian.schemas.enums import AgentId, ExecutionMode


@dataclass
class PlannedStep:
    """A decomposed step planned for execution."""
    sequence_order: int
    title: str
    prompt: str
    required_capabilities: List[str]
    suggested_agent: Optional[AgentId] = None
    step_type: str = "generation"  # generation, review, validation, consensus
    depends_on_sequence: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class TaskDecomposer:
    """Decomposes tasks into ordered steps based on execution mode and prompt objectives."""

    def decompose(
        self,
        title: str,
        prompt: str,
        mode: ExecutionMode,
        primary_agent: Optional[AgentId] = None,
        reviewer_agent: Optional[AgentId] = None,
        target_agents: Optional[List[AgentId]] = None,
    ) -> List[PlannedStep]:
        """Generate an execution plan containing discrete steps."""
        if mode == ExecutionMode.SINGLE:
            agent = primary_agent or AgentId.CLAUDE
            return [
                PlannedStep(
                    sequence_order=1,
                    title=f"Execute: {title}",
                    prompt=prompt,
                    required_capabilities=["code"],
                    suggested_agent=agent,
                    step_type="generation",
                )
            ]

        elif mode == ExecutionMode.CROSS_REVIEW:
            author = primary_agent or AgentId.CLAUDE
            # Enforce independent reviewer
            if reviewer_agent and reviewer_agent != author:
                reviewer = reviewer_agent
            elif author == AgentId.CLAUDE:
                reviewer = AgentId.GEMINI
            elif author == AgentId.GEMINI:
                reviewer = AgentId.CLAUDE
            else:
                reviewer = AgentId.GEMINI

            step1 = PlannedStep(
                sequence_order=1,
                title=f"Implementation: {title}",
                prompt=prompt,
                required_capabilities=["code"],
                suggested_agent=author,
                step_type="generation",
            )
            step2 = PlannedStep(
                sequence_order=2,
                title=f"Cross-Review by {reviewer.value.capitalize()}",
                prompt=(
                    f"Perform an independent code and security review of the following implementation for: '{title}'.\n"
                    f"Original Task: {prompt}\n"
                    f"Verify correctness, security boundaries, typing, and test coverage.\n"
                    f"Output your verdict: 'approved', 'changes_requested', or 'rejected' with specific findings."
                ),
                required_capabilities=["review", "security"],
                suggested_agent=reviewer,
                step_type="review",
                depends_on_sequence=1,
            )
            return [step1, step2]

        elif mode == ExecutionMode.PIPELINE:
            # Multi-stage pipeline: Implementation -> Security Analysis -> Frontend Integration
            steps = [
                PlannedStep(
                    sequence_order=1,
                    title=f"Backend Implementation: {title}",
                    prompt=prompt,
                    required_capabilities=["backend", "code"],
                    suggested_agent=primary_agent or AgentId.CLAUDE,
                    step_type="generation",
                ),
                PlannedStep(
                    sequence_order=2,
                    title="Security & Quality Validation",
                    prompt=f"Validate implementation security, test coverage, and API contracts for: {title}",
                    required_capabilities=["security", "testing"],
                    suggested_agent=reviewer_agent or AgentId.GEMINI,
                    step_type="validation",
                    depends_on_sequence=1,
                ),
                PlannedStep(
                    sequence_order=3,
                    title="Frontend Integration & Verification",
                    prompt=f"Integrate dashboard components or verify end-to-end user experience for: {title}",
                    required_capabilities=["frontend"],
                    suggested_agent=AgentId.ANTIGRAVITY,
                    step_type="generation",
                    depends_on_sequence=2,
                ),
            ]
            return steps

        elif mode == ExecutionMode.PARALLEL:
            agents = target_agents or [AgentId.CLAUDE, AgentId.GEMINI]
            steps = []
            for idx, agent in enumerate(agents, start=1):
                steps.append(
                    PlannedStep(
                        sequence_order=idx,
                        title=f"{agent.value.capitalize()} Investigation: {title}",
                        prompt=prompt,
                        required_capabilities=["code"],
                        suggested_agent=agent,
                        step_type="generation",
                    )
                )
            return steps

        elif mode == ExecutionMode.CONSENSUS:
            agents = target_agents or [AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY]
            steps = []
            for idx, agent in enumerate(agents, start=1):
                steps.append(
                    PlannedStep(
                        sequence_order=idx,
                        title=f"{agent.value.capitalize()} Proposal: {title}",
                        prompt=prompt,
                        required_capabilities=["code"],
                        suggested_agent=agent,
                        step_type="consensus",
                    )
                )
            return steps

        return [
            PlannedStep(
                sequence_order=1,
                title=f"Execute: {title}",
                prompt=prompt,
                required_capabilities=["code"],
                suggested_agent=primary_agent or AgentId.CLAUDE,
                step_type="generation",
            )
        ]
