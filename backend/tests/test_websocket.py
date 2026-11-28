"""Live WebSocket streaming of a running execution (real app, fake CLIs)."""

from fastapi.testclient import TestClient

from meridian.main import create_app


def test_websocket_streams_live_frames_until_terminal(settings, registry):
    app = create_app(settings, registry)
    with TestClient(app) as client:
        created = client.post("/api/v1/tasks", json={"title": "t", "prompt": "hello", "mode": "cross_review",
                                                     "primary_agent": "antigravity", "auto_start": False}).json()
        execution_id = created["execution"]["id"]
        with client.websocket_connect(f"/ws/executions/{execution_id}") as ws:
            first = ws.receive_json()
            assert first["type"] == "execution_status" and first["payload"]["status"] == "pending"
            assert client.post(f"/api/v1/executions/{execution_id}/start").status_code == 200
            frames = []
            while True:
                frame = ws.receive_json()
                frames.append(frame)
                if frame["type"] == "execution_status" and frame["payload"]["status"] in ("completed", "failed", "cancelled"):
                    break
        kinds = {f["type"] for f in frames}
        assert {"log", "step_update", "execution_status"} <= kinds
        assert frames[-1]["payload"]["status"] == "completed"
        seqs = [f["payload"]["seq"] for f in frames if f["type"] == "log"]
        assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))
        steps = [f["payload"] for f in frames if f["type"] == "step_update"]
        assert {s["agent_id"] for s in steps} == {"antigravity", "gemini"}


def test_websocket_unknown_execution_is_closed(settings, registry):
    app = create_app(settings, registry)
    with TestClient(app) as client:
        try:
            with client.websocket_connect("/ws/executions/nope") as ws:
                ws.receive_json()
            raised = False
        except Exception:  # noqa: BLE001 - starlette raises WebSocketDisconnect(4404)
            raised = True
        assert raised
