import asyncio
from typing import Protocol
from faster_whisper import WhisperModel
import numpy as np
from concurrent.futures import ThreadPoolExecutor


class Transcriber(Protocol):
    def _transcribe(self, pcm: np.ndarray) -> str: ...
    async def transcribe(self, pcm: np.ndarray) -> str: ...
    def close(self) -> None: ...


# https://github.com/SYSTRAN/faster-whisper
# https://arxiv.org/abs/2307.14743
class WhisperTranscriber(Transcriber):
    def __init__(self, model_size: str = "small") -> None:
        self.model = WhisperModel(model_size, device="cpu", compute_type="int8")
        self.executor = ThreadPoolExecutor(max_workers=1)  # ordered queue

    def _transcribe(self, pcm: np.ndarray) -> str:
        audio_input = pcm.astype(np.float32) / 32768
        segments, _ = self.model.transcribe(audio_input, vad_filter=False)
        return " ".join(s.text.strip() for s in segments)

    async def transcribe(self, pcm: np.ndarray) -> str:
        return await asyncio.get_running_loop().run_in_executor(
            self.executor, self._transcribe, pcm
        )

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
