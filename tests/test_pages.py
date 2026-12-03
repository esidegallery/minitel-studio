"""The hand-made pages in tests/data/ and the screenshots in docs/screenshots/ are up to date."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from minitel_studio.emulator.interpreter import Interpreter
from minitel_studio.emulator.png import decode_png_rgb

ROOT = Path(__file__).resolve().parents[1]

# Pages that contain deliberately unusual sequences, and how many warnings each gives.
EXPECTED_WARNINGS = {"cursor": 6, "charsets": 1}


def load_tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PAGES = load_tool("make_test_pages").PAGES


@pytest.mark.parametrize("name", sorted(PAGES))
def test_committed_page_matches_generator(name: str) -> None:
    committed = (ROOT / "tests" / "data" / f"{name}.vdt").read_bytes()
    assert committed == PAGES[name](), "run: python tools/make_test_pages.py"


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_warnings(name: str) -> None:
    it = Interpreter()
    it.feed(PAGES[name]())
    assert len(it.warnings) == EXPECTED_WARNINGS.get(name, 0), it.warnings


def test_committed_screenshots_match_the_emulator() -> None:
    # Compare decoded pixels, not PNG bytes: zlib output may differ between platforms.
    shots = load_tool("make_screenshots").screenshots()
    for name, png in shots.items():
        committed = ROOT / "docs" / "screenshots" / name
        assert committed.exists(), f"{name} missing: run python tools/make_screenshots.py"
        assert decode_png_rgb(committed.read_bytes()) == decode_png_rgb(png), (
            f"{name} is out of date: run python tools/make_screenshots.py and look at it"
        )
