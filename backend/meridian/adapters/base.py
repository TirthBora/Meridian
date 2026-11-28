"""Base adapter interface for Meridian agent CLI integrations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from meridian.schemas.enums import AgentHealth, AgentId


@dataclass
class TokenUsageEstimate:
    """Estimated token consumption for an execution step."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    estimated_cost_usd: float = 0.0


@dataclass
class ExecutionResult:
    """Outcome of an adapter execution."""
    success: bool
    output: str
    exit_code: int
    duration_ms: float
    error_message: Optional[str] = None
    token_usage: TokenUsageEstimate = field(default_factory=TokenUsageEstimate)
    metadata: Dict[str, Any] = field(default_factory=dict)


# Callback type for real-time line-by-line streaming: (line, is_stderr) -> None
StreamCallback = Callable[[str, bool], None]


class BaseAgentAdapter(ABC):
    """Abstract base class for all agent adapters."""

    def __init__(self, agent_id: AgentId, worktree_path: Path):
        self.agent_id = agent_id
        self.worktree_path = worktree_path

    @property
    @abstractmethod
    def name(self) -> str:
        """Display name of the agent."""
        pass

    @property
    @abstractmethod
    def role(self) -> str:
        """Architectural role of the agent."""
        pass

    @property
    @abstractmethod
    def capabilities(self) -> List[str]:
        """List of demonstrated capability tags."""
        pass

    @abstractmethod
    async def probe(self) -> Dict[str, Any]:
        """Check if CLI tool is available, installed, and return version info."""
        pass

    @abstractmethod
    async def execute(
        self,
        prompt: str,
        context: Optional[Dict[str, Any]] = None,
        stream_callback: Optional[StreamCallback] = None,
        timeout_sec: Optional[int] = None,
    ) -> ExecutionResult:
        """Execute a prompt within the agent's isolated worktree."""
        pass

    @abstractmethod
    async def cancel(self, execution_id: str) -> bool:
        """Cancel an in-flight execution subprocess."""
        pass
