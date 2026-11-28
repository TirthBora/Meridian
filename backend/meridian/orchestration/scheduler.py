"""Execution scheduler managing multi-agent queues, lifecycle controls, and DB synchronization."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.adapters.base import BaseAgentAdapter, ExecutionResult
from meridian.config import get_settings
from meridian.db.models.execution import ExecutionModel
from meridian.db.models.log import ExecutionLogModel
from meridian.db.models.review import ReviewModel
from meridian.db.models.step import StepModel
from meridian.db.models.task import TaskModel
from meridian.db.models.usage import TokenUsageModel
from meridian.orchestration.decomposer import TaskDecomposer
from meridian.orchestration.modes import (
    run_consensus_mode,
    run_cross_review_mode,
    run_parallel_mode,
    run_pipeline_mode,
    run_single_mode,
)
from meridian.orchestration.router import AgentRouter
from meridian.schemas.enums import (
    AgentHealth,
    AgentId,
    ExecutionMode,
    ExecutionStatus,
    ReviewDecision,
    StepStatus,
)
from meridian.schemas.events import StreamEventFrame, StreamEventType

logger = logging.getLogger("meridian.orchestration.scheduler")


class ExecutionScheduler:
    """Coordinates lifecycle of all multi-agent executions, streaming events, and persistence."""

    def __init__(self, adapters: Dict[AgentId, BaseAgentAdapter]):
        self.adapters = adapters
        self.settings = get_settings()
        self.semaphore = asyncio.Semaphore(self.settings.max_concurrent_agents)
        self.decomposer = TaskDecomposer()
        self.router = AgentRouter()

        self._active_tasks: Dict[str, asyncio.Task] = {}
        self._paused_executions: Set[str] = set()
        self._cancelled_executions: Set[str] = set()
        self._event_subscribers: List[Callable[[StreamEventFrame], None]] = []
        self._log_sequence_counters: Dict[str, int] = {}

    def subscribe_events(self, subscriber: Callable[[StreamEventFrame], None]) -> None:
        """Register a callback for all broadcast streaming events."""
        self._event_subscribers.append(subscriber)

    def unsubscribe_events(self, subscriber: Callable[[StreamEventFrame], None]) -> None:
        """Unregister an event callback."""
        if subscriber in self._event_subscribers:
            self._event_subscribers.remove(subscriber)

    def dispatch_event(self, frame: StreamEventFrame) -> None:
        """Broadcast an event frame to all active subscribers."""
        for sub in list(self._event_subscribers):
            try:
                sub(frame)
            except Exception as err:
                logger.error("Error dispatching event to subscriber: %s", err)

    def _next_log_seq(self, execution_id: str) -> int:
        current = self._log_sequence_counters.get(execution_id, 0) + 1
        self._log_sequence_counters[execution_id] = current
        return current

    async def cancel_execution(self, execution_id: str) -> bool:
        """Cancel an in-flight execution immediately."""
        self._cancelled_executions.add(execution_id)
        task = self._active_tasks.get(execution_id)
        if task and not task.done():
            task.cancel()

        # Cancel adapter processes
        for adapter in self.adapters.values():
            try:
                await adapter.cancel(execution_id)
            except Exception:
                pass

        self.dispatch_event(
            StreamEventFrame(
                type=StreamEventType.EXECUTION_STATUS,
                execution_id=execution_id,
                payload={"status": ExecutionStatus.CANCELLED.value},
            )
        )
        return True

    def pause_execution(self, execution_id: str) -> bool:
        """Mark an execution as paused."""
        self._paused_executions.add(execution_id)
        self.dispatch_event(
            StreamEventFrame(
                type=StreamEventType.EXECUTION_STATUS,
                execution_id=execution_id,
                payload={"status": ExecutionStatus.PAUSED.value},
            )
        )
        return True

    def resume_execution(self, execution_id: str) -> bool:
        """Remove pause mark from an execution."""
        if execution_id in self._paused_executions:
            self._paused_executions.remove(execution_id)
            self.dispatch_event(
                StreamEventFrame(
                    type=StreamEventType.EXECUTION_STATUS,
                    execution_id=execution_id,
                    payload={"status": ExecutionStatus.RUNNING.value},
                )
            )
            return True
        return False

    async def execute_task_run(
        self,
        task_id: str,
        execution_id: str,
        db_session_factory,
    ) -> None:
        """Top-level worker executing the planned mode stages."""
        async with self.semaphore:
            logger.info("Starting execution %s for task %s", execution_id, task_id)
            async with db_session_factory() as session:
                exec_model = await session.get(ExecutionModel, execution_id)
                task_model = await session.get(TaskModel, task_id)

                if not exec_model or not task_model:
                    logger.error("Task %s or Execution %s not found in DB", task_id, execution_id)
                    return

                exec_model.status = ExecutionStatus.RUNNING.value
                exec_model.started_at = datetime.now(timezone.utc)
                task_model.status = ExecutionStatus.RUNNING.value
                await session.commit()

            self.dispatch_event(
                StreamEventFrame(
                    type=StreamEventType.EXECUTION_STATUS,
                    execution_id=execution_id,
                    payload={"status": ExecutionStatus.RUNNING.value},
                )
            )

            try:
                mode = ExecutionMode(exec_model.mode)
                target_agent_ids = [AgentId(a) for a in task_model.target_agents]
                primary = AgentId(task_model.primary_agent) if task_model.primary_agent else None
                reviewer = AgentId(task_model.reviewer_agent) if task_model.reviewer_agent else None

                # 1. Plan steps
                planned_steps = self.decomposer.decompose(
                    title=task_model.title,
                    prompt=task_model.prompt,
                    mode=mode,
                    primary_agent=primary,
                    reviewer_agent=reviewer,
                    target_agents=target_agent_ids,
                )

                # Execute according to mode
                if mode == ExecutionMode.CROSS_REVIEW:
                    await self._execute_cross_review(
                        exec_model, task_model, planned_steps, db_session_factory
                    )
                else:
                    await self._execute_standard_steps(
                        exec_model, task_model, planned_steps, db_session_factory
                    )

                async with db_session_factory() as session:
                    exec_m = await session.get(ExecutionModel, execution_id)
                    task_m = await session.get(TaskModel, task_id)
                    if exec_m and task_m:
                        exec_m.status = ExecutionStatus.COMPLETED.value
                        exec_m.completed_at = datetime.now(timezone.utc)
                        task_m.status = ExecutionStatus.COMPLETED.value
                        await session.commit()

                self.dispatch_event(
                    StreamEventFrame(
                        type=StreamEventType.EXECUTION_STATUS,
                        execution_id=execution_id,
                        payload={"status": ExecutionStatus.COMPLETED.value},
                    )
                )

            except asyncio.CancelledError:
                logger.info("Execution %s cancelled", execution_id)
                async with db_session_factory() as session:
                    exec_m = await session.get(ExecutionModel, execution_id)
                    task_m = await session.get(TaskModel, task_id)
                    if exec_m and task_m:
                        exec_m.status = ExecutionStatus.CANCELLED.value
                        task_m.status = ExecutionStatus.CANCELLED.value
                        await session.commit()
            except Exception as err:
                logger.exception("Execution %s failed: %s", execution_id, err)
                async with db_session_factory() as session:
                    exec_m = await session.get(ExecutionModel, execution_id)
                    task_m = await session.get(TaskModel, task_id)
                    if exec_m and task_m:
                        exec_m.status = ExecutionStatus.FAILED.value
                        exec_m.error_message = str(err)
                        task_m.status = ExecutionStatus.FAILED.value
                        await session.commit()

                self.dispatch_event(
                    StreamEventFrame(
                        type=StreamEventType.EXECUTION_STATUS,
                        execution_id=execution_id,
                        payload={"status": ExecutionStatus.FAILED.value, "error": str(err)},
                    )
                )

    async def _execute_cross_review(
        self,
        exec_model: ExecutionModel,
        task_model: TaskModel,
        planned_steps,
        db_session_factory,
    ) -> None:
        """Run author and reviewer adapters with invariant checks and persistence."""
        author_step = planned_steps[0]
        reviewer_step = planned_steps[1]

        author_adapter = self.adapters[author_step.suggested_agent]
        reviewer_adapter = self.adapters[reviewer_step.suggested_agent]

        def stream_cb(agent_id: AgentId, role: str, line: str, is_stderr: bool):
            seq = self._next_log_seq(exec_model.id)
            self.dispatch_event(
                StreamEventFrame(
                    type=StreamEventType.LOG,
                    execution_id=exec_model.id,
                    agent_id=agent_id.value,
                    payload={"sequence": seq, "line": line, "is_stderr": is_stderr, "role": role},
                )
            )

        auth_res, rev_res, decision, findings = await run_cross_review_mode(
            author_adapter=author_adapter,
            reviewer_adapter=reviewer_adapter,
            task_title=task_model.title,
            task_prompt=task_model.prompt,
            stream_callback=stream_cb,
            timeout_per_step_sec=self.settings.default_step_timeout_sec,
        )

        async with db_session_factory() as session:
            # Record author step
            s1 = StepModel(
                execution_id=exec_model.id,
                sequence_order=1,
                agent_id=author_adapter.agent_id.value,
                step_type="generation",
                title=author_step.title,
                prompt=author_step.prompt,
                output=auth_res.output,
                status=StepStatus.COMPLETED.value if auth_res.success else StepStatus.FAILED.value,
                duration_ms=auth_res.duration_ms,
            )
            session.add(s1)

            # Record reviewer step
            if rev_res:
                s2 = StepModel(
                    execution_id=exec_model.id,
                    sequence_order=2,
                    agent_id=reviewer_adapter.agent_id.value,
                    step_type="review",
                    title=reviewer_step.title,
                    prompt=reviewer_step.prompt,
                    output=rev_res.output,
                    status=StepStatus.COMPLETED.value if rev_res.success else StepStatus.FAILED.value,
                    duration_ms=rev_res.duration_ms,
                )
                session.add(s2)

                # Record review entity
                rev_model = ReviewModel(
                    execution_id=exec_model.id,
                    author_agent=author_adapter.agent_id.value,
                    reviewer_agent=reviewer_adapter.agent_id.value,
                    decision=decision.value,
                    summary=f"Automated cross-review completed with verdict {decision.value}",
                    findings_json="[]",
                )
                rev_model.findings = [f.model_dump() for f in findings]
                session.add(rev_model)

            await session.commit()

    async def _execute_standard_steps(
        self,
        exec_model: ExecutionModel,
        task_model: TaskModel,
        planned_steps,
        db_session_factory,
    ) -> None:
        """Run standard single/pipeline/parallel steps."""
        for step in planned_steps:
            agent_id = step.suggested_agent or AgentId.CLAUDE
            adapter = self.adapters[agent_id]

            def cb(line: str, is_stderr: bool):
                seq = self._next_log_seq(exec_model.id)
                self.dispatch_event(
                    StreamEventFrame(
                        type=StreamEventType.LOG,
                        execution_id=exec_model.id,
                        agent_id=agent_id.value,
                        payload={"sequence": seq, "line": line, "is_stderr": is_stderr},
                    )
                )

            res = await run_single_mode(
                adapter=adapter,
                prompt=step.prompt,
                stream_callback=cb,
                timeout_sec=self.settings.default_step_timeout_sec,
            )

            async with db_session_factory() as session:
                step_record = StepModel(
                    execution_id=exec_model.id,
                    sequence_order=step.sequence_order,
                    agent_id=agent_id.value,
                    step_type=step.step_type,
                    title=step.title,
                    prompt=step.prompt,
                    output=res.output,
                    status=StepStatus.COMPLETED.value if res.success else StepStatus.FAILED.value,
                    duration_ms=res.duration_ms,
                )
                session.add(step_record)
                await session.commit()
