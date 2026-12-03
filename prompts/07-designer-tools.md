# Phase 7: Designer tools and region editor

---

Read `CLAUDE.md`, `docs/ARCHITECTURE.md` §4.7 and the current designer code. Plan mode first.

## Deliverables

### Undo/redo (`js/history.js`)
Command-based or snapshot-diff (your choice; log it in DECISIONS.md) with a history of at least 200
steps. Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z. Each brush stroke or typing burst is one step.

### Selection tool
- Rectangle select on cells.
- Move by dragging, copy/cut/paste (an internal clipboard plus JSON on the system clipboard), and delete.
- Flip horizontally/vertically for mosaic selections (mirror the sub-pixels correctly).
- "Fill selection with the current attributes".

### Shape tools on the 80 × 72 mosaic grid
- Line, rectangle (outline or filled), ellipse (outline or filled).
- Show a live preview while dragging; Shift constrains.

### Flood fill
On the mosaic pixel grid, and an attribute fill on cells (Alt).

### Region tool (input/output fields)
- Drag along a row to create a region.
- A side panel edits the name (validated identifier), kind (input/output), length, default value, align (output), and an optional `type` hint (text/digits/upper) that `server/fields.py` enforces.
- Regions are drawn as coloured outlines with their names, can be toggled on and off, and cannot overlap.
- Show the region list for the page, and make sure that list stays in sync with `server/fields.py`.

### Validator integration
- Show warnings inline on the canvas as small markers.
- Add "quick fixes" where they are safe, for example "insert delimiter space before this background change" or "move double height off row 1".

### Preview modes
- A "Minitel view" toggle showing exactly `emulate(compile(page))` from the server, versus the edit view.
- An optional "transmission replay" that animates the compiled bytes at 1200-baud speed. This shows how the page draws on the device, which helps with ordering decisions.

### Page templates
New-page templates (blank, title + menu, form), stored as `.mtp.json` in `pages/_templates/`.

## Tests
- Undo/redo correctness through the JS self-test page.
- Region validation tests in Python.
- Round trip: pages made with every tool → save → compile → emulate → equal.

## Acceptance
I can build a full menu page with a mosaic logo, a framed menu and two input fields; use it from a
service with `s.input()`; and everything behaves the same on the virtual and the real Minitel.
Branch `phase-7-tools`, with UI screenshots in the PR.
