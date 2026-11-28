"""Turns a task + execution mode into an ordered dependency graph of steps.

Every mode becomes plain data (PlannedStep with ``depends_on``); the scheduler
executes any such graph generically, running independent steps concurrently.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from meridian.schemas.enums import AgentId, ExecutionMode, StepType

DEFAULT_REVIEWER: dict[AgentId, AgentId] = {
    AgentId.CLAUDE: AgentId.GEMINI,
    AgentId.ANTIGRAVITY: AgentId.GEMINI,
    AgentId.GEMINI: AgentId.CLAUDE,
}
DEFAULT_PIPELINE = (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY)
ALL_AGENTS = (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY)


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
) -> list[PlannedStep]:
    targets = list(target_agents or [])
    primary = primary_agent or (targets[0] if targets else AgentId.CLAUDE)

    if mode == ExecutionMode.SINGLE:
        return [PlannedStep(1, primary, StepType.EXECUTE)]

    if mode == ExecutionMode.CROSS_REVIEW:
        reviewer = reviewer_agent or DEFAULT_REVIEWER[primary]
        if reviewer == primary:
            raise PlanError("cross_review requires a reviewer different from the author")
        return [
            PlannedStep(1, primary, StepType.EXECUTE),
            PlannedStep(2, reviewer, StepType.REVIEW, depends_on=[1]),
        ]

    if mode == ExecutionMode.PIPELINE:
        stages = targets or list(DEFAULT_PIPELINE)
        return [
            PlannedStep(i, agent, StepType.EXECUTE, depends_on=[i - 1] if i > 1 else [])
            for i, agent in enumerate(stages, start=1)
        ]

    if mode == ExecutionMode.PARALLEL:
        agents = targets or list(ALL_AGENTS)
        _no_duplicates(agents)
        return [PlannedStep(i, a, StepType.EXECUTE) for i, a in enumerate(agents, start=1)]

    if mode == ExecutionMode.CONSENSUS:
        agents = targets or list(ALL_AGENTS)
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
    # Each agent owns exactly one worktree, so it cannot run twice concurrently.
    if len(set(agents)) != len(agents):
        raise PlanError("an agent may appear only once in parallel/consensus modes")
