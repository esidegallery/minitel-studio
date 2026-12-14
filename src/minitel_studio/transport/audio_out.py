"""Send-only audio link to the Minitel: the MVP's "Send to Minitel" (no receive yet).

:class:`Sender` owns one ``sounddevice`` output stream and one :class:`Modulator`. Its states:

- **idle**: no stream, no sound.
- **connecting**: the stream is open and the preamble (PROTOCOL.md §4) is playing. The carrier
  starts first: the user presses Connexion/Fin while it plays (within ``CONNECT_WINDOW_S``),
  because a Minitel with no carrier drops back to F within a second (PROTOCOL.md §4 [V]).
- **connected**: the preamble has played. Data goes out as it is queued and, between sends, the
  same oscillator keeps playing mark (1300 Hz), because any break in the carrier drops the Minitel
  back to F (PROTOCOL.md §2, carrier continuity [V]).

:meth:`Sender.hangup` stops the stream and returns to idle. The first :meth:`Sender.send` from
idle plays the preamble then the data; later sends while connected play only the data.

From idle, the device is looked up afresh (PortAudio is restarted to see a card plugged in
since): ``device_out``, else the device chosen in the editor (``settings``), else the USB card,
else :class:`~minitel_studio.transport.devices.NeedsChoice`. Never the system default.

The audio callback only *pulls* samples from the modulator: it never waits, allocates a stream
or touches the network. ``sounddevice`` is imported on first use, never at import time.
"""

import threading
import time
from enum import StrEnum
from types import ModuleType
from typing import Any

from minitel_studio.config import AudioConfig, ModemConfig
from minitel_studio.modem.modulator import Modulator
from minitel_studio.modem.preamble import queue_preamble
from minitel_studio.settings import Settings
from minitel_studio.transport.devices import (
    AudioUnavailable,
    DeviceSnapshot,
    OutputChoice,
    choose_output,
    load_sounddevice,
    query_devices,
    rescan_devices,
)

CHANNELS = 2  # the same samples in both: a mono cable may be wired to either side
POLL_S = 0.02  # how often wait_sent checks the play position
# The smallest output buffer we ask for. PortAudio's "high" latency is about 0.2 s under MME but
# only about 0.02 s under WASAPI (measured, DECISIONS.md 2026-12-14). Send-only, so a big buffer
# costs nothing, and it keeps a slow moment in Python from leaving a gap in the carrier.
MIN_LATENCY_S = 0.2


class State(StrEnum):
    IDLE = "idle"
    CONNECTING = "connecting"
    CONNECTED = "connected"


class Sender:
    def __init__(
        self,
        audio: AudioConfig,
        modem: ModemConfig,
        sounddevice: ModuleType | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.audio = audio
        self.modem = modem
        # Where the device chosen in the editor is saved. None: no saved choice is used.
        self.settings = settings
        self._sd = sounddevice
        self._lock = threading.RLock()
        self._stream: Any = None
        self._modulator: Modulator | None = None
        self._choice: OutputChoice | None = None
        self._preamble_end = 0
        self._latency_samples = 0
        self.underflows = 0  # callbacks where PortAudio reported an output underflow

    # --- device ------------------------------------------------------------------------------

    def _sounddevice(self) -> ModuleType:
        if self._sd is None:
            self._sd = load_sounddevice()
        return self._sd

    def snapshot(self, rescan: bool = False) -> DeviceSnapshot:
        """The device list. With ``rescan``, restart PortAudio first so a card plugged in since
        is seen (only when no stream is open)."""
        sd = self._sounddevice()
        with self._lock:
            if rescan and self._stream is None:
                rescan_devices(sd)
            return query_devices(sd)

    def choose_device(self, rescan: bool = False) -> OutputChoice:
        """Look the output device up again (see choose_output for the order). Raises
        ``NeedsChoice`` when the user must choose one."""
        with self._lock:
            self._choice = None
            saved = self.settings.output_device() if self.settings else None
            choice = choose_output(
                self.snapshot(rescan), self.audio.device_out, self.audio.host_api, saved
            )
            self._choice = choice
        return choice

    @property
    def choice(self) -> OutputChoice | None:
        return self._choice

    def name(self) -> str:
        """The output device and its host API, for logs and the status bar."""
        choice = self._choice or self.choose_device()
        return choice.name()

    # --- state -------------------------------------------------------------------------------

    @property
    def rate(self) -> int:
        return self._modulator.rate if self._modulator else 0

    def played(self) -> int:
        """Samples that have reached the speaker (rendered minus the output latency)."""
        mod = self._modulator
        return max(0, mod.rendered - self._latency_samples) if mod else 0

    def _check_stream(self) -> None:
        # A stream stops by itself if the device disappears (the card was unplugged).
        if self._stream is not None and not getattr(self._stream, "active", True):
            self.hangup()

    @property
    def state(self) -> State:
        with self._lock:
            self._check_stream()
            if self._stream is None:
                return State.IDLE
            if self.played() < self._preamble_end:
                return State.CONNECTING
            return State.CONNECTED

    # --- sending -----------------------------------------------------------------------------

    def send(self, data: bytes) -> int:
        """Queue ``data``; from idle, open the stream and play the preamble first.

        Returns a ticket for :meth:`wait_sent` (the sample position where ``data`` ends).
        """
        with self._lock:
            if self._stream is None:
                self._open()
            assert self._modulator is not None
            return self._modulator.queue_bytes(data)

    def _open(self) -> None:
        sd = self._sounddevice()
        choice = self.choose_device(rescan=True)
        device = choice.device
        # The device's own rate: WASAPI and Core Audio then need no resampling, and the
        # modulator's fractional bit clock handles any rate (DECISIONS.md).
        rate = round(device.default_samplerate) or self.audio.sample_rate
        channels = min(CHANNELS, device.max_output_channels)
        modulator = Modulator(rate, self.audio.output_level_dbfs)
        self._preamble_end = queue_preamble(modulator, self.modem)

        def callback(outdata: Any, frames: int, _time: Any, status: Any) -> None:
            if status.output_underflow:
                self.underflows += 1
            outdata[:] = modulator.render(frames).reshape(-1, 1)

        try:
            stream = sd.OutputStream(
                samplerate=rate,
                device=device.index,
                channels=channels,
                dtype="float32",
                blocksize=self.audio.blocksize,
                # Send-only, so latency costs nothing; a large buffer guards against underflows,
                # which would put gaps in the carrier.
                latency=max(device.default_high_output_latency, MIN_LATENCY_S),
                callback=callback,
            )
            stream.start()
        except Exception as e:  # sounddevice raises PortAudioError, or ValueError for settings
            raise AudioUnavailable(f"Could not play to {choice.name()}: {e}") from None
        self._modulator = modulator
        self._latency_samples = round(float(stream.latency) * rate)
        self._stream = stream
        self.underflows = 0

    def wait_sent(self, ticket: int, timeout: float | None = None) -> bool:
        """Block until the audio up to ``ticket`` has played. False on hang-up or timeout."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            with self._lock:
                self._check_stream()
                if self._stream is None:
                    return False
                if self.played() >= ticket:
                    return True
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(POLL_S)

    def seconds_to_data(self) -> float:
        """How long until the preamble ends and the first byte plays (0 once connected)."""
        with self._lock:
            if self._stream is None or not self.rate:
                return 0.0
            return max(0, self._preamble_end - self.played()) / self.rate

    @property
    def preamble_end(self) -> int:
        """The sample position where the preamble ends (0 when idle)."""
        return self._preamble_end

    def seconds_left(self, ticket: int) -> float:
        """Roughly how long until ``ticket`` has played (0 when done or idle)."""
        with self._lock:
            if self._stream is None or not self.rate:
                return 0.0
            return max(0, ticket - self.played()) / self.rate

    def hangup(self) -> None:
        """Stop the carrier. The Minitel goes back to F."""
        with self._lock:
            stream, self._stream = self._stream, None
            self._modulator = None
            self._preamble_end = 0
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001 - the device may already be gone (unplugged)
                pass
