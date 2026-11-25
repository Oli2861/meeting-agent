from fastapi import WebSocket

from service.MeetingOutput import MeetingOutput


class WebSocketOutput(MeetingOutput):
    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws

    async def send_audio(self, pcm: bytes) -> None:
        await self.ws.send_bytes(pcm)
