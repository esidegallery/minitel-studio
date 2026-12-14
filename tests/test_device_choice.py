"""Choosing the Minitel's sound card (Round 3, part 1): the settings file, the picker's list, the
order a device is chosen in, the designer's routes and ``mts send``. All with fake devices."""

import asyncio
import json
import threading
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer
from fakesd import FakeSoundDevice, _dev

from minitel_studio import cli
from minitel_studio.config import AudioConfig, ModemConfig
from minitel_studio.designer.server import Designer
from minitel_studio.settings import SETTINGS_ENV, SavedDevice, Settings, settings_path
from minitel_studio.transport import audio_out, devices
from minitel_studio.transport.audio_out import MIN_LATENCY_S, Sender
from minitel_studio.transport.devices import (
    NO_CHOICE,
    Device,
    DeviceSnapshot,
    HostApi,
    NeedsChoice,
    choose_output,
    list_outputs,
    preferred_host_api,
)

# One USB card and the laptop's speakers, listed once per host API, as Windows does (MME cuts
# names to 31 characters and adds the "Sound Mapper", a stand-in for the default output).
WINDOWS = DeviceSnapshot(
    host_apis=[HostApi(0, "MME", 1, 1), HostApi(1, "Windows DirectSound", None, 5),
               HostApi(2, "Windows WASAPI", None, 7)],
    devices=[
        Device(0, "Microsoft Sound Mapper - Output", 0, 0, 2, 44100.0),
        Device(1, "Speakers (Realtek(R) Audio)", 0, 0, 2, 44100.0),
        Device(2, "Headphones (USB PnP Sound Devic", 0, 0, 2, 44100.0),
        Device(3, "Microphone (USB PnP Sound Devic", 0, 1, 0, 44100.0),
        Device(4, "Primary Sound Driver", 1, 0, 2, 44100.0),
        Device(5, "Speakers (Realtek(R) Audio)", 1, 0, 2, 44100.0),
        Device(6, "Headphones (USB PnP Sound Device)", 1, 0, 2, 44100.0),
        Device(7, "Speakers (Realtek(R) Audio)", 2, 0, 2, 48000.0),
        Device(8, "Headphones (USB PnP Sound Device)", 2, 0, 2, 48000.0),
        Device(9, "Microphone (USB PnP Sound Device)", 2, 1, 0, 48000.0),
    ],
    default_output=1,
)
WASAPI_USB = SavedDevice("Headphones (USB PnP Sound Device)", "Windows WASAPI")
WASAPI_SPEAKERS = SavedDevice("Speakers (Realtek(R) Audio)", "Windows WASAPI")

MAC = DeviceSnapshot(
    host_apis=[HostApi(0, "Core Audio", 0, 1)],
    devices=[
        Device(0, "MacBook Air Microphone", 0, 1, 0, 48000.0),
        Device(1, "MacBook Air Speakers", 0, 0, 2, 48000.0),
        Device(2, "Behringer UCA202", 0, 2, 2, 48000.0),
    ],
    default_output=1,
)


@pytest.fixture
def as_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(devices, "current_platform", lambda: "win32")


# --- the settings file --------------------------------------------------------------------------


def test_settings_live_outside_the_app_folder_on_each_platform(tmp_path: Path) -> None:
    home = tmp_path / "home"
    assert settings_path("win32", {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}, home) == (
        Path(r"C:\Users\x\AppData\Local") / "Minitel Studio" / "settings.json")
    assert settings_path("win32", {}, home) == home / "AppData" / "Local" / "Minitel Studio" / "settings.json"
    assert settings_path("darwin", {}, home) == (
        home / "Library" / "Application Support" / "Minitel Studio" / "settings.json")
    assert settings_path("linux", {}, home) == home / ".config" / "minitel-studio" / "settings.json"
    assert settings_path("linux", {"XDG_CONFIG_HOME": str(tmp_path / "cfg")}, home) == (
        tmp_path / "cfg" / "minitel-studio" / "settings.json")
    # MTS_SETTINGS names another file (the tests use it; see conftest.py).
    other = tmp_path / "elsewhere.json"
    assert settings_path("darwin", {SETTINGS_ENV: str(other)}, home) == other
    # The Mac launcher's app folder is ~/MinitelStudio/app: the settings file is not in it.
    assert "MinitelStudio" not in settings_path("darwin", {}, home).parts


def test_settings_round_trip_and_keep_other_keys(tmp_path: Path) -> None:
    settings = Settings(tmp_path / "a" / "settings.json")
    assert settings.output_device() is None  # no file yet
    settings.save({"something_else": 3})
    settings.set_output_device(WASAPI_USB)
    assert Settings(settings.path).output_device() == WASAPI_USB  # read again from the file
    data = json.loads(settings.path.read_text(encoding="utf-8"))
    assert data == {"something_else": 3, "version": 1, "output_device": {
        "name": "Headphones (USB PnP Sound Device)", "host_api": "Windows WASAPI"}}
    assert not settings.path.with_name("settings.json.tmp").exists()


@pytest.mark.parametrize("text", ["not json {", "[1, 2]", '{"output_device": "x"}',
                                  '{"output_device": {"name": 3, "host_api": "MME"}}'])
def test_a_broken_settings_file_counts_as_empty(tmp_path: Path, text: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(text, encoding="utf-8")
    assert Settings(path).output_device() is None
    Settings(path).set_output_device(WASAPI_USB)  # and it can be written again
    assert Settings(path).output_device() == WASAPI_USB


def test_the_tests_never_use_the_real_settings_file(private_settings: Path) -> None:
    assert Settings().path == private_settings


# --- the picker's list --------------------------------------------------------------------------


def test_windows_lists_wasapi_outputs_by_default() -> None:
    shown, hidden = list_outputs(WINDOWS, platform="win32")
    assert [(d.index, d.name) for d in shown] == [
        (7, "Speakers (Realtek(R) Audio)"), (8, "Headphones (USB PnP Sound Device)")]
    assert hidden == 6  # MME's three and DirectSound's three: no microphones
    assert preferred_host_api(WINDOWS, "win32").name == "Windows WASAPI"


def test_show_all_lists_every_output_with_wasapi_first() -> None:
    shown, hidden = list_outputs(WINDOWS, platform="win32", show_all=True)
    assert [d.index for d in shown] == [7, 8, 0, 1, 2, 4, 5, 6]  # WASAPI, MME, then the rest
    assert hidden == 0


def test_macos_lists_core_audio() -> None:
    shown, hidden = list_outputs(MAC, platform="darwin")
    assert [d.name for d in shown] == ["MacBook Air Speakers", "Behringer UCA202"]
    assert hidden == 0


def test_without_the_preferred_host_api_everything_is_listed() -> None:
    no_wasapi = DeviceSnapshot(host_apis=WINDOWS.host_apis[:1], devices=WINDOWS.devices[:4])
    shown, hidden = list_outputs(no_wasapi, platform="win32")
    assert [d.index for d in shown] == [0, 1, 2] and hidden == 0
    assert [d.index for d in list_outputs(WINDOWS, platform="linux")[0]] == [0, 1, 2, 4, 5, 6, 7, 8]


# --- which device is used -----------------------------------------------------------------------


def test_order_config_then_saved_then_usb_card_then_ask() -> None:
    # 1. device_out (or --device) wins over everything.
    assert choose_output(WINDOWS, "realtek", saved=WASAPI_USB, platform="win32").device.index == 7
    # 2. The device chosen in the editor, by name and host API.
    choice = choose_output(WINDOWS, None, saved=WASAPI_SPEAKERS, platform="win32")
    assert (choice.device.index, choice.why) == (7, "saved")
    mme = SavedDevice("Speakers (Realtek(R) Audio)", "MME")
    assert choose_output(WINDOWS, None, saved=mme, platform="win32").device.index == 1
    # 3. A USB PnP Sound Device, under WASAPI first.
    choice = choose_output(WINDOWS, None, platform="win32")
    assert (choice.device.index, choice.why) == (8, "USB card")
    # 4. Otherwise ask.
    without_card = DeviceSnapshot(host_apis=WINDOWS.host_apis,
                                  devices=[d for d in WINDOWS.devices if "USB" not in d.name],
                                  default_output=1)
    with pytest.raises(NeedsChoice, match=NO_CHOICE):
        choose_output(without_card, None, platform="win32")


def test_a_missing_saved_device_is_reported_not_replaced() -> None:
    gone = SavedDevice("Behringer UCA202", "Windows WASAPI")
    # Even with a USB PnP card plugged in, the missing choice is reported: the user decides.
    with pytest.raises(NeedsChoice) as caught:
        choose_output(WINDOWS, None, saved=gone, platform="win32")
    assert str(caught.value) == "Behringer UCA202 not found: plug it in, or choose another output."
    assert caught.value.missing == gone
    # The right name under another host API is not the same choice either.
    with pytest.raises(NeedsChoice, match="not found"):
        choose_output(WINDOWS, None, saved=SavedDevice(WASAPI_USB.name, "Windows WDM-KS"))


def test_any_card_works_once_chosen() -> None:
    saved = SavedDevice("Behringer UCA202", "Core Audio")
    assert choose_output(MAC, None, saved=saved, platform="darwin").device.index == 2


# --- the sender ---------------------------------------------------------------------------------


def make_sender(tmp_path: Path, sd: FakeSoundDevice, **audio) -> tuple[Sender, Settings]:
    settings = Settings(tmp_path / "settings.json")
    return Sender(AudioConfig(**audio), ModemConfig(), sounddevice=sd, settings=settings), settings


def test_sender_plays_to_the_saved_device(tmp_path: Path) -> None:
    sd = FakeSoundDevice()
    sender, settings = make_sender(tmp_path, sd)
    settings.set_output_device(SavedDevice("MacBook Air Speakers", "Core Audio"))
    sender.send(b"A")
    assert sd.streams[0].kwargs["device"] == 1
    assert sender.choice.why == "saved"


def test_sender_never_plays_when_it_must_ask(tmp_path: Path) -> None:
    sd = FakeSoundDevice()
    sd.unplug("USB PnP Sound Device")
    sd._initialize()
    sender, settings = make_sender(tmp_path, sd)
    with pytest.raises(NeedsChoice, match=NO_CHOICE):
        sender.send(b"A")
    settings.set_output_device(SavedDevice("USB PnP Sound Device", "Core Audio"))  # unplugged
    with pytest.raises(NeedsChoice, match="USB PnP Sound Device not found"):
        sender.send(b"A")
    assert sd.streams == []


def test_sender_asks_for_a_large_output_buffer(tmp_path: Path) -> None:
    sd = FakeSoundDevice()
    sender, _ = make_sender(tmp_path, sd)
    sender.send(b"A")
    assert sd.streams[0].kwargs["latency"] == MIN_LATENCY_S  # the fake reports no "high" value
    sender.hangup()
    for d in sd.plugged:
        d["default_high_output_latency"] = 0.5
    sender.send(b"A")
    assert sd.streams[1].kwargs["latency"] == 0.5  # never less than the device's own "high"


# --- the designer's routes ----------------------------------------------------------------------


def windows_fake() -> FakeSoundDevice:
    """A FakeSoundDevice shaped like WINDOWS."""
    sd = FakeSoundDevice(devices=[
        {**_dev(d.index, d.name, d.max_input_channels, d.max_output_channels, d.default_samplerate),
         "hostapi": d.host_api} for d in WINDOWS.devices])
    sd.hostapis = [{"name": h.name, "default_input_device": -1,
                    "default_output_device": -1 if h.default_output is None else h.default_output}
                   for h in WINDOWS.host_apis]
    sd.hostapis[0]["default_input_device"] = 3
    return sd


async def client_for(designer: Designer) -> TestClient:
    client = TestClient(TestServer(designer.app()))
    await client.start_server()
    return client


def designer_with(tmp_path: Path, sd: FakeSoundDevice, **audio) -> tuple[Designer, Settings]:
    sender, settings = make_sender(tmp_path, sd, **audio)
    return Designer(tmp_path / "pages", sender, "9.9.9"), settings


def test_designer_lists_chooses_and_saves(tmp_path: Path, as_windows: None) -> None:
    async def go() -> None:
        sd = windows_fake()
        designer, settings = designer_with(tmp_path, sd)
        client = await client_for(designer)
        try:
            listing = await (await client.get("/api/minitel/devices")).json()
            assert [(d["index"], d["name"], d["hostApi"]) for d in listing["devices"]] == [
                (7, "Speakers (Realtek(R) Audio)", "Windows WASAPI"),
                (8, "Headphones (USB PnP Sound Device)", "Windows WASAPI")]
            assert listing["hidden"] == 6 and listing["preferredHostApi"] == "Windows WASAPI"
            assert [d["current"] for d in listing["devices"]] == [False, True]  # the USB card
            assert listing["saved"] is None and listing["settingsFile"] == str(settings.path)
            everything = await (await client.get("/api/minitel/devices?all=1")).json()
            assert len(everything["devices"]) == 8 and everything["hidden"] == 0
            assert [d["systemDefault"] for d in everything["devices"]].count(True) == 1

            r = await client.put("/api/minitel/device",
                                 json={"name": "Speakers (Realtek(R) Audio)", "hostApi": "Windows WASAPI"})
            body = await r.json()
            assert r.status == 200, body
            assert body["device"] == "Speakers (Realtek(R) Audio) (Windows WASAPI, #7)"
            assert settings.output_device() == WASAPI_SPEAKERS  # saved in the file
            status = await (await client.get("/api/status")).json()
            assert status["device"] == body["device"] and not status["needsChoice"]
            listing = await (await client.get("/api/minitel/devices")).json()
            assert listing["saved"] == {"name": "Speakers (Realtek(R) Audio)", "hostApi": "Windows WASAPI"}
            assert [d["current"] for d in listing["devices"]] == [True, False]

            r = await client.put("/api/minitel/device", json={"name": "Nothing", "hostApi": "MME"})
            assert r.status == 400 and "not an output device now" in (await r.json())["error"]
            r = await client.put("/api/minitel/device", json={"name": "x"})
            assert r.status == 400
            assert settings.output_device() == WASAPI_SPEAKERS  # unchanged
        finally:
            await client.close()

    asyncio.run(go())


def test_designer_a_missing_saved_device_opens_the_picker(tmp_path: Path) -> None:
    async def go() -> None:
        sd = FakeSoundDevice()
        designer, settings = designer_with(tmp_path, sd)
        settings.set_output_device(SavedDevice("Behringer UCA202", "Core Audio"))
        client = await client_for(designer)
        try:
            found = await (await client.post("/api/minitel/device", json={})).json()
            assert found["device"] is None and found["needsChoice"]
            assert found["missing"] == "Behringer UCA202"
            assert found["deviceError"] == "Behringer UCA202 not found: plug it in, or choose another output."
            r = await client.post("/api/minitel/send", json={"testcard": 1})
            body = await r.json()
            assert r.status == 503 and body["needsChoice"] and body["missing"] == "Behringer UCA202"
            assert sd.streams == []  # nothing sent, though a USB PnP card is plugged in

            sd.plug(_dev(3, "Behringer UCA202", 0, 2, 48000.0))  # plugged back in
            listing = await (await client.get("/api/minitel/devices?rescan=1")).json()
            assert listing["device"] == "Behringer UCA202 (Core Audio, #3)"
            r = await client.post("/api/minitel/send", json={"testcard": 1})
            assert r.status == 200 and sd.streams[0].kwargs["device"] == 3
        finally:
            await client.close()

    asyncio.run(go())


def test_designer_device_out_in_the_config_wins(tmp_path: Path) -> None:
    async def go() -> None:
        sd = FakeSoundDevice()
        designer, settings = designer_with(tmp_path, sd, device_out="macbook")
        client = await client_for(designer)
        try:
            r = await client.put("/api/minitel/device",
                                 json={"name": "USB PnP Sound Device", "hostApi": "Core Audio"})
            body = await r.json()
            assert body["configured"] == "macbook"  # the picker says so
            assert body["device"] == "MacBook Air Speakers (Core Audio, #1)"
        finally:
            await client.close()

    asyncio.run(go())


# --- the command line ---------------------------------------------------------------------------


def _send(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sd: FakeSoundDevice, *extra: str) -> int:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audio_out, "load_sounddevice", lambda: sd)
    page = tmp_path / "p.vdt"
    page.write_bytes(b"\x0cHi")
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
        return cli.main(["send", str(page), *extra])
    finally:
        stop.set()
        thread.join()


def test_mts_send_uses_the_device_chosen_in_the_editor(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    Settings().set_output_device(SavedDevice("MacBook Air Speakers", "Core Audio"))
    sd = FakeSoundDevice()
    sd.latency_s = 0.0
    assert _send(monkeypatch, tmp_path, sd) == cli.EXIT_OK
    assert sd.streams[0].kwargs["device"] == 1
    assert capsys.readouterr().out.startswith("Output device: MacBook Air Speakers (Core Audio, #1)")
    # --device still wins.
    assert _send(monkeypatch, tmp_path, sd, "--device", "USB PnP") == cli.EXIT_OK
    assert sd.streams[1].kwargs["device"] == 2


def test_mts_send_with_the_saved_device_missing_lists_the_outputs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    Settings().set_output_device(SavedDevice("Behringer UCA202", "Core Audio"))
    sd = FakeSoundDevice()
    assert _send(monkeypatch, tmp_path, sd) == cli.EXIT_FAILURE
    err = capsys.readouterr().err
    assert "mts send: Behringer UCA202 not found: plug it in, or choose another output." in err
    assert "USB PnP Sound Device (Core Audio)" in err and "--device" in err
    assert sd.streams == []


def test_mts_devices_names_the_saved_choice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path,
    private_settings: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(devices, "load_sounddevice", lambda: FakeSoundDevice())
    Settings().set_output_device(SavedDevice("MacBook Air Speakers", "Core Audio"))
    assert cli.main(["devices"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Minitel output (chosen in the editor): MacBook Air Speakers (Core Audio, #1)" in out
    assert f"Chosen in the editor: MacBook Air Speakers (Core Audio) (saved in {private_settings})" in out
