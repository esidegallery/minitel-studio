"""The send-only audio link (Sender) and the output-device choice, with a fake sounddevice."""

import math
import threading
from pathlib import Path

import numpy as np
import pytest
from demod import decode, decode_bytes
from fakesd import FakeSoundDevice, _dev

from minitel_studio import cli
from minitel_studio.config import AudioConfig, ModemConfig
from minitel_studio.transport import audio_out
from minitel_studio.transport.audio_out import Sender, State
from minitel_studio.transport.devices import (
    NO_CHOICE,
    NO_OUTPUTS,
    USB_CARD_NAME,
    AudioUnavailable,
    Device,
    DeviceSnapshot,
    HostApi,
    NeedsChoice,
    choose_output,
    format_devices,
    name_matches,
    query_devices,
)


def make_sender(sd: FakeSoundDevice | None = None, **audio) -> tuple[Sender, FakeSoundDevice]:
    sd = sd or FakeSoundDevice()
    return Sender(AudioConfig(**audio), ModemConfig(), sounddevice=sd), sd


# --- device choice ------------------------------------------------------------------------------

WINDOWS = DeviceSnapshot(
    host_apis=[HostApi(0, "MME", 1, 2), HostApi(1, "Windows WASAPI", 4, 5)],
    devices=[
        Device(0, "Microsoft Sound Mapper - Output", 0, 0, 2, 44100.0),
        Device(1, "Microphone (USB PnP Sound Devic", 0, 1, 0, 44100.0),
        Device(2, "Speakers (Realtek(R) Audio)", 0, 0, 2, 44100.0),
        Device(3, "Headphones (USB PnP Sound Devic", 0, 0, 2, 44100.0),
        Device(4, "Speakers (Realtek(R) Audio)", 1, 0, 2, 48000.0),
        Device(5, "Headphones (USB PnP Sound Device)", 1, 0, 2, 48000.0),
    ],
    default_output=2,
)


def test_usb_card_is_found_under_wasapi_first() -> None:
    choice = choose_output(WINDOWS, None, platform="win32")
    assert choice.device.index == 5  # WASAPI is searched first on Windows (DECISIONS.md)
    assert choice.why == "USB card"
    assert choice.name() == "Headphones (USB PnP Sound Device) (Windows WASAPI, #5)"


def test_usb_card_is_found_even_with_an_mme_cut_name() -> None:
    choice = choose_output(WINDOWS, None, host_api="MME", platform="win32")
    assert choice.name() == "Headphones (USB PnP Sound Devic (MME, #3)"


def test_host_api_setting_narrows_the_choice() -> None:
    assert choose_output(WINDOWS, None, host_api="wasapi", platform="win32").device.index == 5
    assert choose_output(WINDOWS, None, host_api="mme", platform="win32").device.index == 3


def test_config_index_or_name_wins() -> None:
    assert choose_output(WINDOWS, 2, platform="win32").why == "config"
    assert choose_output(WINDOWS, "realtek", platform="win32").device.index == 4  # WASAPI first
    assert choose_output(WINDOWS, "realtek", host_api="MME", platform="win32").device.index == 2
    with pytest.raises(AudioUnavailable, match="not an output device"):
        choose_output(WINDOWS, 1)  # a microphone
    with pytest.raises(AudioUnavailable, match="No output device matches"):
        choose_output(WINDOWS, "nothing like this")


def test_never_falls_back_to_the_default_output() -> None:
    snapshot = DeviceSnapshot(
        host_apis=WINDOWS.host_apis,
        devices=[d for d in WINDOWS.devices if "USB" not in d.name],
        default_output=2,
    )
    with pytest.raises(NeedsChoice) as caught:
        choose_output(snapshot, None)
    assert str(caught.value) == (
        "No sound card is chosen for the Minitel, and no USB PnP Sound Device is plugged in. "
        "Choose the output wired to the Minitel."
    )
    assert caught.value.missing is None
    # Set explicitly, any output may be used.
    assert choose_output(snapshot, "realtek", platform="linux").device.index == 2


def test_no_outputs_at_all() -> None:
    with pytest.raises(NeedsChoice, match=NO_OUTPUTS):
        choose_output(DeviceSnapshot(host_apis=[], devices=[]), None)
    with pytest.raises(AudioUnavailable, match="No audio output"):
        choose_output(DeviceSnapshot(host_apis=[], devices=[]), "anything")


@pytest.mark.parametrize(
    ("name", "matches"),
    [
        ("USB PnP Sound Device", True),
        ("Speakers (USB PnP Sound Device)", True),
        ("Headphones (USB PnP Sound Devic", True),  # MME, cut at 31 characters
        ("Headphones (USB PnP Sound", False),  # not cut by MME: really a different name
        ("USB Audio Device", False),
    ],
)
def test_name_matches(name: str, matches: bool) -> None:
    assert name_matches(name, USB_CARD_NAME) is matches


def test_device_list_marks_the_minitel_output() -> None:
    choice = choose_output(WINDOWS, None, platform="win32")
    text = format_devices(WINDOWS, platform="win32", chosen=choice)
    line = next(ln for ln in text.splitlines() if ln.strip().startswith("5 "))
    assert "MINITEL OUTPUT" in line
    assert ("Minitel output (USB card): Headphones (USB PnP Sound Device) (Windows WASAPI, #5)"
            in text)
    text = format_devices(WINDOWS, platform="win32", chosen_error="No device.")
    assert "Minitel output: none. No device." in text


def test_mts_devices_shows_the_choice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "minitel_studio.transport.devices.load_sounddevice", lambda: FakeSoundDevice()
    )
    assert cli.main(["devices"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Minitel output (USB card): USB PnP Sound Device (Core Audio, #2)" in out


# --- the Sender ---------------------------------------------------------------------------------


def test_states_preamble_then_data_then_mark() -> None:
    sender, sd = make_sender()
    assert sender.state is State.IDLE
    ticket = sender.send(b"\x0cHello")
    (stream,) = sd.streams
    assert stream.kwargs["device"] == 2  # the USB card, played to directly
    assert stream.kwargs["channels"] == 2
    assert stream.kwargs["samplerate"] == 48000
    assert sender.state is State.CONNECTING
    assert sender.seconds_to_data() == pytest.approx(6.0)
    stream.pump_seconds(3.0)
    assert sender.state is State.CONNECTING
    assert sender.seconds_to_data() == pytest.approx(3.05, abs=0.01)  # with 50 ms of latency
    stream.pump_seconds(3.5)
    assert sender.state is State.CONNECTED
    assert sender.seconds_to_data() == 0
    assert sender.wait_sent(ticket, timeout=0)
    out = np.concatenate(stream.output)
    assert np.array_equal(out[:, 0], out[:, 1])  # identical channels
    chars = decode(out[:, 0], 48000)
    assert bytes(c.byte for c in chars) == b"\x0cHello"
    assert chars[0].start / 48000 == pytest.approx(6.0, abs=0.001)


def test_later_sends_skip_the_preamble_and_keep_the_carrier() -> None:
    sender, sd = make_sender()
    sender.send(b"A")
    (stream,) = sd.streams
    stream.pump_seconds(7.0)
    before = len(stream.output)
    ticket = sender.send(b"BC")
    stream.pump_seconds(0.5)
    assert sender.wait_sent(ticket, timeout=0)
    assert len(sd.streams) == 1  # the same stream: no reconnect
    # From one block before the send, so the demodulator sees mark before the first start bit.
    later = np.concatenate(stream.output[before - 1 :])[:, 0]
    chars = decode(later, 48000)
    assert bytes(c.byte for c in chars) == b"BC"
    assert 480 <= chars[0].start < 480 + 10  # in the very next block: no preamble
    # The whole session is one continuous carrier at full level.
    x = stream.mono().astype(np.float64)
    amplitude = 10 ** (-3 / 20)
    assert np.max(np.abs(np.diff(x))) <= amplitude * 2 * math.sin(math.pi * 2100 / 48000) * 1.001
    assert np.abs(x).reshape(-1, 48).max(axis=1).min() > 0.85 * amplitude


def test_wait_sent_waits_for_the_output_latency() -> None:
    sender, sd = make_sender()
    ticket = sender.send(b"A")
    stream = sd.streams[0]
    # Render exactly up to the ticket: the last 50 ms are still in the output buffer.
    stream.pump(ticket)
    assert not sender.wait_sent(ticket, timeout=0)
    stream.pump(round(0.05 * 48000))
    assert sender.wait_sent(ticket, timeout=0)


def test_wait_sent_returns_when_another_thread_plays_it() -> None:
    sender, sd = make_sender()
    ticket = sender.send(b"AB")
    stream = sd.streams[0]
    player = threading.Thread(target=lambda: stream.pump_seconds(6.2))
    player.start()
    assert sender.wait_sent(ticket, timeout=10)
    player.join()


def test_hangup_stops_the_stream_and_the_next_send_reconnects() -> None:
    sender, sd = make_sender()
    ticket = sender.send(b"A")
    sender.hangup()
    first = sd.streams[0]
    assert first.closed and not first.active
    assert sender.state is State.IDLE
    assert not sender.wait_sent(ticket, timeout=0)
    sender.send(b"B")
    assert len(sd.streams) == 2
    sd.streams[1].pump_seconds(6.2)
    assert decode_bytes(sd.streams[1].mono(), 48000) == b"B"  # with the preamble again


def test_unplugged_card_goes_back_to_idle() -> None:
    sender, sd = make_sender()
    ticket = sender.send(b"A")
    sd.streams[0].active = False  # PortAudio stopped the stream: the device vanished
    assert sender.state is State.IDLE
    assert not sender.wait_sent(ticket, timeout=0)


def test_device_rate_and_mono_device() -> None:
    sd = FakeSoundDevice(devices=[_dev(0, "USB PnP Sound Device", 0, 1, 44100.0)])
    sd.hostapis[0]["default_output_device"] = 0
    sd.hostapis[0]["default_input_device"] = 0
    sender, _ = make_sender(sd)
    sender.send(b"Z")
    stream = sd.streams[0]
    assert stream.kwargs["samplerate"] == 44100
    assert stream.kwargs["channels"] == 1
    stream.pump_seconds(6.2, block=441)
    assert decode_bytes(stream.mono(), 44100) == b"Z"


def test_a_card_plugged_in_later_is_found_on_the_next_send() -> None:
    sd = FakeSoundDevice()
    sd.unplug(USB_CARD_NAME)
    sd._initialize()  # PortAudio started without the card
    sender, _ = make_sender(sd)
    with pytest.raises(NeedsChoice, match=NO_CHOICE):
        sender.send(b"A")
    assert sd.streams == []  # nothing played through the speakers
    sd.plug(_dev(3, USB_CARD_NAME, 1, 2, 48000.0))  # plugged in while the app runs
    sender.send(b"A")
    assert sd.streams[0].kwargs["device"] == 3
    assert sd.rescans == 3  # once by the test, then once on each send from idle


def test_no_rescan_while_a_stream_is_open() -> None:
    sender, sd = make_sender()
    sender.send(b"A")
    sender.send(b"B")  # connected: straight through
    sender.choose_device(rescan=True)
    assert sd.rescans == 1


def test_underflows_are_counted() -> None:
    sender, sd = make_sender()
    sender.send(b"A")
    sd.streams[0].pump(480, underflow=True)
    assert sender.underflows == 1


def test_open_failure_is_a_friendly_error() -> None:
    sender, sd = make_sender()
    sd.fail_open = True
    with pytest.raises(AudioUnavailable, match="Could not play to USB PnP Sound Device"):
        sender.send(b"A")
    assert sender.state is State.IDLE


def test_name_reports_device_and_host_api() -> None:
    sender, _ = make_sender()
    assert sender.name() == "USB PnP Sound Device (Core Audio, #2)"
    assert query_devices(FakeSoundDevice()).devices[2].name == USB_CARD_NAME


def test_mts_send_plays_the_page(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    sd = FakeSoundDevice()
    sd.latency_s = 0.0
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audio_out, "load_sounddevice", lambda: sd)
    page = tmp_path / "p.vdt"
    page.write_bytes(b"\x0cHi")

    # Play the stream from another thread as a real audio device would.
    stop = threading.Event()

    def player() -> None:
        while not stop.is_set():
            if sd.streams and sd.streams[-1].active:
                sd.streams[-1].pump(4800)
            else:
                stop.wait(0.001)

    thread = threading.Thread(target=player)
    thread.start()
    try:
        assert cli.main(["send", str(page)]) == cli.EXIT_OK
    finally:
        stop.set()
        thread.join()
    out = capsys.readouterr().out
    assert out.startswith("Output device: USB PnP Sound Device (Core Audio, #2)")
    assert "Carrier on. Press Connexion/Fin on the Minitel now… 5 4 3 2 1\n" in out
    assert out.index("1\nSending p.vdt") < out.index("Sent.")
    chars = decode(sd.streams[0].mono(), 48000)
    assert bytes(c.byte for c in chars) == b"\x0cHi"
    assert chars[0].start / 48000 == pytest.approx(6.0, abs=0.001)  # after the whole lead-in
    assert sd.streams[0].closed


def _play_in_background(sd: FakeSoundDevice):
    stop = threading.Event()

    def player() -> None:
        while not stop.is_set():
            if sd.streams and sd.streams[-1].active:
                sd.streams[-1].pump(4800)
            else:
                stop.wait(0.001)

    thread = threading.Thread(target=player)
    thread.start()
    return stop, thread


def test_mts_send_without_a_choice_lists_the_outputs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    sd = FakeSoundDevice()
    sd.unplug(USB_CARD_NAME)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audio_out, "load_sounddevice", lambda: sd)
    page = tmp_path / "p.vdt"
    page.write_bytes(b"\x0cHi")
    assert cli.main(["send", str(page)]) == cli.EXIT_FAILURE
    err = capsys.readouterr().err
    assert f"mts send: {NO_CHOICE}" in err
    assert "Output devices" in err
    assert "\n      1  MacBook Air Speakers (Core Audio)   <- system default\n" in err
    assert "MacBook Air Microphone" not in err  # an input only
    assert f"mts send {page} --device 1" in err
    assert "click Audio in the status bar" in err
    assert sd.streams == []  # nothing was played


def test_mts_send_device_option(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    sd = FakeSoundDevice()
    sd.latency_s = 0.0
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audio_out, "load_sounddevice", lambda: sd)
    page = tmp_path / "p.vdt"
    page.write_bytes(b"\x0cHi")
    stop, thread = _play_in_background(sd)
    try:
        assert cli.main(["send", str(page), "--device", "macbook"]) == cli.EXIT_OK
        assert cli.main(["send", str(page), "--device", "1"]) == cli.EXIT_OK
    finally:
        stop.set()
        thread.join()
    assert [s.kwargs["device"] for s in sd.streams] == [1, 1]
    assert capsys.readouterr().out.count("Output device: MacBook Air Speakers") == 2


def test_mts_send_without_audio(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def unavailable():
        raise AudioUnavailable("no PortAudio here")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audio_out, "load_sounddevice", unavailable)
    page = tmp_path / "p.vdt"
    page.write_bytes(b"\x0c")
    assert cli.main(["send", str(page)]) == cli.EXIT_FAILURE
    assert "no PortAudio here" in capsys.readouterr().err
