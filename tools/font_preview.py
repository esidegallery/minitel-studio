"""Render the whole G0 font (plus G2 symbols and accented letters) to a PNG for inspection.

    python tools/font_preview.py [-o out/font_preview.png] [--scale 4]

The page is built with the Builder and drawn by the emulator, so it shows the glyphs exactly
as `mts render` will.
"""

import argparse
from pathlib import Path

from minitel_studio.emulator.interpreter import emulate
from minitel_studio.emulator.render import render_png
from minitel_studio.videotex.builder import Builder
from minitel_studio.videotex.codes import C0, G2_SYMBOLS

ACCENTED = "àâäéèêëîïôöùûüÿç ÀÂÉÈÊËÎÏÔÙÛÜÇ"


def preview_bytes() -> bytes:
    b = Builder().clear()
    b.pos(1, 1).text("G0 0x20-0x7E, one glyph every 2 columns:")
    row = 3  # five rows of 20 glyphs
    chars = [chr(c) for c in range(0x20, 0x7F)]
    for start in range(0, len(chars), 20):
        b.pos(row, 1).text(" ".join(chars[start : start + 20]))
        row += 1
    row += 1
    b.pos(row, 1).text("G2 symbols:")
    b.pos(row + 1, 1).text(" ".join(G2_SYMBOLS.values()))
    b.pos(row + 3, 1).text("Accents:")
    b.pos(row + 4, 1).text(" ".join(ACCENTED.replace(" ", "")[:20]))
    b.pos(row + 5, 1).text(" ".join(ACCENTED.replace(" ", "")[20:]))
    b.pos(row + 7, 1).text("Error symbol (SUB): ").raw([C0.SUB])
    b.pos(row + 9, 1).text("The quick brown fox jumps over the")
    b.pos(row + 10, 1).text("lazy dog. PACK MY BOX WITH FIVE DOZEN")
    b.pos(row + 11, 1).text("0123456789 (a+b)*c=d/e <f> [g] {h} ~i|j")
    b.pos(row + 12, 1).text("Gr\u00e2ce \u00e0 l'\u00e9t\u00e9, le ma\u00e7on ach\u00e8te un g\u00e2teau")
    return b.bytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=Path("out/font_preview.png"))
    parser.add_argument("--scale", type=int, default=4)
    args = parser.parse_args()
    render_png(emulate(preview_bytes()), args.output, scale=args.scale)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
