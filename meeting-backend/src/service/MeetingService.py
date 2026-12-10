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
        self.tasks: Dict[UUID, Set[asyncio.Task]] = {}
        self.response_tasks: Dict[UUID, Optional[asyncio.Task]] = {}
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
            self._enqueue_task(task, "turn detection", session.id)
        if turn_end_event:
            self._on_turn_ended(turn_end_event, session)
        return None

    def cancel_tasks_for(self, session_id: UUID):
        tasks = self.tasks.get(session_id, None)
        self.transcriptions.pop(session_id, None)
        self.response_tasks.pop(session_id, None)
        if tasks is None:
            return
        logging.info("Cancelling tasks for session %s", session_id)
        for t in tasks:
            t.cancel()
        self.tasks.pop(session_id)

    async def _check_turn(self, session: Session, check: TurnCheck):
        p = await self.turn_detector.probability_complete(check.audio)
        if ended := session.turn_tracker.on_prediction(check.check_id, p):
            self._on_turn_ended(ended, session)

    def _queue_segment(self, segment: SpeechSegment, session: Session):
        """
        extract segment, transcribe, add to store
        """
        task = asyncio.create_task(self._transcribe(session.id, segment))
        self._enqueue_task(task, "Transcribe segment", session.id)
        running = self.transcriptions.setdefault(session.id, set())
        running.add(task)
        task.add_done_callback(running.discard)

    async def _transcribe(self, session_id: UUID, segment: SpeechSegment):
        text = (await self.transcriber.transcribe(segment.pcm)).strip()
        if len(text) < 1:
            logging.debug(
                "MeetingService: skipping empty transcription for %d..%d",
                segment.start,
                segment.end,
            )
            return
        logging.info("MeetingService: transcribed [%s] %r", segment.speaker, text)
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
        if answer is not None and answer.strip():
            message = Message(
                text=answer, session_id=session.id, role="assistant", speaker=None
            )

            pcm = await self.tts.synthesize(answer)
            if pcm:
                await session.output.send_audio(pcm)
                self.conversation_store.add(message)

    def _on_turn_ended(self, event: TurnEnded, session: Session):
        logging.info("MeetingService: Turn end detected")
        if segment := session.speech_segmenter.close_at(event.end):
            self._queue_segment(segment, session)
        pending = set(self.transcriptions.get(session.id, ()))
        r = self.response_tasks.get(session.id, None)
        if r is not None and not r.done():
            logging.info("MeetingService: cancelling in-flight response for newer turn")
            r.cancel("Scheduling task with newer info")
        new_task = asyncio.create_task(self._respond_to_turn(session, pending))
        self.response_tasks[session.id] = new_task
        self._enqueue_task(new_task, "Respond to user", session.id)

        def remove_task(task):
            if self.response_tasks.get(session.id) is task:
                self.response_tasks.pop(session.id, None)

        new_task.add_done_callback(lambda task: remove_task(task))

    def _enqueue_task(self, task: asyncio.Task, desc: str, session_id: UUID):
        self.tasks.setdefault(session_id, set()).add(task)
        task.add_done_callback(lambda t: self._on_task_done(t, desc, session_id))

    def _on_task_done(self, task: asyncio.Task, desc: str, session_id: UUID):
        if tasks := self.tasks.get(session_id):
            tasks.discard(task)
            if not tasks:
                self.tasks.pop(session_id, None)
        if not task.cancelled() and task.exception() is not None:
            logging.error(
                "MeetingService: task '%s' failed", desc, exc_info=task.exception()
            )
        else:
            logging.debug(f"MeetingService: Task completed {desc}")
