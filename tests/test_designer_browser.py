"""The editor in a real (headless) browser: Edge or Chrome, driven by tools/cdp.py.

Skipped when neither browser is installed. GitHub's Windows and macOS runners have both.
These catch what the node tests cannot: the page's start-up order, layout, and events.
"""

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import cdp  # noqa: E402  (tools/ is not a package)

BROWSER = cdp.find_browser()
pytestmark = pytest.mark.skipif(BROWSER is None, reason="needs Edge or Chrome")

# How many pixels of a palette tile are pure white (255, 255, 255), read from its canvas.
TILE_WHITE = """(() => {
  const c = document.querySelector(%s + ' canvas');
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i] === 255 && d[i + 1] === 255 && d[i + 2] === 255) n++;
  return [n, c.width * c.height];
})()"""


def overlaps(a: dict, b: dict) -> bool:
    return (a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"]
            and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"])


async def check_editor(url: str) -> None:
    async with cdp.browser(BROWSER, url, window=(1500, 940)) as page:
        await page.wait_for("document.querySelectorAll('.glyph').length > 64")
        await page.wait_for("document.getElementById('st-device').textContent !== 'Audio: …'")

        # Palettes are painted at start-up, before any click: full block = all white.
        white, total = await page.js(TILE_WHITE % '"#mosaics .glyph[title=\\"mosaic 63\\"]"')
        assert white == total, f"full-block mosaic tile: {white} of {total} pixels white"
        white, total = await page.js(TILE_WHITE % '"#chars .glyph[title=\\"£\\"]"')
        assert 0 < white < total, "the £ tile has no ink"

        # The Virtual Minitel opens beside the canvas, not over it.
        await page.js("document.getElementById('btn-emulator').click()")
        await page.wait_for("!document.getElementById('vm').hidden")
        await asyncio.sleep(0.3)
        vm = await page.rect("#vm")
        canvas = await page.rect("#canvas-wrap")
        side = await page.rect(".side")
        assert not overlaps(vm, canvas), (vm, canvas)
        assert not overlaps(vm, side), (vm, side)
        assert vm["x"] >= 0 and vm["y"] >= 0
        assert vm["x"] + vm["width"] <= 1500 and vm["y"] + vm["height"] <= 940

        # It can be dragged by its title bar.
        title = await page.rect(".vm-title span")
        x, y = title["x"] + 10, title["y"] + 5
        await page.drag(x, y, x - 200, y + 40)
        moved = await page.rect("#vm")
        assert (round(moved["x"] - vm["x"]), round(moved["y"] - vm["y"])) == (-200, 40)

        await page.js("document.getElementById('vm-close').click()")
        assert not page.exceptions, page.exceptions


def test_editor_in_a_headless_browser(tmp_path: Path) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    port = cdp.free_port()
    with cdp.designer(pages, port):
        asyncio.run(check_editor(f"http://127.0.0.1:{port}/"))
