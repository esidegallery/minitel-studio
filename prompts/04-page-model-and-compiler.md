# Phase 4: Page model, `.mtp.json`, compiler, validator, `.vdt` import

---

Read `CLAUDE.md`, `docs/ARCHITECTURE.md` §4.3 and §5, `docs/PROTOCOL.md` §8–§12 and §16, and
`docs/HARDWARE.md` plus `profiles/` for which features the real device supports. Plan mode first:
describe the compiler's encoding strategy and how you'll keep it both correct and small.

## Deliverables

### `page/model.py`
`Page` = 24 × 40 grid of the **same `Cell` type as the emulator** (rows 1–24), plus `regions`
(input/output), `page` options and `meta`. Provide:
- convenience editing methods (`set_text`, `set_mosaic_pixel(x, y)` on the 80 × 72 grid, `fill_rect`, `copy`/`paste` of rectangles);
- `to_screen()`.

### `page/io.py`
Load and save `.mtp.json` exactly as in ARCHITECTURE.md §5 (row-string layers):
- strict validation with helpful error messages (row/col);
- a `version` field with a migration hook;
- stable, pretty output (one row string per line) so diffs stay readable.

### `page/compiler.py`
`compile_page(page, profile=None) -> CompileResult(data: bytes, size, seconds_at_1200, warnings)`.
- Correctness first. It must satisfy `emulate(compile(p)).cells == p.cells` for every valid page.
- Strategy (refine and document it in DECISIONS.md):
  - FF or not, per the page options;
  - row-major emission;
  - US positioning at the start of each non-blank run;
  - attribute deltas only;
  - REP for runs of 3+ identical cells;
  - skip trailing default cells;
  - G0/G1 switching;
  - serial attributes placed before their delimiter;
  - double-size cells emitted at their anchor with the covered cells skipped.
- Size optimisation: try at least two strategies per row (for example "continue writing through
  blanks" vs "US-jump over blanks") and keep the shorter. Report bytes and seconds.
- `compile_dynamic(page, values)`: the static bytes (cached by page hash), followed by positioned
  output-region text. Each region uses the attributes of its first cell, pads or truncates to its
  length, and aligns as configured.
- Profile support: if the device profile says a feature is unsupported, emit a warning (do not silently drop it).

### `page/validator.py`
Structured warnings `{code, row, col, message, severity}` for at least:
- serial-attribute change with no delimiter;
- double height on row 1 or double width at col 40;
- overlapping regions, regions out of bounds, regions overlapping double-size cells;
- content in row 0;
- features unsupported by the profile;
- page above a time budget (default 10 s).

### `page/importer.py`
`.vdt` → Page through the emulator. Report anything lossy, for example cursor-dependent effects or row 0 content.

### CLI
- `mts compile page.mtp.json -o page.vdt`;
- `mts render page.mtp.json -o page.png`;
- `mts import-vdt in.vdt -o page.mtp.json`.
`mts wav` and `mts play` now accept `.mtp.json` too.

### Example pages in `pages/`
`home.mtp.json` (a title in double size, a mosaic logo, a menu, an input region), `greet.mtp.json`
(an output region `name`), and `test-card.mtp.json`. Render all three to PNG and look at them.

## Tests
- **Property-based round trip** (handwritten random generator, no hypothesis dependency):
  thousands of random *valid* pages give `emulate(compile(p)) == p`. Constrain the generator to
  respect delimiter rules, or repair pages with the validator's fixer.
- Golden byte tests for small pages.
- Size regression: record the compiled sizes of the example pages and fail if they grow by more than 5 %.
- io: load → save → identical text.

## Acceptance
Hardware milestone C: `mts play pages/home.mtp.json` looks on the Minitel like `mts render` does on
the PC. Note any differences in HARDWARE.md. Branch `phase-4-pages`.
