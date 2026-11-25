import wave
from pathlib import Path

import numpy as np
import pytest

HELLO_WAV = Path(__file__).parents[2] / "meeting-client" / "hello.wav"


class FakeTranscriber:
    def __init__(self) -> None:
        self.calls: list[np.ndarray] = []

    async def transcribe(self, pcm: np.ndarray) -> str:
        self.calls.append(pcm)
        return f"{len(pcm)} samples"

    def close(self) -> None:
        pass


class FakeTurnDetector:
    """Answers every turn check with a fixed probability of the turn being complete."""

    def __init__(self, probability: float = 1.0) -> None:
        self.probability = probability
        self.calls: list[np.ndarray] = []

    async def probability_complete(self, pcm: np.ndarray) -> float:
        self.calls.append(pcm)
        return self.probability


class FakeMeetingAgent:
    """Answers every turn with a fixed reply; None means the bot stays silent."""

    def __init__(self, answer: str | None = None) -> None:
        self.answer = answer
        self.calls: list[list] = []

    async def should_speak(self, transcripts: list) -> bool:
        return self.answer is not None

    async def __call__(self, transcripts: list) -> str | None:
        self.calls.append(transcripts)
        return self.answer


@pytest.fixture
def hello_pcm() -> bytes:
    with wave.open(str(HELLO_WAV), "rb") as w:
        return w.readframes(w.getnframes())
