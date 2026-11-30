"""Usage-accounting analytics schemas (API_CONTRACTS.md §5).

Three different things are never mixed:
- provider-reported usage (tokens a CLI reported for a run),
- spend (``estimated_cost_usd``: summed only for CostBasis.ESTIMATED, i.e. API-billed runs),
- CLI cost figures that are not spend (``reported_cost_usd``: e.g. Claude Code's
  API-list-price number for a Claude Pro subscription run, or its Anthropic-rate
  number for a Gemini run). These are shown for information only.
Antigravity quota and Vertex AI billing are not visible to Meridian at all.
"""

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId, CostBasis


class AgentAnalytics(BaseModel):
    agent_id: AgentId
    executions: int = 0
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    requests: int = 0  # CLI runs with a usage record (one per step)
    estimated_cost_usd: float = 0.0
    avg_duration_ms: float = 0.0
    success_rate: float = 0.0
    cost_bases: list[CostBasis] = Field(default_factory=list)
    # Phase 3 additions
    completed_steps: int = 0
    failed_steps: int = 0
    cancelled_steps: int = 0
    retried_executions: int = 0  # executions of this agent that were retries of a task
    total_duration_ms: int = 0
    providers: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)
    usage_unreported_steps: int = 0  # finished steps for which the CLI reported no usage
    reported_cost_usd: float = 0.0  # CLI's own cost figure; NOT spend (see module doc)
    billing_note: str = ""
    paused: bool = False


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
    # Phase 3 additions
    cancelled_executions: int = 0
    interrupted_executions: int = 0
    active_executions: int = 0
    retried_executions: int = 0
    usage_errors: int = 0  # failed steps whose error came from the CLI/provider
