# Minitel Studio

Minitel Studio is a page designer and programmable server for a real **Minitel 1** (Telic
Alcatel, ABCD keyboard). The computer talks to the Minitel through a USB sound card wired to its
phone jack, using a software V.23 modem: 1200 baud to the Minitel, 75 baud back. You draw pages
in a browser-based designer, and short Python scripts ("services") decide which page to show
next based on what the user types. A built-in emulator and a "virtual Minitel" in the browser let
you develop without the hardware. It runs on Windows 11 and macOS.

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): components, file formats and the build phases
- [docs/PROTOCOL.md](docs/PROTOCOL.md): the Minitel facts we build against, with confidence tags
- [docs/HARDWARE.md](docs/HARDWARE.md): setup checklists and what has been verified on the device
- [docs/DECISIONS.md](docs/DECISIONS.md): why things are the way they are

**Status: Phase 1 (Videotex and emulator).** `mts devices`, `mts config`, `mts render` and
`mts demo` work. The other commands are registered but print "not implemented yet (phase N)"
until their phase lands.

## Windows 11 setup

1. **Install Python 3.14 or newer**, either from [python.org](https://www.python.org/downloads/)
   or with winget:
   ```powershell
   winget install Python.Python.3.14
   ```
   Both install the `py` launcher. `py -0` lists the versions you have.
2. **Create a virtual environment** in the repository folder:
   ```powershell
   py -3.14 -m venv .venv
   ```
3. **Activate it** (do this in every new PowerShell window):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
   If PowerShell says *running scripts is disabled on this system*, allow locally created
   scripts once for your user account, then activate again:
   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   ```
4. **Install Minitel Studio** and its dependencies (numpy, sounddevice, aiohttp, plus pytest):
   ```powershell
   pip install -e ".[dev]"
   ```
   The sounddevice wheel includes PortAudio, so there is nothing else to install.
5. **Check it works:**
   ```powershell
   mts --help
   mts devices
   ```

Before testing with the Minitel, go through the *Windows audio setup* checklist in
[docs/HARDWARE.md](docs/HARDWARE.md): turn off audio enhancements, set 48 kHz, and set the
Communications tab to "Do nothing".

## macOS setup

These steps are for developing on a Mac. For people who only use the app, a double-click
launcher that needs no terminal is planned (Phase 8).

1. **Install Python 3.14 or newer** from [python.org](https://www.python.org/downloads/) (the
   installer works on Intel and Apple Silicon) or with Homebrew:
   ```bash
   brew install python@3.14
   ```
   Don't use the system `python3` that comes with macOS: it is too old.
2. **Create and activate a virtual environment** in the repository folder:
   ```bash
   python3.14 -m venv .venv
   source .venv/bin/activate
   ```
   (Activate again in every new Terminal window.)
3. **Install Minitel Studio:**
   ```bash
   pip install -e ".[dev]"
   ```
4. **Allow microphone access** for the app you run `mts` from (Terminal, iTerm or VS Code):
   System Settings → Privacy & Security → Microphone. Without it, macOS silently gives the
   program an all-zero input. macOS asks the first time a program opens the input, so the app
   may only appear in that list after the first live audio session (Phase 3). Restart the
   terminal after allowing it.
5. **Set the USB sound card to 48 kHz:** open Audio MIDI Setup (Applications → Utilities),
   select the USB card, and set the Format to 48,000 Hz for both input and output.
6. **Check it works:**
   ```bash
   mts --help
   mts devices
   ```

The full checklist is under *macOS audio setup* in [docs/HARDWARE.md](docs/HARDWARE.md).

## Configure your audio interface

Settings live in `minitel.toml` in the repository folder. It is git-ignored, so each machine
keeps its own.

1. Plug in the USB sound card and list the devices:
   ```
   mts devices
   ```
   Find the card's entries. A card with separate mic and headphone jacks often appears as
   **two devices**: an input, such as `Microphone (USB Audio Device)`, and an output, such as
   `Speakers (USB Audio Device)`. On Windows, each one is listed again under every host API
   (WASAPI, MME, DirectSound, WDM-KS). On macOS it usually appears once, under Core Audio.
2. Copy the example config:
   ```powershell
   Copy-Item minitel.example.toml minitel.toml    # Windows (PowerShell)
   ```
   ```bash
   cp minitel.example.toml minitel.toml           # macOS (Terminal)
   ```
3. Edit `minitel.toml` and set the devices, by index or by part of the name:
   ```toml
   [audio]
   device_in = "USB Audio Device"
   device_out = "USB Audio Device"
   mode = "split"
   host_api = "WASAPI"     # Windows only, if the name matches under several host APIs
   ```
   Names are matched case-insensitively. Indexes work too, but they can change when devices are
   plugged in or removed. Leave `mode = "split"` unless you have a reason not to: it works
   whether the card shows up as one device or two.
4. Check what will be used:
   ```
   mts config
   ```
   This prints every setting, which file it came from, and which values are still defaults.
   Use `mts --config other.toml config` to try a different file.

The audio output settings are used by `mts send` and the designer's "Send to Minitel".

## Edit pages and send them

`mts designer` opens the page editor in your browser (Safari, Chrome or Edge). Draw with the
mosaic brush, type text, then use **Send to emulator** (the Virtual Minitel, at the real speed)
or **Send to Minitel** (through the sound card: click OK, then press Connexion/Fin while the
carrier plays). Pages are saved
in `Documents/Minitel Studio/pages`. Screenshots: [docs/screenshots/](docs/screenshots/).

Windows (PowerShell):
```powershell
mts designer                                   # opens http://127.0.0.1:8370/
mts send pages\welcome.mtp.json                # send a page from the command line
mts wav pages\welcome.mtp.json -o out\welcome.wav   # or make a WAV to play in any player
```
macOS: the friend's Mac uses a one-command install and a desktop launcher; see
[docs/MAC-SETUP.md](docs/MAC-SETUP.md). From a terminal, the commands are the same with `/`.

`mts send` and the editor play to the sound card wired to the Minitel, without changing the
computer's default output. Any card works. In the editor, click **Audio** in the status bar to
choose it from a list; the choice is saved per user (outside the app folder) and `mts send` uses
it too. In order: `mts send --device` or `device_out` in `minitel.toml`; the device chosen in the
editor; a "USB PnP Sound Device" if one is plugged in. Otherwise the editor opens the list and
`mts send` prints it: they never fall back to the computer's speakers. `mts devices` shows which
device that is, and where the choice is saved.

## Try the emulator

`mts demo` draws a showcase page (text, the 8 grey levels, all mosaics, accents, sizes and
attributes) as the Minitel 1 would show it. `mts render` does the same for any `.vdt` file (a raw
Videotex byte stream).

Windows (PowerShell):
```powershell
mts demo -o out\demo.png ; Invoke-Item out\demo.png
mts render tests\data\delimiters.vdt -o out\delimiters.png ; Invoke-Item out\delimiters.png
mts render tests\data\mosaics.vdt --text       # print it as text instead
```
macOS (Terminal):
```bash
mts demo -o out/demo.png && open out/demo.png
mts render tests/data/delimiters.vdt -o out/delimiters.png && open out/delimiters.png
mts render tests/data/mosaics.vdt --text
```
Add `--colour` for colours instead of the Minitel 1's greys, `--row0` to include the status row,
and `--scale N` for the image size. Ready-made images are in [docs/screenshots/](docs/screenshots/).

## Running the tests

```
pytest -q               # everything that runs without hardware (this is what CI runs)
pytest -m hardware      # tests that need the real audio interface
```

CI runs the tests on Windows (Python 3.14) for every push. macOS is tested on request with a
manual run: `gh workflow run ci.yml --ref <branch> -f macos=true`.

## Licence

MIT: see [LICENSE](LICENSE). pynitel (AGPL-3.0) and miedit are used as behavioural references
only; no code or assets are copied from them.
