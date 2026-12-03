# Hand-made Videotex test pages

Raw `.vdt` byte streams, written by [`tools/make_test_pages.py`](../../tools/make_test_pages.py)
from explicit bytes (not the Builder), so they test the emulator independently. Each page labels
what you should see. Screenshots are in [`docs/screenshots/`](../../docs/screenshots/).

| Page | Checks |
|---|---|
| `attributes.vdt` | 8 foreground greys on black and on white, background zones, blink, inverse, lining, conceal, the four sizes, colours across SO/SI, reset after US |
| `delimiters.vdt` | bg + space; bg without a space; bg in G1; no recolouring to the right; zone ends at the end of a row and on LF (then a space re-applies the latched bg, [D]); lining and conceal need a space |
| `mosaics.vdt` | all 64 mosaics joined and separated, the six single blocks (0x40 is bottom-right), G1 capitals, DEL as a full block, REP in G1, foreground greys |
| `cursor.vdt` | BS, HT, LF, VT, CR, REP, CAN, DEL in G0, the US digit form, wrap at column 40, row 0 (no wrap, LF returns), SUB, ignored sequences, an ESC cut short by LF, page wrap from row 24 column 40 to row 1 column 1. Render with `--row0` |
| `double_size.vdt` | double height ignored on row 1; double size overwritten on a covered cell, on the anchor, and by an overlapping big character; tall and wide partly overwritten; double width at column 40; double size at column 40; CAN through big characters |
| `charsets.vdt` | all of G0, lower against upper case, the characters that may not be ASCII on a Minitel 1, G2 accents and symbols, an accent with no composed form, SUB, tall accented text |

After changing a page, the interpreter, the renderer or the font:

```powershell
python tools/make_test_pages.py
python tools/make_screenshots.py
```

then look at the images. `tests/test_pages.py` fails while the committed files are out of date.

In Phase 2 the same files can be played to the real Minitel (`mts play`) and compared with the
screenshots. Differences go in `docs/HARDWARE.md`.
