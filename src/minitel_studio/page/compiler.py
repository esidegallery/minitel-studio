"""Compile a ``Page`` into Videotex bytes. Correctness first, size second.

The output is:

1. FF (if the page clears the screen) and Coff;
2. the cells, in rows top to bottom and left to right: blank runs are skipped, and every run of
   content starts with a US, after which every attribute it needs is sent again (US resets them
   all, PROTOCOL.md §8 [C/D]). Runs of 4 or more identical cells use REP;
3. Con at the end if the page wants the cursor.

Attributes are only sent when the terminal's state differs from what the next cell needs. To know
that state exactly, the compiler feeds everything it emits through a shadow ``Interpreter``, so the
compiler and the emulator can never disagree about what the bytes mean.

**Write order.** Each cell that is not covered is one *write*. A double-size character's write
also covers the cells above and/or to its right. If a write covers a cell whose final content
comes from another write, it must happen first. Examples: a cell written over the top half of a
tall character (a clipped glyph), or one big character overlapping another. Cover only reaches up
and right, and a page is the result of some sequence of writes, so these constraints never form a
cycle. A text cell that takes its zone from a delimiter also waits for that delimiter. The
cells are written in a topological order close to reading order: the writer stays
in its current row while any cell there is ready, otherwise takes the first ready cell from the
top. Plain pages come out row by row, and a clipped cell waits until after the character it
clips. No write ever disturbs a finished cell, and staying in a row keeps each zone together.

**Zones.** A text cell that is not a space takes the background, conceal and underline of the zone
started by the nearest delimiter on its left (PROTOCOL.md §10). A page is only valid where that
delimiter really has the cell's zone; otherwise the cell gets a warning. For a valid cell, if
the terminal does not have the zone when the cell's turn comes (after a US, or after a double-width character in column 39
wrapped the cursor), a space with that zone is written in the cell's place first, then BS, then
the cell: the space starts the zone and the cell overwrites it. The final screen still has the
real delimiter on the cell's left, so it looks the same whether the Minitel applies zones when
writing (our model) or when drawing (PROTOCOL.md §10 note [D]). In column 40 that space would
wrap the cursor, so there the delimiter itself is written again, if that disturbs nothing.

Anything that still differs from the page at the end becomes a warning with its row and column,
and the nearest result Videotex allows is kept. Typically that is a background change in text with
no space before it.
"""

import heapq
from dataclasses import dataclass, field

from minitel_studio.emulator.cell import (
    BLANK,
    MODE_COVERED,
    MODE_MOSAIC,
    MODE_TEXT,
    Cell,
    anchor_offset,
    covered_offsets,
)
from minitel_studio.emulator.interpreter import ERROR_GLYPH, Interpreter
from minitel_studio.emulator.screen import Screen
from minitel_studio.page.model import Page
from minitel_studio.videotex.charsets import encode_char
from minitel_studio.videotex.codes import (
    ATTR_FROM_SIZE,
    C0,
    FIRST_COL,
    FIRST_ROW,
    LAST_COL,
    LAST_ROW,
    REP_MAX,
    REP_OFFSET,
    SPACE,
    US_OFFSET,
    Attr,
    Size,
)
from minitel_studio.videotex.profiles import DEFAULT_PROFILE, DeviceProfile

BYTES_PER_SECOND_1200 = 120  # 1200 baud, 10 bits per character with 7E1 (PROTOCOL.md §3)
MIN_REP_RUN = 4  # a run of this many identical cells or more is sent as one cell plus REP
DEFAULT_ZONE = (0, False, False)  # (bg, conceal, lining) after US, RS or FF

Pos = tuple[int, int]
_WIDE = (Size.DOUBLE_WIDTH, Size.DOUBLE)


@dataclass(frozen=True)
class CompileWarning:
    row: int
    col: int
    message: str

    def __str__(self) -> str:
        return f"row {self.row}, column {self.col}: {self.message}"


@dataclass
class CompileResult:
    data: bytes
    warnings: list[CompileWarning] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def seconds_at_1200(self) -> float:
        return self.size / BYTES_PER_SECOND_1200


def compile_page(page: Page, profile: DeviceProfile = DEFAULT_PROFILE) -> CompileResult:
    """Compile ``page``. The warnings compare the page with what ``profile``'s Minitel shows."""
    return _Compiler(page, profile).run()


def _is_delimiter(cell: Cell) -> bool:
    """A space or a mosaic: writing it makes the pending zone attributes active (§10)."""
    return cell.mode == MODE_MOSAIC or cell.ch == " "


def _zone(cell: Cell) -> tuple[int, bool, bool]:
    return (cell.bg, cell.conceal, cell.underline)


def _delimiter_zone(cell: Cell) -> tuple[int, bool, bool]:
    """The zone a delimiter starts. After a mosaic, lining is off (SO/SI clear it, §10)."""
    return (cell.bg, cell.conceal, False if cell.mode == MODE_MOSAIC else cell.underline)


def _zone_source(page: Page, row: int, col: int) -> int | None:
    """For a non-space text cell with a non-default zone: the column of the delimiter on its
    left that gives it that zone, or None if there is none (the page is not valid there)."""
    cell = page[row, col]
    if _is_delimiter(cell) or _zone(cell) == DEFAULT_ZONE:
        return None
    left = _delimiter_left(page, row, col)
    if left is None or _delimiter_zone(page[row, left]) != _zone(cell):
        return None
    return left


def _only_zone_differs(want: Cell, got: Cell) -> bool:
    """True for a text cell that is right except for its zone (bg, conceal, underline)."""
    return (
        not _is_delimiter(want) and want.mode == got.mode and want.ch == got.ch
        and _zone(want) != _zone(got)
    )


def _delimiter_left(page: Page, row: int, col: int) -> int | None:
    """The column of the nearest delimiter left of (row, col), skipping covered cells."""
    for c in range(col - 1, FIRST_COL - 1, -1):
        cell = page[row, c]
        if cell.mode != MODE_COVERED and _is_delimiter(cell):
            return c
    return None


def write_order(page: Page, zone_sources: dict[Pos, int] | None = None) -> list[Pos]:
    """Every non-covered cell, in the order described in the module docstring. Fills
    ``zone_sources`` (if given) with each valid cell that needs a zone and its delimiter's column."""
    if zone_sources is None:
        zone_sources = {}
    writers = [
        (row, col)
        for row in range(FIRST_ROW, LAST_ROW + 1)
        for col in range(FIRST_COL, LAST_COL + 1)
        if page[row, col].mode != MODE_COVERED
    ]
    # Units: a delimiter with the text cells that take its zone, written together; every other
    # cell on its own. A unit is named by its first (leftmost) cell.
    unit_of = {w: w for w in writers}
    zone_links = []
    for w in writers:
        left = _zone_source(page, *w)
        if left is not None:
            zone_sources[w] = left
            unit_of[w] = unit_of[w[0], left]
            zone_links.append(((w[0], left), w))
    links = _cover_links(page, writers)
    order = _schedule(writers, unit_of, links)
    if order is None:
        # Grouping can create a cycle between units (one needs an outside cell first, which
        # needs another of its cells first). Cells alone never form one: order them singly.
        order = _schedule(writers, {w: w for w in writers}, links + zone_links)
    if order is None:  # impossible for a page made by writes; keep every cell
        order = writers
    return order


def _cover_links(page: Page, writers: list[Pos]) -> list[tuple[Pos, Pos]]:
    """(first, then): a big character that covers a cell whose final content is someone else's."""
    def writer(pos: Pos) -> Pos:
        cell = page[pos]
        if cell.mode != MODE_COVERED:
            return pos
        dr, dc = anchor_offset(cell.size)
        return (pos[0] + dr, pos[1] + dc)

    links = []
    for w in writers:
        cell = page[w]
        if cell.is_anchor:
            for dr, dc, _ in covered_offsets(cell.size):
                owner = writer((w[0] + dr, w[1] + dc))
                if owner != w:
                    links.append((w, owner))
    return links


def _schedule(writers: list[Pos], unit_of: dict[Pos, Pos],
              links: list[tuple[Pos, Pos]]) -> list[Pos] | None:
    """Order the units topologically, staying in the current row while it has a ready unit,
    otherwise taking the first ready one from the top; members go left to right. None if the
    links form a cycle between units."""
    members: dict[Pos, list[Pos]] = {}
    for w in writers:  # reading order, so members come out left to right
        members.setdefault(unit_of[w], []).append(w)
    after: dict[Pos, set[Pos]] = {u: set() for u in members}
    waiting = dict.fromkeys(members, 0)
    for a, b in links:
        first, then = unit_of[a], unit_of[b]
        # Inside a unit, links point rightwards, which column order already respects.
        if first != then and then not in after[first]:
            after[first].add(then)
            waiting[then] += 1
    ready: dict[int, list[int]] = {row: [] for row in range(FIRST_ROW, LAST_ROW + 1)}
    for row, col in members:
        if waiting[row, col] == 0:
            ready[row].append(col)  # units are in reading order, so each list is a heap
    order: list[Pos] = []
    row = FIRST_ROW
    while True:
        if not ready[row]:
            row = next((r for r in ready if ready[r]), 0)
            if not row:
                break
        unit = (row, heapq.heappop(ready[row]))
        order += members[unit]
        for nxt in after[unit]:
            waiting[nxt] -= 1
            if waiting[nxt] == 0:
                heapq.heappush(ready[nxt[0]], nxt[1])
    return order if len(order) == len(writers) else None


class _Compiler:
    def __init__(self, page: Page, profile: DeviceProfile = DEFAULT_PROFILE) -> None:
        self.page = page
        self.out = bytearray()
        self.term = Interpreter(profile=profile)
        self.need_us = True  # the next write must start with a US
        self.zone_sources: dict[Pos, int] = {}  # valid cells that need a zone -> its delimiter

    @property
    def s(self) -> Screen:
        return self.term.screen

    def emit(self, data: bytes | bytearray | list[int]) -> None:
        data = bytes(data)
        self.out += data
        self.term.feed(data)

    # --- top level ---------------------------------------------------------------------------

    def run(self) -> CompileResult:
        if self.page.clear:
            self.emit([C0.FF])
        self.emit([C0.COFF])
        order = write_order(self.page, self.zone_sources)
        i = 0
        while i < len(order):
            pos = order[i]
            cell = self.page[pos]
            if cell == BLANK and self.s[pos] == BLANK:
                self.need_us = True  # skip blank runs; the next content starts with a US
                i += 1
                continue
            run = self.run_length(order, i)
            self.write(pos, cell)
            if run >= MIN_REP_RUN:
                self.rep(run - 1)
            i += run if run >= MIN_REP_RUN else 1
        if self.page.cursor:
            self.emit([C0.CON])
        return CompileResult(bytes(self.out), self.warnings())

    def run_length(self, order: list[Pos], i: int) -> int:
        """How many writes from ``order[i]`` are the same cell in consecutive columns."""
        row, col = order[i]
        cell = self.page[row, col]
        if cell.size in _WIDE:
            return 1
        n = 1
        while (i + n < len(order) and order[i + n] == (row, col + n)
               and self.page[row, col + n] == cell):
            n += 1
        return n

    def rep(self, count: int) -> None:
        while count > 0:
            n = min(count, REP_MAX)
            self.emit([C0.REP, REP_OFFSET + n])
            count -= n

    def diffs(self) -> list[Pos]:
        screen = self.s.grid
        return [
            (row, col)
            for row, cells in enumerate(self.page.grid, start=FIRST_ROW)
            if cells != screen[row]
            for col, cell in enumerate(cells, start=FIRST_COL)
            if cell != screen[row][col - FIRST_COL]
        ]

    def warnings(self) -> list[CompileWarning]:
        out = []
        for row, col in self.diffs():
            want, got = self.page[row, col], self.s[row, col]
            profile = self.term.profile
            if want.mode == MODE_TEXT and not profile.supports(want.ch):
                # PROTOCOL.md §12 [V]: e.g. § and ß on Tim's Minitel 1.
                message = (f"{want.ch} is not on this Minitel ({profile.name}): it shows as "
                           f"{profile.shown_as}")
            elif _only_zone_differs(want, got):
                message = (f"a background, conceal or underline change in text needs a space (or "
                           f"mosaic) just before it with the same attributes (PROTOCOL.md §10); "
                           f"it will show with background {got.bg}")
            else:
                message = "this cell cannot be reproduced exactly"
            out.append(CompileWarning(row, col, message))
        return out

    # --- one cell ----------------------------------------------------------------------------

    def write(self, pos: Pos, cell: Cell) -> None:
        row, col = pos
        if self.needs_delimiter_first(row, col, cell):
            self.need_us = True
            if col < LAST_COL:
                # A space in the cell's place starts the zone; the cell then overwrites it.
                self.write_one(row, col, Cell(" ", fg=cell.fg, bg=cell.bg,
                                              underline=cell.underline, conceal=cell.conceal))
            else:
                left = self.delimiter_left(row, col)
                if left is not None:
                    self.write_one(row, left, self.page[row, left])
        self.write_one(row, col, cell)

    def needs_delimiter_first(self, row: int, col: int, cell: Cell) -> bool:
        """True if ``cell`` is valid but needs a zone the terminal will not have when it gets
        there. (A delimiter sets its own zone, and a US gives the default one.)"""
        if (row, col) not in self.zone_sources:
            return False
        s = self.s
        active = (s.active.bg, s.active.conceal, s.active.lining)
        return self.need_us or s.row != row or active != _zone(cell)

    def delimiter_left(self, row: int, col: int) -> int | None:
        """The nearest delimiter left of (row, col), if writing it again changes nothing else:
        an ordinary cell, or a big character that still owns every cell it covers."""
        c = _delimiter_left(self.page, row, col)
        if c is None or self.s[row, c] != self.page[row, c]:
            return None
        cell = self.page[row, c]
        for dr, dc, direction in covered_offsets(cell.size) if cell.is_anchor else []:
            if self.s[row + dr, c + dc] != Cell("", MODE_COVERED, cell.fg, cell.bg, size=direction):
                return None
        return c

    def write_one(self, row: int, col: int, cell: Cell) -> None:
        self.move_to(row, col, cell)
        self.prepare(cell)
        self.emit(self.char_bytes(cell))

    def move_to(self, row: int, col: int, cell: Cell) -> None:
        s = self.s
        needs_zone = not _is_delimiter(cell)
        zone_active = (s.active.bg, s.active.conceal, s.active.lining)
        # A US resets the zone to the default. That is the only way back to it without a
        # delimiter, so it is also used when a text cell needs the default zone.
        reset_zone = needs_zone and zone_active != _zone(cell) and _zone(cell) == DEFAULT_ZONE
        if self.need_us or s.row != row or reset_zone:
            self.emit([C0.US, US_OFFSET + row, US_OFFSET + col])
        elif col > s.col:
            self.emit([C0.HT] * (col - s.col))  # moving right keeps the zone
        elif col < s.col:
            self.emit([C0.BS] * (s.col - col))  # back over the right half of a big character
        self.need_us = False

    def prepare(self, cell: Cell) -> None:
        """Send the attributes ``cell`` needs that the terminal does not have yet."""
        mosaic = cell.mode == MODE_MOSAIC
        if self.s.g1 != mosaic:
            self.emit([C0.SO if mosaic else C0.SI])  # also clears lining/separated (§10)
        a = self.s.attrs
        esc = []
        if a.fg != cell.fg:
            esc.append(Attr.FG_BASE + cell.fg)
        if a.blink != cell.blink:
            esc.append(Attr.BLINK_ON if cell.blink else Attr.BLINK_OFF)
        if mosaic:
            if a.separated != cell.underline:  # in G1, lining means separated (§10)
                esc.append(Attr.LINING_ON if cell.underline else Attr.LINING_OFF)
        else:
            if a.inverse != cell.inverse:
                esc.append(Attr.INVERSE if cell.inverse else Attr.NORMAL_POLARITY)
            if a.size != cell.size:
                esc.append(ATTR_FROM_SIZE[cell.size])
        if _is_delimiter(cell):
            # Serial attributes are latched now and take effect at this cell (§10).
            p = self.s.pending
            if p.bg != cell.bg:
                esc.append(Attr.BG_BASE + cell.bg)
            if p.conceal != cell.conceal:
                esc.append(Attr.CONCEAL if cell.conceal else Attr.REVEAL)
            if not mosaic and p.lining != cell.underline:
                esc.append(Attr.LINING_ON if cell.underline else Attr.LINING_OFF)
        for code in esc:
            self.emit([C0.ESC, code])

    @staticmethod
    def char_bytes(cell: Cell) -> bytes:
        if cell.mode == MODE_MOSAIC:
            return bytes([ord(cell.ch)])
        if cell.ch == ERROR_GLYPH:
            return bytes([C0.SUB])
        if cell.ch == " ":
            return bytes([SPACE])
        return encode_char(cell.ch)
