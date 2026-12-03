# Phase 0: Bootstrap the repository

Paste into Claude Code from the root of the empty `minitel-studio` repo. `CLAUDE.md`, `docs/` and `prompts/`
from the kickoff pack should already be committed there.

---

We're starting **Minitel Studio**, a page designer and programmable server for a real Minitel 1 that
talks to the PC through a USB audio interface using a software V.23 modem.

First read `CLAUDE.md`, `docs/ARCHITECTURE.md` and `docs/PROTOCOL.md` in full. They are the spec.
In this phase, only scaffold the project. Do **not** implement protocol, modem or UI logic yet.

## Tasks
1. Create `pyproject.toml`:
   - build backend: hatchling or setuptools (your choice; log it in DECISIONS.md);
   - src layout, package `minitel_studio`;
   - `requires-python = ">=3.12"`;
   - runtime deps `numpy`, `sounddevice`, `aiohttp`;
   - extra `dev = ["pytest"]`;
   - console script `mts = "minitel_studio.cli:main"`.
2. Create the package skeleton from ARCHITECTURE.md §4. Each subpackage gets an `__init__.py` and a module
   docstring describing its responsibility. Add an `assets/` folder for package data.
3. `cli.py`: an `argparse` CLI with all subcommands from ARCHITECTURE.md §6 registered as stubs that
   print "not implemented yet (phase N)". Make `python -m minitel_studio` work too.
4. Implement `mts devices` for real: lazy-import `sounddevice` and list devices with index, name, host
   API, max in/out channels and default sample rate. Mark the default devices. If sounddevice or
   PortAudio is unavailable, print a friendly message. Note that a USB card with separate jacks may
   appear as separate input and output devices.
5. Create a `config.py` that loads `minitel.toml` (stdlib `tomllib`) with defaults matching the dataclass:
   - audio: `device_in`, `device_out` (name substring or index), mode `split|duplex` (default split),
     sample rate 48000, output level dBFS, input gain;
   - modem preamble: 2100 Hz duration, silence duration, 1300 Hz duration, repeat;
   - paths.
   Commit `minitel.example.toml` and git-ignore `minitel.toml`.
6. Set up pytest. Add a `hardware` marker that is skipped by default and enabled with `-m hardware`.
   Add a trivial test per subpackage (import works).
7. Add GitHub Actions CI: matrix `windows-latest` + `macos-latest` + `ubuntu-latest`, Python 3.12 and 3.13.
   Install with `pip install -e .[dev]` and run `pytest -q`. sounddevice must not be needed at import time
   (on Ubuntu PortAudio may be missing; that is fine because imports are lazy).
8. Add `.gitignore`: Python, venv, `minitel.toml`, `tests/fixtures/private/`, `*.wav` under `out/`.
9. Write `README.md`: a short description, then **Windows 11 setup** step by step: install Python 3.12+
   (python.org or `winget install Python.Python.3.13`), create a venv, activate it in PowerShell
   (including the execution-policy note), `pip install -e ".[dev]"`, `mts devices`. Then a matching
   **macOS** section: Python 3.12+ from python.org or Homebrew (not the system `python3`), venv, the
   Microphone permission for the terminal app, and setting 48 kHz in Audio MIDI Setup. Link to the docs.
10. Ask me which licence I want (suggest MIT) before adding `LICENSE`.

## Acceptance
- `pip install -e ".[dev]"`, `pytest -q` and `mts --help` all work on Windows and macOS.
- CI is green on all three OSes.
- DECISIONS.md has entries for anything you chose.

Work on branch `phase-0-bootstrap`, commit in small steps, push and open a PR. End with a summary
of what to run on my Windows machine to check it.
