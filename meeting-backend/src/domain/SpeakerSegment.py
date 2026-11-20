from pydantic import BaseModel
from typing import List


class SpeakerSegment(BaseModel):
    start: int
    end: int
    speakers: List[str]
