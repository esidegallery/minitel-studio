"""Write the hand-made Videotex test pages in tests/data/*.vdt.

    python tools/make_test_pages.py

The pages are written as raw bytes with only tiny local helpers (not the Builder), so they
test the interpreter independently and every byte can be read here. Each page labels what you
should see. tests/test_pages.py checks that the committed files match this script, and
tools/make_screenshots.py renders them to docs/screenshots/.

The same files can be sent to the real Minitel in Phase 2 to compare it with the emulator.
"""

from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "tests" / "data"

# C0 codes (PROTOCOL.md §7), written out here on purpose rather than imported.
BS, HT, LF, VT, FF, CR = b"\x08", b"\x09", b"\x0a", b"\x0b", b"\x0c", b"\x0d"
SO, SI, REP, SEP, CAN, SS2, SUB, ESC = b"\x0e", b"\x0f", b"\x12", b"\x13", b"\x18", b"\x19", b"\x1a", b"\x1b"
COFF = b"\x14"
BLACK, RED, GREEN, YELLOW, BLUE, MAGENTA, CYAN, WHITE = range(8)
GREY_ORDER = (BLACK, BLUE, RED, MAGENTA, GREEN, CYAN, YELLOW, WHITE)
NAMES = {BLACK: "blk", RED: "red", GREEN: "grn", YELLOW: "yel", BLUE: "blu", MAGENTA: "mag",
         CYAN: "cyn", WHITE: "wht"}


def at(row: int, col: int) -> bytes:
    """US addressing (PROTOCOL.md §8). Also resets attributes."""
    return bytes([0x1F, 0x40 + row, 0x40 + col])


def esc(code: int) -> bytes:
    return ESC + bytes([code])


def fg(colour: int) -> bytes:
    return esc(0x40 + colour)


def bg(colour: int) -> bytes:
    return esc(0x50 + colour)


def rep(n: int) -> bytes:
    """Repeat the previous character n more times (n <= 63, PROTOCOL.md §11)."""
    assert 1 <= n <= 63
    return REP + bytes([0x40 + n])


def t(text: str) -> bytes:
    return text.encode("ascii")


BLINK, STEADY = esc(0x48), esc(0x49)
NORMAL, TALL, WIDE, BIG = esc(0x4C), esc(0x4D), esc(0x4E), esc(0x4F)
CONCEAL, REVEAL = esc(0x58), esc(0x5F)
LINE_OFF, LINE_ON = esc(0x59), esc(0x5A)
POSITIVE, INVERSE = esc(0x5C), esc(0x5D)
ACUTE, GRAVE, CIRCUMFLEX, DIAERESIS, CEDILLA = (SS2 + bytes([c]) for c in (0x42, 0x41, 0x43, 0x48, 0x4B))


def footer(text: str) -> bytes:
    return at(24, 1) + fg(GREEN) + t(text)


def attributes() -> bytes:
    p = FF + COFF + at(1, 1) + t("ATTRIBUTES")
    p += at(3, 1) + fg(YELLOW) + t("Foreground, dark to bright, on black:")
    p += at(4, 1) + b"".join(fg(c) + t(NAMES[c] + "  ") for c in GREY_ORDER)
    p += at(5, 1) + t("and on white:") + at(6, 1) + bg(WHITE) + t(" ")
    p += b"".join(fg(c) + t(NAMES[c] + "  ") for c in GREY_ORDER)
    p += at(8, 1) + fg(YELLOW) + t("Background zones, each from a space:")
    p += at(9, 1)
    for c in GREY_ORDER:  # 8 x 5 columns = 40: the last zone ends exactly at column 40
        p += bg(c) + fg(BLACK if c >= YELLOW or c in (CYAN, GREEN) else WHITE) + t(" " + NAMES[c] + " ")
    p += at(11, 1) + t("Blink (steady in a PNG): ") + BLINK + t("blinking") + STEADY
    p += at(12, 1) + t("Inverse: ") + INVERSE + t("inverse video") + POSITIVE + t(" normal")
    p += at(13, 1) + t("Lining:") + LINE_ON + t(" underlined words") + LINE_OFF + t(" plain")
    p += at(14, 1) + t("Conceal:") + CONCEAL + t(" hidden text") + REVEAL + t(" <- hidden")
    p += at(16, 1) + fg(YELLOW) + t("Sizes on row 18 (tall/big reach row 17):")
    p += at(18, 1) + t("Normal") + at(18, 8) + TALL + t("Tall") + at(18, 14) + WIDE + t("Wide")
    p += at(18, 24) + BIG + t("Big")
    p += at(20, 1) + fg(YELLOW) + t("Colours survive SO/SI, not US:")
    p += at(21, 1) + fg(YELLOW) + bg(BLUE) + t(" yellow on blue ") + SO + b"\x7f" + SI + t(" still")
    p += at(22, 1) + t("after US: white on black again")
    return p + footer("tests/data/attributes.vdt")


def delimiters() -> bytes:
    p = FF + COFF + at(1, 1) + t("DELIMITERS (serial attributes)")
    p += at(3, 1) + fg(YELLOW) + t("1. bg then space: blue from the space")
    p += at(4, 2) + t("ab") + bg(BLUE) + t(" cd ef")
    p += at(6, 1) + fg(YELLOW) + t("2. bg, no space: cd stays black")
    p += at(7, 2) + bg(BLUE) + t("cd ef")
    p += at(9, 1) + fg(YELLOW) + t("3. bg in G1: the mosaic is blue at once")
    p += at(10, 2) + bg(BLUE) + SO + b"\x23\x23" + SI + t("XY blue too")
    p += at(12, 1) + fg(YELLOW) + t("4. no recolouring to the right:")
    p += at(13, 2) + t("abcdef") + BS * 6 + bg(BLUE) + t(" ")
    p += at(13, 10) + t("<- only 1 blue cell")
    p += at(15, 1) + fg(YELLOW) + t("5. a zone ends at the end of its row:")
    p += at(16, 34) + bg(BLUE) + t(" wrap-around")
    p += at(19, 1) + fg(YELLOW) + t("6. lining and conceal need a space too:")
    p += at(20, 2) + LINE_ON + t("noline lined") + LINE_OFF + t(" plain")
    p += at(21, 2) + CONCEAL + t("shown hidden") + REVEAL + t(" shown")
    p += at(22, 2) + bg(BLUE) + t(" zone") + LF + t("black") + t(" blue-again[D]")
    return p + footer("tests/data/delimiters.vdt")


def mosaics() -> bytes:
    p = FF + COFF + at(1, 1) + t("MOSAICS: 64 joined, then 64 separated")
    for half, top in ((False, 3), (True, 8)):
        for line in range(4):
            p += at(top + line, 2) + SO + (LINE_ON if half else b"")
            for i in range(16):
                bits = line * 16 + i
                code = 0x20 | (bits & 0x1F) | (0x40 if bits & 0x20 else 0)
                p += bg(BLUE) + bytes([code]) + bg(BLACK) + b"\x20"
    p += at(13, 1) + fg(YELLOW) + t("Single blocks, 0x40 is bottom-right:")
    p += at(14, 2) + SO + b"".join(bytes([c, 0x20]) for c in (0x21, 0x22, 0x24, 0x28, 0x30, 0x60))
    p += at(16, 1) + fg(YELLOW) + t("G1 0x40-0x5F show capitals: ") + SO + t("ABCXYZ")
    p += at(17, 1) + fg(YELLOW) + t("DEL (0x7F) in G1 is a full block: ") + SO + b"\x7f"
    p += at(18, 1) + fg(YELLOW) + t("REP in G1, 20 blocks:") + at(19, 1) + SO + b"\x7f" + rep(19)
    p += at(21, 1) + fg(YELLOW) + t("Foreground greys (black is invisible):")
    p += at(22, 1) + SO + b"".join(fg(c) + b"\x7f" + rep(3) + b"\x20" for c in GREY_ORDER)
    return p + footer("tests/data/mosaics.vdt")


def cursor() -> bytes:
    p = FF + COFF + at(1, 3) + t("CURSOR AND CONTROL CODES (*: wrap)")
    p += at(3, 1) + t("BS: expect AXC -> ") + t("AB") + BS + t("XC")
    p += at(4, 1) + t("HT: expect A B -> ") + t("A") + HT + t("B")
    p += at(5, 1) + t("LF and VT: 1,2,3 down, 4 up:") + at(5, 31) + t("1") + LF + t("2") + LF
    p += t("3") + VT + VT + t("4")
    p += at(8, 1) + t("XX: CR came back and wrote cr") + CR + t("cr")
    p += at(9, 1) + t("REP: 40 dashes on row 10:") + at(10, 1) + t("-") + rep(39)
    p += at(11, 1) + t("CAN clears to the end: keep|") + t("DELETED DELETED") + BS * 15 + CAN
    p += at(12, 1) + t("DEL in G0, expect A C: ") + t("ABC") + BS * 2 + b"\x7f"
    p += at(13, 1) + t("US 31 34 (digit form) goes to row 14:") + b"\x1f\x31\x34" + t("row 14, column 1")
    p += at(15, 1) + t("Text wraps at column 40:") + at(15, 33) + t("abcdefghij")
    p += at(18, 1) + t("Row 0, then LF returned here:")
    p += at(0, 1) + t("ROW 0: status row, does not wrap:") + t("0123456XYZ") + LF + t(" ok")
    p += at(20, 1) + t("SUB shows the error symbol: ") + SUB
    p += at(21, 1) + t("Skipped, ESC 30/PRO1/CSI/SEP: |") + esc(0x30) + esc(0x39) + b"\x7b"
    p += ESC + t("[2J") + SEP + b"\x41" + t("|")
    p += at(22, 1) + t("ESC cut short by LF:") + ESC + LF + t("lands on row 23")
    p += footer("tests/data/cursor.vdt; Z -> * wrap")
    return p + at(24, 40) + t("Z*")


def double_size() -> bytes:
    p = FF + COFF + at(1, 1) + TALL + t("Row 1: double height is ignored")
    p += at(3, 1) + fg(YELLOW) + t("Double size, then writing over it:")
    p += at(6, 2) + BIG + t("AB")
    p += at(6, 10) + BIG + t("C") + at(5, 10) + t("x")
    p += at(6, 18) + BIG + t("D") + at(6, 18) + t("y")
    p += at(6, 26) + BIG + t("E") + at(6, 27) + BIG + t("F")
    p += at(7, 2) + t("AB") + at(7, 10) + t("x on C") + at(7, 18) + t("y: D") + at(7, 26) + t("F on E")
    p += at(8, 18) + t("gone")
    p += at(10, 1) + fg(YELLOW) + t("Tall and wide, partly overwritten:")
    p += at(12, 2) + TALL + t("TALL") + at(11, 3) + t("-")
    p += at(12, 10) + WIDE + t("WIDE") + at(12, 11) + t("+")
    p += at(13, 2) + t("- on A's top") + at(13, 18) + t("+ on W's right")
    p += at(15, 1) + fg(YELLOW) + t("Wide from col 38: B at 40 is normal:")
    p += at(16, 38) + WIDE + t("ABC")
    p += at(18, 1) + fg(YELLOW) + t("Big at column 40 is only tall:") + at(19, 40) + BIG + t("G")
    p += at(21, 1) + fg(YELLOW) + t("CAN from col 6: H clipped, I gone:")
    p += at(23, 5) + BIG + t("HI") + at(23, 6) + CAN
    return p + footer("tests/data/double_size.vdt")


def charsets() -> bytes:
    p = FF + COFF + at(1, 1) + t("CHARACTER SETS")
    p += at(3, 1) + fg(YELLOW) + t("G0, 0x20 to 0x7E:") + at(4, 1) + bytes(range(0x20, 0x7F))
    p += at(8, 1) + fg(YELLOW) + t("Lower case must differ from capitals:")
    p += at(9, 1) + t("abcdefghijklmnopqrstuvwxyz")
    p += at(10, 1) + t("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    p += at(12, 1) + fg(YELLOW) + t("Maybe not ASCII on a Minitel 1 [D]:")
    p += at(13, 2) + t("^ \\ ` { | } ~")
    p += at(15, 1) + fg(YELLOW) + t("G2 accents (SS2, accent, letter):")
    p += at(16, 1) + ACUTE + t("e") + GRAVE + t("e") + GRAVE + t("a") + CEDILLA + t("c")
    p += CIRCUMFLEX + t("e") + DIAERESIS + t("e") + CIRCUMFLEX + t("i") + DIAERESIS + t("i")
    p += CIRCUMFLEX + t("o") + GRAVE + t("u") + CIRCUMFLEX + t("u") + DIAERESIS + t("u") + t(" ")
    p += ACUTE + t("E") + GRAVE + t("E") + CIRCUMFLEX + t("E") + CEDILLA + t("C") + GRAVE + t("A")
    p += at(17, 1) + fg(YELLOW) + t("G2 symbols: ") + fg(WHITE)
    p += b"".join(SS2 + bytes([c]) for c in (0x23, 0x27, 0x30, 0x31, 0x38, 0x2C, 0x2E, 0x2F, 0x6A, 0x7A, 0x7B))
    p += at(19, 1) + t("SS2 42 q has no composed form: ") + ACUTE + t("q")
    p += at(20, 1) + t("SUB, the error symbol: ") + SUB
    p += at(22, 1) + fg(YELLOW) + t("Tall accented text:")
    p += at(23, 21) + TALL + GRAVE + t("A ") + ACUTE + t("Ecole")
    return p + footer("tests/data/charsets.vdt")


PAGES = {
    "attributes": attributes,
    "delimiters": delimiters,
    "mosaics": mosaics,
    "cursor": cursor,
    "double_size": double_size,
    "charsets": charsets,
}


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    for name, make in PAGES.items():
        data = make()
        (DATA / f"{name}.vdt").write_bytes(data)
        print(f"wrote tests/data/{name}.vdt ({len(data)} bytes)")


if __name__ == "__main__":
    main()
