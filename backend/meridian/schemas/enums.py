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
    PAUSED = "paused"


class ExecutionMode(str, Enum):
    """Multi-agent orchestration execution modes."""

    SINGLE = "single"
    INDIVIDUAL = "individual"
    PARALLEL = "parallel"
    PIPELINE = "pipeline"
    CROSS_REVIEW = "cross_review"
    COLLABORATIVE = "collaborative"
    CONSENSUS = "consensus"
    # Meridian analyses the task and chooses one of the modes above (resolved at creation).
    AUTO = "auto"


class ExecutionStatus(str, Enum):
    """Lifecycle status of a task or execution run."""

    QUEUED = "queued"
    PENDING = "pending"
    RUNNING = "running"
    REVIEWING = "reviewing"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"

    @property
    def is_terminal(self) -> bool:
        return self in (
            ExecutionStatus.COMPLETED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.INTERRUPTED,
        )

    @property
    def is_active(self) -> bool:
        return self in (
            ExecutionStatus.QUEUED,
            ExecutionStatus.PENDING,
            ExecutionStatus.RUNNING,
            ExecutionStatus.REVIEWING,
            ExecutionStatus.WAITING_FOR_APPROVAL,
            ExecutionStatus.PAUSED,
        )


class MessageType(str, Enum):
    """Structured message types for the inter-agent communication bus."""

    TASK_ASSIGNMENT = "task_assignment"
    PLAN = "plan"
    FINDING = "finding"
    REVIEW = "review"
    QUESTION = "question"
    RESPONSE = "response"
    DECISION = "decision"
    TEST_RESULT = "test_result"
    INTEGRATION_RESULT = "integration_result"
    ESCALATION = "escalation"

    @classmethod
    def _missing_(cls, value: object):
        if isinstance(value, str):
            lower = value.lower()
            for member in cls:
                if member.value == lower:
                    return member
        return None


class ApprovalStatus(str, Enum):
    """Human approval gate decision status."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"


class PermissionProfile(str, Enum):
    """Permission boundary for an execution run."""

    READ_ONLY = "read_only"
    WORKSPACE_EDIT = "workspace_edit"


class StepStatus(str, Enum):
    """Lifecycle status of a single execution step."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class StepType(str, Enum):
    """Kind of work a step performs (DATABASE_SCHEMA.md: execute | review | synthesize | plan | revise)."""

    EXECUTE = "execute"
    REVIEW = "review"
    REVISE = "revise"
    PLAN = "plan"
    SYNTHESIZE = "synthesize"


class MessageStatus(str, Enum):
    """Status of an inter-agent message in a task thread."""

    OPEN = "open"
    READ = "read"
    ACTED = "acted"
    RESOLVED = "resolved"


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

    # CLI reported an API-list-price estimate.
    ESTIMATED = "estimated"
    # User pays via monthly flat subscription (Claude Pro); list-price token billing does not apply.
    SUBSCRIPTION = "subscription"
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
    MESSAGE = "message"
