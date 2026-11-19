import json
import logging
from fastapi import APIRouter, WebSocket
from starlette.types import Message
from adapters.ConnectionManager import manager


meeting_router = APIRouter(prefix="/agent", tags=["agent"])


# Receives & sends
# - Binary PCM Audio Binary PCM Audio
# - JSON events
@meeting_router.websocket("/ws")
async def agent_websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            msg: Message = await websocket.receive()
            logging.info("Received: %s", msg)
            if msg["type"] == "websocket.disconnect":
                break
            b = msg.get("bytes")
            t = msg.get("text")
            if b is not None:
                await manager.handle_binary(websocket, b)
            elif t is not None:
                try:
                    data = json.loads(t)
                except json.JSONDecodeError as err:
                    logging.error("Invalid JSON: %s", err)
                    await websocket.send_json({"error": f"Invalid JSON: {err}"})
                    continue
                await manager.handle_event(websocket, data)
            else:
                logging.error("agent_websocket_endpoint: Unexpected msg: %s", msg)

    finally:
        manager.disconnect(websocket)
        logging.info("Client disconnected ")
