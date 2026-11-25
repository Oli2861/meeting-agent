from uuid import UUID

from pydantic import BaseModel


class TranscriptSegment(BaseModel):
    session_id: UUID
    start: int
    end: int
    text: str
    speaker: str

    def __str__(self) -> str:
        return f"Speaker: {self.speaker} Text: {self.text}"
