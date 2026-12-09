"""The Videotex interpreter: feeds bytes into a ``Screen`` the way a Minitel 1 would.

Everything follows docs/PROTOCOL.md. Behaviour tagged [C] or [D] there is marked in comments
with its section, so it can be found and changed if the real Minitel disagrees.

Unknown or malformed sequences are consumed, logged and recorded in ``warnings``; they never
raise. A control byte that arrives where a sequence expects a parameter aborts the sequence and
is then executed normally.
"""

import logging

from minitel_studio.emulator.cell import (
    MODE_COVERED,
    MODE_MOSAIC,
    MODE_TEXT,
    Cell,
    anchor_offset,
    fit_size,
    place,
)
from minitel_studio.emulator.screen import Screen, ZoneAttributes
from minitel_studio.videotex.charsets import (
    compose_accent,
    g0_char,
    g2_symbol,
    is_g1_letter,
    is_mosaic_code,
)
from minitel_studio.videotex.codes import (
    C0,
    COLOUR_COUNT,
    CSI_FINAL_FIRST,
    CSI_FINAL_LAST,
    DEL,
    ESC_CSI,
    FIRST_COL,
    FIRST_ROW,
    LAST_COL,
    LAST_ROW,
    PRINTABLE_FIRST,
    PRINTABLE_LAST,
    PRO_ARG_COUNT,
    REP_COUNT_MASK,
    REP_OFFSET,
    SCREEN_MASK,
    SCREEN_MASK_INTRO,
    SCREEN_MASK_SPACE,
    SCREEN_UNMASK,
    SIZE_FROM_ATTR,
    SPACE,
    STATUS_ROW,
    US_DIGIT_FIRST,
    US_DIGIT_LAST,
    US_OFFSET,
    Accent,
    Attr,
    Pro,
    Size,
)
from minitel_studio.videotex.profiles import DEFAULT_PROFILE, DeviceProfile

log = logging.getLogger(__name__)

ERROR_GLYPH = "�"  # what SUB (0x1A) displays: the Minitel's error symbol (PROTOCOL.md §3, §7)
_WIDE = (Size.DOUBLE_WIDTH, Size.DOUBLE)  # sizes that take two columns
CSI_MAX = 16  # give up on an ESC [ sequence that has no final byte after this many bytes


class Interpreter:
    """``Interpreter().feed(data)`` updates ``.screen``. Feed may be called with any chunking."""

    def __init__(
        self, screen: Screen | None = None, profile: DeviceProfile = DEFAULT_PROFILE
    ) -> None:
        self.screen = screen if screen is not None else Screen()
        self.profile = profile  # what this model cannot show (PROTOCOL.md §12 [V])
        self.warnings: list[str] = []
        self._seq = bytearray()  # an incomplete multi-byte sequence
        self._last: tuple[str, str] | None = None  # (mode, ch) of the last character, for REP
        self._saved: tuple[int, int] | None = None  # position to return to from row 0

    # --- input -------------------------------------------------------------------------------

    def feed(self, data: bytes) -> Screen:
        for b in data:
            if self._seq:
                self._seq.append(b)
                self._continue()
            else:
                self._byte(b)
        return self.screen

    def _warn(self, message: str) -> None:
        log.debug(message)
        self.warnings.append(message)

    def _continue(self) -> None:
        """Try to complete the pending sequence. Re-reads bytes that a sequence rejected."""
        used = self._sequence(bytes(self._seq))
        if used is None:  # still incomplete
            return
        rest = bytes(self._seq[used:])
        self._seq.clear()
        self.feed(rest)  # bytes the sequence did not take are read again from scratch

    def _byte(self, b: int) -> None:
        """A byte outside any sequence."""
        s = self.screen
        if b in (C0.ESC, C0.US, C0.REP, C0.SS2, C0.SEP):
            self._seq.append(b)
        elif PRINTABLE_FIRST <= b <= PRINTABLE_LAST or b == DEL:
            self._printable(b)
        elif b == C0.NUL:
            pass
        elif b == C0.BEL:
            s.beeps += 1
        elif b == C0.BS:
            self._cursor_left()
        elif b == C0.HT:
            self._cursor_right()
        elif b == C0.LF:
            self._cursor_down()
        elif b == C0.VT:
            self._cursor_up()
        elif b == C0.CR:
            s.col = FIRST_COL
        elif b == C0.FF:
            s.clear_rows()
            self._leave_row0()
            self._goto(FIRST_ROW, FIRST_COL)
            s.reset_attributes()
        elif b == C0.RS:
            self._leave_row0()
            self._goto(FIRST_ROW, FIRST_COL)
            s.reset_attributes()
        elif b == C0.SO or b == C0.SI:
            s.g1 = b == C0.SO
            # PROTOCOL.md §10 [C/D]: lining (G0) and separated (G1) are both cleared on any SO/SI.
            s.attrs.separated = False
            s.pending.lining = False
            s.active.lining = False
        elif b == C0.CON:
            s.cursor_visible = True
        elif b == C0.COFF:
            s.cursor_visible = False
        elif b == C0.CAN:
            self._cancel()
        elif b == C0.SUB:
            self._put_text(ERROR_GLYPH, delimiter=False)
        else:
            self._warn(f"ignored byte 0x{b:02X}")

    # --- multi-byte sequences ---------------------------------------------------------------

    def _sequence(self, seq: bytes) -> int | None:
        """Handle a complete sequence and return how many bytes it used, or None if incomplete.

        If a control byte interrupts a sequence, returns the length before it; the caller then
        re-reads the control byte.
        """
        intro = seq[0]
        for i, b in enumerate(seq[1:], start=1):
            # A C0 control byte (below 0x20) is never a parameter: it aborts the sequence.
            if b < SPACE:
                self._warn(f"sequence {seq[:i].hex(' ')} interrupted by control 0x{b:02X}")
                return i
        if intro == C0.ESC:
            return self._esc(seq)
        if intro == C0.US:
            return self._us(seq)
        if intro == C0.REP:
            return self._rep(seq)
        if intro == C0.SS2:
            return self._ss2(seq)
        if intro == C0.SEP:
            if len(seq) < 2:
                return None
            self._warn(f"SEP sequence {seq[:2].hex(' ')} sent to the terminal; ignored")
            return 2
        raise AssertionError(f"not a sequence introducer: 0x{intro:02X}")

    def _esc(self, seq: bytes) -> int | None:
        if len(seq) < 2:
            return None
        code = seq[1]
        s = self.screen
        if Attr.FG_BASE <= code < Attr.FG_BASE + COLOUR_COUNT:
            s.attrs.fg = code - Attr.FG_BASE
        elif Attr.BG_BASE <= code < Attr.BG_BASE + COLOUR_COUNT:
            s.pending.bg = code - Attr.BG_BASE  # serial: waits for a delimiter (§10)
        elif code == Attr.BLINK_ON or code == Attr.BLINK_OFF:
            s.attrs.blink = code == Attr.BLINK_ON
        elif code in SIZE_FROM_ATTR:
            s.attrs.size = SIZE_FROM_ATTR[Attr(code)]
        elif code == Attr.CONCEAL or code == Attr.REVEAL:
            s.pending.conceal = code == Attr.CONCEAL
        elif code == Attr.LINING_ON or code == Attr.LINING_OFF:
            on = code == Attr.LINING_ON
            if s.g1:
                s.attrs.separated = on  # in G1, lining means separated mosaics (§10)
            else:
                s.pending.lining = on
        elif code == Attr.INVERSE or code == Attr.NORMAL_POLARITY:
            s.attrs.inverse = code == Attr.INVERSE
        elif code == SCREEN_MASK_INTRO:  # ESC 23 20 58 / 5F: full-screen mask (§9 [S])
            if len(seq) < 4:
                return None
            if seq[2] == SCREEN_MASK_SPACE and seq[3] in (SCREEN_MASK, SCREEN_UNMASK):
                s.reveal = seq[3] == SCREEN_UNMASK
            else:
                self._warn(f"unknown ESC 23 sequence {seq[:4].hex(' ')}; ignored")
            return 4
        elif code in Pro:  # PRO1/2/3 (§14): consumed, not acted on
            need = 2 + PRO_ARG_COUNT[Pro(code)]
            if len(seq) < need:
                return None
            self._warn(f"protocol sequence {seq[:need].hex(' ')} ignored")
            return need
        elif code == ESC_CSI:  # ESC [ ...: Minitel 1B ANSI-style sequence (PROTOCOL.md §9 note)
            if len(seq) >= 3 and CSI_FINAL_FIRST <= seq[-1] <= CSI_FINAL_LAST:
                self._warn(f"CSI sequence {seq.hex(' ')} ignored")
                return len(seq)
            if len(seq) > CSI_MAX:
                self._warn(f"unterminated CSI sequence {seq.hex(' ')} dropped")
                return len(seq)
            return None
        else:
            self._warn(f"unknown ESC sequence {seq[:2].hex(' ')} ignored")
        return 2

    def _us(self, seq: bytes) -> int | None:
        if len(seq) < 3:
            return None
        r, c = seq[1], seq[2]
        row, col = r - US_OFFSET, c - US_OFFSET
        if STATUS_ROW <= row <= LAST_ROW and FIRST_COL <= col <= LAST_COL:
            self._address(row, col)
        elif US_DIGIT_FIRST <= r <= US_DIGIT_LAST and US_DIGIT_FIRST <= c <= US_DIGIT_LAST:
            # PROTOCOL.md §8 note [C]: the "US 3X 3Y" form is read as row XY, column 1.
            row = (r - US_DIGIT_FIRST) * 10 + (c - US_DIGIT_FIRST)
            if FIRST_ROW <= row <= LAST_ROW:
                self._warn(f"US digit form {seq.hex(' ')} read as row {row}, column 1")
                self._address(row, FIRST_COL)
            else:
                self._warn(f"US digit form {seq.hex(' ')} out of range; ignored")
        else:
            self._warn(f"US with out-of-range position {seq.hex(' ')} ignored")
        return 3

    def _address(self, row: int, col: int) -> None:
        s = self.screen
        if row == STATUS_ROW and s.row != STATUS_ROW:
            self._saved = (s.row, s.col)
        elif row != STATUS_ROW:
            self._saved = None
        s.row, s.col = row, col
        # PROTOCOL.md §8 [C/D]: attributes return to defaults after US (and RS, FF).
        s.reset_attributes()

    def _rep(self, seq: bytes) -> int | None:
        if len(seq) < 2:
            return None
        if seq[1] < REP_OFFSET:
            self._warn(f"REP with bad count byte {seq.hex(' ')} ignored")
            return 2
        count = seq[1] & REP_COUNT_MASK  # §11: low 6 bits
        if self._last is None:
            self._warn("REP with no previous character ignored")
            return 2
        mode, ch = self._last
        for _ in range(count):
            if mode == MODE_MOSAIC:
                self._put_mosaic(ch)
            else:
                self._put_text(ch, delimiter=ch == " ", g1_char=mode == "g1letter")
        return 2

    def _ss2(self, seq: bytes) -> int | None:
        if len(seq) < 2:
            return None
        if self.screen.g1:
            self._warn("SS2 in G1 mode ignored")
            return 1  # re-read the next byte as an ordinary G1 byte
        code = seq[1]
        symbol = g2_symbol(code)
        if symbol is not None:
            # §12 [V]: a model without the symbol (§ and ß on Tim's Minitel 1) shows "_".
            self._put_text(self.profile.shown(symbol), delimiter=False)
            return 2
        if code in Accent:
            if len(seq) < 3:
                return None
            letter = chr(seq[2])
            composed = compose_accent(code, letter)
            if composed is None:
                self._warn(f"no accented form for {seq.hex(' ')}; showing the letter alone")
                self._printable(seq[2])
            else:
                self._put_text(composed, delimiter=False)
            return 3
        self._warn(f"unknown G2 code {seq[:2].hex(' ')} ignored")
        return 2

    # --- characters ------------------------------------------------------------------------

    def _printable(self, b: int) -> None:
        s = self.screen
        if s.g1:
            if is_mosaic_code(b):  # includes 0x7F, the full block (§12)
                self._put_mosaic(chr(b))
            elif is_g1_letter(b):  # §12 [C/D]: G1 0x40-0x5F show the G0 capitals
                self._put_text(g0_char(b), delimiter=False, g1_char=True)
        elif b == DEL:
            # PROTOCOL.md §7 note [D]: in G0, DEL erases the cell under the cursor and does
            # not move the cursor.
            self._place(Cell(" ", MODE_TEXT, s.attrs.fg, s.active.bg), s.row, s.col)
        else:
            self._put_text(g0_char(b), delimiter=b == SPACE)  # 0x5E shows as ↑ (§12 [V])

    def _put_text(self, ch: str, delimiter: bool, g1_char: bool = False) -> None:
        """Write a text character at the cursor with the current attributes, then advance."""
        s = self.screen
        if delimiter or g1_char:
            # §10: a space (in G0) or any G1 character is a delimiter: the pending zone
            # attributes become the active ones, starting with this character. Cells already
            # on the screen are not recoloured (PROTOCOL.md §10 note [D]).
            s.active = ZoneAttributes(s.pending.bg, s.pending.conceal, s.pending.lining)
        # §16 [S] and notes [D]: no double height on rows 0-1, no double width at column 40.
        size = fit_size(s.attrs.size, s.row, s.col) if not g1_char else Size.NORMAL
        cell = Cell(
            ch=ch,
            mode=MODE_TEXT,
            fg=s.attrs.fg,
            bg=s.active.bg,
            blink=s.attrs.blink,
            inverse=s.attrs.inverse and not g1_char,
            underline=s.active.lining,
            conceal=s.active.conceal,
            size=size,
        )
        self._place(cell, s.row, s.col)
        self._last = ("g1letter" if g1_char else MODE_TEXT, ch)
        self._advance(2 if size in _WIDE else 1)

    def _put_mosaic(self, ch: str) -> None:
        """Write a G1 mosaic. Background applies at once: a mosaic is a delimiter (§10)."""
        s = self.screen
        s.active = ZoneAttributes(s.pending.bg, s.pending.conceal, s.pending.lining)
        cell = Cell(
            ch=ch,
            mode=MODE_MOSAIC,
            fg=s.attrs.fg,
            bg=s.active.bg,
            blink=s.attrs.blink,
            underline=s.attrs.separated,
            conceal=s.active.conceal,
        )
        self._place(cell, s.row, s.col)
        self._last = (MODE_MOSAIC, ch)
        self._advance(1)

    # --- placing cells, including double size (PROTOCOL.md §16 and its overwrite note [D]) -----

    def _place(self, cell: Cell, row: int, col: int) -> None:
        place(self.screen, cell, row, col)

    def anchor_of(self, row: int, col: int) -> tuple[int, int] | None:
        """For a covered cell, the position of its anchor (or None if it has none)."""
        cell = self.screen[row, col]
        if cell.mode != MODE_COVERED:
            return None
        dr, dc = anchor_offset(cell.size)
        return (row + dr, col + dc)

    def _cancel(self) -> None:
        """CAN: spaces from the cursor to the end of the row; the cursor does not move (§7).

        PROTOCOL.md §7 note [D]: the spaces take the current foreground and active background.
        """
        s = self.screen
        for col in range(s.col, LAST_COL + 1):
            self._place(Cell(" ", MODE_TEXT, s.attrs.fg, s.active.bg), s.row, col)

    # --- cursor movement ----------------------------------------------------------------------
    # Page mode: moving past row 24 goes to row 1, before row 1 to row 24; no scrolling
    # (PROTOCOL.md §7 note [C]). Row 0 is separate: the cursor gets there only with US and
    # leaves with LF (back to where it was), US, RS or FF (PROTOCOL.md §7 note [C]).

    def _goto(self, row: int, col: int) -> None:
        s = self.screen
        if row != s.row:
            # PROTOCOL.md §10 note [C]: zone attributes end at the end of a row. The latched
            # (pending) value is kept, so the next delimiter applies it again (§10 note [D]).
            s.active = ZoneAttributes()
        s.row, s.col = row, col

    def _leave_row0(self) -> None:
        self._saved = None

    def _advance(self, n: int) -> None:
        s = self.screen
        col = s.col + n
        if col <= LAST_COL:
            s.col = col
        elif s.row == STATUS_ROW:
            s.col = LAST_COL  # row 0 does not wrap (PROTOCOL.md §7 note [C])
        else:
            self._goto(s.row + 1 if s.row < LAST_ROW else FIRST_ROW, FIRST_COL)

    def _cursor_right(self) -> None:
        self._advance(1)

    def _cursor_left(self) -> None:
        s = self.screen
        if s.col > FIRST_COL:
            s.col -= 1
        elif s.row != STATUS_ROW:
            self._goto(s.row - 1 if s.row > FIRST_ROW else LAST_ROW, LAST_COL)

    def _cursor_down(self) -> None:
        s = self.screen
        if s.row == STATUS_ROW:
            row, col = self._saved or (FIRST_ROW, FIRST_COL)
            self._saved = None
            self._goto(row, col)
        else:
            self._goto(s.row + 1 if s.row < LAST_ROW else FIRST_ROW, s.col)

    def _cursor_up(self) -> None:
        s = self.screen
        if s.row != STATUS_ROW:
            self._goto(s.row - 1 if s.row > FIRST_ROW else LAST_ROW, s.col)


def emulate(data: bytes, profile: DeviceProfile = DEFAULT_PROFILE) -> Screen:
    """Run ``data`` through a fresh interpreter and return the resulting screen."""
    return Interpreter(profile=profile).feed(data)
