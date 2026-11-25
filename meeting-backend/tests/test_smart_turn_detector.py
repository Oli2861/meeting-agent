import asyncio

import numpy as np
import pytest
from huggingface_hub import try_to_load_from_cache

from adapters.SmartTurnDetector import MODEL_FILE, MODEL_REPO, SmartTurnDetector

WINDOW = 8 * 16000
MODEL = try_to_load_from_cache(MODEL_REPO, MODEL_FILE)


class FakeSession:
    def __init__(self, probability: float = 0.9) -> None:
        self.probability = probability
        self.inputs: list[np.ndarray] = []

    def run(self, _outputs, feeds):
        self.inputs.append(feeds["input_features"])
        return [np.array([[self.probability]], dtype=np.float32)]


@pytest.fixture
def detector(monkeypatch):
    """SmartTurnDetector with a fake ONNX session, so these tests need no model file."""
    monkeypatch.setattr(SmartTurnDetector, "_build_session", lambda self, path: FakeSession())
    return SmartTurnDetector("unused.onnx")


def test_long_input_keeps_the_last_8_seconds(detector):
    pcm = np.arange(10 * 16000, dtype=np.int64).astype(np.int16)
    window = detector._get_last_seconds(pcm)
    assert len(window) == WINDOW
    assert np.array_equal(window, pcm[-WINDOW:])


def test_short_input_is_zero_padded_at_the_front(detector):
    pcm = np.full(3 * 16000, 7, dtype=np.int16)
    window = detector._get_last_seconds(pcm)
    assert len(window) == WINDOW
    assert not window[: 5 * 16000].any()
    assert (window[5 * 16000 :] == 7).all()


def test_model_gets_features_of_the_last_8_seconds(detector, monkeypatch):
    seen = []
    original = detector.features

    def spy(audio, **kwargs):
        seen.append(audio)
        return original(audio, **kwargs)

    monkeypatch.setattr(detector, "features", spy)
    pcm = np.arange(10 * 16000, dtype=np.int64).astype(np.int16)
    asyncio.run(detector.probability_complete(pcm))

    (audio,) = seen
    assert len(audio) == WINDOW
    assert np.allclose(audio, pcm[-WINDOW:].astype(np.float32) / 32768)


def test_returns_the_model_probability(detector):
    probability = asyncio.run(detector.probability_complete(np.zeros(16000, dtype=np.int16)))
    assert probability == pytest.approx(0.9)
    assert detector.session.inputs[0].shape == (1, 80, 800)


real_model = pytest.mark.skipif(
    not isinstance(MODEL, str), reason="Smart Turn model not cached (hf pipecat-ai/smart-turn-v3)"
)


@pytest.fixture(scope="module")
def smart_turn():
    return SmartTurnDetector()


PAUSE = np.zeros(int(0.2 * 16000), dtype=np.int16)  # Smart Turn runs after a 0.2 s VAD pause


@real_model
def test_finished_sentence_is_complete(smart_turn, hello_pcm):
    full = np.frombuffer(hello_pcm, dtype="<i2")  # "Hi, I'm the meeting bot. I can hear you."
    assert asyncio.run(smart_turn.probability_complete(np.concatenate([full, PAUSE]))) > 0.5


@real_model
def test_sentence_cut_mid_phrase_is_incomplete(smart_turn, hello_pcm):
    cut = np.frombuffer(hello_pcm, dtype="<i2")[: int(1.9 * 16000)]  # stops after "... I can"
    assert asyncio.run(smart_turn.probability_complete(np.concatenate([cut, PAUSE]))) < 0.5
