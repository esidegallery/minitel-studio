"""The ``Cell``: one character position on the screen.

The emulator's ``Screen`` and the Phase 4 page model share this one type (ARCHITECTURE.md §3),
so a page preview is exactly ``emulate(compile(page))``. It is frozen and slotted, so cells are
hashable, cheap to compare and safe to share (every blank cell can be the same object).
"""

from dataclasses import dataclass

from minitel_studio.videotex.codes import DEFAULT_BG, DEFAULT_FG, Size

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


def covered_offsets(size: Size) -> list[tuple[int, int, Size]]:
    """Cells a double-size anchor covers: (row offset, col offset, direction back to anchor)."""
    out: list[tuple[int, int, Size]] = []
    if size & Size.DOUBLE_HEIGHT:
        out.append((-1, 0, Size.DOUBLE_HEIGHT))
    if size & Size.DOUBLE_WIDTH:
        out.append((0, 1, Size.DOUBLE_WIDTH))
    if size == Size.DOUBLE:
        out.append((-1, 1, Size.DOUBLE))
    return out


def anchor_offset(direction: Size) -> tuple[int, int]:
    """For a covered cell whose ``size`` is ``direction``: (row, col) offset to its anchor."""
    return (1 if direction & Size.DOUBLE_HEIGHT else 0, -1 if direction & Size.DOUBLE_WIDTH else 0)
