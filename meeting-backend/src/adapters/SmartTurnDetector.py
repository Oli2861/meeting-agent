import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import numpy as np
import onnxruntime
from huggingface_hub import hf_hub_download
from transformers import WhisperFeatureExtractor
from transformers.feature_extraction_utils import BatchFeature

from service.audio_utilities import SAMPLE_RATE as SAMPLING_RATE
from service.TurnDetector import PADDING_SECONDS

MODEL_REPO = "pipecat-ai/smart-turn-v3"
MODEL_FILE = "smart-turn-v3.2-cpu.onnx"
# https://github.com/pipecat-ai/smart-turn/blob/main/inference.py


class SmartTurnDetector:
    def __init__(self, model_path: Optional[str] = None) -> None:
        """
        model_path (str): local ONNX file; by default the CPU model is downloaded once into the Hugging Face cache.
        """
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.features = WhisperFeatureExtractor(chunk_length=8)
        path = model_path or hf_hub_download(MODEL_REPO, MODEL_FILE)
        self.session: onnxruntime.InferenceSession = self._build_session(path)

    def _build_session(self, model_path: str):
        options = onnxruntime.SessionOptions()
        options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
        options.inter_op_num_threads = 1
        return onnxruntime.InferenceSession(model_path, sess_options=options)

    def _get_last_seconds(self, audio: np.ndarray, seconds: int = 8) -> np.ndarray:
        audio = audio[-PADDING_SECONDS * SAMPLING_RATE :]  # last 8s
        audio = np.pad(
            audio, (PADDING_SECONDS * SAMPLING_RATE - len(audio), 0)
        )  # Padding with 0 at start
        return audio

    def _predict(self, pcm: np.ndarray) -> float:
        audio = self._get_last_seconds(pcm).astype(np.float32) / 32768
        f: BatchFeature = self.features(
            audio,
            sampling_rate=SAMPLING_RATE,
            return_tensors="np",
            padding="max_length",
            max_length=PADDING_SECONDS * SAMPLING_RATE,
            truncation=True,
            do_normalize=True,
        )
        x = f.input_features.reshape(1, 80, 800).astype(np.float32)
        y = self.session.run(None, {"input_features": x})
        prob = y[0][0].item()
        return float(prob)

    async def probability_complete(self, pcm: np.ndarray) -> float:
        return await asyncio.get_running_loop().run_in_executor(
            self.executor, self._predict, pcm
        )
