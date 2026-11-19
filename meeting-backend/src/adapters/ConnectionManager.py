import logging
from typing import Any, Dict, List
from fastapi import WebSocket
from pydantic import ValidationError
from domain.Event import event_adapter
from service.MeetingService import MeetingService, meeting_service


class ConnectionManager:
    def __init__(self) -> None:
        self.service: MeetingService = meeting_service
        self.connections: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.connections.append(ws)

    def disconnect(self, ws: WebSocket):
        self.connections.remove(ws)

    async def send_json(self, ws: WebSocket, data: Dict[str, Any]):
        await ws.send_json(data)

    async def handle_event(self, ws: WebSocket, e: Any):
        try:
            parsed = event_adapter.validate_python(e)
            res = await self.service.handle_event(parsed)
            if res is not None:
                await ws.send_json(res.model_dump(mode="json"))
        except ValidationError as err:
            logging.error("ConnectionManager.handle_event: %s", err)
            await ws.send_json({"error": str(err)})
        except Exception as err:
            logging.error("ConnectionManager.handle_event: %s", err)
            await ws.send_json({"error": str(err)})

    async def handle_binary(self, ws: WebSocket, pcm: bytes):
        # 16-bit PCM: each sample is 2 bytes
        logging.info("Received pcm frame")
        if len(pcm) % 2:
            logging.warning("Dropping odd-length PCM chunk (%d bytes)", len(pcm))
            return
        produced = await self.service.handle_pcm(pcm)
        await ws.send_bytes(produced)


manager = ConnectionManager()
