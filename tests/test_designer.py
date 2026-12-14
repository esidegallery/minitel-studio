"""The designer server: pages API, compile and export, the Virtual Minitel stream, sending to
the Minitel (with a fake sounddevice), the version string and the ``mts designer`` command."""

import asyncio
import base64
import datetime
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer
from demod import decode_bytes
from fakesd import FakeSoundDevice, _dev

from minitel_studio.config import AudioConfig, ModemConfig
from minitel_studio.designer.server import (
    Designer,
    build_test_card,
    default_pages_dir,
    page_path,
)
from minitel_studio.emulator.interpreter import Interpreter, emulate
from minitel_studio.page.compiler import compile_page
from minitel_studio.page.io import page_to_dict
from minitel_studio.page.model import Page
from minitel_studio.settings import SavedDevice, Settings
from minitel_studio.transport.audio_out import Sender
from minitel_studio.transport.devices import AudioUnavailable
from minitel_studio.version import version_for
from minitel_studio.videotex.codes import Colour, Size

ROOT = Path(__file__).resolve().parents[1]


def sample_page() -> Page:
    page = Page(name="sample")
    page.set_text(3, 5, "HELLO", size=Size.DOUBLE, fg=Colour.YELLOW)
    page.set_text(10, 2, " blue band ", bg=Colour.BLUE)
    for x in range(20):
        page.set_mosaic_pixel(x, 40, True)
    return page


def run(coro):
    return asyncio.run(coro)


async def client_for(designer: Designer) -> TestClient:
    client = TestClient(TestServer(designer.app()))
    await client.start_server()
    return client


def make_designer(tmp_path: Path, sd: FakeSoundDevice | None = None,
                  **audio) -> tuple[Designer, FakeSoundDevice]:
    sd = sd or FakeSoundDevice()
    settings = Settings(tmp_path / "settings" / "settings.json")
    sender = Sender(AudioConfig(**audio), ModemConfig(), sounddevice=sd, settings=settings)
    return Designer(tmp_path / "pages", sender, "9.9.9+abcdef0"), sd


def test_index_static_version_and_spec(tmp_path: Path) -> None:
    async def go() -> None:
        designer, _ = make_designer(tmp_path)
        client = await client_for(designer)
        try:
            r = await client.get("/")
            assert r.status == 200 and "Minitel Studio" in await r.text()
            assert r.headers["Cache-Control"] == "no-cache"
            for name in ("js/editor.js", "js/renderer.js", "js/model.js", "style.css"):
                r = await client.get(f"/static/{name}")
                assert r.status == 200, name
            assert await (await client.get("/api/version")).json() == {"version": "9.9.9+abcdef0"}
            spec = await (await client.get("/api/spec")).json()
            assert spec["geometry"]["cols"] == 40 and spec["geometry"]["lastRow"] == 24
            assert "é" in spec["font"]["glyphs"] and "£" in spec["paletteChars"]
            assert [c["name"] for c in spec["colours"]][:2] == ["black", "red"]
            assert spec["greyOrder"] == [0, 4, 1, 5, 2, 6, 3, 7]
            assert spec["send"] == {"connectWindowS": 5.0, "cardName": "USB PnP Sound Device"}
            assert spec["blink"] == {"shownMs": 1000, "hiddenMs": 1000}  # PROTOCOL.md §9 [V]
            assert spec["profile"]["name"] == "m1-telic"
            assert sorted(spec["profile"]["unsupported"]) == ["§", "ß"]
            assert spec["profile"]["shownAs"] == "_"
            assert "§" in spec["paletteChars"] and "œ" in spec["paletteChars"]
            assert spec["aliases"] == {"^": "↑"} and "↑" in spec["font"]["glyphs"]
            assert spec["font"]["underlineRow"] == 8
            status = await (await client.get("/api/status")).json()
            assert status["device"] == "USB PnP Sound Device (Core Audio, #2)"
            assert status["state"] == "idle"
            assert (tmp_path / "pages").is_dir()  # created at startup
        finally:
            await client.close()

    run(go())


def test_save_list_load_pages(tmp_path: Path) -> None:
    async def go() -> None:
        designer, _ = make_designer(tmp_path)
        client = await client_for(designer)
        try:
            body = page_to_dict(sample_page())
            r = await client.put("/api/pages/My page 1", json=body)
            assert r.status == 200, await r.text()
            saved = tmp_path / "pages" / "My page 1.mtp.json"
            assert saved.exists()
            listing = await (await client.get("/api/pages")).json()
            assert [p["name"] for p in listing["pages"]] == ["My page 1"]
            loaded = await (await client.get("/api/pages/My page 1")).json()
            assert loaded["name"] == "My page 1"
            assert loaded["layers"] == body["layers"]

            assert (await client.put("/api/pages/..%2Fevil", json=body)).status in (400, 404)
            r = await client.put("/api/pages/.hidden", json=body)
            assert r.status == 400 and "page name" in (await r.json())["error"]
            bad = dict(body, layers={"text": []})
            r = await client.put("/api/pages/bad", json=bad)
            assert r.status == 400
            assert (await client.get("/api/pages/missing")).status == 404
            saved.with_name("broken.mtp.json").write_text("{", encoding="utf-8")
            assert (await client.get("/api/pages/broken")).status == 400
        finally:
            await client.close()

    run(go())


def test_page_names() -> None:
    folder = Path("pages")
    assert page_path(folder, " café 2 ").name == "café 2.mtp.json"
    for bad in ("", "../x", "a/b", "a\\b", ".x", "x" * 65):
        with pytest.raises(ValueError):
            page_path(folder, bad)


def test_validate_compile_and_export(tmp_path: Path) -> None:
    async def go() -> None:
        designer, _ = make_designer(tmp_path)
        client = await client_for(designer)
        try:
            page = sample_page()
            body = page_to_dict(page)
            assert await (await client.post("/api/validate", json=body)).json() == body
            result = await (await client.post("/api/compile", json=body)).json()
            expected = compile_page(page)
            assert base64.b64decode(result["data"]) == expected.data
            assert result["size"] == expected.size and result["warnings"] == []
            r = await client.post("/api/export.vdt", json=body)
            assert await r.read() == expected.data
            assert 'filename="sample.vdt"' in r.headers["Content-Disposition"]

            # A text cell whose background has no space before it gets a warning.
            invalid = Page(name="x")
            invalid.set_text(5, 1, "AB", bg=Colour.RED)
            result = await (await client.post("/api/compile", json=page_to_dict(invalid))).json()
            assert {(w["row"], w["col"]) for w in result["warnings"]} == {(5, 1), (5, 2)}

            r = await client.post("/api/compile", data=b"not json",
                                  headers={"Content-Type": "application/json"})
            assert r.status == 400
        finally:
            await client.close()

    run(go())


def test_virtual_minitel_streams_the_page(tmp_path: Path) -> None:
    async def go() -> None:
        designer, _ = make_designer(tmp_path)
        designer.virtual.bytes_per_second = 100_000  # fast, for the test
        client = await client_for(designer)
        try:
            page = sample_page()
            stream = await client.get("/api/emulator/stream")
            first = json.loads((await stream.content.readline()).decode()[len("data: "):])
            await stream.content.readline()  # the blank line after each event
            assert len(first["layers"]["text"]) == 25  # rows 0-24
            r = await client.post("/api/emulator/send", json={"page": page_to_dict(page)})
            assert (await r.json())["size"] == compile_page(page).size
            frame = None
            while frame is None or frame["progress"] < 1:
                line = await asyncio.wait_for(stream.content.readline(), 5)
                if line.startswith(b"data: "):
                    frame = json.loads(line[len("data: "):])
            want = page_to_dict(page)["layers"]
            assert {k: v[1:] for k, v in frame["layers"].items()} == want
            stream.close()

            r = await client.post("/api/emulator/send", json={"testcard": True})
            assert (await r.json())["size"] == len(build_test_card("9.9.9+abcdef0"))
            r = await client.post("/api/emulator/send", json={"testcard": 1})
            assert (await r.json())["size"] == len(build_test_card("9.9.9+abcdef0"))
            r = await client.post("/api/emulator/send", json={"testcard": 2})
            assert (await r.json())["size"] == len(build_test_card("9.9.9+abcdef0", card=2))
            r = await client.post("/api/emulator/send", json={"testcard": 3})
            assert r.status == 400 and "no test card 3" in (await r.json())["error"]
        finally:
            await client.close()

    run(go())


def test_virtual_minitel_paces_at_1200_baud() -> None:
    async def go() -> float:
        from minitel_studio.designer.server import VirtualMinitel

        virtual = VirtualMinitel()
        start = time.monotonic()
        virtual.play(b"\x0c" + b"A" * 59)  # 60 bytes = 0.5 s at 120 bytes/s
        await virtual.task
        return time.monotonic() - start

    assert run(go()) == pytest.approx(0.5, abs=0.15)


def test_send_to_minitel_and_hang_up(tmp_path: Path) -> None:
    async def go() -> None:
        designer, sd = make_designer(tmp_path)
        sd.latency_s = 0.0
        client = await client_for(designer)
        try:
            r = await client.post("/api/minitel/send", json={"testcard": True})
            body = await r.json()
            assert r.status == 200, body
            assert body["state"] == "connecting"
            assert body["startsIn"] == pytest.approx(6.0, abs=0.01)  # the carrier plays first
            card = build_test_card("9.9.9+abcdef0")
            assert body["seconds"] == pytest.approx(6.0 + len(card) / 120, abs=0.1)
            stream = sd.streams[0]
            stream.pump_seconds(body["seconds"] + 0.2)
            status = await (await client.get("/api/status")).json()
            assert status["state"] == "connected" and status["secondsLeft"] == 0
            assert decode_bytes(stream.mono(), 48000) == build_test_card("9.9.9+abcdef0")
            r = await client.post("/api/minitel/hangup", json={})
            assert (await r.json())["state"] == "idle"
            assert stream.closed
        finally:
            await client.close()

    run(go())


def test_send_asks_without_the_card_and_finds_it_once_plugged_in(tmp_path: Path) -> None:
    async def go() -> None:
        sd = FakeSoundDevice()
        sd.unplug("USB PnP Sound Device")
        sd._initialize()  # the app started without the card
        designer, _ = make_designer(tmp_path, sd)
        client = await client_for(designer)
        message = ("No sound card is chosen for the Minitel, and no USB PnP Sound Device is "
                   "plugged in. Choose the output wired to the Minitel.")
        try:
            status = await (await client.get("/api/status")).json()
            assert status["device"] is None and status["needsChoice"]
            assert status["deviceError"] == message and status["missing"] is None
            r = await client.post("/api/minitel/send", json={"testcard": True})
            body = await r.json()
            assert r.status == 503 and body["error"] == message and body["needsChoice"]
            assert sd.streams == []  # nothing went to the speakers

            sd.plug(_dev(3, "USB PnP Sound Device", 1, 2, 48000.0))
            found = await (await client.post("/api/minitel/device", json={})).json()
            assert found["device"] == "USB PnP Sound Device (Core Audio, #3)"
            assert not found["needsChoice"] and found["state"] == "idle"
            status = await (await client.get("/api/status")).json()
            assert status["device"] == found["device"]
            r = await client.post("/api/minitel/send", json={"testcard": True})
            assert r.status == 200
            assert sd.streams[0].kwargs["device"] == 3
        finally:
            await client.close()

    run(go())


def test_send_without_audio_is_a_clear_error(tmp_path: Path) -> None:
    async def go() -> None:
        designer, sd = make_designer(tmp_path)
        sd.fail_open = True
        client = await client_for(designer)
        try:
            r = await client.post("/api/minitel/send", json={"page": page_to_dict(sample_page())})
            assert r.status == 503
            assert "Could not play to USB PnP Sound Device" in (await r.json())["error"]
        finally:
            await client.close()

        def no_audio():
            raise AudioUnavailable("No audio output devices found.")

        designer, _ = make_designer(tmp_path)
        designer.sender._sd = None
        designer.sender._sounddevice = no_audio  # type: ignore[method-assign]
        client = await client_for(designer)
        try:
            status = await (await client.get("/api/status")).json()
            assert status["device"] is None and "No audio output" in status["deviceError"]
        finally:
            await client.close()

    run(go())


def test_test_card_shows_version_and_date() -> None:
    screen = emulate(build_test_card("1.2.3+abc1234", datetime.date(2026, 12, 7)))
    text = "\n".join("".join(c.ch for c in screen.row_cells(r)) for r in range(1, 25))
    assert "test card 1.2.3+abc1234" in text
    assert "2026-12-07" in text


def screen_rows(screen) -> list[str]:
    return ["".join(c.ch or "." for c in screen.row_cells(r)) for r in range(25)]


def test_test_card_2() -> None:
    """Test card 2 (HARDWARE.md "Round 2 checks"): what the emulator expects on each line."""
    it = Interpreter()
    it.feed(build_test_card("1.2.3+abc1234", datetime.date(2026, 12, 9), card=2))
    s, rows = it.screen, screen_rows(it.screen)
    assert it.warnings == []
    assert rows[3].startswith("version 1.2.3+abc1234") and "2026-12-09" in rows[24]
    # Every ASCII probe, in double height, beside its name.
    for ch, name in [("`", "grave"), ("{", "l-brace"), ("\\", "bkslash"), ("@", "at")]:
        row = next(r for r in (6, 8, 10) if f"{ch} {name}" in rows[r])
        assert s[row, rows[row].index(ch) + 1].size == Size.DOUBLE_HEIGHT  # rows[] is 0-based
    # G2 in double size, spaced out; m1-telic shows "_" for ß and § (PROTOCOL.md §12 [V]).
    assert rows[12][4:37:3] == "œŒ__£°±÷←→↓"
    assert all(s[12, c].size == Size.DOUBLE for c in range(5, 36, 3))
    # The blue zone wraps: row 15 starts on black and is blue again from its first space.
    assert rows[14].endswith("then black:      ") and s[14, 40].bg == Colour.BLUE
    assert rows[15].startswith("BLACK blue-again")
    assert [s[15, c].bg for c in (1, 5, 6, 7)] == [Colour.BLACK] * 2 + [Colour.BLUE] * 2
    # DEL erases in place and does not move the cursor.
    assert rows[16].startswith("DEL: 'A C'=A C  'AYC'=AYC")
    # Double width at column 40 is narrow, and C wraps to the start of row 18, wide.
    assert s[17, 40].ch == "B" and s[17, 40].size == Size.NORMAL
    assert s[18, 1].ch == "C" and s[18, 1].size == Size.DOUBLE_WIDTH
    # x clips W's top-right; y removes M.
    assert s[20, 2].ch == "W" and s[19, 3].ch == "x"
    assert s[20, 6].ch == "y" and [s[r, c].ch for r, c in ((19, 6), (19, 7), (20, 7))] == [" "] * 3
    # After US: plain white on black.
    after_us = [s[21, c] for c in range(1, 33)]
    assert all(c.fg == Colour.WHITE and c.bg == Colour.BLACK and not c.inverse
               and not c.blink and not c.underline and c.size == Size.NORMAL for c in after_us)
    # Lining over " a b  c": the emulator underlines the spaces too (§9 [D]).
    assert rows[22].startswith("Lined: a b  c")
    assert all(s[22, c].underline for c in range(7, 14)) and not s[22, 14].underline


def test_default_pages_dir_is_in_documents() -> None:
    assert default_pages_dir() == Path.home() / "Documents" / "Minitel Studio" / "pages"


# --- version -------------------------------------------------------------------------------------

SHA = "0123456789abcdef0123456789abcdef01234567"


def test_version_from_git_ref(tmp_path: Path) -> None:
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "refs" / "heads" / "main").write_text(SHA + "\n")
    assert version_for(tmp_path, "1.0") == "1.0+0123456"


def test_version_from_packed_refs_and_detached_head(tmp_path: Path) -> None:
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/x\n")
    (git / "packed-refs").write_text(f"# pack-refs\n{SHA} refs/heads/x\n")
    assert version_for(tmp_path, "1.0") == "1.0+0123456"
    (git / "HEAD").write_text("fedcba9876543210fedcba9876543210fedcba98\n")
    assert version_for(tmp_path, "1.0") == "1.0+fedcba9"


def test_version_from_launcher_file_or_bare(tmp_path: Path) -> None:
    assert version_for(tmp_path, "1.0") == "1.0"
    (tmp_path / "VERSION").write_text(SHA.upper() + "\n")
    assert version_for(tmp_path, "1.0") == "1.0+0123456"
    (tmp_path / "VERSION").write_text("not a sha\n")
    assert version_for(tmp_path, "1.0") == "1.0"


def test_this_checkout_has_a_commit_in_its_version() -> None:
    from minitel_studio.version import full_version

    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    assert "+" in full_version()


# --- mts designer ---------------------------------------------------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_mts_designer_serves_the_editor(tmp_path: Path) -> None:
    port = _free_port()
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "minitel_studio", "designer", "--no-browser",
         "--port", str(port), "--pages", str(tmp_path / "pages")],
        cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
    )
    try:
        version = None
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=1) as r:
                    version = json.load(r)["version"]
                break
            except OSError:
                time.sleep(0.1)
        assert version, "the designer did not start"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
            assert b"<title>Minitel Studio</title>" in r.read()
        # A second copy on the same port says so, instead of a traceback.
        second = subprocess.run(
            [sys.executable, "-m", "minitel_studio", "designer", "--no-browser",
             "--port", str(port), "--pages", str(tmp_path / "pages")],
            cwd=tmp_path, capture_output=True, text=True, env=env, timeout=30,
        )
        assert second.returncode == 1
        assert "already running" in second.stderr
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=10)
    assert f"Minitel Studio {version}" in out
    assert "Pages folder:" in out and "Audio output" in out
