import logging
from typing import Optional, Tuple

from domain.TurnEvents import TurnCheck, TurnEnded
from service.audio_utilities import SAMPLE_RATE
from service.AudioBuffer import AudioBuffer
from service.SpeakerTimeline import SpeakerTimeline
from service.StreamingVad import StreamingVad
from service.TurnDetector import PADDING_SECONDS

FALLBACK_SILENCE = 3 * SAMPLE_RATE
PRE_SPEECH = 0.5 * SAMPLE_RATE


class TurnTracker:
    def __init__(self, audio: AudioBuffer, speaker_timeline: SpeakerTimeline) -> None:
        self.audio = audio
        self.vad = StreamingVad(min_silence_ms=200)
        self.turn_start: Optional[int] = None
        self.pause_at: Optional[int] = None
        self.check_id_counter = 0  # Identifies newest check
        self.speaker_timeline = speaker_timeline

    def feed(self, pcm: bytes) -> Tuple[Optional[TurnCheck], Optional[TurnEnded]]:
        checks = []
        for event in self.vad.feed(pcm):
            if event.kind == "start":
                # Update turn start if not set
                if self.turn_start is None:
                    self.turn_start = event.sample
                self.pause_at = None
                self.check_id_counter += 1
            else:
                if self.turn_start is None:
                    logging.warning("TurnTracker: pause at %d without a turn start", event.sample)
                    continue
                self.pause_at = event.sample
                self.check_id_counter += 1
                start = max(
                    self.turn_start - PRE_SPEECH,
                    self.audio.first,
                    event.sample - PADDING_SECONDS * SAMPLE_RATE,
                )
                start = int(start)
                checks.append(
                    TurnCheck(
                        check_id=self.check_id_counter,
                        audio=self.audio.cut(start, event.sample),
                    ),
                )

        if len(checks) > 1:
            logging.warning("More than one turn end detected: %s", [c.check_id for c in checks])
            return checks[-1], None
        if len(checks) == 1:
            return checks[0], None

        if (
            self.pause_at is not None
            and self.audio.last - self.pause_at > FALLBACK_SILENCE
        ):
            return None, self._end_turn()
        return None, None

    def on_prediction(self, check_id: int, prob: float) -> Optional[TurnEnded]:
        if check_id != self.check_id_counter or prob < 0.5:
            return None
        return self._end_turn()

    def _end_turn(self) -> Optional[TurnEnded]:
        start, end = self.turn_start, self.pause_at
        self.turn_start = None
        self.pause_at = None
        self.check_id_counter += 1
        if start is None or end is None:
            logging.warning("TurnTracker: turn end without start (%s) or pause (%s)", start, end)
            return None

        speaker = self.speaker_timeline.speaker(start, end)
        speaker = speaker if speaker else "Unknown"
        return TurnEnded(start=start, end=end, speaker=speaker)
