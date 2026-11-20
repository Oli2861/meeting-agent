from typing import List, Literal

from pydantic import BaseModel
from service.audio_utilities import SAMPLE_RATE
import numpy as np
import torch

from silero_vad import VADIterator, load_silero_vad

d = {16000: 512}  # Silero requires 512 samples at 16 kHz
WINDOW = d[SAMPLE_RATE]
SAMPLE_RANGE_16_BIT_INT_SIGNED = pow(2, 15)


class VadEvent(BaseModel):
    kind: Literal["start", "end"]
    sample: int  # pos in audio stream counted in samples; divide by 16000 for seconds


class StreamingVad:
    def __init__(self) -> None:
        self.iterator = VADIterator(
            load_silero_vad(),
            sampling_rate=SAMPLE_RATE,
            threshold=0.5,
            min_silence_duration_ms=500,
            speech_pad_ms=30,
        )
        self.pending = np.empty(0, dtype=np.int16)  # array of 16 bit signed ints

    @property
    def speaking(self) -> bool:
        return self.iterator.triggered

    def feed(self, pcm: bytes) -> List[VadEvent]:
        # Add new block to buffer
        self.pending = np.concatenate([self.pending, np.frombuffer(pcm, dtype="<i2")])

        events: List[VadEvent] = []
        while len(self.pending) >= WINDOW:
            # Used window = first window-elements
            # Remove used window from pending list
            window, self.pending = self.pending[:WINDOW], self.pending[WINDOW:]
            tensor = torch.from_numpy(
                window.astype(np.float32) / SAMPLE_RANGE_16_BIT_INT_SIGNED
            )
            event = self.iterator(tensor)
            if event:
                ((kind, sample),) = event.items()
                events.append(VadEvent(kind=kind, sample=sample))
        return events

    def reset(self):
        self.iterator.reset_states()
        self.pending = np.empty(0, dtype=np.int16)
