"""Agent routing engine matching task capabilities and constraints to optimal agents."""

from __future__ import annotations

from typing import Dict, List, Optional

from meridian.schemas.enums import AgentHealth, AgentId


class AgentRouter:
    """Routes execution steps to the most suitable available agent."""

    # Default capability mappings
    AGENT_CAPABILITIES: Dict[AgentId, List[str]] = {
        AgentId.CLAUDE: ["backend", "orchestration", "code", "refactor", "database", "mcp"],
        AgentId.GEMINI: ["security", "research", "testing", "review", "validation", "performance"],
        AgentId.ANTIGRAVITY: ["frontend", "dashboard", "ui", "ux", "visual", "client"],
    }

    def route_step(
        self,
        required_capabilities: List[str],
        suggested_agent: Optional[AgentId] = None,
        exclude_agent: Optional[AgentId] = None,
        agent_health: Optional[Dict[AgentId, AgentHealth]] = None,
    ) -> AgentId:
        """Select the best agent for a step based on capabilities, suggestions, and health."""
        health_map = agent_health or {}

        # 1. If explicit suggested agent provided and not excluded and healthy, use it
        if suggested_agent and suggested_agent != exclude_agent:
            status = health_map.get(suggested_agent, AgentHealth.READY)
            if status in (AgentHealth.READY, AgentHealth.BUSY):
                return suggested_agent

        # 2. Score candidate agents based on capability overlap
        candidate_scores: Dict[AgentId, int] = {}
        for agent_id, caps in self.AGENT_CAPABILITIES.items():
            if agent_id == exclude_agent:
                continue

            status = health_map.get(agent_id, AgentHealth.READY)
            if status == AgentHealth.UNAVAILABLE:
                continue

            overlap = set(required_capabilities) & set(caps)
            score = len(overlap) * 10
            if status == AgentHealth.READY:
                score += 5

            candidate_scores[agent_id] = score

        if candidate_scores:
            # Pick highest score
            best_agent = max(candidate_scores.items(), key=lambda item: item[1])[0]
            return best_agent

        # 3. Default fallback
        fallbacks = [AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY]
        for fb in fallbacks:
            if fb != exclude_agent:
                return fb

        return AgentId.CLAUDE
