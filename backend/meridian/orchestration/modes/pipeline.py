"""Pipeline execution mode handler passing outputs sequentially between stages."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from meridian.adapters.base import BaseAgentAdapter, ExecutionResult, StreamCallback
from meridian.orchestration.decomposer import PlannedStep
from meridian.schemas.enums import AgentId

logger = logging.getLogger("meridian.orchestration.pipeline")


async def run_pipeline_mode(
    steps: List[Tuple[PlannedStep, BaseAgentAdapter]],
    initial_context: Optional[Dict[str, Any]] = None,
    stream_callback: Optional[Callable[[AgentId, int, str, bool], None]] = None,
    timeout_per_step_sec: int = 300,
) -> List[Tuple[PlannedStep, ExecutionResult]]:
    """Execute pipeline steps sequentially, accumulating output into shared stage context."""
    logger.info("Executing pipeline mode with %d steps", len(steps))
    pipeline_results: List[Tuple[PlannedStep, ExecutionResult]] = []
    accumulated_context: Dict[str, Any] = dict(initial_context or {})
    prior_outputs: List[str] = []

    for planned_step, adapter in steps:
        step_prompt = planned_step.prompt
        if prior_outputs:
            step_prompt += f"\n\n--- Context from Prior Step ({planned_step.sequence_order - 1}) ---\n"
            step_prompt += prior_outputs[-1]

        def per_step_callback(line: str, is_stderr: bool):
            if stream_callback:
                stream_callback(adapter.agent_id, planned_step.sequence_order, line, is_stderr)

        result = await adapter.execute(
            prompt=step_prompt,
            context=accumulated_context,
            stream_callback=per_step_callback,
            timeout_sec=timeout_per_step_sec,
        )

        pipeline_results.append((planned_step, result))

        if not result.success:
            logger.warning(
                "Pipeline aborted at step %d (%s) due to failure",
                planned_step.sequence_order,
                adapter.agent_id,
            )
            break

        prior_outputs.append(result.output)
        accumulated_context[f"step_{planned_step.sequence_order}_output"] = result.output

    return pipeline_results
