from dataclasses import dataclass, field
import uuid

from service.AudioBuffer import AudioBuffer
from service.StreamingVad import StreamingVad
from uuid6 import uuid7


@dataclass
class Session:
    speech_start: int = 0
    audio: AudioBuffer = field(default_factory=AudioBuffer)
    vad: StreamingVad = field(default_factory=StreamingVad)
    id: uuid.UUID = field(default_factory=uuid7)
