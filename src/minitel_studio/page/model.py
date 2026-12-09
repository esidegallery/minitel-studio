"""The page model: 24 rows x 40 columns of the emulator's own ``Cell`` (rows 1-24).

A page is what the screen should look like after it is sent, so it uses exactly the same cells
as the emulator (ARCHITECTURE.md §3), and a preview is always ``emulate(compile(page))``.
Edits go through :func:`minitel_studio.emulator.cell.place`, so double-size characters behave
in the editor exactly as on the screen.
"""

from dataclasses import dataclass, field, replace
from typing import Any

from minitel_studio.emulator.cell import BLANK, MODE_MOSAIC, MODE_TEXT, Cell, fit_size, place
from minitel_studio.emulator.screen import Screen
from minitel_studio.videotex.charsets import mosaic_bits, mosaic_code, normalize_char
from minitel_studio.videotex.codes import (
    COLS,
    FIRST_COL,
    FIRST_ROW,
    LAST_COL,
    LAST_ROW,
    Size,
)

PAGE_ROWS = LAST_ROW - FIRST_ROW + 1  # 24
MOSAIC_WIDTH = COLS * 2  # 80 mosaic pixels across
MOSAIC_HEIGHT = PAGE_ROWS * 3  # 72 down


def _blank_grid() -> list[list[Cell]]:
    return [[BLANK] * COLS for _ in range(PAGE_ROWS)]


@dataclass
class Page:
    """A page. Index cells with ``page[row, col]``, rows 1-24 and columns 1-40.

    ``regions`` is kept for the input/output fields of a later phase and is not validated yet.
    ``cursor`` and ``clear`` say whether the compiled page turns the cursor on at the end and
    whether it starts by clearing the screen.
    """

    name: str = "untitled"
    grid: list[list[Cell]] = field(default_factory=_blank_grid)
    regions: list[Any] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    cursor: bool = False
    clear: bool = True

    # --- grid access ---------------------------------------------------------------------

    def __getitem__(self, pos: tuple[int, int]) -> Cell:
        row, col = pos
        if not (FIRST_ROW <= row <= LAST_ROW and FIRST_COL <= col <= LAST_COL):
            raise IndexError(f"no page cell at row {row}, column {col}")
        return self.grid[row - FIRST_ROW][col - FIRST_COL]

    def __setitem__(self, pos: tuple[int, int], cell: Cell) -> None:
        """Raw write with no double-size handling. Use :meth:`set_cell` for edits."""
        row, col = pos
        self._check(row, col)
        self.grid[row - FIRST_ROW][col - FIRST_COL] = cell

    @staticmethod
    def in_bounds(row: int, col: int) -> bool:
        return FIRST_ROW <= row <= LAST_ROW and FIRST_COL <= col <= LAST_COL

    @classmethod
    def _check(cls, row: int, col: int) -> None:
        if not cls.in_bounds(row, col):
            raise IndexError(f"no page cell at row {row}, column {col}")

    def rows(self) -> list[list[Cell]]:
        return [list(r) for r in self.grid]

    # --- editing -------------------------------------------------------------------------

    def set_cell(self, row: int, col: int, cell: Cell) -> Cell:
        """Write ``cell`` as the Minitel would: sizes are fitted to the position, and writing
        over part of a double-size character follows the emulator's rules. Returns the cell as
        written (its size may have been reduced)."""
        self._check(row, col)
        if cell.mode == MODE_TEXT:
            size = fit_size(cell.size, row, col)
            if size != cell.size:
                cell = replace(cell, size=size)
        elif cell.size != Size.NORMAL:
            cell = replace(cell, size=Size.NORMAL)
        place(self, cell, row, col)
        return cell

    def set_text(self, row: int, col: int, text: str, **attrs: Any) -> int:
        """Write ``text`` from (row, col) with the given ``Cell`` attributes (``fg``, ``bg``,
        ``size``, ...). Stops at the end of the row. Returns the column after the text."""
        for ch in text:
            if col > LAST_COL:
                break
            # "^" becomes "↑", the character 0x5E shows (PROTOCOL.md §12 [V]).
            written = self.set_cell(row, col, Cell(normalize_char(ch), MODE_TEXT, **attrs))
            col += 2 if written.size & Size.DOUBLE_WIDTH else 1
        return col

    def set_mosaic_pixel(self, x: int, y: int, on: bool, fg: int | None = None,
                         bg: int | None = None, blink: bool | None = None) -> None:
        """Set one pixel of the 80 x 72 mosaic grid (x 0-79, y 0-71).

        Turning a pixel on in a cell that is not a mosaic makes it an empty mosaic first,
        keeping its colours (and blink) unless ``fg``/``bg`` (``blink``) are given. Turning a pixel off in a cell that is
        not a mosaic does nothing.
        """
        if not (0 <= x < MOSAIC_WIDTH and 0 <= y < MOSAIC_HEIGHT):
            raise IndexError(f"no mosaic pixel at ({x}, {y})")
        row, col = FIRST_ROW + y // 3, FIRST_COL + x // 2
        bit = 1 << ((y % 3) * 2 + x % 2)  # blocks numbered as in charsets: 0 top-left .. 5
        old = self[row, col]
        if old.mode != MODE_MOSAIC:
            if not on:
                return
            old = Cell(mosaic_char(0), MODE_MOSAIC, old.fg if old.mode == MODE_TEXT else BLANK.fg,
                       old.bg, old.blink, conceal=old.conceal)
        bits = mosaic_bits(ord(old.ch))
        bits = bits | bit if on else bits & ~bit
        cell = replace(old, ch=mosaic_char(bits),
                       fg=old.fg if fg is None else fg, bg=old.bg if bg is None else bg,
                       blink=old.blink if blink is None else blink)
        self.set_cell(row, col, cell)

    def clear_all(self) -> None:
        self.grid = _blank_grid()

    # --- conversion ----------------------------------------------------------------------

    def to_screen(self) -> Screen:
        """A ``Screen`` holding this page in rows 1-24 (row 0 blank)."""
        screen = Screen()
        for r in range(PAGE_ROWS):
            screen.grid[FIRST_ROW + r] = list(self.grid[r])
        return screen

    @classmethod
    def from_screen(cls, screen: Screen, name: str = "untitled") -> "Page":
        """The rows 1-24 of an emulated screen, as a page."""
        return cls(name=name, grid=[list(screen.grid[r]) for r in range(FIRST_ROW, LAST_ROW + 1)])

    def same_cells(self, other: "Page") -> bool:
        return self.grid == other.grid


def mosaic_char(bits6: int) -> str:
    """The cell character for a mosaic with the given 6 block bits (see ``charsets``)."""
    return chr(mosaic_code(bits6))
