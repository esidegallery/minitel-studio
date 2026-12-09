"""Generate src/minitel_studio/assets/font_g0.json, Minitel Studio's own 8 x 10 bitmap font.

The glyphs below were drawn by hand for this project (MIT licensed, like the rest of the repo).
They are not copied from any other font. Run after editing a glyph:

    python tools/make_font.py
    python tools/font_preview.py        # then look at out/font_preview.png

Layout of the 8 x 10 cell (row 0 at the top, column 0 at the left):
- glyphs are drawn in columns 1-5 (a token may use column 6 too), leaving a 3-pixel gap;
- capitals and digits use rows 1-7; lower-case x-height is rows 3-7; descenders rows 8-9;
- accents above use rows 0-1. Lower case has room there already; an accented capital is drawn
  squeezed to six rows (its second row is dropped, see SQUEEZE_ROW) so the accent fits;
- the cedilla uses rows 8-9.

Each glyph is a string of row tokens separated by spaces, for rows 1, 2, 3, ... ('#' = ink).
Missing trailing rows are blank. In the JSON each row is a 2-digit hex byte, most significant
bit = leftmost pixel.
"""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "minitel_studio" / "assets" / "font_g0.json"
WIDTH, HEIGHT = 8, 10

# fmt: off
GLYPHS = {
    " ": "",
    "!": "..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..",
    '"': ".#.#. .#.#. .#.#.",
    "#": ".#.#. .#.#. ##### .#.#. ##### .#.#. .#.#.",
    "$": "..#.. .#### #.#.. .###. ..#.# ####. ..#..",
    "%": "##... ##..# ...#. ..#.. .#... #..## ...##",
    "&": ".##.. #..#. #.#.. .#... #.#.# #..#. .##.#",
    "'": "..#.. ..#.. .#...",
    "(": "...#. ..#.. .#... .#... .#... ..#.. ...#.",
    ")": ".#... ..#.. ...#. ...#. ...#. ..#.. .#...",
    "*": "..... ..#.. #.#.# .###. #.#.# ..#..",
    "+": "..... ..#.. ..#.. ##### ..#.. ..#..",
    ",": "..... ..... ..... ..... ..... .##.. ..#.. .#...",
    "-": "..... ..... ..... ##### ",
    ".": "..... ..... ..... ..... ..... .##.. .##..",
    "/": "..... ....# ...#. ..#.. .#... #....",
    "0": ".###. #...# #..## #.#.# ##..# #...# .###.",
    "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.",
    "2": ".###. #...# ....# ...#. ..#.. .#... #####",
    "3": "##### ...#. ..#.. ...#. ....# #...# .###.",
    "4": "...#. ..##. .#.#. #..#. ##### ...#. ...#.",
    "5": "##### #.... ####. ....# ....# #...# .###.",
    "6": "..##. .#... #.... ####. #...# #...# .###.",
    "7": "##### ....# ...#. ..#.. .#... .#... .#...",
    "8": ".###. #...# #...# .###. #...# #...# .###.",
    "9": ".###. #...# #...# .#### ....# ...#. .##..",
    ":": "..... .##.. .##.. ..... .##.. .##..",
    ";": "..... .##.. .##.. ..... .##.. ..#.. .#...",
    "<": "...#. ..#.. .#... #.... .#... ..#.. ...#.",
    "=": "..... ..... ##### ..... #####",
    ">": ".#... ..#.. ...#. ....# ...#. ..#.. .#...",
    "?": ".###. #...# ....# ...#. ..#.. ..... ..#..",
    "@": ".###. #...# #.### #.#.# #.### #.... .####",
    "A": ".###. #...# #...# ##### #...# #...# #...#",
    "B": "####. #...# #...# ####. #...# #...# ####.",
    "C": ".###. #...# #.... #.... #.... #...# .###.",
    "D": "####. #...# #...# #...# #...# #...# ####.",
    "E": "##### #.... #.... ####. #.... #.... #####",
    "F": "##### #.... #.... ####. #.... #.... #....",
    "G": ".###. #...# #.... #.### #...# #...# .####",
    "H": "#...# #...# #...# ##### #...# #...# #...#",
    "I": ".###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.",
    "J": "..### ...#. ...#. ...#. ...#. #..#. .##..",
    "K": "#...# #..#. #.#.. ##... #.#.. #..#. #...#",
    "L": "#.... #.... #.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #.#.# #...# #...# #...#",
    "N": "#...# ##..# ##..# #.#.# #..## #..## #...#",
    "O": ".###. #...# #...# #...# #...# #...# .###.",
    "P": "####. #...# #...# ####. #.... #.... #....",
    "Q": ".###. #...# #...# #...# #.#.# #..#. .##.#",
    "R": "####. #...# #...# ####. #.#.. #..#. #...#",
    "S": ".###. #...# #.... .###. ....# #...# .###.",
    "T": "##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# #...# #...# .###.",
    "V": "#...# #...# #...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #...# #.#.# #.#.# ##.## #...#",
    "X": "#...# #...# .#.#. ..#.. .#.#. #...# #...#",
    "Y": "#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..",
    "Z": "##### ....# ...#. ..#.. .#... #.... #####",
    "[": ".###. .#... .#... .#... .#... .#... .###.",
    "\\": "..... #.... .#... ..#.. ...#. ....#",
    "]": ".###. ...#. ...#. ...#. ...#. ...#. .###.",
    # 0x5E: the Minitel draws an up arrow here, not a caret (PROTOCOL.md §12 [V]). Cells hold
    # "↑"; "^" keeps the same picture so an old page or a typed caret still looks right.
    "^": "..#.. .###. #.#.# ..#.. ..#.. ..#.. ..#..",
    "↑": "..#.. .###. #.#.# ..#.. ..#.. ..#.. ..#..",
    "_": "..... ..... ..... ..... ..... ..... ..... #####",
    "`": ".#... ..#.. ...#.",
    "a": "..... ..... .###. ....# .#### #...# .####",
    "b": "#.... #.... ####. #...# #...# #...# ####.",
    "c": "..... ..... .###. #.... #.... #...# .###.",
    "d": "....# ....# .#### #...# #...# #...# .####",
    "e": "..... ..... .###. #...# ##### #.... .###.",
    "f": "..##. .#... ####. .#... .#... .#... .#...",
    "g": "..... ..... .#### #...# #...# #...# .#### ....# .###.",
    "h": "#.... #.... #.##. ##..# #...# #...# #...#",
    "i": "..#.. ..... .##.. ..#.. ..#.. ..#.. .###.",
    "j": "...#. ..... ..##. ...#. ...#. ...#. ...#. #..#. .##..",
    "k": "#.... #.... #..#. #.#.. ##... #.#.. #..#.",
    "l": ".##.. ..#.. ..#.. ..#.. ..#.. ..#.. .###.",
    "m": "..... ..... ##.#. #.#.# #.#.# #.#.# #.#.#",
    "n": "..... ..... #.##. ##..# #...# #...# #...#",
    "o": "..... ..... .###. #...# #...# #...# .###.",
    "p": "..... ..... ####. #...# #...# #...# ####. #.... #....",
    "q": "..... ..... .#### #...# #...# #...# .#### ....# ....#",
    "r": "..... ..... #.##. ##..# #.... #.... #....",
    "s": "..... ..... .###. #.... .###. ....# ####.",
    "t": ".#... .#... ####. .#... .#... .#..# ..##.",
    "u": "..... ..... #...# #...# #...# #..## .##.#",
    "v": "..... ..... #...# #...# #...# .#.#. ..#..",
    "w": "..... ..... #...# #...# #.#.# #.#.# .#.#.",
    "x": "..... ..... #...# .#.#. ..#.. .#.#. #...#",
    "y": "..... ..... #...# #...# #...# #...# .#### ....# .###.",
    "z": "..... ..... ##### ...#. ..#.. .#... #####",
    "{": "...#. ..#.. ..#.. .#... ..#.. ..#.. ...#.",
    "|": "..#.. ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "}": ".#... ..#.. ..#.. ...#. ..#.. ..#.. .#...",
    "~": "..... ..... .#... #.#.# ...#.",
    # G2 symbols (PROTOCOL.md §12)
    "£": "..##. .#..# .#... ###.. .#... .#... #####",
    "§": ".###. #.... .###. #...# .###. ....# .###.",
    "←": "..... ..#.. .#... ##### .#... ..#..",
    "→": "..... ..#.. ...#. ##### ...#. ..#..",
    "↓": "..#.. ..#.. ..#.. ..#.. #.#.# .###. ..#..",
    "°": ".##.. #..#. #..#. .##..",
    "±": "..#.. ..#.. ##### ..#.. ..#.. ..... #####",
    "÷": "..... ..#.. ..... ##### ..... ..#..",
    "Œ": ".#### #.#.. #.#.. #.### #.#.. #.#.. .####",
    "œ": "..... ..... .#.#. #.#.# #.### #.#.. .#.##",
    "ß": ".##.. #..#. #..#. #.#.. #..#. #...# #.##.",
    # Base for accented i (the dot gives way to the accent)
    "ı": "..... ..... .##.. ..#.. ..#.. ..#.. .###.",
    # SUB (0x1A): the error symbol, an inverse question mark in a solid block
    "�": "##### #...# ###.# ##.## ##.## ##### ##.## #####",
}

# Shown for any character the font does not have: a hollow box.
FALLBACK = "##### #...# #...# #...# #...# #...# #####"

# Accent overlays by Unicode combining mark: (first row, row tokens). Accents above sit in
# rows 0-1; the cedilla sits below, in rows 8-9. "above" says whether a capital must be squeezed.
ACCENTS = {
    "grave":      (0, ".#... ..#..", True),
    "acute":      (0, "...#. ..#..", True),
    "circumflex": (0, "..#.. .#.#.", True),
    "diaeresis":  (1, ".#.#.",       True),
    "cedilla":    (8, "..#.. .##..", False),
}
# An accented capital drops this row (its second) and moves the rows above it down by one.
SQUEEZE_ROW = 2
# fmt: on

COMBINING = {
    "grave": "̀",
    "acute": "́",
    "circumflex": "̂",
    "diaeresis": "̈",
    "cedilla": "̧",
}


def rows_from_tokens(tokens: str, first_row: int = 1) -> list[int]:
    rows = [0] * HEIGHT
    for i, token in enumerate(tokens.split()):
        if len(token) > WIDTH - 2 or set(token) - {"#", "."}:
            raise ValueError(f"bad row token {token!r}")
        row = first_row + i
        if row >= HEIGHT:
            raise ValueError(f"too many rows in {tokens!r}")
        bits = token.ljust(WIDTH - 1, ".")  # columns 1..7
        rows[row] = int("0" + bits.replace("#", "1").replace(".", "0"), 2)
    return rows


def to_hex(rows: list[int]) -> list[str]:
    return [f"{r:02x}" for r in rows]


def build() -> dict:
    glyphs = {ch: to_hex(rows_from_tokens(spec)) for ch, spec in GLYPHS.items()}
    missing = [chr(c) for c in range(0x20, 0x7F) if chr(c) not in glyphs]
    if missing:
        raise SystemExit(f"font is missing printable ASCII: {missing}")
    accents = {
        COMBINING[name]: {
            "rows": to_hex(rows_from_tokens(tokens, first_row=row)),
            "above": above,
        }
        for name, (row, tokens, above) in ACCENTS.items()
    }
    return {
        "format": "minitel-studio-font",
        "version": 1,
        "width": WIDTH,
        "height": HEIGHT,
        "notes": "Original design for Minitel Studio (MIT). Generated by tools/make_font.py. "
        "Each glyph is HEIGHT rows of hex; the most significant bit is the leftmost pixel.",
        "glyphs": glyphs,
        "accents": accents,
        "dotless_i": "ı",
        "squeeze_row": SQUEEZE_ROW,
        "fallback": to_hex(rows_from_tokens(FALLBACK)),
    }


def main() -> None:
    font = build()
    text = json.dumps(font, ensure_ascii=False, indent=1) + "\n"
    OUT.write_text(text, encoding="utf-8", newline="\n")  # LF on every OS (.gitattributes)
    print(f"wrote {OUT} ({len(font['glyphs'])} glyphs)")


if __name__ == "__main__":
    main()
