# Minitel Studio: architecture and plan

Working name **Minitel Studio**: repo `minitel-studio`, Python package `minitel_studio`, CLI `mts`.
Rename freely; it only needs doing once.

## 1. Goals

1. **Page designer:** draw text and mosaic graphics on a 40 × 24 canvas that behaves like the
   real screen. It has a tool palette (select, text, mosaic brush, rectangle, fill, eraser,
   eyedropper, input-field tool), a character palette (G0, G1 mosaics, G2 accents/symbols)
   and attribute controls. It saves an editable source file and exports `.vdt` and `.wav`.
2. **Programmable server:** answer the Minitel over the audio interface, send pages, receive
   keystrokes and run small Python scripts ("services") that decide what happens next.
3. **Simple to set up on Windows 11 and macOS:** one Python install, one `pip install`, three runtime
   dependencies, no build step for the UI. Tim uses Windows; a collaborator uses a MacBook.
   **The macOS user (M1) is not a developer and only runs the app.** Everything M1 uses must
   eventually work from a double-click launcher, with no terminal typing, compiler or Homebrew.
   The intended approach (Phase 8) is a `.command` launcher that installs uv if needed and uses
   it to fetch Python 3.14 and the dependencies. Avoid any dependency or design choice that
   would make this hard (see DECISIONS.md).
4. **Testable without the Minitel:** a built-in emulator and a "virtual Minitel" in the browser,
   so most development and all CI run without hardware.

Non-goals for v1: the Minitel 1B 80-column / VT52 modes, DRCS (redefinable characters), X.25 / real
phone-network dialling, multi-line servers.

## 2. Stack decision

**Python 3.14+ for everything except the designer UI, which is plain HTML + JavaScript
(ES modules, no bundler, no npm) served locally by the Python app.**

| Dependency | Why | Notes |
|---|---|---|
| `numpy` | Vectorised DSP for the V.23 modem | Windows wheels available |
| `sounddevice` | Full-duplex audio I/O through PortAudio (WASAPI/MME on Windows, Core Audio on macOS) | The pip wheels for Windows and macOS (universal2, Intel and Apple Silicon) bundle PortAudio, so nothing else to install. On Linux, install `libportaudio2`. |
| `aiohttp` | One asyncio web server for the designer's static files, JSON API and WebSockets (virtual Minitel and WS transport) | Fits the asyncio server runtime |
| `pytest` (dev only) | Tests | |

Everything else comes from the standard library: `asyncio`, `wave`, `json`, `tomllib`, `argparse`,
`zlib`/`struct` (a minimal PNG writer for screenshots), `pathlib`, `importlib`.

### Does Python suffice? Yes.

The data rates are tiny: 1200 bit/s down and 75 bit/s up. At 48 kHz that is a few hundred
thousand samples per second of very simple arithmetic, which numpy handles in a fraction of a
millisecond per 10 ms audio block. Real-time constraints are loose. The Minitel tolerates
hundreds of milliseconds of latency, and the only hard requirement is a gap-free output
stream, which a PortAudio callback with a pre-filled sample queue provides. Python is also the
nicest language for the *programmable* part: services are short, readable scripts.

### Options considered

| Option | For | Against | Verdict |
|---|---|---|---|
| **Python core + browser UI (chosen)** | The browser canvas is ideal for a pixel editor. No build step. The encoding logic stays in one place (Python). | Two languages. The app must be running to use the designer. | **Chosen** |
| Python + tkinter designer | Zero extra dependencies, one language | Clumsy canvas, dated widgets, harder to make a pleasant pixel editor | Rejected for the UI |
| Electron + Svelte | Familiar from the Blackbox media tool; polished | Heavy toolchain. Audio I/O from Node needs native modules. More moving parts than the problem needs. | Rejected |
| All in the browser (Web Audio modem) | Nothing to install | The browser's echo cancellation and AGC must be fought. Audio-device selection is awkward. Services would run in a browser tab. | Possible later demo |
| Use **miedit** for pages, build only the server | Fastest route to a working service | Not your own tool. `.vdt` carries no input-field definitions. | **Good stop-gap.** `.vdt` import is in scope. |

### One repo, not several

The designer, server and CLI all share the page model, compiler, emulator and modem. Separate
repos would mean versioning and publishing a core library between them before anything works.
Start with a **monorepo**. If it later makes sense, `minitel_studio.core` can be split out
without changing its API.

### Licensing note

pynitel is AGPL-3.0, and miedit's licence must be checked before reuse. Treat both as
**behavioural references only**. Pick this repo's licence early (MIT is simplest) and record it
in `DECISIONS.md`.

## 3. System overview

```
           ┌────────────────────────── browser ───────────────────────────┐
           │  Designer UI (canvas, tools)      Virtual Minitel (canvas)    │
           └───────────────┬──────────────────────────────┬───────────────┘
                     HTTP/JSON API                    WebSocket
           ┌───────────────┴──────────────────────────────┴───────────────┐
           │                  aiohttp app  (mts designer / mts serve)      │
           └───────────────┬──────────────────────────────┬───────────────┘
                           │                              │
   ┌───────────────────────┴─────── core library ─────────┴─────────────────┐
   │ videotex   codes, Builder, keyboard parser, charsets                    │
   │ page       Cell/Page model, JSON I/O, compiler (Page→bytes), validator  │
   │ emulator   bytes → Screen (same Cell type as Page), text/PNG render     │
   │ modem      V.23 modulator/demodulator, 7E1 UART, answer preamble, WAV   │
   │ transport  Transport ABC: Audio | Loopback | TCP | WebSocket            │
   │ server     Session, Service, field input, runner, hot reload           │
   └───────────────────────────────┬──────────────────────────────────────────┘
                                   │ AudioTransport (sounddevice duplex stream)
                         USB audio interface ⇄ phone jack ⇄ Minitel
```

**Key unification:** the emulator's `Screen` and the designer's `Page` use **the same `Cell`
type**. A `Page` is a `Screen` plus regions (input/output fields) plus metadata. So:

- the preview of a page is exactly `emulate(compile(page))`, computed in Python;
- importing a `.vdt` is `emulate(bytes)` turned into a `Page`;
- the main correctness test is the round trip `emulate(compile(page)) == page.screen`;
- the virtual Minitel and the designer share one JavaScript grid renderer.

## 4. Components

### 4.1 `videotex`: protocol vocabulary (stdlib only)
- `codes.py`: named constants for every byte in `docs/PROTOCOL.md` (C0, ESC attributes, SEP keys, SS2 table, PRO codes).
- `builder.py`: a fluent byte builder, for example `B().clear().pos(1,1).fg(WHITE).text("HELLO").mosaic(0b111111).rep(10).bytes()`, with mapping from Unicode text to G0/G2 (é → SS2 42 65).
- `keyboard.py`: an incremental **parser** for bytes from the Minitel, producing events (`Char('A')`, `Key.ENVOI`, `Accented('é')`, `Unknown(b)`). It must tolerate sequences split across reads.
- `charsets.py`: G1 bit ↔ 2 × 3 block mapping and the G2 tables.

### 4.2 `emulator`: Videotex interpreter (stdlib only)
- `Screen`: 25 × 40 `Cell`s plus cursor plus current attribute state.
- `Interpreter.feed(bytes)`: implements C0, US addressing, ESC attributes, the serial/zone attribute rules with delimiters, REP, SO/SI, SS2, double size and wrap.
- `render_text(screen)`: an ASCII/Unicode dump with mosaics as Unicode sextants (U+1FB00 block). Useful in tests and terminals.
- `render_png(screen, scale, grey=True)`: a minimal PNG writer using `zlib` and `struct` with the shared bitmap font. **This lets Claude Code look at its own output.**
- Font: `assets/font_g0.json` holds an **original** 8 × 10 bitmap for 0x20–0x7E plus accent marks. Mosaics are generated procedurally. The same JSON is served to the browser.

### 4.3 `page`: the source format and compiler
- `model.py`: `Cell(ch, mode, fg, bg, blink, inverse, underline, conceal, size)` and `Page(cells[24][40], regions, meta)`.
- `io.py`: loads and saves `.mtp.json` (schema in §5).
- `compiler.py`: Page → Videotex bytes. It must:
  - emit row-by-row, re-sending attributes after every US;
  - only emit changed attributes;
  - use **REP** for runs and skip default-blank cells with US jumps when that is cheaper;
  - place serial attributes before a delimiter;
  - handle double-size anchoring.
  Output size is a first-class metric (bytes and seconds at 1200 baud), shown in the designer.
- `validator.py`: returns structured warnings. Examples: "bg change at r5c12 has no delimiter"; "double height on row 1"; "content in row 0"; "region overlaps"; "page exceeds N seconds".
- `importer.py`: `.vdt` → Page through the emulator.
- Dynamic content: `compile_dynamic(page, values)` appends positioned text for **output regions** after the cached static bytes.

### 4.4 `modem`: V.23 (numpy)
- `uart.py`: byte ↔ 7E1 bit frames, parity check.
- `modulator.py`: a phase-continuous NCO with a fractional bit clock. `Modulator(rate, baud=1200, mark=1300, space=2100).push(bytes) → float32 samples`. Also generates idle mark and tones.
- `preamble.py`: the answer sequence (2100 Hz → silence → 1300 Hz), with configurable durations (`docs/PROTOCOL.md` §4).
- `demodulator.py`: band-limit, then I/Q mix to the channel centre (420 Hz up, 1700 Hz down), low-pass, phase discriminator, bit slicer, then a UART state machine that samples mid-bit and checks parity and stop. It also reports **carrier present/lost** and signal level. Both channels are supported: 75 baud is needed live, and 1200 baud is needed to decode the hxc WAVs and for loopback tests.
- `wavio.py`: read and write mono WAV through stdlib `wave`, with resampling when the rate differs.

### 4.5 `transport`: byte pipes with connection events
```python
class Transport(ABC):
    async def start(self) -> None: ...
    async def wait_connected(self) -> None: ...      # carrier up / client connected
    async def read(self) -> bytes: ...               # raises Disconnected
    async def write(self, data: bytes) -> None: ...  # resolves when *played*, not queued
    async def hangup(self) -> None: ...
```
- `AudioTransport`: the audio callbacks only copy samples in and out of ring buffers. Two modes:
  - **`duplex`:** one `sounddevice.Stream`, used when input and output are the same device.
  - **`split`:** a separate `InputStream` and `OutputStream`, used when the USB card shows up as two
    devices or the OS will not open a cross-device duplex stream. This is the safe default.
  The receive and transmit directions are independent: the demodulator resynchronises on every
  start bit, and nothing needs sample-locking between input and output. So `split` costs nothing,
  and clock drift between the two devices does not matter. A worker thread runs the demodulator and pushes events into asyncio with `call_soon_threadsafe`. It contains the answer state machine (`idle → ringing loop → connected → hangup`). `write()` resolves only once the audio has gone out, so services can time things honestly.
- `LoopbackTransport`: connects a session directly to an in-process `Interpreter` for tests.
- `WebSocketTransport`: talks to the virtual Minitel page. The server sends **screen snapshots and diffs as JSON** rendered by the shared JS renderer; the browser sends keys as Minitel bytes. Optional raw-bytes mode lets miedit-style emulators connect.
- `TcpTransport`: raw bytes over TCP, for third-party telnet-style emulators (optional).

### 4.6 `server`: the programmable part
A service is a Python file with handlers that return the next page name: a simple, readable state machine.

```python
# services/hello.py
from minitel_studio.server import Service, Key

svc = Service("hello", start="home")

@svc.page("home")
async def home(s):
    await s.show("pages/home.mtp.json", date=s.now("%d/%m/%Y"))
    r = await s.input()                     # edits the page's input regions
    if r.key is Key.ENVOI and r["name"]:
        s.state["name"] = r["name"]
        return "greet"
    if r.key is Key.SOMMAIRE:
        return "home"
    await s.flash("TAPEZ VOTRE NOM", row=0)  # status-line message
    return "home"

@svc.page("greet")
async def greet(s):
    await s.show("pages/greet.mtp.json", name=s.state["name"])
    await s.wait_key(Key.RETOUR, Key.SOMMAIRE)
    return "home"
```

The `Session` API includes:
- `show(page, **outputs)`;
- `input(regions=None, timeout=None)` → `InputResult(key, fields)`;
- `wait_key(*keys)`, `write(bytes)`, `text(row, col, str, **attrs)`;
- `clear()`, `beep()`, `cursor(on)`, `flash(msg)`;
- `state` (a per-session dict) and `hangup()`.

Server-side field editing:
- echo, with the configured echo attributes;
- **Correction** = backspace; **Annulation** = clear the field;
- **Suite/Retour** = next/previous field; **Envoi** = submit;
- **Sommaire/Guide** = return to the handler with that key;
- typing stops at the field length (beep).

The runner loads a service by path, runs one session at a time per transport, catches handler
exceptions (shows an error page and logs the trace) and **hot-reloads** the service file on save.

### 4.7 `designer`: web UI plus API

**As built for the MVP (2026-12-07).** `designer/server.py` serves `GET /api/version`,
`/api/spec` (font, colours, mosaic layout and page format, built from Python so the JS holds no
protocol numbers), `/api/status`, `GET /api/pages`, `GET|PUT /api/pages/{name}`,
`POST /api/validate|compile|export.vdt`, `POST /api/emulator/send` with
`GET /api/emulator/stream` (server-sent events: the server emulates the bytes at 120 bytes/s
and streams the screen), and `POST /api/minitel/send|hangup`. The front end is
`static/index.html`, `style.css` and these modules: `js/renderer.js` (shared by the editor and
the Virtual Minitel), `js/model.js` (the page and its editing rules), `js/blink.js` (one clock
for blinking), `js/paste.js` (converting and laying out pasted text), `js/lines.js` (the
brushes' Shift lines) and `js/editor.js` (the UI). `tests/test_designer_js.py` runs renderer and
model under node and compares them with Python, and unit-tests paste and lines there too.
Round 3 (2026-12-14) added `GET /api/minitel/devices` (the outputs, `?all=1` for every host API,
`?rescan=1` to look again) and `PUT /api/minitel/device` (save the choice), backed by
`settings.py` (a per-user `settings.json` outside the app folder, DECISIONS.md 2026-12-14);
`js/shortcuts.js` (the Alt/⌥+letter tool shortcuts) and `js/trace.js` (the tracing image's
file types and Fit/Fill geometry). The tracing image is never sent to the server.
The plan below is the full designer; what the MVP leaves out is listed in §9.

- `mts designer [--pages DIR]` starts aiohttp on `http://127.0.0.1:8370` and opens the browser.
- API:
  - `GET/PUT /api/pages/{name}`;
  - `POST /api/compile` → `{bytes_b64, size, seconds, warnings}`;
  - `POST /api/preview` → the emulated screen;
  - `POST /api/import-vdt`;
  - `GET /api/export/{name}.vdt|.wav|.png`;
  - `POST /api/send` (play through the audio interface);
  - `GET /api/font`.
- Front-end (`static/`):
  - `index.html`;
  - `js/renderer.js` (shared with the virtual Minitel);
  - `js/model.js`;
  - `js/tools/*.js`;
  - `js/history.js` (undo/redo);
  - `js/palette.js`;
  - `css/app.css`.
- Tools:
  - select/move (rectangle selection with copy, cut, paste);
  - **text** (typing places G0 cells with the current attributes and supports accents);
  - **mosaic brush** on the 80 × 72 grid (left draws, right erases);
  - line and rectangle (outline or filled) in mosaic pixels;
  - flood fill;
  - eraser;
  - eyedropper;
  - **region tool** (drag to define an input or output field; name, length, type);
  - attribute painter.
- View:
  - **greyscale toggle** (on by default for Minitel 1);
  - grid overlay;
  - zoom;
  - warnings panel (from the validator, click to jump);
  - size/time meter;
  - live "Send to Minitel" button.

## 5. File formats

### `.mtp.json`: page source (diff-friendly layers)
```json
{
  "format": "minitel-page", "version": 1,
  "name": "home",
  "layers": {
    "text":  ["40 chars per row × 24 rows (rows 1–24)"],
    "mode":  ["t = G0 text, m = G1 mosaic, _ = covered by a neighbouring double-size char"],
    "fg":    ["digits 0–7"],
    "bg":    ["digits 0–7"],
    "flags": ["one char per cell: chr(0x30 + bitmask); blink 1, inverse 2, underline/separated 4, conceal 8, size: 16 = dbl-height, 32 = dbl-width (both = dbl-size)"]
  },
  "regions": [
    {"name": "name", "kind": "input", "row": 20, "col": 12, "length": 16, "default": ""},
    {"name": "date", "kind": "output", "row": 2, "col": 30, "length": 10, "align": "right"}
  ],
  "page": {"cursor": false, "clear": true},
  "meta": {"created": "...", "notes": ""}
}
```
- In `text`, mosaic cells hold their G1 byte as a character (0x20–0x3F / 0x60–0x7F), and accented G0 cells hold the real Unicode character.
- Each layer is a list of 24 strings, so git diffs show exactly which rows changed.

### Other formats
- `.vdt`: the raw Videotex bytes. This is the interchange and compiled format.
- `.wav`: mono, 48 kHz by default, 16-bit, **including the answer preamble**. Playable to the Minitel from any media player.
- `minitel.toml`: local config for the audio device, sample rate, levels, preamble timings and service path. Not committed; `minitel.example.toml` is.

## 6. CLI (`mts`)

| Command | Purpose |
|---|---|
| `mts devices` | List audio devices and host APIs |
| `mts wav PAGE -o out.wav` | Page (`.mtp.json` or `.vdt`) → WAV with preamble |
| `mts send PAGE [--hold] [--device D]` | Send it live through the sound card (send-only; `--hold` keeps the carrier until Ctrl+C; the device as the editor chooses it, see DECISIONS.md 2026-12-14) |
| `mts decode in.wav [--baud 1200\|75]` | Demodulate a recording, dump the bytes and parsed events |
| `mts analyse in.wav` | Spectrogram summary: tones, durations, levels (for preamble measurement) |
| `mts term` | Interactive raw terminal: answer, then PC keystrokes go to the Minitel and Minitel keys are printed |
| `mts probe` | Answer, send the capability test pages, ask ENQROM, log the results |
| `mts render PAGE -o shot.png` | Screenshot through the emulator |
| `mts compile PAGE -o page.vdt` | Compile only, with size and warnings |
| `mts import-vdt in.vdt -o page.mtp.json` | Convert a `.vdt` (for example from miedit) into an editable page |
| `mts serve services/x.py [--transport audio\|ws\|tcp]` | Run a service |
| `mts designer` | Open the designer |
| `mts virtual` | Open the virtual Minitel in the browser (WS transport) |

## 7. Key flows

**Design → Minitel:** edit in the browser → `PUT` the page → the validator warns live → "Send"
runs compile → modulate → play (or `mts send`, or `mts wav` and play in any player). The carrier
starts first and the user presses Connexion/Fin while it plays (PROTOCOL.md §4 [V]).

**Live session:**
1. `AudioTransport` loops the answer preamble.
2. The user presses Connexion/Fin.
3. A 390 Hz carrier is detected → `Session` created → `service.start` handler.
4. Each handler calls `show` / `input`; keystrokes are parsed into events.
5. Carrier lost → session cancelled → back to ringing.

**Input region:**
1. Position the cursor at the region start and turn the cursor on.
2. Each `Char` → append, echo, advance.
3. Correction → `BS`, space, `BS`.
4. Envoi → return the fields.
5. Show nothing past the length; beep instead.

## 8. Testing strategy

- **Unit tests** for codes, builder, keyboard parser (including split sequences) and UART framing.
- **Round-trip property test:** random valid pages → `emulate(compile(p)) == p`.
- **Golden files:** hand-checked `.vdt` bytes for a few small pages.
- **Modem loopback:** bytes → modulate → (noise, gain error, ±1 % frequency offset, our own 1200-baud TX mixed in at +20 dB on the 75-baud channel) → demodulate → identical bytes. Measure the error rate against SNR.
- **Fixtures:** the hxc test WAVs, which must decode to sensible Videotex, plus Tim's own recordings of the Minitel's 75-baud keystrokes. These live in `tests/fixtures/` and are git-ignored if licensing is unclear; tests skip when they are missing.
- **Screenshots:** `render_png` output reviewed by Claude Code and committed for key pages.
- **CI:** GitHub Actions, Python 3.14: `windows-latest` on every push; `macos-latest` on a manual run (`gh workflow run ci.yml -f macos=true`). See DECISIONS.md. No audio hardware in CI: `sounddevice` is imported lazily, and audio tests carry `@pytest.mark.hardware`.
- **Manual hardware checklist** in `docs/HARDWARE.md`, updated after each hardware milestone.

## 9. Phases

| # | Phase | Delivers | Hardware checkpoint |
|---|---|---|---|
| 0 | Bootstrap | Package skeleton, CLI stub, CI, docs in place | none |
| 1 | Videotex core + emulator | codes, builder, parser, interpreter, text/PNG render, font | none |
| 2 | Modem + WAV | Modulator, demodulator, preamble, `wav`/`send`/`decode`/`analyse` | **A: own WAV shows a page on the Minitel** |
| 3 | Live audio link | `AudioTransport`, `term`, `probe`, test pages | **B: two-way typing; capability results recorded** |
| 4 | Page model + compiler | `.mtp.json`, compiler, validator, `.vdt` import, round-trip tests | **C: compiled pages look right** |
| 5 | Server framework | Session/Service/fields, runner, loopback, WS, virtual Minitel, example services | **D: example service usable on the Minitel** |
| 6 | Designer foundation | Web app, renderer, text tool, palettes, save/load, preview, send | **E: page drawn in the designer appears on the Minitel** |
| 7 | Designer tools | Mosaic brush, shapes, fill, selection, regions, undo, warnings | |
| 8 | Polish (optional) | Image → mosaic import, Windows launcher, packaging | |

Phases 1 and 2 are independent and can run in either order. Phase 2 reaches real hardware
fastest, but it needs Phase 1's builder to make test pages, so the plan runs them in order.

### Roadmap from 2026-12-07: the MVP editor first

Phases 0 and 1 are done. The table above is kept for reference; the order is now:

1. **MVP (branch `mvp-editor`):** a send-only path that a non-developer can use on a Mac.
   - page model, `.mtp.json` and a simple, correct compiler (correctness over size);
   - send-only modem: modulator, preamble and an audio-output `Sender` that holds the carrier;
   - the editor: text, mosaic brush, eraser and eyedropper tools, undo, save/load, "Send to
     emulator" (a Virtual Minitel paced at 1200 baud) and "Send to Minitel";
   - a one-command Mac install with auto-update (`install/mac/install.sh`, `docs/MAC-SETUP.md`).
   Hardware checkpoint: **pages drawn in the editor appear on the Minitel** (photos from the Mac).
2. **Deferred** until after the MVP, in roughly this order:
   - the receive modem (75-baud demodulator) and the live two-way link (`mts term`, `mts probe`);
   - the server and service scripting (Phase 5);
   - the regions / input-field UI;
   - the shape, fill and selection tools;
   - compiler size optimisation (attribute diffing, cheaper US jumps).

## 10. Risks and open questions

| Risk | Mitigation |
|---|---|
| Answer-tone timings are unknown | Measure them from the hxc WAVs (`mts analyse`) and make them configurable |
| The early Minitel 1 lacks some features | Phase 3 probe pages and `HARDWARE.md`; a feature-flag profile `m1` vs `m1b` |
| Our own TX bleeds into RX | Band-limit before demodulating; test with TX mixed in; tune levels |
| Windows audio processing (enhancements, AGC, ducking) | Document the settings in `HARDWARE.md`; prefer WASAPI exclusive mode if needed |
| macOS microphone permission silently gives an all-zero input | Detect a digitally silent input and print how to grant Microphone access to the terminal app |
| USB mic input: mono, high gain, often with 2–5 V "plug-in power" bias | Capacitor or transformer coupling plus attenuation in the interface circuit; see `HARDWARE.md` |
| Audio clock drift between interface and Minitel | The demodulator resynchronises on every start bit; fine at these rates |
| The designer UI grows large | Plain ES modules per tool; keep logic in Python where possible |

## 11. Known issues

Behaviour we know is imperfect and have chosen to leave for now. Each one is visible to the
user (a warning, a note) rather than silently wrong.

- **Column-40 cell after a clipped double-size delimiter** (compiler; found 2026-12-09 with
  `tests/pagegen.py`'s random page, seed 1643 when the alphabet includes ↑; also on `main`).
  - The setup: a text cell in column 40 takes its zone (its background, conceal or lining)
    from a double-size space further left on the row, and later cells have overwritten part of
    that space's big character. The compiler then needs the zone again, for example after a US.
  - Why it fails: the zone can only come back at a delimiter (PROTOCOL.md §10).
    - Rewriting the clipped double-size space would cover its neighbours again, and the
      compiler does not rewrite the cells it would destroy.
    - Column 40 leaves no room to write a fresh space just before the cell.
  - What happens now: `compile_page` warns for that cell ("a background, conceal or underline
    change in text needs a space…"). The editor marks it with a red corner, and the Minitel
    shows it with the default background.
  - A fix would rewrite the clipped run after the delimiter. It is rare enough to wait.
