"""Local configuration, loaded from ``minitel.toml`` with the standard library's ``tomllib``.

Where the configuration comes from, in order:

1. the file given with ``mts --config PATH`` (it must exist);
2. otherwise ``minitel.toml`` in the current working directory, if there is one;
3. otherwise the built-in defaults below.

A file only needs the keys you want to change. Unknown sections or keys are an error, so a
typo such as ``devce_in`` is reported instead of silently ignored. Relative paths in
``[paths]`` are resolved against the folder holding the config file (or the current folder
when no file is used).

``minitel.example.toml`` in the repo root documents every key; keep it in step with this file.
"""

import json
import math
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

CONFIG_FILENAME = "minitel.toml"

AUDIO_MODES = ("split", "duplex")

# Sending to the Minitel: the carrier starts first, then the user has this long to press
# Connexion/Fin, because Tim's Minitel drops back to F within about a second if no carrier is
# playing (PROTOCOL.md §4 [V]). The lead-in must last at least this long.
CONNECT_WINDOW_S = 5.0


class ConfigError(Exception):
    """The configuration file is missing, unreadable or invalid. The message is user-facing."""


@dataclass(frozen=True)
class AudioConfig:
    """Audio interface settings. See ARCHITECTURE.md §4.5 for the two modes."""

    # Device index (int) or case-insensitive name substring (str) from `mts devices`.
    # device_in None: the system default input. device_out None: the output chosen in the
    # editor (settings.py), else a "USB PnP Sound Device", else the user is asked. Never the
    # system default. When set, device_out wins over the editor's choice.
    device_in: int | str | None = None
    device_out: int | str | None = None
    # "split": separate input and output streams (works when the USB card appears as two
    # devices). "duplex": one stream on one device. See DECISIONS.md.
    mode: str = "split"
    # PortAudio host API name substring, e.g. "WASAPI", "MME", "Core Audio". None = default.
    host_api: str | None = None
    sample_rate: int = 48000
    # Frames per audio callback. 480 is 10 ms at 48 kHz. 0 lets PortAudio choose.
    blocksize: int = 480
    # Peak level of our transmitted signal. -3 dBFS matches the hxc2001 WAVs, which lock the
    # Minitel with the USB card's output volume at 100% (PROTOCOL.md §4 [M], HARDWARE.md).
    output_level_dbfs: float = -3.0
    # Software gain applied to the input before demodulating.
    input_gain_db: float = 0.0


@dataclass(frozen=True)
class ModemConfig:
    """Answer-sequence and connection timings.

    The preamble defaults follow the hxc2001 test WAVs, which work on Tim's Minitel: 1300 Hz
    mark and no 2100 Hz tone or silence (PROTOCOL.md §4 [M]). They have 2.0 s of mark; we send
    6.0 s, because the carrier starts first and the user then presses Connexion/Fin while it
    plays (PROTOCOL.md §4 [V], DECISIONS.md 2026-12-08). STUM1B's
    2100 Hz tone and silence [S] stay available: set the first two values above zero.
    """

    # 2100 Hz answer tone duration. 0 = none, as in the hxc WAVs (PROTOCOL.md §4 [M]).
    answer_tone_s: float = 0.0
    # Silence between the 2100 Hz tone and the 1300 Hz carrier. 0 = none [M].
    answer_silence_s: float = 0.0
    # Steady 1300 Hz mark sent before the first data byte. The user presses Connexion/Fin while
    # it plays, within CONNECT_WINDOW_S of it starting, so it lasts at least that long; the extra
    # second lets the Minitel settle on the carrier (PROTOCOL.md §4 [V], DECISIONS.md 2026-12-08).
    lead_in_s: float = 6.0
    # While ringing, how long the 1300 Hz carrier plays before the whole answer sequence is
    # repeated (PROTOCOL.md §4: the server must loop the sequence until the Minitel answers).
    repeat_interval_s: float = 10.0
    # How long the Minitel's 390/450 Hz carrier may be absent before the session is treated as
    # ended (PROTOCOL.md §4 step 5 [C/D]).
    carrier_loss_timeout_s: float = 0.3


@dataclass(frozen=True)
class PathsConfig:
    """Where pages and services live. Relative paths resolve against the config file's folder."""

    pages: Path = Path("pages")
    services: Path = Path("services")


@dataclass(frozen=True)
class Config:
    """The effective configuration."""

    audio: AudioConfig = field(default_factory=AudioConfig)
    modem: ModemConfig = field(default_factory=ModemConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    # The file the values came from, or None when only defaults are used.
    source: Path | None = None
    # "section.key" names that were set explicitly in the file (the rest are defaults).
    from_file: frozenset[str] = frozenset()


_SECTIONS: dict[str, type] = {"audio": AudioConfig, "modem": ModemConfig, "paths": PathsConfig}


# --- value checks --------------------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return (_is_int(value) or isinstance(value, float)) and math.isfinite(value)


def _device(where: str, value: Any) -> int | str:
    if _is_int(value) and value >= 0:
        return value
    if isinstance(value, str) and value.strip():
        return value
    raise ConfigError(f"{where} must be a device index (0 or more) or a non-empty name substring")


def _mode(where: str, value: Any) -> str:
    if value in AUDIO_MODES:
        return value
    raise ConfigError(f"{where} must be one of {', '.join(repr(m) for m in AUDIO_MODES)}")


def _text(where: str, value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value
    raise ConfigError(f"{where} must be a non-empty string")


def _sample_rate(where: str, value: Any) -> int:
    if _is_int(value) and 8000 <= value <= 192000:
        return value
    raise ConfigError(f"{where} must be a whole number of Hz between 8000 and 192000")


def _blocksize(where: str, value: Any) -> int:
    if _is_int(value) and value >= 0:
        return value
    raise ConfigError(f"{where} must be a whole number of frames (0 or more)")


def _dbfs(where: str, value: Any) -> float:
    if _is_number(value) and value <= 0:
        return float(value)
    raise ConfigError(f"{where} must be a number of dBFS, 0 or below (e.g. -12)")


def _db(where: str, value: Any) -> float:
    if _is_number(value):
        return float(value)
    raise ConfigError(f"{where} must be a number of dB")


def _seconds(where: str, value: Any) -> float:
    if _is_number(value) and value >= 0:
        return float(value)
    raise ConfigError(f"{where} must be a number of seconds, 0 or more")


def _lead_in(where: str, value: Any) -> float:
    if _is_number(value) and value >= CONNECT_WINDOW_S:
        return float(value)
    raise ConfigError(
        f"{where} must be at least {CONNECT_WINDOW_S:g} seconds: the carrier plays while you "
        "press Connexion/Fin on the Minitel"
    )


def _positive_seconds(where: str, value: Any) -> float:
    if _is_number(value) and value > 0:
        return float(value)
    raise ConfigError(f"{where} must be a number of seconds, more than 0")


def _path(where: str, value: Any) -> Path:
    return Path(_text(where, value))


_CHECKS = {
    "audio": {
        "device_in": _device,
        "device_out": _device,
        "mode": _mode,
        "host_api": _text,
        "sample_rate": _sample_rate,
        "blocksize": _blocksize,
        "output_level_dbfs": _dbfs,
        "input_gain_db": _db,
    },
    "modem": {
        "answer_tone_s": _seconds,
        "answer_silence_s": _seconds,
        "lead_in_s": _lead_in,
        "repeat_interval_s": _positive_seconds,
        "carrier_loss_timeout_s": _positive_seconds,
    },
    "paths": {
        "pages": _path,
        "services": _path,
    },
}


# --- loading --------------------------------------------------------------------------------


def find_config_file(explicit: Path | None = None, cwd: Path | None = None) -> Path | None:
    """Return the config file to use, or None for built-in defaults.

    Raises ConfigError if ``explicit`` is given but does not exist.
    """
    if explicit is not None:
        if not explicit.is_file():
            raise ConfigError(f"Config file not found: {explicit}")
        return explicit.resolve()
    candidate = (cwd or Path.cwd()) / CONFIG_FILENAME
    return candidate.resolve() if candidate.is_file() else None


def load_config(explicit: Path | None = None, cwd: Path | None = None) -> Config:
    """Load the effective configuration (see the module docstring for the lookup order)."""
    source = find_config_file(explicit, cwd)
    if source is None:
        return _resolve_paths(Config(), base=(cwd or Path.cwd()).resolve())
    try:
        with source.open("rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{source}: not valid TOML: {e}") from None
    except OSError as e:
        raise ConfigError(f"{source}: cannot read: {e}") from None
    return _resolve_paths(config_from_dict(data, source=source), base=source.parent)


def config_from_dict(data: dict[str, Any], source: Path | None = None) -> Config:
    """Build a Config from parsed TOML, checking every section, key and value."""
    where_file = f"{source}: " if source else ""
    sections: dict[str, Any] = {}
    from_file: set[str] = set()
    for section, values in data.items():
        if section not in _SECTIONS:
            raise ConfigError(
                f"{where_file}unknown section [{section}]; expected one of "
                + ", ".join(f"[{s}]" for s in _SECTIONS)
            )
        if not isinstance(values, dict):
            raise ConfigError(f"{where_file}'{section}' must be a [{section}] table")
        checks = _CHECKS[section]
        kwargs: dict[str, Any] = {}
        for key, value in values.items():
            if key not in checks:
                raise ConfigError(
                    f"{where_file}unknown key '{key}' in [{section}]; expected one of "
                    + ", ".join(checks)
                )
            kwargs[key] = checks[key](f"{where_file}[{section}] {key}", value)
            from_file.add(f"{section}.{key}")
        sections[section] = _SECTIONS[section](**kwargs)
    return Config(**sections, source=source, from_file=frozenset(from_file))


def _resolve_paths(config: Config, base: Path) -> Config:
    paths = config.paths
    resolved = PathsConfig(
        pages=(base / paths.pages).resolve(),
        services=(base / paths.services).resolve(),
    )
    return replace(config, paths=resolved)


# --- printing -------------------------------------------------------------------------------


def _toml_value(value: Any) -> str:
    if isinstance(value, Path):
        value = str(value)
    if isinstance(value, str):
        # A JSON string is a valid TOML basic string (same escapes, e.g. Windows backslashes).
        return json.dumps(value, ensure_ascii=False)
    return repr(value)


_UNSET_MEANING = {
    "device_in": "system default input device",
    "device_out": "the output chosen in the editor, else a USB PnP Sound Device; never the system default",
    "host_api": "PortAudio's default host API",
}


def format_config(config: Config) -> str:
    """Render the effective config as TOML, annotated with where each value came from.

    The output parses with ``tomllib`` and loads back to the same values.
    """
    lines = ["# Effective Minitel Studio configuration"]
    if config.source is not None:
        lines.append(f"# Loaded from: {config.source}")
        lines.append("# Values marked 'default' are not set in that file.")
    else:
        lines.append(f"# No {CONFIG_FILENAME} found: using built-in defaults.")
        lines.append(f"# Copy minitel.example.toml to {CONFIG_FILENAME} to change them.")
    for section in _SECTIONS:
        lines.append("")
        lines.append(f"[{section}]")
        values = getattr(config, section)
        for f in fields(values):
            value = getattr(values, f.name)
            origin = "from file" if f"{section}.{f.name}" in config.from_file else "default"
            if value is None:
                body = f"# {f.name} not set: {_UNSET_MEANING.get(f.name, 'unset')}"
            else:
                body = f"{f.name} = {_toml_value(value)}"
            lines.append(f"{body:<44} # {origin}" if config.source is not None else body)
    return "\n".join(lines) + "\n"
