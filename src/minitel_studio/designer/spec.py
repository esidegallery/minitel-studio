"""Everything the browser needs to draw and edit cells, built from the Python sources of truth.

The designer's JavaScript has no protocol numbers of its own (CLAUDE.md: protocol constants live
only in ``videotex/codes.py``). It loads this once from ``/api/spec``: the font bitmaps (accented
letters already composed), colours and grey levels, the mosaic block layout, the flag bits of the
page format and the screen geometry.
"""

import unicodedata
from typing import Any

from minitel_studio.config import CONNECT_WINDOW_S
from minitel_studio.emulator.font import bitmap, glyph
from minitel_studio.emulator.interpreter import ERROR_GLYPH
from minitel_studio.emulator.render import COLOUR_RGB, grey_rgb
from minitel_studio.page import io
from minitel_studio.page.model import MOSAIC_HEIGHT, MOSAIC_WIDTH
from minitel_studio.transport.devices import USB_CARD_NAME
from minitel_studio.videotex.charsets import encode_char, g0_char
from minitel_studio.videotex.codes import (
    ACCENT_COMBINING,
    BLINK_HIDDEN_S,
    BLINK_SHOWN_S,
    CELL_HEIGHT,
    CELL_WIDTH,
    COLS,
    DEFAULT_BG,
    DEFAULT_FG,
    FIRST_COL,
    FIRST_ROW,
    G0_DISPLAY,
    G2_SYMBOLS,
    GREY_ORDER,
    GREY_PERCENT,
    LAST_COL,
    LAST_ROW,
    MOSAIC_BASE,
    MOSAIC_BLOCK_BITS,
    MOSAIC_BLOCK_HEIGHTS,
    MOSAIC_BLOCK_WIDTH,
    PRINTABLE_FIRST,
    PRINTABLE_LAST,
    ROWS,
    STATUS_ROW,
    UNDERLINE_ROW,
    Colour,
    Size,
)
from minitel_studio.videotex.profiles import DEFAULT_PROFILE


def text_chars() -> list[str]:
    """Every character a text cell can hold: G0, the G2 symbols, accented letters, SUB's symbol."""
    chars = [g0_char(c) for c in range(PRINTABLE_FIRST, PRINTABLE_LAST + 1)]  # 0x5E is ↑
    chars += list(G2_SYMBOLS.values())
    for base in range(PRINTABLE_FIRST + 1, PRINTABLE_LAST + 1):
        for mark in ACCENT_COMBINING.values():
            composed = unicodedata.normalize("NFC", chr(base) + mark)
            if len(composed) == 1 and composed not in chars:
                try:
                    encode_char(composed)
                except ValueError:
                    continue
                chars.append(composed)
    chars.append(ERROR_GLYPH)
    return chars


def palette_chars() -> list[str]:
    """The non-ASCII characters offered in the editor's palette: G2 symbols, then the accented
    letters French needs (any other accented letter can still be typed). Characters the device
    profile lacks are listed too; the editor dims them (``spec["profile"]``)."""
    french = "àâäçéèêëîïôöùûüÿÀÂÄÇÉÈÊËÎÏÔÖÙÛÜ"
    return list(G2_SYMBOLS.values()) + [ch for ch in french if _encodable(ch)]


def _encodable(ch: str) -> bool:
    try:
        encode_char(ch)
    except ValueError:
        return False
    return glyph(ch) is not None


def editor_spec(version: str) -> dict[str, Any]:
    font = {ch: list(bitmap(ch)) for ch in text_chars() if glyph(ch) is not None}
    aliases = {chr(code): ch for code, ch in G0_DISPLAY.items()}  # "^" -> "↑" (§12 [V])
    return {
        "version": version,
        "geometry": {
            "rows": ROWS,
            "statusRow": STATUS_ROW,
            "firstRow": FIRST_ROW,
            "lastRow": LAST_ROW,
            "cols": COLS,
            "firstCol": FIRST_COL,
            "lastCol": LAST_COL,
            "cellWidth": CELL_WIDTH,
            "cellHeight": CELL_HEIGHT,
            "mosaicWidth": MOSAIC_WIDTH,
            "mosaicHeight": MOSAIC_HEIGHT,
        },
        "font": {
            "glyphs": font,
            "fallback": list(bitmap("￿")),  # the hollow box for anything unknown
            "underlineRow": UNDERLINE_ROW,  # PROTOCOL.md §9 [V]
        },
        # Typing or pasting the key gives the character the Minitel shows for its code.
        "aliases": aliases,
        # The device profile (PROTOCOL.md §12 [V]): characters it lacks and what it shows.
        "profile": {
            "name": DEFAULT_PROFILE.name,
            "description": DEFAULT_PROFILE.description,
            "unsupported": sorted(DEFAULT_PROFILE.unsupported),
            "shownAs": DEFAULT_PROFILE.shown_as,
        },
        "paletteChars": palette_chars(),
        "mosaic": {
            "base": MOSAIC_BASE,
            "blockBits": list(MOSAIC_BLOCK_BITS),
            "blockHeights": list(MOSAIC_BLOCK_HEIGHTS),
            "blockWidth": MOSAIC_BLOCK_WIDTH,
        },
        "colours": [
            {
                "code": int(c),
                "name": c.name.lower(),
                "greyPercent": GREY_PERCENT[c],
                "grey": list(grey_rgb(c)),
                "rgb": list(COLOUR_RGB[c]),
            }
            for c in Colour
        ],
        "greyOrder": [int(c) for c in GREY_ORDER],
        "defaults": {"fg": int(DEFAULT_FG), "bg": int(DEFAULT_BG)},
        "size": {
            "normal": int(Size.NORMAL),
            "doubleHeight": int(Size.DOUBLE_HEIGHT),
            "doubleWidth": int(Size.DOUBLE_WIDTH),
            "double": int(Size.DOUBLE),
        },
        "format": {
            "format": io.FORMAT,
            "version": io.VERSION,
            "suffix": io.SUFFIX,
            "layers": list(io.LAYERS),
            "flagBase": io.FLAG_BASE,
            "flags": {
                "blink": io.FLAG_BLINK,
                "inverse": io.FLAG_INVERSE,
                "underline": io.FLAG_UNDERLINE,
                "conceal": io.FLAG_CONCEAL,
                "doubleHeight": io.FLAG_DOUBLE_HEIGHT,
                "doubleWidth": io.FLAG_DOUBLE_WIDTH,
            },
        },
        "errorGlyph": ERROR_GLYPH,
        # PROTOCOL.md §9 [V]: blinking cells are shown, then hidden, in these milliseconds.
        "blink": {"shownMs": round(BLINK_SHOWN_S * 1000), "hiddenMs": round(BLINK_HIDDEN_S * 1000)},
        # Send to Minitel: the carrier starts, then the user presses Connexion/Fin within this.
        "send": {"connectWindowS": CONNECT_WINDOW_S, "cardName": USB_CARD_NAME},
    }
