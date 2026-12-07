"""Drive the designer in a headless Chromium browser (Edge or Chrome) and take screenshots.

    python tools/designer_screenshots.py [--browser PATH] [--out docs/screenshots]

It starts ``mts designer`` on a spare port with a temporary copy of ``pages/``, opens it in a
headless browser through the DevTools protocol (with aiohttp's websocket client, so no new
dependency), then: loads the example page, types with the text tool, draws with the mosaic brush,
sends the page to the Virtual Minitel and waits for it to arrive, and opens the "Send to Minitel"
dialog (then cancels it, so no sound is played). It saves screenshots and reports any JavaScript
error or console message. A development tool; not used by the app or the tests.
"""

import argparse
import asyncio
import base64
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
PORT = 8399
DEBUG_PORT = 9339
WINDOW = (1500, 940)
CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]


class Cdp:
    def __init__(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self.ws = ws
        self.next_id = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.messages: list[str] = []
        self.reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        async for msg in self.ws:
            data = json.loads(msg.data)
            if "id" in data and data["id"] in self.pending:
                self.pending.pop(data["id"]).set_result(data)
            elif data.get("method") == "Runtime.exceptionThrown":
                details = data["params"]["exceptionDetails"]
                self.messages.append(f"EXCEPTION: {details.get('exception', {}).get('description') or details['text']}")
            elif data.get("method") == "Runtime.consoleAPICalled":
                args = " ".join(str(a.get("value", a.get("description", ""))) for a in data["params"]["args"])
                self.messages.append(f"console.{data['params']['type']}: {args}")
            elif data.get("method") == "Log.entryAdded":
                entry = data["params"]["entry"]
                self.messages.append(f"log {entry['level']}: {entry['text']}")

    async def send(self, method: str, **params) -> dict:
        self.next_id += 1
        future = asyncio.get_running_loop().create_future()
        self.pending[self.next_id] = future
        await self.ws.send_str(json.dumps({"id": self.next_id, "method": method, "params": params}))
        reply = await asyncio.wait_for(future, 30)
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error']}")
        return reply.get("result", {})

    async def js(self, expression: str):
        result = await self.send("Runtime.evaluate", expression=expression, awaitPromise=True,
                                 returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"JS failed: {expression}: {result['exceptionDetails']}")
        return result["result"].get("value")

    async def wait_for(self, expression: str, timeout: float = 15) -> None:
        for _ in range(int(timeout * 10)):
            if await self.js(expression):
                return
            await asyncio.sleep(0.1)
        raise TimeoutError(expression)

    async def screenshot(self, path: Path, clip: dict | None = None) -> None:
        params = {"format": "png"}
        if clip:
            params["clip"] = {**clip, "scale": 1}
        data = await self.send("Page.captureScreenshot", **params)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data["data"]))
        print(f"wrote {path}")

    async def mouse(self, kind: str, x: float, y: float, button: str = "left", buttons: int = 1) -> None:
        await self.send("Input.dispatchMouseEvent", type=kind, x=x, y=y, button=button,
                        buttons=buttons, clickCount=1)

    async def key(self, key: str) -> None:
        text = key if len(key) == 1 else ""
        code = {"Enter": 13, "Backspace": 8}.get(key, 0)
        for kind in ("keyDown", "keyUp"):
            await self.send("Input.dispatchKeyEvent", type=kind, key=key, text=text if kind == "keyDown" else "",
                            windowsVirtualKeyCode=code)


async def cell_xy(cdp: Cdp, row: int, col: int, dx: float = 0.5, dy: float = 0.5) -> tuple[float, float]:
    rect = await cdp.js("(() => { const r = document.getElementById('canvas').getBoundingClientRect();"
                        " return [r.left, r.top, r.width / 40, r.height / 25]; })()")
    left, top, cw, ch = rect
    return left + (col - 1 + dx) * cw, top + (row + dy) * ch  # row 0 is the strip at the top


async def run(browser: str, out: Path) -> int:
    work = Path(tempfile.mkdtemp(prefix="mts-shots-"))
    pages = work / "pages"
    shutil.copytree(ROOT / "pages", pages)
    server = subprocess.Popen(
        [sys.executable, "-m", "minitel_studio", "designer", "--no-browser", "--port", str(PORT),
         "--pages", str(pages)],
        cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    chrome = subprocess.Popen([
        browser, "--headless=new", f"--remote-debugging-port={DEBUG_PORT}",
        f"--user-data-dir={work / 'profile'}", f"--window-size={WINDOW[0]},{WINDOW[1]}",
        "--no-first-run", "--hide-scrollbars", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            for _ in range(100):
                try:
                    async with session.get(f"http://127.0.0.1:{DEBUG_PORT}/json/list") as r:
                        targets = [t for t in await r.json() if t["type"] == "page"]
                    async with session.get(f"http://127.0.0.1:{PORT}/api/version") as r:
                        version = (await r.json())["version"]
                    break
                except (aiohttp.ClientError, KeyError, IndexError):
                    await asyncio.sleep(0.2)
            else:
                raise RuntimeError("the browser or the designer did not start")
            async with session.ws_connect(targets[0]["webSocketDebuggerUrl"], max_msg_size=0) as ws:
                cdp = Cdp(ws)
                for domain in ("Page", "Runtime", "Log"):
                    await cdp.send(f"{domain}.enable")
                await cdp.send("Emulation.setDeviceMetricsOverride", width=WINDOW[0],
                               height=WINDOW[1], deviceScaleFactor=1, mobile=False)
                await cdp.send("Page.navigate", url=f"http://127.0.0.1:{PORT}/")
                await cdp.wait_for("document.querySelectorAll('.glyph').length > 64")
                await cdp.wait_for("document.getElementById('st-device').textContent !== 'Audio: …'")

                # Load the example page through the Load menu.
                await cdp.js("(() => { const s = document.getElementById('load-select');"
                             " s.value = 'welcome'; s.dispatchEvent(new Event('change')); })()")
                await cdp.wait_for("document.getElementById('page-name').value === 'welcome'")

                # Text tool: click row 8, column 3 and type.
                await cdp.js("document.querySelector('[data-tool=text]').click()")
                x, y = await cell_xy(cdp, 8, 3)
                await cdp.mouse("mousePressed", x, y)
                await cdp.mouse("mouseReleased", x, y)
                for ch in "Typed here!":
                    await cdp.key(ch)
                # A cyan word with its own background band, starting at a space.
                await cdp.js("document.querySelector('#fg-swatches [data-code=\"0\"]').click();"
                             "document.querySelector('#bg-swatches [data-code=\"6\"]').click()")
                await cdp.key(" ")
                for ch in "cyan band":
                    await cdp.key(ch)
                await cdp.js("document.querySelector('#fg-swatches [data-code=\"7\"]').click();"
                             "document.querySelector('#bg-swatches [data-code=\"0\"]').click()")

                # Mosaic brush: a zig-zag in magenta on the right.
                await cdp.js("document.querySelector('[data-tool=brush]').click();"
                             "document.querySelector('#fg-swatches [data-code=\"5\"]').click()")
                points = [(9, 31), (14, 35), (9, 39), (14, 40)]
                x, y = await cell_xy(cdp, *points[0])
                await cdp.mouse("mousePressed", x, y)
                for row, col in points[1:]:
                    tx, ty = await cell_xy(cdp, row, col)
                    for i in range(1, 11):
                        await cdp.mouse("mouseMoved", x + (tx - x) * i / 10, y + (ty - y) * i / 10)
                    x, y = tx, ty
                await cdp.mouse("mouseReleased", x, y)
                await cdp.js("document.querySelector('[data-tool=text]').click()")
                await cdp.js("document.getElementById('grid').click()")
                await asyncio.sleep(0.8)  # the debounced compile
                status = await cdp.js("document.querySelector('.status').innerText")
                print("status bar:", status.replace("\n", " | "))
                await cdp.screenshot(out / "designer_editor.png")

                # Undo the brush stroke and redo it, with the keyboard.
                before = await cdp.js("document.getElementById('st-size').textContent")
                await cdp.send("Input.dispatchKeyEvent", type="keyDown", key="z", code="KeyZ",
                               modifiers=2, windowsVirtualKeyCode=90)
                await asyncio.sleep(0.6)
                undone = await cdp.js("document.getElementById('st-size').textContent")
                await cdp.send("Input.dispatchKeyEvent", type="keyDown", key="y", code="KeyY",
                               modifiers=2, windowsVirtualKeyCode=89)
                await asyncio.sleep(0.6)
                redone = await cdp.js("document.getElementById('st-size').textContent")
                print(f"undo/redo: {before} -> {undone} -> {redone}")

                # Send to the Virtual Minitel and wait for the page to arrive at 1200 baud.
                await cdp.js("document.getElementById('btn-emulator').click()")
                await cdp.wait_for("!document.getElementById('vm').hidden")
                await asyncio.sleep(0.5)
                await cdp.wait_for("document.getElementById('vm-progress').value >= 1", timeout=30)
                await cdp.js("(() => { const p = document.getElementById('vm');"
                             " p.style.left = '330px'; p.style.top = '150px';"
                             " p.style.right = 'auto'; p.style.bottom = 'auto'; })()")
                await asyncio.sleep(0.3)
                await cdp.screenshot(out / "designer_virtual_minitel.png")
                rect = await cdp.js("(() => { const r = document.getElementById('vm').getBoundingClientRect();"
                                    " return {x: r.left, y: r.top, width: r.width, height: r.height}; })()")
                await cdp.screenshot(out / "designer_virtual_minitel_panel.png", clip=rect)

                # The Send to Minitel dialog (cancelled: nothing is played).
                await cdp.js("document.getElementById('btn-minitel').click()")
                await cdp.wait_for("!document.getElementById('modal').hidden")
                await cdp.screenshot(out / "designer_send_dialog.png")
                await cdp.js("document.getElementById('modal-cancel').click()")
                state = await cdp.js("fetch('/api/status').then(r => r.json()).then(s => s.state)")
                print("Minitel state after cancel:", state)
                print("version:", version)
                await asyncio.sleep(0.2)
                if cdp.messages:
                    print("Browser messages:")
                    for m in cdp.messages:
                        print("  ", m)
                else:
                    print("No JavaScript errors or console messages.")
                return 1 if any(m.startswith("EXCEPTION") for m in cdp.messages) else 0
    finally:
        chrome.terminate()
        server.terminate()
        try:
            log, _ = server.communicate(timeout=5)
            print("--- designer log ---\n" + log)
        except subprocess.TimeoutExpired:
            server.kill()
        chrome.wait(timeout=10)
        shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--browser", help="path to Edge or Chrome")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "screenshots")
    args = parser.parse_args()
    browser = args.browser or next((p for p in CANDIDATES if Path(p).exists()), None)
    if browser is None:
        sys.exit("No Edge or Chrome found: pass --browser PATH")
    sys.exit(asyncio.run(run(browser, args.out)))


if __name__ == "__main__":
    main()
