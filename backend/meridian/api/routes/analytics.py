"""Usage analytics (API_CONTRACTS.md §5). Only persisted, CLI-reported figures
are aggregated; costs are summed only where the basis is ``estimated``."""

from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select

from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionRunModel, ExecutionStepModel, UsageRecordModel
from meridian.schemas import AgentAnalytics, AgentId, AnalyticsSummary, CostBasis, ExecutionStatus, StepStatus

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])
FINISHED_STEPS = {StepStatus.COMPLETED.value, StepStatus.FAILED.value}


@router.get("/summary", response_model=AnalyticsSummary)
async def summary(state: AppState = Depends(get_state)) -> AnalyticsSummary:
    async with state.db.session() as s:
        runs = (await s.scalars(select(ExecutionRunModel))).all()
        steps = (await s.scalars(select(ExecutionStepModel))).all()
        usage = (await s.scalars(select(UsageRecordModel))).all()

    durations = [(r.completed_at - r.started_at).total_seconds() * 1000
                 for r in runs if r.started_at and r.completed_at]
    by_agent: list[AgentAnalytics] = []
    usage_by_agent: dict[str, list[UsageRecordModel]] = defaultdict(list)
    for u in usage:
        usage_by_agent[u.agent_id].append(u)
    for agent in AgentId:
        agent_steps = [st for st in steps if st.agent_id == agent.value]
        finished = [st for st in agent_steps if st.status in FINISHED_STEPS]
        records = usage_by_agent[agent.value]
        timed = [st.duration_ms for st in finished if st.duration_ms is not None]
        by_agent.append(AgentAnalytics(
            agent_id=agent,
            executions=len({st.execution_id for st in agent_steps}),
            steps=len(agent_steps),
            input_tokens=sum(u.input_tokens for u in records),
            output_tokens=sum(u.output_tokens for u in records),
            estimated_cost_usd=round(sum(u.estimated_cost_usd for u in records
                                         if u.cost_basis == CostBasis.ESTIMATED.value), 6),
            avg_duration_ms=sum(timed) / len(timed) if timed else 0.0,
            success_rate=(sum(1 for st in finished if st.status == StepStatus.COMPLETED.value) / len(finished))
            if finished else 0.0,
            cost_bases=sorted({CostBasis(u.cost_basis) for u in records}, key=lambda c: c.value),
        ))
    return AnalyticsSummary(
        total_executions=len(runs),
        completed_executions=sum(1 for r in runs if r.status == ExecutionStatus.COMPLETED.value),
        failed_executions=sum(1 for r in runs if r.status == ExecutionStatus.FAILED.value),
        total_input_tokens=sum(u.input_tokens for u in usage),
        total_output_tokens=sum(u.output_tokens for u in usage),
        total_estimated_cost_usd=round(sum(u.estimated_cost_usd for u in usage
                                           if u.cost_basis == CostBasis.ESTIMATED.value), 6),
        avg_duration_ms=sum(durations) / len(durations) if durations else 0.0,
        cost_is_partial=any(u.cost_basis != CostBasis.ESTIMATED.value for u in usage),
        by_agent=by_agent,
    )
