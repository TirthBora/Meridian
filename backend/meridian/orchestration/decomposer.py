"""Turns a task + execution mode into an ordered dependency graph of steps.

Every mode becomes plain data (PlannedStep with ``depends_on``); the scheduler
executes any such graph generically, running independent steps concurrently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Sequence

from meridian.schemas.enums import AgentId, ExecutionMode, StepType

DEFAULT_REVIEWER: dict[AgentId, AgentId] = {
    AgentId.CLAUDE: AgentId.GEMINI,
    AgentId.ANTIGRAVITY: AgentId.GEMINI,
    AgentId.GEMINI: AgentId.CLAUDE,
}
DEFAULT_PIPELINE = (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY)
ALL_AGENTS = (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY)
MAX_REVIEW_ROUNDS = 3


class PlanError(ValueError):
    pass


@dataclass
class PlannedStep:
    order: int  # 1-based, unique within the execution
    agent_id: AgentId
    step_type: StepType
    depends_on: list[int] = field(default_factory=list)


def plan(
    mode: ExecutionMode,
    primary_agent: AgentId | None = None,
    reviewer_agent: AgentId | None = None,
    target_agents: list[AgentId] | None = None,
    *,
    active_agents: Sequence[AgentId] | None = None,
    revise_after_review: bool = False,
    review_rounds: int = 1,
) -> list[PlannedStep]:
    """``review_rounds`` (cross-review with revision): each round is the author's
    REVISE followed by the reviewer's verifying REVIEW. Bounded to MAX_REVIEW_ROUNDS,
    so a review loop can never run forever; the scheduler skips the remaining rounds
    as soon as a verification approves."""
    targets = list(target_agents or [])
    primary = primary_agent or (targets[0] if targets else AgentId.CLAUDE)

    if mode in (ExecutionMode.SINGLE, ExecutionMode.INDIVIDUAL):
        return [PlannedStep(1, primary, StepType.EXECUTE)]

    if mode == ExecutionMode.CROSS_REVIEW:
        reviewer = reviewer_agent or DEFAULT_REVIEWER[primary]
        if reviewer == primary:
            raise PlanError("cross_review requires a reviewer different from the author")
        steps = [
            PlannedStep(1, primary, StepType.EXECUTE),
            PlannedStep(2, reviewer, StepType.REVIEW, depends_on=[1]),
        ]
        if revise_after_review:
            rounds = max(1, min(int(review_rounds or 1), MAX_REVIEW_ROUNDS))
            impl, review = 1, 2
            for _ in range(rounds):
                revise = len(steps) + 1
                steps.append(PlannedStep(revise, primary, StepType.REVISE, depends_on=[impl, review]))
                verify = len(steps) + 1
                steps.append(PlannedStep(verify, reviewer, StepType.REVIEW, depends_on=[revise, review]))
                impl, review = revise, verify
        return steps

    if mode == ExecutionMode.COLLABORATIVE:
        pool = targets or list(active_agents or [AgentId.CLAUDE, AgentId.GEMINI])
        _no_duplicates(pool)
        if len(pool) < 2:
            raise PlanError("collaborative mode requires at least two agents")
        steps = [PlannedStep(1, primary, StepType.PLAN, [])]
        sub_orders: list[int] = []
        for i, agent in enumerate(pool, start=2):
            steps.append(PlannedStep(i, agent, StepType.EXECUTE, depends_on=[1]))
            sub_orders.append(i)
        steps.append(PlannedStep(len(steps) + 1, primary, StepType.SYNTHESIZE, depends_on=sub_orders))
        return steps

    if mode == ExecutionMode.PIPELINE:
        stages = targets or list(active_agents or DEFAULT_PIPELINE)
        return [
            PlannedStep(i, agent, StepType.EXECUTE, depends_on=[i - 1] if i > 1 else [])
            for i, agent in enumerate(stages, start=1)
        ]

    if mode == ExecutionMode.PARALLEL:
        agents = targets or list(active_agents or ALL_AGENTS)
        _no_duplicates(agents)
        return [PlannedStep(i, a, StepType.EXECUTE) for i, a in enumerate(agents, start=1)]

    if mode == ExecutionMode.CONSENSUS:
        agents = targets or list(active_agents or ALL_AGENTS)
        _no_duplicates(agents)
        if len(agents) < 2:
            raise PlanError("consensus needs at least two agents")
        steps = [PlannedStep(i, a, StepType.EXECUTE) for i, a in enumerate(agents, start=1)]
        steps.append(
            PlannedStep(len(steps) + 1, primary, StepType.SYNTHESIZE, depends_on=[s.order for s in steps])
        )
        return steps

    raise PlanError(f"unsupported mode {mode}")


def _no_duplicates(agents: list[AgentId]) -> None:
    if len(set(agents)) != len(agents):
        raise PlanError("an agent may appear only once in parallel/consensus modes")
