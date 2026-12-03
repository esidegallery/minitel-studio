# Decisions log

Newest at the bottom. Format: date, decision, options considered, reasoning.

## 2026-12-03: Stack: Python core + plain-JS browser UI
- **Options:** all-Python with tkinter; Python + browser UI; Electron/Svelte; everything in the browser (Web Audio).
- **Decision:** Python 3.12+ for the modem, protocol, compiler and server; plain ES-module HTML/JS for the designer, served by aiohttp.
- **Why:** The data rates are tiny, so Python and numpy are plenty fast. sounddevice gives reliable full-duplex audio on Windows with no extra installs. Python is the best fit for scriptable services. A browser canvas is the best tool for a pixel/character editor, and with no build step setup stays at "install Python, pip install". Keeping all encoding in Python avoids two implementations drifting apart.

## 2026-12-03: Monorepo
- **Decision:** a single repo, `minitel-studio`.
- **Why:** the designer, server and CLI share the core (page model, compiler, emulator, modem). It can be split later.

## 2026-12-03: Page source format `.mtp.json` with row-string layers
- **Why:** `.vdt` is a command stream. It is lossy for editing and cannot carry input/output regions. Row-string layers keep git diffs readable. `.vdt` stays the compiled and interchange format.

## 2026-12-03: Cross-platform: Windows 11 and macOS
- **Why:** a collaborator uses a MacBook. sounddevice's pip wheels bundle PortAudio for both Windows and macOS, and Core Audio works for USB class-compliant cards with no drivers. numpy and aiohttp have wheels for both. The only OS-specific code expected is console key input (`msvcrt` vs `termios`) and launcher scripts.

## 2026-12-03: Audio transport supports separate input and output devices ("split" mode)
- **Options:** one duplex stream (needs input and output on one device, or a macOS Aggregate Device), or two independent streams.
- **Decision:** support both, with split as the default.
- **Why:** USB cards with separate jacks often appear as two devices. Cross-device duplex streams vary by OS and host API. The modem directions are independent, and the receiver resyncs per character, so there is nothing to lose.

## 2026-12-03: Emulator Screen and designer Page share one Cell type
- **Why:** preview equals `emulate(compile(page))`, which gives one round-trip test that guards the compiler, and lets one JavaScript renderer serve both the designer and the virtual Minitel.
