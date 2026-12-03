# Phase 1: Videotex core and emulator

---

Read `CLAUDE.md`, `docs/ARCHITECTURE.md` (§3, §4.1, §4.2) and `docs/PROTOCOL.md` (§6–§13, §16).
Implement the protocol vocabulary and a Videotex interpreter, with no audio yet. Use plan mode first:
show me your plan for the `Cell` / `Screen` design and the interpreter state machine before coding.

## Deliverables

### `videotex/codes.py`
Every constant from PROTOCOL.md as named constants or IntEnums:
- C0;
- ESC attribute codes;
- colours (with a `GREY_ORDER` tuple and grey percentages);
- function keys (`Key` enum with SEP codes);
- SS2 table (accent and symbol ↔ code), PRO codes.
Each block gets a comment citing the PROTOCOL.md section and confidence tag.

### `videotex/charsets.py`
- G1 mapping: `mosaic_code(bits6) -> int` and `mosaic_bits(code) -> int`, using the block layout in §12
  (bottom-right = 0x40).
- Unicode ↔ G0/G2: `encode_text("Café £3")` → bytes using SS2 sequences, and the reverse.
- Unicode sextant (U+1FB00 block) mapping for text rendering of mosaics.

### `videotex/builder.py`
A fluent `Builder` with:
- `clear()`, `home()`, `pos(row, col)`;
- `fg()`, `bg()`, `blink()`, `inverse()`, `underline()`, `conceal()`, `size()`;
- `g0()` / `g1()`, `text()`, `mosaic(bits)`, `rep(n)` (chaining above 63);
- `cursor(on)`, `beep()`, `raw()`, `bytes()`.
It validates ranges (row 0–24, col 1–40).

### `videotex/keyboard.py`
An incremental `KeyboardParser.feed(bytes) -> list[Event]` producing:
- `Char`;
- `FunctionKey(Key)`;
- `Accented` (an SS2 accent followed by a letter gives the composed Unicode character);
- `ProtocolReply` (SOH…EOT, PRO2/PRO3 replies);
- `Unknown`.
It must handle a sequence split across any byte boundary. Test this exhaustively by splitting
every test stream at every position.

### `emulator/`
- `Cell` dataclass, **shared with the future page model**: `ch, mode('t'|'m'|'_'), fg, bg, blink,
  inverse, underline, conceal, size`. Make it frozen/hashable or provide a fast equality.
- `Screen`: rows 0–24 × cols 1–40, cursor, visible flag, current attribute state, latched serial attributes.
- `Interpreter.feed(data)` implements:
  - all C0 codes in §7;
  - US addressing (§8, including the attribute reset; tag it [C/D] in a comment);
  - ESC attributes (§9);
  - **serial attributes with delimiters** (§10, exactly as written, including "the first space counts" and the G1 differences);
  - REP (§11);
  - SO/SI/SS2;
  - double height/width/size anchored bottom-left and extending up and right (§16);
  - wrap at column 40;
  - FF/RS/CAN.
  Unknown ESC or PRO sequences are consumed and ignored, and a warning is logged.
- `render_text(screen, grey=False) -> str`: 24 lines (optionally including row 0). Mosaics as sextants.
  An optional ANSI-colour mode for terminals.
- `render_png(screen, path, scale=2, grey=True, show_row0=False)`:
  - a minimal PNG writer with `zlib` and `struct`, no Pillow;
  - cell 8 × 10 px; mosaic blocks 4 px wide and 3/4/3 px tall;
  - separated mosaics drawn with a 1 px gap;
  - double sizes scaled;
  - inverse, underline and conceal handled.
- `assets/font_g0.json`: create an **original** 8 × 10 bitmap font for 0x20–0x7E in a clean
  terminal style (glyphs about 5 × 7 to 6 × 8 inside the cell). Accented letters are composed from
  base letters plus small accent glyphs. Store it as rows of hex. Write a small script
  `tools/font_preview.py` that renders the whole font to PNG, and **look at the PNG** to check
  legibility before you finish.

### CLI
`mts render FILE.vdt -o out.png [--grey/--colour] [--text]` renders a `.vdt` through the emulator.

## Tests
- Builder output bytes for known sequences, including the STUM examples `1F 45 59 41` and `20 12 4A`.
- Interpreter tests for every control code and attribute. Serial-attribute delimiter cases:
  - text bg change followed by a space;
  - text bg change with no space (no change);
  - G1 bg change, which applies immediately;
  - double height on row 1 (ignored).
- Round trip: `Builder` scripts → interpreter → expected `Screen` cells.
- Add a small set of hand-made `.vdt` test pages in `tests/data/` covering text, every colour, all
  64 mosaics, accents and sizes. Render each to PNG in `docs/screenshots/` and inspect them.

## Acceptance
`pytest` green on Windows and Linux; screenshots look right to you, and you say what you checked;
DECISIONS.md updated. Branch `phase-1-videotex`, PR with summary.
