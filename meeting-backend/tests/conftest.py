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


@pytest.fixture
def hello_pcm() -> bytes:
    with wave.open(str(HELLO_WAV), "rb") as w:
        return w.readframes(w.getnframes())
