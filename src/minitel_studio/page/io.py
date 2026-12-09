"""Load and save ``.mtp.json`` pages (ARCHITECTURE.md §5).

Each layer is a list of 24 strings of 40 characters, one per row, so a git diff shows exactly
which rows changed. Loading is strict: anything that does not describe a page the emulator could
show is a :class:`PageFormatError` naming the layer, row and column. Saving is stable: loading a
saved page and saving it again gives the same text.
"""

import json
from pathlib import Path
from typing import Any

from minitel_studio.emulator.cell import (
    MODE_COVERED,
    MODE_MOSAIC,
    MODE_TEXT,
    Cell,
    anchor_offset,
    covered_offsets,
    fit_size,
)
from minitel_studio.emulator.interpreter import ERROR_GLYPH  # a page may hold SUB's symbol
from minitel_studio.page.model import PAGE_ROWS, Page
from minitel_studio.videotex.charsets import encode_char, is_mosaic_code, normalize_char
from minitel_studio.videotex.codes import COLOUR_COUNT, COLS, FIRST_COL, FIRST_ROW, Size

FORMAT = "minitel-page"
VERSION = 1
SUFFIX = ".mtp.json"
LAYERS = ("text", "mode", "fg", "bg", "flags")

# The flags layer: one character per cell, chr(0x30 + bitmask).
FLAG_BASE = 0x30
FLAG_BLINK, FLAG_INVERSE, FLAG_UNDERLINE, FLAG_CONCEAL = 1, 2, 4, 8
FLAG_DOUBLE_HEIGHT, FLAG_DOUBLE_WIDTH = 16, 32
FLAG_MAX = 63
TOP_KEYS = {"format", "version", "name", "layers", "regions", "page", "meta"}
PAGE_KEYS = {"cursor", "clear"}


class PageFormatError(ValueError):
    """The file is not a valid page. The message says where."""


# --- cells <-> layer characters ---------------------------------------------------------------


def _flags(cell: Cell) -> str:
    bits = (
        FLAG_BLINK * cell.blink
        | FLAG_INVERSE * cell.inverse
        | FLAG_UNDERLINE * cell.underline
        | FLAG_CONCEAL * cell.conceal
        | FLAG_DOUBLE_HEIGHT * bool(cell.size & Size.DOUBLE_HEIGHT)
        | FLAG_DOUBLE_WIDTH * bool(cell.size & Size.DOUBLE_WIDTH)
    )
    return chr(FLAG_BASE + bits)


def _layer_chars(cell: Cell) -> tuple[str, str, str, str, str]:
    text = " " if cell.mode == MODE_COVERED else cell.ch
    return text, cell.mode, str(cell.fg), str(cell.bg), _flags(cell)


def is_text_char(ch: str) -> bool:
    """True if ``ch`` can be a text cell: G0, a G2 symbol, an accented letter, or SUB's symbol."""
    if ch == ERROR_GLYPH:
        return True
    try:
        encode_char(ch)
    except ValueError:
        return False
    return True


# --- saving --------------------------------------------------------------------------------------


def grid_layers(rows: list[list[Cell]]) -> dict[str, list[str]]:
    """Rows of cells as layers: one string per row in each layer. Also used to stream emulator
    screens to the designer, so the browser reads one format."""
    layers: dict[str, list[str]] = {name: [] for name in LAYERS}
    for row in rows:
        columns = list(zip(*(_layer_chars(cell) for cell in row), strict=True))
        for name, chars in zip(LAYERS, columns, strict=True):
            layers[name].append("".join(chars))
    return layers


def page_to_dict(page: Page) -> dict[str, Any]:
    layers = grid_layers(page.grid)
    return {
        "format": FORMAT,
        "version": VERSION,
        "name": page.name,
        "layers": layers,
        "regions": page.regions,
        "page": {"cursor": page.cursor, "clear": page.clear},
        "meta": page.meta,
    }


def dumps(page: Page) -> str:
    return json.dumps(page_to_dict(page), ensure_ascii=False, indent=2) + "\n"


def save(page: Page, path: str | Path) -> None:
    Path(path).write_text(dumps(page), encoding="utf-8", newline="\n")


# --- loading -------------------------------------------------------------------------------------


def _fail(message: str) -> PageFormatError:
    return PageFormatError(message)


def _where(layer: str, row: int, col: int) -> str:
    return f"layer {layer!r}, row {row}, column {col}"


def _cell_from_layers(chars: dict[str, str], row: int, col: int) -> Cell:
    text, mode, fg, bg, flags = (chars[name] for name in LAYERS)
    if mode not in (MODE_TEXT, MODE_MOSAIC, MODE_COVERED):
        raise _fail(f"{_where('mode', row, col)}: {mode!r} is not t, m or _")
    for name, value in (("fg", fg), ("bg", bg)):
        if not ("0" <= value <= str(COLOUR_COUNT - 1)) or len(value) != 1:
            raise _fail(f"{_where(name, row, col)}: {value!r} is not a colour 0-7")
    bits = ord(flags) - FLAG_BASE
    if not 0 <= bits <= FLAG_MAX:
        raise _fail(f"{_where('flags', row, col)}: {flags!r} is not a flag character")
    size = Size((Size.DOUBLE_HEIGHT if bits & FLAG_DOUBLE_HEIGHT else 0)
                | (Size.DOUBLE_WIDTH if bits & FLAG_DOUBLE_WIDTH else 0))
    attrs = {
        "fg": int(fg), "bg": int(bg), "blink": bool(bits & FLAG_BLINK),
        "inverse": bool(bits & FLAG_INVERSE), "underline": bool(bits & FLAG_UNDERLINE),
        "conceal": bool(bits & FLAG_CONCEAL), "size": size,
    }
    if mode == MODE_TEXT:
        if not is_text_char(text):
            raise _fail(f"{_where('text', row, col)}: {text!r} cannot be shown on the Minitel")
        if fit_size(size, row, col) != size:
            raise _fail(f"{_where('flags', row, col)}: this size does not fit here "
                        "(no double height on row 1, no double width in column 40)")
        return Cell(normalize_char(text), MODE_TEXT, **attrs)  # "^" -> "↑" (§12 [V])
    if mode == MODE_MOSAIC:
        if not is_mosaic_code(ord(text)):
            raise _fail(f"{_where('text', row, col)}: {text!r} is not a mosaic character")
        if attrs["inverse"] or size != Size.NORMAL:
            raise _fail(f"{_where('flags', row, col)}: mosaics have no inverse or size")
        return Cell(text, MODE_MOSAIC, **attrs)
    # Covered: only the direction to its anchor, and the anchor's colours.
    if text != " ":
        raise _fail(f"{_where('text', row, col)}: a covered cell holds a space")
    if size == Size.NORMAL or bits & ~(FLAG_DOUBLE_HEIGHT | FLAG_DOUBLE_WIDTH):
        raise _fail(f"{_where('flags', row, col)}: a covered cell holds only its anchor direction")
    return Cell("", MODE_COVERED, attrs["fg"], attrs["bg"], size=size)


def _check_covered(page: Page) -> None:
    """Every covered cell must belong to an anchor that covers it, in the anchor's colours."""
    for row in range(FIRST_ROW, FIRST_ROW + PAGE_ROWS):
        for col in range(FIRST_COL, FIRST_COL + COLS):
            cell = page[row, col]
            if cell.mode != MODE_COVERED:
                continue
            dr, dc = anchor_offset(cell.size)
            ar, ac = row + dr, col + dc
            anchor = page[ar, ac] if page.in_bounds(ar, ac) else None
            ok = (
                anchor is not None and anchor.is_anchor
                and (-dr, -dc, cell.size) in covered_offsets(anchor.size)
                and (anchor.fg, anchor.bg) == (cell.fg, cell.bg)
            )
            if not ok:
                raise _fail(f"{_where('mode', row, col)}: covered cell without a matching "
                            "double-size character")


def _string_list(layers: dict[str, Any], name: str) -> list[str]:
    rows = layers.get(name)
    if not isinstance(rows, list) or len(rows) != PAGE_ROWS:
        raise _fail(f"layer {name!r} must be a list of {PAGE_ROWS} strings")
    for i, s in enumerate(rows):
        if not isinstance(s, str) or len(s) != COLS:
            raise _fail(f"layer {name!r}, row {FIRST_ROW + i}: must be a string of {COLS} characters")
    return rows


def page_from_dict(data: Any) -> Page:
    if not isinstance(data, dict):
        raise _fail("a page is a JSON object")
    unknown = set(data) - TOP_KEYS
    if unknown:
        raise _fail(f"unknown keys: {', '.join(sorted(unknown))}")
    if data.get("format") != FORMAT:
        raise _fail(f"'format' must be {FORMAT!r}")
    if data.get("version") != VERSION:
        raise _fail(f"unsupported version {data.get('version')!r} (this program reads {VERSION})")
    name = data.get("name", "untitled")
    if not isinstance(name, str):
        raise _fail("'name' must be a string")
    layers = data.get("layers")
    if not isinstance(layers, dict) or set(layers) != set(LAYERS):
        raise _fail(f"'layers' must have exactly: {', '.join(LAYERS)}")
    rows = {name_: _string_list(layers, name_) for name_ in LAYERS}
    regions = data.get("regions", [])
    if not isinstance(regions, list):
        raise _fail("'regions' must be a list")
    options = data.get("page", {})
    if not isinstance(options, dict) or set(options) - PAGE_KEYS:
        raise _fail(f"'page' may only have: {', '.join(sorted(PAGE_KEYS))}")
    for key in options:
        if not isinstance(options[key], bool):
            raise _fail(f"'page.{key}' must be true or false")
    meta = data.get("meta", {})
    if not isinstance(meta, dict):
        raise _fail("'meta' must be an object")

    page = Page(name=name, regions=regions, meta=meta,
                cursor=options.get("cursor", False), clear=options.get("clear", True))
    for r in range(PAGE_ROWS):
        for c in range(COLS):
            chars = {n: rows[n][r][c] for n in LAYERS}
            page[FIRST_ROW + r, FIRST_COL + c] = _cell_from_layers(chars, FIRST_ROW + r, FIRST_COL + c)
    _check_covered(page)
    return page


def loads(text: str) -> Page:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise PageFormatError(f"not valid JSON: {e}") from None
    return page_from_dict(data)


def load(path: str | Path) -> Page:
    return loads(Path(path).read_text(encoding="utf-8"))
