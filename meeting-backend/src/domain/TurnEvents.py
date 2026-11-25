from dataclasses import dataclass

import numpy as np


@dataclass
class TurnEnded:
    start: int
    end: int
    speaker: str


@dataclass
class TurnCheck:
    check_id: int
    audio: np.ndarray
