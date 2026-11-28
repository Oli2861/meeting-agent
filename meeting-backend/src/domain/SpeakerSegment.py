from typing import List

from pydantic import BaseModel


class SpeakerSegment(BaseModel):
    start: int
    end: int
    speakers: List[str]
