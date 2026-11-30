"""Tests for Human-in-the-Loop Approval Gates (Mission Section 8)."""

import pytest

from meridian.schemas.enums import AgentId, ApprovalStatus


async def test_approval_creation_and_resolution(client):
    # 1. Create an approval request for a sensitive action
    req_payload = {
        "operation_type": "git_merge",
        "description": "Merge branch feature/auth into develop",
        "requested_by_agent": "claude",
        "target_resource": "git:develop",
    }
    create_res = await client.post("/api/v1/approvals", json=req_payload)
    assert create_res.status_code == 201
    record = create_res.json()
    assert record["status"] == "pending"
    assert record["operation_type"] == "git_merge"
    assert record["requested_by_agent"] == "claude"
    approval_id = record["id"]

    # 2. List pending approvals
    list_res = await client.get("/api/v1/approvals?status=pending")
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["pending_count"] >= 1
    assert any(a["id"] == approval_id for a in list_data["approvals"])

    # 3. Retrieve single approval detail
    get_res = await client.get(f"/api/v1/approvals/{approval_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == approval_id

    # 4. Resolve approval with an approved decision
    decision_payload = {
        "decision": "approved",
        "note": "Operator reviewed diff and confirmed clean merge.",
    }
    resolve_res = await client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json=decision_payload,
    )
    assert resolve_res.status_code == 200
    resolved = resolve_res.json()
    assert resolved["status"] == "approved"
    assert resolved["resolved_at"] is not None
    assert "clean merge" in resolved["decision_note"]

    # 5. Resolving an already resolved approval raises 409 Conflict
    re_resolve = await client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "rejected"},
    )
    assert re_resolve.status_code == 409


async def test_approval_requires_auth(anon):
    # Unauthenticated requests to /api/v1/approvals return 401
    res = await anon.get("/api/v1/approvals")
    assert res.status_code == 401

    post_res = await anon.post(
        "/api/v1/approvals",
        json={
            "operation_type": "destructive",
            "description": "Delete workspace",
            "requested_by_agent": "claude",
            "target_resource": "/tmp/x",
        },
    )
    assert post_res.status_code == 401
