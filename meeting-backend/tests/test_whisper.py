import asyncio

import numpy as np
import pytest
from huggingface_hub import try_to_load_from_cache

from adapters.InMemoryConversationStory import InMemoryConversationStore
from adapters.Store import InMemoryTranscriptStore
from adapters.WhisperTranscriber import WhisperTranscriber
from conftest import FakeMeetingAgent, FakeOutput, FakeTextToSpeech, FakeTurnDetector
from domain.Session import Session
from service.MeetingService import MeetingService

pytestmark = pytest.mark.skipif(
    not isinstance(try_to_load_from_cache("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "model.bin"), str),
    reason="Whisper 'large-v3-turbo' model not cached; run the backend once to download it",
)

SILENCE = bytes(32000)  # 1 s


@pytest.fixture(scope="module")
def whisper():
    transcriber = WhisperTranscriber()
    yield transcriber
    transcriber.close()


def test_whisper_transcribes_hello_wav(whisper, hello_pcm):
    pcm = np.frombuffer(hello_pcm, dtype="<i2")
    text = asyncio.run(whisper.transcribe(pcm))
    assert "meeting bot" in text.lower()


def test_pipeline_stores_whisper_transcript(whisper, hello_pcm):
    async def run():
        store = InMemoryTranscriptStore()
        service = MeetingService(whisper, store, FakeTurnDetector(), FakeMeetingAgent(), InMemoryConversationStore(), FakeTextToSpeech())
        session = Session(output=FakeOutput())
        audio = SILENCE + hello_pcm + SILENCE
        for i in range(0, len(audio), 3200):
            await service.handle_pcm(audio[i : i + 3200], session, [])
        while service.tasks:
            pending = [t for tasks in service.tasks.values() for t in tasks]
            await asyncio.gather(*pending)
        return store.list(session.id)

    segments = asyncio.run(run())
    text = " ".join(s.text for s in segments).lower()
    assert segments
    assert "hear you" in text
