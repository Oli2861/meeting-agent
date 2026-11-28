import asyncio
from dataclasses import dataclass

import numpy as np
import pytest
from huggingface_hub import try_to_load_from_cache

from adapters.PiperTextToSpeech import (
    VOICE_DE,
    VOICES_REPO,
    PiperTextToSpeech,
    to_sample_rate,
)

MODEL = try_to_load_from_cache(VOICES_REPO, f"{VOICE_DE}.onnx")


@dataclass
class FakeChunk:
    sample_rate: int
    audio_int16_array: np.ndarray


class FakeVoice:
    """One chunk per sentence, 0.5 s each, like Piper's medium voices at 22.05 kHz."""

    def synthesize(self, text: str):
        for _ in filter(None, text.split(".")):
            yield FakeChunk(22050, np.full(11025, 1000, dtype=np.int16))


@pytest.fixture
def tts(monkeypatch):
    """PiperTextToSpeech with a fake voice, so these tests need no model file."""
    monkeypatch.setattr("adapters.PiperTextToSpeech.PiperVoice.load", lambda path: FakeVoice())
    return PiperTextToSpeech("unused.onnx")


def test_sentences_are_joined_at_16_khz(tts):
    pcm = np.frombuffer(asyncio.run(tts.synthesize("Hello. We ship on Friday.")), dtype=np.int16)
    assert len(pcm) == 2 * 8000
    assert abs(int(pcm[4000]) - 1000) < 10  # level kept away from the edges


def test_empty_text_gives_no_audio(tts):
    assert asyncio.run(tts.synthesize("")) == b""


def test_16_khz_audio_is_not_resampled():
    pcm = np.arange(100, dtype=np.int16)
    assert to_sample_rate(pcm, 16000) is pcm


@pytest.mark.skipif(MODEL is None, reason="Piper voice not in the Hugging Face cache")
def test_real_voice_speaks_about_a_second_per_short_sentence():
    pcm = asyncio.run(PiperTextToSpeech(str(MODEL)).synthesize("Wir liefern am Freitag."))
    seconds = len(pcm) / 2 / 16000
    assert 0.5 < seconds < 3
