"""The showcase page for ``mts demo`` (test card 1) and test card 2, built with the Builder.

It exercises text, the eight grey levels in brightness order, all 64 mosaics (joined and
separated), G2 accents and symbols, the four character sizes, attributes and the background
delimiter rule. The same bytes can be sent to the real Minitel in Phase 2 to compare.
"""

from minitel_studio.videotex.builder import Builder
from minitel_studio.videotex.charsets import ALL_BLOCKS
from minitel_studio.videotex.codes import C0, DEL, GREY_ORDER, GREY_PERCENT, LAST_COL, Colour, Size

GREY_LABELS = {
    Colour.BLACK: "blk",
    Colour.BLUE: "blu",
    Colour.RED: "red",
    Colour.MAGENTA: "mag",
    Colour.GREEN: "grn",
    Colour.CYAN: "cyn",
    Colour.YELLOW: "yel",
    Colour.WHITE: "wht",
}
BAR_WIDTH = 5  # 8 bars x 5 columns = the full 40-column width
MOSAICS_PER_ROW = 16


SUBTITLE = "emulator showcase - phase 1"
FOOTER = "Minitel Studio - mts demo"


def demo_page(subtitle: str = SUBTITLE, footer: str = FOOTER) -> bytes:
    """The showcase page. The designer's test card passes its version and date in
    ``subtitle`` and ``footer`` so a photo of the Minitel says what was sent."""
    b = Builder().clear().cursor(False)

    # Title: double size, anchored on row 2 so it extends up into row 1.
    b.pos(2, 7).size(Size.DOUBLE).text("MINITEL STUDIO")
    b.pos(3, 8).fg(Colour.CYAN).text(subtitle[:33])

    # Lower-case support at a glance: the same words in mixed case and in capitals.
    b.pos(4, 1).fg(Colour.YELLOW).text("Lower case: the two lines must differ")
    b.pos(5, 2).text("Bonjour Minitel")
    b.pos(5, 22).text("BONJOUR MINITEL")
    b.pos(6, 2).fg(Colour.CYAN).text("^ small letters")
    b.pos(6, 22).fg(Colour.CYAN).text("^ all capitals")

    # The 8 grey levels, darkest to brightest (PROTOCOL.md §6), as two-row bars of full blocks.
    b.pos(8, 1).fg(Colour.YELLOW).text("8 grey levels, dark to bright:")
    for row in (9, 10):
        b.pos(row, 1)
        for colour in GREY_ORDER:
            b.fg(colour).mosaic(ALL_BLOCKS).rep(BAR_WIDTH - 1)
    b.pos(11, 1)
    for colour in GREY_ORDER:
        b.text(GREY_LABELS[colour].ljust(BAR_WIDTH))
    b.pos(12, 1)
    for colour in GREY_ORDER:
        b.text(f"{GREY_PERCENT[colour]}%".ljust(BAR_WIDTH)[:BAR_WIDTH])

    # All 64 mosaics, joined. Each sits on a dark grey (blue) background with a black column
    # between them, so every cell's outline is visible. Then the last 16 again, separated.
    b.pos(13, 1).fg(Colour.YELLOW).text("64 mosaics, then separated:")
    for line in range(64 // MOSAICS_PER_ROW):
        b.pos(14 + line, 2)
        for i in range(MOSAICS_PER_ROW):
            bits = line * MOSAICS_PER_ROW + i
            b.bg(Colour.BLUE).mosaic(bits).bg(Colour.BLACK).mosaic(0)
    b.pos(18, 2).g1().separated()
    for bits in range(48, 64):
        b.bg(Colour.BLUE).mosaic(bits).bg(Colour.BLACK).mosaic(0)

    # G2: accents and symbols (sent as SS2 sequences).
    b.pos(19, 1).fg(Colour.YELLOW).text("G2: ").fg(Colour.WHITE)
    b.text("éèàçêëîôùû £§°±÷←→↓Œœß")

    # Sizes, all anchored on row 21: tall and big extend up into row 20.
    b.pos(21, 1).text("Normal")
    b.pos(21, 8).size(Size.DOUBLE_HEIGHT).text("Tall")
    b.pos(21, 13).size(Size.DOUBLE_WIDTH).text("Wide")
    b.pos(21, 22).size(Size.DOUBLE).text("Big")

    # Attributes. Underline and conceal are serial: they start at a delimiter space.
    b.pos(22, 1).inverse().text("Inverse").inverse(False)
    b.underline().text(" Lined").underline(False).text(" ")
    b.blink().text("Blink").blink(False)
    b.conceal().text(" hidden").conceal(False).text(" <-conceal")

    # Background changes in text need a delimiter space (PROTOCOL.md §10).
    b.pos(23, 1).text("Bg:")
    b.bg(Colour.BLUE).text(" blue ").bg(Colour.RED).text(" red ")
    b.bg(Colour.WHITE).fg(Colour.BLACK).text(" white ").bg(Colour.BLACK).fg(Colour.WHITE)
    b.text(" no-space:").bg(Colour.WHITE).text("X")

    b.pos(24, 1).fg(Colour.GREEN).text(footer[:40])
    return b.bytes()


# Test card 2: the questions test card 1 left open (HARDWARE.md, "Round 2 checks"). Each line
# says what it expects, so a phone photo of the Minitel can be read without the source.
# G0 characters whose shape on the Minitel 1 is not known yet (PROTOCOL.md §12 [D]), each with
# the name of its ASCII shape.
ASCII_PROBES = [
    ("`", "grave"), ("{", "l-brace"), ("|", "bar"), ("}", "r-brace"),
    ("~", "tilde"), ("[", "l-square"), ("\\", "bkslash"), ("]", "r-square"),
    ("_", "lowline"), ("#", "hash"), ("@", "at"),
]
PROBES_PER_ROW = 4
PROBE_WIDTH = 10  # columns per probe: the character, a space, its name
G2_PROBES = "œŒß§£°±÷←→↓"


def test_card_2(subtitle: str = "", footer: str = FOOTER) -> bytes:
    """Test card 2: G0 punctuation, big G2, a zone over a row change, DEL, double width at
    column 40, writing over a double-size character, the reset after US, and lining over
    spaces. The emulator's answers are [C]/[D] guesses; the photo of the Minitel settles them."""
    b = Builder().clear().cursor(False)
    b.pos(2, 1).size(Size.DOUBLE).text("TEST CARD 2")
    b.pos(3, 1).fg(Colour.CYAN).text(subtitle[:40])

    # Rows 4-10: each character in double height (rows 5-10), then its ASCII name.
    b.pos(4, 1).fg(Colour.YELLOW).text("Does each look like its name?")
    for i, (ch, name) in enumerate(ASCII_PROBES):
        row = 6 + 2 * (i // PROBES_PER_ROW)
        col = 1 + PROBE_WIDTH * (i % PROBES_PER_ROW)
        b.pos(row, col).size(Size.DOUBLE_HEIGHT).text(ch)
        b.size(Size.NORMAL).fg(Colour.CYAN).text(" " + name)

    # Rows 11-13: the G2 symbols in double size, spaced out (§12: ß and § show "_" [V]).
    b.pos(12, 1).fg(Colour.YELLOW).text("G2")
    for i, ch in enumerate(G2_PROBES):
        b.pos(12, 5 + 3 * i).size(Size.DOUBLE).text(ch)
    b.pos(13, 1).fg(Colour.CYAN).text("3rd and 4th (ss, section) show _ here")

    # Rows 14-15: a blue zone that wraps onto the next row (§10 [C]/[D]): the new row starts
    # on black, and the zone comes back at its first space.
    b.pos(14, 1).text("Wrap:").bg(Colour.BLUE)
    b.text(" blue to the end, then black:".ljust(LAST_COL - 5))
    b.text("BLACK blue-again").bg(Colour.BLACK).text(" ")

    # Row 16: DEL in text erases the cell and does not move the cursor (§7 [D]).
    b.pos(16, 1).text("DEL: 'A C'=")
    b.text("AXC").raw([C0.BS, C0.BS, DEL])
    b.pos(16, 17).text("'AYC'=")
    b.text("AXC").raw([C0.BS, C0.BS, DEL]).text("Y")

    # Rows 17-18: double width in column 40 has no room (§16 [D]): B is drawn narrow, and C
    # wraps to row 18, column 1.
    b.pos(17, 1).text("Wide at col 40 is narrow, C wraps:")
    b.pos(17, LAST_COL).size(Size.DOUBLE_WIDTH).text("BC")
    b.pos(18, 4).text("<- C, wide, at the start of row 18")

    # Rows 19-20: writing over part of a double-size character (§16 [D]): x over W's top-right
    # clips it; y over M's anchor (bottom-left) removes all of M.
    b.pos(20, 2).size(Size.DOUBLE).text("W")
    b.pos(19, 3).text("x")
    b.pos(20, 6).size(Size.DOUBLE).text("M")
    b.pos(20, 6).text("y")
    b.pos(20, 10).text("x clips W; y removes M")

    # Row 21: after US every attribute is back to its default (§8 [C/D]). Set many, latch a
    # blue zone, then US: the line must be plain white on black, with no line under it.
    b.pos(20, 33).fg(Colour.RED).inverse().blink().underline().bg(Colour.BLUE).size(Size.DOUBLE)
    b.pos(21, 1).text(" After US: plain white on black?")

    # Row 22: lining over spaces (§9 [D]): which spaces are underlined?
    b.pos(22, 1).text("Lined:").underline().text(" a b  c").underline(False).text(" ")
    b.text(" which spaces have a line?")

    b.pos(24, 1).fg(Colour.GREEN).text(footer[:40])
    return b.bytes()
