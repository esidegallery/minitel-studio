"""Drive the designer in a headless Chromium browser (Edge or Chrome) and take screenshots.

    python tools/designer_screenshots.py [--browser PATH] [--out docs/screenshots]

It starts ``mts designer`` on a spare port with a temporary copy of ``pages/``, opens it in a
headless browser through the DevTools protocol (``tools/cdp.py``), takes a screenshot as it first
appears, then: loads the example page, types with the text tool, draws with the mosaic brush,
undoes and redoes, sends the page to the Virtual Minitel and waits for it to arrive, and opens the
"Send to Minitel" dialog and its countdown, with the server's /api/minitel/* routes stood in for
(``cdp.MINITEL_STUB``), so no sound is played and no sound card is needed. Last, on a new page:
a Character-brush frame and diagonal drawn with Shift+click, a Mosaic-brush Shift line, and a
paragraph pasted with the Text tool. It reports any JavaScript error or console message. A
development tool; not used by the app.
"""

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

import cdp

ROOT = Path(__file__).resolve().parents[1]
WINDOW = (1500, 940)


async def cell_xy(page: cdp.Cdp, row: int, col: int) -> tuple[float, float]:
    r = await page.rect("#canvas")
    cw, ch = r["width"] / 40, r["height"] / 25
    return r["x"] + (col - 0.5) * cw, r["y"] + (row + 0.5) * ch  # row 0 is the strip at the top


async def click_cell(page: cdp.Cdp, row: int, col: int) -> None:
    x, y = await cell_xy(page, row, col)
    await page.mouse("mousePressed", x, y)
    await page.mouse("mouseReleased", x, y)


async def click_at(page: cdp.Cdp, xy: tuple[float, float], modifiers: int = 0) -> None:
    await page.mouse("mouseMoved", *xy, buttons=0, modifiers=modifiers)
    await page.mouse("mousePressed", *xy, modifiers=modifiers)
    await page.mouse("mouseReleased", *xy, buttons=0, modifiers=modifiers)


async def pixel_xy(page: cdp.Cdp, x: int, y: int) -> tuple[float, float]:
    """Screen coordinates of mosaic pixel (x, y) of the 80 x 72 grid."""
    r = await page.rect("#canvas")
    scale = r["width"] / 320
    top = (0, 3, 7)[y % 3] + 1
    return r["x"] + (x * 4 + 2) * scale, r["y"] + (10 + (y // 3) * 10 + top) * scale


PARAGRAPH = ("Pasted with Ctrl+V and wrapped at word boundaries: “curly quotes” — a café, "
             "a naïve piña colada at 5€… and an emoji 😀 the Minitel cannot show.")


async def paste_and_brush(page: cdp.Cdp, out: Path) -> None:
    await page.js("window.confirm = () => true")
    await page.js("document.getElementById('btn-new').click()")
    await page.wait_for("document.getElementById('page-name').value === 'untitled'")

    # Character brush: a cyan frame of full blocks, each side one Shift+click from the last.
    await page.js("document.querySelector('[data-tool=charbrush]').click()")
    await swatch(page, "fg", 6)
    corners = [(10, 2), (10, 39), (23, 39), (23, 2), (10, 2)]
    await click_at(page, await cell_xy(page, *corners[0]))
    for corner in corners[1:]:
        await click_at(page, await cell_xy(page, *corner), modifiers=cdp.SHIFT)
    # Then "#" in yellow, a diagonal by Shift+click.
    await page.key("#")
    await swatch(page, "fg", 3)
    await click_at(page, await cell_xy(page, 12, 5))
    await click_at(page, await cell_xy(page, 21, 36), modifiers=cdp.SHIFT)

    # Mosaic brush: a magenta line by Shift+click, at the 80 x 72 pixel resolution.
    await page.js("document.querySelector('[data-tool=brush]').click()")
    await swatch(page, "fg", 5)
    await click_at(page, await pixel_xy(page, 10, 64))
    await click_at(page, await pixel_xy(page, 68, 32), modifiers=cdp.SHIFT)

    # Text tool: paste a paragraph at row 2, column 2, in white.
    await page.js("document.querySelector('[data-tool=text]').click()")
    await swatch(page, "fg", 7)
    await click_cell(page, 2, 2)
    await page.key("v", modifiers=cdp.CTRL)
    await page.js("""((text) => {
      const dt = new DataTransfer();
      dt.setData('text/plain', text);
      document.getElementById('paste-sink').dispatchEvent(
        new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    })(%s)""" % json.dumps(PARAGRAPH))
    await asyncio.sleep(0.8)  # the debounced compile
    print("paste notice:", await page.js("document.getElementById('toast').textContent"))
    await page.screenshot(out / "designer_paste_brush.png")


async def swatch(page: cdp.Cdp, which: str, code: int) -> None:
    await page.js(f"document.querySelector('#{which}-swatches [data-code=\"{code}\"]').click()")


async def run(browser: str, url: str, out: Path) -> int:
    async with cdp.browser(browser, url, WINDOW) as page:
        await page.wait_for("document.querySelectorAll('.glyph').length > 64")
        await page.wait_for("document.getElementById('st-device').textContent !== 'Audio: …'")
        await asyncio.sleep(0.5)
        await page.screenshot(out / "designer_start.png")

        # Load the example page through the Load menu.
        await page.js("(() => { const s = document.getElementById('load-select');"
                      " s.value = 'welcome'; s.dispatchEvent(new Event('change')); })()")
        await page.wait_for("document.getElementById('page-name').value === 'welcome'")

        # Text tool: type at row 8, then a band in black on cyan, starting at a space.
        await page.js("document.querySelector('[data-tool=text]').click()")
        await click_cell(page, 8, 3)
        for ch in "Typed here!":
            await page.key(ch)
        await swatch(page, "fg", 0)
        await swatch(page, "bg", 6)
        for ch in " cyan band":
            await page.key(ch)
        await swatch(page, "fg", 7)
        await swatch(page, "bg", 0)

        # Mosaic brush: a magenta zig-zag on the right.
        await page.js("document.querySelector('[data-tool=brush]').click()")
        await swatch(page, "fg", 5)
        points = [(9, 31), (14, 35), (9, 39), (14, 40)]
        x, y = await cell_xy(page, *points[0])
        await page.mouse("mousePressed", x, y)
        for row, col in points[1:]:
            tx, ty = await cell_xy(page, row, col)
            for i in range(1, 11):
                await page.mouse("mouseMoved", x + (tx - x) * i / 10, y + (ty - y) * i / 10)
            x, y = tx, ty
        await page.mouse("mouseReleased", x, y)
        await page.js("document.querySelector('[data-tool=text]').click()")
        await page.js("document.getElementById('grid').click()")
        await asyncio.sleep(0.8)  # the debounced compile
        status = await page.js("document.querySelector('.status').innerText")
        print("status bar:", status.replace("\n", " | "))
        await page.screenshot(out / "designer_editor.png")

        # Undo the brush stroke and redo it, with the keyboard.
        before = await page.js("document.getElementById('st-size').textContent")
        for key, code in (("z", 90), ("y", 89)):
            await page.send("Input.dispatchKeyEvent", type="keyDown", key=key,
                            code=f"Key{key.upper()}", modifiers=2, windowsVirtualKeyCode=code)
            await asyncio.sleep(0.6)
            print(f"after Ctrl+{key.upper()}:", await page.js("document.getElementById('st-size').textContent"))
        print("before undo:", before)

        # Send to the Virtual Minitel and wait for the page to arrive at 1200 baud.
        await page.js("document.getElementById('btn-emulator').click()")
        await page.wait_for("!document.getElementById('vm').hidden")
        await asyncio.sleep(0.5)
        await page.wait_for("document.getElementById('vm-progress').value >= 1", timeout=30)
        await asyncio.sleep(0.3)
        await page.screenshot(out / "designer_virtual_minitel.png")

        # The Send to Minitel dialog, then the countdown (stood in for: nothing is played).
        await page.js(cdp.MINITEL_STUB)
        await page.js("document.getElementById('btn-minitel').click()")
        await page.wait_for("!document.getElementById('modal').hidden")
        await page.screenshot(out / "designer_send_dialog.png")
        await page.js("document.getElementById('modal-ok').click()")
        await page.wait_for("(document.getElementById('modal-body').innerText || '').endsWith('4')")
        await page.screenshot(out / "designer_countdown.png")
        await page.js("document.getElementById('modal-cancel').click()")
        await page.wait_for("calls.at(-1) === 'hangup'")
        print("Requests to the Minitel routes:", await page.js("calls"))
        await page.js("document.getElementById('vm-close').click()")
        await paste_and_brush(page, out)
        await asyncio.sleep(0.2)
        if page.messages:
            print("Browser messages:")
            for m in page.messages:
                print("  ", m)
        else:
            print("No JavaScript errors or console messages.")
        return 1 if page.exceptions else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--browser", help="path to Edge or Chrome")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "screenshots")
    args = parser.parse_args()
    browser = args.browser or cdp.find_browser()
    if browser is None:
        sys.exit("No Edge or Chrome found: pass --browser PATH")
    work = Path(tempfile.mkdtemp(prefix="mts-shots-"))
    try:
        pages = work / "pages"
        shutil.copytree(ROOT / "pages", pages)
        port = cdp.free_port()
        with cdp.designer(pages, port):
            code = asyncio.run(run(browser, f"http://127.0.0.1:{port}/", args.out))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
