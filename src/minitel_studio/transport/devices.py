"""Audio device listing for ``mts devices``, plus the one lazy ``sounddevice`` loader.

``sounddevice`` loads the PortAudio C library when it is imported, and that fails on machines
without it (for example Ubuntu CI runners). So it is imported only inside
:func:`load_sounddevice`, never at module level. Phase 3's ``AudioTransport`` should use the
same loader so that every audio entry point fails with the same friendly message.
"""

import importlib
import re
import sys
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

# On Windows, list these host APIs first (most useful for us), then the rest in PortAudio order.
PREFERRED_HOST_APIS = ("WASAPI", "MME")

# MME (Windows) cuts device names to 31 characters.
MME_NAME_LIMIT = 31


class AudioUnavailable(Exception):
    """sounddevice or PortAudio cannot be used. The message is user-facing, with a fix."""


class CardNotFound(AudioUnavailable):
    """No output device is named like the USB card, and ``device_out`` is not set: we refuse to
    play to anything else (a laptop's speakers) rather than send the page nowhere useful."""


def load_sounddevice() -> ModuleType:
    """Import and return ``sounddevice``, or raise :class:`AudioUnavailable` with advice."""
    try:
        return importlib.import_module("sounddevice")
    except ImportError:
        raise AudioUnavailable(
            "The 'sounddevice' package is not installed in this Python environment.\n"
            "Activate the project's virtual environment and run:  pip install -e \".[dev]\""
        ) from None
    except OSError as e:  # sounddevice raises OSError when the PortAudio library is missing
        raise AudioUnavailable(_portaudio_advice(str(e))) from None


def _portaudio_advice(detail: str) -> str:
    lines = [f"The PortAudio audio library could not be loaded ({detail})."]
    if sys.platform.startswith("linux"):
        lines.append("On Debian/Ubuntu install it with:  sudo apt install libportaudio2")
    else:
        lines.append(
            "The sounddevice wheel for Windows and macOS normally includes PortAudio.\n"
            "Try reinstalling it:  pip install --force-reinstall sounddevice"
        )
    lines.append("Everything except live audio still works without it.")
    return "\n".join(lines)


@dataclass(frozen=True)
class HostApi:
    index: int
    name: str
    default_input: int | None
    default_output: int | None


@dataclass(frozen=True)
class Device:
    index: int
    name: str
    host_api: int
    max_input_channels: int
    max_output_channels: int
    default_samplerate: float


@dataclass(frozen=True)
class DeviceSnapshot:
    """What PortAudio reports, as plain data (so formatting can be tested without hardware)."""

    host_apis: list[HostApi]
    devices: list[Device]
    default_input: int | None = None
    default_output: int | None = None
    portaudio_version: str = ""
    default_host_api: int | None = field(default=None)


def _index_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


def rescan_devices(sd: ModuleType) -> None:
    """Make PortAudio list the devices again, so a card plugged in since start-up is seen.

    PortAudio reads the device list once, when it starts, and has no hot-plug support; the only
    way to refresh it is to stop and restart the library. ``sounddevice`` does that with its
    ``_terminate``/``_initialize`` functions (private, but stable since 0.3 and the documented
    workaround; DECISIONS.md 2026-12-08). Only call this with no stream open."""
    terminate = getattr(sd, "_terminate", None)
    initialize = getattr(sd, "_initialize", None)
    if terminate is None or initialize is None:
        return  # an older or a stand-in module: keep the list it has
    try:
        terminate()
        initialize()
    except Exception as e:  # noqa: BLE001 - PortAudioError, or OSError from the C library
        raise AudioUnavailable(f"PortAudio could not restart to look for new devices: {e}") from None


def query_devices(sd: ModuleType) -> DeviceSnapshot:
    """Read the device list from a loaded ``sounddevice`` module."""
    try:
        host_apis = [
            HostApi(
                index=i,
                name=h["name"],
                default_input=_index_or_none(h.get("default_input_device")),
                default_output=_index_or_none(h.get("default_output_device")),
            )
            for i, h in enumerate(sd.query_hostapis())
        ]
        devices = [
            Device(
                index=d["index"],
                name=d["name"],
                host_api=d["hostapi"],
                max_input_channels=d["max_input_channels"],
                max_output_channels=d["max_output_channels"],
                default_samplerate=d["default_samplerate"],
            )
            for d in sd.query_devices()
        ]
    except sd.PortAudioError as e:
        raise AudioUnavailable(f"PortAudio could not list the audio devices: {e}") from None

    def default(kind: str) -> int | None:
        try:
            return _index_or_none(sd.query_devices(kind=kind)["index"])
        except (sd.PortAudioError, ValueError, KeyError, TypeError):
            return None  # no default device of this kind

    try:
        default_host_api = _index_or_none(sd.default.hostapi)
    except Exception:  # noqa: BLE001 - purely informational
        default_host_api = None
    return DeviceSnapshot(
        host_apis=host_apis,
        devices=devices,
        default_input=default("input"),
        default_output=default("output"),
        portaudio_version=sd.get_portaudio_version()[1],
        default_host_api=default_host_api,
    )


def clean_name(name: str) -> str:
    """Make a device name printable: some Windows drivers put CR/LF and tabs in names."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", name)).strip()


def _host_api_order(host_api: HostApi) -> tuple[int, int]:
    for rank, wanted in enumerate(PREFERRED_HOST_APIS):
        if wanted.lower() in host_api.name.lower():
            return (rank, host_api.index)
    return (len(PREFERRED_HOST_APIS), host_api.index)


def format_devices(
    snapshot: DeviceSnapshot,
    platform: str = sys.platform,
    chosen: "OutputChoice | None" = None,
    chosen_error: str | None = None,
) -> str:
    """Render the device list, grouped by host API, with defaults marked and setup notes.

    ``chosen`` is the device ``mts send`` and the designer will play to; it is marked in the list
    and named at the end (or ``chosen_error`` says why there is none)."""
    windows = platform.startswith("win")
    out: list[str] = []
    version = f" ({snapshot.portaudio_version})" if snapshot.portaudio_version else ""
    out.append(f"Audio devices reported by PortAudio{version}")

    if not snapshot.devices:
        out.append("")
        out.append("No audio devices found. Is the USB sound card plugged in?")

    host_apis = sorted(snapshot.host_apis, key=_host_api_order) if windows else snapshot.host_apis
    by_index = {d.index: d for d in snapshot.devices}
    for api in host_apis:
        members = [d for d in snapshot.devices if d.host_api == api.index]
        if not members:
            continue
        out.append("")
        title = api.name
        if api.index == snapshot.default_host_api:
            title += "  (default host API)"
        out.append(title)
        out.append(f"  {'Index':>5}  {'In':>3}  {'Out':>3}  {'Rate':>6}  Name")
        for d in members:
            marks = []
            if d.index == snapshot.default_input:
                marks.append("default input")
            if d.index == snapshot.default_output:
                marks.append("default output")
            if chosen is not None and d.index == chosen.device.index:
                marks.append("MINITEL OUTPUT")
            mark = f"   <- {', '.join(marks)}" if marks else ""
            out.append(
                f"  {d.index:>5}  {d.max_input_channels:>3}  {d.max_output_channels:>3}"
                f"  {round(d.default_samplerate):>6}  {clean_name(d.name)}{mark}"
            )
        defaults = [
            f"{kind} #{idx}"
            for kind, idx in (("input", api.default_input), ("output", api.default_output))
            if idx is not None and idx in by_index
        ]
        if defaults:
            out.append(f"  ({api.name} defaults: {', '.join(defaults)})")

    out.append("")
    if chosen is not None:
        out.append(f"Minitel output ({chosen.why}): {chosen.name()}")
    elif chosen_error:
        out.append(f"Minitel output: none. {chosen_error}")
    out.append("")
    out.append("Notes:")
    out.append(
        "- In/Out are the maximum input and output channels. A device with In > 0 can be\n"
        "  device_in; one with Out > 0 can be device_out."
    )
    out.append(
        "- A USB sound card often appears as TWO devices: an input (its mic jack) and an\n"
        "  output (its headphone jack). That is normal. Set device_in and device_out\n"
        "  separately in minitel.toml and keep mode = \"split\"."
    )
    if windows:
        out.append(
            "- Windows lists each device once per host API. If a name matches under several,\n"
            "  set host_api in minitel.toml (e.g. \"WASAPI\" or \"MME\")."
        )
        out.append(
            f"- MME cuts names to {MME_NAME_LIMIT} characters, so match on the start of the name."
        )
    elif platform == "darwin":
        out.append(
            "- If recordings come out silent, allow Microphone access for your terminal app:\n"
            "  System Settings -> Privacy & Security -> Microphone, then restart the terminal."
        )
        out.append("- Set the USB card to 48,000 Hz in Audio MIDI Setup (Applications/Utilities).")
    out.append("- See minitel.example.toml and docs/HARDWARE.md for setup.")
    return "\n".join(out) + "\n"


# --- choosing the output device (``mts send``, the designer) --------------------------------

# The USB card used on the Minitel rig, as macOS names it (HARDWARE.md, 2026-12-03). Windows
# shows it as e.g. "Speakers (USB PnP Sound Device)", which MME may cut short.
USB_CARD_NAME = "USB PnP Sound Device"
CARD_NOT_FOUND = (
    f"Sound card not found: plug in the USB sound card ({USB_CARD_NAME}), then try again."
)
_MIN_CUT_MATCH = 8  # a name cut by MME must still show this much of the wanted name


@dataclass(frozen=True)
class OutputChoice:
    device: Device
    host_api: str
    why: str  # "config" or "USB card"

    def name(self) -> str:
        return f"{clean_name(self.device.name)} ({self.host_api}, #{self.device.index})"


def name_matches(name: str, wanted: str) -> bool:
    """True when ``wanted`` is in ``name``, or ``name`` ends with the start of ``wanted`` (an MME
    name cut at 31 characters, such as "Headphones (USB PnP Sound Devic")."""
    name, wanted = clean_name(name).lower(), wanted.strip().lower()
    if wanted in name:
        return True
    if len(name) < MME_NAME_LIMIT:
        return False
    return any(
        wanted.startswith(name[i:]) for i in range(len(name) - _MIN_CUT_MATCH + 1)
    )


def choose_output(
    snapshot: DeviceSnapshot, wanted: int | str | None, host_api: str | None = None
) -> OutputChoice:
    """Pick the output device: ``wanted`` (config ``device_out``: an index or a name substring),
    else the first device named like the USB card. Never the system default: without the card the
    page would play through the computer's speakers, so :class:`CardNotFound` is raised instead.

    "First" is PortAudio's order, which on Windows lists MME first: MME accepts any sample rate
    and mixes like any other app, which is all a send-only modem needs (DECISIONS.md).
    """
    api_names = {h.index: h.name for h in snapshot.host_apis}
    outputs = [d for d in snapshot.devices if d.max_output_channels > 0]
    if host_api:
        outputs = [d for d in outputs if host_api.lower() in api_names.get(d.host_api, "").lower()]
        if not outputs:
            raise AudioUnavailable(f"No output devices under the host API {host_api!r}.")
    if not outputs and wanted is None:
        raise CardNotFound(CARD_NOT_FOUND)
    if not outputs:
        raise AudioUnavailable("No audio output devices found. Is the USB sound card plugged in?")

    def choice(d: Device, why: str) -> OutputChoice:
        return OutputChoice(d, api_names.get(d.host_api, "?"), why)

    if isinstance(wanted, int):
        for d in outputs:
            if d.index == wanted:
                return choice(d, "config")
        raise AudioUnavailable(
            f"device_out = {wanted} is not an output device. Run 'mts devices' to see the list."
        )
    if isinstance(wanted, str):
        for d in outputs:
            if name_matches(d.name, wanted):
                return choice(d, "config")
        raise AudioUnavailable(
            f"No output device matches device_out = {wanted!r}. Run 'mts devices' to see the list."
        )
    for d in outputs:
        if name_matches(d.name, USB_CARD_NAME):
            return choice(d, "USB card")
    raise CardNotFound(CARD_NOT_FOUND)
