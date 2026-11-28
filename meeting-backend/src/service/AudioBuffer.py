import numpy as np

from service.audio_utilities import SAMPLE_RATE


class AudioBuffer:
    """
    Audio buffer with fields
    - max_samples = max_seconds (35) * SAMPLE_RATE (16000)
    - samples = empty 1d numpy array; buffer
    - first = stream position of the oldest sample the buffer holds
    """

    def __init__(self, max_seconds: float = 35) -> None:
        self.max_samples = int(max_seconds * SAMPLE_RATE)
        self.samples = np.empty(0, dtype=np.int16)
        self.first = 0

    def append(self, pcm: bytes):
        """
        Add a pcm block to the buffer.
        :param pcm (bytes): pcm audio block to append to the buffer in bytes
        """
        # < little-endian --> least significant byte first
        # 1 signed int
        # 2 bytes per value -> 16bit
        # --> read every 2 bytes as one 16-bit sample [-32768, 32767]
        self.samples = np.concatenate([self.samples, np.frombuffer(pcm, dtype="<i2")])
        # Samples over buffer limit which are dropped (current length - limit)
        overflow = len(self.samples) - self.max_samples
        # Positive overflow: Cut from the front (oldest ones)
        if overflow > 0:
            self.samples = self.samples[overflow:]
            self.first += overflow

    def cut(self, start: int, end: int) -> np.ndarray:
        """
        Return a copy of the samples between two stream positions; the buffer is unchanged.
        :param start (int): Stream position of the first sample (inclusive)
        :param end (int): Stream position after the last sample (exclusive)
        :raises ValueError: if start was already dropped from the buffer
        """
        if start < self.first:
            raise ValueError(f"samples {start}..{self.first} already dropped")
        return self.samples[start - self.first : end - self.first].copy()

    @property
    def last(self) -> int:
        return self.first + len(self.samples)
