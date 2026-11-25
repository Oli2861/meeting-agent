import logging
from contextlib import asynccontextmanager
from typing import Callable, List

import uvicorn
from fastapi import FastAPI
from starlette.routing import BaseRoute

from adapters.ConnectionManager import ConnectionManager
from adapters.DspyMeetingAgent import DspyMeetingAgent
from adapters.InMemoryConversationStory import InMemoryConversationStore
from adapters.router import meeting_router
from adapters.SmartTurnDetector import SmartTurnDetector
from adapters.Store import InMemoryTranscriptStore
from service.Agent import MeetingAgent
from service.MeetingService import MeetingService
from service.Transcriber import Transcriber, WhisperTranscriber
from service.TurnDetector import TurnDetector

logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def create_app(
    make_transcriber: Callable[[], Transcriber] = WhisperTranscriber,
    make_turn_detector: Callable[[], TurnDetector] = SmartTurnDetector,
    make_meeting_agent: Callable[[], MeetingAgent] = DspyMeetingAgent,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        transcriber = make_transcriber()
        turn_detector = make_turn_detector()
        agent = make_meeting_agent()
        app.state.manager = ConnectionManager(
            MeetingService(
                transcriber,
                InMemoryTranscriptStore(),
                turn_detector,
                agent,
                InMemoryConversationStore(),
            )
        )
        yield
        transcriber.close()

    return configure_fastapi(FastAPI(lifespan=lifespan), [])


def configure_fastapi(
    app: FastAPI,
    mcp_routes: List[BaseRoute] = [],
) -> FastAPI:
    app.router.include_router(meeting_router)
    app.router.routes += mcp_routes
    return app


app = create_app()

if __name__ == "__main__":
    uvicorn.run(
        app="main:app",
        host="0.0.0.0",
        port=8080,
        log_level="info",
        workers=1,
    )
