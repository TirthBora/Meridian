"""Consensus execution mode querying multiple agents and synthesizing comparative results."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from meridian.adapters.base import BaseAgentAdapter, ExecutionResult
from meridian.schemas.enums import AgentId

logger = logging.getLogger("meridian.orchestration.consensus")


async def run_consensus_mode(
    adapters: List[BaseAgentAdapter],
    prompt: str,
    context: Optional[Dict[str, Any]] = None,
    stream_callback: Optional[Callable[[AgentId, str, bool], None]] = None,
    timeout_sec: int = 300,
) -> Dict[str, Any]:
    """Execute identical prompt across all agents and produce consensus comparison."""
    logger.info("Executing consensus mode with %d agents", len(adapters))

    async def execute_one(adapter: BaseAgentAdapter) -> Tuple[AgentId, ExecutionResult]:
        def cb(line: str, is_stderr: bool):
            if stream_callback:
                stream_callback(adapter.agent_id, line, is_stderr)

        res = await adapter.execute(
            prompt=prompt,
            context=context,
            stream_callback=cb,
            timeout_sec=timeout_sec,
        )
        return adapter.agent_id, res

    tasks = [execute_one(a) for a in adapters]
    results = await asyncio.gather(*tasks, return_exceptions=False)
    results_map = dict(results)

    success_count = sum(1 for res in results_map.values() if res.success)
    consensus_reached = success_count == len(adapters) and len(adapters) > 0

    return {
        "consensus_reached": consensus_reached,
        "participant_count": len(adapters),
        "success_count": success_count,
        "results": {
            agent_id.value: {
                "success": res.success,
                "duration_ms": res.duration_ms,
                "output": res.output,
                "exit_code": res.exit_code,
            }
            for agent_id, res in results_map.items()
        },
    }
