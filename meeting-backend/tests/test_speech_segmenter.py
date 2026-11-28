from service.SpeechSegmenter import MIN_SEGMENT_SAMPLES, SpeechSegmenter


def test_short_or_negative_segments_are_not_cut():
    segmenter = SpeechSegmenter()
    segmenter.audio.append(bytes(2 * 16000 * 2))  # 2 s of audio

    assert segmenter._cut(16000, 16000 - 480) is None  # end before start: cap fired during silence wait
    assert segmenter._cut(16000, 16000 + MIN_SEGMENT_SAMPLES - 1) is None  # just too short
    segment = segmenter._cut(16000, 16000 + 8000)  # 0.5 s, long enough
    assert segment is not None
    assert (segment.start, segment.end, len(segment.pcm)) == (16000, 24000, 8000)


def test_speech_already_dropped_from_the_buffer_is_not_cut(caplog):
    segmenter = SpeechSegmenter()
    segmenter.audio.max_samples = 16000
    segmenter.audio.append(bytes(2 * 16000 * 2))  # 2 s into a 1 s buffer: first = 16000

    assert segmenter._cut(8000, 24000) is None
    assert "longer than the audio buffer" in caplog.text


def test_segment_carries_the_voted_speaker():
    segmenter = SpeechSegmenter()
    for name in ["Anna", "Anna", "Ben"]:
        segmenter.segment(bytes(3200), [name])  # 100 ms each, silence for the VAD

    segment = segmenter._cut(0, 4800)
    assert segment is not None and segment.speaker == "Anna"


class OpenSpeechVad:
    """VAD stub: speech is running, no events yet."""

    def __init__(self, speaking: bool) -> None:
        self.speaking = speaking

    def feed(self, pcm: bytes) -> list:
        return []


def test_close_at_cuts_the_open_segment_and_continues_after_it():
    segmenter = SpeechSegmenter()
    segmenter.vad = OpenSpeechVad(speaking=True)  # type: ignore[assignment]
    segmenter.segment(bytes(2 * 16000 * 2), ["Anna"])

    segment = segmenter.close_at(16000)
    assert segment is not None
    assert (segment.start, segment.end, segment.speaker) == (0, 16000, "Anna")
    assert segmenter.speech_start == 16000
    assert segmenter.close_at(16000) is None  # nothing open before 16000 any more


def test_close_at_without_open_speech_cuts_nothing():
    segmenter = SpeechSegmenter()
    segmenter.vad = OpenSpeechVad(speaking=False)  # type: ignore[assignment]
    segmenter.segment(bytes(2 * 16000 * 2), [])

    assert segmenter.close_at(16000) is None
