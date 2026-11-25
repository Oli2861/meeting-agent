from typing import Protocol


class MeetingOutput(Protocol):
    async def send_audio(self, pcm: bytes) -> None: ...
