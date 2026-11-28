import asyncio
from concurrent.futures import ThreadPoolExecutor
from math import gcd
from typing import Optional

import numpy as np
from huggingface_hub import hf_hub_download
from piper import PiperVoice
from scipy.signal import resample_poly

from service.audio_utilities import SAMPLE_RATE

VOICES_REPO = "rhasspy/piper-voices"
VOICE_EN = "en/en_US/lessac/medium/en_US-lessac-medium"
VOICE_DE = "de/de_DE/thorsten/medium/de_DE-thorsten-medium"
# https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md


class PiperTextToSpeech:
    def __init__(self, model_path: Optional[str] = None) -> None:
        """
        model_path (str): local ONNX voice with its .onnx.json next to it
        """
        self.executor = ThreadPoolExecutor(max_workers=1)
        if model_path is None:
            hf_hub_download(VOICES_REPO, f"{VOICE_DE}.onnx.json")
            model_path = hf_hub_download(VOICES_REPO, f"{VOICE_DE}.onnx")
        self.voice = PiperVoice.load(model_path)

    def _synthesize(self, text: str) -> bytes:
        chunks = [
            to_sample_rate(c.audio_int16_array, c.sample_rate)
            for c in self.voice.synthesize(text)
        ]
        if not chunks:
            return b""
        return np.concatenate(chunks).tobytes()

    async def synthesize(self, msg: str) -> bytes:
        """16 kHz mono int16 pcm of msg."""
        return await asyncio.get_running_loop().run_in_executor(
            self.executor, self._synthesize, msg
        )

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)


def to_sample_rate(pcm: np.ndarray, rate: int) -> np.ndarray:
    """Resample int16 pcm from rate to SAMPLE_RATE."""
    if rate == SAMPLE_RATE:
        return pcm
    g = gcd(SAMPLE_RATE, rate)
    resampled = resample_poly(pcm.astype(np.float32), SAMPLE_RATE // g, rate // g)
    return np.clip(resampled, -32768, 32767).astype(np.int16)
