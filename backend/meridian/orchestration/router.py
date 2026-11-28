"""Task routing: choose the agent for a task that names no primary agent.

Scores each agent by how many of its role keywords appear in the task text,
skips agents whose last probe said they are unavailable, and breaks ties in
favour of the lead agent (claude / Claude Pro).
"""

from __future__ import annotations

import re

from meridian.schemas.enums import AgentHealth, AgentId

KEYWORDS: dict[AgentId, tuple[str, ...]] = {
    AgentId.CLAUDE: (
        "backend", "api", "fastapi", "database", "schema", "migration", "orchestration",
        "scheduler", "mcp", "adapter", "server", "endpoint", "integration", "python",
    ),
    AgentId.GEMINI: (
        "security", "review", "audit", "research", "vulnerability", "validate", "validation",
        "test", "tests", "performance", "benchmark", "token", "optimize", "threat",
    ),
    AgentId.ANTIGRAVITY: (
        "frontend", "ui", "ux", "dashboard", "nextjs", "next.js", "react", "component",
        "css", "tailwind", "page", "layout", "chart", "design",
    ),
}
PREFERENCE = (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY)


def route(text: str, health: dict[AgentId, AgentHealth] | None = None,
          exclude: set[AgentId] | None = None) -> AgentId:
    words = set(re.findall(r"[a-z][a-z0-9.]*", (text or "").lower()))
    health = health or {}
    exclude = exclude or set()
    candidates = [
        a for a in PREFERENCE
        if a not in exclude and health.get(a, AgentHealth.READY) != AgentHealth.UNAVAILABLE
    ]
    if not candidates:
        raise LookupError("no available agent to route to")
    scores = {a: sum(1 for k in KEYWORDS[a] if k in words) for a in candidates}
    best = max(scores.values())
    return next(a for a in candidates if scores[a] == best)
