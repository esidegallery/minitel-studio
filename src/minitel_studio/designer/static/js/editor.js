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

const $ = (id) => document.getElementById(id);
const UNDO_LIMIT = 200;
const COMPILE_DELAY_MS = 250;
const STATUS_POLL_MS = 700;
const ROW0_LABEL = "row 0: the Minitel's status row (not part of the page)";

const HINTS = {
  text: "Click a cell to place the caret, then type. Arrows move, Backspace deletes, Enter starts the next line. " +
    "A background colour starts at a space: the cell before the text takes the colour too.",
  brush: "Draw mosaic pixels (80 × 72). Left button draws, right button or Alt erases. Colours: the swatches.",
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
  caret: null, // {row, col, startCol}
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
  state.fg = spec.defaults.fg;
  state.bg = spec.defaults.bg;
  $("st-version").textContent = `v${spec.version}`;
  document.title = `Minitel Studio ${spec.version}`;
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
  window.minitelStudio = { page: () => page.toDict(), caret: () => state.caret && { ...state.caret } };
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
  const canvas = $("canvas");
  canvas.width = g.cols * g.cellWidth * state.zoom;
  canvas.height = g.rows * g.cellHeight * state.zoom; // row 0 strip + 24 page rows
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
  drawOverlays(ctx);
}

function pageImage() {
  return renderCells(spec, page.cells, spec.geometry.firstRow,
    { grey: state.grey, reveal: true, blinkHidden: blinkHidden(spec) });
}

// At each blink, redraw only the cells that blink (and the grid, caret and marks over them).
function blinkEditor() {
  if (!state.blinkCells.length) return;
  const ctx = $("canvas").getContext("2d");
  const [, ch] = cellPixels();
  ctx.save();
  clipToCells(ctx, state.blinkCells, 0, ch, state.zoom, spec.geometry.firstRow);
  blit(ctx, pageImage(), 0, ch, state.zoom);
  drawOverlays(ctx);
  ctx.restore();
}

// The grid, warning marks, hover outline and caret, over the page.
function drawOverlays(ctx) {
  const g = spec.geometry;
  const canvas = $("canvas");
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
  if (state.tool === "text" && state.caret) {
    const size = currentSize();
    const w = size & spec.size.doubleWidth ? 2 : 1;
    const h = size & spec.size.doubleHeight ? 2 : 1;
    outlineCell(ctx, state.caret.row - (h - 1), state.caret.col, "#4f8cff", w, h, 2);
  }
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
      state.mosaic = ch;
      typeCell(mosaicCell(ch));
      updatePanel();
    }));
  }
  const chars = $("chars");
  chars.textContent = "";
  for (const ch of spec.paletteChars) {
    const button = glyphButton(ch, MODE_TEXT, ch, () => typeChar(ch));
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
      underline: button.dataset.mode === MODE_MOSAIC && state.separated,
    });
    paint(button.querySelector("canvas"), renderCell(spec, cell, { grey: state.grey }), 2);
    button.classList.toggle("active", button.dataset.mode === MODE_MOSAIC && button.dataset.ch === state.mosaic);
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
  draw();
}

// --- tools ----------------------------------------------------------------------------------

function setTool(tool) {
  state.tool = tool;
  for (const button of document.querySelectorAll("[data-tool]")) {
    button.classList.toggle("active", button.dataset.tool === tool);
  }
  $("tool-hint").textContent = HINTS[tool];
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

function brushLine(from, to, on) {
  // Bresenham between two mosaic pixels, so fast strokes leave no gaps.
  let [x0, y0] = from;
  const [x1, y1] = to;
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  for (;;) {
    page.setMosaicPixel(x0, y0, on, on ? state.fg : null, on ? state.bg : null, on ? state.blink : null);
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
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
    pick(at.row, at.col);
    return;
  }
  event.preventDefault();
  $("canvas").setPointerCapture(event.pointerId);
  beginStroke();
  strokeAt(at, event);
}

function strokeAt(at, event) {
  if (state.tool === "brush") {
    const on = !(event.button === 2 || event.buttons === 2 || event.altKey);
    const here = [at.mx, at.my];
    brushLine(stroke.last || here, here, on);
    stroke.last = here;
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
  $("hover").textContent = at
    ? `row ${at.row}, column ${at.col}` + (state.tool === "brush" ? ` · pixel ${at.mx}, ${at.my}` : "")
    : "";
  if (stroke && at && event.buttons) strokeAt(at, event);
  else draw();
}

function pick(row, col) {
  let cell = page.get(row, col);
  if (cell.mode === MODE_COVERED) {
    const [dr, dc] = anchorOffset(spec, cell.size);
    if (page.inBounds(row + dr, col + dc)) cell = page.get(row + dr, col + dc);
  }
  state.fg = cell.fg;
  state.bg = cell.bg;
  state.blink = cell.blink;
  if (cell.mode === MODE_MOSAIC) {
    state.separated = cell.underline;
    state.mosaic = cell.ch;
  } else {
    state.inverse = cell.inverse;
    state.dh = !!(cell.size & spec.size.doubleHeight);
    state.dw = !!(cell.size & spec.size.doubleWidth);
  }
  updatePanel();
  toast(`Picked ${spec.colours[cell.fg].name} on ${spec.colours[cell.bg].name}.`);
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
  return !keyboardFocus && state.tool === "text" && !!state.caret;
}

function keyDown(event) {
  const target = event.target;
  const typing = !keyForPage(target);
  const mod = event.ctrlKey || event.metaKey;
  const key = event.key;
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
    }
    return;
  }
  if (typing || !$("modal").hidden) return;
  if (target !== $("canvas-wrap")) focusPage(); // the key-up then reaches the page, not the control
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
      await ask("Cannot send to the Minitel", `<p>${escapeHtml(device.deviceError)}</p>`, false);
      return;
    }
    const ok = await ask(
      `Send ${what} to the Minitel`,
      `<ol><li>Click <b>OK</b>.</li><li>Within ${spec.send.connectWindowS} seconds, press ` +
      "<b>Connexion/Fin</b> on the Minitel.</li></ol>" +
      `<p>Sound goes to: <b>${escapeHtml(device.device)}</b></p>`,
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
    : s.cardMissing ? "Audio: USB sound card not found" : "Audio: no output device";
  device.title = s.deviceError || "The USB sound card used for Send to Minitel";
  device.classList.toggle("warn", !s.device);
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

function ask(title, html, withCancel = true) {
  return new Promise((resolve) => {
    $("modal-title").textContent = title;
    $("modal-body").innerHTML = html;
    $("modal-cancel").hidden = !withCancel;
    $("modal").hidden = false;
    $("modal-ok").focus();
    const done = (value) => {
      $("modal").hidden = true;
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

let toastTimer = null;
function toast(message, isError = false) {
  const box = $("toast");
  box.textContent = message;
  box.classList.toggle("error", isError);
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, isError ? 6000 : 2500);
}

// --- wiring ---------------------------------------------------------------------------------

function bindUi() {
  for (const button of document.querySelectorAll("[data-tool]")) {
    button.addEventListener("click", () => setTool(button.dataset.tool));
  }
  $("btn-undo").addEventListener("click", undo);
  $("btn-redo").addEventListener("click", redo);

  const canvas = $("canvas");
  canvas.addEventListener("pointerdown", pointerDown);
  canvas.addEventListener("pointermove", pointerMove);
  canvas.addEventListener("pointerup", endStroke);
  canvas.addEventListener("pointercancel", endStroke);
  canvas.addEventListener("pointerleave", () => { state.hover = null; $("hover").textContent = ""; draw(); });
  canvas.addEventListener("contextmenu", (event) => event.preventDefault());
  document.addEventListener("keydown", keyDown);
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
