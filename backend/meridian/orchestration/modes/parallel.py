"""Parallel multi-agent execution mode handler."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from meridian.adapters.base import BaseAgentAdapter, ExecutionResult, StreamCallback
from meridian.schemas.enums import AgentId

logger = logging.getLogger("meridian.orchestration.parallel")


async def run_parallel_mode(
    adapters: List[BaseAgentAdapter],
    prompt: str,
    context: Optional[Dict[str, Any]] = None,
    stream_callback: Optional[Callable[[AgentId, str, bool], None]] = None,
    timeout_sec: int = 300,
) -> Dict[AgentId, ExecutionResult]:
    """Execute multiple agents concurrently with the same or context-augmented prompt."""
    logger.info("Executing parallel mode with %d agents", len(adapters))

    async def execute_one(adapter: BaseAgentAdapter) -> Tuple[AgentId, ExecutionResult]:
        def per_agent_callback(line: str, is_stderr: bool):
            if stream_callback:
                stream_callback(adapter.agent_id, line, is_stderr)

        result = await adapter.execute(
            prompt=prompt,
            context=context,
            stream_callback=per_agent_callback,
            timeout_sec=timeout_sec,
        )
        return adapter.agent_id, result

    tasks = [execute_one(adapter) for adapter in adapters]
    outcomes = await asyncio.gather(*tasks, return_exceptions=False)
    return dict(outcomes)
