"""Pydantic schemas for token consumption analytics and cost accounting."""

from __future__ import annotations

from typing import List
from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId


class AgentUsageMetrics(BaseModel):
    """Aggregated token and cost metrics per agent."""
    agent_id: AgentId
    executions_count: int = Field(0, description="Total executions involving this agent")
    steps_count: int = Field(0, description="Total steps completed by this agent")
    input_tokens: int = Field(0, description="Total input tokens consumed")
    output_tokens: int = Field(0, description="Total output tokens generated")
    cache_read_tokens: int = Field(0, description="Total prompt cache read tokens")
    cache_write_tokens: int = Field(0, description="Total prompt cache write tokens")
    estimated_cost_usd: float = Field(0.0, description="Estimated total cost in USD")
    avg_duration_ms: float = Field(0.0, description="Average step execution duration")
    success_rate: float = Field(1.0, description="Ratio of successful steps (0.0 to 1.0)")


class AnalyticsSummary(BaseModel):
    """Global system analytics summary."""
    total_executions: int = Field(0, description="Total executions registered")
    completed_executions: int = Field(0, description="Successfully completed executions")
    failed_executions: int = Field(0, description="Failed executions")
    total_input_tokens: int = Field(0, description="Total input tokens across all agents")
    total_output_tokens: int = Field(0, description="Total output tokens across all agents")
    total_estimated_cost_usd: float = Field(0.0, description="Total estimated cost across all agents")
    avg_duration_ms: float = Field(0.0, description="Average execution duration in ms")
    by_agent: List[AgentUsageMetrics] = Field(default_factory=list)
