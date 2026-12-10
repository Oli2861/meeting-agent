import json
import logging
from typing import Any, Dict, List, Tuple

from pydantic import ValidationError

from domain.Connection import Connection
from domain.Event import event_adapter
from service.MeetingService import MeetingService


class ConnectionManager:
    def __init__(self, service: MeetingService) -> None:
        self.service = service
        self.connections: List[Connection] = []

    async def connect(self, connection: Connection):
        await connection.ws.accept()
        self.connections.append(connection)

    def disconnect(self, connection: Connection):
        self.service.cancel_tasks_for(connection.session.id)
        self.connections.remove(connection)

    async def send_json(self, connection: Connection, data: Dict[str, Any]):
        await connection.ws.send_json(data)

    async def handle_event(self, connection: Connection, e: Any):
        try:
            parsed = event_adapter.validate_python(e)
            res = await self.service.handle_event(parsed)
            if res is not None:
                await self.send_json(connection, res.model_dump(mode="json"))
        except ValidationError as err:
            logging.error("ConnectionManager.handle_event: %s", err)
            await self.send_json(connection, {"error": str(err)})
        except Exception as err:
            logging.error("ConnectionManager.handle_event: %s", err)
            await self.send_json(connection, {"error": str(err)})

    async def handle_binary(self, connection: Connection, payload: bytes):
        try:
            # 16-bit PCM: each sample is 2 bytes
            logging.debug("ConnectionManager.handle_binary: Received pcm frame")

            pcm, speakers = split_header_pcm(payload)
            logging.debug(f"ConnectionManager.handle_binary: Speakers: {speakers}")

            if len(pcm) % 2:
                logging.warning(
                    "ConnectionManager.handle_binary: Dropping odd-length PCM chunk (%d bytes)",
                    len(pcm),
                )
                return
            produced = await self.service.handle_pcm(pcm, connection.session, speakers)
            # if produced:
            #     await connection.ws.send_bytes(produced)
        except Exception as err:
            logging.error("ConnectionManager.handle_binary: %s", err)


def split_header_pcm(b: bytes) -> Tuple[bytes, List[str]]:
    # Use same partition marker + encoding as in HTTP
    headers, sep, body = b.partition(b"\r\n\r\n")
    if not sep:
        raise ValueError("Frame has no header: separator missing")
    metadata = json.loads(headers.decode("utf-8"))
    speakers = metadata.get("speakers", [])
    if not isinstance(speakers, list):
        raise ValueError(f"Speakers must be of type list, got {speakers}")
    if not all(isinstance(s, str) for s in speakers):
        raise ValueError(f"Speakers must be a list of strings, got {speakers}")
    return body, speakers
