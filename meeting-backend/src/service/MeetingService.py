from typing import Optional

from domain.Event import Event


class MeetingService:
    def __init__(self) -> None:
        pass

    async def handle_event(self, event: Event) -> Optional[Event]:
        return event

    async def handle_pcm(self, pcm: bytes) -> bytes:
        return pcm


meeting_service = MeetingService()
