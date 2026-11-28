import json

import pytest
from fastapi.testclient import TestClient

from conftest import (
    FakeMeetingAgent,
    FakeTextToSpeech,
    FakeTranscriber,
    FakeTurnDetector,
)
from main import create_app

EVENT_ID = "01a1f3b0-e4b9-7516-8815-caf18dec4864"


@pytest.fixture
def app():
    return create_app(FakeTranscriber, FakeTurnDetector, FakeMeetingAgent, FakeTextToSpeech)


@pytest.fixture
def ws(app):
    with TestClient(app) as client, client.websocket_connect("/agent/ws") as ws:
        yield ws


def frame(pcm: bytes, speakers: list[str] | None = None) -> bytes:
    """Binary frame as the client sends it: JSON header, blank line, PCM."""
    return json.dumps({"speakers": speakers or []}).encode() + b"\r\n\r\n" + pcm


def send_and_confirm(ws, payload: bytes) -> dict:
    """Send a binary frame, then an event; returns the first message the backend sends back.

    The event always gets an answer, so the test can't hang waiting for audio that never comes."""
    event = {"id": EVENT_ID, "type": "teams", "state": 1}
    ws.send_bytes(payload)
    ws.send_text(json.dumps(event))
    reply = ws.receive()
    assert reply.get("text") is not None, f"expected the event reply, got {reply}"
    assert json.loads(reply["text"]) == event
    return reply


def session_audio_end(app) -> int:
    return app.state.manager.connections[0].session.speech_segmenter.audio.last


def test_pcm_frame_is_processed_but_not_echoed(app, ws):
    send_and_confirm(ws, frame(bytes(range(200)), ["Anna"]))
    assert session_audio_end(app) == 100  # 200 bytes = 100 int16 samples


def test_odd_length_pcm_is_dropped(app, ws, caplog):
    send_and_confirm(ws, frame(b"\x01\x02\x03"))
    assert session_audio_end(app) == 0
    assert "Dropping odd-length PCM chunk" in caplog.text


def test_frame_without_header_is_dropped_and_connection_kept(app, ws):
    send_and_confirm(ws, bytes(range(200)))
    assert session_audio_end(app) == 0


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
    send_and_confirm(ws, frame(b"\x00\x01"))


def test_service_error_returns_error_and_keeps_connection(app, ws, monkeypatch):
    async def fail(event):
        raise RuntimeError("boom")

    monkeypatch.setattr(app.state.manager.service, "handle_event", fail)
    ws.send_text(json.dumps({"id": EVENT_ID, "type": "teams", "state": 1}))
    assert ws.receive_json() == {"error": "boom"}
    ws.send_bytes(frame(b"\x00\x01"))
    ws.send_text("{not json")  # answered by the router, so it confirms the frame was handled
    assert ws.receive_json()["error"].startswith("Invalid JSON")
    assert session_audio_end(app) == 1
