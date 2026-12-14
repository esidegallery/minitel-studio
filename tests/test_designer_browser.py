"""The editor in a real (headless) browser: Edge or Chrome, driven by tools/cdp.py.

Skipped when neither browser is installed. GitHub's Windows and macOS runners have both.
These catch what the node tests cannot: the page's start-up order, layout, and events.
"""

import asyncio
import base64
import json
import struct
import sys
import zlib
from pathlib import Path

import pytest

from minitel_studio.page import io
from minitel_studio.videotex.charsets import mosaic_bits
from minitel_studio.videotex.codes import BLINK_HIDDEN_S, BLINK_SHOWN_S, MOSAIC_BLOCK_HEIGHTS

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


async def reload(page: cdp.Cdp) -> None:
    """Reload the editor, as the user would (after New, so no unsaved-changes prompt blocks it)."""
    await page.js("window.confirm = () => true; document.getElementById('btn-new').click();"
                  " window.beforeReload = true")
    await page.send("Page.reload", ignoreCache=True)
    await page.wait_for("!window.beforeReload && window.minitelStudio !== undefined"
                        " && document.querySelectorAll('.glyph').length > 64")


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


MODAL_TITLE = "document.getElementById('modal').hidden ? null : document.getElementById('modal-title').textContent"
DEVICE_LIST = "!document.getElementById('modal').hidden && !!document.querySelector('#dev-list input')"
NO_CHOICE = ("No sound card is chosen for the Minitel, and no USB PnP Sound Device is plugged in. "
             "Choose the output wired to the Minitel.")


async def check_send_flow(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await page.js(cdp.MINITEL_STUB)

        # No sound card chosen, and no USB PnP card: the device list opens instead of sending.
        await page.js("stub.device = null")
        await page.click("#btn-minitel")
        await page.wait_for(DEVICE_LIST)
        assert await page.js(MODAL_TITLE) == "Sound card for the Minitel"
        assert await page.js("document.querySelector('#modal-body p.warn').textContent") == NO_CHOICE
        assert await page.js("document.getElementById('modal-ok').textContent") == "Use this device"
        names = await page.js("[...document.querySelectorAll('#dev-list label')].map((l) =>"
                              " [l.querySelector('span').textContent, l.querySelector('small').textContent])")
        assert names == [["Speakers (Realtek(R) Audio)", "Windows WASAPI · system default"],
                         ["Headphones (Behringer UCA202)", "Windows WASAPI"]], names
        assert await page.js("document.getElementById('dev-all-label').hidden")  # nothing more to show
        await page.click("#modal-cancel")
        assert await page.js("calls") == ["device", "devices"], "nothing may be sent"
        await page.wait_for("document.getElementById('st-device').textContent === 'Audio: choose a sound card'")
        assert await page.js("document.getElementById('st-device').classList.contains('warn')")

        # Choose one: it is saved, and the usual dialog names it. Then OK sends.
        await page.js("calls.length = 0")
        await page.click("#btn-minitel")
        await page.wait_for(DEVICE_LIST)
        await page.click('#dev-list input[data-name="Headphones (Behringer UCA202)"]')
        await page.click("#modal-ok")
        await page.wait_for("document.getElementById('modal-title').textContent === 'Send this page to the Minitel'")
        assert await page.js("calls") == ["device", "devices", "choose"]
        assert await page.js("stub.chosen") == {"name": "Headphones (Behringer UCA202)", "hostApi": "Windows WASAPI"}
        assert "Sending to: Headphones (Behringer UCA202) (Windows WASAPI, #7)" in await page.js(MODAL_TITLE.replace("modal-title", "modal-body").replace("textContent", "innerText"))
        await page.click("#modal-cancel")
        assert "send" not in await page.js("calls")
        await page.wait_for("document.getElementById('st-device').textContent === "
                            "'Audio: Headphones (Behringer UCA202) (Windows WASAPI, #7)'")

        # The saved device is unplugged: "<name> not found", and the list opens.
        await page.js("stub.device = null; stub.missing = 'Headphones (Behringer UCA202)'; calls.length = 0")
        await page.click("#btn-testcard")
        await page.wait_for(DEVICE_LIST)
        assert await page.js("document.querySelector('#modal-body p.warn').textContent") == (
            "Headphones (Behringer UCA202) not found: plug it in, or choose another output.")
        await page.wait_for("document.getElementById('st-device').textContent === "
                            "'Audio: Headphones (Behringer UCA202) not found'")
        await page.key("Escape")
        assert "send" not in await page.js("calls")

        # The status bar's Audio button opens the list too; Refresh looks again.
        await page.js("stub.device = 'USB PnP Sound Device (test)'; stub.missing = null; calls.length = 0")
        await page.click("#st-device")
        await page.wait_for(DEVICE_LIST)
        assert await page.js("document.querySelector('#modal-body p.warn')") is None
        await page.click("#dev-refresh")
        await page.wait_for("calls.length === 2")
        assert await page.js("calls") == ["devices", "devices"]
        await page.click("#modal-cancel")

        # With a card: OK first, then the carrier starts at once and the countdown runs.
        await page.js("calls.length = 0")
        await page.click("#btn-minitel")
        await page.wait_for("!document.getElementById('modal').hidden")
        text = await page.js(MODAL_TEXT)
        assert "Click OK.\nWithin 5 seconds, press Connexion/Fin on the Minitel." in text, text
        assert await page.js("calls") == ["device"], "sent before OK"
        await page.click("#modal-ok")
        await page.wait_for("calls.includes('send')")
        await page.wait_for("(document.getElementById('modal-body').innerText || '').includes('now…')")
        # It starts at 5; a slow runner may already show 4 by the time it is read.
        assert await page.js(MODAL_TEXT) in ("Press Connexion/Fin on the Minitel now… 5",
                                             "Press Connexion/Fin on the Minitel now… 4")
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


# --- Part 4: paste, the Character brush, Shift lines ---------------------------------------------

# The paste event the browser fires, with `text` on the clipboard, at the element given (by
# default the focused one).
PASTE = """((text, id) => {
  const dt = new DataTransfer();
  dt.setData('text/plain', text);
  const target = id ? document.getElementById(id) : (document.activeElement || document.body);
  target.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
  return target.id;
})(%s, %s)"""
# Every paste event the browser fires, by target id.
WATCH_PASTES = """window.pastes = [];
document.addEventListener('paste', (e) => pastes.push(e.target.id), true);"""
TOAST = "document.getElementById('toast').textContent"
UNDO_DEPTH = "minitelStudio.undoDepth()"


def js_string(text: str) -> str:
    return json.dumps(text)


# The paste and undo shortcut: Cmd on a Mac, Ctrl elsewhere.
SHORTCUT = cdp.META if sys.platform == "darwin" else cdp.CTRL


async def paste_text(page: cdp.Cdp, text: str) -> None:
    """Ctrl/Cmd+V as the user presses it: the key moves focus to the hidden paste sink, where the
    browser's own paste lands (headless, the clipboard is empty: Edge on Windows fires an empty
    paste there, and focus comes straight back). Then the paste event with `text` at the sink,
    as a real clipboard gives."""
    await page.js("pastes.length = 0")
    arms = await page.js("minitelStudio.pasteArms()")
    await page.key("v", modifiers=SHORTCUT)
    native = await page.js("pastes")
    assert await page.js("minitelStudio.pasteArms()") == arms + 1, ("the key did not arm the paste", native)
    assert native in ([], ["paste-sink"]), native
    assert await page.js(PASTE % (js_string(text), '"paste-sink"')) == "paste-sink"
    assert await page.js("document.activeElement.id") == "canvas-wrap"


async def check_paste(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await page.js(WATCH_PASTES)
        await click_cell(page, 5, 3)
        depth = await page.js(UNDO_DEPTH)
        await paste_text(page, "“Ça coûte 5€ — ñ”\r\nok 👍 ok")
        assert (await page.js(ROW_TEXT % 5))[2:21] == '"Ça coûte 5EUR - n"'
        row6 = await page.js(ROW_TEXT % 6)
        assert row6[2:5] == "ok " and row6[6:9] == " ok", row6
        mode6 = await page.js("minitelStudio.page().layers.mode[5]")
        flags6 = await page.js("minitelStudio.page().layers.flags[5]")
        assert mode6[5] == "m" and (ord(flags6[5]) - io.FLAG_BASE) & io.FLAG_UNDERLINE  # dotted box
        assert row6[5] == chr(0x7F)  # the full block, separated
        assert await page.js(TOAST) == "Pasted: 5 characters replaced, 1 unsupported (shown as a dotted box)."
        assert await page.js("minitelStudio.caret()") == {"row": 6, "col": 10, "startCol": 3}
        assert await page.js(UNDO_DEPTH) == depth + 1  # one undo step

        # Undo takes the whole paste away.
        await page.key("z", modifiers=SHORTCUT)
        assert (await page.js(ROW_TEXT % 5)).strip() == "" and (await page.js(ROW_TEXT % 6)).strip() == ""

        # Wrapping at the caret's column, and what does not fit is dropped and counted.
        await click_cell(page, 23, 30)
        await paste_text(page, "aaaa bbbb cccc dddd eeee")
        assert (await page.js(ROW_TEXT % 23))[29:] == "aaaa bbbb  "
        assert (await page.js(ROW_TEXT % 24))[29:38] == "cccc dddd"
        assert await page.js(TOAST) == "Pasted: 4 characters did not fit (past row 24) and were dropped."

        # Outside the Text tool, a paste only explains itself.
        await page.click("[data-tool=charbrush]")
        before = await page.js("minitelStudio.page()")
        await page.js(PASTE % (js_string("xyz"), "null"))
        assert await page.js("minitelStudio.page()") == before
        assert "Text tool" in await page.js(TOAST)
        assert not page.exceptions, page.exceptions


# --- Round 3, part 2: Home and End, and "Wrap whole words" -------------------------------------

WRAP = "document.getElementById('wrap-words')"


async def check_text_tool(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await page.js(WATCH_PASTES)
        # The Text tool's panel, with "Wrap whole words" on by default and a tooltip.
        assert await page.js("!document.getElementById('text-panel').hidden")
        assert await page.js(f"{WRAP}.checked")
        tip = await page.js(f"{WRAP}.closest('label').title")
        assert "On: lines break at a space" in tip and "Off: lines break exactly at column 40" in tip
        await page.click("[data-tool=brush]")
        assert await page.js("document.getElementById('text-panel').hidden")
        await page.click("[data-tool=text]")

        # Home and End: column 1 and column 40 of the caret's row.
        await click_cell(page, 7, 12)
        await page.key("End")
        assert await page.js("minitelStudio.caret()") == {"row": 7, "col": 40, "startCol": 40}
        await page.key("X")
        assert (await page.js(ROW_TEXT % 7))[39] == "X"
        await page.key("Home")
        assert await page.js("minitelStudio.caret()") == {"row": 7, "col": 1, "startCol": 1}
        await page.key("Y")
        assert (await page.js(ROW_TEXT % 7))[0] == "Y"
        await page.key("Enter")  # Enter comes back to the column Home went to
        assert (await page.js("minitelStudio.caret()"))["col"] == 1

        # On: whole words. Off: exactly at column 40, mid-word, from the caret's column.
        text = "Minitel Studio pastes this sentence at the caret."
        await click_cell(page, 10, 1)
        await paste_text(page, text)
        assert (await page.js(ROW_TEXT % 10)).rstrip() == "Minitel Studio pastes this sentence at"
        assert (await page.js(ROW_TEXT % 11)).rstrip() == "the caret."
        await page.click("#wrap-words")
        assert not await page.js(f"{WRAP}.checked")
        assert await page.js("document.activeElement.id") == "canvas-wrap"
        await click_cell(page, 13, 1)
        await paste_text(page, text)
        assert await page.js(ROW_TEXT % 13) == "Minitel Studio pastes this sentence at t"
        assert (await page.js(ROW_TEXT % 14)).rstrip() == "he caret."
        await click_cell(page, 16, 31)
        await paste_text(page, "abcdefghijklmn\nop")
        assert (await page.js(ROW_TEXT % 16))[30:] == "abcdefghij"
        assert (await page.js(ROW_TEXT % 17))[30:34] == "klmn"
        assert (await page.js(ROW_TEXT % 18))[30:32] == "op"

        # The setting is remembered by this browser, across a reload.
        await reload(page)
        await ready(page)
        assert not await page.js(f"{WRAP}.checked")
        await page.click("#wrap-words")
        await reload(page)
        assert await page.js(f"{WRAP}.checked")
        assert not page.exceptions, page.exceptions


# --- Round 3, part 3: tool shortcuts ------------------------------------------------------------

MAC = sys.platform == "darwin"
# The final letters (shortcuts.js, DECISIONS.md 2026-12-14), and what Option+letter types on a Mac.
SHORTCUTS = {"text": "T", "brush": "B", "charbrush": "H", "eraser": "X", "eyedropper": "P"}
OPTION_CHARS = {"T": "†", "B": "∫", "H": "˙", "X": "≈", "P": "π", "O": "ø"}
TOOL = "minitelStudio.tool()"


async def alt_key(page: cdp.Cdp, letter: str) -> None:
    """Alt+letter as Windows sends it (no text), or Option+letter as a Mac does (its character)."""
    if MAC:
        await page.key(OPTION_CHARS[letter], modifiers=cdp.ALT, code=f"Key{letter}")
    else:
        await page.key(letter.lower(), modifiers=cdp.ALT, code=f"Key{letter}", text="")


async def check_shortcuts(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        # The tooltips name the shortcut, the platform's way.
        titles = await page.js("Object.fromEntries([...document.querySelectorAll('[data-tool]')]"
                               ".map((b) => [b.dataset.tool, b.title]))")
        names = {"text": "Text", "brush": "Mosaic brush", "charbrush": "Character brush",
                 "eraser": "Eraser", "eyedropper": "Eyedropper"}
        for tool, letter in SHORTCUTS.items():
            label = f"⌥{letter}" if MAC else f"Alt+{letter}"
            assert titles[tool].startswith(f"{names[tool]} ({label}): "), titles[tool]
        assert titles["text"] == f"Text ({'⌥T' if MAC else 'Alt+T'}): click to place the caret, then type"

        # Each shortcut selects its tool, from the Text tool with its caret placed: nothing is typed.
        await click_cell(page, 5, 2)
        await page.key("A")
        before = await page.js("minitelStudio.page()")
        for tool, letter in [*SHORTCUTS.items(), ("text", "T")]:
            await alt_key(page, letter)
            assert await page.js(TOOL) == tool, (letter, tool)
            assert await page.js("document.querySelector('[data-tool].active').dataset.tool") == tool
        assert await page.js("minitelStudio.page()") == before, "a shortcut typed something"
        await page.key("B")  # the caret is where it was
        assert (await page.js(ROW_TEXT % 5))[1:3] == "AB"

        # The Character brush keeps its character: a shortcut is not a key that chooses it.
        await alt_key(page, "H")
        brush = await page.js("minitelStudio.brush()")
        for letter in "HXPB":
            await alt_key(page, "H")
            await alt_key(page, letter)
        await alt_key(page, "H")
        assert await page.js("minitelStudio.brush()") == brush
        await page.key("Q")  # a plain key still chooses it
        assert await page.js("minitelStudio.brush()") == {"ch": "Q", "mode": "t"}

        # From another control, the shortcut works and the page gets the keyboard back.
        await page.js("document.getElementById('zoom').focus()")
        await alt_key(page, "B")
        assert await page.js(TOOL) == "brush"
        assert await page.js("document.activeElement.id") == "canvas-wrap"
        # ...but not in the page name, which keeps Alt+letter for itself.
        await page.click("#page-name")
        name = await page.js("document.getElementById('page-name').value")
        await alt_key(page, "X")
        assert await page.js(TOOL) == "brush"
        # The key goes to the box as usual: on a Mac, Option+X types its character there.
        typed = name + OPTION_CHARS["X"] if MAC else name
        assert await page.js("document.getElementById('page-name').value") == typed
        assert await page.js("document.activeElement.id") == "page-name"
        await page.js(f"document.getElementById('page-name').value = {json.dumps(name)}")

        # Alt+click still erases with the Mosaic brush, and picks a character with the Eyedropper.
        await page.js("document.getElementById('canvas-wrap').focus()")
        await click_at(page, await pixel_xy(page, 30, 40))
        assert (30, 40) in page_pixels((await page.js("minitelStudio.page()"))["layers"])
        await click_at(page, await pixel_xy(page, 30, 40), modifiers=cdp.ALT)
        assert (30, 40) not in page_pixels((await page.js("minitelStudio.page()"))["layers"])
        await alt_key(page, "P")
        assert await page.js(TOOL) == "eyedropper"
        await click_at(page, await cell_xy(page, 5, 3), modifiers=cdp.ALT)  # the "B" typed above
        assert await page.js("minitelStudio.brush()") == {"ch": "B", "mode": "t"}
        assert await page.js(TOOL) == "charbrush"
        assert not page.exceptions, page.exceptions


# --- Round 3, part 4: the tracing image ----------------------------------------------------------

TRACE = "minitelStudio.trace()"


def solid_png(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> Path:
    from minitel_studio.emulator.png import encode_png

    path.write_bytes(encode_png(width, height, bytes(rgb) * (width * height)))
    return path


async def choose_file(page: cdp.Cdp, selector: str, path: Path) -> None:
    """Pick a file in a file input, as the file picker does."""
    doc = await page.send("DOM.getDocument")
    node = await page.send("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector=selector)
    await page.send("DOM.setFileInputFiles", files=[str(path)], nodeId=node["nodeId"])


async def screen_rgb(page: cdp.Cdp, x: float, y: float) -> tuple[int, int, int]:
    """The colour on screen at (x, y): composited, so blending and opacity are included."""
    shot = await page.send("Page.captureScreenshot", format="png",
                           clip={"x": round(x), "y": round(y), "width": 1, "height": 1, "scale": 1})
    data = base64.b64decode(shot["data"])
    idat, pos = b"", 8
    while pos < len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        if tag == b"IDAT":
            idat += data[pos + 8:pos + 8 + length]
        pos += 12 + length
    raw = zlib.decompress(idat)
    return tuple(raw[1:4])  # one pixel: whatever the row filter, its bytes are the pixel's


async def rect_of(page: cdp.Cdp, selector: str) -> tuple[float, float, float, float]:
    r = await page.rect(selector)
    return r["x"], r["y"], r["width"], r["height"]


# Every request the page makes, with its body, to show the image never leaves the browser.
WATCH_REQUESTS = """(() => {
  const real = window.fetch;
  window.requests = [];
  window.fetch = (url, options = {}) => {
    requests.push([String(url), typeof options.body === 'string' ? options.body : String(options.body ?? '')]);
    return real(url, options);
  };
})()"""
COMPILED = """(async () => {
  const r = await fetch('/api/compile', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                        body: JSON.stringify(minitelStudio.page())});
  const e = await fetch('/api/export.vdt', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                           body: JSON.stringify(minitelStudio.page())});
  return [(await r.json()).data, btoa(String.fromCharCode(...new Uint8Array(await e.arrayBuffer())))];
})()"""


async def check_trace(url: str, tmp: Path) -> None:
    wide = solid_png(tmp / "wide-red.png", 160, 60, (255, 0, 0))  # 8:3, wider than the page's 4:3
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        await page.send("DOM.enable")
        assert await page.js(TRACE) is None
        assert await page.js("document.getElementById('trace').hidden")
        assert await page.js("document.getElementById('trace-opacity').disabled")

        # A white block on the page, at rows 12-13, columns 20-21 (under the image, Fit or Fill).
        await page.click("[data-tool=charbrush]")
        await click_at(page, await cell_xy(page, 12, 20))
        await click_at(page, await cell_xy(page, 13, 21))
        before = await page.js("minitelStudio.page()")
        compiled = await page.js(COMPILED)

        # Load with the file picker: Fit, 50%, Normal by default.
        await page.js(WATCH_REQUESTS)
        await choose_file(page, "#trace-input", wide)
        await page.wait_for(f"{TRACE} !== null")
        assert await page.js(TRACE) == {"name": "wide-red.png", "width": 160, "height": 60,
                                        "shown": True, "fit": "fit", "opacity": 50, "blend": "normal"}
        assert await page.js("document.getElementById('trace-panel').open")
        assert (await page.js("document.getElementById('trace-img').src")).startswith("blob:")

        # Over the page area only (not row 0), and centred: Fit shows it all, letterboxed.
        cx, cy, cw, chh = await rect_of(page, "#canvas")
        zoom = await page.js("Number(document.getElementById('zoom').value)")
        assert await rect_of(page, "#trace") == (cx, cy + 10 * zoom, 320 * zoom, 240 * zoom)
        assert await rect_of(page, "#trace-img") == (cx, cy + 10 * zoom + 60 * zoom, 320 * zoom, 120 * zoom)
        # Fill: covers the area, the sides cropped by the box.
        await page.click('input[name="trace-fit"][value="fill"]')
        assert await rect_of(page, "#trace-img") == (cx - 160 * zoom, cy + 10 * zoom, 640 * zoom, 240 * zoom)
        assert await page.js("getComputedStyle(document.getElementById('trace')).overflow") == "hidden"
        # It scales with the zoom.
        await page.js("(() => { const z = document.getElementById('zoom'); z.value = '3';"
                      " z.dispatchEvent(new Event('change')); })()")
        cx, cy, _, _ = await rect_of(page, "#canvas")
        assert await rect_of(page, "#trace") == (cx, cy + 30, 960, 720)
        assert await rect_of(page, "#trace-img") == (cx - 480, cy + 30, 1920, 720)
        zoom = 3

        # Opacity and blend mode: applied to the image, and visible on screen.
        style = "getComputedStyle(document.getElementById('trace-img'))"
        assert await page.js(f"{style}.opacity") == "0.5"
        await page.mouse("mouseMoved", 5, 5, buttons=0)  # no hover outline on the probed cells
        black = (cx + (5 - 0.5) * 8 * zoom, cy + (12 + 0.5) * 10 * zoom)  # an empty (black) cell
        white = (cx + (20 - 0.5) * 8 * zoom, cy + (12 + 0.5) * 10 * zoom)  # the white block
        r, g, b = await screen_rgb(page, *black)
        assert abs(r - 128) <= 2 and g == b == 0, ("red at 50% over black", r, g, b)
        await page.js("(() => { const s = document.getElementById('trace-blend'); s.value = 'multiply';"
                      " s.dispatchEvent(new Event('change')); })()")
        assert await page.js(f"{style}.mixBlendMode") == "multiply"
        assert await screen_rgb(page, *black) == (0, 0, 0)  # red x black = black
        r, g, b = await screen_rgb(page, *white)
        assert r == 255 and abs(g - 128) <= 2 and abs(b - 128) <= 2, ("red x white at 50%", r, g, b)
        await page.js("(() => { const o = document.getElementById('trace-opacity'); o.value = '100';"
                      " o.dispatchEvent(new Event('input')); })()")
        assert await page.js("document.getElementById('trace-opacity-value').textContent") == "100%"
        assert await screen_rgb(page, *white) == (255, 0, 0)
        assert await screen_rgb(page, *black) == (0, 0, 0)
        # The grid stays visible above the image.
        await page.click("#grid")
        gx = cx + 10 * 8 * zoom  # the line between columns 10 and 11
        assert await screen_rgb(page, gx, black[1]) != (0, 0, 0)

        # Drawing works through it: the pointer goes to the page.
        await page.click("[data-tool=brush]")
        await click_at(page, await pixel_xy(page, 50, 50))
        assert (50, 50) in page_pixels((await page.js("minitelStudio.page()"))["layers"])
        await click_at(page, await pixel_xy(page, 50, 50), modifiers=cdp.ALT)  # Alt erases
        assert (50, 50) not in page_pixels((await page.js("minitelStudio.page()"))["layers"])
        await page.key("z", modifiers=SHORTCUT)
        await page.key("z", modifiers=SHORTCUT)
        assert await page.js("minitelStudio.page()") == before  # undo works too

        # Hide and show.
        await page.click("#trace-show")
        assert await page.js("document.getElementById('trace').hidden")
        assert "(hidden)" in await page.js("document.getElementById('trace-summary').textContent")
        await page.click("#trace-show")
        assert not await page.js("document.getElementById('trace').hidden")

        # Never compiled, exported, saved or sent: the same bytes, and no request carries it.
        assert await page.js(COMPILED) == compiled
        await page.js("document.getElementById('page-name').value = 'traced'")
        await page.js("window.confirm = () => true")
        await page.click("#btn-save")
        await page.wait_for("document.getElementById('toast').textContent.startsWith('Saved')")
        await page.click("#btn-emulator")
        await asyncio.sleep(0.5)
        requests = await page.js("requests")
        assert {u for u, _ in requests} >= {"/api/compile", "/api/export.vdt", "/api/emulator/send"}
        for url_, body in requests:
            assert "blob:" not in body and "wide-red" not in body and "data:image" not in body, url_
        assert await page.js("minitelStudio.trace().name") == "wide-red.png"  # still shown

        # Cleared on New...
        await page.click("#btn-new")
        assert await page.js(TRACE) is None
        assert await page.js("document.getElementById('trace').hidden")
        assert not await page.js("document.getElementById('trace-img').hasAttribute('src')")
        assert await page.js("document.getElementById('trace-opacity').disabled")
        # ...on Load (dragged onto the page this time)...
        await page.js("""(async () => {
          const c = document.createElement('canvas'); c.width = 40; c.height = 80;
          const blob = await new Promise((r) => c.toBlob(r, 'image/png'));
          const dt = new DataTransfer();
          dt.items.add(new File([blob], 'dropped.png', {type: 'image/png'}));
          const wrap = document.getElementById('canvas-wrap');
          wrap.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true}));
          wrap.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        })()""")
        await page.wait_for(f"{TRACE} !== null")
        assert (await page.js(TRACE))["name"] == "dropped.png"
        await page.js("(() => { const s = document.getElementById('load-select'); s.value = 'traced';"
                      " s.dispatchEvent(new Event('change')); })()")
        await page.wait_for("document.getElementById('page-name').value === 'traced'")
        assert await page.js(TRACE) is None
        # ...and on reload.
        await choose_file(page, "#trace-input", wide)
        await page.wait_for(f"{TRACE} !== null")
        await reload(page)
        assert await page.js(TRACE) is None
        assert await page.js("document.getElementById('trace').hidden")
        # Remove: gone, and the page is untouched.
        await page.send("DOM.enable")
        await choose_file(page, "#trace-input", wide)
        await page.wait_for(f"{TRACE} !== null")
        before = await page.js("minitelStudio.page()")
        await page.click("#trace-remove")
        assert await page.js(TRACE) is None
        assert await page.js("document.getElementById('trace').hidden")
        assert not await page.js("document.getElementById('trace-img').hasAttribute('src')")
        assert await page.js("minitelStudio.page()") == before

        # Not an image: refused, with a message.
        await page.send("DOM.enable")
        notes = solid_png(tmp / "notes.txt", 1, 1, (0, 0, 0))
        await choose_file(page, "#trace-input", notes)
        await page.wait_for("document.getElementById('toast').textContent.includes('notes.txt')")
        assert await page.js(TRACE) is None
        assert not page.exceptions, page.exceptions



async def check_trace_shortcut(url: str, tmp: Path) -> None:
    """Alt+O (⌥O) toggles the tracing image's Show, by the tool shortcuts' rules."""
    image = solid_png(tmp / "trace.png", 40, 30, (255, 0, 0))
    shown = "document.getElementById('trace-show').checked"
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)
        # The Trace image section is the last thing in the side panel, and Show names its key.
        assert await page.js("document.querySelector('aside').lastElementChild.id") == "trace-panel"
        assert await page.js("document.getElementById('trace-show-label').title") == (
            f"Show or hide the tracing image ({'⌥O' if MAC else 'Alt+O'})")

        # With no image: only a notice. Nothing typed, the tool and the caret stay.
        await click_cell(page, 5, 2)
        await page.key("A")
        before = await page.js("minitelStudio.page()")
        await page.js("document.getElementById('toast').textContent = ''")
        await alt_key(page, "O")
        assert await page.js(TOAST) == "No trace image loaded"
        assert await page.js(TRACE) is None
        assert await page.js(shown)
        assert await page.js(TOOL) == "text"
        assert await page.js("minitelStudio.page()") == before

        # With an image: it toggles Show, and the checkbox follows.
        await choose_file(page, "#trace-input", image)
        await page.wait_for(f"{TRACE} !== null")
        await page.js("document.getElementById('canvas-wrap').focus()")
        await alt_key(page, "O")
        assert not await page.js(f"{TRACE}.shown")
        assert not await page.js(shown)
        assert await page.js("document.getElementById('trace').hidden")
        assert "(hidden)" in await page.js("document.getElementById('trace-summary').textContent")
        await alt_key(page, "O")
        assert await page.js(f"{TRACE}.shown")
        assert await page.js(shown)
        assert not await page.js("document.getElementById('trace').hidden")
        assert await page.js("minitelStudio.page()") == before, "Alt+O typed something"
        await page.key("B")  # the caret is where it was
        assert (await page.js(ROW_TEXT % 5))[1:3] == "AB"

        # The Character brush keeps its character.
        await alt_key(page, "H")
        brush = await page.js("minitelStudio.brush()")
        await alt_key(page, "O")
        await alt_key(page, "O")
        assert await page.js("minitelStudio.brush()") == brush
        assert await page.js(TOOL) == "charbrush"

        # From another control: it works, and the page gets the keyboard back.
        await page.js("document.getElementById('zoom').focus()")
        await alt_key(page, "O")
        assert not await page.js(shown)
        assert await page.js("document.activeElement.id") == "canvas-wrap"
        # Not in the page name: the key goes to the box (on a Mac, ⌥O types ø there).
        await page.click("#page-name")
        name = await page.js("document.getElementById('page-name').value")
        await alt_key(page, "O")
        assert not await page.js(shown)
        typed = name + OPTION_CHARS["O"] if MAC else name
        assert await page.js("document.getElementById('page-name').value") == typed
        assert not page.exceptions, page.exceptions


def page_pixels(layers: dict) -> set[tuple[int, int]]:
    """The mosaic pixels (80 x 72) that are on, from the page's layers."""
    on = set()
    for r, (text, mode) in enumerate(zip(layers["text"], layers["mode"], strict=True)):
        for c, (ch, m) in enumerate(zip(text, mode, strict=True)):
            if m == "m":
                bits = mosaic_bits(ord(ch))
                on |= {(2 * c + b % 2, 3 * r + b // 2) for b in range(6) if bits & (1 << b)}
    return on


def bresenham(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    points = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        points.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return points
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


async def pixel_xy(page: cdp.Cdp, x: int, y: int) -> tuple[float, float]:
    """Screen coordinates of the middle of mosaic pixel (x, y)."""
    r = await page.rect("#canvas")
    scale = r["width"] / 320
    top = sum(MOSAIC_BLOCK_HEIGHTS[: y % 3]) + MOSAIC_BLOCK_HEIGHTS[y % 3] / 2
    return r["x"] + (x * 4 + 2) * scale, r["y"] + (10 + (y // 3) * 10 + top) * scale


async def cell_xy(page: cdp.Cdp, row: int, col: int) -> tuple[float, float]:
    r = await page.rect("#canvas")
    return r["x"] + (col - 0.5) * r["width"] / 40, r["y"] + (row + 0.5) * r["height"] / 25


async def click_at(page: cdp.Cdp, xy: tuple[float, float], modifiers: int = 0, right: bool = False) -> None:
    button, buttons = ("right", 2) if right else ("left", 1)
    await page.mouse("mouseMoved", *xy, buttons=0, modifiers=modifiers)
    await page.mouse("mousePressed", *xy, button=button, buttons=buttons, modifiers=modifiers)
    await page.mouse("mouseReleased", *xy, button=button, buttons=0, modifiers=modifiers)


def row_cells(layers: dict, row: int) -> str:
    return layers["text"][row - 1]


async def check_brushes(url: str) -> None:
    async with cdp.browser(BROWSER, url) as page:
        await ready(page)

        # --- Mosaic brush: Shift+click draws a Bresenham line from the last point (80 x 72).
        await page.click("[data-tool=brush]")
        await click_at(page, await pixel_xy(page, 5, 5))
        depth = await page.js(UNDO_DEPTH)
        # While Shift is held, the line a click would draw is previewed in blue.
        await page.key("Shift", modifiers=cdp.SHIFT, phases=("keyDown",))
        await page.mouse("mouseMoved", *await pixel_xy(page, 40, 30), buttons=0, modifiers=cdp.SHIFT)
        mx, my = bresenham(5, 5, 40, 30)[17]
        zoom = await page.js("Number(document.getElementById('zoom').value)")
        at = f"{(mx * 4 + 2) * zoom}, {(10 + (my // 3) * 10 + sum(MOSAIC_BLOCK_HEIGHTS[: my % 3]) + 1) * zoom}"
        probe = f"Array.from(document.getElementById('canvas').getContext('2d').getImageData({at}, 1, 1).data)"
        marks = f"Array.from(document.getElementById('marks').getContext('2d').getImageData({at}, 1, 1).data)"
        r, g, b, a = await page.js(marks)
        assert b > 200 and r < 120 and a > 0, ("no preview", r, g, b, a)
        await click_at(page, await pixel_xy(page, 40, 30), modifiers=cdp.SHIFT)
        await page.key("Shift", phases=("keyUp",))
        layers = (await page.js("minitelStudio.page()"))["layers"]
        assert page_pixels(layers) == set(bresenham(5, 5, 40, 30))
        assert await page.js(UNDO_DEPTH) == depth + 1  # the line is one undo step
        r, g, b, _ = await page.js(probe)
        assert (r, g, b) == (255, 255, 255), "the pixel is drawn"
        assert (await page.js(marks))[3] == 0, "the preview is gone"

        # Shift + right button erases along the line (a horizontal one, so both ways match).
        await click_at(page, await pixel_xy(page, 10, 60))
        await click_at(page, await pixel_xy(page, 60, 60), modifiers=cdp.SHIFT)
        on = page_pixels((await page.js("minitelStudio.page()"))["layers"])
        assert {(x, 60) for x in range(10, 61)} <= on
        await click_at(page, await pixel_xy(page, 20, 60), modifiers=cdp.SHIFT, right=True)
        on = page_pixels((await page.js("minitelStudio.page()"))["layers"])
        assert {(x, 60) for x in range(20, 61)}.isdisjoint(on) and (19, 60) in on

        # --- Character brush.
        await page.click("[data-tool=charbrush]")
        assert await page.js("!document.getElementById('brush-panel').hidden")
        assert "Single size only" in await page.js("document.getElementById('brush-panel').innerText")
        assert await page.js("document.getElementById('attr-dh').disabled")
        assert await page.js("minitelStudio.brush()") == {"ch": chr(0x7F), "mode": "m"}  # mosaic 63
        assert await page.js("document.getElementById('brush-name').textContent") == "mosaic 63"
        await click_at(page, await cell_xy(page, 20, 2))
        layers = (await page.js("minitelStudio.page()"))["layers"]
        assert row_cells(layers, 20)[1] == chr(0x7F) and layers["mode"][19][1] == "m"

        # A key chooses the brush; ^ gives ↑. A character this Minitel lacks (ß, from its
        # dimmed tile) is accepted with the warning, as typing it is.
        await page.key("A")
        assert await page.js("minitelStudio.brush()") == {"ch": "A", "mode": "t"}
        assert await page.js("document.getElementById('brush-name').textContent") == "“A”"
        await page.key("^")
        assert await page.js("minitelStudio.brush()") == {"ch": "↑", "mode": "t"}
        await page.click('#chars .glyph[data-ch="ß"]')
        assert await page.js("minitelStudio.brush()") == {"ch": "ß", "mode": "t"}
        assert await page.js(TOAST) == "ß is not on this Minitel (m1-telic): it shows as _"
        await page.key("A")

        # Double size does not apply: tick it in the Text tool, then paint.
        await page.click("[data-tool=text]")
        await page.click("#attr-dh")
        await page.click("[data-tool=charbrush]")
        assert await page.js("document.getElementById('attr-dh').checked")

        # A fast drag (few mouse samples) leaves no gaps: one undo step.
        depth = await page.js(UNDO_DEPTH)
        await page.drag(*await cell_xy(page, 21, 2), *await cell_xy(page, 21, 38), steps=3)
        layers = (await page.js("minitelStudio.page()"))["layers"]
        assert row_cells(layers, 21)[1:38] == "A" * 37
        assert all(ord(f) - io.FLAG_BASE == 0 for f in layers["flags"][20][1:38])  # single size
        assert await page.js(UNDO_DEPTH) == depth + 1

        # Right button erases.
        await click_at(page, await cell_xy(page, 21, 10), right=True)
        assert row_cells((await page.js("minitelStudio.page()"))["layers"], 21)[9] == " "

        # Palette tiles choose the brush instead of typing.
        await page.click('#chars .glyph[data-ch="£"]')
        assert await page.js("minitelStudio.brush()") == {"ch": "£", "mode": "t"}
        await page.click('#mosaics .glyph[title="mosaic 21"]')
        assert (await page.js("minitelStudio.brush()"))["mode"] == "m"
        assert await page.js("document.querySelector('.palette-action').textContent") == "click to choose the brush"

        # Shift+click at the cell resolution (40 x 24).
        await page.click('#chars .glyph[data-ch="£"]')
        await click_at(page, await cell_xy(page, 2, 2))
        await click_at(page, await cell_xy(page, 12, 20), modifiers=cdp.SHIFT)
        layers = (await page.js("minitelStudio.page()"))["layers"]
        painted = {(r, c) for r in range(1, 25) for c in range(1, 41) if row_cells(layers, r)[c - 1] == "£"}
        assert painted == {(row, col) for col, row in bresenham(2, 2, 20, 12)}

        # Shift+drag keeps to the axis of its first movement: here a row.
        await click_at(page, await cell_xy(page, 15, 5))
        x0, y0 = await cell_xy(page, 15, 5)
        await page.mouse("mousePressed", x0, y0, modifiers=cdp.SHIFT)
        for row, col in ((16, 9), (18, 20), (20, 30)):
            await page.mouse("mouseMoved", *await cell_xy(page, row, col), modifiers=cdp.SHIFT)
        await page.mouse("mouseReleased", *await cell_xy(page, 20, 30), buttons=0, modifiers=cdp.SHIFT)
        layers = (await page.js("minitelStudio.page()"))["layers"]
        assert row_cells(layers, 15)[4:30] == "£" * 26
        assert "£" not in "".join(row_cells(layers, r) for r in (16, 17, 18, 19, 20))

        # Alt+click with the Eyedropper takes a cell's character as the brush.
        await page.click("[data-tool=eyedropper]")
        await click_at(page, await cell_xy(page, 21, 3), modifiers=cdp.ALT)
        assert await page.js("minitelStudio.brush()") == {"ch": "A", "mode": "t"}
        assert await page.js("document.querySelector('[data-tool=charbrush]').classList.contains('active')")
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


def test_paste_converts_wraps_and_is_one_undo_step(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_paste)


def test_character_brush_and_shift_lines(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_brushes)


def test_home_end_and_wrap_whole_words(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_text_tool)


def test_alt_letter_selects_a_tool(tmp_path: Path) -> None:
    run_in_designer(tmp_path, check_shortcuts)


def test_tracing_image(tmp_path: Path) -> None:
    run_in_designer(tmp_path, lambda url: check_trace(url, tmp_path))


def test_alt_o_shows_and_hides_the_tracing_image(tmp_path: Path) -> None:
    run_in_designer(tmp_path, lambda url: check_trace_shortcut(url, tmp_path))
