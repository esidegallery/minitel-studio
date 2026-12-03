"""The emulated screen: 25 rows x 40 columns of ``Cell``, plus cursor and attribute state."""

from dataclasses import dataclass, field

from minitel_studio.emulator.cell import BLANK, Cell
from minitel_studio.videotex.codes import (
    COLS,
    DEFAULT_BG,
    DEFAULT_FG,
    FIRST_COL,
    FIRST_ROW,
    LAST_COL,
    LAST_ROW,
    ROWS,
    STATUS_ROW,
    Size,
)


@dataclass
class CharAttributes:
    """Per-character attributes: they apply to the next character written (PROTOCOL.md §10)."""

    fg: int = int(DEFAULT_FG)
    blink: bool = False
    inverse: bool = False  # text only
    size: Size = Size.NORMAL  # text only
    separated: bool = False  # mosaics only (ESC 5A in G1)


@dataclass
class ZoneAttributes:
    """Serial ("zone") attributes of text: background, conceal and lining (PROTOCOL.md §10)."""

    bg: int = int(DEFAULT_BG)
    conceal: bool = False
    lining: bool = False


@dataclass
class Screen:
    """Rows 0-24 (row 0 is the status row) by columns 1-40. Index with ``screen[row, col]``.

    Attribute state, which the interpreter maintains:

    - ``attrs``: per-character attributes;
    - ``pending``: zone attributes set by ESC but not yet validated by a delimiter;
    - ``active``: zone attributes in force, applied to each text character written.
    """

    grid: list[list[Cell]] = field(default_factory=lambda: [[BLANK] * COLS for _ in range(ROWS)])
    row: int = FIRST_ROW
    col: int = FIRST_COL
    cursor_visible: bool = False
    g1: bool = False  # current character set: False = G0 text, True = G1 mosaic
    attrs: CharAttributes = field(default_factory=CharAttributes)
    pending: ZoneAttributes = field(default_factory=ZoneAttributes)
    active: ZoneAttributes = field(default_factory=ZoneAttributes)
    reveal: bool = False  # full-screen unmask (ESC 23 20 5F) shows concealed cells
    beeps: int = 0  # BEL count, for tests and logs

    def __getitem__(self, pos: tuple[int, int]) -> Cell:
        row, col = pos
        self._check(row, col)
        return self.grid[row][col - FIRST_COL]

    def __setitem__(self, pos: tuple[int, int], cell: Cell) -> None:
        row, col = pos
        self._check(row, col)
        self.grid[row][col - FIRST_COL] = cell

    @staticmethod
    def _check(row: int, col: int) -> None:
        if not (STATUS_ROW <= row <= LAST_ROW and FIRST_COL <= col <= LAST_COL):
            raise IndexError(f"no cell at row {row}, column {col}")

    @staticmethod
    def in_bounds(row: int, col: int) -> bool:
        return STATUS_ROW <= row <= LAST_ROW and FIRST_COL <= col <= LAST_COL

    def row_cells(self, row: int) -> list[Cell]:
        """The 40 cells of ``row``, column 1 first."""
        return list(self.grid[row])

    def reset_attributes(self) -> None:
        """Back to defaults: white on black, G0, normal size, no flags (PROTOCOL.md §8 [C/D])."""
        self.attrs = CharAttributes()
        self.pending = ZoneAttributes()
        self.active = ZoneAttributes()
        self.g1 = False

    def clear_rows(self, first: int = FIRST_ROW, last: int = LAST_ROW) -> None:
        for row in range(first, last + 1):
            self.grid[row] = [BLANK] * COLS
