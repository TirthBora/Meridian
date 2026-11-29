"""Canonical enumerations for Meridian.

This module is the single owner of every shared enum. Other modules import
from here; none may redefine these types.
"""

from enum import Enum


class AgentId(str, Enum):
    """Stable agent identifiers used in the API, DB and routing.

    The id names the *role slot*, not the executable:
    ``claude`` -> Claude Pro (``cpro``), ``gemini`` -> Gemini-backed Claude Code
    (``claude`` via LiteLLM), ``antigravity`` -> Antigravity (``agy``).
    """

    CLAUDE = "claude"
    GEMINI = "gemini"
    ANTIGRAVITY = "antigravity"


class AgentHealth(str, Enum):
    """Operational health of an agent environment."""

    READY = "ready"
    BUSY = "busy"
    UNAVAILABLE = "unavailable"
    DEGRADED = "degraded"


class ExecutionMode(str, Enum):
    """Multi-agent orchestration execution modes."""

    SINGLE = "single"
    PARALLEL = "parallel"
    PIPELINE = "pipeline"
    CROSS_REVIEW = "cross_review"
    CONSENSUS = "consensus"


class ExecutionStatus(str, Enum):
    """Lifecycle status of a task or execution run."""

    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in (
            ExecutionStatus.COMPLETED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
        )


class StepStatus(str, Enum):
    """Lifecycle status of a single execution step."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class StepType(str, Enum):
    """Kind of work a step performs (DATABASE_SCHEMA.md: execute | review | synthesize)."""

    EXECUTE = "execute"
    REVIEW = "review"
    SYNTHESIZE = "synthesize"


class ReviewDecision(str, Enum):
    """Cross-review outcome."""

    PENDING = "pending"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"


class LogSource(str, Enum):
    """Origin of an execution log line."""

    SCHEDULER = "scheduler"
    STDOUT = "stdout"
    STDERR = "stderr"
    REVIEW = "review"


class LogLevel(str, Enum):
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class CostBasis(str, Enum):
    """How trustworthy a recorded cost figure is. Never present non-``billed`` as exact."""

    # CLI reported an API-list-price estimate (e.g. Claude Pro: billed by subscription).
    ESTIMATED = "estimated"
    # CLI reported a figure known to be wrong for the real provider
    # (e.g. Claude Code pricing a Gemini model at Anthropic rates). Stored as 0.
    UNRELIABLE = "unreliable"
    # CLI reports no cost at all (e.g. agy).
    UNAVAILABLE = "unavailable"


class StreamEventType(str, Enum):
    """Frame types sent over WebSocket / SSE."""

    LOG = "log"
    STEP_UPDATE = "step_update"
    EXECUTION_STATUS = "execution_status"
    HEARTBEAT = "heartbeat"
