import uuid

from typing import Optional
from pydantic import BaseModel, Field
from uuid6 import uuid7


class Message(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid7)
    session_id: uuid.UUID
    text: str
    role: str
    speaker: Optional[str]

    def __str__(self) -> str:
        return f"role: {self.role}: speaker: {self.speaker} text: {self.text}"
