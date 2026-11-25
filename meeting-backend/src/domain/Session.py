import uuid
from dataclasses import dataclass, field

from uuid6 import uuid7

from service.MeetingOutput import MeetingOutput
from service.SpeechSegmenter import SpeechSegmenter
from service.TurnTracker import TurnTracker


@dataclass
class Session:
    output: MeetingOutput
    speech_segmenter: SpeechSegmenter = field(default_factory=SpeechSegmenter)
    turn_tracker: TurnTracker = field(init=False)
    id: uuid.UUID = field(default_factory=uuid7)

    def __post_init__(self):
        self.turn_tracker = TurnTracker(
            self.speech_segmenter.audio, self.speech_segmenter.speakers
        )
