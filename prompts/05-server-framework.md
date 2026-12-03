# Phase 5: Programmable server, virtual Minitel, example services

---

Read `CLAUDE.md`, `docs/ARCHITECTURE.md` §4.5–§4.6 and §7, and `docs/PROTOCOL.md` §5 and §13. Plan mode
first: show me the public API for service authors (as an example service) and the session
lifecycle, and explain the choices.

## Deliverables

### `server/service.py`
`Service(name, start="home")` with the `@svc.page("name")` decorator. Handlers are
`async def handler(s: Session) -> str | None` and return the next page name; `None` means hang up.
Optional `@svc.on_connect` and `@svc.on_disconnect` hooks.

### `server/session.py`: `Session`
Implements ARCHITECTURE.md §4.6:
- `show(page_or_path, **outputs)`, using a compile cache;
- `input(regions=None, timeout=None) -> InputResult(key, fields)`;
- `wait_key(*keys)`, `text(row, col, s, **attrs)`, `clear()`, `beep()`, `cursor(on)`, `flash(msg)` (row 0, auto-clears);
- `state`, `now(fmt)`, `hangup()`, `write(raw)`.
The session tracks **what is on screen** with its own emulator instance, so later we can send diffs.

### `server/fields.py`
Server-side field editing exactly as ARCHITECTURE.md §7 describes:
- echo;
- Correction (`BS` + space + `BS`), Annulation (clear and return to the field start);
- Suite/Retour between fields, Envoi submits;
- Sommaire/Guide/Répétition return to the handler with that key;
- length limit with a beep;
- accented input via SS2.
Input attributes come from the region's cells. A typing timeout is optional.

### `server/runner.py`
`run_service(path, transport)`:
- loads a service file with importlib;
- handles one session at a time;
- **hot-reloads** when the file or a page changes (between sessions, or on Sommaire);
- if a handler raises, shows an error page on the Minitel ("ERREUR – voir console"), prints the traceback and returns to `start`;
- structured logging of events and timings.

### Transports
- `transport/websocket.py`, the virtual Minitel:
  - aiohttp serves `/virtual` (a page with a canvas) and `/ws`;
  - the server keeps an `Interpreter` per connection and sends JSON screen diffs `{cells:[[r,c,cell]...], cursor}`;
  - the browser sends keys as Minitel bytes. Map PC keys like this: Enter = Envoi, Backspace = Correction, Esc = Annulation, F1 = Sommaire, F2 = Guide, PageDown = Suite, PageUp = Retour, F3 = Répétition; show a legend.
  - There is also a `?raw=1` mode that streams raw Videotex bytes for third-party emulators.
- Shared JS renderer `designer/static/js/renderer.js`:
  - draws a `Screen` JSON on a canvas using `/api/font`;
  - the same visual rules as `render_png`: greyscale toggle, blink animation, separated mosaics, double sizes.
  - **This file will be reused by the designer**, so give it a clean API: `new Renderer(canvas, font).draw(screen, {grey, scale, showGrid})`.

### CLI
`mts serve services/hello.py --transport audio|ws|loopback`, and `mts virtual` (shorthand for ws plus opening the browser).

### Example services in `services/`
1. `hello.py`: the ARCHITECTURE.md example (name input → greeting).
2. `guestbook.py`: browse messages with Suite/Retour; write a message with a multi-field form; stored in a JSON file.
3. `clock.py`: an output region updated every second until a key is pressed (shows dynamic updates and timing at 1200 baud).

## Tests
- Run the services end-to-end over `LoopbackTransport` with scripted keystrokes, asserting screen contents through the emulator.
- Field editing edge cases: full field, Correction at the field start, accents, switching fields.
- Reload behaviour.
- The WebSocket transport, using aiohttp's test client.

## Acceptance
`mts virtual services/hello.py` works in the browser. Hardware milestone D: `mts serve services/guestbook.py --transport audio`
is usable on the real Minitel. Branch `phase-5-server`. In the PR, include a short "How to write a service" section,
and also add it as `docs/SERVICES.md`.
