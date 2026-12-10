import asyncio
import logging

from adapters.InMemoryConversationStory import InMemoryConversationStore
from adapters.Store import InMemoryTranscriptStore
from conftest import (
    FakeMeetingAgent,
    FakeOutput,
    FakeTextToSpeech,
    FakeTranscriber,
    FakeTurnDetector,
)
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
    while service.tasks:  # tasks can start further tasks (turn check -> response)
        pending = [t for tasks in service.tasks.values() for t in tasks]
        await asyncio.gather(*pending, return_exceptions=True)


def test_speech_segments_are_transcribed_and_stored(hello_pcm):
    async def run():
        transcriber, store = FakeTranscriber(), InMemoryTranscriptStore()
        service = MeetingService(transcriber, store, FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        session = Session(output=FakeOutput())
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
        service = MeetingService(transcriber, InMemoryTranscriptStore(), FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        await feed(service, Session(output=FakeOutput()), SILENCE * 3)
        return transcriber

    assert asyncio.run(run()).calls == []


def test_failed_transcription_is_logged(hello_pcm, caplog):
    class FailingTranscriber(FakeTranscriber):
        async def transcribe(self, pcm):
            raise RuntimeError("whisper broke")

    async def run():
        service = MeetingService(FailingTranscriber(), InMemoryTranscriptStore(), FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        await feed(service, Session(output=FakeOutput()), SILENCE + hello_pcm + SILENCE)
        await asyncio.sleep(0)  # let done callbacks run
        return service

    with caplog.at_level(logging.ERROR):
        service = asyncio.run(run())
    assert "task 'Transcribe segment' failed" in caplog.text
    assert "whisper broke" in caplog.text
    assert not service.tasks


def test_speech_longer_than_buffer_is_dropped_with_warning(hello_pcm, caplog):
    async def run():
        transcriber = FakeTranscriber()
        service = MeetingService(transcriber, InMemoryTranscriptStore(), FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        session = Session(output=FakeOutput())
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
        service = MeetingService(transcriber, store, FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        session = Session(output=FakeOutput())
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
        service = MeetingService(FakeTranscriber(), store, FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        session = Session(output=FakeOutput())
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
        service = MeetingService(FakeTranscriber(), store, FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        session = Session(output=FakeOutput())
        session.speech_segmenter.vad = ScriptedVad(end_after=seconds * 16000)  # type: ignore[assignment]
        await feed(service, session, speech, lambda pos: ["Anna"] if pos < 12 * 16000 else ["Ben"])
        return store.list(session.id)

    assert [s.speaker for s in asyncio.run(run())] == ["Anna"]


class SlowTranscriber(FakeTranscriber):
    """Still transcribing when the turn ends, like Whisper on CPU."""

    async def transcribe(self, pcm):
        await asyncio.sleep(0.05)
        return await super().transcribe(pcm)


async def run_meeting(pcm, transcriber, agent, speakers_at=lambda position: []):
    store, conversation = InMemoryTranscriptStore(), InMemoryConversationStore()
    service = MeetingService(transcriber, store, FakeTurnDetector(1.0), agent, conversation, FakeTextToSpeech())  # type: ignore[arg-type]
    session = Session(output=FakeOutput())
    await feed(service, session, SILENCE + pcm + SILENCE, speakers_at)
    return store.list(session.id), conversation.read_session(session.id) or []


def test_agent_waits_for_the_turn_to_be_transcribed(hello_pcm):
    agent = FakeMeetingAgent()
    segments, _ = asyncio.run(run_meeting(hello_pcm, SlowTranscriber(), agent, lambda pos: ["Anna"]))
    assert agent.calls
    for history in agent.calls:
        assert history, "agent answered before the turn was transcribed"
        assert history[-1].speaker == "Anna"
        assert [m.text for m in history] == [s.text for s in segments[: len(history)]]


def test_every_segment_reaches_the_conversation_once(hello_pcm):
    segments, messages = asyncio.run(run_meeting(hello_pcm, FakeTranscriber(), FakeMeetingAgent()))
    assert [(m.role, m.text) for m in messages] == [("user", s.text) for s in segments]


def test_agent_answer_is_stored_after_the_turn(hello_pcm):
    agent = FakeMeetingAgent(answer="We decided to ship on Friday.")
    _, messages = asyncio.run(run_meeting(hello_pcm, FakeTranscriber(), agent))
    answers = [m for m in messages if m.role == "assistant"]
    assert [m.text for m in answers] == ["We decided to ship on Friday."] * len(agent.calls)
    assert messages[0].role == "user"


def test_silent_agent_stores_no_answer(hello_pcm):
    _, messages = asyncio.run(run_meeting(hello_pcm, FakeTranscriber(), FakeMeetingAgent()))
    assert messages and all(m.role == "user" for m in messages)


def test_answer_is_spoken_to_the_session(hello_pcm):
    async def run():
        tts, output = FakeTextToSpeech(), FakeOutput()
        agent = FakeMeetingAgent(answer="We ship on Friday.")
        service = MeetingService(FakeTranscriber(), InMemoryTranscriptStore(), FakeTurnDetector(1.0), agent, InMemoryConversationStore(), tts)  # type: ignore[arg-type]
        await feed(service, Session(output=output), SILENCE + hello_pcm + SILENCE)
        return tts, output, agent

    tts, output, agent = asyncio.run(run())
    assert agent.calls
    assert tts.calls == ["We ship on Friday."] * len(agent.calls)
    assert output.sent == [bytes(2 * len("We ship on Friday."))] * len(agent.calls)


def test_silent_agent_sends_no_audio(hello_pcm):
    async def run():
        output = FakeOutput()
        service = MeetingService(FakeTranscriber(), InMemoryTranscriptStore(), FakeTurnDetector(1.0), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())  # type: ignore[arg-type]
        await feed(service, Session(output=output), SILENCE + hello_pcm + SILENCE)
        return output

    assert asyncio.run(run()).sent == []
