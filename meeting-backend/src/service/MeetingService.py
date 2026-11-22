import asyncio
from typing import List, Optional, Set
from uuid import UUID

from domain.Event import Event
from domain.Session import Session
import logging

from domain.SpeeckSegment import SpeechSegment
from domain.TranscriptionSegment import TranscriptSegment
from service.Transcriber import Transcriber
from service.TranscriptionStore import TranscriptionStore


class MeetingService:
    def __init__(self, transcriber: Transcriber, store: TranscriptionStore) -> None:
        self.transcriber = transcriber
        self.store = store
        self.tasks: Set[asyncio.Task] = set()  # keeps running transcriptions referenced

    async def handle_event(self, event: Event) -> Optional[Event]:
        return event

    async def handle_pcm(
        self, pcm: bytes, session: Session, speakers: List[str]
    ) -> Optional[bytes]:
        """
        Handle pcm frame sent by client
        """
        segments = session.speech_segmenter.segment(
            pcm,
            speakers,
        )
        for s in segments:
            self._queue_segment(s, session)
        return None

    def _queue_segment(self, segment: SpeechSegment, session: Session):
        """
        extract segment, transcribe, add to store
        """
        task = asyncio.create_task(self._transcribe(session.id, segment))
        self.tasks.add(task)
        task.add_done_callback(self._on_transcribed)

    def _on_transcribed(self, task: asyncio.Task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logging.error(
                "MeetingService: transcription failed", exc_info=task.exception()
            )

    async def _transcribe(self, session_id: UUID, segment: SpeechSegment):
        text = await self.transcriber.transcribe(segment.pcm)
        self.store.add(
            TranscriptSegment(
                session_id=session_id,
                start=segment.start,
                end=segment.end,
                text=text,
                speaker=segment.speaker,
            )
        )

    # TODO: https://github.com/pipecat-ai/smart-turn
