"""A hand-written generator of random *valid* pages, for round-trip tests.

A page is valid when Videotex can show it exactly. Every cell can be produced, with one rule
(PROTOCOL.md §10): a text cell that is not a space takes its background, conceal and underline
from the nearest *delimiter* on its left in the same row (a space or a mosaic; covered cells
are skipped), or the defaults if there is none. A mosaic delimiter passes on no underline.

The generator edits a page the way the editor does (``Page.set_cell``, so double-size characters
overlap and clip like on the screen), then makes every text cell obey the rule above.
"""

import random
from dataclasses import replace

from minitel_studio.emulator.cell import MODE_COVERED, MODE_MOSAIC, MODE_TEXT, Cell, anchor_offset
from minitel_studio.page.model import Page, mosaic_char
from minitel_studio.videotex.codes import FIRST_COL, FIRST_ROW, LAST_COL, LAST_ROW, Size

TEXT_CHARS = "ABCXYZabcxyz0189 .,:;!?-+*/()[]<>=@#$%&'\"_éèàçêëîôùûüÉÈÇ£§°±÷←→↓Œœß�"
SIZES = [Size.NORMAL] * 6 + [Size.DOUBLE_HEIGHT, Size.DOUBLE_WIDTH, Size.DOUBLE]


def random_cell(rng: random.Random) -> Cell:
    fg, bg = rng.randrange(8), rng.randrange(8)
    blink, conceal = rng.random() < 0.1, rng.random() < 0.1
    if rng.random() < 0.35:
        return Cell(mosaic_char(rng.randrange(64)), MODE_MOSAIC, fg, bg, blink,
                    underline=rng.random() < 0.3, conceal=conceal)
    return Cell(rng.choice(TEXT_CHARS), MODE_TEXT, fg, bg, blink, inverse=rng.random() < 0.15,
                underline=rng.random() < 0.15, conceal=conceal, size=rng.choice(SIZES))


def random_page(rng: random.Random, edits: int | None = None) -> Page:
    page = Page()
    if edits is None:
        edits = rng.choice([5, 30, 120, 400])
    for _ in range(edits):
        row, col = rng.randint(FIRST_ROW, LAST_ROW), rng.randint(FIRST_COL, LAST_COL)
        cell = random_cell(rng)
        run = rng.choice([1, 1, 1, 3, 6, 15])  # runs make REP likely
        for c in range(col, min(col + run, LAST_COL + 1)):
            page.set_cell(row, c, cell)
    fix_zones(page)
    return page


def fix_zones(page: Page) -> None:
    """Make every non-space text cell take the zone of the delimiter on its left (see above)."""
    for row in range(FIRST_ROW, LAST_ROW + 1):
        zone = (0, False, False)
        for col in range(FIRST_COL, LAST_COL + 1):
            cell = page[row, col]
            if cell.mode == MODE_COVERED:
                continue
            if cell.mode == MODE_MOSAIC:
                zone = (cell.bg, cell.conceal, False)
            elif cell.ch == " ":
                zone = (cell.bg, cell.conceal, cell.underline)
            elif (cell.bg, cell.conceal, cell.underline) != zone:
                bg, conceal, underline = zone
                page[row, col] = replace(cell, bg=bg, conceal=conceal, underline=underline)
                if cell.bg != bg:
                    _recolour_covered(page, row, col, bg)


def _recolour_covered(page: Page, row: int, col: int, bg: int) -> None:
    """Covered cells carry their anchor's colours: keep them in step."""
    anchor = page[row, col]
    if not anchor.is_anchor:
        return
    for r in (row - 1, row):
        for c in (col, col + 1):
            if (r, c) != (row, col) and page.in_bounds(r, c):
                cell = page[r, c]
                if cell.mode == MODE_COVERED and (r + anchor_offset(cell.size)[0],
                                                  c + anchor_offset(cell.size)[1]) == (row, col):
                    page[r, c] = replace(cell, bg=bg)
