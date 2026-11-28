import asyncio
import logging
from typing import Dict, List, Optional, Set
from uuid import UUID

from domain.Event import Event
from domain.Message import Message
from domain.Session import Session
from domain.SpeeckSegment import SpeechSegment
from domain.TranscriptionSegment import TranscriptSegment
from domain.TurnEvents import TurnCheck, TurnEnded
from service.Agent import MeetingAgent
from service.ConversationStore import ConversationStore
from service.TextToSpeechProvider import TextToSpeechProvider
from service.Transcriber import Transcriber
from service.TranscriptionStore import TranscriptionStore
from service.TurnDetector import TurnDetector

TRANSCRIPTION_TIMEOUT = 10  # seconds a turn waits for its transcriptions


class MeetingService:
    def __init__(
        self,
        transcriber: Transcriber,
        store: TranscriptionStore,
        turn_detector: TurnDetector,
        meeting_agent: MeetingAgent,
        conversation_store: ConversationStore,
        tts: TextToSpeechProvider,
    ) -> None:
        self.transcriber = transcriber
        self.store = store
        self.tasks: Set[asyncio.Task] = set()  # keeps running transcriptions referenced
        self.turn_detector = turn_detector
        self.meeting_agent = meeting_agent
        self.conversation_store = conversation_store
        self.transcriptions: Dict[UUID, Set[asyncio.Task]] = {}  # running, per session
        self.tts = tts

    async def handle_event(self, event: Event) -> Optional[Event]:
        return event

    async def handle_pcm(
        self, pcm: bytes, session: Session, speakers: List[str]
    ) -> None:
        """
        Handle pcm frame sent by client
        """
        segments = session.speech_segmenter.segment(
            pcm,
            speakers,
        )
        for s in segments:
            self._queue_segment(s, session)

        turn_check, turn_end_event = session.turn_tracker.feed(pcm)
        if turn_check:
            task = asyncio.create_task(self._check_turn(session, turn_check))
            self._enqueue_task(task, "turn detection")
        if turn_end_event:
            self._on_turn_ended(turn_end_event, session)
        return None

    async def _check_turn(self, session: Session, check: TurnCheck):
        p = await self.turn_detector.probability_complete(check.audio)
        if ended := session.turn_tracker.on_prediction(check.check_id, p):
            self._on_turn_ended(ended, session)

    def _queue_segment(self, segment: SpeechSegment, session: Session):
        """
        extract segment, transcribe, add to store
        """
        task = asyncio.create_task(self._transcribe(session.id, segment))
        self._enqueue_task(task, "Transcribe segment")
        running = self.transcriptions.setdefault(session.id, set())
        running.add(task)
        task.add_done_callback(running.discard)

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
        self.conversation_store.add(
            Message(
                session_id=session_id, text=text, role="user", speaker=segment.speaker
            )
        )

    # TODO: https://github.com/pipecat-ai/smart-turn

    async def _respond_to_turn(self, session: Session, pending: Set[asyncio.Task]):
        if pending:
            done, pending = await asyncio.wait(pending, timeout=TRANSCRIPTION_TIMEOUT)
            if pending:
                logging.warning(
                    "MeetingService: answering without %d unfinished transcriptions",
                    len(pending),
                )
        history = self.conversation_store.read_session(session.id)
        if history is None or len(history) < 1:
            logging.info(
                "Not responding, since history is empty for sessoin %s", str(session.id)
            )
            return
        answer: Optional[str] = await self.meeting_agent(history)
        logging.info("MeetingService: Agent's answer: %s", str(answer))
        if answer is not None:
            message = Message(
                text=answer, session_id=session.id, role="assistant", speaker=None
            )
            self.conversation_store.add(message)

            pcm = await self.tts.synthesize(answer)
            await session.output.send_audio(pcm)

    def _on_turn_ended(self, event: TurnEnded, session: Session):
        logging.info("MeetingService: Turn end detected")
        if segment := session.speech_segmenter.close_at(event.end):
            self._queue_segment(segment, session)
        pending = set(self.transcriptions.get(session.id, ()))
        self._enqueue_task(
            asyncio.create_task(self._respond_to_turn(session, pending)),
            desc="Respond to user",
        )

    def _enqueue_task(self, task: asyncio.Task, desc: str):
        self.tasks.add(task)
        task.add_done_callback(lambda t: self._on_task_done(t, desc))

    def _on_task_done(self, task: asyncio.Task, desc: str):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logging.error(
                "MeetingService: task '%s' failed", desc, exc_info=task.exception()
            )
        else:
            logging.debug(f"MeetingService: Task completed {desc}")
