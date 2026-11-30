"""Tests for Collaborative mode, Individual mode, and structured communication."""

import pytest

from meridian.adapters.claude_code import ClaudeCodeAdapter
from meridian.orchestration.decomposer import PlannedStep, plan
from meridian.schemas.enums import AgentId, ExecutionMode, MessageType, StepType


def test_collaborative_mode_step_graph():
    steps = plan(ExecutionMode.COLLABORATIVE, primary_agent=AgentId.CLAUDE, active_agents=(AgentId.CLAUDE, AgentId.GEMINI))
    assert len(steps) == 4
    # Step 1: Claude Pro plans architecture
    assert steps[0].order == 1
    assert steps[0].agent_id == AgentId.CLAUDE
    assert steps[0].step_type == StepType.PLAN
    assert steps[0].depends_on == []

    # Step 2: Claude Pro executes its part
    assert steps[1].order == 2
    assert steps[1].agent_id == AgentId.CLAUDE
    assert steps[1].step_type == StepType.EXECUTE
    assert steps[1].depends_on == [1]

    # Step 3: Gemini researches/validates
    assert steps[2].order == 3
    assert steps[2].agent_id == AgentId.GEMINI
    assert steps[2].step_type == StepType.EXECUTE
    assert steps[2].depends_on == [1]

    # Step 4: Claude Pro reviews and synthesizes
    assert steps[3].order == 4
    assert steps[3].agent_id == AgentId.CLAUDE
    assert steps[3].step_type == StepType.SYNTHESIZE
    assert steps[3].depends_on == [2, 3]


def test_individual_mode_step_graph():
    steps = plan(ExecutionMode.INDIVIDUAL, primary_agent=AgentId.GEMINI)
    assert len(steps) == 1
    assert steps[0].order == 1
    assert steps[0].agent_id == AgentId.GEMINI
    assert steps[0].step_type == StepType.EXECUTE


def test_session_id_passed_to_claude_build_args(settings):
    from tests.conftest import FakeClaudePro, make_fake

    adapter = make_fake(FakeClaudePro, settings)
    # Without session_id
    args_fresh = adapter.build_args("fix bugs")
    assert "--resume" not in args_fresh

    # With session_id
    args_resume = adapter.build_args("fix bugs", session_id="sess-1234-uuid")
    assert "--resume" in args_resume
    resume_idx = args_resume.index("--resume")
    assert args_resume[resume_idx + 1] == "sess-1234-uuid"


async def test_structured_message_bus_roundtrip(client):
    payload = {
        "execution_id": None,
        "task_id": "task-abc",
        "author_agent": "claude",
        "recipient_agent": "gemini",
        "message_type": "TASK_ASSIGNMENT",
        "topic": "security-audit",
        "content": "Please verify environment isolation in backend/meridian/security.",
        "related_files": ["backend/meridian/security/env_sanitizer.py"],
        "status": "ASSIGNED",
    }
    create_res = await client.post("/api/v1/context", json=payload)
    assert create_res.status_code == 201
    entry = create_res.json()

    assert entry["task_id"] == "task-abc"
    assert entry["author_agent"] == "claude"
    assert entry["recipient_agent"] == "gemini"
    assert entry["message_type"] == "TASK_ASSIGNMENT"
    assert entry["related_files"] == ["backend/meridian/security/env_sanitizer.py"]
    assert entry["status"] == "ASSIGNED"
    assert "environment isolation" in entry["content"]

    # Retrieve from list
    list_res = await client.get("/api/v1/context?limit=5")
    assert list_res.status_code == 200
    entries = list_res.json()["entries"]
    found = next((e for e in entries if e["id"] == entry["id"]), None)
    assert found is not None
    assert found["message_type"] == "TASK_ASSIGNMENT"
    assert found["recipient_agent"] == "gemini"
