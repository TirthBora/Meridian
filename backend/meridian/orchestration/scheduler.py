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
import logging
from dataclasses import dataclass

from sqlalchemy import func, select

from meridian.adapters.base import AgentEvent
from meridian.adapters.registry import AdapterRegistry
from meridian.config import MeridianSettings
from meridian.db.base import utc_now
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
from meridian.db.session import Database
from meridian.orchestration.decomposer import PlanError, plan
from meridian.orchestration.event_bus import EventBus
from meridian.orchestration.prompts import build_step_prompt
from meridian.orchestration.review_parser import parse_review
from meridian.orchestration.router import route
from meridian.schemas.enums import (
    AgentHealth,
    AgentId,
    ExecutionMode,
    ExecutionStatus,
    LogLevel,
    LogSource,
    StepStatus,
    StepType,
    StreamEventType,
)
from meridian.schemas.tasks import TaskCreateRequest
from meridian.security.redactor import SecretRedactor

logger = logging.getLogger("meridian.scheduler")

LOGGED_KINDS = {"text", "tool", "status", "result", "error", "stderr"}


class LifecycleError(Exception):
    """Operation not valid for the execution's current state (HTTP 409)."""


@dataclass
class _Step:
    id: str
    order: int
    agent_id: AgentId
    step_type: StepType
    depends_on: list[int]


class ExecutionScheduler:
    def __init__(self, db: Database, registry: AdapterRegistry, bus: EventBus, settings: MeridianSettings) -> None:
        self.db = db
        self.registry = registry
        self.bus = bus
        self.settings = settings
        self.redactor = SecretRedactor()
        self._runs: dict[str, asyncio.Task[None]] = {}
        self._gates: dict[str, asyncio.Event] = {}  # set => allowed to start steps
        self._cancelled: set[str] = set()
        self._live_keys: dict[str, set[tuple[AgentId, str]]] = {}
        self._agent_locks = {a: asyncio.Lock() for a in AgentId}
        self._slots = asyncio.Semaphore(settings.max_concurrent_executions)
        self._seq: dict[str, int] = {}

    # ------------------------------------------------------------------ setup
    async def recover_interrupted(self) -> int:
        """Executions left running by a previous process cannot be resumed."""
        async with self.db.session() as s:
            stale = (await s.scalars(select(ExecutionRunModel).where(
                ExecutionRunModel.status.in_([ExecutionStatus.RUNNING.value, ExecutionStatus.PAUSED.value])
            ))).all()
            for run in stale:
                run.status = ExecutionStatus.FAILED.value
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
                    task.status = ExecutionStatus.FAILED.value
            await s.commit()
            return len(stale)

    # --------------------------------------------------------------- creation
    async def _health_map(self) -> dict[AgentId, AgentHealth]:
        async with self.db.session() as s:
            rows = (await s.scalars(select(AgentModel))).all()
        return {AgentId(r.id): AgentHealth(r.health) for r in rows if r.last_probed_at is not None}

    async def create(self, req: TaskCreateRequest) -> tuple[str, str]:
        primary = req.primary_agent
        if primary is None and req.mode in (ExecutionMode.SINGLE, ExecutionMode.CROSS_REVIEW, ExecutionMode.CONSENSUS) and not (
            req.mode == ExecutionMode.CONSENSUS and req.target_agents
        ):
            exclude = {req.reviewer_agent} if req.reviewer_agent else set()
            primary = route(f"{req.title} {req.prompt}", await self._health_map(), exclude)
        steps = plan(req.mode, primary, req.reviewer_agent, list(req.target_agents))
        reviewer = next((s.agent_id for s in steps if s.step_type == StepType.REVIEW), req.reviewer_agent)
        async with self.db.session() as s:
            task = TaskModel(
                title=req.title,
                prompt=req.prompt,
                mode=req.mode.value,
                primary_agent=primary.value if primary else None,
                reviewer_agent=reviewer.value if reviewer else None,
                status=ExecutionStatus.PENDING.value,
            )
            task.target_agents = [a.value for a in req.target_agents]
            task.metadata_dict = req.metadata
            s.add(task)
            await s.flush()
            run = self._new_run(s, task, steps)
            await s.commit()
            return task.id, run.id

    def _new_run(self, s, task: TaskModel, steps) -> ExecutionRunModel:
        run = ExecutionRunModel(task_id=task.id, mode=task.mode, status=ExecutionStatus.PENDING.value)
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
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            if run is None:
                raise KeyError(execution_id)
            if run.status != ExecutionStatus.PENDING.value or self.is_active(execution_id):
                raise LifecycleError(f"execution is {run.status}; only pending executions can start")
            run.status = ExecutionStatus.RUNNING.value
            run.started_at = utc_now()
            task = await s.get(TaskModel, run.task_id)
            if task is not None:
                task.status = ExecutionStatus.RUNNING.value
            await s.commit()
        gate = asyncio.Event()
        gate.set()
        self._gates[execution_id] = gate
        self._publish_status(execution_id, ExecutionStatus.RUNNING)
        self._runs[execution_id] = asyncio.create_task(self._run(execution_id), name=f"run-{execution_id}")

    async def pause(self, execution_id: str) -> None:
        await self._set_status(execution_id, {ExecutionStatus.RUNNING}, ExecutionStatus.PAUSED)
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
        # A step may register (or spawn) its process after this call started, so
        # keep cancelling live keys until the run has actually finished.
        deadline = asyncio.get_running_loop().time() + wait_sec
        while True:
            for agent_id, key in list(self._live_keys.get(execution_id, ())):
                await self.registry.get(agent_id).cancel(key)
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
            if old.status not in (ExecutionStatus.FAILED.value, ExecutionStatus.CANCELLED.value):
                raise LifecycleError(f"only failed or cancelled executions can be retried (is {old.status})")
            task = await s.get(TaskModel, old.task_id)
            steps = plan(ExecutionMode(task.mode),
                         AgentId(task.primary_agent) if task.primary_agent else None,
                         AgentId(task.reviewer_agent) if task.reviewer_agent else None,
                         [AgentId(a) for a in task.target_agents])
            run = self._new_run(s, task, steps)
            task.status = ExecutionStatus.PENDING.value
            await s.commit()
            new_id = run.id
        await self.start(new_id)
        return new_id

    async def shutdown(self) -> None:
        for execution_id in [e for e in self._runs if self.is_active(e)]:
            try:
                await self.cancel(execution_id, wait_sec=5)
            except (LifecycleError, KeyError):
                pass

    async def _set_status(self, execution_id: str, allowed: set[ExecutionStatus], new: ExecutionStatus) -> None:
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            if run is None:
                raise KeyError(execution_id)
            if ExecutionStatus(run.status) not in allowed or not self.is_active(execution_id):
                raise LifecycleError(f"cannot change {run.status} execution to {new.value}")
            run.status = new.value
            task = await s.get(TaskModel, run.task_id)
            if task is not None:
                task.status = new.value
            await s.commit()
        self._publish_status(execution_id, new)

    # -------------------------------------------------------------- execution
    async def _run(self, execution_id: str) -> None:
        async with self._slots:
            try:
                await self._run_graph(execution_id)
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

    async def _run_graph(self, execution_id: str) -> None:
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            task = await s.get(TaskModel, run.task_id)
            rows = (await s.scalars(select(ExecutionStepModel).where(
                ExecutionStepModel.execution_id == execution_id).order_by(ExecutionStepModel.step_order))).all()
            self._seq[execution_id] = int(await s.scalar(
                select(func.coalesce(func.max(ExecutionLogModel.seq), 0)).where(ExecutionLogModel.execution_id == execution_id)))
            planned = plan(ExecutionMode(task.mode),
                           AgentId(task.primary_agent) if task.primary_agent else None,
                           AgentId(task.reviewer_agent) if task.reviewer_agent else None,
                           [AgentId(a) for a in task.target_agents])
            title, prompt = task.title, task.prompt
        deps = {p.order: p.depends_on for p in planned}
        steps = [_Step(r.id, r.step_order, AgentId(r.agent_id), StepType(r.step_type), deps.get(r.step_order, [])) for r in rows]
        status: dict[int, StepStatus] = {st.order: StepStatus.PENDING for st in steps}
        outputs: dict[int, tuple[AgentId, str]] = {}
        await self._log(execution_id, None, LogSource.SCHEDULER, LogLevel.INFO,
                        f"execution started: {len(steps)} step(s), mode {task.mode}")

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
            results = await asyncio.gather(*(self._run_step(execution_id, title, prompt, st, outputs) for st in ready))
            for st, result_status in zip(ready, results):
                status[st.order] = result_status
                remaining.remove(st)

        cancelled = execution_id in self._cancelled
        for st in remaining:
            status[st.order] = StepStatus.CANCELLED if cancelled else StepStatus.SKIPPED
            await self._update_step(execution_id, st, status=status[st.order],
                                    error="cancelled" if cancelled else "not run")
        if cancelled or StepStatus.CANCELLED in status.values():
            final, error = ExecutionStatus.CANCELLED, "cancelled by user"
        elif any(v in (StepStatus.FAILED, StepStatus.SKIPPED) for v in status.values()):
            final, error = ExecutionStatus.FAILED, "one or more steps failed"
        else:
            final, error = ExecutionStatus.COMPLETED, None
        async with self.db.session() as s:
            run = await s.get(ExecutionRunModel, execution_id)
            await self._finish(s, run, final, error)
            await s.commit()
        await self._log(execution_id, None, LogSource.SCHEDULER, LogLevel.INFO, f"execution {final.value}")
        self._publish_status(execution_id, final, error)

    async def _run_step(self, execution_id: str, title: str, task_prompt: str, st: _Step,
                        outputs: dict[int, tuple[AgentId, str]]) -> StepStatus:
        adapter = self.registry.get(st.agent_id)
        async with self._agent_locks[st.agent_id]:
            if execution_id in self._cancelled:
                await self._update_step(execution_id, st, status=StepStatus.CANCELLED, error="cancelled")
                return StepStatus.CANCELLED
            prior = [outputs[d] for d in st.depends_on if d in outputs]
            notes = await self._context_notes(execution_id)
            prompt = build_step_prompt(agent_id=st.agent_id, step_type=st.step_type, task_title=title,
                                       task_prompt=task_prompt, prior=prior, context_notes=notes)
            await self._update_step(execution_id, st, status=StepStatus.RUNNING, prompt=adapter.redactor.redact(prompt), started=True)
            await self._log(execution_id, st.id, LogSource.SCHEDULER, LogLevel.INFO,
                            f"step {st.order} ({st.step_type.value}) started on {st.agent_id.value}")
            key = f"{execution_id}:{st.id}"
            self._live_keys.setdefault(execution_id, set()).add((st.agent_id, key))
            if execution_id in self._cancelled:  # cancelled while this step was being prepared
                self._live_keys[execution_id].discard((st.agent_id, key))
                await self._update_step(execution_id, st, status=StepStatus.CANCELLED, error="cancelled")
                return StepStatus.CANCELLED

            async def on_event(event: AgentEvent) -> None:
                if event.kind not in LOGGED_KINDS or not event.text:
                    return
                source = LogSource.STDERR if event.kind == "stderr" else LogSource.STDOUT
                level = LogLevel.ERROR if event.kind == "error" else LogLevel.INFO
                await self._log(execution_id, st.id, source, level, event.text, agent=st.agent_id)

            try:
                result = await adapter.execute(prompt, execution_key=key, stream_callback=on_event,
                                               timeout_sec=self.settings.default_step_timeout_sec)
            finally:
                self._live_keys.get(execution_id, set()).discard((st.agent_id, key))

        if result.cancelled or execution_id in self._cancelled:
            step_status = StepStatus.CANCELLED
        else:
            step_status = StepStatus.COMPLETED if result.success else StepStatus.FAILED
        await self._update_step(execution_id, st, status=step_status, output=result.output,
                                exit_code=result.exit_code, error=result.error_message,
                                duration_ms=result.duration_ms)
        await self._record_usage(execution_id, st, result)
        if step_status == StepStatus.COMPLETED:
            outputs[st.order] = (st.agent_id, result.output)
            if st.step_type == StepType.REVIEW:
                await self._record_review(execution_id, st, outputs, result.output)
        level = LogLevel.INFO if step_status == StepStatus.COMPLETED else LogLevel.ERROR
        await self._log(execution_id, st.id, LogSource.SCHEDULER, level,
                        f"step {st.order} {step_status.value}" + (f": {result.error_message}" if result.error_message else ""))
        return step_status

    # ------------------------------------------------------------ persistence
    async def _update_step(self, execution_id: str, st: _Step, *, status: StepStatus, prompt: str | None = None,
                           output: str | None = None, exit_code: int | None = None, error: str | None = None,
                           duration_ms: int | None = None, started: bool = False) -> None:
        async with self.db.session() as s:
            row = await s.get(ExecutionStepModel, st.id)
            row.status = status.value
            if prompt is not None:
                row.prompt = prompt
            if started:
                row.started_at = utc_now()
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
        async with self.db.session() as s:
            s.add(UsageRecordModel(
                execution_id=execution_id, step_id=st.id, agent_id=st.agent_id.value,
                model=result.model, provider=self.registry.get(st.agent_id).provider,
                input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens, cache_write_tokens=usage.cache_write_tokens,
                estimated_cost_usd=usage.cost_usd, cost_basis=usage.cost_basis.value,
                duration_ms=result.duration_ms,
            ))
            await s.commit()

    async def _record_review(self, execution_id: str, st: _Step, outputs, review_output: str) -> None:
        author = next((outputs[d][0] for d in st.depends_on if d in outputs), None)
        if author is None or author == st.agent_id:
            await self._log(execution_id, st.id, LogSource.REVIEW, LogLevel.ERROR,
                            "review not recorded: author missing or same as reviewer")
            return
        decision, findings = parse_review(review_output)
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
        await self._log(execution_id, st.id, LogSource.REVIEW, LogLevel.INFO,
                        f"review by {st.agent_id.value} of {author.value}: {decision.value} ({len(findings)} finding(s))")

    async def _context_notes(self, execution_id: str) -> list[tuple[str, str, str]]:
        async with self.db.session() as s:
            rows = (await s.scalars(select(SharedContextEntryModel).where(
                SharedContextEntryModel.execution_id == execution_id
            ).order_by(SharedContextEntryModel.created_at.desc()).limit(10))).all()
        return [(r.author_agent, r.topic, r.content) for r in rows]

    async def _log(self, execution_id: str, step_id: str | None, source: LogSource, level: LogLevel,
                   message: str, agent: AgentId | None = None) -> None:
        message = self.redactor.redact(message)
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


__all__ = ["ExecutionScheduler", "LifecycleError", "PlanError"]
