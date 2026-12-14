"""A small Chrome DevTools Protocol client for driving the designer in a headless browser.

Used by ``tools/designer_screenshots.py`` and ``tests/test_designer_browser.py``. It talks to Edge
or Chrome over a websocket with aiohttp (already a dependency), so no Playwright or Selenium.
A development and test tool only; the app never imports it.
"""

import asyncio
import base64
import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import aiohttp

# Modifier bits of CDP's Input events.
ALT, CTRL, META, SHIFT = 1, 2, 4, 8

CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def find_browser() -> str | None:
    return next((p for p in CANDIDATES if Path(p).exists()), None)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def designer(pages: Path, port: int) -> Iterator[subprocess.Popen]:
    """Run ``mts designer`` (no browser) until the block ends; waits until it answers."""
    # Its own settings file (the chosen sound card), never the user's real one. The tests set
    # MTS_SETTINGS already (conftest.py); the screenshot tool gets one next to its pages.
    env = {**os.environ}
    env.setdefault("MTS_SETTINGS", str(pages.parent / "settings.json"))
    proc = subprocess.Popen(
        [sys.executable, "-m", "minitel_studio", "designer", "--no-browser", "--port", str(port),
         "--pages", str(pages)],
        cwd=pages.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace", env=env,
    )
    try:
        for _ in range(150):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=1):
                    break
            except OSError:
                if proc.poll() is not None:
                    raise RuntimeError("mts designer exited: " + (proc.stdout.read() or ""))
                time.sleep(0.1)
        else:
            raise RuntimeError("mts designer did not start")
        yield proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


class Cdp:
    def __init__(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self.ws = ws
        self.next_id = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.messages: list[str] = []  # console output and uncaught exceptions
        self.reader = asyncio.create_task(self._read())

    @property
    def exceptions(self) -> list[str]:
        return [m for m in self.messages if m.startswith("EXCEPTION")]

    async def _read(self) -> None:
        async for msg in self.ws:
            data = json.loads(msg.data)
            if "id" in data and data["id"] in self.pending:
                self.pending.pop(data["id"]).set_result(data)
            elif data.get("method") == "Runtime.exceptionThrown":
                details = data["params"]["exceptionDetails"]
                text = details.get("exception", {}).get("description") or details["text"]
                self.messages.append(f"EXCEPTION: {text}")
            elif data.get("method") == "Runtime.consoleAPICalled":
                args = " ".join(
                    str(a.get("value", a.get("description", ""))) for a in data["params"]["args"]
                )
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

    async def mouse(self, kind: str, x: float, y: float, button: str = "left",
                    buttons: int = 1, modifiers: int = 0) -> None:
        """``modifiers``: a sum of ALT, CTRL, META and SHIFT (CDP's bits)."""
        await self.send("Input.dispatchMouseEvent", type=kind, x=x, y=y, button=button,
                        buttons=buttons, clickCount=1, modifiers=modifiers)

    async def drag(self, x0: float, y0: float, x1: float, y1: float, steps: int = 10) -> None:
        await self.mouse("mousePressed", x0, y0)
        for i in range(1, steps + 1):
            await self.mouse("mouseMoved", x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
        await self.mouse("mouseReleased", x1, y1)

    async def key(self, key: str, modifiers: int = 0, phases: tuple[str, ...] = ("keyDown", "keyUp"),
                  code: str | None = None, text: str | None = None) -> None:
        """Press and release one key, as a real keyboard would: with its key code, so that the
        browser's own actions (Space ticks a focused checkbox, Enter clicks a button) happen.
        ``phases=("keyDown",)`` holds a key (such as "Shift") down until a later ("keyUp",).
        ``code`` gives the key's place on the keyboard when ``key`` is the character it makes
        (Option+T on a Mac: key "†", code "KeyT"); ``text`` what it types ("" for none)."""
        named = {"Enter": (13, "Enter", "\r"), "Backspace": (8, "Backspace", ""),
                 " ": (32, "Space", " "), "Escape": (27, "Escape", ""), "Tab": (9, "Tab", ""),
                 "Shift": (16, "ShiftLeft", ""), "Home": (36, "Home", ""), "End": (35, "End", "")}
        if key in named:
            vk, code_, text_ = named[key]
        elif len(key) == 1 and key.isascii() and key.isalnum():
            vk = ord(key.upper())
            code_, text_ = (f"Digit{key}" if key.isdigit() else f"Key{key.upper()}"), key
        else:
            vk, code_, text_ = 0, "", key if len(key) == 1 else ""
        text = text_ if text is None else text
        if code is not None:
            vk = ord(code[3:]) if code.startswith("Key") else vk
        code = code if code is not None else code_
        if modifiers & (CTRL | META):
            text = ""  # a shortcut types nothing
        for kind in phases:
            await self.send("Input.dispatchKeyEvent", type=kind, key=key, code=code,
                            text=text if kind == "keyDown" else "", windowsVirtualKeyCode=vk,
                            nativeVirtualKeyCode=vk, modifiers=modifiers)

    async def click(self, selector: str) -> None:
        """A real mouse click in the middle of the element (unlike element.click() in JS, this
        moves keyboard focus the way a user's click does). Scrolled into view first, as a user
        would (the side panel scrolls on its own)."""
        await self.js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{block: 'nearest'}})")
        r = await self.rect(selector)
        x, y = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2
        await self.mouse("mousePressed", x, y)
        await self.mouse("mouseReleased", x, y, buttons=0)

    async def rect(self, selector: str) -> dict:
        return await self.js(
            f"(() => {{ const r = document.querySelector({json.dumps(selector)})"
            ".getBoundingClientRect(); return {x: r.left, y: r.top, width: r.width,"
            " height: r.height}; })()"
        )


# Stand-ins for the server's /api/minitel/* routes, so no sound is played: the test checks what
# the page asks for, and in which order. window.calls records the requests; window.stub is the
# state: stub.device (the device in use, or null), stub.missing (a saved device that is not
# plugged in), stub.devices (the picker's list), stub.hidden (how many "Show all" would add) and
# stub.chosen (the last choice saved).
MINITEL_STUB = """(() => {
  const real = window.fetch;
  const json = (body, status = 200) => new Response(JSON.stringify(body),
    {status, headers: {'Content-Type': 'application/json'}});
  window.calls = [];
  window.stub = {
    device: 'USB PnP Sound Device (test)', missing: null, startsIn: 6, chosen: null,
    devices: [
      {index: 1, name: 'Speakers (Realtek(R) Audio)', hostApi: 'Windows WASAPI', systemDefault: true},
      {index: 7, name: 'Headphones (Behringer UCA202)', hostApi: 'Windows WASAPI', systemDefault: false},
    ],
  };
  const status = () => {
    const device = stub.device;
    const error = device ? null : stub.missing
      ? `${stub.missing} not found: plug it in, or choose another output.`
      : 'No sound card is chosen for the Minitel, and no USB PnP Sound Device is plugged in. Choose the output wired to the Minitel.';
    return {device, deviceError: error, needsChoice: !device, missing: device ? null : stub.missing, configured: null};
  };
  window.fetch = async (url, options = {}) => {
    const connected = calls.lastIndexOf('send') > calls.lastIndexOf('hangup');
    if (url === '/api/minitel/device' && options.method === 'PUT') {
      calls.push('choose');
      const body = JSON.parse(options.body);
      const d = stub.devices.find((x) => x.name === body.name && x.hostApi === body.hostApi);
      if (!d) return json({error: 'not an output device now'}, 400);
      stub.chosen = body;
      stub.device = `${d.name} (${d.hostApi}, #${d.index})`;
      stub.missing = null;
      return json({...status(), state: 'idle'});
    }
    if (url === '/api/minitel/device') { calls.push('device'); return json({...status(), state: 'idle'}); }
    if (url.startsWith('/api/minitel/devices')) {
      calls.push('devices');
      const current = (d) => !!stub.device && stub.device.startsWith(`${d.name} (${d.hostApi}`);
      return json({...status(), devices: stub.devices.map((d) => ({...d, current: current(d)})), hidden: stub.hidden || 0,
                   showingAll: url.includes('all=1'), preferredHostApi: 'Windows WASAPI', saved: stub.chosen,
                   settingsFile: 'settings.json', state: connected ? 'connecting' : 'idle'});
    }
    if (url === '/api/minitel/send') {
      calls.push('send');
      if (!stub.device) return json({error: status().deviceError, ...status()}, 503);
      return json({size: 449, seconds: window.stub.startsIn + 3.7, startsIn: window.stub.startsIn, state: 'connecting'});
    }
    if (url === '/api/minitel/hangup') { calls.push('hangup'); return json({state: 'idle'}); }
    if (url === '/api/status') {
      const real_status = await (await real(url, options)).json();
      return json({...real_status, ...status(), state: connected ? 'connecting' : 'idle', startsIn: 1});
    }
    return real(url, options);
  };
})()"""

@contextlib.asynccontextmanager
async def browser(path: str, url: str, window: tuple[int, int] = (1500, 940)) -> AsyncIterator[Cdp]:
    """A headless browser on a blank profile, already at ``url``."""
    profile = Path(tempfile.mkdtemp(prefix="mts-browser-"))
    port = free_port()
    proc = subprocess.Popen([
        path, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
        f"--window-size={window[0]},{window[1]}", "--no-first-run", "--no-default-browser-check",
        "--hide-scrollbars", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as session:
            targets: list = []
            for _ in range(150):
                try:
                    async with session.get(f"http://127.0.0.1:{port}/json/list") as r:
                        targets = [t for t in await r.json() if t["type"] == "page"]
                    if targets:
                        break
                except aiohttp.ClientError:
                    pass
                await asyncio.sleep(0.2)
            if not targets:
                raise RuntimeError("the browser did not start")
            async with session.ws_connect(targets[0]["webSocketDebuggerUrl"], max_msg_size=0) as ws:
                cdp = Cdp(ws)
                for domain in ("Page", "Runtime", "Log"):
                    await cdp.send(f"{domain}.enable")
                await cdp.send("Emulation.setDeviceMetricsOverride", width=window[0],
                               height=window[1], deviceScaleFactor=1, mobile=False)
                await cdp.send("Page.navigate", url=url)
                yield cdp
                cdp.reader.cancel()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
