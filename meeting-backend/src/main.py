import logging
import os
import platform
import sys
from contextlib import asynccontextmanager
from typing import Callable, List

import uvicorn
from fastapi import FastAPI
from starlette.routing import BaseRoute

from adapters.ConnectionManager import ConnectionManager
from adapters.DspyMeetingAgent import DspyMeetingAgent
from adapters.InMemoryConversationStory import InMemoryConversationStore
from adapters.PiperTextToSpeech import PiperTextToSpeech
from adapters.router import meeting_router
from adapters.SmartTurnDetector import SmartTurnDetector
from adapters.Store import InMemoryTranscriptStore
from adapters.WhisperTranscriber import WhisperTranscriber
from service.Agent import MeetingAgent
from service.MeetingService import MeetingService
from service.TextToSpeechProvider import TextToSpeechProvider
from service.Transcriber import Transcriber
from service.TurnDetector import TurnDetector

logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


DEFAULT_LANGUAGE = "de"
DEFAULT_AGENT_MODEL = "ollama_chat/qwen3:30b-a3b-instruct-2507-q4_K_M"


def _default_whisper_device() -> str:
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "mlx"
    return "cpu"


def make_whisper() -> Transcriber:
    """WHISPER_DEVICE: mlx on Apple Silicon (default), mps, cuda, or cpu (Docker / Linux)."""
    device = os.environ.get("WHISPER_DEVICE", _default_whisper_device())
    if device == "mlx":
        from adapters.MlxWhisperTranscriber import MlxWhisperTranscriber

        return MlxWhisperTranscriber(language=DEFAULT_LANGUAGE)
    return WhisperTranscriber(
        device=device,  # type: ignore[arg-type]
        compute_type="int8" if device == "cpu" else "float16",
        language=DEFAULT_LANGUAGE,
    )


def make_agent() -> MeetingAgent:
    """AGENT_MODEL: e.g. ollama_chat/qwen3:8b or openai/gpt-5-nano."""
    return DspyMeetingAgent(model=os.environ.get("AGENT_MODEL", DEFAULT_AGENT_MODEL))


def make_piper() -> TextToSpeechProvider:
    return PiperTextToSpeech(language=DEFAULT_LANGUAGE)


def create_app(
    make_transcriber: Callable[[], Transcriber] = make_whisper,
    make_turn_detector: Callable[[], TurnDetector] = SmartTurnDetector,
    make_meeting_agent: Callable[[], MeetingAgent] = make_agent,
    make_tts: Callable[[], TextToSpeechProvider] = make_piper,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        transcriber = make_transcriber()
        turn_detector = make_turn_detector()
        agent = make_meeting_agent()
        tts = make_tts()
        app.state.manager = ConnectionManager(
            MeetingService(
                transcriber,
                InMemoryTranscriptStore(),
                turn_detector,
                agent,
                InMemoryConversationStore(),
                tts,
            )
        )
        yield
        transcriber.close()
        tts.close()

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
