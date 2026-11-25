import logging
from typing import List, Optional

from domain.SpeakerSegment import SpeakerSegment
from domain.SpeeckSegment import SpeechSegment
from service.AudioBuffer import AudioBuffer
from service.SpeakerTimeline import SpeakerTimeline
from service.StreamingVad import StreamingVad, VadEvent

MIN_SEGMENT_SAMPLES = int(0.3 * 16000)
MAX_SEGMENT_SAMPLES = 30 * 16000


class SpeechSegmenter:
    def __init__(self) -> None:
        # Audio buffer storing up to 35s of audio in a numpy array
        self.audio = AudioBuffer()
        # Voice activation detector yielding start / stop events given pcm blocks
        self.vad = StreamingVad()
        # Stores speaker segments (list of active speakers annotated with start + end
        self.speakers = SpeakerTimeline()
        self.speech_start = 0

    def segment(
        self,
        pcm: bytes,
        speakers: List[str],
    ) -> List[SpeechSegment]:
        # Prev buffer end = start of frame being added
        start = self.audio.last
        # Adds pcm frame to the audio buffer
        self.audio.append(pcm)
        # Updated buffer end
        end = self.audio.last
        # Add speakers
        self.speakers.add(SpeakerSegment(speakers=speakers, start=start, end=end))
        # Cleanup prev speakers -> keep only the ones that are being also in the audio buffer
        self.speakers.drop_before(self.audio.first)
        return self._process_speech_segments(pcm)

    def _cut(self, start: int, end: int) -> Optional[SpeechSegment]:
        """
        Cut speech segement from the audio buffer + speaker timeline.
        :param start (int): Start index
        :param end (int): End index
        returns: Speech segment or None for cases where the audio is outside the audio buffer / too short
        """
        if start < self.audio.first:
            logging.warning(
                "MeetingService: dropping speech %d..%d, longer than the audio buffer",
                start,
                end,
            )
            return
        if end - start < MIN_SEGMENT_SAMPLES:
            # Empty or negative when the cap fired during VAD's silence confirmation
            logging.info(
                "MeetingService: skipping short speech %d..%d",
                start,
                end,
            )
            return
        pcm = self.audio.cut(start, end)
        speaker = self.speakers.speaker(start, end)
        if speaker is None:
            speaker = "Unknown"
        return SpeechSegment(start=start, end=end, pcm=pcm, speaker=speaker)

    def _process_speech_segments(
        self,
        pcm: bytes,
    ) -> List[SpeechSegment]:
        """
        Process received speech segments:
        1. Auto-split & process frame if current speaking > 30s
        2. Detect speech segments based on VAD to process
        """
        segments = []
        for event in self.vad.feed(pcm):
            logging.info(event)
            if segment := self._handle_vad_event(event):
                segments.append(segment)
        if segment := self._handle_long_frames():
            segments.append(segment)
        return segments

    def close_at(self, end: int) -> Optional[SpeechSegment]:
        """
        Cut the remaining speech segment at end, dont wait for VAD's silence confirmation.
        """
        if not self.vad.speaking or end <= self.speech_start:
            return None
        segment = self._cut(self.speech_start, end)
        self.speech_start = end
        return segment

    def _handle_long_frames(self) -> Optional[SpeechSegment]:
        """
        Cut speech after 30s -> doesnt outgrow audio buffer
        """
        if (
            self.vad.speaking
            and self.audio.last - self.speech_start >= MAX_SEGMENT_SAMPLES
        ):
            segment = self._cut(self.speech_start, self.audio.last)
            if segment:
                self.speech_start = self.audio.last
                return segment
        return None

    def _handle_vad_event(self, event: VadEvent):
        if event.kind == "start":
            self.speech_start = event.sample
        elif event.kind == "end":
            return self._cut(self.speech_start, event.sample)
