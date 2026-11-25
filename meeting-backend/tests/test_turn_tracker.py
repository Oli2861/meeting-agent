import numpy as np

from domain.SpeakerSegment import SpeakerSegment
from service.AudioBuffer import AudioBuffer
from service.SpeakerTimeline import SpeakerTimeline
from service.StreamingVad import VadEvent
from service.TurnTracker import FALLBACK_SILENCE, PRE_SPEECH, TurnTracker

SR = 16000
FRAME = 1600  # 100 ms, as the client sends


def at(position: int) -> np.int16:
    """The sample value Stream writes at a stream position (wraps like int16)."""
    return np.array(position, dtype=np.int64).astype(np.int16)


class ScriptedVad:
    """Emits each scripted event once the stream has reached its sample position."""

    def __init__(self, *events: tuple[str, float]) -> None:
        self.events = [VadEvent(kind=kind, sample=int(seconds * SR)) for kind, seconds in events]
        self.fed = 0

    def feed(self, pcm: bytes) -> list[VadEvent]:
        self.fed += len(pcm) // 2
        due = [e for e in self.events if e.sample < self.fed]
        self.events = self.events[len(due):]
        return due


class Stream:
    """Feeds 100 ms frames into the shared audio buffer and the tracker, like the segmenter does."""

    def __init__(self, *events: tuple[str, float], speaker: str | None = None) -> None:
        self.audio = AudioBuffer()
        self.speakers = SpeakerTimeline()
        self.tracker = TurnTracker(self.audio, self.speakers)
        self.tracker.vad = ScriptedVad(*events)  # type: ignore[assignment]
        self.speaker = speaker
        self.checks, self.ended = [], []

    def run(self, seconds: float) -> None:
        for _ in range(int(seconds * SR) // FRAME):
            start = self.audio.last
            pcm = np.arange(start, start + FRAME, dtype=np.int64).astype(np.int16).tobytes()
            self.audio.append(pcm)
            if self.speaker:
                self.speakers.add(SpeakerSegment(start=start, end=start + FRAME, speakers=[self.speaker]))
            check, ended = self.tracker.feed(pcm)
            if check:
                self.checks.append(check)
            if ended:
                self.ended.append(ended)


def test_pause_produces_check_with_audio_of_the_turn():
    s = Stream(("start", 1.0), ("end", 2.5))
    s.run(3)
    (check,) = s.checks
    start = int(1.0 * SR - PRE_SPEECH)
    assert len(check.audio) == int(2.5 * SR) - start
    assert check.audio[0] == at(start)  # samples hold their stream position
    assert s.ended == []


def test_model_confirms_turn_end_at_the_pause():
    s = Stream(("start", 1.0), ("end", 2.5), speaker="Anna")
    s.run(3)
    ended = s.tracker.on_prediction(s.checks[0].check_id, 0.9)
    assert ended is not None
    assert (ended.start, ended.end, ended.speaker) == (int(1.0 * SR), int(2.5 * SR), "Anna")


def test_low_probability_keeps_the_turn_open():
    s = Stream(("start", 1.0), ("end", 2.5))
    s.run(3)
    assert s.tracker.on_prediction(s.checks[0].check_id, 0.2) is None


def test_fallback_ends_turn_after_silence_with_end_at_the_pause():
    s = Stream(("start", 1.0), ("end", 2.5))
    s.run(2.5 + FALLBACK_SILENCE / SR + 0.5)
    (ended,) = s.ended
    assert (ended.start, ended.end) == (int(1.0 * SR), int(2.5 * SR))
    assert ended.speaker == "Unknown"


def test_prediction_is_stale_once_speech_resumes():
    s = Stream(("start", 1.0), ("end", 2.5), ("start", 2.8))
    s.run(3)
    assert s.tracker.on_prediction(s.checks[0].check_id, 0.9) is None


def test_prediction_after_fallback_is_ignored():
    s = Stream(("start", 1.0), ("end", 2.5))
    s.run(6)
    assert len(s.ended) == 1
    assert s.tracker.on_prediction(s.checks[0].check_id, 0.9) is None


def test_turn_spans_pauses_and_keeps_start_at_sample_zero():
    s = Stream(("start", 0.0), ("end", 1.0), ("start", 1.5), ("end", 3.0))
    s.run(3.5)
    assert len(s.checks) == 2
    assert s.tracker.on_prediction(s.checks[0].check_id, 0.9) is None  # stale
    ended = s.tracker.on_prediction(s.checks[1].check_id, 0.9)
    assert ended is not None
    assert (ended.start, ended.end) == (0, int(3.0 * SR))
    assert len(s.checks[1].audio) == int(3.0 * SR)


def test_check_audio_is_limited_to_the_last_8_seconds():
    s = Stream(("start", 1.0), ("end", 12.0))
    s.run(12.5)
    (check,) = s.checks
    assert len(check.audio) == 8 * SR
    assert check.audio[0] == at(4 * SR)


def test_new_turn_starts_after_turn_end():
    s = Stream(("start", 1.0), ("end", 2.0), ("start", 4.0), ("end", 5.0))
    s.run(3)
    assert s.tracker.on_prediction(s.checks[0].check_id, 0.9) is not None
    s.run(2.5)
    ended = s.tracker.on_prediction(s.checks[1].check_id, 0.9)
    assert ended is not None
    assert (ended.start, ended.end) == (int(4.0 * SR), int(5.0 * SR))
