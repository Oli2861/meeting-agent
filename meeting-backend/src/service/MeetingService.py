import asyncio
import numpy as np
from typing import List, Optional, Set
from uuid import UUID

from domain.Event import Event
from domain.Session import Session
import logging

from domain.SpeakerSegment import SpeakerSegment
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

    async def handle_pcm(
        self, pcm: bytes, session: Session, speakers: List[str]
    ) -> Optional[bytes]:
        """
        Handle pcm frame sent by client
        """
        # Prev buffer end = start of frame being added
        start = session.audio.last
        # Adds pcm frame to the audio buffer
        session.audio.append(pcm)
        # Updated buffer end
        end = session.audio.last
        # Add speakers
        session.speakers.add(SpeakerSegment(speakers=speakers, start=start, end=end))
        # Cleanup prev speakers -> keep only the ones that are being also in the audio buffer
        session.speakers.drop_before(session.audio.first)
        self._process_speech_segments(pcm, session)
        return None

    def _process_speech_segments(self, pcm: bytes, session: Session):
        """
        Process received speech segments:
        1. Auto-split & process frame if current speaking > 30s
        2. Detect speech segments based on VAD to process
        """
        for event in session.vad.feed(pcm):
            logging.info(event)
            self._handle_vad_event(event, session)
        self._handle_long_frames(session)

    def _handle_long_frames(self, session: Session):
        """
        Cut speech every 30s -> doesnt outgrow audio buffer
        """
        if (
            session.vad.speaking
            and session.audio.last - session.speech_start >= MAX_SEGMENT_SAMPLES
        ):
            self._queue_segment(session, session.audio.last)
            session.speech_start = session.audio.last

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
        speaker = session.speakers.speaker(session.speech_start, end)
        if speaker is None:
            logging.warning(
                "No speaker detected for segemnt %d..%d", session.speech_start, end
            )
            speaker = "Unknown"

        task = asyncio.create_task(
            self._transcribe(session.id, session.speech_start, end, segment, speaker)
        )
        self.tasks.add(task)
        task.add_done_callback(self._on_transcribed)

    def _on_transcribed(self, task: asyncio.Task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logging.error(
                "MeetingService: transcription failed", exc_info=task.exception()
            )

    async def _transcribe(
        self,
        session_id: UUID,
        start: int,
        end: int,
        pcm: np.ndarray,
        speaker: str,
    ):
        text = await self.transcriber.transcribe(pcm)
        self.store.add(
            TranscriptSegment(
                session_id=session_id, start=start, end=end, text=text, speaker=speaker
            )
        )
