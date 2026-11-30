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


def agent_summary(row: AgentModel, settings: MeridianSettings | None = None) -> AgentSummary:
    from meridian.config import get_settings

    s = settings or get_settings()
    is_paused = s.is_paused(row.id)
    health = "paused" if is_paused else row.health
    available = False if is_paused else row.available
    return AgentSummary(
        id=row.id, name=row.name, role=row.role, cli_command=row.cli_command,
        cli_version=row.cli_version, available=available, health=health,
        branch=row.branch, worktree_path=display_path(row.worktree_path),
        capabilities=row.capabilities, last_probed_at=row.last_probed_at,
        provider=row.provider, model=row.model, model_verified=row.model_verified,
        auth_profile=row.auth_profile, health_detail=row.health_detail,
        paused=is_paused,
        paused_reason=s.paused_reason if is_paused else None,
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
    model = usage[0].model if usage else None
    cost_basis = CostBasis(usage[0].cost_basis) if usage else None
    reported_cost = usage[0].estimated_cost_usd if usage and usage[0].cost_basis == ESTIMATED else None
    return ExecutionStepSummary(
        id=row.id, execution_id=row.execution_id, step_order=row.step_order,
        agent_id=row.agent_id, step_type=row.step_type, prompt=row.prompt, status=row.status,
        output_text=row.output_text, exit_code=row.exit_code, error_message=row.error_message,
        duration_ms=row.duration_ms, started_at=row.started_at, completed_at=row.completed_at,
        step_index=row.step_order, name=_step_name(row), output_summary=_summary(row.output_text),
        input_tokens=sum(u.input_tokens for u in usage),
        output_tokens=sum(u.output_tokens for u in usage),
        estimated_cost_usd=sum(u.estimated_cost_usd for u in usage if u.cost_basis == ESTIMATED),
        pid=row.pid,
        session_id=row.session_id,
        model=model,
        cost_basis=cost_basis,
        reported_cost_usd=reported_cost,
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
    content_raw = row.content or ""
    task_id = None
    recipient_agent = None
    message_type = None
    related_files: list[str] = []
    status = None
    body_text = content_raw

    if content_raw.startswith('{"__msg__":'):
        import json

        try:
            parsed = json.loads(content_raw)
            body_text = parsed.get("content", content_raw)
            task_id = parsed.get("task_id")
            recipient = parsed.get("recipient_agent")
            recipient_agent = AgentId(recipient) if recipient else None
            message_type = parsed.get("message_type")
            related_files = parsed.get("related_files") or []
            status = parsed.get("status")
        except Exception:
            body_text = content_raw

    return SharedContextEntry(
        id=row.id,
        execution_id=row.execution_id,
        task_id=task_id,
        author_agent=AgentId(row.author_agent) if isinstance(row.author_agent, str) else row.author_agent,
        recipient_agent=recipient_agent,
        message_type=message_type,
        topic=row.topic,
        content=body_text,
        related_files=related_files,
        status=status,
        created_at=row.created_at,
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
            id=r.id, task_id=r.task_id, parent_execution_id=getattr(r, "parent_execution_id", None),
            task_title=titles.get(r.task_id), mode=r.mode, status=r.status,
            error_message=r.error_message, started_at=r.started_at, completed_at=r.completed_at,
            created_at=r.created_at,
            steps=[step_summary(st, usage_by_step[st.id]) for st in steps_by_run[r.id]],
            active_step_ids=active, lifecycle_note=lifecycle_note(r.status, len(active)),
            permission_profile=getattr(r, "permission_profile", "read_only") or "read_only",
            approval_reasons=getattr(r, "approval_reasons", []),
            approved=bool(getattr(r, "sensitive_approved", False)),
        ))
    return summaries


def lifecycle_note(status: str, running_steps: int) -> str | None:
    """Plain-language explanation of pause and interrupted states (ORC-01)."""
    if status == "paused":
        if running_steps:
            return (f"Paused: no further steps will start. {running_steps} step(s) already running will "
                    "continue until they finish - pause does not suspend a running agent process. "
                    "Use cancel to stop it immediately.")
        return "Paused: no further steps will start until resumed. Use cancel to stop the execution."
    if status == "interrupted":
        return "Interrupted: backend restarted while running; it was not resumed automatically. Use retry to run it again."
    return None


async def execution_detail(s: AsyncSession, run: ExecutionRunModel) -> ExecutionDetail:
    summary = (await execution_summaries(s, [run]))[0]
    reviews = (await s.scalars(select(ReviewModel).where(ReviewModel.execution_id == run.id)
                               .order_by(ReviewModel.created_at))).all()
    usage = (await s.scalars(select(UsageRecordModel).where(UsageRecordModel.execution_id == run.id))).all()
    return ExecutionDetail(**summary.model_dump(), reviews=[review_record(r) for r in reviews],
                           usage_summary=usage_summary(list(usage)))


def approval_record(row) -> "ApprovalRecord":
    from meridian.schemas.approvals import ApprovalRecord

    return ApprovalRecord(
        id=row.id, task_id=row.task_id, execution_id=row.execution_id, operation_type=row.operation_type,
        description=row.description, target_resource=row.target_resource or "", reasons=row.reasons,
        risk=row.risk, requested_by=row.requested_by, requested_by_agent=row.requested_by,
        status=row.status, decided_by=row.decided_by, decision_note=row.decision_note,
        created_at=row.created_at, expires_at=row.expires_at, decided_at=row.decided_at,
        resolved_at=row.decided_at,
    )
