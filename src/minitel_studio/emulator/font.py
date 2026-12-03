"""The shared 8 x 10 bitmap font (``assets/font_g0.json``, made by ``tools/make_font.py``).

The same JSON is served to the browser in later phases, so the PNG renderer and the designer
draw identical glyphs. Accented letters are composed: base letter plus an accent overlay.
"""

import json
import unicodedata
from functools import cache
from importlib.resources import files

Bitmap = tuple[int, ...]  # one int per pixel row; the most significant of 8 bits is leftmost


@cache
def _font() -> dict:
    data = (files("minitel_studio") / "assets" / "font_g0.json").read_text(encoding="utf-8")
    return json.loads(data)


def _rows(hex_rows: list[str]) -> Bitmap:
    return tuple(int(h, 16) for h in hex_rows)


def font_size() -> tuple[int, int]:
    font = _font()
    return font["width"], font["height"]


def has_glyph(ch: str) -> bool:
    """True if ``ch`` has its own glyph or can be composed from a base letter and an accent."""
    return glyph(ch) is not None


@cache
def glyph(ch: str) -> Bitmap | None:
    """The bitmap for ``ch``, composing accented letters; None if the font cannot draw it."""
    font = _font()
    if ch in font["glyphs"]:
        return _rows(font["glyphs"][ch])
    decomposed = unicodedata.normalize("NFD", ch)
    if len(decomposed) != 2 or decomposed[1] not in font["accents"]:
        return None
    base, mark = decomposed
    if base == "i":
        base = font["dotless_i"]
    if base not in font["glyphs"]:
        return None
    accent = font["accents"][mark]
    rows = list(_rows(font["glyphs"][base]))
    if accent["above"] and base.isupper():
        # A capital fills rows 1-7, so drop its second row and shift the rows above it down:
        # the capital then fills rows 2-7 and the accent fits in rows 0-1.
        squeeze = font["squeeze_row"]
        rows = [0] + rows[:squeeze] + rows[squeeze + 1 :]
    overlay = _rows(accent["rows"])
    return tuple(b | a for b, a in zip(rows, overlay, strict=True))


def bitmap(ch: str) -> Bitmap:
    """Like :func:`glyph`, but falls back to a hollow box for characters the font lacks."""
    found = glyph(ch)
    return found if found is not None else _rows(_font()["fallback"])
