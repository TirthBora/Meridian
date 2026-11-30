"""Task analysis and role-aware routing for ``mode="auto"`` (Phase 5.1 / 5.2).

Deterministic and explainable on purpose: no model call is spent to decide
who does the work, and every decision carries its rationale (recorded as a
``decision`` message). The rules follow the agents' responsibilities:

- Claude Pro (``claude``): architecture, backend, integration, main
  implementation, orchestration, refactoring, final synthesis.
- Gemini-backed Claude (``gemini``): research, security analysis,
  independent review, debugging investigation, performance, validation,
  documentation review.

Simple requests get one agent; both agents are used only when the task's
kind or size calls for a second perspective (review, consensus, split work).
Paused agents are never chosen. Routing chooses an agent id, and an agent
id is bound to one CLI profile and provider: routing can never change the
provider or account behind an agent.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

from meridian.schemas.enums import AgentId, ExecutionMode, PermissionProfile

KIND_KEYWORDS: dict[str, tuple[str, ...]] = {
    "security": ("security", "vulnerab", "exploit", "injection", "xss", "csrf", "threat", "cve", "secret",
                 "harden", "attack", "pentest", "sanitiz", "audit"),
    "research": ("research", "investigate", "compare", "evaluate", "survey", "explore options", "find out",
                 "what is the best", "pros and cons", "alternatives", "state of the art"),
    "debugging": ("bug", "debug", "crash", "traceback", "stack trace", "exception", "failing", "fails",
                  "broken", "regression", "error", "doesn't work", "does not work", "flaky"),
    "performance": ("performance", "slow", "latency", "throughput", "profil", "optimi", "memory leak",
                    "benchmark", "speed up"),
    "refactoring": ("refactor", "clean up", "cleanup", "restructure", "rename", "extract", "simplify",
                    "deduplicate", "reorganize"),
    "testing": ("test", "coverage", "pytest", "vitest", "unit test", "integration test", "e2e"),
    "documentation": ("document", "docs", "readme", "docstring", "changelog", "write up", "guide", "adr"),
    "review": ("review", "code review", "second opinion", "check my", "critique"),
    "engineering": ("implement", "build", "add ", "create", "feature", "endpoint", "integrate", "design",
                    "migrate", "support", "wire", "api", "backend", "frontend", "schema", "orchestrat"),
}
DECISION_WORDS = ("should we", "which is better", "decide", "choose between", "trade-off", "tradeoff",
                  "recommend whether", "go or no-go", "versus", " vs ")
COMPLEX_WORDS = ("architecture", "end-to-end", "end to end", "across the", "multiple components", "system-wide",
                 "migration plan", "redesign", "overhaul", "full stack", "full-stack")
FILE_RX = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,6}|[\w-]+\.(?:py|ts|tsx|js|mjs|md|json|yaml|yml|toml|ps1|sql))\b")

# kind -> agent best suited to own it
ROLE_OWNER: dict[str, AgentId] = {
    "security": AgentId.GEMINI, "research": AgentId.GEMINI, "debugging": AgentId.GEMINI,
    "performance": AgentId.GEMINI, "review": AgentId.GEMINI, "testing": AgentId.GEMINI,
    "refactoring": AgentId.CLAUDE, "documentation": AgentId.CLAUDE, "engineering": AgentId.CLAUDE,
}


@dataclass
class TaskAnalysis:
    kind: str
    kinds: list[str]
    complexity: str  # simple | moderate | complex
    mode: ExecutionMode
    primary_agent: AgentId
    reviewer_agent: AgentId | None = None
    target_agents: list[AgentId] = field(default_factory=list)
    revise_after_review: bool = False
    review_rounds: int = 1
    relevant_files: list[str] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["mode"] = self.mode.value
        d["primary_agent"] = self.primary_agent.value
        d["reviewer_agent"] = self.reviewer_agent.value if self.reviewer_agent else None
        d["target_agents"] = [a.value for a in self.target_agents]
        return d


def _kinds(text: str) -> list[str]:
    low = f" {text.lower()} "
    scored = [(sum(low.count(k) for k in words), kind) for kind, words in KIND_KEYWORDS.items()]
    return [kind for score, kind in sorted(scored, key=lambda x: -x[0]) if score > 0]


def _complexity(title: str, prompt: str, kinds: list[str]) -> str:
    text = f"{title}\n{prompt}"
    bullets = len(re.findall(r"^\s*(?:[-*]|\d+[.)])\s+", prompt, re.MULTILINE))
    low = text.lower()
    if len(prompt) > 1500 or bullets >= 5 or any(w in low for w in COMPLEX_WORDS) or len(kinds) >= 4:
        return "complex"
    if len(prompt) < 240 and bullets <= 1 and len(kinds) <= 1:
        return "simple"
    return "moderate"


def relevant_files(text: str, limit: int = 30) -> list[str]:
    seen: list[str] = []
    for m in FILE_RX.finditer(text or ""):
        path = m.group(1).strip("./")
        if path and path not in seen and not path.startswith(("http", "www.")):
            seen.append(path)
    return seen[:limit]


def analyze(
    title: str,
    prompt: str,
    *,
    active_agents: Sequence[AgentId],
    permission_profile: PermissionProfile = PermissionProfile.READ_ONLY,
    preferred_primary: AgentId | None = None,
) -> TaskAnalysis:
    """Chooses mode and agents for a task. ``preferred_primary`` is a user override."""
    active = [a for a in (AgentId.CLAUDE, AgentId.GEMINI) if a in active_agents]
    active += [a for a in active_agents if a not in active]
    if not active:
        raise LookupError("no active agent available")
    text = f"{title}\n{prompt}"
    kinds = _kinds(text) or ["engineering"]
    kind = kinds[0]
    complexity = _complexity(title, prompt, kinds)
    edits = permission_profile == PermissionProfile.WORKSPACE_EDIT
    why: list[str] = [f"classified as {kind} ({', '.join(kinds[:3])}), complexity {complexity}"]

    def pick(agent: AgentId) -> AgentId:
        if agent in active:
            return agent
        why.append(f"{agent.value} is not active; using {active[0].value}")
        return active[0]

    owner = pick(preferred_primary or ROLE_OWNER.get(kind, AgentId.CLAUDE))
    if preferred_primary:
        why.append(f"primary agent {owner.value} chosen by the user (role override)")
    other = next((a for a in active if a != owner), None)
    low = text.lower()
    analysis = TaskAnalysis(kind=kind, kinds=kinds, complexity=complexity, mode=ExecutionMode.SINGLE,
                            primary_agent=owner, relevant_files=relevant_files(text), rationale=why)

    if other is None:
        why.append("only one agent is active: single-agent execution")
        return analysis
    if any(w in low for w in DECISION_WORDS) and len(prompt) >= 80:
        analysis.mode = ExecutionMode.CONSENSUS
        analysis.primary_agent = pick(AgentId.CLAUDE)
        analysis.target_agents = [a for a in (AgentId.CLAUDE, AgentId.GEMINI) if a in active]
        why.append("a decision between options: both agents reason independently, Claude Pro synthesises, "
                   "disagreements stay visible")
        return analysis
    if complexity == "simple":
        why.append(f"simple request: one agent ({owner.value}) is sufficient")
        return analysis
    implementer_kinds = {"engineering", "refactoring", "testing", "documentation", "debugging", "performance"}
    if edits and kind in implementer_kinds:
        implementer = pick(preferred_primary or AgentId.CLAUDE)
        reviewer = next(a for a in active if a != implementer)
        if complexity == "complex" and not preferred_primary:
            analysis.mode = ExecutionMode.COLLABORATIVE
            analysis.primary_agent = implementer
            analysis.target_agents = [implementer, reviewer]
            why.append(f"complex change: {implementer.value} decomposes and integrates, both agents take "
                       "independent subtasks in their own worktrees")
            return analysis
        analysis.mode = ExecutionMode.CROSS_REVIEW
        analysis.primary_agent, analysis.reviewer_agent = implementer, reviewer
        analysis.revise_after_review = True
        analysis.review_rounds = 2 if complexity == "complex" else 1
        why.append(f"{implementer.value} implements, {reviewer.value} reviews independently; the author revises "
                   f"and the reviewer verifies (at most {analysis.review_rounds} round(s))")
        return analysis
    if kind in ("security", "review") or (kind == "research" and complexity == "complex"):
        analysis.mode = ExecutionMode.SINGLE
        analysis.primary_agent = owner
        if complexity == "complex":
            analysis.mode = ExecutionMode.CROSS_REVIEW
            analysis.reviewer_agent = other if owner != other else None
            why.append(f"{owner.value} analyses; {other.value} independently reviews the analysis")
        else:
            why.append(f"{kind} work is {owner.value}'s role; no second agent needed")
        return analysis
    if complexity == "complex":
        analysis.mode = ExecutionMode.COLLABORATIVE
        analysis.primary_agent = pick(AgentId.CLAUDE)
        analysis.target_agents = [a for a in (AgentId.CLAUDE, AgentId.GEMINI) if a in active]
        why.append("complex task: Claude Pro decomposes and synthesises, both agents take subtasks")
        return analysis
    why.append(f"moderate {kind} task: {owner.value} handles it alone")
    return analysis
