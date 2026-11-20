from typing import Counter, Optional, List

from domain.SpeakerSegment import SpeakerSegment


class SpeakerTimeline:
    def __init__(self) -> None:
        self.frames: List[SpeakerSegment] = []

    def add(self, s: SpeakerSegment) -> None:
        self.frames.append(s)

    def drop_before(self, start_index: int) -> None:
        self.frames = [f for f in self.frames if f.end > start_index]

    def speaker(self, start: int, end: int) -> Optional[str]:
        votes: Counter[str] = Counter()

        for f in self.frames:
            overlapping_frame_count = min(f.end, end) - max(f.start, start)

            if overlapping_frame_count > 0:
                for speaker in f.speakers:
                    votes[speaker] += overlapping_frame_count

        if not votes:
            return None

        return votes.most_common(1)[0][0]
