"""Usage analytics (API_CONTRACTS.md §5). Only persisted, CLI-reported figures
are aggregated; spend is summed only where the basis is ``estimated``. See
meridian/schemas/analytics.py for the usage / spend / reported-cost split."""

from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select

from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionRunModel, ExecutionStepModel, UsageRecordModel
from meridian.schemas import AgentAnalytics, AgentId, AnalyticsSummary, CostBasis, ExecutionStatus, StepStatus

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])
FINISHED_STEPS = {StepStatus.COMPLETED.value, StepStatus.FAILED.value}
BILLING_NOTES = {
    AgentId.CLAUDE: "Claude Pro subscription: no per-run spend. The CLI's API-list-price figure is shown "
                    "as 'reported', not as cost.",
    AgentId.GEMINI: "Vertex AI via LiteLLM: billed by Google Cloud. Claude Code prices Gemini at Anthropic "
                    "rates, so its figure is unreliable and not counted.",
    AgentId.ANTIGRAVITY: "Antigravity quota: not reported by the CLI.",
}
PROVIDER_ERROR_HINTS = ("CLI reported error", "agy reported status", "proxy", "rate limit", "quota",
                        "overloaded", "429", "401", "403", "no result event")


@router.get("/summary", response_model=AnalyticsSummary)
async def summary(state: AppState = Depends(get_state)) -> AnalyticsSummary:
    async with state.db.session() as s:
        runs = (await s.scalars(select(ExecutionRunModel))).all()
        steps = (await s.scalars(select(ExecutionStepModel))).all()
        usage = (await s.scalars(select(UsageRecordModel))).all()

    first_run: dict[str, ExecutionRunModel] = {}
    for r in sorted(runs, key=lambda r: r.created_at):
        first_run.setdefault(r.task_id, r)
    retried = {r.id for r in runs if first_run[r.task_id].id != r.id}
    durations = [(r.completed_at - r.started_at).total_seconds() * 1000
                 for r in runs if r.started_at and r.completed_at]
    usage_by_agent: dict[str, list[UsageRecordModel]] = defaultdict(list)
    usage_by_step: dict[str, UsageRecordModel] = {}
    for u in usage:
        usage_by_agent[u.agent_id].append(u)
        if u.step_id:
            usage_by_step[u.step_id] = u

    by_agent: list[AgentAnalytics] = []
    for agent in AgentId:
        agent_steps = [st for st in steps if st.agent_id == agent.value]
        finished = [st for st in agent_steps if st.status in FINISHED_STEPS]
        records = usage_by_agent[agent.value]
        timed = [st.duration_ms for st in finished if st.duration_ms is not None]
        completed = sum(1 for st in agent_steps if st.status == StepStatus.COMPLETED.value)
        unreported = sum(1 for st in finished if (u := usage_by_step.get(st.id)) is None
                         or (u.input_tokens == 0 and u.output_tokens == 0))
        by_agent.append(AgentAnalytics(
            agent_id=agent,
            executions=len({st.execution_id for st in agent_steps}),
            steps=len(agent_steps),
            input_tokens=sum(u.input_tokens for u in records),
            output_tokens=sum(u.output_tokens for u in records),
            cache_read_tokens=sum(u.cache_read_tokens for u in records),
            cache_write_tokens=sum(u.cache_write_tokens for u in records),
            requests=len(records),
            estimated_cost_usd=round(sum(u.estimated_cost_usd for u in records
                                         if u.cost_basis == CostBasis.ESTIMATED.value), 6),
            avg_duration_ms=sum(timed) / len(timed) if timed else 0.0,
            success_rate=completed / len(finished) if finished else 0.0,
            cost_bases=sorted({CostBasis(u.cost_basis) for u in records}, key=lambda c: c.value),
            completed_steps=completed,
            failed_steps=sum(1 for st in agent_steps if st.status == StepStatus.FAILED.value),
            cancelled_steps=sum(1 for st in agent_steps if st.status == StepStatus.CANCELLED.value),
            retried_executions=len({st.execution_id for st in agent_steps if st.execution_id in retried}),
            total_duration_ms=sum(timed),
            providers=sorted({u.provider for u in records if u.provider}),
            models=sorted({u.model for u in records if u.model}),
            usage_unreported_steps=unreported,
            reported_cost_usd=round(sum(u.reported_cost_usd or 0.0 for u in records), 6),
            billing_note=BILLING_NOTES[agent],
            paused=state.settings.is_paused(agent),
        ))
    return AnalyticsSummary(
        total_executions=len(runs),
        completed_executions=sum(1 for r in runs if r.status == ExecutionStatus.COMPLETED.value),
        failed_executions=sum(1 for r in runs if r.status == ExecutionStatus.FAILED.value),
        cancelled_executions=sum(1 for r in runs if r.status == ExecutionStatus.CANCELLED.value),
        interrupted_executions=sum(1 for r in runs if r.status == ExecutionStatus.INTERRUPTED.value),
        active_executions=sum(1 for r in runs if ExecutionStatus(r.status).is_active),
        retried_executions=len(retried),
        usage_errors=sum(1 for st in steps if st.status == StepStatus.FAILED.value and st.error_message
                         and any(h.lower() in st.error_message.lower() for h in PROVIDER_ERROR_HINTS)),
        total_input_tokens=sum(u.input_tokens for u in usage),
        total_output_tokens=sum(u.output_tokens for u in usage),
        total_estimated_cost_usd=round(sum(u.estimated_cost_usd for u in usage
                                           if u.cost_basis == CostBasis.ESTIMATED.value), 6),
        avg_duration_ms=sum(durations) / len(durations) if durations else 0.0,
        cost_is_partial=any(u.cost_basis != CostBasis.ESTIMATED.value for u in usage),
        by_agent=by_agent,
    )
