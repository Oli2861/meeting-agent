from typing import List, Optional, Protocol

from domain.Message import Message


class MeetingAgent(Protocol):
    async def should_speak(self, messages: List[Message]) -> bool: ...
    async def __call__(self, messages: List[Message]) -> Optional[str]: ...
