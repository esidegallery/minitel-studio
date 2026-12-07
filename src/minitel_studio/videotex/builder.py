"""A fluent builder for Videotex byte streams.

    B().clear().pos(1, 1).fg(Colour.WHITE).text("HELLO").mosaic(0b111111).rep(10).bytes()

Every method returns the builder, so calls chain. The builder tracks the character set (G0 text
or G1 mosaic): ``text`` switches to G0 and ``mosaic`` to G1, emitting SI/SO only when needed.
``clear``, ``home`` and ``pos`` go back to G0 because US/RS/FF reset attributes (PROTOCOL.md §8,
[C/D]).
"""

from minitel_studio.videotex.charsets import encode_text, mosaic_code
from minitel_studio.videotex.codes import (
    ATTR_FROM_SIZE,
    C0,
    COLOUR_COUNT,
    FIRST_COL,
    LAST_COL,
    LAST_ROW,
    REP_MAX,
    REP_OFFSET,
    STATUS_ROW,
    US_OFFSET,
    Attr,
    Size,
)


class Builder:
    """Accumulates Videotex bytes. See the module docstring."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._g1 = False  # current character set: False = G0, True = G1
        self._has_char = False  # REP needs a previous character

    # --- output ------------------------------------------------------------------------------

    def bytes(self) -> bytes:
        return bytes(self._buf)

    def __len__(self) -> int:
        return len(self._buf)

    def raw(self, data: bytes | bytearray | list[int]) -> "Builder":
        """Append bytes as they are. The builder's G0/G1 tracking does not look inside them."""
        self._buf += bytes(data)
        return self

    def _emit(self, *values: int) -> "Builder":
        self._buf += bytes(values)
        return self

    # --- screen and cursor -----------------------------------------------------------------

    def clear(self) -> "Builder":
        """FF: clear rows 1-24 and home the cursor. Resets attributes."""
        self._g1 = False
        self._has_char = False
        return self._emit(C0.FF)

    def home(self) -> "Builder":
        """RS: cursor to row 1, column 1. Resets attributes."""
        self._g1 = False
        self._has_char = False
        return self._emit(C0.RS)

    def pos(self, row: int, col: int) -> "Builder":
        """US: move the cursor to ``row`` (0-24) and ``col`` (1-40). Resets attributes."""
        if not STATUS_ROW <= row <= LAST_ROW:
            raise ValueError(f"row must be {STATUS_ROW}..{LAST_ROW}, got {row}")
        if not FIRST_COL <= col <= LAST_COL:
            raise ValueError(f"col must be {FIRST_COL}..{LAST_COL}, got {col}")
        self._g1 = False
        self._has_char = False
        return self._emit(C0.US, US_OFFSET + row, US_OFFSET + col)

    def cursor(self, on: bool = True) -> "Builder":
        return self._emit(C0.CON if on else C0.COFF)

    def beep(self) -> "Builder":
        return self._emit(C0.BEL)

    # --- attributes --------------------------------------------------------------------------

    @staticmethod
    def _colour(colour: int) -> int:
        if not 0 <= colour < COLOUR_COUNT:
            raise ValueError(f"colour must be 0..{COLOUR_COUNT - 1}, got {colour}")
        return int(colour)

    def fg(self, colour: int) -> "Builder":
        return self._emit(C0.ESC, Attr.FG_BASE + self._colour(colour))

    def bg(self, colour: int) -> "Builder":
        """Background. In text (G0) it is a serial attribute: it only takes effect at the next
        delimiter, a space (PROTOCOL.md §10). In mosaics (G1) it applies to the next mosaic."""
        return self._emit(C0.ESC, Attr.BG_BASE + self._colour(colour))

    def blink(self, on: bool = True) -> "Builder":
        return self._emit(C0.ESC, Attr.BLINK_ON if on else Attr.BLINK_OFF)

    def inverse(self, on: bool = True) -> "Builder":
        return self._emit(C0.ESC, Attr.INVERSE if on else Attr.NORMAL_POLARITY)

    def underline(self, on: bool = True) -> "Builder":
        """Lining. In text: underline (serial, §10). In mosaics: separated blocks."""
        return self._emit(C0.ESC, Attr.LINING_ON if on else Attr.LINING_OFF)

    def separated(self, on: bool = True) -> "Builder":
        """Separated mosaics: the same code as underline, meaningful in G1 (§10)."""
        return self.underline(on)

    def conceal(self, on: bool = True) -> "Builder":
        """Conceal (mask) or reveal. Serial in text (§10)."""
        return self._emit(C0.ESC, Attr.CONCEAL if on else Attr.REVEAL)

    def size(self, size: Size = Size.NORMAL) -> "Builder":
        """Character size: Size.NORMAL, DOUBLE_HEIGHT, DOUBLE_WIDTH or DOUBLE."""
        return self._emit(C0.ESC, ATTR_FROM_SIZE[Size(size)])

    # --- characters ------------------------------------------------------------------------

    def g0(self) -> "Builder":
        """SI: switch to the text set."""
        self._g1 = False
        return self._emit(C0.SI)

    def g1(self) -> "Builder":
        """SO: switch to the mosaic set."""
        self._g1 = True
        return self._emit(C0.SO)

    def text(self, text: str) -> "Builder":
        """Write text (accents and G2 symbols become SS2 sequences). Switches to G0 if needed."""
        if not text:
            return self
        if self._g1:
            self.g0()
        self._buf += encode_text(text)
        self._has_char = True
        return self

    def mosaic(self, bits6: int) -> "Builder":
        """Write one mosaic (bits6: bit 0 top-left ... bit 5 bottom-right). Switches to G1."""
        if not self._g1:
            self.g1()
        self._has_char = True
        return self._emit(mosaic_code(bits6))

    def rep(self, n: int) -> "Builder":
        """Repeat the previous character ``n`` more times, chaining REPs beyond 63 (§11)."""
        if n < 1:
            raise ValueError(f"repeat count must be at least 1, got {n}")
        if not self._has_char:
            raise ValueError("REP needs a previous character")
        while n > 0:
            k = min(n, REP_MAX)
            self._emit(C0.REP, REP_OFFSET + k)
            n -= k
        return self


B = Builder  # short alias used in docs and services
