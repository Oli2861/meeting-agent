import struct
import wave

from service.audio_utilities import SAMPLE_RATE, pcm_to_wav


def test_pcm_to_wav_writes_16bit_mono_header_and_samples():
    samples = [0, 1, -1, 32767, -32768]
    pcm = struct.pack(f"<{len(samples)}h", *samples)

    with wave.open(pcm_to_wav(pcm), "rb") as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getframerate() == SAMPLE_RATE
        assert w.getnframes() == len(samples)
        assert w.readframes(w.getnframes()) == pcm


def test_pcm_to_wav_uses_given_sample_rate():
    with wave.open(pcm_to_wav(b"\x00\x00", sample_rate=48000), "rb") as w:
        assert w.getframerate() == 48000


def test_pcm_to_wav_is_readable_from_start():
    wav = pcm_to_wav(b"\x00\x00")
    assert wav.read(4) == b"RIFF"
