"""Check which Alt+letter shortcuts a real browser on Windows lets the page have.

    python tools/shortcut_check.py [--browser PATH] [--letters ABC...] [--editor]

Windows only; a development tool, not used by the app. It opens a visible browser window (Edge or
Chrome, with a temporary profile) on a blank test page, and presses each Alt+letter with the
operating system's own key events (SendInput), as a person would. CDP-dispatched keys cannot be
used, because they skip the browser's own shortcuts. For each letter it reports whether the page
saw the key, and whether the browser took the focus away (its menu opened), twice: once with the
page calling preventDefault() on the keydown, once without.

With --editor it opens the real editor instead (``mts designer`` on a spare port, with its own
settings file) and reports, for each tool shortcut, the tool selected afterwards and whether the
page kept the focus.

Before every key press it checks that the test window is in the foreground, and stops if not,
so keys never go to another program.
"""

import argparse
import asyncio
import ctypes
import json
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).parent))
import cdp  # noqa: E402

TEST_PAGE = """<!doctype html><title>Shortcut check</title>
<body style="font: 16px sans-serif"><p>Shortcut check: do not type here.</p>
<script>
window.prevent = true;
window.seen = [];
window.blurs = 0;
window.addEventListener('blur', () => blurs++);
document.addEventListener('keydown', (e) => {
  if (e.altKey && e.code.startsWith('Key')) {
    seen.push(e.code);
    if (window.prevent) e.preventDefault();
  }
});
</script></body>"""

TOOLS = {"text": "T", "brush": "B", "charbrush": "H", "eraser": "X", "eyedropper": "P"}

# --- Windows input ------------------------------------------------------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
CHANGED_LIMIT = 200  # pixels: more than a caret or a focus ring, less than any menu
ATTEMPTS = 3


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_byte * 32)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def window_pixels(hwnd: int) -> bytes:
    """The screen pixels under the window (menus and pop-ups included), as 32-bit BGRX."""
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    gdi32 = ctypes.windll.gdi32
    screen = user32.GetDC(0)
    mem = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, w, h)
    gdi32.SelectObject(mem, bitmap)
    gdi32.BitBlt(mem, 0, 0, w, h, screen, rect.left, rect.top, 0x00CC0020)  # SRCCOPY

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    info = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, bitmap, 0, h, buf, ctypes.byref(info), 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(0, screen)
    return buf.raw


def changed_pixels(a: bytes, b: bytes) -> int:
    if len(a) != len(b):
        return len(a) // 4
    return sum(1 for i in range(0, len(a), 4) if a[i:i + 3] != b[i:i + 3])


def send_keys(*events: tuple[int, bool]) -> None:
    """(virtual key, down) pairs, sent as one SendInput call, with each key's scan code as a real
    keyboard sends it (browsers take KeyboardEvent.code from the scan code)."""
    arr = (INPUT * len(events))()
    for item, (vk, down) in zip(arr, events, strict=True):
        item.type = INPUT_KEYBOARD
        scan = user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
        item.ki = KEYBDINPUT(vk, scan, 0 if down else KEYEVENTF_KEYUP, 0, 0)
    if user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) != len(events):
        raise OSError(ctypes.get_last_error(), "SendInput failed")


def window_of(title_part: str) -> int | None:
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if title_part in buf.value:
                found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found[0] if found else None


def bring_to_front(hwnd: int) -> bool:
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = user32.GetForegroundWindow()
    this = user32.GetWindowThreadProcessId(fg, None)
    ours = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(ours, this, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(ours, this, False)
    time.sleep(0.3)
    return user32.GetForegroundWindow() == hwnd


# --- the checks ---------------------------------------------------------------------------------


async def connect(port: int, session: aiohttp.ClientSession, url_part: str) -> cdp.Cdp:
    for _ in range(100):
        try:
            async with session.get(f"http://127.0.0.1:{port}/json/list") as r:
                targets = [t for t in await r.json() if t["type"] == "page" and url_part in t["url"]]
            if targets:
                ws = await session.ws_connect(targets[0]["webSocketDebuggerUrl"], max_msg_size=0)
                page = cdp.Cdp(ws)
                await page.send("Runtime.enable")
                return page
        except aiohttp.ClientError:
            pass
        await asyncio.sleep(0.2)
    raise RuntimeError("the browser did not open the page")


async def press(page: cdp.Cdp, hwnd: int, letter: str, focus_js: str = "", pixels: bool = True) -> dict:
    if not bring_to_front(hwnd):
        raise RuntimeError("could not bring the test window to the front: stopping, so no keys "
                           "go to another program")
    if not await page.js("document.hasFocus()"):
        raise RuntimeError("the page does not have the keyboard focus: stopping")
    if focus_js:
        await page.js(focus_js)
    await page.js("window.blurs = 0")
    before = window_pixels(hwnd)
    vk = ord(letter)
    send_keys((VK_MENU, True), (vk, True), (vk, False), (VK_MENU, False))
    await asyncio.sleep(0.8)
    # The browser took the key if the page lost the focus (the address bar), the window lost the
    # foreground, the page saw a blur, or something appeared on screen (a menu or a side bar).
    changed = changed_pixels(before, window_pixels(hwnd)) if pixels else 0
    focused = (await page.js("document.hasFocus() && window.blurs === 0")
               and user32.GetForegroundWindow() == hwnd and changed < CHANGED_LIMIT)
    if not focused:
        # A browser menu took the focus: close it.
        if user32.GetForegroundWindow() and bring_to_front(hwnd):
            send_keys((VK_ESCAPE, True), (VK_ESCAPE, False))
        await asyncio.sleep(0.3)
        send_keys((VK_ESCAPE, True), (VK_ESCAPE, False))
        await asyncio.sleep(0.3)
    return {"focused": focused, "changed": changed}


async def check_letters(browser: str, letters: str) -> dict:
    work = Path(tempfile.mkdtemp(prefix="mts-keys-"))
    page_file = work / "shortcut-check.html"
    page_file.write_text(TEST_PAGE, encoding="utf-8")
    port = cdp.free_port()
    proc = subprocess.Popen([browser, f"--remote-debugging-port={port}", f"--user-data-dir={work / 'profile'}",
                             "--no-first-run", "--no-default-browser-check", "--new-window",
                             page_file.as_uri()])
    results: dict = {}
    try:
        async with aiohttp.ClientSession() as session:
            page = await connect(port, session, "shortcut-check")
            await asyncio.sleep(1.5)
            hwnd = window_of("Shortcut check")
            if hwnd is None:
                raise RuntimeError("no browser window titled 'Shortcut check'")
            await press(page, hwnd, "Q")  # warm-up: the first press after opening is unreliable
            for prevent in (True, False):
                await page.js(f"window.prevent = {json.dumps(prevent)}")
                for letter in letters:
                    # Something else on screen can change too (a notification): a letter counts
                    # as taken only if it happens on every try.
                    for _ in range(ATTEMPTS):
                        await page.js("seen.length = 0")
                        r = await press(page, hwnd, letter)
                        if r["focused"]:
                            break
                    r["seen"] = f"Key{letter}" in await page.js("seen")
                    results.setdefault(letter, {})["prevented" if prevent else "not prevented"] = r
                    print(letter, "prevented" if prevent else "not prevented", r, flush=True)
    finally:
        proc.terminate()
        time.sleep(1)
        shutil.rmtree(work, ignore_errors=True)
    return results


async def check_editor(browser: str) -> dict:
    work = Path(tempfile.mkdtemp(prefix="mts-keys-"))
    (work / "pages").mkdir()
    port = cdp.free_port()
    debug = cdp.free_port()
    results: dict = {}
    with cdp.designer(work / "pages", port):
        url = f"http://127.0.0.1:{port}/"
        proc = subprocess.Popen([browser, f"--remote-debugging-port={debug}",
                                 f"--user-data-dir={work / 'profile'}", "--no-first-run",
                                 "--no-default-browser-check", "--new-window", url])
        try:
            async with aiohttp.ClientSession() as session:
                page = await connect(debug, session, f"127.0.0.1:{port}")
                await page.wait_for("window.minitelStudio !== undefined")
                # After the editor's own handler (on document), record whether it prevented the
                # browser's action. The letters check shows the browser then does nothing.
                await page.js("window.blurs = 0; window.addEventListener('blur', () => blurs++);"
                              " window.keys = []; window.addEventListener('keydown', (e) =>"
                              " keys.push([e.code, e.defaultPrevented]))")
                await asyncio.sleep(1.0)
                hwnd = window_of("Minitel Studio")
                if hwnd is None:
                    raise RuntimeError("no browser window titled 'Minitel Studio'")
                # From the Text tool with its caret placed (a CDP click, not a real one), so a
                # key that got through would type.
                r = await page.rect("#canvas")
                x, y = r["x"] + 1.5 * r["width"] / 40, r["y"] + 5.5 * r["height"] / 25
                await page.mouse("mousePressed", x, y)
                await page.mouse("mouseReleased", x, y, buttons=0)
                assert await page.js("minitelStudio.caret() !== null")
                for tool, letter in [*TOOLS.items(), ("text", "T")]:
                    before = await page.js("JSON.stringify(minitelStudio.page().layers.text)")
                    await page.js("keys.length = 0")
                    # The editor's screen changes with the tool, so no pixel comparison here.
                    r = await press(page, hwnd, letter,
                                    "document.getElementById('canvas-wrap').focus()", pixels=False)
                    r["tool"] = await page.js("minitelStudio.tool()")
                    r["typed"] = before != await page.js("JSON.stringify(minitelStudio.page().layers.text)")
                    r["prevented"] = [f"Key{letter}", True] in await page.js("keys")
                    r["ok"] = r["focused"] and r["prevented"] and r["tool"] == tool and not r["typed"]
                    results[f"Alt+{letter}"] = r
                    print(f"Alt+{letter}", r, flush=True)
        finally:
            proc.terminate()
            time.sleep(1)
    shutil.rmtree(work, ignore_errors=True)
    return results


def main() -> None:
    if sys.platform != "win32":
        sys.exit("Windows only: on macOS, check by hand (see docs/HARDWARE.md).")
    # Window and screen coordinates in real pixels, whatever the display scaling.
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--browser", help="path to Edge or Chrome (default: the first found)")
    parser.add_argument("--letters", default="ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    parser.add_argument("--editor", action="store_true", help="check the editor's tool shortcuts")
    args = parser.parse_args()
    browser = args.browser or cdp.find_browser()
    if browser is None:
        sys.exit("No Edge or Chrome found: pass --browser PATH")
    print("Browser:", browser)
    if args.editor:
        results = asyncio.run(check_editor(browser))
        print(json.dumps(results, indent=1))
        sys.exit(0 if all(r["ok"] for r in results.values()) else 1)
    results = asyncio.run(check_letters(browser, args.letters.upper()))
    taken = [k for k, v in results.items() if not v["prevented"]["focused"]]
    bound = [k for k, v in results.items() if not v["not prevented"]["focused"]]
    print("Taken by the browser even with preventDefault():", ", ".join(taken) or "none")
    print("Bound by the browser when the page does not prevent it:", ", ".join(bound) or "none")


if __name__ == "__main__":
    main()
