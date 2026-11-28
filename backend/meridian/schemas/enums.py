"""Common enumeration types matching Meridian API contracts."""

from enum import Enum


class AgentId(str, Enum):
    """Supported agent identifiers."""
    CLAUDE = "claude"
    GEMINI = "gemini"
    ANTIGRAVITY = "antigravity"


class AgentHealth(str, Enum):
    """Operational health status of an agent adapter."""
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
    """Execution lifecycle status."""
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(str, Enum):
    """Discrete step lifecycle status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class ReviewDecision(str, Enum):
    """Cross-review evaluation outcome."""
    PENDING = "pending"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"
