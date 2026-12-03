"""Every subpackage imports, and importing never loads sounddevice (PortAudio)."""

import importlib
import subprocess
import sys

import pytest

SUBPACKAGES = [
    "minitel_studio",
    "minitel_studio.videotex",
    "minitel_studio.emulator",
    "minitel_studio.page",
    "minitel_studio.modem",
    "minitel_studio.transport",
    "minitel_studio.server",
    "minitel_studio.designer",
]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__, f"{name} needs a docstring describing its responsibility"


def test_assets_folder_ships_with_package() -> None:
    from importlib.resources import files

    assert (files("minitel_studio") / "assets").is_dir()
    assert (files("minitel_studio") / "designer" / "static").is_dir()


def test_imports_do_not_load_sounddevice() -> None:
    """CI runners without PortAudio rely on this. Run in a fresh interpreter, since this
    pytest process may already have imported sounddevice in another test."""
    modules = SUBPACKAGES + [
        "minitel_studio.cli",
        "minitel_studio.config",
        "minitel_studio.transport.devices",
    ]
    code = (
        "import sys\n"
        + "".join(f"import {m}\n" for m in modules)
        + "import minitel_studio.cli as c; c.build_parser()\n"
        + "sys.exit(1 if 'sounddevice' in sys.modules else 0)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, "importing minitel_studio loaded sounddevice\n" + result.stderr
