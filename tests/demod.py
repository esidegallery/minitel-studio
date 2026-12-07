"""A test-only 1200-baud V.23 demodulator, used to check the modulator by loopback and to
decode the hxc2001 WAVs. The live receive modem (75 baud) is a later phase and lives in the
package; this one only has to be clear and correct on clean signals.

Pipeline: band-pass 900-2500 Hz, mix to baseband at 1700 Hz (the centre of 1300 and 2100 Hz),
low-pass, then a phase discriminator: the phase step between samples is negative for 1300 Hz
(mark, 1) and positive for 2100 Hz (space, 0). A UART then looks for a mark-to-space edge,
samples each bit at its middle and checks parity and the stop bit. After a character the search
restarts from the middle of the stop bit, so back-to-back characters are found.
"""

from dataclasses import dataclass

import numpy as np

CENTRE_HZ = 1700.0
BAND = (900.0, 2500.0)
BAUD = 1200


@dataclass(frozen=True)
class Char:
    byte: int
    parity_ok: bool
    stop_ok: bool
    start: int  # sample index of the start bit's leading edge


def _fir_lowpass(cutoff_hz: float, rate: int, taps: int) -> np.ndarray:
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * cutoff_hz / rate * n) * np.hamming(taps)
    return h / h.sum()


def bandpass(x: np.ndarray, rate: int) -> np.ndarray:
    taps = (int(rate / 400) | 1)
    lo = _fir_lowpass(BAND[0], rate, taps)
    hi = _fir_lowpass(BAND[1], rate, taps)
    return np.convolve(x, hi - lo, mode="same")


def discriminate(x: np.ndarray, rate: int) -> np.ndarray:
    """Instantaneous frequency minus 1700 Hz, in Hz, one value per sample."""
    t = np.arange(x.size) / rate
    z = bandpass(x, rate) * np.exp(-2j * np.pi * CENTRE_HZ * t)
    z = np.convolve(z, _fir_lowpass(700.0, rate, int(rate / 1200) | 1), mode="same")
    step = np.angle(z[1:] * np.conj(z[:-1]))
    return np.concatenate([[0.0], step * rate / (2 * np.pi)])


def bits_signal(x: np.ndarray, rate: int) -> np.ndarray:
    """1 where the line is at mark (1300 Hz), 0 at space (2100 Hz)."""
    return (discriminate(x, rate) < 0).astype(np.uint8)


def decode(x: np.ndarray, rate: int) -> list[Char]:
    line = bits_signal(x, rate)
    spb = rate / BAUD
    chars = []
    i = 1
    n = line.size
    while True:
        # Find the next mark-to-space edge (a start bit).
        edges = np.flatnonzero((line[i - 1 : -1] == 1) & (line[i:] == 0))
        if not edges.size:
            break
        start = i + int(edges[0])
        last_sample = start + int(9.5 * spb)
        if last_sample >= n:
            break
        if line[start + int(0.5 * spb)] != 0:  # glitch, not a start bit
            i = start + 1
            continue
        bits = [int(line[start + int((k + 0.5) * spb)]) for k in range(1, 10)]
        data, parity, stop = bits[:7], bits[7], bits[8]
        byte = sum(b << k for k, b in enumerate(data))
        chars.append(Char(byte, (sum(data) + parity) % 2 == 0, stop == 1, start))
        i = start + int(9.5 * spb)  # middle of the stop bit
    return chars


def decode_bytes(x: np.ndarray, rate: int) -> bytes:
    return bytes(c.byte for c in decode(x, rate))
