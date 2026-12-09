"""The editor in a real (headless) browser: Edge or Chrome, driven by tools/cdp.py.

Skipped when neither browser is installed. GitHub's Windows and macOS runners have both.
These catch what the node tests cannot: the page's start-up order, layout, and events.
"""

import asyncio
import sys
from pathlib import Path

import pytest

from minitel_studio.page import io
from minitel_studio.videotex.codes import BLINK_HIDDEN_S, BLINK_SHOWN_S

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


# The characters of one page row, from the editor's own page (window.minitelStudio).
ROW_TEXT = "minitelStudio.page().layers.text[%d - 1]"
ROW_FLAGS = "minitelStudio.page().layers.flags[%d - 1]"


async def click_cell(page: cdp.Cdp, row: int, col: int) -> None:
    r = await page.rect("#canvas")
    x = r["x"] + (col - 0.5) * r["width"] / 40
    y = r["y"] + (row + 0.5) * r["height"] / 25  # row 0 is the strip at the top
    await page.mouse("mousePressed", x, y)
    await page.mouse("mouseReleased", x, y, buttons=0)


async def ready(page: cdp.Cdp) -> None:
    await page.wait_for("document.querySelectorAll('.glyph').length > 64")
    await page.wait_for("window.minitelStudio !== undefined")


async def check_typing_carries_on(url: str) -> None:
    """Clicks in the side panel must not stop typing, and Space or Enter must type into the
    page, never click the checkbox or button again. Real mouse clicks and key presses."""
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await click_cell(page, 5, 2)
        await page.key("A")
        await page.key("B")
        await page.click('#fg-swatches [data-code="1"]')
        await page.key("C")
        row = await page.js(ROW_TEXT % 5)
        assert row[1:4] == "ABC", row
        assert await page.js("document.activeElement.id") == "canvas-wrap"

        # Tick Inverse, then Space, D, Enter, E: all typed; Inverse stays ticked.
        await page.click("#attr-inverse")
        assert await page.js("document.getElementById('attr-inverse').checked")
        await page.key(" ")
        await page.key("D")
        assert await page.js("document.getElementById('attr-inverse').checked"), "Space re-ticked"
        await page.key("Enter")
        assert await page.js("document.getElementById('attr-inverse').checked"), "Enter re-ticked"
        await page.key("E")
        assert (await page.js(ROW_TEXT % 5))[1:6] == "ABC D"
        assert (await page.js(ROW_TEXT % 6))[1] == "E", "Enter did not start the next line"
        flags = await page.js(ROW_FLAGS % 5)
        assert (ord(flags[5]) - io.FLAG_BASE) & io.FLAG_INVERSE, "D is not inverse"

        # A tool button, then Space: a space is typed and the tool is not clicked again.
        await page.click("[data-tool=text]")
        await page.key(" ")
        assert await page.js("minitelStudio.caret().col") == 4
        # The page name keeps its focus while it is edited.
        await page.click("#page-name")
        await page.key("x")
        assert (await page.js("document.getElementById('page-name').value")).endswith("x")
        assert (await page.js(ROW_TEXT % 6))[1:4] == "E  "
        assert not page.exceptions, page.exceptions


# Inside the page: wait for the middle of the shown phase of a blink, read the cell's pixels,
# wait 0.5 s (the hidden phase), read them again. Returns the white pixels in each reading.
BLINK_FRAMES = """(async () => {
  const canvas = document.querySelector(%s);
  const [x, y, w, h] = [%f, %f, %f, %f].map(Math.round);
  const ctx = canvas.getContext('2d');
  const white = () => {
    const d = ctx.getImageData(x + 1, y + 1, w - 2, h - 2).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i] > 250 && d[i + 1] > 250 && d[i + 2] > 250) n++;
    return n;
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // Sample the middle of the shown phase, then the middle of the hidden phase (blink.js).
  const [shown, hidden] = [%d, %d];
  const period = shown + hidden;
  await sleep((period + shown / 2 - (Date.now() %% period)) %% period);
  const first = white();
  await sleep(shown / 2 + hidden / 2);
  return [first, white()];
})()"""


BLINK_MS = (round(BLINK_SHOWN_S * 1000), round(BLINK_HIDDEN_S * 1000))  # 1 s, 1 s (§9 [V])


async def check_blink(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await page.click("#attr-blink")
        await click_cell(page, 10, 5)
        await page.key("X")
        await page.click("#attr-blink")
        await page.key("Y")
        flags = await page.js(ROW_FLAGS % 10)
        blinks = [bool((ord(f) - io.FLAG_BASE) & io.FLAG_BLINK) for f in flags[4:6]]
        assert blinks == [True, False], flags  # X blinks, Y does not

        zoom = await page.js("Number(document.getElementById('zoom').value)")
        cw, ch = 8 * zoom, 10 * zoom
        shown, hidden = await page.js(BLINK_FRAMES % ('"#canvas"', 4 * cw, 10 * ch, cw, ch, *BLINK_MS))
        assert shown > 0 and hidden == 0, ("editor, blinking X", shown, hidden)
        steady = await page.js(BLINK_FRAMES % ('"#canvas"', 5 * cw, 10 * ch, cw, ch, *BLINK_MS))
        assert steady[0] == steady[1] > 0, ("editor, steady Y", steady)

        # The same page on the Virtual Minitel, through compiler and emulator.
        await page.click("#btn-emulator")
        await page.wait_for("!document.getElementById('vm').hidden")
        await page.wait_for("document.getElementById('vm-progress').value >= 1", timeout=30)
        scale = await page.js("Number(document.getElementById('vm-scale').value)")
        cw, ch = 8 * scale, 10 * scale
        shown, hidden = await page.js(BLINK_FRAMES % ('"#vm-canvas"', 4 * cw, 10 * ch, cw, ch, *BLINK_MS))
        assert shown > 0 and hidden == 0, ("Virtual Minitel, blinking X", shown, hidden)
        steady = await page.js(BLINK_FRAMES % ('"#vm-canvas"', 5 * cw, 10 * ch, cw, ch, *BLINK_MS))
        assert steady[0] == steady[1] > 0, ("Virtual Minitel, steady Y", steady)
        assert not page.exceptions, page.exceptions


MODAL_TEXT = "document.getElementById('modal').hidden ? null : document.getElementById('modal-body').innerText"


async def check_send_flow(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await page.js(cdp.MINITEL_STUB)

        # The card is missing: a clear message, and nothing is sent.
        await page.js("stub.card = false")
        await page.click("#btn-minitel")
        await page.wait_for("!document.getElementById('modal').hidden")
        assert await page.js(MODAL_TEXT) == (
            "Sound card not found: plug in the USB sound card (USB PnP Sound Device), then try again.")
        await page.click("#modal-ok")
        assert await page.js("calls") == ["device"]
        await page.wait_for("document.getElementById('st-device').textContent === 'Audio: USB sound card not found'")

        # With the card: OK first, then the carrier starts at once and the countdown runs.
        await page.js("stub.card = true; calls.length = 0")
        await page.click("#btn-minitel")
        await page.wait_for("!document.getElementById('modal').hidden")
        text = await page.js(MODAL_TEXT)
        assert "Click OK.\nWithin 5 seconds, press Connexion/Fin on the Minitel." in text, text
        assert await page.js("calls") == ["device"], "sent before OK"
        await page.click("#modal-ok")
        await page.wait_for("calls.includes('send')")
        await page.wait_for("(document.getElementById('modal-body').innerText || '').includes('now…')")
        assert await page.js(MODAL_TEXT) == "Press Connexion/Fin on the Minitel now… 5"
        assert await page.js("document.getElementById('modal-ok').hidden")
        await page.wait_for("document.getElementById('modal-body').innerText.endsWith('4')", timeout=3)
        await page.key(" ")  # Space or Enter must not press Cancel
        await page.key("Enter")
        assert await page.js("calls.at(-1)") == "send"
        await page.click("#modal-cancel")
        await page.wait_for("calls.at(-1) === 'hangup'")
        assert await page.js("document.getElementById('modal').hidden")

        # Left to run: the countdown closes when the page starts (a short lead-in here).
        await page.js("stub.startsIn = 1.2; calls.length = 0")
        await page.click("#btn-testcard")
        await page.wait_for("!document.getElementById('modal').hidden")
        await page.click("#modal-ok")
        await page.wait_for("(document.getElementById('modal-body').innerText || '').includes('now…')")
        await page.wait_for("document.getElementById('toast').textContent.startsWith('Sending')", timeout=5)
        assert await page.js("document.getElementById('modal').hidden")
        assert await page.js("calls") == ["device", "send"]
        toast = await page.js("document.getElementById('toast').textContent")
        assert toast == "Sending the test card: 449 bytes, about 4 s.", toast
        assert not page.exceptions, page.exceptions


async def check_device_profile(url: str) -> None:
    """PROTOCOL.md §12 [V]: typing ^ enters ↑ (what 0x5E shows); the palette dims § and ß
    (missing on m1-telic) with a tooltip, but not œ."""
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await click_cell(page, 3, 2)
        await page.key("^")
        await page.key("A")
        assert (await page.js(ROW_TEXT % 3))[1:3] == "↑A"
        for ch in "§ß":
            title = await page.js(f"document.querySelector('#chars .glyph[data-ch=\"{ch}\"]').title")
            assert title == f"{ch} is not on this Minitel (m1-telic): it shows as _", title
            assert await page.js(
                f"document.querySelector('#chars .glyph[data-ch=\"{ch}\"]').classList.contains('unsupported')")
        assert not await page.js(
            "document.querySelector('#chars .glyph[data-ch=\"œ\"]').classList.contains('unsupported')")
        assert not page.exceptions, page.exceptions


def run_in_designer(tmp_path: Path, check) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    port = cdp.free_port()
    with cdp.designer(pages, port):
        asyncio.run(check(f"http://127.0.0.1:{port}/"))


def test_editor_in_a_headless_browser(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_editor)


def test_typing_carries_on_after_side_panel_clicks(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_typing_carries_on)


def test_blinking_cells_blink_in_the_editor_and_the_virtual_minitel(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_blink)


def test_send_to_minitel_starts_the_carrier_then_counts_down(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_send_flow)


def test_caret_types_an_up_arrow_and_missing_characters_are_dimmed(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_device_profile)
