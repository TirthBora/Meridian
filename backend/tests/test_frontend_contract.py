"""Cross-checks the dashboard's API client against the backend (integration branch).

Parses frontend/src/lib/api.ts and frontend/src/lib/types.ts and verifies:
- every call the dashboard makes maps to a real backend route and method, and
  every one except /health requires authentication;
- every response field the dashboard requires exists in the backend schema, and
  any field the backend may return as null is typed nullable in TypeScript;
- every request field the dashboard sends exists in the backend schema (pydantic
  would silently drop it otherwise) and every backend-required field is sent;
- the TypeScript string-literal unions equal the backend enums.
Skipped when the frontend is not present (e.g. on the backend-only branch).
"""

from __future__ import annotations

import re
import types
import typing
from enum import Enum
from pathlib import Path

import pytest
from pydantic import BaseModel

from meridian import schemas
from meridian.schemas import enums

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib"
pytestmark = pytest.mark.skipif(not (FRONTEND / "api.ts").exists(), reason="frontend not in this checkout")

RESPONSES = {
    "HealthResponse": schemas.HealthResponse,
    "AgentSummary": schemas.AgentSummary,
    "TaskSummary": schemas.TaskSummary,
    "ExecutionStep": schemas.ExecutionStepSummary,
    "UsageSummary": schemas.ExecutionUsageSummary,
    "ExecutionSummary": schemas.ExecutionSummary,
    "ExecutionDetail": schemas.ExecutionDetail,
    "ExecutionLogEntry": schemas.ExecutionLogEntry,
    "ReviewFinding": schemas.ReviewFinding,
    "ReviewRecord": schemas.ReviewRecord,
    "AgentAnalytics": schemas.AgentAnalytics,
    "AnalyticsSummary": schemas.AnalyticsSummary,
    "SharedContextEntry": schemas.SharedContextEntry,
    "CreateTaskResponse": schemas.TaskCreateResponse,
}
REQUESTS = {
    "CreateTaskRequest": schemas.TaskCreateRequest,
    "CreateReviewRequest": schemas.ReviewCreateRequest,
    "UpdateReviewRequest": schemas.ReviewUpdateRequest,
    "CreateContextEntryRequest": schemas.SharedContextCreateRequest,
}
ENUMS = {
    "AgentId": enums.AgentId, "AgentHealth": enums.AgentHealth, "ExecutionMode": enums.ExecutionMode,
    "ExecutionStatus": enums.ExecutionStatus, "StepStatus": enums.StepStatus,
    "ReviewDecision": enums.ReviewDecision, "StreamEventType": enums.StreamEventType,
    "CostBasis": enums.CostBasis,
}


def _ts_interfaces() -> dict[str, dict[str, tuple[bool, bool]]]:
    """{interface: {field: (optional, nullable)}}, with `extends` resolved."""
    text = (FRONTEND / "types.ts").read_text(encoding="utf-8")
    raw: dict[str, tuple[str | None, dict[str, tuple[bool, bool]]]] = {}
    for name, parent, body in re.findall(r"export interface (\w+)(?: extends (\w+))? \{(.*?)\n\}", text, re.S):
        fields = {}
        for fname, opt, ftype in re.findall(r"^\s+(\w+)(\?)?: ([^;]+);", body, re.M):
            fields[fname] = (bool(opt), "null" in ftype)
        raw[name] = (parent or None, fields)
    resolved = {}
    for name, (parent, fields) in raw.items():
        merged = dict(raw[parent][1]) if parent else {}
        merged.update(fields)
        resolved[name] = merged
    return resolved


def _ts_unions() -> dict[str, set[str]]:
    text = (FRONTEND / "types.ts").read_text(encoding="utf-8")
    return {name: set(re.findall(r'"([^"]+)"', body))
            for name, body in re.findall(r"export type (\w+) =([^;]+);", text)}


def _nullable(annotation) -> bool:
    origin = typing.get_origin(annotation)
    return origin in (typing.Union, types.UnionType) and type(None) in typing.get_args(annotation)


def _api_calls() -> list[tuple[str, str]]:
    text = (FRONTEND / "api.ts").read_text(encoding="utf-8")
    calls = []
    for path, method in re.findall(r'request<[^>]+>\(\s*[`"]([^`"]+)[`"](?:,\s*\{\s*method:\s*"(\w+)")?', text):
        path = re.sub(r"\$\{(qs)\}$", "", path)
        path = re.sub(r"\$\{\w+\}", "{param}", path)
        calls.append(((method or "GET").upper(), path))
    return calls


def test_api_client_was_parsed():
    assert len(_api_calls()) >= 20


def test_every_dashboard_call_matches_a_backend_route(app):
    # The OpenAPI document is the version-stable route list (FastAPI >= 0.16x keeps
    # included routers nested instead of flattening them into app.routes).
    routes = {
        (method.upper(), re.sub(r"\{\w+\}", "{param}", path))
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert len(routes) >= 20
    missing = [call for call in _api_calls() if call not in routes]
    assert missing == []


async def test_every_dashboard_call_except_health_requires_auth(anon):
    for method, path in _api_calls():
        response = await anon.request(method, path.replace("{param}", "x"), json={})
        if path == "/health":
            assert response.status_code == 200
        else:
            assert response.status_code == 401, (method, path)


@pytest.mark.parametrize("ts_name", sorted(RESPONSES))
def test_response_fields_and_nullability(ts_name):
    model: type[BaseModel] = RESPONSES[ts_name]
    ts_fields = _ts_interfaces()[ts_name]
    problems = []
    for field, (optional, ts_nullable) in ts_fields.items():
        backend = model.model_fields.get(field)
        if backend is None:
            if not optional:
                problems.append(f"{field}: required by dashboard, absent in {model.__name__}")
            continue
        if _nullable(backend.annotation) and not ts_nullable:
            problems.append(f"{field}: backend may return null, TypeScript type is not nullable")
    assert problems == []


@pytest.mark.parametrize("ts_name", sorted(REQUESTS))
def test_request_fields_are_accepted_and_complete(ts_name):
    model: type[BaseModel] = REQUESTS[ts_name]
    ts_fields = _ts_interfaces()[ts_name]
    problems = [f"{f}: sent by dashboard but unknown to {model.__name__} (silently dropped)"
                for f in ts_fields if f not in model.model_fields]
    for name, field in model.model_fields.items():
        if field.is_required() and (name not in ts_fields or ts_fields[name][0]):
            problems.append(f"{name}: required by backend but optional/absent in dashboard")
        if name in ts_fields and ts_fields[name][1] and not _nullable(field.annotation):
            problems.append(f"{name}: dashboard may send null, backend does not accept null")
    assert problems == []


@pytest.mark.parametrize("ts_name", sorted(ENUMS))
def test_string_unions_match_backend_enums(ts_name):
    enum: type[Enum] = ENUMS[ts_name]
    assert _ts_unions()[ts_name] == {e.value for e in enum}
