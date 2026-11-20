from typing import Protocol, List

from uuid import UUID
from domain.TranscriptionSegment import TranscriptSegment


class TranscriptionStore(Protocol):
    def add(self, segment: TranscriptSegment) -> None: ...
    def list(self, session_id: UUID) -> List[TranscriptSegment]: ...
