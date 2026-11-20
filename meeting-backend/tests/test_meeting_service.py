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


async def feed(service: MeetingService, session: Session, pcm: bytes):
    for i in range(0, len(pcm), FRAME_BYTES):
        await service.handle_pcm(pcm[i : i + FRAME_BYTES], session, [])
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
        session = Session(audio=AudioBuffer(max_seconds=0.2))
        await feed(service, session, SILENCE + hello_pcm + SILENCE)
        return transcriber

    with caplog.at_level(logging.WARNING):
        transcriber = asyncio.run(run())
    assert "longer than the audio buffer" in caplog.text
    assert transcriber.calls == []


def test_short_or_negative_segments_are_not_transcribed():
    async def run():
        transcriber = FakeTranscriber()
        service = MeetingService(transcriber, InMemoryTranscriptStore())  # type: ignore[arg-type]
        session = Session()
        session.audio.append(bytes(2 * 16000 * 2))  # 2 s of audio
        session.speech_start = 16000
        service._queue_segment(session, 16000 - 480)  # end before start: cap fired during silence wait
        service._queue_segment(session, 16000 + 1600)  # 0.1 s
        service._queue_segment(session, 16000 + 8000)  # 0.5 s, long enough
        await asyncio.gather(*service.tasks)
        return transcriber

    calls = asyncio.run(run()).calls
    assert [len(pcm) for pcm in calls] == [8000]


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
        session = Session(vad=ScriptedVad(end_after=seconds * 16000))  # type: ignore[arg-type]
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
