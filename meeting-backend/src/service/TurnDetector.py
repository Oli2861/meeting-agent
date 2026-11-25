from typing import Protocol

import numpy as np

PADDING_SECONDS = 8  # Smart Turn looks at the last 8 s of a turn


class TurnDetector(Protocol):
    async def probability_complete(self, pcm: np.ndarray) -> float: ...
