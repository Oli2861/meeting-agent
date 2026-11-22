from dataclasses import dataclass, field
import uuid

from uuid6 import uuid7

from service.SpeechSegmenter import SpeechSegmenter


@dataclass
class Session:
    speech_segmenter: SpeechSegmenter = field(default_factory=SpeechSegmenter)
    id: uuid.UUID = field(default_factory=uuid7)
