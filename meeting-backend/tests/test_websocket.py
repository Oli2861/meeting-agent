import json

import pytest
from fastapi.testclient import TestClient

from conftest import FakeTranscriber
from main import create_app


EVENT_ID = "01a1f3b0-e4b9-7516-8815-caf18dec4864"


@pytest.fixture
def app():
    return create_app(FakeTranscriber)


@pytest.fixture
def ws(app):
    with TestClient(app) as client, client.websocket_connect("/agent/ws") as ws:
        yield ws


def test_pcm_frame_is_echoed(ws):
    pcm = bytes(range(200))
    ws.send_bytes(pcm)
    assert ws.receive_bytes() == pcm


def test_odd_length_pcm_is_dropped(ws):
    ws.send_bytes(b"\x01\x02\x03")
    ws.send_bytes(b"\x04\x05")
    assert ws.receive_bytes() == b"\x04\x05"


@pytest.mark.parametrize("state", [1, 2, 3, 4])
def test_lifecycle_event_is_echoed(ws, state):
    event = {"id": EVENT_ID, "type": "teams", "state": state}
    ws.send_text(json.dumps(event))
    assert ws.receive_json() == event


def test_unknown_lifecycle_state_returns_error(ws):
    ws.send_text(json.dumps({"id": EVENT_ID, "type": "teams", "state": 99}))
    assert "error" in ws.receive_json()


def test_invalid_json_returns_error_and_keeps_connection(ws):
    ws.send_text("{not json")
    assert ws.receive_json()["error"].startswith("Invalid JSON")
    ws.send_bytes(b"\x00\x01")
    assert ws.receive_bytes() == b"\x00\x01"


def test_service_error_returns_error_and_keeps_connection(app, ws, monkeypatch):
    async def fail(event):
        raise RuntimeError("boom")

    monkeypatch.setattr(app.state.manager.service, "handle_event", fail)
    ws.send_text(json.dumps({"id": EVENT_ID, "type": "teams", "state": 1}))
    assert ws.receive_json() == {"error": "boom"}
    ws.send_bytes(b"\x00\x01")
    assert ws.receive_bytes() == b"\x00\x01"
