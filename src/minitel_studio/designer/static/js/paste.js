// Paste in the Text tool: turn any pasted text into characters this Minitel can show, then lay
// it out from the caret. Pure functions (no page, no DOM), so tests/test_designer_js.py can run
// them under node. The editor applies the result as one undo step.
//
// Conversion, character by character (a "character" is what the reader sees: an emoji made of
// several code points is one):
//   1. a character this Minitel has is kept ("^" becomes "↑", PROTOCOL.md §12 [V]);
//   2. otherwise a substitution: typographic quotes, dashes, ellipsis, odd spaces, ligatures,
//      "€", ß (when the profile lacks it), or an accented letter without its accent;
//   3. otherwise a dotted box (a separated full-block mosaic): "unsupported".

const SUBSTITUTIONS = new Map([
  ...[..."‘’‚‛′‹›"].map((c) => [c, "'"]),
  ...[..."“”„‟″«»"].map((c) => [c, '"']),
  ...[..."‐‑‒–—―−"].map((c) => [c, "-"]),
  ["…", "..."],
  // No-break and other spaces become a plain space; zero-width ones disappear.
  ...[..."               　"]
    .map((c) => [c, " "]),
  ...[..."​‌‍⁠﻿"].map((c) => [c, ""]),
  ["æ", "ae"],
  ["Æ", "AE"],
  ["€", "EUR"],
]);

// Used only when the device profile lacks the character (ß on m1-telic; œ is kept).
const IF_UNSUPPORTED = new Map([["ß", "ss"], ["œ", "oe"], ["Œ", "OE"]]);

const TAB_STOP = 4;

// True if this Minitel can show `ch` as a text cell.
export function canShow(spec, ch) {
  return ch in spec.font.glyphs && ch !== spec.errorGlyph && !spec.profile.unsupported.includes(ch);
}

// The text cells for one pasted character: {text, kind}, kind "same" | "replaced" | "unsupported".
export function convertChar(spec, ch) {
  const one = spec.aliases[ch] ?? ch;
  if (canShow(spec, one)) return { text: one, kind: one === ch ? "same" : "replaced" };
  // (Only characters this Minitel cannot show get here, so ß -> ss applies only when it lacks ß.)
  const sub = SUBSTITUTIONS.get(ch) ?? IF_UNSUPPORTED.get(ch);
  if (sub !== undefined && [...sub].every((c) => canShow(spec, c))) return { text: sub, kind: "replaced" };
  // An accent the Minitel lacks (ñ, å, ő...): keep the base letter.
  const base = ch.normalize("NFD").replace(/\p{M}/gu, "");
  if (base !== ch && base.length > 0 && [...base].every((c) => canShow(spec, c))) {
    return { text: base, kind: "replaced" };
  }
  return { text: "", kind: "unsupported" };
}

// Split text into what a reader sees as single characters.
function graphemes(text) {
  if (typeof Intl !== "undefined" && Intl.Segmenter) {
    return [...new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(text)].map((s) => s.segment);
  }
  return [...text];
}

// One pasted line as units: {ch} for a text cell, {box: true} for a dotted box, {tab: true}.
function lineUnits(spec, line, counts) {
  const units = [];
  for (const g of graphemes(line.normalize("NFC"))) {
    if (g === "\t") {
      units.push({ tab: true });
      continue;
    }
    const { text, kind } = convertChar(spec, g);
    if (kind === "replaced") counts.replaced++;
    if (kind === "unsupported") {
      counts.unsupported++;
      units.push({ box: true });
    } else {
      for (const c of text) units.push({ ch: c });
    }
  }
  return units;
}

// Words and runs of spaces, in order.
function tokens(units) {
  const out = [];
  for (const u of units) {
    const kind = u.tab ? "tab" : u.ch === " " ? "space" : "word";
    const last = out[out.length - 1];
    if (kind === "word" && last && last.kind === "word") last.units.push(u);
    else out.push({ kind, units: [u] });
  }
  return out;
}

// Lay out `text` from (row, col). With `wrapWords` (the default, "Wrap whole words" in the
// editor), lines wrap at word boundaries back to `col`, and a word longer than the space from
// `col` to the last column is split. Without it, lines break exactly at the last column, even in
// the middle of a word, and every character goes in the next cell, spaces included. Either way,
// "\n" or "\r\n" starts a new row at `col`, and a tab moves to the next multiple of 4 columns
// from `col`. A double-width character takes two columns, and with double height each row takes
// two. What does not fit by the last row is dropped and counted.
// Returns {cells: [{row, col, ch} | {row, col, box: true}], replaced, unsupported, dropped, end}.
export function layoutPaste(spec, text, { row, col, wide = false, tall = false, wrapWords = true }) {
  const g = spec.geometry;
  const avail = g.lastCol - col + 1;
  const w = Math.min(wide ? 2 : 1, avail);
  const h = tall ? 2 : 1;
  const counts = { replaced: 0, unsupported: 0 };
  const cells = [];
  let dropped = 0;
  let r = row;
  let x = 0; // columns used on this row, from `col`
  let end = { row, col };

  const put = (u) => {
    if (r > g.lastRow) {
      if (u.box || u.ch !== " ") dropped++;
      return;
    }
    cells.push(u.box ? { row: r, col: col + x, box: true } : { row: r, col: col + x, ch: u.ch });
    x += w;
    end = { row: r, col: Math.min(g.lastCol, col + x) };
  };
  const newRow = () => {
    r += h;
    x = 0;
  };

  // Spaces (and tabs) wait in `gap` until a word follows on the same row: spaces at a wrap are
  // dropped, so a paste never blanks the cells at the end of a row it wraps from.
  const lines = text.split(/\r\n|\r|\n/);
  lines.forEach((line, i) => {
    if (i > 0) {
      newRow();
      if (r <= g.lastRow) end = { row: r, col };
    }
    if (!wrapWords) {
      // Exactly as typed: each unit in the next cell, a new row when this one is full.
      for (const u of lineUnits(spec, line, counts)) {
        if (u.tab) {
          const stop = Math.min(avail, (Math.floor(x / TAB_STOP) + 1) * TAB_STOP);
          while (x + w <= stop) put({ ch: " " });
          continue;
        }
        if (x + w > avail) newRow();
        put(u);
      }
      return;
    }
    let gap = 0; // columns of pending space
    for (const t of tokens(lineUnits(spec, line, counts))) {
      if (t.kind === "tab") {
        gap = (Math.floor((x + gap) / TAB_STOP) + 1) * TAB_STOP - x;
      } else if (t.kind === "space") {
        gap += t.units.length * w;
      } else {
        const len = t.units.length * w;
        if (x + gap + len > avail && x > 0 && len <= avail) {
          newRow(); // the word moves down whole
        } else {
          while (gap > 0 && x + w <= avail) {
            put({ ch: " " });
            gap -= w;
          }
        }
        gap = 0;
        for (const u of t.units) {
          if (x + w > avail) newRow(); // a word longer than the row is split
          put(u);
        }
      }
    }
    while (gap > 0 && x + w <= avail) { // spaces at the end of a line are kept if they fit
      put({ ch: " " });
      gap -= w;
    }
  });
  return { cells, ...counts, dropped, end };
}

// The notice after a paste, or "" when every character went in as it was.
export function pasteNotice(result) {
  const parts = [];
  const n = (count, one, many) => `${count} ${count === 1 ? one : many}`;
  if (result.replaced || result.unsupported) {
    const what = [];
    if (result.replaced) what.push(`${n(result.replaced, "character", "characters")} replaced`);
    if (result.unsupported) {
      what.push(`${result.unsupported} unsupported (shown as ${result.unsupported === 1 ? "a dotted box" : "dotted boxes"})`);
    }
    parts.push(what.join(", "));
  }
  if (result.dropped) {
    parts.push(`${n(result.dropped, "character", "characters")} did not fit (past row 24) and ${result.dropped === 1 ? "was" : "were"} dropped`);
  }
  return parts.length ? `Pasted: ${parts.join("; ")}.` : "";
}
