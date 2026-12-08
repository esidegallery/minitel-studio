// The page being edited: 24 rows x 40 columns of cells, as in page/model.py.
//
// The editing rules are ports of the Python ones (Page.set_cell, place, fit_size,
// set_mosaic_pixel), so a page edited here saves to exactly what Python would make.
// tests/test_designer_js.py replays random edits in both and compares the saved layers.
// The server still validates every page it saves or compiles.

import {
  MODE_COVERED,
  MODE_MOSAIC,
  MODE_TEXT,
  coveredOffsets,
  isAnchor,
  mosaicBits,
  mosaicChar,
  cellsFromLayers,
} from "./renderer.js";

export function makeCell(spec, props = {}) {
  return Object.freeze({
    ch: " ",
    mode: MODE_TEXT,
    fg: spec.defaults.fg,
    bg: spec.defaults.bg,
    blink: false,
    inverse: false,
    underline: false,
    conceal: false,
    size: spec.size.normal,
    ...props,
  });
}

export function sameCell(a, b) {
  return (
    a.ch === b.ch && a.mode === b.mode && a.fg === b.fg && a.bg === b.bg &&
    a.blink === b.blink && a.inverse === b.inverse && a.underline === b.underline &&
    a.conceal === b.conceal && a.size === b.size
  );
}

export class Page {
  constructor(spec) {
    this.spec = spec;
    this.name = "untitled";
    this.regions = [];
    this.meta = {};
    this.cursor = false;
    this.clear = true;
    this.blank = makeCell(spec);
    this.cells = Page.blankGrid(spec, this.blank);
  }

  static blankGrid(spec, blank) {
    const g = spec.geometry;
    const rows = g.lastRow - g.firstRow + 1;
    return Array.from({ length: rows }, () => new Array(g.cols).fill(blank));
  }

  get g() {
    return this.spec.geometry;
  }

  inBounds(row, col) {
    const g = this.g;
    return row >= g.firstRow && row <= g.lastRow && col >= g.firstCol && col <= g.lastCol;
  }

  get(row, col) {
    if (!this.inBounds(row, col)) throw new RangeError(`no page cell at row ${row}, column ${col}`);
    return this.cells[row - this.g.firstRow][col - this.g.firstCol];
  }

  setRaw(row, col, cell) {
    this.cells[row - this.g.firstRow][col - this.g.firstCol] = cell;
  }

  snapshot() {
    return this.cells.map((row) => row.slice());
  }

  restore(snapshot) {
    this.cells = snapshot.map((row) => row.slice());
  }

  // --- the Minitel's placement rules (emulator/cell.py) ------------------------------------

  fitSize(size, row, col) {
    const s = this.spec.size;
    const g = this.g;
    if (size === s.normal || (row > g.firstRow && col < g.lastCol)) return size;
    if (size & s.doubleHeight && row <= g.firstRow) size &= ~s.doubleHeight;
    if (size & s.doubleWidth && col === g.lastCol) size &= ~s.doubleWidth;
    return size;
  }

  releaseAnchor(row, col) {
    const old = this.get(row, col);
    if (!isAnchor(this.spec, old)) return;
    for (const [dr, dc, direction] of coveredOffsets(this.spec, old.size)) {
      const r = row + dr;
      const c = col + dc;
      if (!this.inBounds(r, c)) continue;
      const covered = this.get(r, c);
      if (covered.mode === MODE_COVERED && covered.size === direction) {
        this.setRaw(r, c, makeCell(this.spec, { fg: old.fg, bg: old.bg }));
      }
    }
  }

  place(cell, row, col) {
    const offsets = cell.mode === MODE_TEXT ? coveredOffsets(this.spec, cell.size) : [];
    this.releaseAnchor(row, col);
    for (const [dr, dc] of offsets) this.releaseAnchor(row + dr, col + dc);
    this.setRaw(row, col, cell);
    for (const [dr, dc, direction] of offsets) {
      this.setRaw(
        row + dr,
        col + dc,
        makeCell(this.spec, { ch: "", mode: MODE_COVERED, fg: cell.fg, bg: cell.bg, size: direction }),
      );
    }
  }

  // Write a cell as the Minitel would. Returns the cell as written (its size may shrink).
  setCell(row, col, cell) {
    if (!this.inBounds(row, col)) throw new RangeError(`no page cell at row ${row}, column ${col}`);
    if (cell.mode === MODE_TEXT) {
      const size = this.fitSize(cell.size, row, col);
      if (size !== cell.size) cell = makeCell(this.spec, { ...cell, size });
    } else if (cell.size !== this.spec.size.normal) {
      cell = makeCell(this.spec, { ...cell, size: this.spec.size.normal });
    }
    this.place(cell, row, col);
    return cell;
  }

  // One pixel of the 80 x 72 mosaic grid. fg/bg (blink) of null keep the cell's colours (blink).
  setMosaicPixel(x, y, on, fg = null, bg = null, blink = null) {
    const g = this.g;
    if (!(x >= 0 && x < g.mosaicWidth && y >= 0 && y < g.mosaicHeight)) {
      throw new RangeError(`no mosaic pixel at (${x}, ${y})`);
    }
    const row = g.firstRow + Math.floor(y / 3);
    const col = g.firstCol + Math.floor(x / 2);
    const bit = 1 << ((y % 3) * 2 + (x % 2));
    let old = this.get(row, col);
    if (old.mode !== MODE_MOSAIC) {
      if (!on) return;
      old = makeCell(this.spec, {
        ch: mosaicChar(this.spec, 0),
        mode: MODE_MOSAIC,
        fg: old.mode === MODE_TEXT ? old.fg : this.blank.fg,
        bg: old.bg,
        blink: old.blink,
        conceal: old.conceal,
      });
    }
    let bits = mosaicBits(this.spec, old.ch.charCodeAt(0));
    bits = on ? bits | bit : bits & ~bit;
    this.setCell(row, col, makeCell(this.spec, {
      ...old,
      ch: mosaicChar(this.spec, bits),
      fg: fg === null ? old.fg : fg,
      bg: bg === null ? old.bg : bg,
      blink: blink === null ? old.blink : blink,
    }));
  }

  clearAll() {
    this.cells = Page.blankGrid(this.spec, this.blank);
  }

  // --- serial attribute zones (page/compiler.py) ------------------------------------------

  // The column of the nearest delimiter (space or mosaic) left of (row, col), or null.
  delimiterLeft(row, col) {
    for (let c = col - 1; c >= this.g.firstCol; c--) {
      const cell = this.get(row, c);
      if (cell.mode !== MODE_COVERED && isDelimiter(cell)) return c;
    }
    return null;
  }

  // --- .mtp.json ----------------------------------------------------------------------------

  toDict() {
    const f = this.spec.format;
    const layers = Object.fromEntries(f.layers.map((name) => [name, []]));
    for (const row of this.cells) {
      const parts = { text: [], mode: [], fg: [], bg: [], flags: [] };
      for (const cell of row) {
        parts.text.push(cell.mode === MODE_COVERED ? " " : cell.ch);
        parts.mode.push(cell.mode);
        parts.fg.push(String(cell.fg));
        parts.bg.push(String(cell.bg));
        parts.flags.push(String.fromCharCode(f.flagBase + flagBits(this.spec, cell)));
      }
      for (const name of f.layers) layers[name].push(parts[name].join(""));
    }
    return {
      format: f.format,
      version: f.version,
      name: this.name,
      layers,
      regions: this.regions,
      page: { cursor: this.cursor, clear: this.clear },
      meta: this.meta,
    };
  }

  static fromDict(spec, data) {
    const page = new Page(spec);
    page.name = data.name;
    page.regions = data.regions || [];
    page.meta = data.meta || {};
    page.cursor = !!(data.page && data.page.cursor);
    page.clear = !(data.page && data.page.clear === false);
    page.cells = cellsFromLayers(spec, data.layers);
    return page;
  }
}

export function flagBits(spec, cell) {
  const f = spec.format.flags;
  return (
    (cell.blink ? f.blink : 0) |
    (cell.inverse ? f.inverse : 0) |
    (cell.underline ? f.underline : 0) |
    (cell.conceal ? f.conceal : 0) |
    (cell.size & spec.size.doubleHeight ? f.doubleHeight : 0) |
    (cell.size & spec.size.doubleWidth ? f.doubleWidth : 0)
  );
}

export function isDelimiter(cell) {
  return cell.mode === MODE_MOSAIC || (cell.mode === MODE_TEXT && cell.ch === " ");
}

// The zone a text cell needs: background, conceal, underline.
export function zoneOf(cell) {
  return [cell.bg, cell.conceal, cell.underline];
}

// The zone a delimiter starts. After a mosaic, lining is off.
export function delimiterZone(cell) {
  return [cell.bg, cell.conceal, cell.mode === MODE_MOSAIC ? false : cell.underline];
}

export function sameZone(a, b) {
  return a[0] === b[0] && a[1] === b[1] && a[2] === b[2];
}
