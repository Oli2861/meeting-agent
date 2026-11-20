import io
import wave

SAMPLE_RATE = 16000


def pcm_to_wav(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> io.BytesIO:
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)  # 1 -> 8 bit audio; we have 16 bit PCM samples
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    wav.seek(0)
    return wav
