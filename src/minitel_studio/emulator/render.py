"""Render a ``Screen`` as text (Unicode, optionally with ANSI colours) or as a PNG image.

The PNG uses 8 x 10 pixel cells, mosaic blocks 4 px wide and 3/4/3 px tall (PROTOCOL.md §6,
§12 [C]), and by default the Minitel 1's grey levels (§6 [S]). Blinking cells are drawn in their
shown phase (a still image cannot blink); ``render_rgb(blink_hidden=True)`` draws the other phase,
for checking the designer's animation (PROTOCOL.md §9 [C]). Concealed cells show only their background unless the screen
has been unmasked (ESC 23 20 5F).
"""

from pathlib import Path

from minitel_studio.emulator.cell import (
    MODE_COVERED,
    MODE_MOSAIC,
    Cell,
    anchor_offset,
    covered_offsets,
)
from minitel_studio.emulator.font import bitmap
from minitel_studio.emulator.png import encode_png
from minitel_studio.emulator.screen import Screen
from minitel_studio.videotex.charsets import mosaic_bits, mosaic_to_sextant
from minitel_studio.videotex.codes import (
    CELL_HEIGHT,
    CELL_WIDTH,
    COLS,
    FIRST_COL,
    FIRST_ROW,
    GREY_PERCENT,
    LAST_ROW,
    MOSAIC_BLOCK_HEIGHTS,
    MOSAIC_BLOCK_WIDTH,
    STATUS_ROW,
    UNDERLINE_ROW,
    Colour,
    Size,
)

RGB = tuple[int, int, int]

# Colour mode is a convenience for colour Minitels and for telling colours apart while
# designing; the real target is grey. These RGB values are a rendering choice, not protocol.
COLOUR_RGB: dict[int, RGB] = {
    Colour.BLACK: (0, 0, 0),
    Colour.RED: (230, 40, 40),
    Colour.GREEN: (40, 200, 60),
    Colour.YELLOW: (240, 230, 50),
    Colour.BLUE: (50, 80, 230),
    Colour.MAGENTA: (220, 60, 220),
    Colour.CYAN: (60, 220, 230),
    Colour.WHITE: (255, 255, 255),
}


def grey_rgb(colour: int) -> RGB:
    level = round(255 * GREY_PERCENT[Colour(colour)] / 100)
    return (level, level, level)


def palette(grey: bool = True) -> dict[int, RGB]:
    return {c: grey_rgb(c) if grey else COLOUR_RGB[c] for c in range(len(COLOUR_RGB))}


def _visible_colours(cell: Cell, screen: Screen, blink_hidden: bool = False) -> tuple[int, int, bool]:
    """(fg, bg, draw_glyph) after inverse video, concealment and blinking.

    In the hidden phase of a blink the glyph is not drawn: the foreground takes the background
    colour, as a concealed cell does (PROTOCOL.md §9 [C])."""
    fg, bg = cell.fg, cell.bg
    if cell.inverse and cell.mode != MODE_MOSAIC:
        fg, bg = bg, fg
    hidden = (cell.conceal and not screen.reveal) or (cell.blink and blink_hidden)
    return fg, bg, not hidden


# --- text ------------------------------------------------------------------------------------


def _ansi(fg: RGB, bg: RGB) -> str:
    return f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m"


def render_text(
    screen: Screen, ansi: bool = False, grey: bool = True, show_row0: bool = False
) -> str:
    """One line per row. Mosaics become Unicode sextants (U+1FB00 block).

    With ``ansi=True`` each cell carries 24-bit ANSI colours (grey levels, or colours with
    ``grey=False``). Covered parts of double-size characters show as spaces.
    """
    colours = palette(grey)
    lines = []
    first = STATUS_ROW if show_row0 else FIRST_ROW
    for row in range(first, LAST_ROW + 1):
        parts = []
        for cell in screen.row_cells(row):
            fg, bg, visible = _visible_colours(cell, screen)
            if cell.mode == MODE_COVERED or not visible:
                ch = " "
            elif cell.mode == MODE_MOSAIC:
                ch = mosaic_to_sextant(mosaic_bits(ord(cell.ch)))
            else:
                ch = cell.ch
            parts.append(_ansi(colours[fg], colours[bg]) + ch if ansi else ch)
        lines.append("".join(parts) + ("\x1b[0m" if ansi else ""))
    return "\n".join(lines)


# --- PNG -------------------------------------------------------------------------------------


class _Canvas:
    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self.rgb = bytearray(width * height * 3)

    def fill(self, x: int, y: int, w: int, h: int, colour: RGB) -> None:
        row = bytes(colour) * w
        for yy in range(y, y + h):
            start = (yy * self.width + x) * 3
            self.rgb[start : start + w * 3] = row

    def set(self, x: int, y: int, colour: RGB) -> None:
        start = (y * self.width + x) * 3
        self.rgb[start : start + 3] = bytes(colour)

    def scaled(self, scale: int) -> bytes:
        if scale == 1:
            return bytes(self.rgb)
        out = bytearray()
        stride = self.width * 3
        for y in range(self.height):
            src = self.rgb[y * stride : (y + 1) * stride]
            line = b"".join(src[x * 3 : x * 3 + 3] * scale for x in range(self.width))
            out += line * scale
        return bytes(out)


def _glyph_pixels(cell: Cell, wf: int = 1, hf: int = 1) -> list[list[bool]]:
    """The cell's glyph as a (10*hf) x (8*wf) grid of booleans, underline included."""
    rows = list(bitmap(cell.ch))
    if cell.underline:
        rows[UNDERLINE_ROW] = (1 << CELL_WIDTH) - 1  # PROTOCOL.md §9 [V]
    grid = []
    for bits in rows:
        line = [bool(bits & (1 << (CELL_WIDTH - 1 - x))) for x in range(CELL_WIDTH)]
        line = [p for p in line for _ in range(wf)]
        grid.extend([line] * hf)
    return grid


def _draw_mosaic(canvas: _Canvas, x0: int, y0: int, cell: Cell, fg: RGB, bg: RGB) -> None:
    canvas.fill(x0, y0, CELL_WIDTH, CELL_HEIGHT, bg)
    bits = mosaic_bits(ord(cell.ch))
    gap = 1 if cell.underline else 0  # separated mosaics: a 1-pixel gap right and below
    y = y0
    block = 0
    for height in MOSAIC_BLOCK_HEIGHTS:
        for col in range(2):
            if bits & (1 << block):
                x = x0 + col * MOSAIC_BLOCK_WIDTH
                canvas.fill(x, y, MOSAIC_BLOCK_WIDTH - gap, height - gap, fg)
            block += 1
        y += height


def render_png(
    screen: Screen,
    path: str | Path | None = None,
    scale: int = 2,
    grey: bool = True,
    show_row0: bool = False,
) -> bytes:
    """Draw the screen as a PNG. Writes it to ``path`` if given, and returns the PNG bytes."""
    if scale < 1:
        raise ValueError("scale must be at least 1")
    canvas = _render(screen, grey, show_row0)
    png = encode_png(canvas.width * scale, canvas.height * scale, canvas.scaled(scale))
    if path is not None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)
    return png


def render_rgb(
    screen: Screen, grey: bool = True, show_row0: bool = False, blink_hidden: bool = False
) -> tuple[int, int, bytes]:
    """The screen as raw RGB pixels at 1:1: ``(width, height, bytes)``. The designer's
    ``renderer.js`` must draw exactly these pixels (``tests/test_designer_js.py``), in both
    phases of a blink."""
    canvas = _render(screen, grey, show_row0, blink_hidden)
    return canvas.width, canvas.height, bytes(canvas.rgb)


def _render(screen: Screen, grey: bool, show_row0: bool, blink_hidden: bool = False) -> _Canvas:
    colours = palette(grey)
    first = STATUS_ROW if show_row0 else FIRST_ROW
    rows = LAST_ROW - first + 1
    canvas = _Canvas(COLS * CELL_WIDTH, rows * CELL_HEIGHT)

    def origin(row: int, col: int) -> tuple[int, int]:
        return (col - FIRST_COL) * CELL_WIDTH, (row - first) * CELL_HEIGHT

    anchors: list[tuple[int, int, Cell]] = []
    for row in range(first, LAST_ROW + 1):
        for col, cell in enumerate(screen.row_cells(row), start=FIRST_COL):
            x0, y0 = origin(row, col)
            fg, bg, visible = _visible_colours(cell, screen, blink_hidden)
            if cell.mode == MODE_MOSAIC:
                if visible:
                    _draw_mosaic(canvas, x0, y0, cell, colours[fg], colours[bg])
                else:
                    canvas.fill(x0, y0, CELL_WIDTH, CELL_HEIGHT, colours[bg])
                continue
            canvas.fill(x0, y0, CELL_WIDTH, CELL_HEIGHT, colours[bg])
            if cell.mode == MODE_COVERED:
                continue  # drawn by its anchor, if it still has one
            if cell.is_anchor:
                anchors.append((row, col, cell))
                continue
            if visible:
                for y, line in enumerate(_glyph_pixels(cell)):
                    for x, ink in enumerate(line):
                        if ink:
                            canvas.set(x0 + x, y0 + y, colours[fg])

    # Double-size characters: the glyph is scaled over the anchor and the cells it covers,
    # clipped to the cells that are still covered by it (PROTOCOL.md §16 note [D]).
    for row, col, cell in anchors:
        wf = 2 if cell.size & Size.DOUBLE_WIDTH else 1
        hf = 2 if cell.size & Size.DOUBLE_HEIGHT else 1
        fg, bg, visible = _visible_colours(cell, screen, blink_hidden)
        if not visible:
            continue
        pixels = _glyph_pixels(cell, wf, hf)
        top_row = row - (hf - 1)
        allowed = {(row, col)}
        for dr, dc, direction in covered_offsets(cell.size):
            r, c = row + dr, col + dc
            if screen.in_bounds(r, c):
                other = screen[r, c]
                if other.mode == MODE_COVERED and anchor_offset(other.size) == (-dr, -dc):
                    allowed.add((r, c))
        for r, c in allowed:
            if r < first:
                continue
            x0, y0 = origin(r, c)
            # Which part of the big glyph falls in this cell.
            px0 = (c - col) * CELL_WIDTH
            py0 = (r - top_row) * CELL_HEIGHT
            canvas.fill(x0, y0, CELL_WIDTH, CELL_HEIGHT, colours[bg])
            for y in range(CELL_HEIGHT):
                line = pixels[py0 + y]
                for x in range(CELL_WIDTH):
                    if line[px0 + x]:
                        canvas.set(x0 + x, y0 + y, colours[fg])

    return canvas
