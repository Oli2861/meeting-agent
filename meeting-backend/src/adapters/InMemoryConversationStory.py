import uuid
from typing import Dict, List, Optional

from domain.Message import Message
from service.ConversationStore import ConversationStore


class InMemoryConversationStore(ConversationStore):
    def __init__(self) -> None:
        super().__init__()
        self.map: Dict[uuid.UUID, List[Message]] = {}

    def add(self, message: Message) -> None:
        self.map.setdefault(message.session_id, []).append(message)

    def read_session(self, session_id: uuid.UUID) -> Optional[List[Message]]:
        return self.map.get(session_id, [])
