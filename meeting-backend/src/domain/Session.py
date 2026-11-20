from dataclasses import dataclass, field
import uuid

from service.AudioBuffer import AudioBuffer
from service.SpeakerTimeline import SpeakerTimeline
from service.StreamingVad import StreamingVad
from uuid6 import uuid7


@dataclass
class Session:
    speech_start: int = 0
    audio: AudioBuffer = field(default_factory=AudioBuffer)
    speakers: SpeakerTimeline = field(default_factory=SpeakerTimeline)

    id: uuid.UUID = field(default_factory=uuid7)
    vad: StreamingVad = field(default_factory=StreamingVad)
