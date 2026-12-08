"""A stand-in for the ``sounddevice`` module, enough for device listing and output streams.

Tests drive the audio callback by hand with :meth:`FakeStream.pump`, so the Sender's state
machine and its output can be checked without a sound card.
"""

from types import SimpleNamespace

import numpy as np


class PortAudioError(Exception):
    pass


class FakeStream:
    def __init__(self, sd: "FakeSoundDevice", **kwargs) -> None:
        if sd.fail_open:
            raise PortAudioError("Invalid device")
        self.sd = sd
        self.kwargs = kwargs
        self.callback = kwargs["callback"]
        self.channels = kwargs["channels"]
        self.latency = sd.latency_s
        self.active = False
        self.closed = False
        self.output: list[np.ndarray] = []
        sd.streams.append(self)

    def start(self) -> None:
        self.active = True

    def stop(self) -> None:
        self.active = False

    def close(self) -> None:
        self.closed = True

    def pump(self, frames: int, underflow: bool = False) -> np.ndarray:
        """Run one callback; return the block it wrote (all channels)."""
        out = np.full((frames, self.channels), np.nan, dtype=np.float32)
        self.callback(out, frames, None, SimpleNamespace(output_underflow=underflow))
        self.output.append(out.copy())
        return out

    def pump_seconds(self, seconds: float, block: int = 480) -> None:
        for _ in range(round(seconds * self.kwargs["samplerate"] / block)):
            self.pump(block)

    def mono(self) -> np.ndarray:
        return np.concatenate(self.output)[:, 0] if self.output else np.zeros(0)


class FakeSoundDevice:
    """One host API, an internal speaker and the USB card (as macOS names it).

    Like PortAudio, it keeps the device list it had when it started: a card added to
    ``plugged`` (or removed) shows in ``devices`` only after ``_terminate``/``_initialize``.
    """

    PortAudioError = PortAudioError

    def __init__(self, devices: list[dict] | None = None, rate: float = 48000.0) -> None:
        self.hostapis = [
            {"name": "Core Audio", "default_input_device": 0, "default_output_device": 1},
        ]
        self.devices = devices or [
            _dev(0, "MacBook Air Microphone", 1, 0, rate),
            _dev(1, "MacBook Air Speakers", 0, 2, rate),
            _dev(2, "USB PnP Sound Device", 1, 2, rate),
        ]
        self.plugged = list(self.devices)  # what is really connected
        self.rescans = 0
        self.default = SimpleNamespace(hostapi=0)
        self.latency_s = 0.05
        self.fail_open = False
        self.streams: list[FakeStream] = []

    def query_hostapis(self) -> list[dict]:
        return self.hostapis

    def query_devices(self, kind: str | None = None):
        if kind == "output":
            return self.devices[self.hostapis[0]["default_output_device"]]
        if kind == "input":
            return self.devices[self.hostapis[0]["default_input_device"]]
        return self.devices

    def _terminate(self) -> None:
        pass

    def _initialize(self) -> None:
        self.devices = list(self.plugged)
        self.rescans += 1

    def unplug(self, name: str) -> None:
        self.plugged = [d for d in self.plugged if d["name"] != name]

    def plug(self, device: dict) -> None:
        self.plugged.append(device)

    def get_portaudio_version(self) -> tuple[int, str]:
        return (1, "PortAudio fake")

    def OutputStream(self, **kwargs) -> FakeStream:  # noqa: N802 - mirrors sounddevice
        return FakeStream(self, **kwargs)


def _dev(index: int, name: str, inputs: int, outputs: int, rate: float) -> dict:
    return {
        "index": index,
        "name": name,
        "hostapi": 0,
        "max_input_channels": inputs,
        "max_output_channels": outputs,
        "default_samplerate": rate,
    }
