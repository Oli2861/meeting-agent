import uuid
from typing import List, Optional, Protocol

from domain.Message import Message


class ConversationStore(Protocol):
    def add(self, message: Message) -> None: ...
    def read_session(self, session_id: uuid.UUID) -> Optional[List[Message]]: ...
