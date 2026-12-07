"""The showcase page for ``mts demo``: built with the Builder, drawn by the emulator.

It exercises text, the eight grey levels in brightness order, all 64 mosaics (joined and
separated), G2 accents and symbols, the four character sizes, attributes and the background
delimiter rule. The same bytes can be sent to the real Minitel in Phase 2 to compare.
"""

from minitel_studio.videotex.builder import Builder
from minitel_studio.videotex.charsets import ALL_BLOCKS
from minitel_studio.videotex.codes import GREY_ORDER, GREY_PERCENT, Colour, Size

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
