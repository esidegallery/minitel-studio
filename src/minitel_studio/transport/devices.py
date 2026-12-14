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
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from minitel_studio.settings import SavedDevice

# On Windows, list these host APIs first (most useful for us), then the rest in PortAudio order.
PREFERRED_HOST_APIS = ("WASAPI", "MME")

# MME (Windows) cuts device names to 31 characters.
MME_NAME_LIMIT = 31


class AudioUnavailable(Exception):
    """sounddevice or PortAudio cannot be used. The message is user-facing, with a fix."""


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
    # PortAudio's "high" output latency for this device, in seconds (0 when unknown).
    default_high_output_latency: float = 0.0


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
                default_high_output_latency=float(d.get("default_high_output_latency", 0.0)),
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
    saved_note: str | None = None,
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
        why = "chosen in the editor" if chosen.why == "saved" else chosen.why
        out.append(f"Minitel output ({why}): {chosen.name()}")
    elif chosen_error:
        out.append(f"Minitel output: none. {chosen_error}")
    if saved_note:
        out.append(saved_note)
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
        out.append(
            "- The editor's device list shows WASAPI outputs (\"Show all\" adds the rest), and\n"
            "  names are searched under WASAPI first."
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
# shows it as e.g. "Speakers (USB PnP Sound Device)", which MME may cut short. With nothing
# configured or chosen, it is used if it is plugged in; any other output must be chosen.
USB_CARD_NAME = "USB PnP Sound Device"
NO_CHOICE = (
    f"No sound card is chosen for the Minitel, and no {USB_CARD_NAME} is plugged in. "
    "Choose the output wired to the Minitel."
)
NO_OUTPUTS = "No audio output devices found. Plug in the sound card wired to the Minitel."
_MIN_CUT_MATCH = 8  # a name cut by MME must still show this much of the wanted name

# The host API whose devices the picker lists by default, and which is searched first, per
# platform (DECISIONS.md 2026-12-14). Windows: WASAPI (full names, one entry per output, no
# "Sound Mapper" stand-ins for the default device), then MME. macOS: Core Audio, its only one.
_PREFERRED_BY_PLATFORM = {"win": PREFERRED_HOST_APIS, "darwin": ("Core Audio",)}


class NeedsChoice(AudioUnavailable):
    """There is no output to play to without asking: nothing set in the config or chosen in the
    editor and no USB PnP card, or the chosen device is missing (``missing``). The editor opens
    its device list; ``mts send`` prints it. Never the system default instead (DECISIONS.md)."""

    def __init__(self, message: str, missing: "SavedDevice | None" = None) -> None:
        super().__init__(message)
        self.missing = missing


@dataclass(frozen=True)
class OutputChoice:
    device: Device
    host_api: str
    why: str  # "config", "saved" or "USB card"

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


def current_platform() -> str:
    """``sys.platform``, looked up when needed (the tests replace this to act as Windows)."""
    return sys.platform


def _preferred_names(platform: str) -> tuple[str, ...]:
    for prefix, names in _PREFERRED_BY_PLATFORM.items():
        if platform.startswith(prefix):
            return names
    return ()


def _api_rank(api_name: str, platform: str) -> int:
    names = _preferred_names(platform)
    for rank, wanted in enumerate(names):
        if wanted.lower() in api_name.lower():
            return rank
    return len(names)


def preferred_host_api(snapshot: DeviceSnapshot, platform: str | None = None) -> HostApi | None:
    """The host API the picker shows by default (None: show every host API)."""
    platform = platform or current_platform()
    with_outputs = {d.host_api for d in snapshot.devices if d.max_output_channels > 0}
    for wanted in _preferred_names(platform):
        for api in snapshot.host_apis:
            if wanted.lower() in api.name.lower() and api.index in with_outputs:
                return api
    return None


def ordered_outputs(
    snapshot: DeviceSnapshot, platform: str | None = None, host_api: str | None = None
) -> list[Device]:
    """Every output device, the preferred host API's first, then PortAudio's order. ``host_api``
    (config) keeps only the host APIs whose name contains it."""
    platform = platform or current_platform()
    api_names = {h.index: h.name for h in snapshot.host_apis}
    outputs = [d for d in snapshot.devices if d.max_output_channels > 0]
    if host_api:
        outputs = [d for d in outputs if host_api.lower() in api_names.get(d.host_api, "").lower()]
    return sorted(outputs, key=lambda d: _api_rank(api_names.get(d.host_api, ""), platform))


def list_outputs(
    snapshot: DeviceSnapshot,
    platform: str | None = None,
    show_all: bool = False,
    host_api: str | None = None,
) -> tuple[list[Device], int]:
    """The output devices for the picker, and how many more "Show all" would add.

    By default only the preferred host API's (WASAPI on Windows, Core Audio on macOS), so one
    card is not listed once per host API."""
    platform = platform or current_platform()
    outputs = ordered_outputs(snapshot, platform, host_api)
    preferred = preferred_host_api(snapshot, platform)
    if preferred is None:
        return outputs, 0
    shown = [d for d in outputs if d.host_api == preferred.index]
    if not shown:
        return outputs, 0
    if show_all:
        return outputs, 0
    return shown, len(outputs) - len(shown)


def find_saved(
    snapshot: DeviceSnapshot, saved: "SavedDevice", platform: str | None = None,
    host_api: str | None = None,
) -> Device | None:
    """The output device with the saved name, under the saved host API."""
    platform = platform or current_platform()
    api_names = {h.index: h.name for h in snapshot.host_apis}
    for d in ordered_outputs(snapshot, platform, host_api):
        if clean_name(d.name) == saved.name and api_names.get(d.host_api) == saved.host_api:
            return d
    return None


def choose_output(
    snapshot: DeviceSnapshot,
    wanted: int | str | None,
    host_api: str | None = None,
    saved: "SavedDevice | None" = None,
    platform: str | None = None,
) -> OutputChoice:
    """Pick the output device, in this order (DECISIONS.md 2026-12-14):

    1. ``wanted``: ``device_out`` in the config, or ``mts send --device`` (an index, or part of
       a name);
    2. ``saved``: the device chosen in the editor (settings.py), by name and host API. If it is
       missing (unplugged), :class:`NeedsChoice` says so, rather than playing somewhere else;
    3. the first output named like the USB card ("USB PnP Sound Device");
    4. otherwise :class:`NeedsChoice`: the user is asked. Never the system default, which would
       play the modem tone through the computer's speakers.

    Names are searched in the preferred host API first (WASAPI on Windows), then the others.
    """
    platform = platform or current_platform()
    api_names = {h.index: h.name for h in snapshot.host_apis}
    outputs = ordered_outputs(snapshot, platform, host_api)
    if host_api and not outputs:
        raise AudioUnavailable(f"No output devices under the host API {host_api!r}.")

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
        if not outputs:
            raise AudioUnavailable(NO_OUTPUTS)
        raise AudioUnavailable(
            f"No output device matches device_out = {wanted!r}. Run 'mts devices' to see the list."
        )
    if saved is not None:
        found = find_saved(snapshot, saved, platform, host_api)
        if found is not None:
            return choice(found, "saved")
        raise NeedsChoice(
            f"{saved.name} not found: plug it in, or choose another output.", missing=saved
        )
    for d in outputs:
        if name_matches(d.name, USB_CARD_NAME):
            return choice(d, "USB card")
    raise NeedsChoice(NO_CHOICE if outputs else NO_OUTPUTS)
