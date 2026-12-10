import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import mlx_whisper
import numpy as np

from service.Transcriber import Transcriber

MLX_WHISPER_REPO = "mlx-community/whisper-large-v3-turbo"


class MlxWhisperTranscriber(Transcriber):
    def __init__(
        self,
        model_repo: str = MLX_WHISPER_REPO,
        language: Optional[str] = "de",
        warmup: bool = True,
    ) -> None:
        self.model_repo = model_repo
        self.language = language
        self.executor = ThreadPoolExecutor(max_workers=1)  # ordered queue
        if warmup:
            # Load weights and compile Metal kernels at startup instead of on the first turn
            self._transcribe(np.zeros(1600, dtype=np.int16))

    def _transcribe(self, pcm: np.ndarray) -> str:
        audio_input = pcm.astype(np.float32) / 32768.0
        result = mlx_whisper.transcribe(
            audio_input,
            path_or_hf_repo=self.model_repo,
            language=self.language,
            condition_on_previous_text=False,
        )
        return str(result.get("text", "")).strip()

    async def transcribe(self, pcm: np.ndarray) -> str:
        return await asyncio.get_running_loop().run_in_executor(
            self.executor, self._transcribe, pcm
        )

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
