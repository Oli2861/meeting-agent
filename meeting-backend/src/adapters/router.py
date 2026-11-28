import json
import logging

from fastapi import APIRouter, WebSocket
from starlette.types import Message

from adapters.ConnectionManager import ConnectionManager
from domain.Connection import Connection

meeting_router = APIRouter(prefix="/agent", tags=["agent"])


# Receives & sends
# - Binary PCM Audio Binary PCM Audio
# - JSON events
@meeting_router.websocket("/ws")
async def agent_websocket_endpoint(websocket: WebSocket):
    manager: ConnectionManager = websocket.app.state.manager
    connection = Connection(websocket)
    await manager.connect(connection)
    try:
        while True:
            msg: Message = await websocket.receive()
            if msg["type"] == "websocket.disconnect":
                break
            b = msg.get("bytes")
            t = msg.get("text")
            if b is not None:
                logging.debug("Received %d bytes", len(b))
            else:
                logging.info("Received: %s", msg)
            if b is not None:
                await manager.handle_binary(connection, b)
            elif t is not None:
                try:
                    data = json.loads(t)
                except json.JSONDecodeError as err:
                    logging.error("Invalid JSON: %s", err)
                    await websocket.send_json({"error": f"Invalid JSON: {err}"})
                    continue
                await manager.handle_event(connection, data)
            else:
                logging.error("agent_websocket_endpoint: Unexpected msg: %s", msg)

    finally:
        manager.disconnect(connection)
        logging.info("Client disconnected ")
