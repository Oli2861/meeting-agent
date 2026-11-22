import asyncio
import logging

from adapters.Store import InMemoryTranscriptStore
from conftest import FakeTranscriber
from domain.Session import Session
from service.AudioBuffer import AudioBuffer
from service.MeetingService import MeetingService
from service.StreamingVad import VadEvent

FRAME_BYTES = 3200  # 100 ms of 16 kHz int16, as the client sends
SILENCE = bytes(32000)  # 1 s


async def feed(service: MeetingService, session: Session, pcm: bytes, speakers_at=lambda position: []):
    """Feed pcm in client-sized frames; speakers_at(stream position) gives each frame's speaker labels."""
    for i in range(0, len(pcm), FRAME_BYTES):
        await service.handle_pcm(pcm[i : i + FRAME_BYTES], session, speakers_at(i // 2))
    await asyncio.gather(*service.tasks, return_exceptions=True)


def test_speech_segments_are_transcribed_and_stored(hello_pcm):
    async def run():
        transcriber, store = FakeTranscriber(), InMemoryTranscriptStore()
        service = MeetingService(transcriber, store)  # type: ignore[arg-type]
        session = Session()
        await feed(service, session, SILENCE + hello_pcm + SILENCE)
        return transcriber, store, session, service

    transcriber, store, session, service = asyncio.run(run())
    segments = store.list(session.id)

    assert len(segments) >= 1
    assert all(s.start < s.end for s in segments)
    assert segments[0].start >= 15000  # speech begins after the 1 s of silence
    for segment, pcm in zip(segments, transcriber.calls):
        assert len(pcm) == segment.end - segment.start
        assert pcm.any()
    assert not service.tasks


def test_silence_is_not_transcribed():
    async def run():
        transcriber = FakeTranscriber()
        service = MeetingService(transcriber, InMemoryTranscriptStore())  # type: ignore[arg-type]
        await feed(service, Session(), SILENCE * 3)
        return transcriber

    assert asyncio.run(run()).calls == []


def test_failed_transcription_is_logged(hello_pcm, caplog):
    class FailingTranscriber(FakeTranscriber):
        async def transcribe(self, pcm):
            raise RuntimeError("whisper broke")

    async def run():
        service = MeetingService(FailingTranscriber(), InMemoryTranscriptStore())  # type: ignore[arg-type]
        await feed(service, Session(), SILENCE + hello_pcm + SILENCE)
        await asyncio.sleep(0)  # let done callbacks run
        return service

    with caplog.at_level(logging.ERROR):
        service = asyncio.run(run())
    assert "transcription failed" in caplog.text
    assert "whisper broke" in caplog.text
    assert not service.tasks


def test_speech_longer_than_buffer_is_dropped_with_warning(hello_pcm, caplog):
    async def run():
        transcriber = FakeTranscriber()
        service = MeetingService(transcriber, InMemoryTranscriptStore())  # type: ignore[arg-type]
        session = Session()
        session.speech_segmenter.audio = AudioBuffer(max_seconds=0.2)
        await feed(service, session, SILENCE + hello_pcm + SILENCE)
        return transcriber

    with caplog.at_level(logging.WARNING):
        transcriber = asyncio.run(run())
    assert "longer than the audio buffer" in caplog.text
    assert transcriber.calls == []


class ScriptedVad:
    """Reports speech from the first block until `end_after` samples have been fed."""

    def __init__(self, end_after: int) -> None:
        self.end_after = end_after
        self.fed = 0
        self.speaking = False

    def feed(self, pcm: bytes) -> list[VadEvent]:
        self.fed += len(pcm) // 2
        if not self.speaking and self.fed <= self.end_after:
            self.speaking = True
            return [VadEvent(kind="start", sample=0)]
        if self.speaking and self.fed >= self.end_after:
            self.speaking = False
            return [VadEvent(kind="end", sample=self.end_after)]
        return []


def test_long_speech_is_split_into_30s_segments(caplog):
    seconds = 70
    speech = b"\x01\x00" * (seconds * 16000)

    async def run():
        transcriber, store = FakeTranscriber(), InMemoryTranscriptStore()
        service = MeetingService(transcriber, store)  # type: ignore[arg-type]
        session = Session()
        session.speech_segmenter.vad = ScriptedVad(end_after=seconds * 16000)  # type: ignore[assignment]
        await feed(service, session, speech)
        return store.list(session.id)

    with caplog.at_level(logging.WARNING):
        segments = asyncio.run(run())

    assert [(s.start, s.end) for s in segments] == [
        (0, 30 * 16000),
        (30 * 16000, 60 * 16000),
        (60 * 16000, 70 * 16000),
    ]
    assert "longer than the audio buffer" not in caplog.text


def transcribe_hello(hello_pcm, speakers_at):
    async def run():
        store = InMemoryTranscriptStore()
        service = MeetingService(FakeTranscriber(), store)  # type: ignore[arg-type]
        session = Session()
        await feed(service, session, SILENCE + hello_pcm + SILENCE, speakers_at)
        return store.list(session.id)

    return asyncio.run(run())


def test_segment_gets_the_speaker_teams_showed_despite_indicator_lag(hello_pcm):
    speech_start, speech_end = 16000, 16000 + len(hello_pcm) // 2
    lag = 6400  # Teams' indicator turns on and off 0.4 s late

    segments = transcribe_hello(
        hello_pcm, lambda pos: ["Anna"] if speech_start + lag <= pos < speech_end + lag else []
    )
    assert [s.speaker for s in segments] == ["Anna"]


def test_segment_without_speaker_labels_is_unknown(hello_pcm):
    segments = transcribe_hello(hello_pcm, lambda pos: [])
    assert [s.speaker for s in segments] == ["Unknown"]


def test_long_segment_keeps_labels_from_its_start(caplog):
    # 20 s of speech labelled only during the first 12 s: the labels must survive until the segment ends
    seconds = 20
    speech = b"\x01\x00" * (seconds * 16000)

    async def run():
        store = InMemoryTranscriptStore()
        service = MeetingService(FakeTranscriber(), store)  # type: ignore[arg-type]
        session = Session()
        session.speech_segmenter.vad = ScriptedVad(end_after=seconds * 16000)  # type: ignore[assignment]
        await feed(service, session, speech, lambda pos: ["Anna"] if pos < 12 * 16000 else ["Ben"])
        return store.list(session.id)

    assert [s.speaker for s in asyncio.run(run())] == ["Anna"]
