from typing import List

import uvicorn
import logging
from adapters.router import meeting_router
from starlette.routing import BaseRoute
from fastapi import FastAPI

logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def configure_fastapi(
    mcp_routes: List[BaseRoute] = [], app: FastAPI = FastAPI()
) -> FastAPI:
    app.router.include_router(meeting_router)
    app.router.routes += mcp_routes
    return app


app = configure_fastapi([])

if __name__ == "__main__":
    uvicorn.run(
        app="main:app",
        host="0.0.0.0",
        port=8080,
        log_level="info",
        workers=1,
    )
