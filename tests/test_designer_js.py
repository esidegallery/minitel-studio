"""The designer's JavaScript must match Python exactly: renderer.js draws the same pixels as
render_rgb, and model.js makes the same page as page/model.py for the same edits.

Runs the JS under node (tests/js/harness.mjs). Skipped when node 22 or newer is not installed;
node is a test tool here, never a dependency of the app (DECISIONS.md).
"""

import base64
import json
import random
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import pytest
from pagegen import random_cell, random_page

from minitel_studio.demo import demo_page
from minitel_studio.designer.spec import editor_spec
from minitel_studio.emulator.cell import Cell
from minitel_studio.emulator.interpreter import emulate
from minitel_studio.emulator.render import render_rgb
from minitel_studio.page.io import grid_layers, page_to_dict
from minitel_studio.page.model import MOSAIC_HEIGHT, MOSAIC_WIDTH, Page
from minitel_studio.videotex.codes import FIRST_COL, FIRST_ROW, LAST_COL, LAST_ROW, STATUS_ROW

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "src" / "minitel_studio" / "designer" / "static" / "js"
HARNESS = Path(__file__).parent / "js" / "harness.mjs"
MIN_NODE = 22  # runs .js ES modules without a package.json


def _node() -> str | None:
    node = shutil.which("node")
    if node is None:
        return None
    out = subprocess.run([node, "--version"], capture_output=True, text=True, check=False)
    try:
        major = int(out.stdout.strip().lstrip("v").split(".")[0])
    except ValueError:
        return None
    return node if major >= MIN_NODE else None


NODE = _node()
pytestmark = pytest.mark.skipif(NODE is None, reason=f"needs node {MIN_NODE}+ on PATH")


def run_js(tmp_path: Path, renders: list[dict], edits: list[dict]) -> dict:
    job = tmp_path / "job.json"
    out = tmp_path / "out.json"
    job.write_text(
        json.dumps({"spec": editor_spec("test"), "renders": renders, "edits": edits}),
        encoding="utf-8",
    )
    result = subprocess.run(
        [NODE, str(HARNESS), str(JS_DIR), str(job), str(out)],
        capture_output=True, text=True, check=False, timeout=300,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def _screens() -> list[tuple[str, object, bool]]:
    """(name, screen, show_row0) for every kind of screen we have."""
    screens = [("demo", emulate(demo_page()), True)]
    for path in sorted((ROOT / "tests" / "data").glob("*.vdt")):
        screen = emulate(path.read_bytes())
        screens.append((path.stem, screen, True))
        if path.stem == "attributes":
            revealed = emulate(path.read_bytes())
            revealed.reveal = True
            screens.append(("attributes-revealed", revealed, True))
    rng = random.Random(2026)
    for i in range(25):
        screens.append((f"random{i}", random_page(rng).to_screen(), False))
    return screens


def test_renderer_draws_the_same_pixels_as_python(tmp_path: Path) -> None:
    renders, expected = [], []
    for name, screen, row0 in _screens():
        first = STATUS_ROW if row0 else FIRST_ROW
        for grey in (True, False):
            renders.append({
                "layers": grid_layers(screen.grid[first:]),
                "firstRow": first,
                "options": {"grey": grey, "reveal": screen.reveal},
            })
            expected.append((f"{name} grey={grey}", render_rgb(screen, grey=grey, show_row0=row0)))
    got = run_js(tmp_path, renders, [])["renders"]
    for (name, (width, height, rgb)), js in zip(expected, got, strict=True):
        assert (js["width"], js["height"]) == (width, height), name
        js_rgb = base64.b64decode(js["rgb"])
        if js_rgb != rgb:
            first_diff = next(i for i, (a, b) in enumerate(zip(js_rgb, rgb)) if a != b) // 3
            pytest.fail(f"{name}: first different pixel at x={first_diff % width}, "
                        f"y={first_diff // width}")


def _props(cell: Cell) -> dict:
    props = asdict(cell)
    props["size"] = int(cell.size)
    return props


def test_model_edits_match_python(tmp_path: Path) -> None:
    rng = random.Random(7)
    edits, expected = [], []
    for _ in range(150):
        page = Page()
        ops: list[list] = []
        for _ in range(rng.choice([10, 60, 250])):
            if rng.random() < 0.6:
                row, col = rng.randint(FIRST_ROW, LAST_ROW), rng.randint(FIRST_COL, LAST_COL)
                cell = random_cell(rng)
                written = page.set_cell(row, col, cell)
                assert written.mode == cell.mode
                ops.append(["cell", row, col, _props(cell)])
            else:
                x, y = rng.randrange(MOSAIC_WIDTH), rng.randrange(MOSAIC_HEIGHT)
                on = rng.random() < 0.7
                fg = rng.choice([None, rng.randrange(8)])
                bg = rng.choice([None, rng.randrange(8)])
                page.set_mosaic_pixel(x, y, on, fg, bg)
                ops.append(["px", x, y, on, fg, bg])
        edits.append({"ops": ops})
        expected.append(page_to_dict(page)["layers"])
    got = run_js(tmp_path, [], edits)["edits"]
    for i, (want, js) in enumerate(zip(expected, got, strict=True)):
        assert js == want, f"edit sequence {i} differs"
