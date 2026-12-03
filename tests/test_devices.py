"""Tests for mts devices: formatting (with fake data) and friendly failures."""

import pytest

from minitel_studio import cli
from minitel_studio.transport import devices
from minitel_studio.transport.devices import (
    AudioUnavailable,
    Device,
    DeviceSnapshot,
    HostApi,
    clean_name,
    format_devices,
)

# Shaped like a real Windows machine with a CM108 USB card: one physical card appears as
# separate input and output devices, once per host API, with MME names cut to 31 characters.
WINDOWS = DeviceSnapshot(
    host_apis=[
        HostApi(0, "MME", default_input=1, default_output=2),
        HostApi(1, "Windows WDM-KS", default_input=None, default_output=None),
        HostApi(2, "Windows WASAPI", default_input=3, default_output=4),
    ],
    devices=[
        Device(0, "Microsoft Sound Mapper - Input", 0, 2, 0, 44100.0),
        Device(1, "Microphone (USB Audio Device)", 0, 1, 0, 44100.0),
        Device(2, "Speakers (USB Audio Device)", 0, 0, 2, 44100.0),
        Device(3, "Microphone (USB Audio Device)", 2, 1, 0, 48000.0),
        Device(4, "Speakers (USB Audio Device)", 2, 0, 2, 48000.0),
        Device(5, "Headset (bthhfenum.sys,#2;%1\r\n;(AirPods))", 1, 1, 0, 8000.0),
    ],
    default_input=1,
    default_output=2,
    portaudio_version="PortAudio V19.7.0",
    default_host_api=0,
)

MAC = DeviceSnapshot(
    host_apis=[HostApi(0, "Core Audio", default_input=0, default_output=1)],
    devices=[
        Device(0, "MacBook Pro Microphone", 0, 1, 0, 48000.0),
        Device(1, "MacBook Pro Speakers", 0, 0, 2, 48000.0),
        Device(2, "USB Audio Device", 0, 1, 2, 48000.0),
    ],
    default_input=0,
    default_output=1,
)


def test_windows_groups_wasapi_then_mme_first() -> None:
    text = format_devices(WINDOWS, platform="win32")
    headers = [ln for ln in text.splitlines() if ln and not ln.startswith((" ", "-"))]
    # PortAudio's order is MME, WDM-KS, WASAPI; WASAPI and MME are moved to the front.
    assert headers[1:4] == ["Windows WASAPI", "MME  (default host API)", "Windows WDM-KS"]


def test_windows_marks_defaults_and_notes() -> None:
    text = format_devices(WINDOWS, platform="win32")
    lines = text.splitlines()
    assert any("Microphone (USB Audio Device)" in ln and "<- default input" in ln for ln in lines)
    assert any("Speakers (USB Audio Device)" in ln and "<- default output" in ln for ln in lines)
    assert "MME  (default host API)" in text
    assert "(Windows WASAPI defaults: input #3, output #4)" in text
    assert "TWO devices" in text
    assert "once per host API" in text
    assert "31 characters" in text
    assert "Microphone access" not in text


def test_device_columns() -> None:
    text = format_devices(WINDOWS, platform="win32")
    row = next(ln for ln in text.splitlines() if ln.strip().startswith("4 "))
    assert row.split()[:4] == ["4", "0", "2", "48000"]


def test_names_with_control_characters_are_cleaned() -> None:
    assert clean_name("Headset (x\r\n;(AirPods))") == "Headset (x ;(AirPods))"
    text = format_devices(WINDOWS, platform="win32")
    assert "\r" not in text


def test_macos_notes() -> None:
    text = format_devices(MAC, platform="darwin")
    assert "Core Audio" in text
    assert "Microphone access" in text
    assert "Audio MIDI Setup" in text
    assert "once per host API" not in text


def test_no_devices() -> None:
    empty = DeviceSnapshot(host_apis=[HostApi(0, "ALSA", None, None)], devices=[])
    assert "No audio devices found" in format_devices(empty, platform="linux")


def test_missing_portaudio_gives_advice(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(name: str):
        raise OSError("PortAudio library not found")

    monkeypatch.setattr(devices.importlib, "import_module", fail)
    monkeypatch.setattr(devices.sys, "platform", "linux")
    with pytest.raises(AudioUnavailable, match="libportaudio2"):
        devices.load_sounddevice()
    monkeypatch.setattr(devices.sys, "platform", "win32")
    with pytest.raises(AudioUnavailable, match="force-reinstall"):
        devices.load_sounddevice()


def test_missing_package_gives_advice(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(name: str):
        raise ImportError(name)

    monkeypatch.setattr(devices.importlib, "import_module", fail)
    with pytest.raises(AudioUnavailable, match="pip install"):
        devices.load_sounddevice()


def test_devices_command_prints_friendly_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(name: str):
        raise OSError("PortAudio library not found")

    monkeypatch.setattr(devices.importlib, "import_module", fail)
    assert cli.main(["devices"]) == cli.EXIT_FAILURE
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "PortAudio audio library could not be loaded" in captured.err


@pytest.mark.hardware
def test_real_machine_has_input_and_output_devices() -> None:
    snapshot = devices.query_devices(devices.load_sounddevice())
    assert any(d.max_input_channels > 0 for d in snapshot.devices), "no input device"
    assert any(d.max_output_channels > 0 for d in snapshot.devices), "no output device"
