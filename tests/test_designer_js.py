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


def run_js(tmp_path: Path, renders: list[dict], edits: list[dict], cells: list[dict] = (),
           calls: list[dict] = ()) -> dict:
    job = tmp_path / "job.json"
    out = tmp_path / "out.json"
    job.write_text(
        json.dumps({"spec": editor_spec("test"), "renders": renders, "edits": edits,
                    "cells": list(cells), "calls": list(calls)}),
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
        # Both phases of a blink, in grey and in colour (PROTOCOL.md §9 [C]).
        for grey, hidden in ((True, False), (False, False), (True, True)):
            renders.append({
                "layers": grid_layers(screen.grid[first:]),
                "firstRow": first,
                "options": {"grey": grey, "reveal": screen.reveal, "blinkHidden": hidden},
            })
            expected.append((f"{name} grey={grey} blinkHidden={hidden}",
                             render_rgb(screen, grey=grey, show_row0=row0, blink_hidden=hidden)))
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
                blink = rng.choice([None, False, True])
                page.set_mosaic_pixel(x, y, on, fg, bg, blink)
                ops.append(["px", x, y, on, fg, bg, blink])
        edits.append({"ops": ops})
        expected.append(page_to_dict(page)["layers"])
    got = run_js(tmp_path, [], edits)["edits"]
    for i, (want, js) in enumerate(zip(expected, got, strict=True)):
        assert js == want, f"edit sequence {i} differs"


def test_palette_tiles_draw_the_cell(tmp_path: Path) -> None:
    """renderCell (the palette tiles) draws one cell exactly as Python draws it on the screen,
    and a full-block mosaic in white really is white (the tiles were once blank)."""
    from minitel_studio.emulator.cell import MODE_MOSAIC
    from minitel_studio.emulator.screen import Screen
    from minitel_studio.page.model import mosaic_char
    from minitel_studio.videotex.codes import CELL_HEIGHT, CELL_WIDTH, COLS

    cells = [
        Cell(mosaic_char(63), MODE_MOSAIC, 7, 0),
        Cell(mosaic_char(63), MODE_MOSAIC, 7, 0, underline=True),
        Cell(mosaic_char(21), MODE_MOSAIC, 3, 4),
        Cell("A"),
        Cell("é", fg=6, bg=1),
        Cell("£", inverse=True),
    ]
    got = run_js(tmp_path, [], [], [{"cell": _props(c), "options": {"grey": True}} for c in cells])
    for cell, js in zip(cells, got["cells"], strict=True):
        screen = Screen()
        screen[2, 1] = cell
        width, _, rgb = render_rgb(screen)
        row = 2 - FIRST_ROW
        want = b"".join(
            rgb[((row * CELL_HEIGHT + y) * width) * 3 : ((row * CELL_HEIGHT + y) * width + CELL_WIDTH) * 3]
            for y in range(CELL_HEIGHT)
        )
        assert (js["width"], js["height"]) == (CELL_WIDTH, CELL_HEIGHT)
        assert base64.b64decode(js["rgb"]) == want, cell
        assert width == COLS * CELL_WIDTH
    full_block = base64.b64decode(got["cells"][0]["rgb"])
    assert full_block == b"\xff" * len(full_block)  # every pixel white
    letter = base64.b64decode(got["cells"][3]["rgb"])
    assert b"\xff\xff\xff" in letter and b"\x00\x00\x00" in letter


# --- lines.js: the brushes' straight lines ------------------------------------------------------


def bresenham(x0: int, y0: int, x1: int, y1: int) -> list[list[int]]:
    """The reference line: every point, both ends included (the classic integer algorithm)."""
    points = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        points.append([x0, y0])
        if (x0, y0) == (x1, y1):
            return points
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def test_line_points_at_both_resolutions(tmp_path: Path) -> None:
    """Shift+click lines: mosaic pixels (80 x 72) and cells (40 x 24, columns 1-40, rows 1-24)."""
    rng = random.Random(7)
    lines = [(0, 0, 79, 71), (79, 0, 0, 71), (5, 5, 5, 5), (3, 60, 70, 2), (10, 4, 30, 4)]
    lines += [(rng.randrange(80), rng.randrange(72), rng.randrange(80), rng.randrange(72)) for _ in range(40)]
    lines += [(1, 1, 40, 24), (40, 3, 2, 20), (7, 12, 7, 1)]
    lines += [(rng.randint(1, 40), rng.randint(1, 24), rng.randint(1, 40), rng.randint(1, 24)) for _ in range(40)]
    got = run_js(tmp_path, [], [], calls=[{"module": "lines.js", "fn": "linePoints", "args": list(l)}
                                          for l in lines])["calls"]
    for (x0, y0, x1, y1), points in zip(lines, got, strict=True):
        assert points == bresenham(x0, y0, x1, y1)
        assert points[0] == [x0, y0] and points[-1] == [x1, y1]
        assert len(points) == max(abs(x1 - x0), abs(y1 - y0)) + 1  # no gaps, no repeats
        assert all(max(abs(a[0] - b[0]), abs(a[1] - b[1])) == 1 for a, b in zip(points, points[1:]))


def test_shift_drag_axis(tmp_path: Path) -> None:
    calls = [
        {"module": "lines.js", "fn": "chooseAxis", "args": [[10, 10], [10, 10]]},
        {"module": "lines.js", "fn": "chooseAxis", "args": [[10, 10], [13, 11]]},
        {"module": "lines.js", "fn": "chooseAxis", "args": [[10, 10], [9, 14]]},
        {"module": "lines.js", "fn": "chooseAxis", "args": [[10, 10], [12, 12]]},
        {"module": "lines.js", "fn": "lockToAxis", "args": [[10, 10], [30, 25], "h"]},
        {"module": "lines.js", "fn": "lockToAxis", "args": [[10, 10], [30, 25], "v"]},
    ]
    got = run_js(tmp_path, [], [], calls=calls)["calls"]
    assert got == [None, "h", "v", "h", [30, 10], [10, 25]]


# --- paste.js: converting and laying out pasted text --------------------------------------------


def paste(tmp_path: Path, texts: list[str], row: int = 2, col: int = 1, **opts) -> list[dict]:
    calls = [{"module": "paste.js", "fn": "layoutPaste",
              "args": ["$spec", t, {"row": row, "col": col, **opts}]} for t in texts]
    return run_js(tmp_path, [], [], calls=calls)["calls"]


def rows_of(result: dict) -> dict[int, str]:
    """The pasted text cells by row, with "#" for a dotted box and "." for a gap."""
    rows: dict[int, dict[int, str]] = {}
    for c in result["cells"]:
        rows.setdefault(c["row"], {})[c["col"]] = "#" if c.get("box") else c["ch"]
    return {r: "".join(cols.get(c, ".") for c in range(min(cols), max(cols) + 1))
            for r, cols in rows.items()}


def test_paste_substitutions_and_unsupported(tmp_path: Path) -> None:
    got = paste(tmp_path, ["“Ça coûte 5€ — ñ”", "ok 👍🏽 ok", "a^b", "ß and œ", "x\u00a0y…z", "æ «q» ‘s’"])
    assert rows_of(got[0]) == {2: '"Ça coûte 5EUR - n"'}
    assert (got[0]["replaced"], got[0]["unsupported"]) == (5, 0)  # “ € — ñ ”
    assert rows_of(got[1]) == {2: "ok # ok"}  # one emoji (with its skin tone) is one box
    assert (got[1]["replaced"], got[1]["unsupported"]) == (0, 1)
    assert rows_of(got[2]) == {2: "a↑b"}  # 0x5E shows as ↑ (PROTOCOL.md §12 [V])
    assert rows_of(got[3]) == {2: "ss and œ"}  # m1-telic lacks ß but has œ
    assert rows_of(got[4]) == {2: "x y...z"}
    assert rows_of(got[5]) == {2: 'ae "q" \'s\''}


def test_paste_wraps_at_words_from_the_caret_column(tmp_path: Path) -> None:
    words = "the quick brown fox jumps over the lazy dog " * 2
    got = paste(tmp_path, [words.strip()], row=3, col=21)[0]  # 20 columns: 21-40
    rows = rows_of(got)
    assert rows == {3: "the quick brown fox", 4: "jumps over the lazy", 5: "dog the quick brown",
                    6: "fox jumps over the", 7: "lazy dog"}
    assert all(c["col"] >= 21 for c in got["cells"])
    assert got["end"] == {"row": 7, "col": 29} and got["dropped"] == 0


def test_paste_splits_long_words_and_keeps_line_breaks_and_tabs(tmp_path: Path) -> None:
    long_word, lines, tabs = paste(tmp_path, ["A" * 25, "one\ntwo\r\nthree\rfour", "a\tb\tcdefg\th"],
                                   row=2, col=31)  # 10 columns: 31-40
    assert rows_of(long_word) == {2: "A" * 10, 3: "A" * 10, 4: "A" * 5}
    assert rows_of(lines) == {2: "one", 3: "two", 4: "three", 5: "four"}
    assert all(c["col"] >= 31 for c in lines["cells"])
    # Tab stops every 4 columns from the caret's column: a at 31, b at 35; cdefg does not fit
    # after the next tab (39), so it starts row 3, and h goes to its next stop (39).
    assert rows_of(tabs) == {2: "a   b", 3: "cdefg   h"}
    assert [c["col"] for c in tabs["cells"] if c["ch"] != " "] == [31, 35, 31, 32, 33, 34, 35, 39]


def test_paste_overflow_is_dropped_and_counted(tmp_path: Path) -> None:
    got = paste(tmp_path, ["12345678 " * 10], row=23, col=31)[0]
    assert set(rows_of(got)) == {23, 24}
    assert got["dropped"] == 8 * 8  # eight words of 8 did not fit
    assert got["end"]["row"] == 24
    notice = run_js(tmp_path, [], [], calls=[{"module": "paste.js", "fn": "pasteNotice", "args": [got]}])
    assert notice["calls"] == ["Pasted: 64 characters did not fit (past row 24) and were dropped."]


def test_paste_notice(tmp_path: Path) -> None:
    results = [{"replaced": 3, "unsupported": 1, "dropped": 0}, {"replaced": 0, "unsupported": 0, "dropped": 0},
               {"replaced": 1, "unsupported": 2, "dropped": 1}]
    got = run_js(tmp_path, [], [], calls=[{"module": "paste.js", "fn": "pasteNotice", "args": [r]}
                                          for r in results])["calls"]
    assert got == [
        "Pasted: 3 characters replaced, 1 unsupported (shown as a dotted box).",
        "",
        "Pasted: 1 character replaced, 2 unsupported (shown as dotted boxes); "
        "1 character did not fit (past row 24) and was dropped.",
    ]


# --- paste.js with "Wrap whole words" off: break exactly at column 40 ----------------------------


def test_paste_without_word_wrap_breaks_exactly_at_the_last_column(tmp_path: Path) -> None:
    prose, long_word, lines = paste(
        tmp_path, ["the quick brown fox jumps", "A" * 25, "abcdefghijkl\nmn\r\nop"],
        row=2, col=31, wrapWords=False)  # 10 columns: 31-40
    # Mid-word breaks, and the space at a break goes in the next cell, as typed.
    assert rows_of(prose) == {2: "the quick ", 3: "brown fox ", 4: "jumps"}
    assert rows_of(long_word) == {2: "A" * 10, 3: "A" * 10, 4: "A" * 5}
    # Every wrapped line continues at the caret's column; newlines still start a new line.
    assert rows_of(lines) == {2: "abcdefghij", 3: "kl", 4: "mn", 5: "op"}
    for result in (prose, long_word, lines):
        assert min(c["col"] for c in result["cells"]) == 31
        assert max(c["col"] for c in result["cells"]) == 40
    assert lines["end"] == {"row": 5, "col": 33}


def test_paste_with_and_without_word_wrap_differ_only_in_where_lines_break(tmp_path: Path) -> None:
    text = "Minitel Studio pastes this sentence at the caret."
    words, exact = (paste(tmp_path, [text], row=5, col=1, wrapWords=flag)[0] for flag in (True, False))
    assert rows_of(words) == {5: "Minitel Studio pastes this sentence at", 6: "the caret."}
    assert rows_of(exact) == {5: "Minitel Studio pastes this sentence at t", 6: "he caret."}
    # A long word at the end of the last row: both drop what does not fit, and count it.
    a, b = (paste(tmp_path, ["x " * 18 + "abcdefghij"], row=24, col=1, wrapWords=flag)[0]
            for flag in (True, False))
    assert a["dropped"] == 10 and rows_of(a) == {24: "x " * 17 + "x"}
    assert b["dropped"] == 6 and rows_of(b)[24].endswith("x abcd")


def test_paste_without_word_wrap_double_width_and_tabs(tmp_path: Path) -> None:
    wide, tabs = paste(tmp_path, ["abcdefg", "a\tb\tc"], row=3, col=35, wrapWords=False)  # 6 columns
    assert [(c["row"], c["col"], c["ch"]) for c in paste(tmp_path, ["abcd"], row=3, col=35,
                                                            wrapWords=False, wide=True)[0]["cells"]] == [
        (3, 35, "a"), (3, 37, "b"), (3, 39, "c"), (4, 35, "d")]
    assert rows_of(wide) == {3: "abcdef", 4: "g"}
    assert rows_of(tabs) == {3: "a   b ", 4: "c"}  # stops at 4 from the caret, then the row's end


# --- shortcuts.js: Alt+letter (⌥+letter on a Mac) ------------------------------------------------


def test_tool_shortcuts_match_the_key_code_with_alt_only(tmp_path: Path) -> None:
    def ev(code: str, **mods) -> dict:
        return {"code": code, "altKey": True, "ctrlKey": False, "metaKey": False, "shiftKey": False,
                **mods}

    events = [ev("KeyT"), ev("KeyB"), ev("KeyH"), ev("KeyX"), ev("KeyP"),
              ev("KeyC"), ev("KeyE"), ev("KeyI"),  # ç and the é/ê dead keys on a Mac: not tools
              ev("KeyT", altKey=False), ev("KeyT", ctrlKey=True),  # Ctrl+Alt is AltGr on Windows
              ev("KeyT", metaKey=True), ev("KeyT", shiftKey=True), ev("Digit1")]
    calls = [{"module": "shortcuts.js", "fn": "toolForKey", "args": [e]} for e in events]
    calls += [{"module": "shortcuts.js", "fn": "shortcutLabel", "args": [t, mac]}
              for t in ("text", "charbrush") for mac in (False, True)]
    calls += [{"module": "shortcuts.js", "fn": "isMacPlatform", "args": [p]}
              for p in ("MacIntel", "macOS", "Win32", "Windows", "Linux x86_64", None)]
    calls += [{"module": "shortcuts.js", "fn": "toolTitle", "args": ["Eraser", "eraser", "click", m]}
              for m in (False, True)]
    got = run_js(tmp_path, [], [], calls=calls)["calls"]
    assert got[:13] == ["text", "brush", "charbrush", "eraser", "eyedropper",
                        None, None, None, None, None, None, None, None]
    assert got[13:17] == ["Alt+T", "⌥T", "Alt+H", "⌥H"]
    assert got[17:23] == [True, True, False, False, False, False]
    assert got[23:] == ["Eraser (Alt+X): click", "Eraser (⌥X): click"]


def test_trace_shortcut_is_alt_o_only(tmp_path: Path) -> None:
    def ev(code: str, **mods) -> dict:
        return {"code": code, "altKey": True, "ctrlKey": False, "metaKey": False, "shiftKey": False,
                **mods}

    events = [ev("KeyO"), ev("KeyO", altKey=False), ev("KeyO", ctrlKey=True),
              ev("KeyO", metaKey=True), ev("KeyO", shiftKey=True), ev("KeyT")]
    calls = [{"module": "shortcuts.js", "fn": "isTraceKey", "args": [e]} for e in events]
    calls += [{"module": "shortcuts.js", "fn": "toolForKey", "args": [ev("KeyO")]}]
    calls += [{"module": "shortcuts.js", "fn": "keyLabel", "args": ["KeyO", m]} for m in (False, True)]
    got = run_js(tmp_path, [], [], calls=calls)["calls"]
    assert got[:6] == [True, False, False, False, False, False]
    assert got[6] is None  # not a tool
    assert got[7:] == ["Alt+O", "⌥O"]


# --- trace.js: the tracing image's geometry ------------------------------------------------------


def test_trace_geometry_fit_and_fill(tmp_path: Path) -> None:
    area = (640, 480)  # the page area (40 x 24 cells of 8 x 10) at zoom 2
    calls = [{"module": "trace.js", "fn": "traceGeometry", "args": [w, h, *area, mode]}
             for (w, h) in ((160, 60), (300, 600), (320, 240)) for mode in ("fit", "fill")]
    calls += [{"module": "trace.js", "fn": "isTraceImage", "args": [t, n]} for t, n in (
        ("image/png", "a.png"), ("image/jpeg", "a.jpg"), ("image/gif", "a.gif"),
        ("image/webp", "a.webp"), ("", "photo.JPEG"), ("image/svg+xml", "a.svg"),
        ("text/plain", "a.png"), ("", "notes.txt"))]
    got = run_js(tmp_path, [], [], calls=calls)["calls"]
    box = lambda left, top, width, height: {"left": left, "top": top, "width": width, "height": height}  # noqa: E731
    assert got[0] == box(0, 120, 640, 240)     # wide image, Fit: full width, letterboxed
    assert got[1] == box(-320, 0, 1280, 480)   # wide image, Fill: full height, sides cropped
    assert got[2] == box(200, 0, 240, 480)     # tall image, Fit: full height
    assert got[3] == box(0, -400, 640, 1280)   # tall image, Fill: full width, top and bottom cropped
    assert got[4] == got[5] == box(0, 0, 640, 480)  # the page's own 4:3: both the same
    assert got[6:] == [True, True, True, True, True, False, False, False]
