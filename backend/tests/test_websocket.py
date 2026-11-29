"""WebSocket streaming and its security (SEC-01): Origin allow-list and
single-use, execution-bound tickets carried in Sec-WebSocket-Protocol."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from meridian.api.tickets import PROTOCOL, TICKET_PREFIX
from meridian.main import create_app
from tests.conftest import api_token

GOOD_ORIGIN = "http://localhost:3000"


@pytest.fixture
def tc(settings, registry):
    app = create_app(settings, registry)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {api_token(settings)}"
        yield client


def _execution(tc, **body) -> str:
    payload = {"title": "t", "prompt": "hello", "mode": "single", "auto_start": False, **body}
    return tc.post("/api/v1/tasks", json=payload).json()["execution"]["id"]


def _ticket(tc, execution_id) -> str:
    response = tc.post(f"/api/v1/executions/{execution_id}/ws-ticket")
    assert response.status_code == 200
    return response.json()["ticket"]


def _connect(tc, execution_id, *, origin=GOOD_ORIGIN, ticket=None, protocols=None):
    headers = {} if origin is None else {"origin": origin}
    if protocols is None:
        protocols = [PROTOCOL] + ([TICKET_PREFIX + ticket] if ticket else [])
    return tc.websocket_connect(f"/ws/executions/{execution_id}", headers=headers, subprotocols=protocols)


def _rejected_code(tc, execution_id, **kwargs) -> int:
    with pytest.raises(WebSocketDisconnect) as info:
        with _connect(tc, execution_id, **kwargs) as ws:
            ws.receive_json()
    return info.value.code


def test_websocket_streams_live_frames_until_terminal(tc):
    execution_id = _execution(tc, mode="cross_review", primary_agent="antigravity")
    with _connect(tc, execution_id, ticket=_ticket(tc, execution_id)) as ws:
        assert ws.accepted_subprotocol == PROTOCOL
        first = ws.receive_json()
        assert first["type"] == "execution_status" and first["payload"]["status"] == "pending"
        assert tc.post(f"/api/v1/executions/{execution_id}/start").status_code == 200
        frames = []
        while True:
            frame = ws.receive_json()
            frames.append(frame)
            if frame["type"] == "execution_status" and frame["payload"]["status"] in ("completed", "failed", "cancelled"):
                break
    assert {"log", "step_update", "execution_status"} <= {f["type"] for f in frames}
    assert frames[-1]["payload"]["status"] == "completed"
    seqs = [f["payload"]["seq"] for f in frames if f["type"] == "log"]
    assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))
    assert {f["payload"]["agent_id"] for f in frames if f["type"] == "step_update"} == {"antigravity", "gemini"}


@pytest.mark.parametrize("origin", ["http://127.0.0.1:3000", "HTTP://LOCALHOST:3000", "http://localhost:3000/"])
def test_allowed_origin_variants_are_accepted(tc, origin):
    execution_id = _execution(tc)
    with _connect(tc, execution_id, origin=origin, ticket=_ticket(tc, execution_id)) as ws:
        assert ws.receive_json()["type"] == "execution_status"


@pytest.mark.parametrize("origin", [
    "http://evil.example", "http://localhost:3000.evil.example", "https://localhost:3000",
    "http://localhost:3001", "null", "file://", "http://user:pw@localhost:3000",
    "http://localhost:3000/path", "not a url", "http://*.localhost:3000", "",
])
def test_untrusted_or_malformed_origins_are_rejected_before_accept(tc, origin):
    execution_id = _execution(tc)
    ticket = _ticket(tc, execution_id)
    assert _rejected_code(tc, execution_id, origin=origin, ticket=ticket) == 4403


def test_missing_origin_is_rejected(tc):
    execution_id = _execution(tc)
    assert _rejected_code(tc, execution_id, origin=None, ticket=_ticket(tc, execution_id)) == 4403


def test_origin_check_precedes_ticket_consumption(tc):
    execution_id = _execution(tc)
    ticket = _ticket(tc, execution_id)
    assert _rejected_code(tc, execution_id, origin="http://evil.example", ticket=ticket) == 4403
    with _connect(tc, execution_id, ticket=ticket) as ws:  # still usable from the real origin
        ws.receive_json()


def test_missing_ticket_is_rejected(tc):
    assert _rejected_code(tc, _execution(tc), protocols=[PROTOCOL]) == 4401
    assert _rejected_code(tc, _execution(tc), protocols=[]) == 4401


def test_invalid_ticket_is_rejected(tc):
    assert _rejected_code(tc, _execution(tc), ticket="forged-ticket-value") == 4401


def test_ticket_requires_the_protocol_marker(tc):
    execution_id = _execution(tc)
    assert _rejected_code(tc, execution_id, protocols=[TICKET_PREFIX + _ticket(tc, execution_id)]) == 4401


def test_ticket_is_single_use(tc):
    execution_id = _execution(tc)
    ticket = _ticket(tc, execution_id)
    with _connect(tc, execution_id, ticket=ticket) as ws:
        ws.receive_json()
    assert _rejected_code(tc, execution_id, ticket=ticket) == 4401


def test_ticket_is_bound_to_its_execution(tc):
    first, second = _execution(tc), _execution(tc)
    assert _rejected_code(tc, second, ticket=_ticket(tc, first)) == 4401


def test_expired_ticket_is_rejected(tc, monkeypatch):
    execution_id = _execution(tc)
    ticket = _ticket(tc, execution_id)
    import time as real_time

    later = real_time.monotonic() + 3600
    monkeypatch.setattr("meridian.api.tickets.time.monotonic", lambda: later)
    assert _rejected_code(tc, execution_id, ticket=ticket) == 4401


def test_long_lived_token_in_url_is_not_accepted(tc):
    execution_id = _execution(tc)
    token = tc.headers["Authorization"].split()[1]
    with pytest.raises(WebSocketDisconnect) as info:
        with tc.websocket_connect(f"/ws/executions/{execution_id}?token={token}&ticket={token}",
                                  headers={"origin": GOOD_ORIGIN}, subprotocols=[PROTOCOL]) as ws:
            ws.receive_json()
    assert info.value.code == 4401


def test_ticket_endpoint_requires_auth_and_known_execution(tc):
    execution_id = _execution(tc)
    anonymous = tc.post(f"/api/v1/executions/{execution_id}/ws-ticket", headers={"Authorization": ""})
    assert anonymous.status_code == 401
    assert tc.post("/api/v1/executions/nope/ws-ticket").status_code == 404
    body = tc.post(f"/api/v1/executions/{execution_id}/ws-ticket").json()
    assert body["expires_in"] == 60 and body["subprotocols"][0] == PROTOCOL
    assert tc.headers["Authorization"].split()[1] not in str(body)  # never echoes the API token


def test_unknown_execution_with_matching_ticket_is_rejected(tc):
    state = tc.app.state.meridian
    ticket = state.tickets.issue("ghost")
    assert _rejected_code(tc, "ghost", ticket=ticket) == 4404
