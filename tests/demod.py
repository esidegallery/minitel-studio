"""A test-only V.23 demodulator for both directions, used to check the modulator by loopback and
to decode recordings: the hxc2001 WAVs (1200 baud, server to Minitel) and Tim's recording of
his keyboard (75 baud, Minitel to server). The live receive modem is a later phase and lives in
the package; this one only has to be clear and correct on clean recordings.

Pipeline: band-pass around the channel, mix to baseband at the centre of its two tones,
low-pass, then a phase discriminator: the phase step between samples is negative for the lower
tone (mark, 1) and positive for the higher one (space, 0). A UART then looks for a mark-to-space
edge, samples each bit at its middle and checks parity and the stop bit. After a character the
search restarts from the middle of the stop bit, so back-to-back characters are found.

The 75-baud channel needs sharp filters: in a recording of a live session our own 1300 Hz
carrier is about 13 dB louder than the Minitel's 390/450 Hz. So its filters are long, and all
filtering is done by FFT convolution to keep a 49 s recording quick.
"""

from dataclasses import dataclass

import numpy as np

from minitel_studio.videotex import codes


@dataclass(frozen=True)
class Channel:
    baud: int
    mark_hz: float
    space_hz: float
    band: tuple[float, float]  # band-pass edges, Hz
    lowpass_hz: float  # after mixing to baseband
    bandpass_taps_per_s: float  # filter lengths as a fraction of the sample rate
    lowpass_taps_per_s: float

    @property
    def centre_hz(self) -> float:
        return (self.mark_hz + self.space_hz) / 2


# Server to Minitel (PROTOCOL.md §3).
DOWN = Channel(codes.DOWN_BAUD, codes.DOWN_MARK_HZ, codes.DOWN_SPACE_HZ, (900.0, 2500.0), 700.0,
               1 / 400, 1 / 1200)
# Minitel to server (PROTOCOL.md §3). Filters after the reviewer's prototype: 300-560 Hz band,
# mix at 420 Hz, 110 Hz low-pass.
UP = Channel(codes.UP_BAUD, codes.UP_MARK_HZ, codes.UP_SPACE_HZ, (300.0, 560.0), 110.0,
             1 / 80, 1 / 80)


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


def _taps(rate: int, per_s: float) -> int:
    return int(rate * per_s) | 1  # odd, so the filter has no half-sample delay


def _filter(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """``np.convolve(x, h, mode="same")`` by FFT; x may be complex."""
    n = x.size + h.size - 1
    size = 1 << (n - 1).bit_length()
    y = np.fft.ifft(np.fft.fft(x, size) * np.fft.fft(h, size))[:n]
    if not np.iscomplexobj(x):
        y = y.real
    first = (h.size - 1) // 2
    return y[first : first + x.size]


def bandpass(x: np.ndarray, rate: int, channel: Channel = DOWN) -> np.ndarray:
    taps = _taps(rate, channel.bandpass_taps_per_s)
    lo = _fir_lowpass(channel.band[0], rate, taps)
    hi = _fir_lowpass(channel.band[1], rate, taps)
    return _filter(np.asarray(x, dtype=np.float64), hi - lo)


def discriminate(x: np.ndarray, rate: int, channel: Channel = DOWN) -> np.ndarray:
    """Instantaneous frequency minus the channel's centre, in Hz, one value per sample."""
    t = np.arange(x.size) / rate
    z = bandpass(x, rate, channel) * np.exp(-2j * np.pi * channel.centre_hz * t)
    z = _filter(z, _fir_lowpass(channel.lowpass_hz, rate, _taps(rate, channel.lowpass_taps_per_s)))
    step = np.angle(z[1:] * np.conj(z[:-1]))
    return np.concatenate([[0.0], step * rate / (2 * np.pi)])


def bits_signal(x: np.ndarray, rate: int, channel: Channel = DOWN) -> np.ndarray:
    """1 where the line is at mark (the lower tone), 0 at space (the higher one)."""
    return (discriminate(x, rate, channel) < 0).astype(np.uint8)


def decode(x: np.ndarray, rate: int, channel: Channel = DOWN) -> list[Char]:
    line = bits_signal(x, rate, channel)
    spb = rate / channel.baud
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


def decode_bytes(x: np.ndarray, rate: int, channel: Channel = DOWN) -> bytes:
    return bytes(c.byte for c in decode(x, rate, channel))
