"""Single agent execution mode handler."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

from meridian.adapters.base import BaseAgentAdapter, ExecutionResult, StreamCallback
from meridian.schemas.enums import StepStatus

logger = logging.getLogger("meridian.orchestration.single")


async def run_single_mode(
    adapter: BaseAgentAdapter,
    prompt: str,
    context: Optional[Dict[str, Any]] = None,
    stream_callback: Optional[StreamCallback] = None,
    timeout_sec: int = 300,
) -> ExecutionResult:
    """Execute a single agent task and return the resulting execution outcome."""
    logger.info("Executing single mode with agent %s", adapter.agent_id)
    return await adapter.execute(
        prompt=prompt,
        context=context,
        stream_callback=stream_callback,
        timeout_sec=timeout_sec,
    )
