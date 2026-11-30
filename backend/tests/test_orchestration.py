"""Planning, routing, prompt compaction and review parsing (no processes)."""

import pytest

from meridian.orchestration.decomposer import PlanError, plan
from meridian.orchestration.prompts import PRIOR_OUTPUT_CHARS, build_step_prompt
from meridian.orchestration.review_parser import parse_review
from meridian.orchestration.router import route
from meridian.schemas.enums import AgentHealth, AgentId, ExecutionMode, ReviewDecision, StepType

A = AgentId


def test_cross_review_defaults_to_independent_reviewer():
    for author in A:
        steps = plan(ExecutionMode.CROSS_REVIEW, author)
        assert steps[1].step_type == StepType.REVIEW and steps[1].agent_id != author
        assert steps[1].depends_on == [1]


def test_cross_review_rejects_self_review():
    with pytest.raises(PlanError):
        plan(ExecutionMode.CROSS_REVIEW, A.CLAUDE, A.CLAUDE)


def test_parallel_steps_are_independent_and_unique():
    steps = plan(ExecutionMode.PARALLEL)
    assert {s.agent_id for s in steps} == set(A) and all(not s.depends_on for s in steps)
    with pytest.raises(PlanError):
        plan(ExecutionMode.PARALLEL, target_agents=[A.CLAUDE, A.CLAUDE])


def test_pipeline_is_sequential():
    steps = plan(ExecutionMode.PIPELINE, target_agents=[A.GEMINI, A.CLAUDE])
    assert [(s.agent_id, s.depends_on) for s in steps] == [(A.GEMINI, []), (A.CLAUDE, [1])]


def test_consensus_synthesizes_after_all():
    steps = plan(ExecutionMode.CONSENSUS)
    assert steps[-1].step_type == StepType.SYNTHESIZE and steps[-1].depends_on == [1, 2, 3]


def test_router_uses_role_keywords_and_health():
    assert route("Build the dashboard page component") == A.ANTIGRAVITY
    assert route("security audit of token handling") == A.GEMINI
    assert route("add a FastAPI endpoint") == A.CLAUDE
    assert route("something vague") == A.CLAUDE
    assert route("dashboard page", {A.ANTIGRAVITY: AgentHealth.UNAVAILABLE}) != A.ANTIGRAVITY
    with pytest.raises(LookupError):
        route("x", {a: AgentHealth.UNAVAILABLE for a in A})


@pytest.mark.parametrize("text,decision", [
    ("APPROVED\n- [info] fine", ReviewDecision.APPROVED),
    ("**CHANGES_REQUESTED**\n- [error] bug at a.py:3", ReviewDecision.CHANGES_REQUESTED),
    ("Rejected", ReviewDecision.REJECTED),
    ("Looks good to me, approve", ReviewDecision.PENDING),
    ("There is an issue but overall verified", ReviewDecision.PENDING),
    ("", ReviewDecision.PENDING),
])
def test_review_verdict_requires_explicit_first_line(text, decision):
    assert parse_review(text)[0] == decision


def test_review_findings_with_locations():
    _, findings = parse_review("CHANGES_REQUESTED\n- [error] unchecked input at api/tasks.py:42\n- [info] ok\nprose")
    assert [(f.severity, f.file, f.line) for f in findings] == [("high", "api/tasks.py", 42), ("info", None, None)]


def test_review_severity_scale_details_and_resolutions():
    from meridian.orchestration.review_parser import parse_resolutions

    decision, findings = parse_review("\n".join([
        "CHANGES_REQUESTED",
        "- [CRITICAL] token logged at app/log.py:9",
        "  Evidence: log line 9 prints it",
        "  Impact: credential leak",
        "  Reproduction: run x",
        "  Recommendation: redact",
        "- [LOW] naming",
        "- [INFORMATIONAL] fyi",
    ]))
    assert decision.value == "changes_requested"
    assert [f.severity for f in findings] == ["critical", "low", "info"]
    assert findings[0].impact == "credential leak" and findings[0].recommendation == "redact"
    assert findings[0].evidence and findings[0].reproduction == "run x"
    res = parse_resolutions("\n".join([
        "ACCEPTED: finding 1 - real", "REJECTED: finding 2 - false positive", "- FIXED finding #1",
        "RESOLVED: finding 3"]))
    assert res == {1: ("fixed", ""), 2: ("rejected", "false positive"), 3: ("verified", "")}


def test_prompts_clip_prior_output_and_add_review_instructions():
    huge = "x" * (PRIOR_OUTPUT_CHARS * 3)
    prompt = build_step_prompt(agent_id=A.GEMINI, step_type=StepType.REVIEW, task_title="t", task_prompt="p",
                               prior=[(A.CLAUDE, huge)], context_notes=[("claude", "api", "note")])
    assert len(prompt) < PRIOR_OUTPUT_CHARS + 2000
    assert "clipped by Meridian" in prompt and "verdict word" in prompt and "claude/api: note" in prompt
