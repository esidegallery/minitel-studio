"""Phase-continuous FSK for the 1200-baud down channel (PROTOCOL.md §2).

:class:`Modulator` is a sample *source*: callers queue tones, silence and bytes, and a consumer
(the audio callback, or :func:`render_all` for a WAV) pulls samples with :meth:`Modulator.render`.

Two rules from the hardware session of 2026-12-03 shape it (PROTOCOL.md §2, carrier continuity):

- There is **one oscillator** for the whole session. Its phase is never reset: a frequency change
  only changes how fast the phase advances, so there is no click at a bit edge or at a join
  between two sends.
- When the queue runs dry while connected, the source keeps playing **mark** (1300 Hz) from that
  same oscillator. It never pads with zeros: any gap makes the Minitel drop back to F.

Bit lengths use a fractional bit clock: at 22050 Hz a bit is 18.375 samples, so bit edges fall
on the nearest whole sample at or before their exact time and the rounding never accumulates.
"""

import math
import threading
from collections import deque

import numpy as np

from minitel_studio.modem.uart import frame_bytes
from minitel_studio.videotex.codes import DOWN_BAUD, DOWN_MARK_HZ, DOWN_SPACE_HZ

TWO_PI = 2.0 * math.pi
DEFAULT_LEVEL_DBFS = -3.0  # the hxc WAVs that work on the Minitel peak at -3.1 dBFS [M]


def dbfs_to_amplitude(dbfs: float) -> float:
    return 10.0 ** (dbfs / 20.0)


class Modulator:
    """A queue of tones and bits played by one phase-continuous oscillator.

    Thread-safe: one thread may queue while another renders (the audio callback).
    """

    def __init__(
        self,
        rate: int,
        level_dbfs: float = DEFAULT_LEVEL_DBFS,
        baud: int = DOWN_BAUD,
        mark_hz: float = DOWN_MARK_HZ,
        space_hz: float = DOWN_SPACE_HZ,
    ) -> None:
        if rate <= 2 * max(mark_hz, space_hz):
            raise ValueError(f"sample rate {rate} Hz is too low for {space_hz} Hz")
        self.rate = rate
        self.amplitude = dbfs_to_amplitude(level_dbfs)
        self.baud = baud
        self.mark_hz = float(mark_hz)
        self.space_hz = float(space_hz)
        self.samples_per_bit = rate / baud
        # While True, an empty queue plays mark; while False it plays silence (not connected).
        self.fill_with_mark = True
        self._phase = 0.0  # radians, kept in [0, 2*pi)
        self._bit_clock = 0.0  # the fraction of a sample carried over from the last bit edge
        self._queue: deque[tuple[np.ndarray, float]] = deque()
        self._head = 0  # samples of the first queued chunk already rendered
        self._end = 0  # sample position (since the start) where the queued audio ends
        self._rendered = 0  # samples rendered since the start
        self._lock = threading.Lock()

    # --- queueing ----------------------------------------------------------------------------

    def queue_tone(self, hz: float, seconds: float) -> int:
        """Queue a steady tone. Returns the sample position where it ends."""
        return self._push(np.full(self._samples(seconds), float(hz)), self.amplitude)

    def queue_mark(self, seconds: float) -> int:
        return self.queue_tone(self.mark_hz, seconds)

    def queue_silence(self, seconds: float) -> int:
        """Queue silence. Only for the answer preamble, never while connected (module notes)."""
        # The phase keeps advancing at the mark rate, so the next tone starts with no jump.
        return self._push(np.full(self._samples(seconds), self.mark_hz), 0.0)

    def queue_bytes(self, data: bytes) -> int:
        """Queue ``data`` as 7E1 frames, back to back. Returns the end position."""
        bits = frame_bytes(data)
        if not bits.size:
            return self.position_of_end()
        with self._lock:
            lengths = self._bit_lengths(bits.size)
        freqs = np.repeat(np.where(bits == 1, self.mark_hz, self.space_hz), lengths)
        return self._push(freqs, self.amplitude)

    def clear(self) -> None:
        """Drop everything queued (hang-up)."""
        with self._lock:
            self._queue.clear()
            self._head = 0
            self._end = self._rendered

    def _samples(self, seconds: float) -> int:
        if seconds < 0:
            raise ValueError("duration must not be negative")
        return round(seconds * self.rate)

    def _bit_lengths(self, count: int) -> np.ndarray:
        # Bit k ends at the exact time clock + k * samples_per_bit; round that edge down.
        edges = np.floor(self._bit_clock + self.samples_per_bit * np.arange(1, count + 1))
        exact_end = self._bit_clock + self.samples_per_bit * count
        self._bit_clock = exact_end - edges[-1]
        return np.diff(edges, prepend=0.0).astype(np.int64)

    def _push(self, freqs: np.ndarray, amplitude: float) -> int:
        with self._lock:
            if not self._queue:
                # Mark filler may have played since the last chunk: new audio starts at the next
                # sample rendered, and its bit clock starts afresh (a new start bit).
                self._end = self._rendered
                self._head = 0
            if freqs.size:
                self._queue.append((freqs, amplitude))
                self._end += freqs.size
            return self._end

    # --- state -------------------------------------------------------------------------------

    @property
    def rendered(self) -> int:
        """Samples rendered since the start."""
        return self._rendered

    def position_of_end(self) -> int:
        """The sample position where the queued audio ends (now, if nothing is queued)."""
        with self._lock:
            return self._end if self._queue else self._rendered

    def pending(self) -> int:
        """Samples queued but not yet rendered."""
        with self._lock:
            return self._end - self._rendered if self._queue else 0

    # --- rendering ---------------------------------------------------------------------------

    def render(self, count: int) -> np.ndarray:
        """The next ``count`` mono samples as float32. Called from the audio callback."""
        freqs = np.empty(count)
        amps = np.empty(count)
        with self._lock:
            filled = 0
            while filled < count and self._queue:
                chunk, amplitude = self._queue[0]
                take = min(count - filled, chunk.size - self._head)
                freqs[filled : filled + take] = chunk[self._head : self._head + take]
                amps[filled : filled + take] = amplitude
                filled += take
                self._head += take
                if self._head == chunk.size:
                    self._queue.popleft()
                    self._head = 0
            if filled < count:
                freqs[filled:] = self.mark_hz
                amps[filled:] = self.amplitude if self.fill_with_mark else 0.0
                # The next data starts a new character: its bit clock starts afresh.
                self._bit_clock = 0.0
            self._rendered += count
            step = freqs * (TWO_PI / self.rate)
            phase = self._phase + np.cumsum(step) - step  # phase at each sample's start
            self._phase = float((self._phase + step.sum()) % TWO_PI)
        return (amps * np.sin(phase)).astype(np.float32)

    def render_all(self) -> np.ndarray:
        """Everything queued, as one array (for writing a WAV)."""
        return self.render(self.pending())


def to_channels(mono: np.ndarray, channels: int) -> np.ndarray:
    """The same samples in every channel, shape ``(frames, channels)``."""
    return np.repeat(mono.reshape(-1, 1), channels, axis=1)
