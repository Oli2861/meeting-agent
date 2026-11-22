from dataclasses import dataclass

import numpy as np


@dataclass
class SpeechSegment:
    start: int
    end: int
    pcm: np.ndarray
    speaker: str
