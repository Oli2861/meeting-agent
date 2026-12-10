import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, Optional

import numpy as np
from faster_whisper import WhisperModel

from service.Transcriber import Transcriber


# https://github.com/SYSTRAN/faster-whisper
# https://arxiv.org/abs/2307.14743
class WhisperTranscriber(Transcriber):
    def __init__(
        self,
        model_size: str = "large-v3-turbo",
        device: Literal["cpu", "mps", "cuda"] = "mps",
        compute_type: Literal["int8", "int16", "float16", "bfloat16"] = "float16",
        language: Optional[str] = "de",
    ) -> None:
        if device == "cpu" and compute_type != "int8":
            raise ValueError(f"{compute_type} is not supported on cpu, use int8")
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        self.executor = ThreadPoolExecutor(max_workers=1)  # ordered queue
        # make sure langauge is supported by model
        supported = self.model.supported_languages
        if language not in supported:
            raise ValueError(
                f"Language {language} is not among the languages Whisper supports ({supported})"
            )
        self.language = language

    def _transcribe(self, pcm: np.ndarray) -> str:
        audio_input = pcm.astype(np.float32) / 32768
        segments, _ = self.model.transcribe(
            audio_input,
            vad_filter=False,
            language=self.language,
            beam_size=1,  # Decode only  1 instead of 5 hypothesis for speed up
        )
        return " ".join(s.text.strip() for s in segments)

    async def transcribe(self, pcm: np.ndarray) -> str:
        return await asyncio.get_running_loop().run_in_executor(
            self.executor, self._transcribe, pcm
        )

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
