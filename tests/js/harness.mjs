// Runs the designer's JavaScript under node for tests/test_designer_js.py.
// Usage: node harness.mjs <static/js dir> <job.json> <out file>
// A job is {"spec": ..., "renders": [...], "edits": [...], "cells": [...], "calls": [...]}; see
// the Python test for the shapes.
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { join } from "node:path";

const [jsDir, jobPath, outPath] = process.argv.slice(2);
const { renderCell, renderCells, cellsFromLayers } = await import(pathToFileURL(join(jsDir, "renderer.js")).href);
const { Page, makeCell } = await import(pathToFileURL(join(jsDir, "model.js")).href);

const job = JSON.parse(readFileSync(jobPath, "utf8"));
const spec = job.spec;
const out = { renders: [], edits: [], cells: [] };

for (const r of job.renders) {
  const rows = cellsFromLayers(spec, r.layers);
  const { width, height, data } = renderCells(spec, rows, r.firstRow, r.options);
  const rgb = Buffer.alloc(width * height * 3);
  for (let i = 0, j = 0; i < data.length; i += 4, j += 3) {
    rgb[j] = data[i];
    rgb[j + 1] = data[i + 1];
    rgb[j + 2] = data[i + 2];
  }
  out.renders.push({ width, height, rgb: rgb.toString("base64") });
}

for (const c of job.cells || []) {
  const { width, height, data } = renderCell(spec, makeCell(spec, c.cell), c.options);
  const rgb = Buffer.alloc(width * height * 3);
  for (let i = 0, j = 0; i < data.length; i += 4, j += 3) {
    rgb[j] = data[i];
    rgb[j + 1] = data[i + 1];
    rgb[j + 2] = data[i + 2];
  }
  out.cells.push({ width, height, rgb: rgb.toString("base64") });
}

for (const e of job.edits) {
  const page = new Page(spec);
  for (const op of e.ops) {
    if (op[0] === "cell") {
      const [, row, col, props] = op;
      page.setCell(row, col, makeCell(spec, props));
    } else {
      const [, x, y, on, fg, bg, blink] = op;
      page.setMosaicPixel(x, y, on, fg, bg, blink ?? null);
    }
  }
  out.edits.push(page.toDict().layers);
}

// Calls of exported functions: {module: "paste.js", fn: "layoutPaste", args: [...]}. An
// argument "$spec" is replaced by the spec.
out.calls = [];
for (const call of job.calls || []) {
  const mod = await import(pathToFileURL(join(jsDir, call.module)).href);
  const args = call.args.map((a) => (a === "$spec" ? spec : a));
  out.calls.push(mod[call.fn](...args));
}
writeFileSync(outPath, JSON.stringify(out));
