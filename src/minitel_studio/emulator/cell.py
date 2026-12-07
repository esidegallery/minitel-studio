"""The ``Cell``: one character position on the screen.

The emulator's ``Screen`` and the Phase 4 page model share this one type (ARCHITECTURE.md §3),
so a page preview is exactly ``emulate(compile(page))``. It is frozen and slotted, so cells are
hashable, cheap to compare and safe to share (every blank cell can be the same object).
"""

from dataclasses import dataclass
from typing import Protocol

from minitel_studio.videotex.codes import DEFAULT_BG, DEFAULT_FG, FIRST_ROW, LAST_COL, Size

MODE_TEXT = "t"  # a G0 (or G2) character
MODE_MOSAIC = "m"  # a G1 mosaic
MODE_COVERED = "_"  # part of a neighbouring double-size character


@dataclass(frozen=True, slots=True)
class Cell:
    """One screen position.

    - ``ch``: for text, the Unicode character (``"é"``, ``"£"``); for a mosaic, ``chr`` of its
      G1 byte (0x20-0x3F or 0x60-0x7F); for a covered cell, ``""``.
    - ``mode``: ``"t"`` text, ``"m"`` mosaic, ``"_"`` covered by a double-size character.
    - ``fg``, ``bg``: colour codes 0-7.
    - ``underline``: underline for text; *separated* blocks for a mosaic (PROTOCOL.md §10).
    - ``size``: for text, the character's size; a size other than NORMAL makes the cell the
      *anchor* of a big character, which extends up (double height) and right (double width).
      For a covered cell, ``size`` says where its anchor is: DOUBLE_HEIGHT = the row below,
      DOUBLE_WIDTH = the column to the left, DOUBLE = below and to the left.
    """

    ch: str = " "
    mode: str = MODE_TEXT
    fg: int = int(DEFAULT_FG)
    bg: int = int(DEFAULT_BG)
    blink: bool = False
    inverse: bool = False
    underline: bool = False
    conceal: bool = False
    size: Size = Size.NORMAL

    @property
    def is_anchor(self) -> bool:
        """True for a text cell that draws a double-size character."""
        return self.mode == MODE_TEXT and self.size != Size.NORMAL

    @property
    def is_covered(self) -> bool:
        return self.mode == MODE_COVERED


BLANK = Cell()


def _covered(size: Size) -> tuple[tuple[int, int, Size], ...]:
    out: list[tuple[int, int, Size]] = []
    if size & Size.DOUBLE_HEIGHT:
        out.append((-1, 0, Size.DOUBLE_HEIGHT))
    if size & Size.DOUBLE_WIDTH:
        out.append((0, 1, Size.DOUBLE_WIDTH))
    if size == Size.DOUBLE:
        out.append((-1, 1, Size.DOUBLE))
    return tuple(out)


# Looked up rather than computed: IntFlag arithmetic is slow, and these run for every cell.
_ALL_SIZES = [Size(v) for v in range(Size.DOUBLE + 1)]  # iterating Size skips 0 and 3
_COVERED = {size: _covered(size) for size in _ALL_SIZES}
_ANCHOR = {
    size: (1 if size & Size.DOUBLE_HEIGHT else 0, -1 if size & Size.DOUBLE_WIDTH else 0)
    for size in _ALL_SIZES
}


def covered_offsets(size: Size) -> tuple[tuple[int, int, Size], ...]:
    """Cells a double-size anchor covers: (row offset, col offset, direction back to anchor)."""
    return _COVERED[size]


def anchor_offset(direction: Size) -> tuple[int, int]:
    """For a covered cell whose ``size`` is ``direction``: (row, col) offset to its anchor."""
    return _ANCHOR[direction]


class Grid(Protocol):
    """Anything indexed by ``[row, col]`` that holds cells: the emulator ``Screen`` or a ``Page``."""

    def __getitem__(self, pos: tuple[int, int]) -> Cell: ...
    def __setitem__(self, pos: tuple[int, int], cell: Cell) -> None: ...
    def in_bounds(self, row: int, col: int) -> bool: ...


def fit_size(size: Size, row: int, col: int) -> Size:
    """The size a character written at (row, col) actually gets.

    Double height is ignored on rows 0 and 1 (PROTOCOL.md §16 [S]); double size keeps its width
    there, and double width at column 40 has no room, so it is drawn at normal width
    (PROTOCOL.md §16 notes [D]).
    """
    if size is Size.NORMAL or (row > FIRST_ROW and col < LAST_COL):
        return size  # the common case, without IntFlag arithmetic
    if size & Size.DOUBLE_HEIGHT and row <= FIRST_ROW:
        size &= ~Size.DOUBLE_HEIGHT
    if size & Size.DOUBLE_WIDTH and col == LAST_COL:
        size &= ~Size.DOUBLE_WIDTH
    return Size(size)


def place(grid: Grid, cell: Cell, row: int, col: int) -> None:
    """Put ``cell`` at (row, col); if it is a double-size anchor, also mark the cells it covers.

    ``cell.size`` must already fit (see :func:`fit_size`). Writing over part of an existing big
    character follows PROTOCOL.md §16 note [D]:

    - writing over an *anchor* removes the whole big character (its covered cells become
      spaces in its colours);
    - writing over a *covered* cell turns just that cell into an ordinary cell; the anchor
      stays and its glyph is drawn clipped to the cells it still covers.
    """
    offsets = _COVERED[cell.size] if cell.mode == MODE_TEXT else ()
    _release_anchor(grid, row, col)
    for dr, dc, _ in offsets:
        _release_anchor(grid, row + dr, col + dc)
    grid[row, col] = cell
    for dr, dc, direction in offsets:
        grid[row + dr, col + dc] = Cell("", MODE_COVERED, cell.fg, cell.bg, size=direction)


def _release_anchor(grid: Grid, row: int, col: int) -> None:
    """If (row, col) is a double-size anchor, remove its big character."""
    old = grid[row, col]
    if not old.is_anchor:
        return
    for dr, dc, direction in _COVERED[old.size]:
        r, c = row + dr, col + dc
        if grid.in_bounds(r, c):
            covered = grid[r, c]
            if covered.mode == MODE_COVERED and covered.size == direction:
                grid[r, c] = Cell(" ", MODE_TEXT, old.fg, old.bg)
