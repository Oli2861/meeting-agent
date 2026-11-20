from contextlib import asynccontextmanager
from typing import Callable, List

import uvicorn
import logging
from adapters.ConnectionManager import ConnectionManager
from adapters.Store import InMemoryTranscriptStore
from adapters.router import meeting_router
from starlette.routing import BaseRoute
from fastapi import FastAPI

from service.MeetingService import MeetingService
from service.Transcriber import Transcriber, WhisperTranscriber

logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def create_app(
    make_transcriber: Callable[[], Transcriber] = WhisperTranscriber,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        transcriber = make_transcriber()
        app.state.manager = ConnectionManager(
            MeetingService(transcriber, InMemoryTranscriptStore())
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
