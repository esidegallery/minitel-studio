"""Per-user settings that the app itself changes, such as the sound card chosen in the editor.

``minitel.toml`` (config.py) is written by hand and lives next to the project. This file is
written by the app, and lives **outside the app folder**, because the Mac launcher replaces that
folder on every update (DECISIONS.md 2026-12-14):

- Windows: ``%LOCALAPPDATA%\\Minitel Studio\\settings.json``
- macOS: ``~/Library/Application Support/Minitel Studio/settings.json``
- elsewhere: ``$XDG_CONFIG_HOME/minitel-studio/settings.json`` (default ``~/.config``)

The environment variable ``MTS_SETTINGS`` names another file instead (the tests use it, so they
never touch the real one).

The file is small JSON. A missing, unreadable or malformed file counts as empty: a setting is a
convenience, never a reason not to start.
"""

import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger("minitel_studio.settings")

SETTINGS_ENV = "MTS_SETTINGS"
SETTINGS_FILENAME = "settings.json"
FORMAT_VERSION = 1


def settings_path(platform: str = sys.platform, env: dict[str, str] | None = None,
                  home: Path | None = None) -> Path:
    """Where the settings file lives on this machine (see the module docstring)."""
    env = os.environ if env is None else env
    home = home or Path.home()
    if env.get(SETTINGS_ENV):
        return Path(env[SETTINGS_ENV])
    if platform.startswith("win"):
        base = Path(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") else home / "AppData" / "Local"
        return base / "Minitel Studio" / SETTINGS_FILENAME
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Minitel Studio" / SETTINGS_FILENAME
    base = Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else home / ".config"
    return base / "minitel-studio" / SETTINGS_FILENAME


@dataclass(frozen=True)
class SavedDevice:
    """An output device as the user chose it: its name and host API, as PortAudio reports them.
    Not its index, which changes when devices are plugged in or out."""

    name: str
    host_api: str

    def label(self) -> str:
        return f"{self.name} ({self.host_api})"


class Settings:
    """The settings file. Each read goes to the file, so the editor and ``mts send`` always agree."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings_path()

    def load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:  # unreadable, or not JSON
            log.warning("Ignoring the settings file %s: %s", self.path, e)
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, data: dict[str, Any]) -> None:
        """Write the whole file: to a temporary file first, then swap it in, so a crash never
        leaves half a file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({**data, "version": FORMAT_VERSION}, indent=2) + "\n",
                       encoding="utf-8")
        os.replace(tmp, self.path)

    def output_device(self) -> SavedDevice | None:
        """The sound card chosen in the editor, or None."""
        entry = self.load().get("output_device")
        if not isinstance(entry, dict):
            return None
        name, host_api = entry.get("name"), entry.get("host_api")
        if not (isinstance(name, str) and name and isinstance(host_api, str)):
            return None
        return SavedDevice(name, host_api)

    def set_output_device(self, device: SavedDevice) -> None:
        data = self.load()
        data["output_device"] = {"name": device.name, "host_api": device.host_api}
        self.save(data)
