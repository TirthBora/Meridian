"""Execution scheduler: runs a planned step graph across the three agents.

- Independent ready steps run concurrently; dependants wait. Each agent has a
  lock because it owns exactly one worktree.
- Pause stops new steps from starting (a running CLI step is not suspended).
  Cancel kills running agent processes (whole tree) and cancels the rest.
  Retry creates a fresh execution of the same task.
- Every adapter event is redacted by the adapter, persisted as an
  execution_log row with a monotonically increasing ``seq``, and published
  on the EventBus for WebSocket/SSE clients.
- Review steps produce a ReviewModel with author != reviewer; the verdict is
  parsed strictly (no explicit verdict -> pending, never assumed approval).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update

from meridian.adapters.base import AgentEvent
from meridian.adapters.registry import AdapterRegistry
from meridian.config import MeridianSettings
from meridian.db.base import utc_now
from meridian.db.models import (
    AgentMessageModel,
    AgentModel,
    ExecutionLogModel,
    ExecutionRunModel,
    ExecutionStepModel,
    ReviewModel,
    SharedContextEntryModel,
    TaskModel,
    UsageRecordModel,
)
from meridian.db.session import Database
from meridian.db.models import ApprovalModel
from meridian.db.seed import DEFINITIONS_BY_ID, worktree_for
from meridian.orchestration import workspace_guard
from meridian.orchestration.approvals import ApprovalError, ApprovalManager, approval_reasons
from meridian.orchestration.decomposer import PlanError, PlannedStep, plan
from meridian.orchestration.event_bus import EventBus
from meridian.orchestration import memory as project_memory
from meridian.orchestration import verification
from meridian.orchestration.analyzer import analyze, relevant_files
from meridian.orchestration.prompts import PromptStats, build_step_prompt
from meridian.orchestration.review_parser import parse_resolutions, parse_review
from meridian.schemas.reviews import SEVERITY_RANK
from meridian.adapters.process import ProcessRunner
from meridian.orchestration.router import route
from meridian.schemas.enums import (
    AgentHealth,
    AgentId,
    ApprovalStatus,
    CostBasis,
    ExecutionMode,
    ExecutionStatus,
    LogLevel,
    LogSource,
    MessageStatus,
    MessageType,
    PermissionProfile,
    StepStatus,
    StepType,
    StreamEventType,
)
from meridian.schemas.tasks import TaskCreateRequest
from meridian.security.redactor import SecretRedactor

logger = logging.getLogger("meridian.scheduler")

LOGGED_KINDS = {"text", "tool", "status", "result", "error", "stderr"}
META = "_meridian"

# Test summaries a CLI prints (pytest, vitest/jest, go, cargo). Only lines that
# really look like a test-runner summary become TEST_RESULT messages.
TEST_SUMMARY = re.compile(
    r"^.*(?:\b\d+\s+(?:passed|failed|errors?|skipped)\b.*|Tests?:?\s+\d+\s+(?:passed|failed).*|"
    r"test result: (?:ok|FAILED).*|^(?:ok|FAIL)\s+\S+\s+[\d.]+s)$",
    re.IGNORECASE | re.MULTILINE,
)


def parse_test_results(output: str) -> str | None:
    """The '## Test results' section if present, else real test-runner summary lines, else None."""
    text = output or ""
    m = re.search(r"^##\s*Test results\s*$(.*?)(?=^##\s|\Z)", text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    if m and m.group(1).strip():
        return m.group(1).strip()[:4000]
    lines = [ln.strip() for ln in TEST_SUMMARY.findall(text) if ln.strip()]
    return "\n".join(lines[:20]) if lines else None


class LifecycleError(Exception):
    """Operation not valid for the execution's current state (HTTP 409)."""


class CapacityError(LifecycleError):
    """Too many executions queued or running (HTTP 429); nothing was started."""


@dataclass
class _Step:
    id: str
    order: int
    agent_id: AgentId
    step_type: StepType
    depends_on: list[int]


class ExecutionScheduler:
    def __init__(
        self,
        db: Database,
        registry: AdapterRegistry,
        bus: EventBus,
        settings: MeridianSettings,
        process_manager: Any = None,
        approval_manager: ApprovalManager | None = None,
    ) -> None:
        self.db = db
        self.registry = registry
        self.bus = bus
        self.settings = settings
        self.process_manager = process_manager
        self.approvals = approval_manager or ApprovalManager(db, ttl_hours=settings.approval_ttl_hours)
        self.redactor = SecretRedactor()
        self._runs: dict[str, asyncio.Task[None]] = {}
        self._gates: dict[str, asyncio.Event] = {}  # set => allowed to start steps
        self._cancelled: set[str] = set()
        self._live_keys: dict[str, set[tuple[AgentId, str]]] = {}
        self._agent_locks = {a: asyncio.Lock() for a in AgentId}
        self._slots = asyncio.Semaphore(settings.max_concurrent_executions)
        self._seq: dict[str, int] = {}
        self._starting: set[str] = set()
        self._reviews: dict[tuple[str, int], tuple[Any, list]] = {}
        # (execution, step order) -> [(review id, finding index)]: exactly the numbered findings
        # that step was shown, so its "finding N" resolutions land on the right finding.
        self._finding_refs: dict[tuple[str, int], list[tuple[str, int]]] = {}
        self._changed: dict[str, dict[AgentId, set[str]]] = {}
        self._verify_runner = ProcessRunner(grace_sec=settings.cancel_grace_sec)

    # ------------------------------------------------------------------ setup
    async def recover_interrupted(self) -> int:
        """Executions left running by a previous process cannot be resumed."""
        async with self.db.session() as s:
            stale = (await s.scalars(select(ExecutionRunModel).where(
                ExecutionRunModel.status.in_([
                    ExecutionStatus.RUNNING.value,
                    ExecutionStatus.PAUSED.value,
                    ExecutionStatus.REVIEWING.value,
                    ExecutionStatus.QUEUED.value,
                ])
            ))).all()
            for run in stale:
                run.status = ExecutionStatus.INTERRUPTED.value
                run.error_message = "interrupted: backend restarted while running"
                run.completed_at = utc_now()
                for step in (await s.scalars(select(ExecutionStepModel).where(
                    ExecutionStepModel.execution_id == run.id,
                    ExecutionStepModel.status.in_([StepStatus.RUNNING.value, StepStatus.PENDING.value]),
                ))).all():
                    step.status = StepStatus.FAILED.value if step.status == StepStatus.RUNNING.value else StepStatus.CANCELLED.value
                    step.error_message = "interrupted: backend restarted"
                task = await s.get(TaskModel, run.task_id)
                if task is not None:
                    task.status = ExecutionStatus.INTERRUPTED.value
                s.add(self.new_message(
                    task_id=run.task_id,
                    execution_id=run.id,
                    step_id=None,
                    sender="meridian",
                    recipient="user",
                    message_type="decision",
                    content="Execution interrupted: backend restarted while running. It was not resumed "
                            "automatically; retry it explicitly (sensitive work is re-gated for approval).",
                ))
                logger.warning("recovery: execution %s marked interrupted", run.id)
            await s.commit()
            return len(stale)

    # --------------------------------------------------------------- creation
    async def _health_map(self) -> dict[AgentId, AgentHealth]:
        async with self.db.session() as s:
            rows = (await s.scalars(select(AgentModel))).all()
        return {AgentId(r.id): AgentHealth(r.health) for r in rows if r.last_probed_at is not None}

    def resolve_request(self, req: TaskCreateRequest) -> tuple[TaskCreateRequest, dict | None]:
        """``mode=auto`` -> a concrete mode and agents chosen by the analyzer (with rationale)."""
        if req.mode != ExecutionMode.AUTO:
            return req, None
        analysis = analyze(req.title, req.prompt, active_agents=self.active_agents(),
                           permission_profile=req.permission_profile, preferred_primary=req.primary_agent)
        resolved = req.model_copy(update={
            "mode": analysis.mode, "primary_agent": analysis.primary_agent,
            "reviewer_agent": analysis.reviewer_agent, "target_agents": analysis.target_agents,
            "revise_after_review": analysis.revise_after_review or req.revise_after_review,
            "review_rounds": max(analysis.review_rounds, req.review_rounds),
        })
        return resolved, analysis.as_dict()

    def preview(self, req: TaskCreateRequest) -> dict:
        """What ``create`` would do, without side effects (plan preview for the user)."""
        resolved, analysis = self.resolve_request(req)
        primary = resolved.primary_agent
        if primary is None and resolved.mode in (ExecutionMode.SINGLE, ExecutionMode.CROSS_REVIEW):
            exclude = {resolved.reviewer_agent} if resolved.reviewer_agent else set()
            primary = route(f"{resolved.title} {resolved.prompt}", None, exclude | self._paused_set())
        steps = plan(resolved.mode, primary, resolved.reviewer_agent, list(resolved.target_agents),
                     active_agents=self.active_agents(), revise_after_review=resolved.revise_after_review,
                     review_rounds=resolved.review_rounds)
        reasons = approval_reasons(resolved.title, resolved.prompt, resolved.permission_profile, resolved.require_approval)
        return {"mode": resolved.mode.value, "primary_agent": primary.value if primary else None,
                "analysis": analysis, "approval_reasons": reasons,
                "relevant_files": relevant_files(f"{resolved.title}\n{resolved.prompt}"),
                "steps": [{"order": p.order, "agent_id": p.agent_id.value, "step_type": p.step_type.value,
                           "depends_on": p.depends_on} for p in steps]}

    def _paused_set(self) -> set[AgentId]:
        return {a for a in AgentId if self.settings.is_paused(a)}

    async def create(self, req: TaskCreateRequest, internal_meta: dict | None = None) -> tuple[str, str]:
        req, analysis = self.resolve_request(req)
        primary = req.primary_agent
        if primary is None and req.mode in (ExecutionMode.SINGLE, ExecutionMode.CROSS_REVIEW, ExecutionMode.CONSENSUS) and not (
            req.mode == ExecutionMode.CONSENSUS and req.target_agents
        ):
            exclude = {req.reviewer_agent} if req.reviewer_agent else set()
            # paused agents are never routing candidates (Phase 3 could route to a paused agent, then fail)
            primary = route(f"{req.title} {req.prompt}", await self._health_map(), exclude | self._paused_set())

        # Check paused agents
        if primary and self.settings.is_paused(primary):
            raise PlanError(f"agent '{primary.value}' is paused ({self.settings.paused_reason})")
        if req.reviewer_agent and self.settings.is_paused(req.reviewer_agent):
            raise PlanError(f"reviewer agent '{req.reviewer_agent.value}' is paused ({self.settings.paused_reason})")
        for target in req.target_agents:
            if self.settings.is_paused(target):
                raise PlanError(f"agent '{target.value}' is paused ({self.settings.paused_reason})")

        reasons = approval_reasons(
            req.title, req.prompt, req.permission_profile, req.require_approval
        )
        initial_status = (
            ExecutionStatus.WAITING_FOR_APPROVAL if reasons else ExecutionStatus.PENDING
        )

        active = [
            a
            for a in (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY)
            if not self.settings.is_paused(a)
        ]
        steps = plan(
            req.mode,
            primary,
            req.reviewer_agent,
            list(req.target_agents),
            active_agents=active,
            revise_after_review=req.revise_after_review,
            review_rounds=req.review_rounds,
        )
        reviewer = next((s.agent_id for s in steps if s.step_type == StepType.REVIEW), req.reviewer_agent)
        async with self.db.session() as s:
            task = TaskModel(
                title=req.title,
                prompt=req.prompt,
                mode=req.mode.value,
                primary_agent=primary.value if primary else None,
                reviewer_agent=reviewer.value if reviewer else None,
                status=initial_status.value,
            )
            task.target_agents = [a.value for a in req.target_agents]
            meta = {k: v for k, v in dict(req.metadata).items() if k != META}  # clients cannot set internal flags
            meta[META] = {"require_approval": bool(req.require_approval),
                          "permission_profile": req.permission_profile.value,
                          "review_rounds": req.review_rounds, "verify_tests": bool(req.verify_tests),
                          "relevant_files": relevant_files(f"{req.title}\n{req.prompt}"),
                          **({"analysis": analysis} if analysis else {}), **(internal_meta or {})}
            task.metadata_dict = meta
            s.add(task)
            await s.flush()
            run = self._new_run(
                s,
                task,
                steps,
                reasons=reasons,
                permission_profile=req.permission_profile.value,
            )
            await s.flush()
            self._gate(s, task, run, reasons)
            if analysis:
                s.add(self.new_message(
                    task_id=task.id, execution_id=run.id, step_id=None, sender="meridian", recipient="user",
                    message_type="decision",
                    content=f"Auto mode chose {analysis['mode']} with {analysis['primary_agent']}"
                            + (f" (reviewer {analysis['reviewer_agent']})" if analysis.get("reviewer_agent") else "")
                            + ". " + "; ".join(analysis["rationale"]),
                    related_files=analysis.get("relevant_files") or None))
            await s.commit()
            return task.id, run.id

    def _gate(self, s, task: TaskModel, run: ExecutionRunModel, reasons: list[str]) -> None:
        """Opens the approval request for a new waiting run (same transaction)."""
        if not reasons:
            return
        self.approvals.new_request(
            s, operation_type="execution", description=f"{task.title}"[:2000], requested_by="meridian",
            reasons=reasons, task_id=task.id, execution_id=run.id, target_resource=task.mode,
        )
        s.add(self.new_message(
            task_id=task.id, execution_id=run.id, step_id=None, sender="meridian", recipient="user",
            message_type="question", content=f"Human approval required: {', '.join(reasons)}",
        ))

    def _new_run(
        self,
        s,
        task: TaskModel,
        steps,
        reasons: list[str] | None = None,
        permission_profile: str = "read_only",
    ) -> ExecutionRunModel:
        import json

        status_val = (
            ExecutionStatus.WAITING_FOR_APPROVAL.value
            if reasons
            else ExecutionStatus.PENDING.value
        )
        run = ExecutionRunModel(
            task_id=task.id,
            mode=task.mode,
            status=status_val,
        )
        run.permission_profile = permission_profile
        if reasons:
            run.approval_reasons_json = json.dumps(reasons)
        s.add(run)
        for p in steps:
            run.steps.append(ExecutionStepModel(
                step_order=p.order,
                agent_id=p.agent_id.value,
                step_type=p.step_type.value,
                prompt=task.prompt,  # replaced by the exact (redacted) prompt when the step starts
                status=StepStatus.PENDING.value,
            ))
        return run

    # -------------------------------------------------------------- lifecycle
    def is_active(self, execution_id: str) -> bool:
        task = self._runs.get(execution_id)
        return task is not None and not task.done()

    async def start(self, execution_id: str) -> None:
        # Reserve synchronously (no await between check and set): a concurrent second
        # start() for the same execution fails here instead of launching a duplicate run.
        if execution_id in self._starting or self.is_active(execution_id):
            raise LifecycleError("execution is already starting or running")
        self._starting.add(execution_id)
        try:
            await self._start_reserved(execution_id)
        finally:
            self._starting.discard(execution_id)

    async def _start_reserved(self, execution_id: str) -> None:
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            if run is None:
                raise KeyError(execution_id)
            if run.status == ExecutionStatus.WAITING_FOR_APPROVAL.value:
                raise LifecycleError("execution is waiting for approval")
            if run.status != ExecutionStatus.PENDING.value:
                raise LifecycleError(f"execution is {run.status}; only pending executions can start")
            active = sum(1 for e in self._runs if self.is_active(e))
            if active >= self.settings.max_active_executions:
                raise CapacityError(f"{active} executions are already queued or running "
                                    f"(limit {self.settings.max_active_executions}); try again later")

            is_queued = self._slots.locked()
            status_val = ExecutionStatus.QUEUED.value if is_queued else ExecutionStatus.RUNNING.value
            # Compare-and-set in the database too (another backend process, or a stale row).
            res = await s.execute(update(ExecutionRunModel).where(
                ExecutionRunModel.id == execution_id,
                ExecutionRunModel.status == ExecutionStatus.PENDING.value,
            ).values(status=status_val, started_at=utc_now()))
            if res.rowcount != 1:
                await s.rollback()
                raise LifecycleError("execution changed state; not started")
            task = await s.get(TaskModel, run.task_id)
            if task is not None:
                task.status = status_val
            await s.commit()
        gate = asyncio.Event()
        gate.set()
        self._gates[execution_id] = gate
        self._publish_status(execution_id, ExecutionStatus.QUEUED)
        if not is_queued:
            self._publish_status(execution_id, ExecutionStatus.RUNNING)
        self._runs[execution_id] = asyncio.create_task(self._run(execution_id), name=f"run-{execution_id}")

    async def decide(self, approval_id: str, decision: ApprovalStatus, actor: str,
                     note: str | None = None, auto_start: bool = True) -> ApprovalModel:
        """The single decision path for every approval request (execution-linked or standalone)."""
        async with self.db.session() as s:
            row = await s.get(ApprovalModel, approval_id)
            if row is None:
                raise KeyError(approval_id)
            execution_id = row.execution_id
        if execution_id is None or row.operation_type != "execution":
            return await self.approvals.decide_standalone(approval_id, decision, actor, note)
        if decision == ApprovalStatus.APPROVED:
            await self.approve(execution_id, note, actor=actor, approval_id=approval_id)
            if auto_start:
                await self.start(execution_id)
        else:
            await self.reject(execution_id, note, actor=actor, approval_id=approval_id)
        return await self.approvals.get(approval_id)  # type: ignore[return-value]

    async def _decide_execution(self, execution_id: str, decision: ApprovalStatus, actor: str,
                                note: str | None, approval_id: str | None) -> str:
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            if run is None:
                raise KeyError(execution_id)
            if run.status != ExecutionStatus.WAITING_FOR_APPROVAL.value:
                raise LifecycleError(f"execution is {run.status}; not waiting for approval")
            row = (await s.get(ApprovalModel, approval_id)) if approval_id else await self.approvals.pending_for_execution(s, execution_id)
            if row is None or row.execution_id != execution_id:
                raise LifecycleError("no pending approval request for this execution")
            self.approvals.apply_decision(row, decision, actor, note)
            new = ExecutionStatus.PENDING if decision == ApprovalStatus.APPROVED else ExecutionStatus.CANCELLED
            # Compare-and-set: two concurrent decisions cannot both win.
            res = await s.execute(update(ExecutionRunModel).where(
                ExecutionRunModel.id == execution_id,
                ExecutionRunModel.status == ExecutionStatus.WAITING_FOR_APPROVAL.value,
            ).values(status=new.value, sensitive_approved=decision == ApprovalStatus.APPROVED,
                     approval_note=(note or None),
                     error_message=None if new == ExecutionStatus.PENDING else f"rejected by operator: {note or 'rejected'}",
                     completed_at=None if new == ExecutionStatus.PENDING else utc_now()))
            if res.rowcount != 1:
                await s.rollback()
                raise LifecycleError("execution changed state; decision not applied")
            if new == ExecutionStatus.CANCELLED:
                for step in (await s.scalars(select(ExecutionStepModel).where(
                        ExecutionStepModel.execution_id == execution_id,
                        ExecutionStepModel.status == StepStatus.PENDING.value))).all():
                    step.status = StepStatus.CANCELLED.value
                    step.completed_at = utc_now()
            task = await s.get(TaskModel, run.task_id)
            if task is not None:
                task.status = new.value
            word = "Approved" if new == ExecutionStatus.PENDING else "Rejected"
            s.add(self.new_message(task_id=run.task_id, execution_id=execution_id, step_id=None, sender="user",
                                   recipient="meridian", message_type="decision",
                                   content=f"{word} by {actor}: {note or ('ok' if word == 'Approved' else 'rejected')}"))
            await s.commit()
        if new == ExecutionStatus.CANCELLED:
            self._publish_status(execution_id, ExecutionStatus.CANCELLED, f"rejected by operator: {note or 'rejected'}")
        return execution_id

    async def approve(self, execution_id: str, note: str | None = None, *, actor: str = "user",
                      approval_id: str | None = None) -> None:
        await self.expire_approvals()
        await self._decide_execution(execution_id, ApprovalStatus.APPROVED, actor, note, approval_id)

    async def reject(self, execution_id: str, note: str | None = None, *, actor: str = "user",
                     approval_id: str | None = None) -> None:
        await self.expire_approvals()
        await self._decide_execution(execution_id, ApprovalStatus.REJECTED, actor, note, approval_id)

    async def expire_approvals(self) -> int:
        """Expired requests cancel their waiting execution; it is never started."""
        expired = await self.approvals.expire_stale()
        for row in expired:
            if not row.execution_id:
                continue
            async with self.db.session() as s:
                run = await s.get(ExecutionRunModel, row.execution_id)
                if run is None or run.status != ExecutionStatus.WAITING_FOR_APPROVAL.value:
                    continue
                await self._finish(s, run, ExecutionStatus.CANCELLED, "approval request expired")
                s.add(self.new_message(task_id=run.task_id, execution_id=run.id, step_id=None, sender="meridian",
                                       recipient="user", message_type="decision",
                                       content="Approval request expired; the execution was cancelled without running."))
                await s.commit()
            self._publish_status(row.execution_id, ExecutionStatus.CANCELLED, "approval request expired")
        return len(expired)

    async def follow_up(
        self,
        execution_id: str,
        agent_id: AgentId,
        instruction: str,
        permission_profile: PermissionProfile = PermissionProfile.READ_ONLY,
        require_approval: bool = False,
    ) -> tuple[str, str]:
        if self.settings.is_paused(agent_id):
            raise PlanError(f"agent '{agent_id.value}' is paused ({self.settings.paused_reason})")
        async with self.db.session() as s:
            old_run = await s.get(ExecutionRunModel, execution_id)
            if old_run is None:
                raise KeyError(execution_id)
            if not ExecutionStatus(old_run.status).is_terminal:
                raise LifecycleError("cannot follow up on an in-progress execution")
            old_task = await s.get(TaskModel, old_run.task_id)

            agent_ran = (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == execution_id,
                ExecutionStepModel.agent_id == agent_id.value,
            ))).first()
            if agent_ran is None:
                raise LifecycleError(f"agent '{agent_id.value}' was not part of execution {execution_id}")

            last_step = (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == execution_id,
                ExecutionStepModel.agent_id == agent_id.value,
                ExecutionStepModel.session_id.is_not(None),
            ).order_by(ExecutionStepModel.step_order.desc()))).first()

            resume_session_id = last_step.session_id if last_step else None

            metadata = dict(old_task.metadata_dict)
            if resume_session_id:
                metadata.setdefault("_meridian", {})["resume_session_id"] = resume_session_id

            title = f"Follow-up: {old_task.title}"
            parent_meta = old_task.metadata_dict.get(META, {})
            forced = bool(require_approval or parent_meta.get("require_approval")
                          or old_task.metadata_dict.get("require_approval"))
            reasons = approval_reasons(title, instruction, permission_profile, forced)
            metadata.setdefault(META, {}).update({"require_approval": forced,
                                                  "permission_profile": permission_profile.value})
            task = TaskModel(
                title=title,
                prompt=instruction,
                mode=ExecutionMode.SINGLE.value,
                primary_agent=agent_id.value,
                status=(ExecutionStatus.WAITING_FOR_APPROVAL if reasons else ExecutionStatus.PENDING).value,
            )
            task.metadata_dict = metadata
            s.add(task)
            await s.flush()

            steps = [PlannedStep(1, agent_id, StepType.EXECUTE)]
            run = self._new_run(s, task, steps, reasons=reasons, permission_profile=permission_profile.value)
            run.parent_execution_id = execution_id
            await s.flush()
            self._gate(s, task, run, reasons)
            await s.commit()
            new_task_id, new_run_id = task.id, run.id

        if not reasons:
            await self.start(new_run_id)
        return new_task_id, new_run_id

    async def pause(self, execution_id: str) -> None:
        await self._set_status(execution_id, {ExecutionStatus.RUNNING, ExecutionStatus.QUEUED,
                                              ExecutionStatus.REVIEWING}, ExecutionStatus.PAUSED)
        if execution_id in self._gates:
            self._gates[execution_id].clear()

    async def resume(self, execution_id: str) -> None:
        await self._set_status(execution_id, {ExecutionStatus.PAUSED}, ExecutionStatus.RUNNING)
        if execution_id in self._gates:
            self._gates[execution_id].set()

    async def cancel(self, execution_id: str, wait_sec: float = 15.0) -> None:
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            if run is None:
                raise KeyError(execution_id)
            if ExecutionStatus(run.status).is_terminal:
                raise LifecycleError(f"execution already {run.status}")
            pending_only = not self.is_active(execution_id)
            if pending_only:
                await self._finish(s, run, ExecutionStatus.CANCELLED, None)
                await s.commit()
        if pending_only:
            self._publish_status(execution_id, ExecutionStatus.CANCELLED)
            return
        self._cancelled.add(execution_id)
        if execution_id in self._gates:
            self._gates[execution_id].set()  # a paused run must wake up to finish
        task = self._runs.get(execution_id)
        if task and not task.done():
            # If still queued waiting for a concurrency slot, cancel immediately
            async with self.db.session() as s:
                run_cur = await s.get(ExecutionRunModel, execution_id)
                if run_cur and run_cur.status == ExecutionStatus.QUEUED.value:
                    task.cancel()
        # A step may register (or spawn) its process after this call started, so
        # keep cancelling live keys until the run has actually finished.
        deadline = asyncio.get_running_loop().time() + wait_sec
        while True:
            for agent_id, key in list(self._live_keys.get(execution_id, ())):
                await self.registry.get(agent_id).cancel(key)
            for key in [k for k in self._verify_runner.active_keys() if k.startswith(f"{execution_id}:verify:")]:
                await self._verify_runner.cancel(key)
            if task is None or task.done():
                break
            if asyncio.get_running_loop().time() >= deadline:
                logger.warning("execution %s did not stop within %.0fs", execution_id, wait_sec)
                break
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=0.2)
            except asyncio.TimeoutError:
                continue

    async def retry(self, execution_id: str) -> str:
        async with self.db.session() as s:
            old = await s.get(ExecutionRunModel, execution_id)
            if old is None:
                raise KeyError(execution_id)
            if old.status not in (
                ExecutionStatus.FAILED.value,
                ExecutionStatus.CANCELLED.value,
                ExecutionStatus.INTERRUPTED.value,
            ):
                raise LifecycleError(f"only failed, cancelled or interrupted executions can be retried (is {old.status})")
            task = await s.get(TaskModel, old.task_id)

            prof = PermissionProfile(old.permission_profile or "read_only")
            meta = task.metadata_dict.get(META, {})
            reasons = approval_reasons(task.title, task.prompt, prof,
                                       bool(meta.get("require_approval") or task.metadata_dict.get("require_approval")))
            for agent in [task.primary_agent, task.reviewer_agent, *task.target_agents]:
                if agent:
                    self._check_not_paused(AgentId(agent))
            old_steps = (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == execution_id))).all()
            steps = plan(
                ExecutionMode(task.mode),
                AgentId(task.primary_agent) if task.primary_agent else None,
                AgentId(task.reviewer_agent) if task.reviewer_agent else None,
                [AgentId(a) for a in task.target_agents],
                active_agents=self.active_agents(),
                revise_after_review=any(r.step_type == StepType.REVISE.value for r in old_steps),
                review_rounds=int(meta.get("review_rounds") or 1),
            )
            run = self._new_run(
                s,
                task,
                steps,
                reasons=reasons,
                permission_profile=old.permission_profile,
            )
            initial_status = (
                ExecutionStatus.WAITING_FOR_APPROVAL if reasons else ExecutionStatus.PENDING
            )
            task.status = initial_status.value
            run.parent_execution_id = execution_id
            await s.flush()
            self._gate(s, task, run, reasons)
            await s.commit()
            new_id = run.id

        if not reasons:
            await self.start(new_id)
        return new_id

    async def shutdown(self) -> None:
        for execution_id in [e for e in self._runs if self.is_active(e)]:
            try:
                await self.cancel(execution_id, wait_sec=5)
            except (LifecycleError, KeyError):
                pass

    async def last_session(self, agent_id: AgentId) -> str | None:
        """Native CLI session id of the agent's most recent completed step, if any."""
        async with self.db.session() as s:
            return await s.scalar(select(ExecutionStepModel.session_id).where(
                ExecutionStepModel.agent_id == agent_id.value,
                ExecutionStepModel.status == StepStatus.COMPLETED.value,
                ExecutionStepModel.session_id.is_not(None),
            ).order_by(ExecutionStepModel.completed_at.desc()).limit(1))

    def active_agents(self) -> list[AgentId]:
        return [a for a in (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY) if not self.settings.is_paused(a)]

    def _check_not_paused(self, agent: AgentId) -> None:
        if self.settings.is_paused(agent):
            raise PlanError(f"agent '{agent.value}' is paused ({self.settings.paused_reason})")

    async def _set_status(self, execution_id: str, allowed: set[ExecutionStatus], new: ExecutionStatus,
                          require_active: bool = True) -> None:
        """Compare-and-set: the UPDATE only applies while the status is still in ``allowed``."""
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            if run is None:
                raise KeyError(execution_id)
            if require_active and not self.is_active(execution_id):
                raise LifecycleError(f"cannot change {run.status} execution to {new.value}")
            res = await s.execute(update(ExecutionRunModel).where(
                ExecutionRunModel.id == execution_id,
                ExecutionRunModel.status.in_([a.value for a in allowed]),
            ).values(status=new.value))
            if res.rowcount != 1:
                await s.rollback()
                current = (await s.get(ExecutionRunModel, execution_id, populate_existing=True)).status
                raise LifecycleError(f"cannot change {current} execution to {new.value}")
            task = await s.get(TaskModel, run.task_id)
            if task is not None:
                task.status = new.value
            await s.commit()
        self._publish_status(execution_id, new)

    async def _try_status(self, execution_id: str, allowed: set[ExecutionStatus], new: ExecutionStatus) -> bool:
        try:
            await self._set_status(execution_id, allowed, new, require_active=False)
            return True
        except LifecycleError:
            return False

    # -------------------------------------------------------------- execution
    async def _run(self, execution_id: str) -> None:
        try:
            async with self._slots:
                if execution_id in self._cancelled:
                    async with self.db.session() as s:
                        run = await s.get(ExecutionRunModel, execution_id)
                        if run and not ExecutionStatus(run.status).is_terminal:
                            await self._finish(s, run, ExecutionStatus.CANCELLED, "cancelled by user")
                            await s.commit()
                    self._publish_status(execution_id, ExecutionStatus.CANCELLED)
                    return

                # If queued, transition to running. If already paused by user, preserve PAUSED!
                async with self.db.session() as s:
                    run_cur = await s.get(ExecutionRunModel, execution_id)
                    needs_start = run_cur is not None and run_cur.status == ExecutionStatus.QUEUED.value

                if needs_start:
                    await self._set_status(execution_id, {ExecutionStatus.QUEUED}, ExecutionStatus.RUNNING)
                await self._run_graph(execution_id)
        except asyncio.CancelledError:
            async with self.db.session() as s:
                run = await s.get(ExecutionRunModel, execution_id)
                if run and not ExecutionStatus(run.status).is_terminal:
                    await self._finish(s, run, ExecutionStatus.CANCELLED, "cancelled by user")
                    await s.commit()
            self._publish_status(execution_id, ExecutionStatus.CANCELLED)
        except Exception as exc:  # noqa: BLE001 - must always finalize
            logger.exception("execution %s crashed", execution_id)
            async with self.db.session() as s:
                run = await s.get(ExecutionRunModel, execution_id)
                if run is not None and not ExecutionStatus(run.status).is_terminal:
                    await self._finish(s, run, ExecutionStatus.FAILED, self.redactor.redact(f"internal error: {exc}"))
                    await s.commit()
            self._publish_status(execution_id, ExecutionStatus.FAILED)
        finally:
            self._gates.pop(execution_id, None)
            self._cancelled.discard(execution_id)
            self._live_keys.pop(execution_id, None)
            self._seq.pop(execution_id, None)
            for k in [k for k in list(self._reviews) if k[0] == execution_id]:
                self._reviews.pop(k, None)
            for k in [k for k in list(self._finding_refs) if k[0] == execution_id]:
                self._finding_refs.pop(k, None)
            self._changed.pop(execution_id, None)

    async def _run_graph(self, execution_id: str) -> None:
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            task = await s.get(TaskModel, run.task_id)
            rows = (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == execution_id).order_by(ExecutionStepModel.step_order))).all()
            self._seq[execution_id] = int(await s.scalar(
                select(func.coalesce(func.max(ExecutionLogModel.seq), 0)).where(ExecutionLogModel.execution_id == execution_id)))
            has_revise = any(r.step_type == StepType.REVISE.value for r in rows)
            active = [a for a in (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY) if not self.settings.is_paused(a)]
            planned = plan(
                ExecutionMode(task.mode),
                AgentId(task.primary_agent) if task.primary_agent else None,
                AgentId(task.reviewer_agent) if task.reviewer_agent else None,
                [AgentId(a) for a in task.target_agents],
                active_agents=active,
                revise_after_review=has_revise,
                review_rounds=int(task.metadata_dict.get(META, {}).get("review_rounds") or 1),
            )
            title, prompt = task.title, task.prompt
            run_meta = dict(task.metadata_dict.get(META, {}))
            run_profile = PermissionProfile(run.permission_profile or "read_only")
        deps = {p.order: p.depends_on for p in planned}
        steps = [_Step(r.id, r.step_order, AgentId(r.agent_id), StepType(r.step_type), deps.get(r.step_order, [])) for r in rows]
        status: dict[int, StepStatus] = {st.order: StepStatus.PENDING for st in steps}
        outputs: dict[int, tuple[AgentId, str]] = {}
        await self._log(execution_id, None, LogSource.SCHEDULER, LogLevel.INFO,
                        f"execution started: {len(steps)} step(s), mode {task.mode}")

        by_order = {st.order: st for st in steps}
        satisfied: set[int] = set()  # skipped because an approval made them unnecessary (not a failure)
        self._changed[execution_id] = {}

        def descends(step: _Step, ancestor: int) -> bool:
            todo, seen = list(step.depends_on), set()
            while todo:
                d = todo.pop()
                if d == ancestor:
                    return True
                if d not in seen and d in by_order:
                    seen.add(d)
                    todo.extend(by_order[d].depends_on)
            return False

        remaining = list(steps)
        while remaining:
            gate = self._gates.get(execution_id)
            if gate is not None and not gate.is_set():
                await self._log(execution_id, None, LogSource.SCHEDULER, LogLevel.INFO, "paused; waiting before next step")
                await gate.wait()
            if execution_id in self._cancelled:
                break
            blocked = [st for st in remaining if any(status[d] not in (StepStatus.PENDING, StepStatus.COMPLETED, StepStatus.RUNNING) for d in st.depends_on)]
            for st in blocked:
                status[st.order] = StepStatus.SKIPPED
                await self._update_step(execution_id, st, status=StepStatus.SKIPPED, error="dependency did not complete")
                remaining.remove(st)
            ready = [st for st in remaining if all(status[d] == StepStatus.COMPLETED for d in st.depends_on)]
            if not ready:
                break
            target_agents = [AgentId(a) for a in task.target_agents] if task.target_agents else [AgentId.CLAUDE, AgentId.GEMINI]
            results = await asyncio.gather(*(self._run_step(task.id, execution_id, title, prompt, st, outputs, target_agents=target_agents) for st in ready))
            for st, result_status in zip(ready, results):
                status[st.order] = result_status
                remaining.remove(st)
                if st.step_type != StepType.REVIEW or result_status != StepStatus.COMPLETED:
                    continue
                decision, findings = self._reviews.get((execution_id, st.order), (None, []))
                is_verify = any(by_order[d].step_type == StepType.REVISE for d in st.depends_on if d in by_order)
                serious = [f for f in findings if SEVERITY_RANK.get(f.severity, 0) >= SEVERITY_RANK["medium"]]
                if decision is not None and decision.value == "approved" and (is_verify or not serious):
                    for later in [r for r in remaining if r.step_type in (StepType.REVISE, StepType.REVIEW)
                                  and descends(r, st.order)]:
                        status[later.order] = StepStatus.SKIPPED
                        satisfied.add(later.order)
                        remaining.remove(later)
                        await self._update_step(execution_id, later, status=StepStatus.SKIPPED,
                                                error="not needed: the review approved the work")

        cancelled = execution_id in self._cancelled
        for st in remaining:
            status[st.order] = StepStatus.CANCELLED if cancelled else StepStatus.SKIPPED
            await self._update_step(execution_id, st, status=status[st.order],
                                    error="cancelled" if cancelled else "not run")
        if cancelled or StepStatus.CANCELLED in status.values():
            final, error = ExecutionStatus.CANCELLED, "cancelled by user"
        elif any(v in (StepStatus.FAILED, StepStatus.SKIPPED) for o, v in status.items() if o not in satisfied):
            final, error = ExecutionStatus.FAILED, "one or more steps failed"
        else:
            final, error = ExecutionStatus.COMPLETED, None
        if final == ExecutionStatus.COMPLETED:
            await self._escalate_unresolved_review(task.id, execution_id, steps, status)
        if (final == ExecutionStatus.COMPLETED and run_meta.get("verify_tests")
                and run_profile == PermissionProfile.WORKSPACE_EDIT and execution_id not in self._cancelled):
            failed_checks = await self._verify(task.id, execution_id)
            if execution_id in self._cancelled:
                final, error = ExecutionStatus.CANCELLED, "cancelled by user"
            elif failed_checks:
                final, error = ExecutionStatus.FAILED, f"verification failed: {', '.join(failed_checks)}"
        self._changed.pop(execution_id, None)
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            await self._finish(s, run, final, error)
            await s.commit()
        await self._log(execution_id, None, LogSource.SCHEDULER, LogLevel.INFO, f"execution {final.value}")
        self._publish_status(execution_id, final, error)

    async def _run_step(self, task_id: str, execution_id: str, title: str, task_prompt: str, st: _Step,
                        outputs: dict[int, tuple[AgentId, str]],
                        target_agents: list[AgentId] | None = None) -> StepStatus:
        adapter = self.registry.get(st.agent_id)
        async with self._agent_locks[st.agent_id]:
            if execution_id in self._cancelled:
                await self._update_step(execution_id, st, status=StepStatus.CANCELLED, error="cancelled")
                return StepStatus.CANCELLED
            prior = [outputs[d] for d in st.depends_on if d in outputs]
            notes = await self._context_notes(execution_id)
            agent_msgs = await self._agent_messages(execution_id, st.agent_id)
            ctx = await self._prompt_context(task_id, execution_id, st, f"{title}\n{task_prompt}")
            stats = PromptStats()
            prompt = build_step_prompt(agent_id=st.agent_id, step_type=st.step_type, task_title=title,
                                       task_prompt=task_prompt, prior=prior, context_notes=notes,
                                       target_agents=target_agents, messages=agent_msgs, memory=ctx["memory"],
                                       files=ctx["files"], findings=ctx["findings"], verification=ctx["verification"],
                                       permission_profile=ctx["profile"], session_resumed=ctx["resumed"], stats=stats)
            await self._log(execution_id, st.id, LogSource.SCHEDULER, LogLevel.INFO,
                            f"context: ~{stats.est_tokens} tokens ({stats.chars} chars); sections "
                            + ", ".join(f"{k}={v}" for k, v in stats.sections.items())
                            + (f"; {stats.dropped_duplicates} duplicate(s) dropped" if stats.dropped_duplicates else ""))
            await self._update_step(execution_id, st, status=StepStatus.RUNNING, prompt=adapter.redactor.redact(prompt), started=True)
            if st.step_type == StepType.REVIEW:
                await self._try_status(execution_id, {ExecutionStatus.RUNNING}, ExecutionStatus.REVIEWING)
            await self._log(execution_id, st.id, LogSource.SCHEDULER, LogLevel.INFO,
                            f"step {st.order} ({st.step_type.value}) started on {st.agent_id.value}")
            await self._emit_message(
                task_id=task_id,
                execution_id=execution_id,
                step_id=st.id,
                sender="meridian",
                recipient=st.agent_id.value,
                message_type="task_assignment",
                content=f"Step {st.order}: {st.step_type.value}",
            )
            key = f"{execution_id}:{st.id}"
            self._live_keys.setdefault(execution_id, set()).add((st.agent_id, key))
            if execution_id in self._cancelled:  # cancelled while this step was being prepared
                self._live_keys[execution_id].discard((st.agent_id, key))
                await self._update_step(execution_id, st, status=StepStatus.CANCELLED, error="cancelled")
                return StepStatus.CANCELLED

            if self.process_manager is not None:
                self.process_manager.on_agent_start(
                    st.agent_id,
                    execution_key=key,
                    task_id=execution_id,
                    task_title=title,
                    mode=st.step_type.value,
                )

            spawn_pid: list[int | None] = [None]

            def on_spawn(pid: int) -> None:
                spawn_pid[0] = pid
                asyncio.create_task(self._update_step(execution_id, st, status=StepStatus.RUNNING, pid=pid))
                if self.process_manager is not None:
                    self.process_manager.on_agent_spawn(st.agent_id, pid)

            async def on_event(event: AgentEvent) -> None:
                if event.kind not in LOGGED_KINDS or not event.text:
                    return
                source = LogSource.STDERR if event.kind == "stderr" else LogSource.STDOUT
                level = LogLevel.ERROR if event.kind == "error" else LogLevel.INFO
                await self._log(execution_id, st.id, source, level, event.text, agent=st.agent_id)
                if self.process_manager is not None:
                    self.process_manager.append_log(st.agent_id, source.value, event.text)
                    if event.kind == "tool":
                        self.process_manager.on_agent_activity(st.agent_id, f"Tool: {event.text}")
                    elif event.kind == "thinking":
                        self.process_manager.on_agent_activity(st.agent_id, "Thinking...")

            from meridian.adapters.base import RunOptions

            async with self.db.session() as s:
                run_m = await s.get(ExecutionRunModel, execution_id)
                task_m = await s.get(TaskModel, task_id)
                resume_sess = task_m.metadata_dict.get("_meridian", {}).get("resume_session_id") if task_m else None
                prof = PermissionProfile(run_m.permission_profile) if run_m and run_m.permission_profile else PermissionProfile.READ_ONLY
                is_appr = bool(run_m.sensitive_approved) if run_m else False
                opts = RunOptions(
                    permission_profile=prof,
                    sensitive_approved=is_appr,
                    resume_session_id=resume_sess,
                )

            guard_root = None
            before = None
            if prof == PermissionProfile.WORKSPACE_EDIT and st.agent_id in DEFINITIONS_BY_ID:
                guard_root = worktree_for(DEFINITIONS_BY_ID[st.agent_id], self.settings)
                before = await workspace_guard.snapshot(guard_root)

            try:
                result = await adapter.execute(
                    prompt,
                    execution_key=key,
                    options=opts,
                    session_id=resume_sess,
                    stream_callback=on_event,
                    on_spawn=on_spawn,
                    timeout_sec=self.settings.default_step_timeout_sec,
                )
            finally:
                self._live_keys.get(execution_id, set()).discard((st.agent_id, key))
                if self.process_manager is not None:
                    res_success = result.success if "result" in locals() else False
                    res_error = result.error_message if "result" in locals() else None
                    self.process_manager.on_agent_finish(
                        st.agent_id, success=res_success, session_id=result.session_id if "result" in locals() else None, error_message=res_error
                    )
            if before is not None and guard_root is not None:
                await self._record_workspace_delta(task_id, execution_id, st, guard_root, before)

        if st.step_type == StepType.REVIEW:
            await self._try_status(execution_id, {ExecutionStatus.REVIEWING}, ExecutionStatus.RUNNING)
        if result.cancelled or execution_id in self._cancelled:
            step_status = StepStatus.CANCELLED
        else:
            step_status = StepStatus.COMPLETED if result.success else StepStatus.FAILED
        await self._update_step(
            execution_id,
            st,
            status=step_status,
            output=result.output,
            exit_code=result.exit_code,
            error=result.error_message,
            duration_ms=result.duration_ms,
            pid=spawn_pid[0],
            session_id=result.session_id,
        )
        await self._record_usage(execution_id, st, result)
        if step_status == StepStatus.COMPLETED:
            outputs[st.order] = (st.agent_id, result.output)
            if st.step_type == StepType.PLAN:
                await self._emit_message(
                    task_id=task_id,
                    execution_id=execution_id,
                    step_id=st.id,
                    sender=st.agent_id.value,
                    recipient="all",
                    message_type="plan",
                    content=result.output,
                )
            elif st.step_type in (StepType.EXECUTE, StepType.REVISE):
                await self._emit_message(
                    task_id=task_id,
                    execution_id=execution_id,
                    step_id=st.id,
                    sender=st.agent_id.value,
                    recipient="all",
                    message_type="response",
                    content=result.output,
                )
                tests = parse_test_results(result.output)
                if tests:
                    await self._emit_message(
                        task_id=task_id,
                        execution_id=execution_id,
                        step_id=st.id,
                        sender=st.agent_id.value,
                        recipient="user",
                        message_type="test_result",
                        content=tests,
                    )
            elif st.step_type == StepType.SYNTHESIZE:
                await self._emit_message(
                    task_id=task_id,
                    execution_id=execution_id,
                    step_id=st.id,
                    sender=st.agent_id.value,
                    recipient="all",
                    message_type="decision",
                    content=result.output,
                )
            elif st.step_type == StepType.REVIEW:
                await self._record_review(task_id, execution_id, st, outputs, result.output)
            if st.step_type in (StepType.REVISE, StepType.REVIEW):
                await self._apply_resolutions(execution_id, st, result.output)
            if st.step_type == StepType.PLAN:
                owners = [ln.strip() for ln in result.output.splitlines() if ln.strip().upper().startswith("OWNER ")]
                if owners:
                    await self._remember(task_id, execution_id, "worktree_ownership", f"File ownership: {title}",
                                         "\n".join(owners[:40]), [])
            if st.step_type == StepType.SYNTHESIZE:
                m = re.search(r"^##\s*Recommended decision\s*$(.*?)(?=^##\s|\Z)", result.output,
                              re.IGNORECASE | re.MULTILINE | re.DOTALL)
                if m and m.group(1).strip():
                    await self._remember(task_id, execution_id, "decision", f"Decision: {title}",
                                         m.group(1).strip()[:3000], [])
        level = LogLevel.INFO if step_status == StepStatus.COMPLETED else LogLevel.ERROR
        await self._log(execution_id, st.id, LogSource.SCHEDULER, level,
                        f"step {st.order} {step_status.value}" + (f": {result.error_message}" if result.error_message else ""))
        return step_status

    # ------------------------------------------------------------ persistence
    async def _update_step(self, execution_id: str, st: _Step, *, status: StepStatus, prompt: str | None = None,
                           output: str | None = None, exit_code: int | None = None, error: str | None = None,
                           duration_ms: int | None = None, started: bool = False,
                           pid: int | None = None, session_id: str | None = None) -> None:
        async with self.db.session() as s:
            row = await s.get(ExecutionStepModel, st.id)
            row.status = status.value
            if prompt is not None:
                row.prompt = prompt
            if started:
                row.started_at = utc_now()
            if pid is not None:
                row.pid = pid
            if session_id is not None:
                row.session_id = session_id
            if output is not None:
                row.output_text = output
            if exit_code is not None:
                row.exit_code = exit_code
            if error is not None:
                row.error_message = error
            if duration_ms is not None:
                row.duration_ms = duration_ms
            if status not in (StepStatus.PENDING, StepStatus.RUNNING):
                row.completed_at = utc_now()
            await s.commit()
        self.bus.publish(execution_id, StreamEventType.STEP_UPDATE, {
            "step_id": st.id, "step_order": st.order, "step_index": st.order,
            "agent_id": st.agent_id.value, "step_type": st.step_type.value, "status": status.value,
            "duration_ms": duration_ms, "error_message": error,
        })

    async def _record_usage(self, execution_id: str, st: _Step, result) -> None:
        usage = result.usage
        is_sub = usage.cost_basis == CostBasis.SUBSCRIPTION
        estimated_cost = 0.0 if is_sub else (usage.cost_usd if usage.cost_basis == CostBasis.ESTIMATED else 0.0)
        reported_cost = usage.reported_cost_usd if is_sub else None
        async with self.db.session() as s:
            s.add(UsageRecordModel(
                execution_id=execution_id, step_id=st.id, agent_id=st.agent_id.value,
                model=result.model, provider=self.registry.get(st.agent_id).provider,
                input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens, cache_write_tokens=usage.cache_write_tokens,
                estimated_cost_usd=estimated_cost,
                reported_cost_usd=reported_cost,
                cost_basis=usage.cost_basis.value,
                duration_ms=result.duration_ms,
            ))
            await s.commit()

    async def _record_review(self, task_id: str, execution_id: str, st: _Step, outputs, review_output: str) -> None:
        author = next((outputs[d][0] for d in st.depends_on if d in outputs), None)
        if author is None or author == st.agent_id:
            await self._log(execution_id, st.id, LogSource.REVIEW, LogLevel.ERROR,
                            "review not recorded: author missing or same as reviewer")
            return
        decision, findings = parse_review(review_output)
        self._reviews[(execution_id, st.order)] = (decision, findings)
        async with self.db.session() as s:
            author_step = (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == execution_id,
                ExecutionStepModel.step_order == st.depends_on[0]))).first()
            review = ReviewModel(
                execution_id=execution_id, step_id=author_step.id if author_step else None,
                author_agent=author.value, reviewer_agent=st.agent_id.value, decision=decision.value,
                summary=review_output[:2000],
            )
            review.findings = [f.model_dump() for f in findings]
            s.add(review)
            await s.commit()

        await self._emit_message(
            task_id=task_id,
            execution_id=execution_id,
            step_id=st.id,
            sender=st.agent_id.value,
            recipient=author.value,
            message_type="review",
            content=review_output,
        )
        for finding in findings:
            await self._emit_message(
                task_id=task_id,
                execution_id=execution_id,
                step_id=st.id,
                sender=st.agent_id.value,
                recipient=author.value,
                message_type="finding",
                content=finding.message,
                related_files=[finding.file] if finding.file else [],
            )

        await self._log(execution_id, st.id, LogSource.REVIEW, LogLevel.INFO,
                        f"review by {st.agent_id.value} of {author.value}: {decision.value} ({len(findings)} finding(s))")
        serious = [f for f in findings if SEVERITY_RANK.get(f.severity, 0) >= SEVERITY_RANK["medium"]]
        if serious:
            await self._remember(task_id, execution_id, "review_finding",
                                 f"Review findings ({st.agent_id.value} on {author.value})",
                                 "\n".join(f"- [{f.severity.upper()}] {f.message}" for f in serious[:15]),
                                 [f.file for f in serious if f.file])

    async def _prompt_context(self, task_id: str, execution_id: str, st: _Step, text: str) -> dict:
        """Task-specific context for one step: memory, relevant files, open findings, profile, session."""
        async with self.db.session() as s:
            task = await s.get(TaskModel, task_id)
            run = await s.get(ExecutionRunModel, execution_id)
            meta = task.metadata_dict.get(META, {}) if task else {}
            files = list(meta.get("relevant_files") or [])
            msg_files = (await s.scalars(select(AgentMessageModel.related_files_json).where(
                AgentMessageModel.execution_id == execution_id,
                AgentMessageModel.recipient.in_([st.agent_id.value, "all"])))).all()
            for raw in msg_files:
                try:
                    files += [f for f in json.loads(raw or "[]") if isinstance(f, str)]
                except ValueError:
                    pass
            findings: list[dict] = []
            refs: list[tuple[str, int]] = []
            verification = False
            if st.step_type in (StepType.REVISE, StepType.REVIEW):
                reviews = (await s.scalars(select(ReviewModel).where(ReviewModel.execution_id == execution_id)
                                           .order_by(ReviewModel.created_at))).all()
                mine = st.step_type == StepType.REVISE or any(r.reviewer_agent == st.agent_id.value for r in reviews)
                if reviews and mine:
                    for review in reviews:
                        for idx, f in enumerate(review.findings):
                            if f.get("resolution", "open") in ("open", "accepted", "fixed", "unresolved"):
                                findings.append(f)
                                refs.append((review.id, idx))
                    verification = st.step_type == StepType.REVIEW and bool(findings)
            self._finding_refs[(execution_id, st.order)] = refs
            try:
                mem = await project_memory.for_prompt(s, self.settings, text, files)
            except Exception:  # noqa: BLE001 - memory is advisory; never block a step on it
                logger.warning("memory retrieval failed", exc_info=True)
                mem = []
        return {"memory": mem, "files": files, "findings": findings, "verification": verification,
                "profile": PermissionProfile(run.permission_profile) if run and run.permission_profile else None,
                "resumed": bool(meta.get("resume_session_id"))}

    async def _apply_resolutions(self, execution_id: str, st: _Step, output: str) -> None:
        """Author (REVISE) / reviewer (verifying REVIEW) resolutions -> the reviewed findings."""
        resolutions = parse_resolutions(output)
        refs = self._finding_refs.get((execution_id, st.order), [])
        if not resolutions or not refs:
            return
        async with self.db.session() as s:
            by_review: dict[str, list] = {}
            for number, (resolution, note) in resolutions.items():
                if not 1 <= number <= len(refs):
                    continue
                review_id, idx = refs[number - 1]
                if review_id not in by_review:
                    row = await s.get(ReviewModel, review_id)
                    if row is None:
                        continue
                    by_review[review_id] = [row, list(row.findings)]
                row, findings = by_review[review_id]
                if idx < len(findings):
                    findings[idx] = {**findings[idx], "resolution": resolution,
                                     "resolution_note": note or findings[idx].get("resolution_note")}
            for row, findings in by_review.values():
                row.findings = findings
            await s.commit()

    async def _escalate_unresolved_review(self, task_id: str, execution_id: str, steps: list[_Step],
                                          status: dict[int, StepStatus]) -> None:
        reviews = [st for st in steps if st.step_type == StepType.REVIEW and status.get(st.order) == StepStatus.COMPLETED]
        if not reviews:
            return
        last = max(reviews, key=lambda st: st.order)
        decision, findings = self._reviews.get((execution_id, last.order), (None, []))
        if decision is None or decision.value == "approved":
            return
        rounds = sum(1 for st in steps if st.step_type == StepType.REVISE and status.get(st.order) == StepStatus.COMPLETED)
        await self._emit_message(
            task_id=task_id, execution_id=execution_id, step_id=last.id, sender="meridian", recipient="user",
            message_type="escalation",
            content=f"The review loop ended after {rounds} revision round(s) with verdict '{decision.value}' and "
                    f"{len(findings)} finding(s) still open. Meridian will not loop further; a human decision is needed.",
            related_files=[f.file for f in findings if f.file])

    async def _remember(self, task_id: str, execution_id: str, kind: str, title: str, content: str,
                        files: list[str]) -> None:
        """A memory *proposal* from a completed step (never a fact)."""
        try:
            root = project_memory.project_root(self.settings)
            commit = await asyncio.to_thread(project_memory.head_commit, root) if root.is_dir() else None
            async with self.db.session() as s:
                project_memory.new_entry(s, self.settings, kind=kind, title=title, content=self.redactor.redact(content),
                                         status="proposal", author="meridian", source_files=files, task_id=task_id,
                                         execution_id=execution_id, git_commit=commit)
                await s.commit()
        except Exception:  # noqa: BLE001 - memory is advisory
            logger.warning("could not record memory proposal", exc_info=True)

    async def _verify(self, task_id: str, execution_id: str) -> list[str]:
        """Runs the checks affected by each agent's changed files; returns the failed check names."""
        changed = self._changed.get(execution_id) or {}
        failed: list[str] = []
        if not changed:
            await self._emit_message(task_id=task_id, execution_id=execution_id, step_id=None, sender="meridian",
                                     recipient="user", message_type="test_result",
                                     content="Verification: no files changed, nothing to run.")
            return failed
        for agent_id, files in changed.items():
            root = worktree_for(DEFINITIONS_BY_ID[agent_id], self.settings)
            checks = verification.select_checks(root, sorted(files))
            if not checks:
                await self._emit_message(task_id=task_id, execution_id=execution_id, step_id=None, sender="meridian",
                                         recipient="user", message_type="test_result",
                                         content=f"Verification ({agent_id.value}): no automated check matches the "
                                                 "changed files; review them manually.", related_files=sorted(files))
                continue
            await self._log(execution_id, None, LogSource.SCHEDULER, LogLevel.INFO,
                            f"verification on {agent_id.value}: {', '.join(c.name for c in checks)}")
            async with self._agent_locks[agent_id]:
                results = await verification.run_checks(checks, runner=self._verify_runner, key_prefix=execution_id,
                                                        timeout_sec=self.settings.default_step_timeout_sec)
            for r in results:
                verdict = "PASSED" if r.passed else ("TIMED OUT" if r.timed_out else "FAILED")
                await self._emit_message(
                    task_id=task_id, execution_id=execution_id, step_id=None, sender="meridian", recipient="user",
                    message_type="test_result",
                    content=f"Verification ({agent_id.value}) {r.name}: {verdict} (exit {r.exit_code}, {r.duration_ms} ms)\n"
                            f"$ {r.command}\n" + "\n".join(r.summary) + (f"\n{r.error}" if r.error else ""))
                if not r.passed:
                    failed.append(f"{agent_id.value}:{r.name}")
        return failed

    async def _record_workspace_delta(self, task_id: str, execution_id: str, st: _Step, root: Path,
                                      before: workspace_guard.Snapshot) -> None:
        after = await workspace_guard.snapshot(root)
        delta = workspace_guard.compare(before, after)
        if not delta.any:
            return
        self._changed.setdefault(execution_id, {}).setdefault(st.agent_id, set()).update(delta.changed)
        await self._emit_message(task_id=task_id, execution_id=execution_id, step_id=st.id,
                                 sender="meridian", recipient="user", message_type="integration_result",
                                 content=f"{st.agent_id.value} changed {len(delta.changed)} file(s) in its worktree "
                                         "(uncommitted; nothing was merged)",
                                 related_files=delta.changed)
        if delta.preexisting_touched:
            await self._emit_message(task_id=task_id, execution_id=execution_id, step_id=st.id,
                                     sender="meridian", recipient="user", message_type="escalation",
                                     content="Files that already had uncommitted changes before this step were "
                                             "modified by the agent. Inspect them before committing.",
                                     related_files=delta.preexisting_touched)
            await self._log(execution_id, st.id, LogSource.SCHEDULER, LogLevel.WARNING,
                            f"pre-existing uncommitted files modified: {', '.join(delta.preexisting_touched[:10])}")

    def new_message(
        self,
        task_id: str,
        execution_id: str | None,
        step_id: str | None,
        sender: str,
        recipient: str,
        message_type: MessageType | str,
        content: str,
        related_files: list[str] | None = None,
        status: MessageStatus | str = MessageStatus.OPEN,
    ) -> AgentMessageModel:
        mtype = getattr(message_type, "value", message_type).lower()
        mstatus = getattr(status, "value", status).lower()
        row = AgentMessageModel(
            task_id=task_id,
            execution_id=execution_id,
            step_id=step_id,
            sender=sender,
            recipient=recipient,
            message_type=mtype,
            content=self.redactor.redact(content),
            status=mstatus,
        )
        if related_files:
            row.related_files = related_files
        return row

    async def _emit_message(
        self,
        task_id: str,
        execution_id: str,
        step_id: str | None,
        sender: str,
        recipient: str,
        message_type: str,
        content: str,
        related_files: list[str] | None = None,
    ) -> None:
        async with self.db.session() as s:
            msg = self.new_message(
                task_id=task_id,
                execution_id=execution_id,
                step_id=step_id,
                sender=sender,
                recipient=recipient,
                message_type=message_type,
                content=content,
                related_files=related_files,
            )
            s.add(msg)
            await s.commit()

    async def _agent_messages(self, execution_id: str, agent_id: AgentId) -> list[tuple[str, str, str]]:
        async with self.db.session() as s:
            rows = (await s.scalars(select(AgentMessageModel).where(
                AgentMessageModel.execution_id == execution_id,
                AgentMessageModel.recipient.in_([agent_id.value, "all"]),
            ).order_by(AgentMessageModel.created_at))).all()
            return [(r.sender, r.message_type, r.content) for r in rows]

    async def _context_notes(self, execution_id: str) -> list[tuple[str, str, str]]:
        async with self.db.session() as s:
            rows = (await s.scalars(select(SharedContextEntryModel).where(
                SharedContextEntryModel.execution_id == execution_id
            ).order_by(SharedContextEntryModel.created_at.desc()).limit(10))).all()
        return [(r.author_agent, r.topic, r.content) for r in rows]

    async def _log(self, execution_id: str, step_id: str | None, source: LogSource, level: LogLevel,
                   message: str, agent: AgentId | None = None) -> None:
        message = self.redactor.redact(message)
        if source == LogSource.SCHEDULER or level in (LogLevel.WARNING, LogLevel.ERROR):
            logger.log({LogLevel.ERROR: logging.ERROR, LogLevel.WARNING: logging.WARNING}.get(level, logging.INFO),
                       message[:2000], extra={"execution_id": execution_id, "step_id": step_id,
                                              "agent_id": agent.value if agent else None, "category": source.value})
        self._seq[execution_id] = seq = self._seq.get(execution_id, 0) + 1
        async with self.db.session() as s:
            row = ExecutionLogModel(execution_id=execution_id, step_id=step_id, seq=seq,
                                    level=level.value, source=source.value, message=message)
            s.add(row)
            await s.commit()
            created = row.created_at
        self.bus.publish(execution_id, StreamEventType.LOG, {
            "seq": seq, "step_id": step_id, "agent_id": agent.value if agent else None,
            "level": level.value, "source": source.value,
            "stream": {"stdout": "stdout", "stderr": "stderr"}.get(source.value, "system"),
            "message": message, "timestamp": created.isoformat(),
        })

    async def _finish(self, s, run: ExecutionRunModel, final: ExecutionStatus, error: str | None) -> None:
        run.status = final.value
        run.error_message = error
        run.completed_at = utc_now()
        for step in (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == run.id,
                ExecutionStepModel.status == StepStatus.PENDING.value))).all():
            step.status = StepStatus.CANCELLED.value if final == ExecutionStatus.CANCELLED else StepStatus.SKIPPED.value
            step.completed_at = utc_now()
        task = await s.get(TaskModel, run.task_id)
        if task is not None:
            task.status = final.value

    def _publish_status(self, execution_id: str, status: ExecutionStatus, error: str | None = None) -> None:
        self.bus.publish(execution_id, StreamEventType.EXECUTION_STATUS, {"status": status.value, "error_message": error})


__all__ = ["CapacityError", "ExecutionScheduler", "LifecycleError", "PlanError"]
