"""The designer's web server: static files, the page API, the Virtual Minitel and the sender.

Everything listens on 127.0.0.1 only. The browser holds the page being edited; the server
validates, saves, compiles and sends it. Routes:

- ``GET /``, ``/static/...``: the editor (plain ES modules, no build step).
- ``GET /api/version``, ``/api/spec``, ``/api/status``.
- ``GET /api/pages``, ``GET|PUT /api/pages/{name}``: the pages folder.
- ``POST /api/validate``, ``/api/compile``, ``/api/export.vdt``: a page in the body.
- ``POST /api/emulator/send`` and ``GET /api/emulator/stream`` (server-sent events): the
  Virtual Minitel. The server feeds the compiled bytes to an emulator at the real 1200-baud pace
  (120 bytes/s) and streams the screen as it changes.
- ``GET /api/minitel/devices`` (the output devices, for the picker; ``?all=1`` lists every host
  API, ``?rescan=1`` looks for new devices first), ``POST /api/minitel/device`` (look for the
  sound card again), ``PUT /api/minitel/device`` (choose one and save the choice),
  ``/api/minitel/send``, ``/api/minitel/hangup``: the real Minitel, through the sound card that
  ``device_out``, the saved choice or the USB card's name picks. Never the system default.
"""

import asyncio
import base64
import datetime
import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aiohttp import web

from minitel_studio.demo import demo_page, test_card_2
from minitel_studio.designer.spec import editor_spec
from minitel_studio.emulator.interpreter import Interpreter
from minitel_studio.page.compiler import BYTES_PER_SECOND_1200, compile_page
from minitel_studio.page.io import (
    SUFFIX,
    PageFormatError,
    grid_layers,
    page_from_dict,
    page_to_dict,
    save,
)
from minitel_studio.page.model import Page
from minitel_studio.settings import SavedDevice
from minitel_studio.transport.audio_out import Sender, State
from minitel_studio.transport.devices import (
    AudioUnavailable,
    NeedsChoice,
    choose_output,
    clean_name,
    find_saved,
    list_outputs,
    preferred_host_api,
)

log = logging.getLogger("minitel_studio.designer")

STATIC = Path(__file__).parent / "static"
HOST = "127.0.0.1"
DEFAULT_PORT = 8370
FRAMES_PER_SECOND = 10  # Virtual Minitel updates while a page is arriving
KEEPALIVE_S = 15.0
PAGE_NAME = re.compile(r"^[\w][\w .()\-]{0,63}$")  # letters (any script), digits, space . ( ) -
MAX_BODY = 4 * 1024 * 1024


def default_pages_dir() -> Path:
    """``~/Documents/Minitel Studio/pages`` on macOS and Windows: outside the app folder, which
    the Mac launcher replaces on every update."""
    return Path.home() / "Documents" / "Minitel Studio" / "pages"


TEST_CARDS = (1, 2)


def build_test_card(version: str, today: datetime.date | None = None, card: int = 1) -> bytes:
    """Test card 1 (the Phase 1 showcase) or test card 2 (the open questions), with the app
    version and the date drawn in."""
    today = today or datetime.date.today()
    footer = f"Minitel Studio {today.isoformat()}"
    if card == 2:
        return test_card_2(subtitle=f"version {version}", footer=footer)
    return demo_page(subtitle=f"test card {version}", footer=footer)


class PageNameError(ValueError):
    pass


def page_path(pages_dir: Path, name: str) -> Path:
    name = name.strip()
    if not PAGE_NAME.match(name):
        raise PageNameError(
            "A page name is 1 to 64 letters, digits, spaces, dots, dashes or brackets, "
            "and starts with a letter or digit."
        )
    return pages_dir / f"{name}{SUFFIX}"


class VirtualMinitel:
    """An emulated Minitel fed at 1200-baud pace, with any number of SSE watchers."""

    def __init__(self, bytes_per_second: float = BYTES_PER_SECOND_1200) -> None:
        self.interpreter = Interpreter()
        self.bytes_per_second = bytes_per_second
        self.watchers: set[asyncio.Queue] = set()
        self.task: asyncio.Task | None = None
        self.progress = 1.0

    def frame(self) -> dict[str, Any]:
        screen = self.interpreter.screen
        return {"layers": grid_layers(screen.grid), "reveal": screen.reveal,
                "progress": self.progress}

    def broadcast(self) -> None:
        frame = self.frame()
        for queue in self.watchers:
            if queue.full():  # a slow browser only needs the newest screen
                queue.get_nowait()
            queue.put_nowait(frame)

    def play(self, data: bytes) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
        self.task = asyncio.get_running_loop().create_task(self._play(data))

    async def _play(self, data: bytes) -> None:
        per_frame = max(1, round(self.bytes_per_second / FRAMES_PER_SECOND))
        loop = asyncio.get_running_loop()
        start = loop.time()
        for i in range(0, len(data), per_frame):
            self.interpreter.feed(data[i : i + per_frame])
            self.progress = min(1.0, (i + per_frame) / len(data))
            self.broadcast()
            # Pace by the clock, so slow frames do not make the whole page slower.
            due = start + (i + per_frame) / self.bytes_per_second
            await asyncio.sleep(max(0.0, due - loop.time()))
        self.progress = 1.0
        self.broadcast()


class Designer:
    def __init__(
        self,
        pages_dir: Path,
        sender: Sender,
        version: str,
    ) -> None:
        self.pages_dir = pages_dir
        self.sender = sender
        self.version = version
        self.virtual = VirtualMinitel()
        self.device_name: str | None = None
        self.device_error: str | None = None
        self.needs_choice = False  # the user must choose a sound card (the picker opens)
        self.missing: str | None = None  # the saved device, when it is not plugged in
        self.last_ticket = 0
        self.last_state = State.IDLE
        self.spec = editor_spec(version)

    # --- app ---------------------------------------------------------------------------------

    def app(self) -> web.Application:
        app = web.Application(client_max_size=MAX_BODY, middlewares=[no_cache])
        app.add_routes([
            web.get("/", self.index),
            web.get("/api/version", self.get_version),
            web.get("/api/spec", self.get_spec),
            web.get("/api/status", self.get_status),
            web.get("/api/pages", self.list_pages),
            web.get("/api/pages/{name}", self.get_page),
            web.put("/api/pages/{name}", self.put_page),
            web.post("/api/validate", self.validate),
            web.post("/api/compile", self.compile),
            web.post("/api/export.vdt", self.export_vdt),
            web.post("/api/emulator/send", self.emulator_send),
            web.get("/api/emulator/stream", self.emulator_stream),
            web.get("/api/minitel/devices", self.minitel_devices),
            web.post("/api/minitel/device", self.minitel_device),
            web.put("/api/minitel/device", self.choose_minitel_device),
            web.post("/api/minitel/send", self.minitel_send),
            web.post("/api/minitel/hangup", self.minitel_hangup),
        ])
        app.router.add_static("/static/", STATIC)
        app.on_startup.append(self._startup)
        app.on_shutdown.append(self._shutdown)
        return app

    async def _startup(self, app: web.Application) -> None:
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        await self.refresh_device()

    async def _shutdown(self, app: web.Application) -> None:
        for queue in list(self.virtual.watchers):
            queue.put_nowait(None)  # ends each SSE response
        self.sender.hangup()

    async def refresh_device(self, rescan: bool = False) -> None:
        """Look the output device up again, for the status bar. With ``rescan``, PortAudio is
        restarted first (when no stream is open) so a card plugged in since is found."""
        loop = asyncio.get_running_loop()
        try:
            choice = await loop.run_in_executor(None, self.sender.choose_device, rescan)
        except AudioUnavailable as e:
            self.note_device_error(e)
            return
        self.note_device(choice.name())
        log.info("Audio output: %s (%s)", choice.name(), choice.why)

    def note_device(self, name: str) -> None:
        self.device_name, self.device_error, self.needs_choice, self.missing = name, None, False, None

    def note_device_error(self, e: AudioUnavailable) -> None:
        self.device_name, self.device_error = None, str(e)
        self.needs_choice = isinstance(e, NeedsChoice)
        self.missing = e.missing.name if isinstance(e, NeedsChoice) and e.missing else None
        log.warning("Audio output: none. %s", e)

    def device_status(self) -> dict[str, Any]:
        """The sound card part of /api/status, for the status bar and the Send dialog."""
        out = self.sender.audio.device_out
        return {
            "device": self.device_name,
            "deviceError": self.device_error,
            "needsChoice": self.needs_choice,
            "missing": self.missing,
            # device_out in minitel.toml wins over a choice made in the editor.
            "configured": None if out is None else str(out),
        }

    # --- simple GETs -------------------------------------------------------------------------

    async def index(self, request: web.Request) -> web.StreamResponse:
        return web.FileResponse(STATIC / "index.html")

    async def get_version(self, request: web.Request) -> web.Response:
        return web.json_response({"version": self.version})

    async def get_spec(self, request: web.Request) -> web.Response:
        return web.json_response(self.spec)

    async def get_status(self, request: web.Request) -> web.Response:
        state = self.sender.state
        if state != self.last_state:
            log.info("Minitel link: %s", state)
            self.last_state = state
        return web.json_response({
            "version": self.version,
            **self.device_status(),
            "state": str(state),
            "startsIn": round(self.sender.seconds_to_data(), 2),
            "secondsLeft": round(self.sender.seconds_left(self.last_ticket), 1),
            "underflows": self.sender.underflows,
            "pagesDir": str(self.pages_dir),
        })

    # --- pages -------------------------------------------------------------------------------

    async def list_pages(self, request: web.Request) -> web.Response:
        pages = []
        if self.pages_dir.is_dir():
            for path in sorted(self.pages_dir.glob(f"*{SUFFIX}"), key=lambda p: p.name.lower()):
                pages.append({
                    "name": path.name[: -len(SUFFIX)],
                    "modified": path.stat().st_mtime,
                })
        return web.json_response({"pages": pages, "folder": str(self.pages_dir)})

    async def get_page(self, request: web.Request) -> web.Response:
        try:
            path = page_path(self.pages_dir, request.match_info["name"])
            page = page_from_dict(json.loads(path.read_text(encoding="utf-8")))
        except PageNameError as e:
            return error(400, str(e))
        except FileNotFoundError:
            return error(404, f"There is no page called {request.match_info['name']!r}.")
        except (OSError, ValueError) as e:  # PageFormatError and JSON errors are ValueErrors
            return error(400, f"That page file cannot be read: {e}")
        return web.json_response(page_to_dict(page))

    async def put_page(self, request: web.Request) -> web.Response:
        try:
            path = page_path(self.pages_dir, request.match_info["name"])
            page = await read_page(request)
        except (PageNameError, PageFormatError) as e:
            return error(400, str(e))
        page.name = path.name[: -len(SUFFIX)]
        path.parent.mkdir(parents=True, exist_ok=True)
        save(page, path)
        log.info("Saved %s", path)
        return web.json_response({"name": page.name, "path": str(path)})

    async def validate(self, request: web.Request) -> web.Response:
        try:
            page = await read_page(request)
        except PageFormatError as e:
            return error(400, str(e))
        return web.json_response(page_to_dict(page))

    async def compile(self, request: web.Request) -> web.Response:
        try:
            page = await read_page(request)
        except PageFormatError as e:
            return error(400, str(e))
        result = compile_page(page)
        return web.json_response({
            "size": result.size,
            "seconds": round(result.seconds_at_1200, 1),
            "warnings": [
                {"row": w.row, "col": w.col, "message": w.message} for w in result.warnings
            ],
            "data": base64.b64encode(result.data).decode("ascii"),
        })

    async def export_vdt(self, request: web.Request) -> web.Response:
        try:
            page = await read_page(request)
        except PageFormatError as e:
            return error(400, str(e))
        name = page.name if PAGE_NAME.match(page.name) else "page"
        return web.Response(
            body=compile_page(page).data,
            content_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{name}.vdt"'},
        )

    # --- sending -----------------------------------------------------------------------------

    async def _bytes_to_send(self, request: web.Request) -> tuple[bytes, str]:
        body = await read_json(request)
        card = body.get("testcard")
        if card:
            # true (the original button) or a card number
            card = 1 if card is True else card
            if card not in TEST_CARDS:
                raise PageFormatError(f"no test card {card!r}: there are {TEST_CARDS}")
            return build_test_card(self.version, card=card), f"test card {card}"
        page = page_from_dict(body.get("page"))
        return compile_page(page).data, repr(page.name)

    async def emulator_send(self, request: web.Request) -> web.Response:
        try:
            data, what = await self._bytes_to_send(request)
        except PageFormatError as e:
            return error(400, str(e))
        self.virtual.play(data)
        seconds = len(data) / BYTES_PER_SECOND_1200
        log.info("Virtual Minitel: %s, %d bytes, %.1f s", what, len(data), seconds)
        return web.json_response({"size": len(data), "seconds": round(seconds, 1)})

    async def emulator_stream(self, request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(headers={
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        })
        await response.prepare(request)
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        queue.put_nowait(self.virtual.frame())
        self.virtual.watchers.add(queue)
        try:
            while True:
                try:
                    frame = await asyncio.wait_for(queue.get(), KEEPALIVE_S)
                except TimeoutError:
                    await response.write(b": keep-alive\n\n")
                    continue
                if frame is None:
                    break
                await response.write(f"data: {json.dumps(frame)}\n\n".encode())
        except ConnectionResetError:
            pass  # the browser went away
        finally:
            self.virtual.watchers.discard(queue)
        return response

    async def minitel_device(self, request: web.Request) -> web.Response:
        """Look for the sound card again (each Send asks first, so plugging it in needs no
        restart)."""
        await self.refresh_device(rescan=True)
        return web.json_response({**self.device_status(), "state": str(self.sender.state)})

    async def minitel_devices(self, request: web.Request) -> web.Response:
        """The output devices for the picker: the preferred host API's only (WASAPI on Windows,
        Core Audio on macOS) unless ``?all=1``. ``?rescan=1`` (the Refresh button) restarts
        PortAudio first, when no stream is open, so a card plugged in since is listed."""
        show_all = request.query.get("all") == "1"
        await self.refresh_device(rescan=request.query.get("rescan") == "1")
        loop = asyncio.get_running_loop()
        try:
            snapshot = await loop.run_in_executor(None, self.sender.snapshot, False)
        except AudioUnavailable as e:
            return error(503, str(e))
        audio = self.sender.audio
        settings = self.sender.settings
        saved = settings.output_device() if settings else None
        try:
            current = choose_output(snapshot, audio.device_out, audio.host_api, saved).device.index
        except AudioUnavailable:
            current = None
        shown, hidden = list_outputs(snapshot, show_all=show_all, host_api=audio.host_api)
        api_names = {h.index: h.name for h in snapshot.host_apis}
        preferred = preferred_host_api(snapshot)
        return web.json_response({
            **self.device_status(),
            "devices": [
                {
                    "index": d.index,
                    "name": clean_name(d.name),
                    "hostApi": api_names.get(d.host_api, "?"),
                    "systemDefault": d.index == snapshot.default_output,
                    "current": d.index == current,
                }
                for d in shown
            ],
            "hidden": hidden,
            "showingAll": show_all,
            "preferredHostApi": preferred.name if preferred else None,
            "saved": {"name": saved.name, "hostApi": saved.host_api} if saved else None,
            "settingsFile": str(settings.path) if settings else None,
            "state": str(self.sender.state),
        })

    async def choose_minitel_device(self, request: web.Request) -> web.Response:
        """Choose the output for the Minitel (``{"name", "hostApi"}``, as the list gives them) and
        save it in the settings file, outside the app folder."""
        try:
            body = await read_json(request)
        except PageFormatError as e:
            return error(400, str(e))
        name, host_api = body.get("name"), body.get("hostApi")
        if not (isinstance(name, str) and name and isinstance(host_api, str) and host_api):
            return error(400, "Give the device's name and host API, as the list shows them.")
        settings = self.sender.settings
        if settings is None:
            return error(500, "This server has no settings file to save the choice in.")
        loop = asyncio.get_running_loop()
        try:
            snapshot = await loop.run_in_executor(None, self.sender.snapshot, False)
        except AudioUnavailable as e:
            return error(503, str(e))
        chosen = SavedDevice(name, host_api)
        if find_saved(snapshot, chosen) is None:
            return error(400, f"{chosen.label()} is not an output device now. Click Refresh.")
        try:
            settings.set_output_device(chosen)
        except OSError as e:
            return error(500, f"Could not save the choice in {settings.path}: {e}")
        log.info("Minitel output chosen: %s (saved in %s)", chosen.label(), settings.path)
        await self.refresh_device()
        return web.json_response({**self.device_status(), "state": str(self.sender.state)})

    async def minitel_send(self, request: web.Request) -> web.Response:
        try:
            data, what = await self._bytes_to_send(request)
        except PageFormatError as e:
            return error(400, str(e))
        was = self.sender.state
        loop = asyncio.get_running_loop()
        try:
            # From idle this looks the device up afresh: a card plugged in since is found.
            self.last_ticket = await loop.run_in_executor(None, self.sender.send, data)
        except AudioUnavailable as e:
            log.error("Send to Minitel failed: %s", e)
            self.note_device_error(e)
            return web.json_response({"error": str(e), **self.device_status()}, status=503)
        if was is State.IDLE and self.sender.choice is not None:
            self.note_device(self.sender.choice.name())
        seconds = self.sender.seconds_left(self.last_ticket)
        log.info("Minitel: sending %s, %d bytes, about %.0f s, to %s",
                 what, len(data), seconds, self.sender.name())
        return web.json_response({
            "size": len(data),
            "seconds": round(seconds, 1),
            "startsIn": round(self.sender.seconds_to_data(), 2),
            "state": str(self.sender.state),
            "device": self.device_name,
        })

    async def minitel_hangup(self, request: web.Request) -> web.Response:
        self.sender.hangup()
        log.info("Minitel: hung up")
        return web.json_response({"state": str(self.sender.state)})


@web.middleware
async def no_cache(request: web.Request, handler: Callable) -> web.StreamResponse:
    """The launcher updates the app on every start: never let the browser use old files."""
    response = await handler(request)
    if not response.prepared:
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


def error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


async def read_json(request: web.Request) -> dict:
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise PageFormatError(f"The request is not valid JSON: {e}") from None
    if not isinstance(body, dict):
        raise PageFormatError("The request must be a JSON object.")
    return body


async def read_page(request: web.Request) -> Page:
    return page_from_dict(await read_json(request))
