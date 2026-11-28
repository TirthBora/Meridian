"""ORM rows -> API schemas.

This is where dashboard-compatibility fields are derived (see docs/API_COMPAT.md)
and where absolute local paths are converted to display paths.
"""

from __future__ import annotations

from collections import defaultdict

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.config import display_path
from meridian.db.models import (
    AgentModel,
    ExecutionLogModel,
    ExecutionRunModel,
    ExecutionStepModel,
    ReviewModel,
    SharedContextEntryModel,
    TaskModel,
    UsageRecordModel,
)
from meridian.db.seed import DEFINITIONS_BY_ID
from meridian.schemas import (
    AgentSummary,
    CostBasis,
    ExecutionDetail,
    ExecutionLogEntry,
    ExecutionStepSummary,
    ExecutionSummary,
    ExecutionUsageSummary,
    ReviewFinding,
    ReviewRecord,
    SharedContextEntry,
    TaskSummary,
)
from meridian.schemas.enums import AgentId

SUMMARY_CHARS = 280
ESTIMATED = CostBasis.ESTIMATED.value


def agent_summary(row: AgentModel) -> AgentSummary:
    return AgentSummary(
        id=row.id, name=row.name, role=row.role, cli_command=row.cli_command,
        cli_version=row.cli_version, available=row.available, health=row.health,
        branch=row.branch, worktree_path=display_path(row.worktree_path),
        capabilities=row.capabilities, last_probed_at=row.last_probed_at,
        provider=row.provider, model=row.model, model_verified=row.model_verified,
        auth_profile=row.auth_profile, health_detail=row.health_detail,
    )


def task_summary(row: TaskModel) -> TaskSummary:
    return TaskSummary(
        id=row.id, title=row.title, prompt=row.prompt, mode=row.mode,
        primary_agent=row.primary_agent, reviewer_agent=row.reviewer_agent,
        target_agents=row.target_agents, status=row.status, created_at=row.created_at,
    )


def _step_name(row: ExecutionStepModel) -> str:
    agent = DEFINITIONS_BY_ID[AgentId(row.agent_id)].name
    return f"{row.step_type.capitalize()} - {agent}"


def _summary(text: str | None) -> str | None:
    if not text:
        return None
    return text if len(text) <= SUMMARY_CHARS else text[:SUMMARY_CHARS] + "..."


def step_summary(row: ExecutionStepModel, usage: list[UsageRecordModel]) -> ExecutionStepSummary:
    return ExecutionStepSummary(
        id=row.id, execution_id=row.execution_id, step_order=row.step_order,
        agent_id=row.agent_id, step_type=row.step_type, prompt=row.prompt, status=row.status,
        output_text=row.output_text, exit_code=row.exit_code, error_message=row.error_message,
        duration_ms=row.duration_ms, started_at=row.started_at, completed_at=row.completed_at,
        step_index=row.step_order, name=_step_name(row), output_summary=_summary(row.output_text),
        input_tokens=sum(u.input_tokens for u in usage),
        output_tokens=sum(u.output_tokens for u in usage),
        estimated_cost_usd=sum(u.estimated_cost_usd for u in usage if u.cost_basis == ESTIMATED),
    )


def usage_summary(rows: list[UsageRecordModel]) -> ExecutionUsageSummary:
    return ExecutionUsageSummary(
        input_tokens=sum(r.input_tokens for r in rows),
        output_tokens=sum(r.output_tokens for r in rows),
        estimated_cost_usd=round(sum(r.estimated_cost_usd for r in rows if r.cost_basis == ESTIMATED), 6),
        duration_ms=sum(r.duration_ms for r in rows),
        cost_bases=sorted({CostBasis(r.cost_basis) for r in rows}, key=lambda c: c.value),
    )


def review_record(row: ReviewModel) -> ReviewRecord:
    findings: list[ReviewFinding] = []
    for item in row.findings:
        try:
            findings.append(ReviewFinding.model_validate(item))
        except ValidationError:
            continue
    return ReviewRecord(
        id=row.id, execution_id=row.execution_id, step_id=row.step_id,
        author_agent=row.author_agent, reviewer_agent=row.reviewer_agent, decision=row.decision,
        summary=row.summary, findings=findings, created_at=row.created_at, updated_at=row.updated_at,
    )


def log_entry(row: ExecutionLogModel, agent_by_step: dict[str, str]) -> ExecutionLogEntry:
    return ExecutionLogEntry(
        id=row.id, execution_id=row.execution_id, step_id=row.step_id, seq=row.seq,
        level=row.level, source=row.source, message=row.message, created_at=row.created_at,
        stream={"stdout": "stdout", "stderr": "stderr"}.get(row.source, "system"),
        timestamp=row.created_at,
        agent_id=agent_by_step.get(row.step_id) if row.step_id else None,
    )


def context_entry(row: SharedContextEntryModel) -> SharedContextEntry:
    return SharedContextEntry(
        id=row.id, execution_id=row.execution_id, author_agent=row.author_agent,
        topic=row.topic, content=row.content, created_at=row.created_at,
    )


async def execution_summaries(s: AsyncSession, runs: list[ExecutionRunModel]) -> list[ExecutionSummary]:
    if not runs:
        return []
    ids = [r.id for r in runs]
    steps = (await s.scalars(select(ExecutionStepModel).where(ExecutionStepModel.execution_id.in_(ids))
                             .order_by(ExecutionStepModel.step_order))).all()
    usage = (await s.scalars(select(UsageRecordModel).where(UsageRecordModel.execution_id.in_(ids)))).all()
    titles = dict((await s.execute(select(TaskModel.id, TaskModel.title)
                                   .where(TaskModel.id.in_({r.task_id for r in runs})))).all())
    usage_by_step: dict[str, list[UsageRecordModel]] = defaultdict(list)
    for u in usage:
        if u.step_id:
            usage_by_step[u.step_id].append(u)
    steps_by_run: dict[str, list[ExecutionStepModel]] = defaultdict(list)
    for st in steps:
        steps_by_run[st.execution_id].append(st)
    summaries = []
    for r in runs:
        active = [st.id for st in steps_by_run[r.id] if st.status == "running"]
        summaries.append(ExecutionSummary(
            id=r.id, task_id=r.task_id, task_title=titles.get(r.task_id), mode=r.mode, status=r.status,
            error_message=r.error_message, started_at=r.started_at, completed_at=r.completed_at,
            created_at=r.created_at,
            steps=[step_summary(st, usage_by_step[st.id]) for st in steps_by_run[r.id]],
            active_step_ids=active, lifecycle_note=lifecycle_note(r.status, len(active)),
        ))
    return summaries


def lifecycle_note(status: str, running_steps: int) -> str | None:
    """Plain-language explanation of pause (ORC-01). Pause never suspends a process."""
    if status != "paused":
        return None
    if running_steps:
        return (f"Paused: no further steps will start. {running_steps} step(s) already running will "
                "continue until they finish - pause does not suspend a running agent process. "
                "Use cancel to stop it immediately.")
    return "Paused: no further steps will start until resumed. Use cancel to stop the execution."


async def execution_detail(s: AsyncSession, run: ExecutionRunModel) -> ExecutionDetail:
    summary = (await execution_summaries(s, [run]))[0]
    reviews = (await s.scalars(select(ReviewModel).where(ReviewModel.execution_id == run.id)
                               .order_by(ReviewModel.created_at))).all()
    usage = (await s.scalars(select(UsageRecordModel).where(UsageRecordModel.execution_id == run.id))).all()
    return ExecutionDetail(**summary.model_dump(), reviews=[review_record(r) for r in reviews],
                           usage_summary=usage_summary(list(usage)))
