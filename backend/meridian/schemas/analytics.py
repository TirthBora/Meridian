"""Usage-accounting analytics schemas (API_CONTRACTS.md §5)."""

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId, CostBasis


class AgentAnalytics(BaseModel):
    agent_id: AgentId
    executions: int = 0
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    avg_duration_ms: float = 0.0
    success_rate: float = 0.0
    cost_bases: list[CostBasis] = Field(default_factory=list)


class AnalyticsSummary(BaseModel):
    """Totals are computed from persisted records only; nothing is extrapolated.

    ``total_estimated_cost_usd`` includes only records whose basis is ``estimated``.
    ``cost_is_partial`` is true when any usage record has no trustworthy cost.
    """

    total_executions: int = 0
    completed_executions: int = 0
    failed_executions: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_estimated_cost_usd: float = 0.0
    avg_duration_ms: float = 0.0
    cost_is_partial: bool = False
    by_agent: list[AgentAnalytics] = Field(default_factory=list)
