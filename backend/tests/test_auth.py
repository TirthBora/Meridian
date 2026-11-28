"""Local API authentication (SEC-02): bearer token, protected routes, browser
cross-origin/CSRF guards, DNS-rebinding host check, token storage and rotation."""

import sys

import httpx
import pytest

from meridian.security.token_store import load_or_create, owner_only, rotate, token_path
from tests.conftest import api_token

PROTECTED = [
    ("GET", "/api/v1/agents", None),
    ("POST", "/api/v1/agents/claude/probe", None),
    ("GET", "/api/v1/tasks", None),
    ("POST", "/api/v1/tasks", {"title": "t", "prompt": "p"}),
    ("GET", "/api/v1/executions", None),
    ("GET", "/api/v1/executions/x", None),
    ("POST", "/api/v1/executions/x/start", None),
    ("POST", "/api/v1/executions/x/pause", None),
    ("POST", "/api/v1/executions/x/resume", None),
    ("POST", "/api/v1/executions/x/cancel", None),
    ("POST", "/api/v1/executions/x/retry", None),
    ("POST", "/api/v1/executions/x/ws-ticket", None),
    ("GET", "/api/v1/executions/x/logs", None),
    ("GET", "/api/v1/executions/x/stream", None),
    ("GET", "/api/v1/reviews", None),
    ("POST", "/api/v1/reviews", {"execution_id": "x", "author_agent": "claude", "reviewer_agent": "gemini"}),
    ("PATCH", "/api/v1/reviews/x", {"decision": "approved"}),
    ("GET", "/api/v1/analytics/summary", None),
    ("GET", "/api/v1/context", None),
    ("POST", "/api/v1/context", {"author_agent": "claude", "topic": "t", "content": "c"}),
]


@pytest.mark.parametrize("method,path,body", PROTECTED)
async def test_every_sensitive_endpoint_rejects_missing_token(anon, method, path, body):
    response = await anon.request(method, path, json=body)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("header", [
    "Bearer wrong-token", "Bearer ", "Basic dXNlcjpwYXNz", "bearer", "Token abc", "",
])
async def test_invalid_credentials_are_rejected(anon, header):
    response = await anon.get("/api/v1/tasks", headers={"Authorization": header})
    assert response.status_code == 401


async def test_valid_token_is_accepted_case_insensitive_scheme(anon, settings):
    token = api_token(settings)
    for scheme in ("Bearer", "bearer", "BEARER"):
        assert (await anon.get("/api/v1/tasks", headers={"Authorization": f"{scheme} {token}"})).status_code == 200


async def test_token_in_query_string_is_not_accepted(anon, settings):
    token = api_token(settings)
    assert (await anon.get(f"/api/v1/tasks?token={token}&access_token={token}")).status_code == 401


async def test_health_is_the_only_public_endpoint(anon):
    body = (await anon.get("/health")).json()
    assert body["status"] == "ok"


async def test_unauthorized_task_creation_creates_nothing(anon, client):
    assert (await anon.post("/api/v1/tasks", json={"title": "t", "prompt": "p"})).status_code == 401
    assert (await client.get("/api/v1/tasks")).json()["total"] == 0


async def test_unauthorized_start_and_cancel_do_not_change_state(anon, client):
    created = (await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "auto_start": False})).json()
    execution_id = created["execution"]["id"]
    assert (await anon.post(f"/api/v1/executions/{execution_id}/start")).status_code == 401
    assert (await anon.post(f"/api/v1/executions/{execution_id}/cancel")).status_code == 401
    assert (await client.get(f"/api/v1/executions/{execution_id}")).json()["status"] == "pending"


async def test_unauthorized_logs_and_context_access(anon, client):
    created = (await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "auto_start": False})).json()
    execution_id = created["execution"]["id"]
    await client.post("/api/v1/context", json={"execution_id": execution_id, "author_agent": "claude",
                                               "topic": "secret-plan", "content": "internal"})
    for path in (f"/api/v1/executions/{execution_id}/logs", f"/api/v1/context?execution_id={execution_id}",
                 f"/api/v1/executions/{execution_id}/stream"):
        response = await anon.get(path)
        assert response.status_code == 401 and "internal" not in response.text


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://localhost:3000.evil.example"])
async def test_cross_origin_browser_requests_are_rejected_even_with_token(client, origin):
    response = await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p"}, headers={"Origin": origin})
    assert response.status_code == 403
    assert (await client.get("/api/v1/tasks")).json()["total"] == 0


async def test_cross_site_fetch_metadata_is_rejected(client):
    response = await client.get("/api/v1/tasks", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


async def test_form_post_csrf_without_token_fails(anon):
    response = await anon.post("/api/v1/tasks", content="title=t&prompt=p",
                               headers={"Content-Type": "application/x-www-form-urlencoded",
                                        "Origin": "http://evil.example"})
    assert response.status_code == 403


async def test_allowed_origin_still_needs_the_token(anon, client):
    headers = {"Origin": "http://localhost:3000"}
    assert (await anon.get("/api/v1/tasks", headers=headers)).status_code == 401
    assert (await client.get("/api/v1/tasks", headers=headers)).status_code == 200


async def test_cors_never_allows_authorization_header(anon):
    preflight = await anon.options("/api/v1/tasks", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization"})
    allowed = preflight.headers.get("access-control-allow-headers", "").lower()
    assert "authorization" not in allowed


async def test_dns_rebinding_host_is_rejected(app, settings):
    headers = {"Authorization": f"Bearer {api_token(settings)}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://attacker.example",
                                 headers=headers) as c:
        assert (await c.get("/api/v1/tasks")).status_code == 400
        assert (await c.get("/health")).status_code == 400


async def test_token_never_appears_in_responses(client, settings):
    token = api_token(settings)
    await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "auto_start": False})
    for path in ("/health", "/api/v1/agents", "/api/v1/tasks", "/api/v1/analytics/summary", "/openapi.json"):
        assert token not in (await client.get(path)).text


async def test_rotation_takes_effect_without_restart(client, anon, settings):
    old = api_token(settings)
    rotate(settings.home)
    new = api_token(settings)
    assert new != old
    assert (await anon.get("/api/v1/tasks", headers={"Authorization": f"Bearer {old}"})).status_code == 401
    assert (await anon.get("/api/v1/tasks", headers={"Authorization": f"Bearer {new}"})).status_code == 200


def test_token_file_is_owner_only_and_regenerated_if_deleted(tmp_path):
    token = load_or_create(tmp_path)
    path = token_path(tmp_path)
    assert len(token) >= 40 and owner_only(path) and owner_only(path.parent)
    path.unlink()
    assert load_or_create(tmp_path) != token


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ACL repair")
def test_loosened_acl_is_repaired_on_load(tmp_path):
    import subprocess

    load_or_create(tmp_path)
    path = token_path(tmp_path)
    subprocess.run(["icacls", str(path), "/grant", "*S-1-1-0:R"], capture_output=True, check=True)
    assert not owner_only(path)
    load_or_create(tmp_path)
    assert owner_only(path)


def test_malformed_token_file_fails_closed(tmp_path, monkeypatch):
    from meridian.api.auth import ApiTokenAuth

    auth = ApiTokenAuth(tmp_path)
    auth.initialize()
    token = api_token_from(tmp_path)
    token_path(tmp_path).write_text("short")
    assert not auth.verify(token) and not auth.verify("short")


def api_token_from(home):
    from meridian.security.token_store import read_token

    return read_token(token_path(home))


def test_wildcard_origin_configuration_is_refused(settings, registry):
    from meridian.main import create_app

    settings.cors_origins = ["*"]
    with pytest.raises(ValueError, match="wildcards are not allowed"):
        create_app(settings, registry)
