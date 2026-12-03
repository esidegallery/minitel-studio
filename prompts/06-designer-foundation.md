# Phase 6: Page designer foundation

---

Read `CLAUDE.md`, `docs/ARCHITECTURE.md` §4.7 and §5, and the existing `renderer.js`. Plan mode first:
propose the front-end module structure, the client-side page model, and how edits flow to the server
(save, preview, compile). Give the UI a distinctive, intentional look that suits a retro French
telematics tool rather than generic defaults, while keeping it practical. If a frontend-design skill
is available, use it.

## Constraints
Plain ES modules, no npm, no bundler, no CDN, and everything served by aiohttp. It must work in
Edge and Chrome on Windows 11. Keep logic that must match the Minitel (compiling, emulating,
validating) in Python, and call it through the API. The JS model only edits cells. It must also work in
Safari and Chrome on macOS. Handle both Ctrl and Cmd for shortcuts, and offer an alternative to right-click
for trackpad users (for example, holding a modifier key erases).

## Deliverables

### Backend `designer/app.py`
`mts designer [--pages DIR] [--port 8370]` opens the browser. API from ARCHITECTURE.md §4.7:
- pages: list, load, save (atomic write), create, duplicate, rename, delete (to a `.trash/` folder);
- `/api/compile` and `/api/preview` (returns emulated screen JSON plus warnings);
- `/api/import-vdt` (upload);
- `/api/export/{name}.vdt|.wav|.png`;
- `/api/send` (plays through AudioTransport or `mts play` logic; returns progress through a WebSocket or SSE);
- `/api/font`, `/api/config`.

### Front-end layout
- Left: a **tool palette**: select, text, mosaic brush, eraser, eyedropper. Phase 7 adds more; leave slots.
- Centre: the **canvas**, using the shared renderer:
  - zoom 2–5×;
  - toggleable grid with row/column rulers (rows 1–24, cols 1–40);
  - a hover readout of row, col, mosaic x/y and cell attributes;
  - row 0 drawn greyed out and not editable.
- Right: an **attribute panel**:
  - foreground/background swatches in **grey-brightness order**, labelled with the colour name and grey %;
  - blink, inverse, underline/separated, conceal, size.
  Below that, a **character palette** with tabs for G0, G1 (all 64 mosaics as clickable tiles) and G2 (accents and symbols).
- Top bar: page selector, New/Save/Duplicate, an import `.vdt` button, export buttons, **greyscale toggle (on by default)**, and a "Send to Minitel" button.
- Status bar: compiled size, seconds at 1200 baud, warning count. Debounced preview after edits.

### Tools in this phase
- **Text tool:**
  - click to place a caret; typing writes G0 cells with the current attributes;
  - arrows move, Backspace and Delete work, Enter goes to the next row at the starting column;
  - accented characters typed on the PC keyboard are accepted if the profile supports them, otherwise flagged.
- **Mosaic brush:** paints 2 × 3 sub-cell pixels on the 80 × 72 grid. Left-click draws, right-click erases, and dragging draws lines between samples (Bresenham). Painting into a text cell converts it to a mosaic cell.
- **Eraser:** resets cells to default.
- **Eyedropper:** picks up attributes, or the character too with Alt held.
- Character palette click: stamps the chosen character at the cursor or selection.

### Shared
- A **warnings panel** listing validator warnings; clicking one jumps to and highlights the cell.
- Autosave of a draft to `localStorage` (wrapped in try/catch) plus explicit Save to disk. Warn when leaving with unsaved changes.
- Keyboard shortcuts with a help overlay (`?`).

## Tests
- API tests with aiohttp's test client: save/load round trip, compile, preview, import.
- A small JS self-test page `/selftest` that exercises the model functions, with results visible in the browser.
- **Visual check:** use `mts render` on pages edited through the API and look at the PNGs.

## Acceptance
Hardware milestone E: I draw a page in the designer, press "Send to Minitel" and see it on the
device, matching the greyscale preview. Branch `phase-6-designer`. The PR includes screenshots of the UI.
