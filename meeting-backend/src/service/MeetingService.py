import asyncio
from typing import Optional, Set
from uuid import UUID

from domain.Event import Event
from domain.Session import Session
import logging

from domain.TranscriptionSegment import TranscriptSegment
from service.StreamingVad import VadEvent
from service.Transcriber import Transcriber
from service.TranscriptionStore import TranscriptionStore

MAX_SEGMENT_SAMPLES = 30 * 16000
MIN_SEGMENT_SAMPLES = int(0.3 * 16000)


class MeetingService:
    def __init__(self, transcriber: Transcriber, store: TranscriptionStore) -> None:
        self.transcriber = transcriber
        self.store = store
        self.tasks: Set[asyncio.Task] = set()  # keeps running transcriptions referenced

    async def handle_event(self, event: Event) -> Optional[Event]:
        return event

    async def handle_pcm(self, pcm: bytes, session: Session) -> Optional[bytes]:
        session.audio.append(pcm)
        self._process_speech_segments(pcm, session)
        return None

    def _process_speech_segments(self, pcm: bytes, session: Session):
        # Segment goes for longer than 30s -> queue right away
        if (
            session.vad.speaking
            and session.audio.last - session.speech_start >= MAX_SEGMENT_SAMPLES
        ):
            self._queue_segment(session, session.audio.last)
            session.speech_start = session.audio.last

        # Find segments where speach is included to transcribe
        for event in session.vad.feed(pcm):
            logging.info(event)
            self._handle_vad_event(event, session)

    def _handle_vad_event(self, event: VadEvent, session: Session):
        if event.kind == "start":
            session.speech_start = event.sample
        elif event.kind == "end":
            self._queue_segment(session, event.sample)

    def _queue_segment(self, session: Session, end: int):
        """
        extract segment, transcribe, add to store
        """
        if session.speech_start < session.audio.first:
            logging.warning(
                "MeetingService: dropping speech %d..%d, longer than the audio buffer",
                session.speech_start,
                end,
            )
            return
        if end - session.speech_start < MIN_SEGMENT_SAMPLES:
            # Empty or negative when the cap fired during VAD's silence confirmation
            logging.info(
                "MeetingService: skipping short speech %d..%d",
                session.speech_start,
                end,
            )
            return
        segment = session.audio.cut(session.speech_start, end)
        task = asyncio.create_task(
            self._transcribe(session.id, session.speech_start, end, segment)
        )
        self.tasks.add(task)
        task.add_done_callback(self._on_transcribed)

    def _on_transcribed(self, task: asyncio.Task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logging.error(
                "MeetingService: transcription failed", exc_info=task.exception()
            )

    async def _transcribe(self, session_id: UUID, start: int, end: int, pcm):
        text = await self.transcriber.transcribe(pcm)
        self.store.add(
            TranscriptSegment(session_id=session_id, start=start, end=end, text=text)
        )
