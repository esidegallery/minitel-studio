"""WAV read and write through the stdlib ``wave`` module.

Samples are float arrays in -1..1. Reading mixes multi-channel files down to mono, because every
recording we analyse is a single phone line. Writing is 16-bit PCM, mono or one column per channel.
"""

import wave
from pathlib import Path

import numpy as np

_INT_SCALE = {1: 128.0, 2: 32768.0, 4: 2147483648.0}
_INT_DTYPE = {2: "<i2", 4: "<i4"}


class WavError(ValueError):
    """The file is not a WAV this module can read."""


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Return ``(mono float64 samples, sample rate)``."""
    try:
        with wave.open(str(path), "rb") as w:
            channels = w.getnchannels()
            width = w.getsampwidth()
            rate = w.getframerate()
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as e:
        raise WavError(f"{path}: not a PCM WAV file ({e})") from None
    if width == 1:
        data = np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0
    elif width in _INT_DTYPE:
        data = np.frombuffer(raw, dtype=_INT_DTYPE[width]).astype(np.float64)
    else:
        raise WavError(f"{path}: {8 * width}-bit samples are not supported")
    data = data.reshape(-1, channels).mean(axis=1) / _INT_SCALE[width]
    return data, rate


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    """Write 16-bit PCM. ``samples`` is 1-D (mono) or ``(frames, channels)``."""
    samples = np.asarray(samples, dtype=np.float64)
    channels = 1 if samples.ndim == 1 else samples.shape[1]
    pcm = np.clip(np.round(samples * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
