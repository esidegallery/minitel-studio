// The page editor: tools, palettes, undo, files, and sending to the emulator and the Minitel.
// The page model and its rules are in model.js; drawing is in renderer.js (shared with the
// Virtual Minitel). Everything protocol-related comes from /api/spec.

import {
  MODE_COVERED,
  MODE_MOSAIC,
  MODE_TEXT,
  anchorOffset,
  blinkingCells,
  cellsFromLayers,
  mosaicBits,
  mosaicChar,
  palette,
  renderCell,
  renderCells,
} from "./renderer.js";
import { Page, delimiterZone, isDelimiter, makeCell, sameCell, sameZone, zoneOf } from "./model.js";
import { blinkHidden, onBlink } from "./blink.js";
import { chooseAxis, linePoints, lockToAxis } from "./lines.js";
import { canShow, layoutPaste, pasteNotice } from "./paste.js";
import { isMacPlatform, isTraceKey, keyLabel, TRACE_KEY, toolForKey, toolTitle } from "./shortcuts.js";
import { isTraceImage, traceGeometry } from "./trace.js";

const $ = (id) => document.getElementById(id);
const UNDO_LIMIT = 200;
const COMPILE_DELAY_MS = 250;
const STATUS_POLL_MS = 700;
const ROW0_LABEL = "row 0: the Minitel's status row (not part of the page)";
const FULL_BLOCK = 63; // mosaic bits: every block set
const BRUSHES = new Set(["brush", "charbrush"]);
const PASTE_WAIT_MS = 1000; // how long the paste sink keeps focus if no paste comes
const BRUSH_TILE_SCALE = 4;
const WRAP_WORDS_KEY = "minitelStudio.wrapWords"; // localStorage: "0" when "Wrap whole words" is off

const LINE_HINT = " Shift+click draws a line from the last point; Shift+drag keeps to a row or column.";
const HINTS = {
  text: "Click a cell to place the caret, then type or paste (Ctrl/Cmd+V). Arrows move, Home and End go to " +
    "columns 1 and 40, Backspace deletes, Enter starts the next line. A background colour starts at a space: " +
    "the cell before the text takes the colour too.",
  brush: "Draw mosaic pixels (80 × 72). Left button draws, right button or Alt erases." + LINE_HINT,
  charbrush: "Paint whole cells with the brush character. Type a key or click a tile to choose it. " +
    "Left button paints, right button or Alt erases." + LINE_HINT,
  eraser: "Click or drag to clear cells.",
  eyedropper: "Click a cell to copy its colours, attributes and mosaic.",
};

let spec;
let page;
const state = {
  tool: "text",
  fg: 7,
  bg: 0,
  blink: false,
  inverse: false,
  dh: false,
  dw: false,
  separated: false,
  mosaic: null, // selected mosaic char
  brush: null, // the Character brush: {ch, mode}; the full block until one is chosen
  lastPoint: { brush: null, charbrush: null }, // where each brush last painted, for Shift+click
  shift: false, // Shift is held: show the line a Shift+click would draw
  caret: null, // {row, col, startCol}
  wrapWords: true, // paste: wrap at word boundaries ("Wrap whole words"), else exactly at column 40
  // The tracing image: {url, name, width, height} while one is loaded, kept only in this page
  // (an object URL). Never part of the page, so never saved, sent, compiled or exported.
  trace: null,
  traceView: { shown: true, fit: "fit", opacity: 50, blend: "normal" },
  hover: null,
  zoom: 2,
  vmScale: 2,
  vmMoved: false,
  grid: false,
  grey: true,
  warnings: [],
  undo: [],
  redo: [],
  savedVersion: 0,
  version: 0,
  loadedName: null,
  minitel: "idle",
  blinkCells: [], // [row, col] of the page cells that blink, redrawn at each blink
  vmRows: null, // the Virtual Minitel's cells, for its blinking
  vmBlinkCells: [],
};

// --- start ----------------------------------------------------------------------------------

async function start() {
  spec = await getJSON("/api/spec");
  page = new Page(spec);
  state.brush = { ch: mosaicChar(spec, FULL_BLOCK), mode: MODE_MOSAIC };
  state.fg = spec.defaults.fg;
  state.bg = spec.defaults.bg;
  $("st-version").textContent = `v${spec.version}`;
  document.title = `Minitel Studio ${spec.version}`;
  state.wrapWords = readSetting(WRAP_WORDS_KEY) !== "0";
  $("wrap-words").checked = state.wrapWords;
  labelTools();
  buildSwatches();
  buildGlyphPalettes();
  updatePanel(); // paints the swatches and every palette tile, now that they all exist
  bindUi();
  setTool("text");
  resizeCanvas();
  changed(false);
  refreshPageList();
  connectVirtualMinitel();
  pollStatus();
  onBlink(spec, () => {
    blinkEditor();
    blinkVirtualMinitel();
  });
  // Read-only view for the headless-browser tests (tests/test_designer_browser.py) and debugging.
  window.minitelStudio = {
    page: () => page.toDict(),
    caret: () => state.caret && { ...state.caret },
    brush: () => ({ ...state.brush }),
    undoDepth: () => state.undo.length,
    pasteArms: () => pasteArms,
    tool: () => state.tool,
    trace: () => state.trace && { name: state.trace.name, width: state.trace.width,
      height: state.trace.height, ...state.traceView },
  };
}

// --- HTTP -----------------------------------------------------------------------------------

async function request(method, url, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options);
  const type = response.headers.get("Content-Type") || "";
  const data = type.includes("json") ? await response.json() : await response.blob();
  if (!response.ok) throw new Error((data && data.error) || `${response.status} ${response.statusText}`);
  return data;
}
const getJSON = (url) => request("GET", url);
const postJSON = (url, body) => request("POST", url, body);

// --- drawing --------------------------------------------------------------------------------

function paint(canvas, image, scale) {
  const ctx = canvas.getContext("2d");
  blit(ctx, image, 0, 0, scale);
  return ctx;
}

// Draw an image from renderer.js at (x, y), scaled.
function blit(ctx, image, x, y, scale) {
  const off = document.createElement("canvas");
  off.width = image.width;
  off.height = image.height;
  off.getContext("2d").putImageData(new ImageData(image.data, image.width, image.height), 0, 0);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(off, x, y, image.width * scale, image.height * scale);
}

// Restrict drawing to the given cells of an image of screen rows from firstRow, drawn at (x, y).
function clipToCells(ctx, cells, x, y, scale, firstRow) {
  const g = spec.geometry;
  const w = g.cellWidth * scale;
  const h = g.cellHeight * scale;
  ctx.beginPath();
  for (const [r, c] of cells) ctx.rect(x + (c - g.firstCol) * w, y + (r - firstRow) * h, w, h);
  ctx.clip();
}

function cellPixels() {
  const g = spec.geometry;
  return [g.cellWidth * state.zoom, g.cellHeight * state.zoom];
}

function resizeCanvas() {
  const g = spec.geometry;
  for (const canvas of [$("canvas"), $("marks")]) {
    canvas.width = g.cols * g.cellWidth * state.zoom;
    canvas.height = g.rows * g.cellHeight * state.zoom; // row 0 strip + 24 page rows
  }
  layoutTrace();
  draw();
}

function draw() {
  const g = spec.geometry;
  const canvas = $("canvas");
  const [, ch] = cellPixels();
  const ctx = canvas.getContext("2d");
  // Row 0: greyed, not editable.
  ctx.fillStyle = "#3a3d44";
  ctx.fillRect(0, 0, canvas.width, ch);
  ctx.fillStyle = "#8a8f98";
  ctx.font = `${Math.max(9, Math.round(ch * 0.6))}px sans-serif`;
  ctx.textBaseline = "middle";
  ctx.fillText(ROW0_LABEL, 6, ch / 2);
  // The page, drawn exactly as the Minitel would (concealed cells shown, for editing).
  blit(ctx, pageImage(), 0, ch, state.zoom);
  state.blinkCells = blinkingCells(spec, page.cells, g.firstRow);
  drawMarks();
}

function pageImage() {
  return renderCells(spec, page.cells, spec.geometry.firstRow,
    { grey: state.grey, reveal: true, blinkHidden: blinkHidden(spec) });
}

// At each blink, redraw only the cells that blink. The marks are on their own canvas, above.
function blinkEditor() {
  if (!state.blinkCells.length) return;
  const ctx = $("canvas").getContext("2d");
  const [, ch] = cellPixels();
  ctx.save();
  clipToCells(ctx, state.blinkCells, 0, ch, state.zoom, spec.geometry.firstRow);
  blit(ctx, pageImage(), 0, ch, state.zoom);
  ctx.restore();
}

// The grid, warning marks, hover outline, line preview and caret, on the #marks canvas: above
// the page and the tracing image, so they stay visible whatever the image looks like.
function drawMarks() {
  const g = spec.geometry;
  const canvas = $("marks");
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const [cw, ch] = cellPixels();
  if (state.grid) {
    ctx.strokeStyle = "rgba(120, 160, 255, 0.25)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let c = 1; c < g.cols; c++) {
      ctx.moveTo(c * cw + 0.5, ch);
      ctx.lineTo(c * cw + 0.5, canvas.height);
    }
    for (let r = 1; r <= g.lastRow; r++) {
      ctx.moveTo(0, r * ch + 0.5);
      ctx.lineTo(canvas.width, r * ch + 0.5);
    }
    ctx.stroke();
  }
  // Warnings: a red corner on each cell the compiler cannot reproduce exactly.
  ctx.fillStyle = "#ff5a4f";
  for (const w of state.warnings) {
    const x = (w.col - g.firstCol + 1) * cw;
    const y = w.row * ch;
    ctx.beginPath();
    ctx.moveTo(x - Math.max(4, cw / 2), y);
    ctx.lineTo(x, y);
    ctx.lineTo(x, y + Math.max(4, cw / 2));
    ctx.fill();
  }
  if (state.hover && state.tool !== "text") outlineCell(ctx, state.hover.row, state.hover.col, "rgba(255,255,255,0.5)");
  drawLinePreview(ctx);
  if (state.tool === "text" && state.caret) {
    const size = currentSize();
    const w = size & spec.size.doubleWidth ? 2 : 1;
    const h = size & spec.size.doubleHeight ? 2 : 1;
    outlineCell(ctx, state.caret.row - (h - 1), state.caret.col, "#4f8cff", w, h, 2);
  }
}

// While Shift is held over the page with a brush: the line a click would draw.
function drawLinePreview(ctx) {
  const points = linePreview();
  if (!points) return;
  const g = spec.geometry;
  const [cw, ch] = cellPixels();
  ctx.fillStyle = "rgba(79, 140, 255, 0.55)";
  for (const [x, y] of points) {
    if (state.tool === "charbrush") {
      ctx.fillRect((x - g.firstCol) * cw, y * ch, cw, ch);
    } else {
      const heights = spec.mosaic.blockHeights;
      const top = heights.slice(0, y % 3).reduce((a, b) => a + b, 0);
      const row = Math.floor(y / 3) + 1; // +1: below the row 0 strip
      ctx.fillRect(x * spec.mosaic.blockWidth * state.zoom, row * ch + top * state.zoom,
        spec.mosaic.blockWidth * state.zoom, heights[y % 3] * state.zoom);
    }
  }
}

function linePreview() {
  if (stroke || !state.shift || !state.hover || !BRUSHES.has(state.tool)) return null;
  const last = state.lastPoint[state.tool];
  if (!last) return null;
  const here = brushPoint(state.hover);
  return linePoints(last[0], last[1], here[0], here[1]);
}

function outlineCell(ctx, row, col, colour, w = 1, h = 1, width = 1) {
  const [cw, ch] = cellPixels();
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  ctx.strokeRect(
    (col - spec.geometry.firstCol) * cw + width / 2,
    row * ch + width / 2,
    cw * w - width,
    ch * h - width,
  );
}

// --- palettes -------------------------------------------------------------------------------

function buildSwatches() {
  for (const which of ["fg", "bg"]) {
    const box = $(`${which}-swatches`);
    box.textContent = "";
    for (const code of spec.greyOrder) {
      const colour = spec.colours[code];
      const button = document.createElement("button");
      button.className = "swatch";
      button.dataset.code = code;
      button.title = `${colour.name} (${colour.greyPercent}% grey on the Minitel 1)`;
      const chip = document.createElement("i");
      const label = document.createElement("span");
      label.textContent = colour.name;
      button.append(chip, label);
      button.addEventListener("click", () => {
        state[which] = code;
        updatePanel();
      });
      box.append(button);
    }
  }
}

function buildGlyphPalettes() {
  const mosaics = $("mosaics");
  mosaics.textContent = "";
  for (let bits = 0; bits < 64; bits++) {
    const ch = mosaicChar(spec, bits);
    mosaics.append(glyphButton(ch, MODE_MOSAIC, `mosaic ${bits}`, () => {
      if (state.tool === "charbrush") {
        setBrush(ch, MODE_MOSAIC);
        return;
      }
      state.mosaic = ch;
      typeCell(mosaicCell(ch));
      updatePanel();
    }));
  }
  const chars = $("chars");
  chars.textContent = "";
  for (const ch of spec.paletteChars) {
    const button = glyphButton(ch, MODE_TEXT, ch, () => (state.tool === "charbrush" ? setBrush(ch, MODE_TEXT) : typeChar(ch)));
    if (!supported(ch)) {
      button.classList.add("unsupported");
      button.title = unsupportedMessage(ch);
    }
    chars.append(button);
  }
}

// The device profile (PROTOCOL.md §12 [V]): characters this Minitel lacks and shows as "_".
function supported(ch) {
  return !spec.profile.unsupported.includes(ch);
}

function unsupportedMessage(ch) {
  return `${ch} is not on this Minitel (${spec.profile.name}): it shows as ${spec.profile.shownAs}`;
}

function glyphButton(ch, mode, title, onClick) {
  const button = document.createElement("button");
  button.className = "glyph";
  button.title = title;
  button.dataset.ch = ch;
  button.dataset.mode = mode;
  const canvas = document.createElement("canvas");
  const scale = 2;
  canvas.width = spec.geometry.cellWidth * scale;
  canvas.height = spec.geometry.cellHeight * scale;
  button.append(canvas);
  button.addEventListener("click", onClick);
  return button;
}

function redrawGlyphs() {
  for (const button of document.querySelectorAll(".glyph")) {
    const cell = makeCell(spec, {
      ch: button.dataset.ch,
      mode: button.dataset.mode,
      fg: state.fg,
      bg: state.bg,
      underline: state.separated, // lining: separated mosaics, underlined text
    });
    paint(button.querySelector("canvas"), renderCell(spec, cell, { grey: state.grey }), 2);
    const chosen = state.tool === "charbrush"
      ? button.dataset.mode === state.brush.mode && button.dataset.ch === state.brush.ch
      : button.dataset.mode === MODE_MOSAIC && button.dataset.ch === state.mosaic;
    button.classList.toggle("active", chosen);
  }
}

function updatePanel() {
  const colours = palette(spec, state.grey);
  for (const which of ["fg", "bg"]) {
    for (const button of $(`${which}-swatches`).children) {
      const code = Number(button.dataset.code);
      const [r, g, b] = colours[code];
      button.querySelector("i").style.background = `rgb(${r},${g},${b})`;
      button.classList.toggle("active", code === state[which]);
    }
  }
  $("attr-blink").checked = state.blink;
  $("attr-inverse").checked = state.inverse;
  $("attr-dh").checked = state.dh;
  $("attr-dw").checked = state.dw;
  $("attr-separated").checked = state.separated;
  redrawGlyphs();
  drawBrushTile();
  draw();
}

// --- Character brush ------------------------------------------------------------------------

// The cell the Character brush paints: the brush character in the current colours and
// attributes, always single size (lining: separated for a mosaic, underlined for text).
function brushCell() {
  const { ch, mode } = state.brush;
  if (mode === MODE_MOSAIC) return mosaicCell(ch);
  return makeCell(spec, { ...textCell(ch), size: spec.size.normal });
}

function setBrush(ch, mode) {
  if (mode === MODE_TEXT) {
    ch = spec.aliases[ch] ?? ch; // "^" -> "↑" (PROTOCOL.md §12 [V])
    if (!(ch in spec.font.glyphs) || ch === spec.errorGlyph) {
      toast(`The Minitel has no “${ch}”.`);
      return;
    }
  }
  state.brush = { ch, mode };
  updatePanel();
  // Like typing: a character this Minitel lacks (§, ß) is allowed, with the warning; the
  // compiler flags each cell painted with it (DECISIONS.md 2026-12-09).
  if (mode === MODE_TEXT && !canShow(spec, ch)) toast(unsupportedMessage(ch), false, true);
}

function brushName() {
  const { ch, mode } = state.brush;
  if (mode === MODE_MOSAIC) return `mosaic ${mosaicBits(spec, ch.charCodeAt(0))}`;
  return ch === " " ? "space" : `“${ch}”`;
}

function drawBrushTile() {
  const canvas = $("brush-tile");
  canvas.width = spec.geometry.cellWidth * BRUSH_TILE_SCALE;
  canvas.height = spec.geometry.cellHeight * BRUSH_TILE_SCALE;
  paint(canvas, renderCell(spec, brushCell(), { grey: state.grey }), BRUSH_TILE_SCALE);
  $("brush-name").textContent = brushName();
}

// --- tools ----------------------------------------------------------------------------------

// Each tool button's tooltip starts with its shortcut: "Text (Alt+T): …", or "Text (⌥T): …" on a Mac.
function labelTools() {
  const mac = isMacPlatform(navigator.userAgentData?.platform || navigator.platform);
  for (const button of document.querySelectorAll("[data-tool]")) {
    const name = button.querySelector("span").textContent;
    const description = button.title.slice(button.title.indexOf(":") + 1).trim();
    button.title = toolTitle(name, button.dataset.tool, description, mac);
  }
  $("trace-show-label").title = `Show or hide the tracing image (${keyLabel(TRACE_KEY, mac)})`;
}

function setTool(tool) {
  state.tool = tool;
  for (const button of document.querySelectorAll("[data-tool]")) {
    button.classList.toggle("active", button.dataset.tool === tool);
  }
  $("tool-hint").textContent = HINTS[tool];
  const brush = tool === "charbrush";
  $("brush-panel").hidden = !brush;
  $("text-panel").hidden = tool !== "text";
  // The Character brush paints single-size cells: the double-size toggles do not apply.
  for (const id of ["attr-dh", "attr-dw"]) $(id).disabled = brush;
  for (const small of document.querySelectorAll(".palette-action")) {
    small.textContent = brush ? "click to choose the brush" : "click to type at the caret";
  }
  redrawGlyphs();
  draw();
}

function currentSize() {
  return (state.dh ? spec.size.doubleHeight : 0) | (state.dw ? spec.size.doubleWidth : 0);
}

function textCell(ch) {
  return makeCell(spec, {
    ch,
    mode: MODE_TEXT,
    fg: state.fg,
    bg: state.bg,
    blink: state.blink,
    inverse: state.inverse,
    underline: state.separated, // lining: in text, an underline (serial: it starts at a space)
    size: currentSize(),
  });
}

function mosaicCell(ch) {
  return makeCell(spec, {
    ch,
    mode: MODE_MOSAIC,
    fg: state.fg,
    bg: state.bg,
    blink: state.blink,
    underline: state.separated,
  });
}

// One undoable edit. `fn` changes the page; nothing is recorded if it changed nothing.
function edit(fn) {
  const before = page.snapshot();
  fn();
  if (!sameGrid(before, page.cells)) {
    state.undo.push({ cells: before, caret: state.caret && { ...state.caret } });
    if (state.undo.length > UNDO_LIMIT) state.undo.shift();
    state.redo = [];
    changed();
  }
}

// A drag (brush or eraser stroke) is one undo step.
let stroke = null;

function beginStroke() {
  stroke = { before: page.snapshot(), last: null, cells: new Set() };
}

function endStroke() {
  if (!stroke) return;
  if (!sameGrid(stroke.before, page.cells)) {
    state.undo.push({ cells: stroke.before, caret: state.caret && { ...state.caret } });
    if (state.undo.length > UNDO_LIMIT) state.undo.shift();
    state.redo = [];
    changed();
  }
  stroke = null;
}

function sameGrid(a, b) {
  for (let r = 0; r < a.length; r++) {
    for (let c = 0; c < a[r].length; c++) if (a[r][c] !== b[r][c]) return false;
  }
  return true;
}

function undo() {
  const step = state.undo.pop();
  if (!step) return;
  state.redo.push({ cells: page.snapshot(), caret: state.caret && { ...state.caret } });
  page.restore(step.cells);
  state.caret = step.caret;
  changed();
}

function redo() {
  const step = state.redo.pop();
  if (!step) return;
  state.undo.push({ cells: page.snapshot(), caret: state.caret && { ...state.caret } });
  page.restore(step.cells);
  state.caret = step.caret;
  changed();
}

// --- text tool ------------------------------------------------------------------------------

function typeChar(ch) {
  ch = spec.aliases[ch] ?? ch; // "^" gives "↑": 0x5E shows as an up arrow (PROTOCOL.md §12 [V])
  if (!(ch in spec.font.glyphs)) return false;
  typeCell(textCell(ch));
  return true;
}

function typeCell(cell) {
  if (state.tool !== "text") setTool("text");
  if (!state.caret) {
    toast("Click on the page first to place the caret.");
    return;
  }
  const { row, col } = state.caret;
  let written;
  edit(() => {
    written = page.setCell(row, col, cell);
    if (written.mode === MODE_TEXT && written.ch !== " ") leadInSpace(row, col, written);
  });
  if (!written) written = page.get(row, col);
  const step = written.mode === MODE_TEXT && written.size & spec.size.doubleWidth ? 2 : 1;
  state.caret.col = Math.min(spec.geometry.lastCol, col + step);
  draw();
}

// A text cell takes its background (and conceal, underline) from the nearest space or mosaic
// on its left (PROTOCOL.md §10). When that is the cell just before it and it is a space, give the
// space the new zone, so what you see is what the Minitel shows. Otherwise the compiler warns.
function leadInSpace(row, col, cell) {
  const left = page.delimiterLeft(row, col);
  const want = zoneOf(cell);
  if (left === null || sameZone(delimiterZone(page.get(row, left)), want)) return;
  let prev = col - 1;
  while (prev >= spec.geometry.firstCol && page.get(row, prev).mode === MODE_COVERED) prev--;
  if (prev !== left) return;
  const space = page.get(row, left);
  if (space.mode !== MODE_TEXT || !isDelimiter(space)) return;
  page.setCell(row, left, makeCell(spec, {
    ...space,
    bg: cell.bg,
    conceal: cell.conceal,
    underline: cell.underline,
  }));
}

// --- paste ----------------------------------------------------------------------------------

// Ctrl/Cmd+V: the browser pastes only into something editable (Safari, especially), so the key
// moves focus to a hidden textarea; its paste event carries the text, and focus comes back.
let pasteTimer = null;
let pasteArms = 0; // for the browser tests

function armPaste() {
  pasteArms++;
  const sink = $("paste-sink");
  sink.value = "";
  sink.focus({ preventScroll: true });
  clearTimeout(pasteTimer);
  pasteTimer = setTimeout(() => {
    if (document.activeElement === sink) focusPage();
  }, PASTE_WAIT_MS);
}

function onPaste(event) {
  const sink = $("paste-sink");
  if (event.target !== sink && (isTextEntry(event.target) || !$("modal").hidden)) return;
  event.preventDefault();
  clearTimeout(pasteTimer);
  focusPage();
  const text = event.clipboardData ? event.clipboardData.getData("text/plain") : "";
  if (!text) return;
  if (state.tool !== "text" || !state.caret) {
    toast("To paste text, choose the Text tool and click on the page first.");
    return;
  }
  pasteText(text);
}

// Paste at the caret with the current attributes, as one undo step (paste.js does the rest).
function pasteText(text) {
  const { row, col } = state.caret;
  const result = layoutPaste(spec, text, { row, col, wide: state.dw, tall: state.dh, wrapWords: state.wrapWords });
  edit(() => {
    for (const c of result.cells) {
      if (c.box) {
        // An unsupported character: a dotted box, the separated full block, in the current colours.
        page.setCell(c.row, c.col, makeCell(spec, { ...mosaicCell(mosaicChar(spec, FULL_BLOCK)), underline: true }));
        continue;
      }
      const written = page.setCell(c.row, c.col, textCell(c.ch));
      if (written.mode === MODE_TEXT && written.ch !== " ") leadInSpace(c.row, c.col, written);
    }
  });
  state.caret = { row: result.end.row, col: result.end.col, startCol: col };
  draw();
  const notice = pasteNotice(result);
  if (notice) toast(notice, false, true);
}

function backspace(deleteForward) {
  if (!state.caret) return;
  const g = spec.geometry;
  let { row, col } = state.caret;
  if (!deleteForward) {
    if (col <= g.firstCol) return;
    col -= 1;
    while (col > g.firstCol && page.get(row, col).mode === MODE_COVERED) col--;
  }
  edit(() => eraseCell(row, col, true));
  state.caret.col = col;
  draw();
}

// Clear a cell. A covered cell takes its big character with it. With keepZone, the cell becomes
// a space in the old cell's background, so the text after it keeps its colours.
function eraseCell(row, col, keepZone) {
  let cell = page.get(row, col);
  if (cell.mode === MODE_COVERED) {
    const [dr, dc] = anchorOffset(spec, cell.size);
    if (page.inBounds(row + dr, col + dc)) {
      const anchor = page.get(row + dr, col + dc);
      page.setCell(row + dr, col + dc, makeCell(spec, { fg: anchor.fg, bg: anchor.bg }));
    }
    cell = page.get(row, col);
  }
  const blank = keepZone
    ? makeCell(spec, {
      fg: cell.mode === MODE_COVERED ? spec.defaults.fg : cell.fg,
      bg: cell.bg,
      conceal: cell.conceal,
      underline: cell.mode === MODE_TEXT && cell.underline,
    })
    : page.blank;
  if (!sameCell(page.get(row, col), blank)) page.setCell(row, col, blank);
}

function moveCaret(dr, dc) {
  const g = spec.geometry;
  if (!state.caret) state.caret = { row: g.firstRow, col: g.firstCol, startCol: g.firstCol };
  const c = state.caret;
  c.row = Math.max(g.firstRow, Math.min(g.lastRow, c.row + dr));
  c.col = Math.max(g.firstCol, Math.min(g.lastCol, c.col + dc));
  if (dc !== 0) c.startCol = c.col;
  draw();
}

// Home and End: column 1 or column 40 of the caret's row (also where Enter comes back to).
function caretToColumn(col) {
  state.caret.col = col;
  state.caret.startCol = col;
  draw();
}

function newline() {
  if (!state.caret) return;
  const g = spec.geometry;
  const step = state.dh ? 2 : 1;
  state.caret.row = Math.min(g.lastRow, state.caret.row + step);
  state.caret.col = state.caret.startCol;
  draw();
}

// --- pointer --------------------------------------------------------------------------------

// Where the pointer is: the cell, and the mosaic pixel (80 x 72).
function locate(event) {
  const g = spec.geometry;
  const rect = $("canvas").getBoundingClientRect();
  const px = (event.clientX - rect.left) / state.zoom;
  const py = (event.clientY - rect.top) / state.zoom - g.cellHeight; // below the row 0 strip
  const col = Math.floor(px / g.cellWidth) + g.firstCol;
  const row = Math.floor(py / g.cellHeight) + g.firstRow;
  if (px < 0 || py < 0 || !page.inBounds(row, col)) return null;
  const inCell = py - (row - g.firstRow) * g.cellHeight;
  let blockRow = 0;
  let edge = 0;
  for (const h of spec.mosaic.blockHeights) {
    edge += h;
    if (inCell < edge) break;
    blockRow++;
  }
  const mx = Math.min(g.mosaicWidth - 1, Math.floor(px / spec.mosaic.blockWidth));
  const my = (row - g.firstRow) * 3 + Math.min(2, blockRow);
  return { row, col, mx, my };
}

// The point a brush paints: a mosaic pixel [x, y] (80 x 72) for the Mosaic brush, a cell
// [col, row] (40 x 24) for the Character brush.
function brushPoint(at) {
  return state.tool === "brush" ? [at.mx, at.my] : [at.col, at.row];
}

function paintPoint([x, y], on) {
  if (state.tool === "brush") {
    page.setMosaicPixel(x, y, on, on ? state.fg : null, on ? state.bg : null, on ? state.blink : null);
  } else if (on) {
    const written = page.setCell(y, x, brushCell());
    if (written.mode === MODE_TEXT && written.ch !== " ") leadInSpace(y, x, written);
  } else {
    eraseCell(y, x, false);
  }
}

// Bresenham between two points, so fast strokes leave no gaps and Shift+click draws a line.
function paintLine(from, to, on) {
  for (const point of linePoints(from[0], from[1], to[0], to[1])) paintPoint(point, on);
}

function pointerDown(event) {
  const at = locate(event);
  if (!at) return;
  $("canvas-wrap").focus();
  if (state.tool === "text") {
    state.caret = { row: at.row, col: at.col, startCol: at.col };
    draw();
    return;
  }
  if (state.tool === "eyedropper") {
    pick(at.row, at.col, event.altKey);
    return;
  }
  event.preventDefault();
  $("canvas").setPointerCapture(event.pointerId);
  beginStroke();
  if (BRUSHES.has(state.tool)) {
    // One stroke, one undo step. Right button or Alt erases, for the whole stroke. With Shift,
    // the click draws a line from the last point, and the drag keeps to one row or column.
    stroke.on = !(event.button === 2 || event.altKey);
    const here = brushPoint(at);
    const last = state.lastPoint[state.tool];
    if (event.shiftKey) {
      stroke.anchor = here;
      stroke.axis = null;
      paintLine(last || here, here, stroke.on);
    } else {
      paintPoint(here, stroke.on);
    }
    stroke.last = here;
    state.lastPoint[state.tool] = here;
    draw();
    return;
  }
  strokeAt(at, event);
}

function strokeAt(at, event) {
  if (BRUSHES.has(state.tool)) {
    let here = brushPoint(at);
    if (stroke.anchor) {
      // Shift+drag: the first movement decides the axis; the stroke then keeps to it.
      stroke.axis = stroke.axis || chooseAxis(stroke.anchor, here);
      here = lockToAxis(stroke.anchor, here, stroke.axis);
    }
    if (here[0] === stroke.last[0] && here[1] === stroke.last[1]) return;
    paintLine(stroke.last, here, stroke.on);
    stroke.last = here;
    state.lastPoint[state.tool] = here;
  } else if (state.tool === "eraser") {
    const key = `${at.row},${at.col}`;
    if (!stroke.cells.has(key)) {
      stroke.cells.add(key);
      eraseCell(at.row, at.col, false);
    }
  }
  draw();
}

function pointerMove(event) {
  const at = locate(event);
  state.hover = at;
  state.shift = event.shiftKey;
  $("hover").textContent = at
    ? `row ${at.row}, column ${at.col}` + (state.tool === "brush" ? ` · pixel ${at.mx}, ${at.my}` : "")
    : "";
  if (stroke && at && event.buttons) strokeAt(at, event);
  else drawMarks(); // only the hover outline and line preview move
}

// Copy a cell's colours and attributes. With Alt, also take its character as the Character
// brush, and switch to that tool.
function pick(row, col, asBrush = false) {
  let cell = page.get(row, col);
  if (cell.mode === MODE_COVERED) {
    const [dr, dc] = anchorOffset(spec, cell.size);
    if (page.inBounds(row + dr, col + dc)) cell = page.get(row + dr, col + dc);
  }
  state.fg = cell.fg;
  state.bg = cell.bg;
  state.blink = cell.blink;
  state.separated = cell.underline;
  if (cell.mode === MODE_MOSAIC) {
    state.mosaic = cell.ch;
  } else {
    state.inverse = cell.inverse;
    state.dh = !!(cell.size & spec.size.doubleHeight);
    state.dw = !!(cell.size & spec.size.doubleWidth);
  }
  const colours = `${spec.colours[cell.fg].name} on ${spec.colours[cell.bg].name}`;
  if (asBrush && cell.mode !== MODE_COVERED) {
    state.brush = { ch: spec.aliases[cell.ch] ?? cell.ch, mode: cell.mode };
    setTool("charbrush");
    updatePanel();
    toast(`Brush: ${brushName()}, ${colours}.`);
    return;
  }
  updatePanel();
  toast(`Picked ${colours}.`);
}

// --- keyboard -------------------------------------------------------------------------------

// Keyboard focus belongs to the page. A click on any control (a swatch, a checkbox, a tool, a
// palette tile, a button) hands focus back to the canvas, so typing carries on at the caret and
// Space or Enter never clicks the control again. The page-name box is the one exception: it keeps
// focus while it is being edited. A select gets focus back once a choice is made.
const NON_TEXT_INPUTS = new Set(["checkbox", "radio", "button", "submit", "reset", "file", "range", "color"]);

function isTextEntry(el) {
  return !!el && (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && !NON_TEXT_INPUTS.has(el.type)));
}

function focusPage() {
  $("canvas-wrap").focus({ preventScroll: true });
}

function returnFocusAfterClick(event) {
  const el = event.target instanceof Element ? event.target.closest("button, input, label, select") : null;
  if (!el || el.closest("#modal") || el.tagName === "SELECT" || isTextEntry(el)) return;
  if (el.tagName === "INPUT" && el.type === "file") return;
  focusPage();
}

// A control can still hold focus (a click that slid off it, or Tab). Keys that type go to the page
// when the caret is placed, unless the control was reached with the keyboard (:focus-visible), in
// which case Space and Enter work it as usual.
function keyForPage(target) {
  if (!target || target === document.body || target.id === "canvas-wrap") return true;
  if (isTextEntry(target) || target.closest("#modal")) return false;
  let keyboardFocus = false;
  try {
    keyboardFocus = target.matches(":focus-visible");
  } catch {
    keyboardFocus = false;
  }
  return !keyboardFocus && ((state.tool === "text" && !!state.caret) || state.tool === "charbrush");
}

function keyDown(event) {
  const target = event.target;
  // Alt+letter (⌥+letter on a Mac) chooses a tool, whatever has focus, except the page name
  // (and an open dialog). It never types, never changes the Character brush, and the browser
  // must not act on it either (Alt+E and Alt+F open Edge's and Chrome's menu).
  const shortcut = toolForKey(event);
  if (shortcut) {
    if (target === $("page-name") || !$("modal").hidden) return;
    event.preventDefault();
    if (state.tool !== shortcut) setTool(shortcut);
    if (target !== $("canvas-wrap")) focusPage();
    return;
  }
  // Alt+O (⌥O) shows or hides the tracing image, by the same rules.
  if (isTraceKey(event)) {
    if (target === $("page-name") || !$("modal").hidden) return;
    event.preventDefault();
    toggleTrace();
    if (target !== $("canvas-wrap")) focusPage();
    return;
  }
  const typing = !keyForPage(target);
  const mod = event.ctrlKey || event.metaKey;
  const key = event.key;
  if (key === "Shift" && !state.shift) {
    state.shift = true; // show the Shift+click line
    drawMarks();
  }
  if (mod && !event.altKey) {
    const lower = key.toLowerCase();
    if (lower === "z" && !isTextEntry(target)) {
      event.preventDefault();
      if (event.shiftKey) redo();
      else undo();
    } else if (lower === "y" && !isTextEntry(target)) {
      event.preventDefault();
      redo();
    } else if (lower === "s") {
      event.preventDefault();
      save();
    } else if (lower === "v" && !isTextEntry(target) && $("modal").hidden) {
      armPaste(); // not prevented: the browser pastes into the hidden textarea (onPaste)
    }
    return;
  }
  if (typing || !$("modal").hidden) return;
  if (target !== $("canvas-wrap")) focusPage(); // the key-up then reaches the page, not the control
  if (state.tool === "charbrush" && key.length === 1) {
    setBrush(key, MODE_TEXT); // a key chooses the brush character (Option+key on a Mac too)
    event.preventDefault();
    return;
  }
  if (state.tool !== "text" || !state.caret) {
    if (key.startsWith("Arrow") && state.tool === "text") {
      moveCaret(0, 0);
      event.preventDefault();
    }
    return;
  }
  switch (key) {
    case "ArrowLeft": moveCaret(0, -1); break;
    case "ArrowRight": moveCaret(0, 1); break;
    case "ArrowUp": moveCaret(-1, 0); break;
    case "ArrowDown": moveCaret(1, 0); break;
    case "Home": caretToColumn(spec.geometry.firstCol); break;
    case "End": caretToColumn(spec.geometry.lastCol); break;
    case "Backspace": backspace(false); break;
    case "Delete": backspace(true); break;
    case "Enter": newline(); break;
    case "Escape": state.caret = null; draw(); break;
    default:
      if (key.length === 1 && !event.altKey) {
        if (!typeChar(key)) toast(`The Minitel has no “${key}”.`);
      } else if (key.length === 1 && event.altKey) {
        // Option+key on a Mac types characters such as é or ç: accept them when we can show them.
        if (!typeChar(key)) return;
      } else {
        return;
      }
  }
  event.preventDefault();
}

// --- files ----------------------------------------------------------------------------------

function changed(dirty = true) {
  if (dirty) state.version++;
  draw();
  scheduleCompile();
}

function isDirty() {
  return state.version !== state.savedVersion;
}

function pageDict() {
  page.name = $("page-name").value.trim() || "untitled";
  return page.toDict();
}

let compileTimer = null;
function scheduleCompile() {
  clearTimeout(compileTimer);
  compileTimer = setTimeout(compileNow, COMPILE_DELAY_MS);
}

async function compileNow() {
  try {
    const result = await postJSON("/api/compile", pageDict());
    $("st-size").textContent = `${result.size} bytes · ${result.seconds.toFixed(1)} s at 1200 baud`;
    state.warnings = result.warnings;
    const button = $("st-warnings");
    button.hidden = result.warnings.length === 0;
    button.textContent = `${result.warnings.length} warning${result.warnings.length === 1 ? "" : "s"}`;
    renderWarnings();
    draw();
    return result;
  } catch (e) {
    $("st-size").textContent = `cannot compile: ${e.message}`;
    return null;
  }
}

function renderWarnings() {
  const box = $("warnings");
  box.textContent = "";
  for (const w of state.warnings) {
    const line = document.createElement("div");
    line.textContent = `Row ${w.row}, column ${w.col}: ${w.message}`;
    line.addEventListener("click", () => {
      setTool("text");
      state.caret = { row: w.row, col: w.col, startCol: w.col };
      box.hidden = true;
      draw();
    });
    box.append(line);
  }
  if (!state.warnings.length) box.hidden = true;
}

function loadPage(data, loadedName) {
  clearTrace(); // New, Load and Upload start without a tracing image
  page = Page.fromDict(spec, data);
  $("page-name").value = page.name;
  state.loadedName = loadedName;
  state.undo = [];
  state.redo = [];
  state.caret = null;
  state.version++;
  state.savedVersion = state.version;
  changed(false);
}

function confirmDiscard() {
  return !isDirty() || window.confirm("This page has unsaved changes. Discard them?");
}

async function save() {
  const name = $("page-name").value.trim();
  if (!name) {
    toast("Give the page a name first.", true);
    return;
  }
  try {
    const list = await getJSON("/api/pages");
    if (name !== state.loadedName && list.pages.some((p) => p.name === name)) {
      if (!window.confirm(`A page called “${name}” already exists. Replace it?`)) return;
    }
    const result = await request("PUT", `/api/pages/${encodeURIComponent(name)}`, pageDict());
    state.loadedName = result.name;
    state.savedVersion = state.version;
    toast(`Saved to ${result.path}`);
    refreshPageList();
  } catch (e) {
    toast(`Not saved: ${e.message}`, true);
  }
}

async function refreshPageList() {
  try {
    const list = await getJSON("/api/pages");
    const select = $("load-select");
    select.textContent = "";
    const head = document.createElement("option");
    head.value = "";
    head.textContent = list.pages.length ? "Load…" : "Load… (no pages yet)";
    select.append(head);
    for (const p of list.pages) {
      const option = document.createElement("option");
      option.value = p.name;
      option.textContent = p.name;
      select.append(option);
    }
    select.title = `Pages folder: ${list.folder}`;
  } catch (e) {
    toast(`Cannot list pages: ${e.message}`, true);
  }
}

async function loadFromFolder(name) {
  if (!name || !confirmDiscard()) return;
  try {
    loadPage(await getJSON(`/api/pages/${encodeURIComponent(name)}`), name);
    toast(`Loaded ${name}`);
  } catch (e) {
    toast(`Cannot load ${name}: ${e.message}`, true);
  }
}

function download(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function safeFileName() {
  return ($("page-name").value.trim() || "untitled").replace(/[\\/:*?"<>|]/g, "_");
}

async function downloadPage() {
  try {
    const data = await postJSON("/api/validate", pageDict());
    const text = JSON.stringify(data, null, 2) + "\n";
    download(new Blob([text], { type: "application/json" }), `${safeFileName()}${spec.format.suffix}`);
  } catch (e) {
    toast(`Cannot download: ${e.message}`, true);
  }
}

async function uploadPage(file) {
  if (!file || !confirmDiscard()) return;
  try {
    const data = JSON.parse(await file.text());
    loadPage(await postJSON("/api/validate", data), null);
    toast(`Opened ${file.name}`);
  } catch (e) {
    toast(`Cannot open ${file.name}: ${e.message}`, true);
  }
}

async function exportVdt() {
  try {
    const blob = await request("POST", "/api/export.vdt", pageDict());
    download(blob, `${safeFileName()}.vdt`);
  } catch (e) {
    toast(`Cannot export: ${e.message}`, true);
  }
}

// --- tracing image --------------------------------------------------------------------------

// Show an image file over the page, to draw over. It stays in this browser tab: an object URL,
// never uploaded, saved or part of the page.
function loadTrace(file) {
  if (!file) return;
  if (!isTraceImage(file.type, file.name)) {
    toast(`${file.name} is not a PNG, JPEG, GIF or WebP image.`, true);
    return;
  }
  const url = URL.createObjectURL(file);
  const probe = new Image();
  probe.onload = () => {
    clearTrace();
    state.trace = { url, name: file.name, width: probe.naturalWidth, height: probe.naturalHeight };
    state.traceView.shown = true;
    $("trace-img").src = url;
    $("trace-panel").open = true;
    updateTraceUi();
    layoutTrace();
  };
  probe.onerror = () => {
    URL.revokeObjectURL(url);
    toast(`Cannot show ${file.name}: the image cannot be read.`, true);
  };
  probe.src = url;
}

function clearTrace() {
  if (!state.trace) return;
  URL.revokeObjectURL(state.trace.url);
  state.trace = null;
  $("trace-img").removeAttribute("src");
  updateTraceUi();
  layoutTrace();
}

// Place the image over the page area (rows 1-24, not row 0), centred, fitted or filled. It is
// sized in CSS pixels at the current zoom, so it scales with the page.
function layoutTrace() {
  const g = spec.geometry;
  const box = $("trace");
  box.hidden = !state.trace || !state.traceView.shown;
  if (!state.trace) return;
  const [cw, ch] = cellPixels();
  const areaW = g.cols * cw;
  const areaH = (g.lastRow - g.firstRow + 1) * ch;
  Object.assign(box.style, { top: `${ch}px`, width: `${areaW}px`, height: `${areaH}px` });
  const at = traceGeometry(state.trace.width, state.trace.height, areaW, areaH, state.traceView.fit);
  Object.assign($("trace-img").style, {
    left: `${at.left}px`,
    top: `${at.top}px`,
    width: `${at.width}px`,
    height: `${at.height}px`,
    opacity: String(state.traceView.opacity / 100),
    mixBlendMode: state.traceView.blend,
  });
}

function updateTraceUi() {
  const loaded = !!state.trace;
  const view = state.traceView;
  for (const id of ["trace-remove", "trace-show", "trace-opacity", "trace-blend"]) $(id).disabled = !loaded;
  for (const radio of document.querySelectorAll('input[name="trace-fit"]')) {
    radio.disabled = !loaded;
    radio.checked = radio.value === view.fit;
  }
  $("trace-show").checked = view.shown;
  $("trace-opacity").value = String(view.opacity);
  $("trace-opacity-value").textContent = `${view.opacity}%`;
  $("trace-blend").value = view.blend;
  $("trace-summary").textContent = loaded ? `· ${state.trace.name}${view.shown ? "" : " (hidden)"}` : "";
}

// Alt+O: the Show checkbox, from the keyboard.
function toggleTrace() {
  if (!state.trace) {
    toast("No trace image loaded");
    return;
  }
  state.traceView.shown = !state.traceView.shown;
  updateTraceUi();
  layoutTrace();
}

function bindTrace() {
  $("trace-load").addEventListener("click", () => $("trace-input").click());
  $("trace-input").addEventListener("change", (e) => {
    loadTrace(e.target.files[0]);
    e.target.value = "";
  });
  $("trace-remove").addEventListener("click", clearTrace);
  $("trace-show").addEventListener("change", (e) => {
    state.traceView.shown = e.target.checked;
    updateTraceUi();
    layoutTrace();
  });
  for (const radio of document.querySelectorAll('input[name="trace-fit"]')) {
    radio.addEventListener("change", (e) => {
      state.traceView.fit = e.target.value;
      layoutTrace();
    });
  }
  $("trace-opacity").addEventListener("input", (e) => {
    state.traceView.opacity = Number(e.target.value);
    $("trace-opacity-value").textContent = `${state.traceView.opacity}%`;
    layoutTrace();
  });
  $("trace-blend").addEventListener("change", (e) => {
    state.traceView.blend = e.target.value;
    layoutTrace();
  });
  // Drag an image onto the page. Anywhere else, a dropped file is ignored rather than opened by
  // the browser in place of the editor (which would lose the page).
  const wrap = $("canvas-wrap");
  const hasFiles = (event) => !!event.dataTransfer && [...event.dataTransfer.types].includes("Files");
  wrap.addEventListener("dragover", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    wrap.classList.add("dropping");
  });
  wrap.addEventListener("dragleave", () => wrap.classList.remove("dropping"));
  wrap.addEventListener("drop", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    event.stopPropagation();
    wrap.classList.remove("dropping");
    loadTrace(event.dataTransfer.files[0]);
  });
  for (const type of ["dragover", "drop"]) {
    window.addEventListener(type, (event) => {
      if (hasFiles(event)) event.preventDefault();
    });
  }
}

// --- Virtual Minitel ------------------------------------------------------------------------

function connectVirtualMinitel() {
  const source = new EventSource("/api/emulator/stream");
  source.onmessage = (event) => {
    const frame = JSON.parse(event.data);
    state.vmFrame = frame;
    drawVirtualMinitel();
  };
}

function drawVirtualMinitel() {
  const frame = state.vmFrame;
  if (!frame) return;
  const canvas = $("vm-canvas");
  const scale = state.vmScale;
  const rows = cellsFromLayers(spec, frame.layers);
  state.vmRows = rows;
  state.vmBlinkCells = blinkingCells(spec, rows, spec.geometry.statusRow);
  const image = vmImage();
  const width = Math.round(image.width * scale);
  const height = Math.round(image.height * scale);
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  paint(canvas, image, scale);
  $("vm-scale").value = String(scale);
  $("vm-progress").value = frame.progress;
}

function vmImage() {
  return renderCells(spec, state.vmRows, spec.geometry.statusRow,
    { grey: state.grey, reveal: state.vmFrame.reveal, blinkHidden: blinkHidden(spec) });
}

function blinkVirtualMinitel() {
  if ($("vm").hidden || !state.vmRows || !state.vmBlinkCells.length) return;
  const ctx = $("vm-canvas").getContext("2d");
  ctx.save();
  clipToCells(ctx, state.vmBlinkCells, 0, 0, state.vmScale, spec.geometry.statusRow);
  blit(ctx, vmImage(), 0, 0, state.vmScale);
  ctx.restore();
}

async function sendToEmulator(body) {
  try {
    await postJSON("/api/emulator/send", body);
    showVirtualMinitel();
  } catch (e) {
    toast(`Cannot send to the emulator: ${e.message}`, true);
  }
}

// The Virtual Minitel opens beside the page canvas, never on top of it: to its right if there is
// room before the side panel, else below it, at the largest scale that fits (2, 1.5 or 1).
// Only if neither fits does it float bottom-right. Once dragged, it stays where it was put.
const VM_SCALES = [2, 1.5, 1];
const VM_GAP = 16;

function vmSize(scale) {
  const g = spec.geometry;
  const title = $("vm").querySelector(".vm-title").offsetHeight || 30;
  return {
    width: Math.round(g.cols * g.cellWidth * scale) + 18, // canvas margins and border
    height: Math.round(g.rows * g.cellHeight * scale) + title + 10,
  };
}

function placeVirtualMinitel() {
  const panel = $("vm");
  if (panel.hidden) return;
  if (state.vmMoved) {
    keepOnScreen(panel);
    return;
  }
  const canvas = $("canvas-wrap").getBoundingClientRect();
  const sideLeft = document.querySelector(".side").getBoundingClientRect().left;
  const bottom = document.querySelector(".status").getBoundingClientRect().top;
  const hint = $("tool-hint").getBoundingClientRect();
  const spots = [
    { left: canvas.right + VM_GAP, top: canvas.top, maxRight: sideLeft - 8, maxBottom: bottom - 8 },
    { left: canvas.left, top: Math.max(canvas.bottom, hint.bottom) + VM_GAP / 2, maxRight: sideLeft - 8,
      maxBottom: bottom - 8 },
  ];
  let chosen = null;
  for (const scale of VM_SCALES) {
    const size = vmSize(scale);
    const spot = spots.find((s) => s.left + size.width <= s.maxRight && s.top + size.height <= s.maxBottom);
    if (spot) {
      chosen = { scale, left: spot.left, top: spot.top };
      break;
    }
  }
  if (!chosen) {
    const size = vmSize(1);
    chosen = { scale: 1, left: window.innerWidth - size.width - 12, top: bottom - size.height - 8 };
  }
  state.vmScale = chosen.scale;
  panel.style.left = `${Math.max(0, chosen.left)}px`;
  panel.style.top = `${Math.max(0, chosen.top)}px`;
  panel.style.right = "auto";
  panel.style.bottom = "auto";
  drawVirtualMinitel();
}

function showVirtualMinitel() {
  const wasHidden = $("vm").hidden;
  $("vm").hidden = false;
  if (wasHidden) placeVirtualMinitel();
}

function keepOnScreen(panel) {
  const r = panel.getBoundingClientRect();
  const left = Math.min(Math.max(0, r.left), Math.max(0, window.innerWidth - 60));
  const top = Math.min(Math.max(0, r.top), Math.max(0, window.innerHeight - 40));
  panel.style.left = `${left}px`;
  panel.style.top = `${top}px`;
}

function makeDraggable(panel, handle) {
  let start = null;
  handle.addEventListener("pointerdown", (event) => {
    if (event.target.tagName === "BUTTON" || event.target.tagName === "SELECT") return;
    const rect = panel.getBoundingClientRect();
    start = { x: event.clientX - rect.left, y: event.clientY - rect.top };
    handle.setPointerCapture(event.pointerId);
  });
  handle.addEventListener("pointermove", (event) => {
    if (!start) return;
    panel.style.left = `${Math.max(0, event.clientX - start.x)}px`;
    panel.style.top = `${Math.max(0, event.clientY - start.y)}px`;
    panel.style.right = "auto";
    panel.style.bottom = "auto";
    state.vmMoved = true;
  });
  handle.addEventListener("pointerup", () => {
    start = null;
    keepOnScreen(panel);
  });
}

// --- the real Minitel -----------------------------------------------------------------------

// Send to Minitel (and Send test card). Tim's Minitel drops back to F within about a second of
// Connexion/Fin unless our carrier is already playing (PROTOCOL.md §4 [V]), so from idle: look for
// the sound card again (plugging it in needs no restart), ask for OK, start the carrier at once,
// and count down while the user presses Connexion/Fin. The page follows after the lead-in. While
// connected, a send goes straight through.
async function sendToMinitel(body, what) {
  let status;
  try {
    status = await getJSON("/api/status");
  } catch (e) {
    toast(`The app is not responding: ${e.message}`, true);
    return;
  }
  if (status.state === "idle") {
    let device;
    try {
      device = await postJSON("/api/minitel/device", {});
    } catch (e) {
      toast(`The app is not responding: ${e.message}`, true);
      return;
    }
    showDevice(device);
    if (!device.device) {
      if (!device.needsChoice) {
        await ask("Cannot send to the Minitel", `<p>${escapeHtml(device.deviceError)}</p>`, false);
        return;
      }
      // No sound card chosen (or the chosen one is unplugged): choose one first. Nothing is
      // sent until one is chosen and the next dialog is confirmed.
      device = await pickDevice(device.deviceError);
      if (!device || !device.device) return;
    }
    const ok = await ask(
      `Send ${what} to the Minitel`,
      `<ol><li>Click <b>OK</b>.</li><li>Within ${spec.send.connectWindowS} seconds, press ` +
      "<b>Connexion/Fin</b> on the Minitel.</li></ol>" +
      `<p>Sending to: <b>${escapeHtml(device.device)}</b></p>`,
    );
    if (!ok) return;
  }
  let result;
  try {
    result = await postJSON("/api/minitel/send", body);
  } catch (e) {
    await ask("Cannot send to the Minitel", `<p>${escapeHtml(e.message)}</p>`, false);
    pollStatus();
    return;
  }
  pollStatus();
  if (result.startsIn > 0 && !(await countdown(what, result.startsIn))) return;
  const dataSeconds = Math.max(1, Math.ceil(result.seconds - result.startsIn));
  toast(`Sending ${what}: ${result.size} bytes, about ${dataSeconds} s.`);
}

// The carrier is on: "Press Connexion/Fin now… 5, 4, 3, 2, 1", then the rest of the lead-in.
// Cancel (or Escape) hangs up. Resolves true when the page starts to play.
function countdown(what, startsIn) {
  return new Promise((resolve) => {
    const started = performance.now();
    const windowS = spec.send.connectWindowS;
    let shown = "";
    let lastPoll = 0;
    let timer = null;
    $("modal-title").textContent = `Sending ${what} to the Minitel`;
    $("modal-ok").hidden = true;
    $("modal-cancel").hidden = false;
    $("modal").hidden = false;
    const finish = async (sent, message) => {
      clearInterval(timer);
      $("modal").hidden = true;
      $("modal-ok").hidden = false;
      $("modal-cancel").onclick = null;
      document.removeEventListener("keydown", onKey, true);
      if (!sent) {
        await postJSON("/api/minitel/hangup", {}).catch(() => {});
        toast(message || "Cancelled: the carrier is off and the Minitel goes back to F.");
        pollStatus();
      }
      focusPage();
      resolve(sent);
    };
    const onKey = (event) => {
      if (event.key === "Escape") finish(false);
      event.preventDefault(); // nothing else: Enter or Space must not press Cancel by accident
    };
    const tick = async () => {
      const elapsed = (performance.now() - started) / 1000;
      if (elapsed >= startsIn) {
        finish(true);
        return;
      }
      const left = Math.ceil(windowS - elapsed);
      const html = left >= 1
        ? `<p class="countdown">Press <b>Connexion/Fin</b> on the Minitel now… <span class="count">${left}</span></p>`
        : `<p class="countdown">The page starts in ${Math.ceil(startsIn - elapsed)} s…</p>`;
      if (html !== shown) $("modal-body").innerHTML = shown = html;
      if (elapsed - lastPoll >= 1) {
        lastPoll = elapsed;
        try {
          if ((await getJSON("/api/status")).state === "idle") finish(false, "The carrier stopped (was the sound card unplugged?).");
        } catch {
          // the status bar reports a server that has stopped
        }
      }
    };
    document.addEventListener("keydown", onKey, true);
    $("modal-cancel").onclick = () => finish(false);
    tick();
    timer = setInterval(tick, 100);
  });
}

function showDevice(s) {
  const device = $("st-device");
  device.textContent = s.device
    ? `Audio: ${s.device}`
    : s.missing ? `Audio: ${s.missing} not found`
      : s.needsChoice ? "Audio: choose a sound card" : "Audio: no output device";
  device.title = (s.deviceError ? `${s.deviceError}\n` : "") +
    "The sound card used for Send to Minitel: click to choose another";
  device.classList.toggle("warn", !s.device);
}

// The sound card picker: the output devices (WASAPI's on Windows, Core Audio's on a Mac; "Show
// all" adds the other host APIs), Refresh, and the choice, which the server saves outside the app
// folder. Resolves with the new device status, or null if nothing was chosen.
async function pickDevice(message = null) {
  const view = { all: false, picked: null };
  const answer = ask(
    "Sound card for the Minitel",
    (message ? `<p class="warn">${escapeHtml(message)}</p>` : "<p>Choose the output wired to the Minitel.</p>") +
    "<p>The choice is saved on this computer, for the editor and for <code>mts send</code>.</p>" +
    '<div id="dev-list" class="dev-list" role="radiogroup" aria-label="Output devices"><p>Looking for devices…</p></div>' +
    '<div class="dev-tools"><label id="dev-all-label" hidden><input type="checkbox" id="dev-all"> Show all</label>' +
    '<span class="spacer"></span><button type="button" id="dev-refresh">Refresh</button></div>' +
    '<p id="dev-note" class="note"></p>',
    true,
    "Use this device",
  );
  const load = async (rescan) => {
    $("dev-refresh").disabled = true;
    try {
      const list = await getJSON(`/api/minitel/devices?all=${view.all ? 1 : 0}&rescan=${rescan ? 1 : 0}`);
      renderDeviceList(list, view);
      showDevice(list);
    } catch (e) {
      $("dev-list").innerHTML = `<p class="warn">${escapeHtml(e.message)}</p>`;
    } finally {
      $("dev-refresh").disabled = false;
    }
  };
  $("dev-all").addEventListener("change", (e) => {
    view.all = e.target.checked;
    load(false);
  });
  $("dev-refresh").addEventListener("click", () => load(true));
  $("dev-list").addEventListener("change", (e) => {
    view.picked = { name: e.target.dataset.name, hostApi: e.target.dataset.hostApi };
  });
  load(true); // a card plugged in since is listed
  if (!(await answer)) return null;
  if (!view.picked) {
    toast("No sound card chosen.");
    return null;
  }
  let status;
  try {
    status = await request("PUT", "/api/minitel/device", view.picked);
  } catch (e) {
    toast(`Not chosen: ${e.message}`, true);
    return null;
  }
  showDevice(status);
  toast(status.configured
    ? `Saved, but device_out in minitel.toml still chooses ${status.device || status.configured}.`
    : `Minitel sound card: ${status.device}`, !!status.configured);
  return status;
}

function renderDeviceList(list, view) {
  const box = $("dev-list");
  box.textContent = "";
  if (!list.devices.length) {
    box.innerHTML = "<p>No output devices found. Plug in the sound card, then click <b>Refresh</b>.</p>";
  }
  // Keep the user's selection across Refresh and Show all; otherwise select the device in use.
  const wanted = view.picked || list.devices.find((d) => d.current) || null;
  view.picked = null;
  for (const d of list.devices) {
    const label = document.createElement("label");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "dev";
    radio.dataset.name = d.name;
    radio.dataset.hostApi = d.hostApi;
    if (wanted && wanted.name === d.name && wanted.hostApi === d.hostApi) {
      radio.checked = true;
      view.picked = { name: d.name, hostApi: d.hostApi };
    }
    const name = document.createElement("span");
    name.textContent = d.name;
    const api = document.createElement("small");
    api.textContent = d.hostApi + (d.systemDefault ? " · system default" : "");
    label.append(radio, name, api);
    box.append(label);
  }
  $("dev-all-label").hidden = !(list.hidden > 0 || list.showingAll);
  $("dev-all").checked = list.showingAll;
  const notes = [];
  if (list.hidden > 0) notes.push(`${list.hidden} more under other host APIs: tick Show all to see them.`);
  if (list.configured) notes.push(`device_out = "${list.configured}" in minitel.toml overrides this choice.`);
  if (list.state && list.state !== "idle") notes.push("The Minitel is connected: a new choice is used after Hang up.");
  $("dev-note").textContent = notes.join(" ");
}

let statusTimer = null;
async function pollStatus() {
  clearTimeout(statusTimer);
  try {
    const s = await getJSON("/api/status");
    showDevice(s);
    const st = $("st-state");
    let text = `Minitel: ${s.state}`;
    if (s.state === "connecting" && s.startsIn > 0) text += " · carrier on, press Connexion/Fin";
    else if (s.state !== "idle" && s.secondsLeft > 0) text += ` · sending, ${Math.ceil(s.secondsLeft)} s left`;
    else if (s.state === "connected") text += " · carrier on";
    st.textContent = text;
    st.className = s.state;
    state.minitel = s.state;
    $("btn-hangup").disabled = s.state === "idle";
  } catch (e) {
    $("st-state").textContent = "Minitel Studio has stopped: restart it, then reload this page.";
  }
  statusTimer = setTimeout(pollStatus, STATUS_POLL_MS);
}

// --- small UI helpers -----------------------------------------------------------------------

function escapeHtml(text) {
  return String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

function ask(title, html, withCancel = true, okLabel = "OK") {
  return new Promise((resolve) => {
    $("modal-title").textContent = title;
    $("modal-body").innerHTML = html;
    $("modal-ok").textContent = okLabel;
    $("modal-cancel").hidden = !withCancel;
    $("modal").hidden = false;
    $("modal-ok").focus();
    const done = (value) => {
      $("modal").hidden = true;
      $("modal-ok").textContent = "OK";
      $("modal-ok").onclick = null;
      $("modal-cancel").onclick = null;
      document.removeEventListener("keydown", onKey, true);
      focusPage();
      resolve(value);
    };
    const onKey = (event) => {
      if (event.key === "Escape") { event.preventDefault(); done(false); }
      if (event.key === "Enter") { event.preventDefault(); done(true); }
    };
    document.addEventListener("keydown", onKey, true);
    $("modal-ok").onclick = () => done(true);
    $("modal-cancel").onclick = () => done(false);
  });
}

// A per-browser setting (localStorage). Private browsing or a blocked storage must never stop
// the editor, so failures mean "not set" or "not saved".
function readSetting(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeSetting(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // not saved: the setting lasts until the page is reloaded
  }
}

let toastTimer = null;
// A message at the bottom. Errors, and notices worth reading (`long`), stay up longer.
function toast(message, isError = false, long = false) {
  const box = $("toast");
  box.textContent = message;
  box.classList.toggle("error", isError);
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, isError || long ? 6000 : 2500);
}

// --- wiring ---------------------------------------------------------------------------------

function bindUi() {
  for (const button of document.querySelectorAll("[data-tool]")) {
    button.addEventListener("click", () => setTool(button.dataset.tool));
  }
  $("btn-undo").addEventListener("click", undo);
  bindTrace();
  $("st-device").addEventListener("click", () => {
    if ($("modal").hidden) pickDevice();
  });
  $("btn-redo").addEventListener("click", redo);

  const canvas = $("canvas");
  canvas.addEventListener("pointerdown", pointerDown);
  canvas.addEventListener("pointermove", pointerMove);
  canvas.addEventListener("pointerup", endStroke);
  canvas.addEventListener("pointercancel", endStroke);
  canvas.addEventListener("pointerleave", () => { state.hover = null; $("hover").textContent = ""; drawMarks(); });
  canvas.addEventListener("contextmenu", (event) => event.preventDefault());
  document.addEventListener("keydown", keyDown);
  document.addEventListener("keyup", (event) => {
    if (event.key === "Shift" && state.shift) {
      state.shift = false;
      drawMarks();
    }
  });
  window.addEventListener("blur", () => { state.shift = false; });
  document.addEventListener("paste", onPaste);
  document.addEventListener("click", returnFocusAfterClick);
  document.addEventListener("change", (event) => {
    if (event.target.tagName === "SELECT") focusPage();
  });

  $("zoom").addEventListener("change", (e) => {
    state.zoom = Number(e.target.value);
    resizeCanvas();
    placeVirtualMinitel();
  });
  $("grid").addEventListener("change", (e) => { state.grid = e.target.checked; draw(); });
  $("wrap-words").addEventListener("change", (e) => {
    state.wrapWords = e.target.checked;
    writeSetting(WRAP_WORDS_KEY, state.wrapWords ? "1" : "0");
  });
  $("greyscale").addEventListener("change", (e) => {
    state.grey = e.target.checked;
    updatePanel();
    drawVirtualMinitel();
  });
  for (const [id, key] of [["attr-blink", "blink"], ["attr-inverse", "inverse"], ["attr-dh", "dh"],
    ["attr-dw", "dw"], ["attr-separated", "separated"]]) {
    $(id).addEventListener("change", (e) => { state[key] = e.target.checked; updatePanel(); });
  }

  $("page-name").addEventListener("input", () => { state.version++; scheduleCompile(); });
  $("btn-new").addEventListener("click", () => {
    if (!confirmDiscard()) return;
    loadPage(new Page(spec).toDict(), null);
  });
  $("btn-save").addEventListener("click", save);
  $("load-select").addEventListener("focus", refreshPageList);
  $("load-select").addEventListener("change", (e) => {
    const name = e.target.value;
    e.target.value = "";
    loadFromFolder(name);
  });
  $("btn-download").addEventListener("click", downloadPage);
  $("btn-upload").addEventListener("click", () => $("upload-input").click());
  $("upload-input").addEventListener("change", (e) => {
    uploadPage(e.target.files[0]);
    e.target.value = "";
  });
  $("btn-export").addEventListener("click", exportVdt);

  $("btn-emulator").addEventListener("click", () => sendToEmulator({ page: pageDict() }));
  $("btn-minitel").addEventListener("click", () => sendToMinitel({ page: pageDict() }, "this page"));
  $("btn-hangup").addEventListener("click", async () => {
    await postJSON("/api/minitel/hangup", {});
    toast("Hung up: the Minitel goes back to F.");
    pollStatus();
  });
  $("btn-testcard").addEventListener("click", async () => {
    await sendToEmulator({ testcard: 1 });
    await sendToMinitel({ testcard: 1 }, "the test card");
  });
  $("btn-testcard2").addEventListener("click", async () => {
    await sendToEmulator({ testcard: 2 });
    await sendToMinitel({ testcard: 2 }, "test card 2");
  });
  $("vm-close").addEventListener("click", () => { $("vm").hidden = true; });
  $("vm-scale").addEventListener("change", (e) => {
    state.vmScale = Number(e.target.value);
    drawVirtualMinitel();
    keepOnScreen($("vm"));
  });
  window.addEventListener("resize", placeVirtualMinitel);
  makeDraggable($("vm"), document.querySelector(".vm-title"));
  $("st-warnings").addEventListener("click", () => { $("warnings").hidden = !$("warnings").hidden; });

  window.addEventListener("beforeunload", (event) => {
    if (isDirty()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}

start().catch((e) => {
  document.body.textContent = `Minitel Studio could not start: ${e.message}`;
});
