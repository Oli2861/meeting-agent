"""End-to-end latency tests for a live meeting turn over /agent/ws.

Measures the wall-clock time from the end of a spoken German utterance until the
bot's synthesized PCM reply arrives on the WebSocket, plus a per-stage breakdown
(Smart Turn, Whisper, MeetingAgent, Piper TTS).
"""

import asyncio
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
import pytest
from fastapi.testclient import TestClient
from huggingface_hub import try_to_load_from_cache

from adapters.DspyMeetingAgent import DspyMeetingAgent, ollama_api_base
from adapters.PiperTextToSpeech import VOICE_DE, VOICES_REPO, PiperTextToSpeech
from adapters.SmartTurnDetector import MODEL_FILE, MODEL_REPO, SmartTurnDetector
from domain.Message import Message
from main import _default_whisper_device, create_app, make_piper, make_whisper
from service.audio_utilities import SAMPLE_RATE

# Latency budgets for a live meeting (seconds from end of speech to first reply audio).
# Over ~4 s feels noticeably awkward in a meeting; the audio pipeline alone (without LLM)
# should stay well under half of that so the LLM has room to respond.
MAX_AUDIO_PIPELINE_LATENCY_S = float(os.environ.get("MEETING_MAX_AUDIO_LATENCY_S", "2.0"))
MAX_FULL_MEETING_LATENCY_S = float(os.environ.get("MEETING_MAX_LATENCY_S", "4.0"))
RECEIVE_TIMEOUT_S = max(MAX_FULL_MEETING_LATENCY_S * 3, 15.0)

CHUNK_SECONDS = 0.1  # 100 ms frames, matching typical WebSocket audio streaming
CHUNK_BYTES = int(SAMPLE_RATE * CHUNK_SECONDS) * 2  # 16-bit mono PCM
LEADING_SILENCE = bytes(int(SAMPLE_RATE * 0.2) * 2)
TRAILING_SILENCE = bytes(int(SAMPLE_RATE * 0.5) * 2)  # > 200 ms TurnTracker silence

_WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", _default_whisper_device())
WHISPER_CACHED = isinstance(
    try_to_load_from_cache(
        "mlx-community/whisper-large-v3-turbo"
        if _WHISPER_DEVICE == "mlx"
        else "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "weights.safetensors" if _WHISPER_DEVICE == "mlx" else "model.bin",
    ),
    str,
)
SMART_TURN_CACHED = isinstance(try_to_load_from_cache(MODEL_REPO, MODEL_FILE), str)
PIPER_DE_CACHED = isinstance(
    try_to_load_from_cache(VOICES_REPO, f"{VOICE_DE}.onnx"), str
)
AUDIO_MODELS_READY = WHISPER_CACHED and SMART_TURN_CACHED and PIPER_DE_CACHED


def _ollama_reachable() -> bool:
    url = f"{ollama_api_base()}/models"
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _frame(pcm: bytes, speakers: Optional[List[str]] = None) -> bytes:
    return json.dumps({"speakers": speakers or []}).encode() + b"\r\n\r\n" + pcm


@dataclass
class LatencyRecorder:
    turn_checks_s: List[float] = field(default_factory=list)
    transcriptions_s: List[float] = field(default_factory=list)
    agent_calls_s: List[float] = field(default_factory=list)
    tts_calls_s: List[float] = field(default_factory=list)
    transcripts: List[str] = field(default_factory=list)
    answers: List[Optional[str]] = field(default_factory=list)

    def reset(self) -> None:
        self.turn_checks_s.clear()
        self.transcriptions_s.clear()
        self.agent_calls_s.clear()
        self.tts_calls_s.clear()
        self.transcripts.clear()
        self.answers.clear()

    def summary(self, total_s: float) -> str:
        return (
            f"total={total_s:.2f}s ("
            f"turn_detect={sum(self.turn_checks_s):.2f}s, "
            f"whisper={sum(self.transcriptions_s):.2f}s, "
            f"agent={sum(self.agent_calls_s):.2f}s, "
            f"tts={sum(self.tts_calls_s):.2f}s) "
            f"transcripts={self.transcripts!r} answers={self.answers!r}"
        )


class TimedTranscriber:
    def __init__(self, inner, recorder: LatencyRecorder) -> None:
        self._inner = inner
        self._recorder = recorder

    async def transcribe(self, pcm: np.ndarray) -> str:
        t0 = time.perf_counter()
        text = await self._inner.transcribe(pcm)
        self._recorder.transcriptions_s.append(time.perf_counter() - t0)
        self._recorder.transcripts.append(text)
        return text

    def close(self) -> None:
        self._inner.close()


class TimedTurnDetector:
    def __init__(self, inner, recorder: LatencyRecorder) -> None:
        self._inner = inner
        self._recorder = recorder

    async def probability_complete(self, pcm: np.ndarray) -> float:
        t0 = time.perf_counter()
        prob = await self._inner.probability_complete(pcm)
        self._recorder.turn_checks_s.append(time.perf_counter() - t0)
        return prob


class TimedMeetingAgent:
    def __init__(self, inner, recorder: LatencyRecorder) -> None:
        self._inner = inner
        self._recorder = recorder

    async def should_speak(self, messages: List[Message]) -> bool:
        return await self._inner.should_speak(messages)

    async def __call__(self, messages: List[Message]) -> Optional[str]:
        t0 = time.perf_counter()
        answer = await self._inner(messages)
        self._recorder.agent_calls_s.append(time.perf_counter() - t0)
        self._recorder.answers.append(answer)
        return answer


class TimedTextToSpeech:
    def __init__(self, inner, recorder: LatencyRecorder) -> None:
        self._inner = inner
        self._recorder = recorder

    async def synthesize(self, msg: str) -> bytes:
        t0 = time.perf_counter()
        pcm = await self._inner.synthesize(msg)
        self._recorder.tts_calls_s.append(time.perf_counter() - t0)
        return pcm

    def close(self) -> None:
        self._inner.close()


class InstantGermanAgent:
    """Zero-latency agent stub to isolate the local audio pipeline latency."""

    async def should_speak(self, messages: List[Message]) -> bool:
        return True

    async def __call__(self, messages: List[Message]) -> Optional[str]:
        return "Wir liefern am Freitag."


def _stream_turn_and_measure(ws, speech_pcm: bytes, speaker: str = "Anna") -> tuple[float, bytes]:
    """Stream speech + trailing silence at real-time pace for silence and measure reply latency.

    Latency is measured from the moment the last speech frame is sent until the bot's
    reply PCM frame arrives on the WebSocket (including the 200 ms VAD silence wait).
    """
    ws.send_bytes(_frame(LEADING_SILENCE, []))
    for offset in range(0, len(speech_pcm), CHUNK_BYTES):
        ws.send_bytes(_frame(speech_pcm[offset : offset + CHUNK_BYTES], [speaker]))

    speech_ended_at = time.perf_counter()

    # Pace trailing silence at real-time (100 ms per 100 ms chunk) so VAD silence
    # confirmation reflects the wall-clock pause a human experiences in a meeting.
    with ThreadPoolExecutor(max_workers=1) as pool:
        receive_future = pool.submit(ws.receive_bytes)
        for offset in range(0, len(TRAILING_SILENCE), CHUNK_BYTES):
            time.sleep(CHUNK_SECONDS)
            ws.send_bytes(_frame(TRAILING_SILENCE[offset : offset + CHUNK_BYTES], []))
            if receive_future.done():
                break

        try:
            reply_pcm = receive_future.result(timeout=RECEIVE_TIMEOUT_S)
        except FuturesTimeoutError as exc:
            raise AssertionError(
                f"No audio reply received within {RECEIVE_TIMEOUT_S:.1f}s after speech ended"
            ) from exc

    latency_s = time.perf_counter() - speech_ended_at
    return latency_s, reply_pcm


@pytest.fixture(scope="module")
def german_question_pcm() -> bytes:
    """Synthesize a realistic German meeting question directed at the bot."""
    if not PIPER_DE_CACHED:
        pytest.skip("Piper German voice not in Hugging Face cache")
    tts = PiperTextToSpeech(language="de")
    try:
        return asyncio.run(
            tts.synthesize(
                "Meeting Bot, wir liefern am Freitag. Kannst du kurz bestätigen, wann wir liefern?"
            )
        )
    finally:
        tts.close()


@pytest.mark.skipif(
    not AUDIO_MODELS_READY,
    reason="Cached Whisper, Smart Turn, and Piper German models are required",
)
def test_audio_pipeline_latency_for_meeting(german_question_pcm):
    """Real VAD + Smart Turn + Whisper + Piper over /agent/ws (with instant agent stub)."""
    recorder = LatencyRecorder()
    app = create_app(
        make_transcriber=lambda: TimedTranscriber(make_whisper(), recorder),
        make_turn_detector=lambda: TimedTurnDetector(SmartTurnDetector(), recorder),
        make_meeting_agent=lambda: TimedMeetingAgent(InstantGermanAgent(), recorder),
        make_tts=lambda: TimedTextToSpeech(make_piper(), recorder),
    )

    with TestClient(app) as client:
        # Warmup turn so one-time JIT/MPS/ONNX compilation does not skew meeting latency.
        with client.websocket_connect("/agent/ws") as ws:
            _stream_turn_and_measure(ws, german_question_pcm)

        recorder.reset()
        with client.websocket_connect("/agent/ws") as ws:
            latency_s, reply_pcm = _stream_turn_and_measure(ws, german_question_pcm)

    report = recorder.summary(latency_s)
    print(f"\n[E2E audio pipeline latency] {report}")

    assert len(reply_pcm) > 0, f"Expected synthesized PCM reply; {report}"
    assert recorder.transcripts, f"Expected Whisper to transcribe speech; {report}"
    assert latency_s <= MAX_AUDIO_PIPELINE_LATENCY_S, (
        f"Audio pipeline too slow for a live meeting: {report} "
        f"(budget <= {MAX_AUDIO_PIPELINE_LATENCY_S:.2f}s)"
    )


@pytest.mark.skipif(
    not (AUDIO_MODELS_READY and _ollama_reachable()),
    reason="Requires cached audio models and a running local Ollama server",
)
def test_full_e2e_meeting_latency(german_question_pcm):
    """Full real E2E over /agent/ws: VAD + Smart Turn + Whisper + DspyMeetingAgent + Piper."""
    recorder = LatencyRecorder()
    def make_uncached_agent():
        agent = DspyMeetingAgent()
        agent.lm.cache = False
        return TimedMeetingAgent(agent, recorder)

    app = create_app(
        make_transcriber=lambda: TimedTranscriber(make_whisper(), recorder),
        make_turn_detector=lambda: TimedTurnDetector(SmartTurnDetector(), recorder),
        make_meeting_agent=make_uncached_agent,
        make_tts=lambda: TimedTextToSpeech(make_piper(), recorder),
    )

    with TestClient(app) as client:
        # Warmup turn so model weights are already loaded in memory as in a live meeting.
        with client.websocket_connect("/agent/ws") as ws:
            _stream_turn_and_measure(ws, german_question_pcm)

        recorder.reset()
        with client.websocket_connect("/agent/ws") as ws:
            latency_s, reply_pcm = _stream_turn_and_measure(ws, german_question_pcm)

    report = recorder.summary(latency_s)
    print(f"\n[E2E full meeting latency] {report}")

    assert len(reply_pcm) > 0, f"Expected synthesized PCM reply; {report}"
    assert any(recorder.answers), f"Expected agent to answer; {report}"
    assert latency_s <= MAX_FULL_MEETING_LATENCY_S, (
        f"Full E2E latency too slow for a live meeting: {report} "
        f"(budget <= {MAX_FULL_MEETING_LATENCY_S:.2f}s)"
    )
