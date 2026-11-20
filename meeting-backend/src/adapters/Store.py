from typing import List
from uuid import UUID

from domain.TranscriptionSegment import TranscriptSegment
from service.TranscriptionStore import TranscriptionStore


class InMemoryTranscriptStore(TranscriptionStore):
    def __init__(self) -> None:
        self.segments: List[TranscriptSegment] = []

    def add(self, segment: TranscriptSegment):
        self.segments.append(segment)

    def list(self, session_id: UUID) -> List[TranscriptSegment]:
        return [s for s in self.segments if s.session_id == session_id]
