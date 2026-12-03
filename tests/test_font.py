"""emulator.font and the committed font asset (made by tools/make_font.py)."""

import importlib.util
import json
import unicodedata
from importlib.resources import files
from pathlib import Path
from types import ModuleType

from minitel_studio.emulator.font import bitmap, font_size, glyph, has_glyph
from minitel_studio.emulator.interpreter import ERROR_GLYPH, Interpreter
from minitel_studio.videotex.codes import CELL_HEIGHT, CELL_WIDTH, G2_SYMBOLS

TOOLS = Path(__file__).resolve().parents[1] / "tools"
FRENCH = "àâäéèêëîïôöùûüÿçÀÂÉÈÊËÎÏÔÙÛÜÇ"


def load_tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_font_size_matches_cells() -> None:
    assert font_size() == (CELL_WIDTH, CELL_HEIGHT)


def test_every_ascii_glyph_exists_and_is_distinct() -> None:
    glyphs = {}
    for code in range(0x20, 0x7F):
        g = glyph(chr(code))
        assert g is not None, chr(code)
        assert len(g) == CELL_HEIGHT and all(0 <= row < 1 << CELL_WIDTH for row in g)
        glyphs[chr(code)] = g
    assert len(set(glyphs.values())) == len(glyphs)
    assert glyphs[" "] == (0,) * CELL_HEIGHT


def test_upper_and_lower_case_differ() -> None:
    for c in "abcdefghijklmnopqrstuvwxyz":
        assert glyph(c) != glyph(c.upper())


def test_g2_symbols_and_error_glyph_exist() -> None:
    for ch in [*G2_SYMBOLS.values(), ERROR_GLYPH]:
        assert has_glyph(ch), ch


def test_french_accents_compose_and_differ_from_base() -> None:
    seen = set()
    for ch in FRENCH:
        g = glyph(ch)
        assert g is not None, ch
        assert g not in seen, ch
        seen.add(g)
        assert g != glyph(unicodedata.normalize("NFD", ch)[0]), ch


def test_missing_character_falls_back_to_a_box() -> None:
    assert glyph("€") is None
    box = bitmap("€")
    assert box != bitmap(" ") and any(box)


def test_committed_font_matches_the_generator() -> None:
    committed = json.loads((files("minitel_studio") / "assets" / "font_g0.json").read_text("utf-8"))
    assert committed == load_tool("make_font").build()


def test_committed_font_uses_lf() -> None:
    assert b"\r\n" not in (files("minitel_studio") / "assets" / "font_g0.json").read_bytes()


def test_font_preview_page_is_clean() -> None:
    it = Interpreter()
    it.feed(load_tool("font_preview").preview_bytes())
    assert it.warnings == []
