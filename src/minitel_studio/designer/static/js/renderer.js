// The one renderer for the editor canvas and the Virtual Minitel.
//
// A line-for-line port of emulator/render.py (render_rgb): same font, same mosaic blocks, same
// inverse, conceal and double-size rules. tests/test_designer_js.py runs this file under node and
// checks that it draws exactly the pixels Python draws. All numbers come from /api/spec.

export const MODE_TEXT = "t";
export const MODE_MOSAIC = "m";
export const MODE_COVERED = "_";

// Cells a double-size anchor covers: [row offset, col offset, direction back to the anchor].
export function coveredOffsets(spec, size) {
  const s = spec.size;
  const out = [];
  if (size & s.doubleHeight) out.push([-1, 0, s.doubleHeight]);
  if (size & s.doubleWidth) out.push([0, 1, s.doubleWidth]);
  if (size === s.double) out.push([-1, 1, s.double]);
  return out;
}

// For a covered cell whose size is `direction`: [row, col] offset to its anchor.
export function anchorOffset(spec, direction) {
  return [direction & spec.size.doubleHeight ? 1 : 0, direction & spec.size.doubleWidth ? -1 : 0];
}

export function isAnchor(spec, cell) {
  return cell.mode === MODE_TEXT && cell.size !== spec.size.normal;
}

export function mosaicBits(spec, code) {
  let bits = 0;
  spec.mosaic.blockBits.forEach((bit, i) => {
    if (code & bit) bits |= 1 << i;
  });
  return bits;
}

export function mosaicChar(spec, bits6) {
  let code = spec.mosaic.base;
  spec.mosaic.blockBits.forEach((bit, i) => {
    if (bits6 & (1 << i)) code |= bit;
  });
  return String.fromCharCode(code);
}

export function palette(spec, grey) {
  return spec.colours.map((c) => (grey ? c.grey : c.rgb));
}

function glyphRows(spec, ch) {
  return spec.font.glyphs[spec.aliases[ch] ?? ch] || spec.font.fallback;
}

// Draw `rows` (arrays of cells for screen rows firstRow, firstRow+1, ...) into RGBA pixels.
// options: grey (default true), reveal (show concealed cells; default false), blinkHidden (draw
// the hidden phase of blinking cells: their glyph in the background colour; default false).
export function renderCells(spec, rows, firstRow, options = {}) {
  const grey = options.grey !== false;
  const reveal = !!options.reveal;
  const blinkHidden = !!options.blinkHidden;
  const g = spec.geometry;
  const cw = g.cellWidth;
  const ch = g.cellHeight;
  const width = g.cols * cw;
  const height = rows.length * ch;
  const data = new Uint8ClampedArray(width * height * 4);
  const colours = palette(spec, grey);
  const lastRow = firstRow + rows.length - 1;

  const cellAt = (r, c) => rows[r - firstRow][c - g.firstCol];
  const inBounds = (r, c) => r >= firstRow && r <= lastRow && c >= g.firstCol && c <= g.lastCol;

  function fill(x, y, w, h, rgb) {
    for (let yy = y; yy < y + h; yy++) {
      let i = (yy * width + x) * 4;
      for (let xx = 0; xx < w; xx++, i += 4) {
        data[i] = rgb[0];
        data[i + 1] = rgb[1];
        data[i + 2] = rgb[2];
        data[i + 3] = 255;
      }
    }
  }

  function set(x, y, rgb) {
    const i = (y * width + x) * 4;
    data[i] = rgb[0];
    data[i + 1] = rgb[1];
    data[i + 2] = rgb[2];
    data[i + 3] = 255;
  }

  function visible(cell) {
    let fg = cell.fg;
    let bg = cell.bg;
    if (cell.inverse && cell.mode !== MODE_MOSAIC) [fg, bg] = [bg, fg];
    return [fg, bg, !(cell.conceal && !reveal) && !(cell.blink && blinkHidden)];
  }

  // The glyph as rows of booleans, (ch*hf) x (cw*wf), underline included.
  function glyphPixels(cell, wf, hf) {
    const bitmap = glyphRows(spec, cell.ch).slice();
    if (cell.underline) bitmap[spec.font.underlineRow] = (1 << cw) - 1; // PROTOCOL.md §9 [V]
    const out = [];
    for (const bits of bitmap) {
      const line = [];
      for (let x = 0; x < cw; x++) {
        const ink = (bits & (1 << (cw - 1 - x))) !== 0;
        for (let k = 0; k < wf; k++) line.push(ink);
      }
      for (let k = 0; k < hf; k++) out.push(line);
    }
    return out;
  }

  function drawMosaic(x0, y0, cell, fg, bg) {
    fill(x0, y0, cw, ch, bg);
    const bits = mosaicBits(spec, cell.ch.charCodeAt(0));
    const gap = cell.underline ? 1 : 0; // separated mosaics: a 1-pixel gap right and below
    const bw = spec.mosaic.blockWidth;
    let y = y0;
    let block = 0;
    for (const bh of spec.mosaic.blockHeights) {
      for (let col = 0; col < 2; col++) {
        if (bits & (1 << block)) fill(x0 + col * bw, y, bw - gap, bh - gap, fg);
        block++;
      }
      y += bh;
    }
  }

  const origin = (r, c) => [(c - g.firstCol) * cw, (r - firstRow) * ch];
  const anchors = [];

  for (let r = firstRow; r <= lastRow; r++) {
    for (let c = g.firstCol; c <= g.lastCol; c++) {
      const cell = cellAt(r, c);
      const [x0, y0] = origin(r, c);
      const [fg, bg, show] = visible(cell);
      if (cell.mode === MODE_MOSAIC) {
        if (show) drawMosaic(x0, y0, cell, colours[fg], colours[bg]);
        else fill(x0, y0, cw, ch, colours[bg]);
        continue;
      }
      fill(x0, y0, cw, ch, colours[bg]);
      if (cell.mode === MODE_COVERED) continue; // drawn by its anchor, if it still has one
      if (isAnchor(spec, cell)) {
        anchors.push([r, c, cell]);
        continue;
      }
      if (show) {
        glyphPixels(cell, 1, 1).forEach((line, y) => {
          line.forEach((ink, x) => {
            if (ink) set(x0 + x, y0 + y, colours[fg]);
          });
        });
      }
    }
  }

  // Double-size characters: the glyph scaled over the anchor and the cells it still covers.
  for (const [r, c, cell] of anchors) {
    const wf = cell.size & spec.size.doubleWidth ? 2 : 1;
    const hf = cell.size & spec.size.doubleHeight ? 2 : 1;
    const [fg, bg, show] = visible(cell);
    if (!show) continue;
    const pixels = glyphPixels(cell, wf, hf);
    const topRow = r - (hf - 1);
    const allowed = [[r, c]];
    for (const [dr, dc, direction] of coveredOffsets(spec, cell.size)) {
      const rr = r + dr;
      const cc = c + dc;
      if (!inBounds(rr, cc)) continue;
      const other = cellAt(rr, cc);
      const [ar, ac] = anchorOffset(spec, other.size);
      if (other.mode === MODE_COVERED && other.size === direction && ar === -dr && ac === -dc) {
        allowed.push([rr, cc]);
      }
    }
    for (const [rr, cc] of allowed) {
      const [x0, y0] = origin(rr, cc);
      const px0 = (cc - c) * cw;
      const py0 = (rr - topRow) * ch;
      fill(x0, y0, cw, ch, colours[bg]);
      for (let y = 0; y < ch; y++) {
        const line = pixels[py0 + y];
        for (let x = 0; x < cw; x++) {
          if (line[px0 + x]) set(x0 + x, y0 + y, colours[fg]);
        }
      }
    }
  }
  return { width, height, data };
}

// The cells whose pixels change when blinking cells hide: [row, col] for every blinking cell, and
// for every cell a blinking double-size character covers. Covered cells do not blink themselves:
// their anchor does. Only these are redrawn on each blink.
export function blinkingCells(spec, rows, firstRow) {
  const g = spec.geometry;
  const out = [];
  rows.forEach((row, i) => {
    const r = firstRow + i;
    row.forEach((cell, j) => {
      const c = g.firstCol + j;
      if (cell.mode !== MODE_COVERED) {
        if (cell.blink) out.push([r, c]);
        return;
      }
      const [dr, dc] = anchorOffset(spec, cell.size);
      const anchorRow = rows[r + dr - firstRow];
      const anchor = anchorRow && anchorRow[c + dc - g.firstCol];
      if (anchor && anchor.blink && isAnchor(spec, anchor)) out.push([r, c]);
    });
  });
  return out;
}

// One cell on its own (for the palettes): an image cellWidth x cellHeight, drawn by renderCells.
// Double-size cells are drawn at normal size here.
export function renderCell(spec, cell, options = {}) {
  const g = spec.geometry;
  const blank = Object.freeze({ ch: " ", mode: MODE_TEXT, fg: spec.defaults.fg, bg: spec.defaults.bg,
    blink: false, inverse: false, underline: false, conceal: false, size: spec.size.normal });
  const row = new Array(g.cols).fill(blank);
  row[0] = cell.mode === MODE_TEXT ? { ...cell, size: spec.size.normal } : cell;
  const full = renderCells(spec, [row], g.firstRow + 1, options); // one row, below row 1
  const w = g.cellWidth;
  const h = g.cellHeight;
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) {
    data.set(full.data.subarray(y * full.width * 4, (y * full.width + w) * 4), y * w * 4);
  }
  return { width: w, height: h, data };
}

// Decode layers (as in .mtp.json, or an emulator frame) into rows of cells.
export function cellsFromLayers(spec, layers) {
  const f = spec.format.flags;
  const base = spec.format.flagBase;
  return layers.text.map((textRow, r) => {
    const text = Array.from(textRow);
    const mode = Array.from(layers.mode[r]);
    const fg = Array.from(layers.fg[r]);
    const bg = Array.from(layers.bg[r]);
    const flags = Array.from(layers.flags[r]);
    return text.map((t, c) => {
      const bits = flags[c].charCodeAt(0) - base;
      const size =
        (bits & f.doubleHeight ? spec.size.doubleHeight : 0) |
        (bits & f.doubleWidth ? spec.size.doubleWidth : 0);
      return Object.freeze({
        ch: mode[c] === MODE_COVERED ? "" : t,
        mode: mode[c],
        fg: Number(fg[c]),
        bg: Number(bg[c]),
        blink: !!(bits & f.blink),
        inverse: !!(bits & f.inverse),
        underline: !!(bits & f.underline),
        conceal: !!(bits & f.conceal),
        size,
      });
    });
  });
}
