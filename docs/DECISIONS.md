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

## 2026-12-03: Line endings: LF everywhere, `.vdt`/`.wav`/`.png` binary (`.gitattributes`)
- **Options:** leave it to each machine's `core.autocrlf`; force LF for text; mark Videotex files binary.
- **Decision:** `* text=auto eol=lf`, plus `binary` for `.vdt`, `.wav` and `.png`.
- **Why:** Tim's git has `core.autocrlf=true` and the Mac will not, so without a rule the same file can
  differ between the two machines and golden-file tests can fail on one of them. More importantly, a
  `.vdt` is raw Videotex: `0x0D` (CR) and `0x0A` (LF) are real cursor commands in it, and line-ending
  conversion would silently corrupt pages. Every editor in use handles LF.

## 2026-12-03: Build backend: hatchling
- **Options:** setuptools; hatchling.
- **Decision:** hatchling, with a src layout (`src/minitel_studio`).
- **Why:** with hatchling, one line (`packages = ["src/minitel_studio"]`) ships the whole package
  folder, including the non-Python files in `assets/` and `designer/static/`. Setuptools needs
  separate `package-data` / `MANIFEST.in` rules for those, and forgetting one gives a wheel that
  works in development but is missing the font or the UI once installed. Hatchling is a small,
  well-maintained, standards-based (PEP 517/621) backend, and it is only needed at build time,
  so it adds no runtime dependency. The src layout means tests run against the installed
  package, not against whatever happens to be in the current folder.

## 2026-12-03: Config file: lookup, strictness and defaults
- **Lookup:** `mts --config PATH`, otherwise `minitel.toml` in the current folder, otherwise built-in
  defaults. **Options considered:** also searching parent folders or a per-user config folder.
  **Why not:** one predictable place is easier to reason about, and `--config` covers everything else.
  `mts config` prints the effective values, marking each as "from file" or "default".
- **Strict keys:** an unknown section or key is an error, not a warning. A misspelt `devce_in` would
  otherwise silently fall back to the default device, which is a confusing failure on real hardware.
- **Relative paths** in `[paths]` resolve against the config file's folder, so `mts` behaves the same
  whichever folder it is started from.
- **Sections:** `[audio]`, `[modem]` (answer sequence and carrier-loss timings) and `[paths]`. Tone
  frequencies and baud rates are protocol facts, so they belong in `videotex/codes.py`-style
  constants, not in user config.
- **Defaults:** `mode = "split"` (see the split-mode entry above); `sample_rate = 48000`;
  `blocksize = 480` (10 ms at 48 kHz, the block size ARCHITECTURE.md §2 assumes);
  `output_level_dbfs = -12` (HARDWARE.md says to start low and raise it, so the default leaves
  headroom); `input_gain_db = 0`. Modem timings: 2100 Hz for 3.0 s, 75 ms silence, 1.0 s of 1300 Hz
  lead-in before data, repeat the answer sequence every 10 s while ringing, 0.3 s carrier-loss
  timeout. All modem timings are provisional (PROTOCOL.md §4 [D]) until Phase 2 measures them.
- **Device names (rule for Phase 3 to implement):** `device_in`/`device_out` may be an index or a
  case-insensitive name substring. A name is matched only among devices that have inputs (for
  `device_in`) or outputs (for `device_out`), narrowed by `host_api` if set. If it still matches more
  than one device, that is an error listing the candidates, never a silent first pick. This lets
  `"USB Audio Device"` serve for both keys although Windows names the two halves of the card
  differently.
- **Guard against drift:** a test loads `minitel.example.toml` and checks it equals the defaults.

## 2026-12-03: CLI shape: stubs fail loudly; one lazy `sounddevice` loader
- **Stubs** print "not implemented yet (phase N)" to stderr and exit with status 1, so a script
  cannot mistake an unbuilt command for success. Each stub already declares the arguments from
  ARCHITECTURE.md §6, so `mts COMMAND --help` documents the plan; later phases may change them.
  `mts` with no command prints help and exits with status 2 (a usage error).
- **`mts render` is listed as Phase 1**, not 4: the Phase 1 prompt renders `.vdt` files, and Phase 4
  adds `.mtp.json` input.
- **`mts serve --transport`** accepts `audio|ws|tcp|loopback`: ARCHITECTURE.md §6 names `tcp`, the
  Phase 5 prompt names `loopback`, and both transports are planned.
- **Lazy audio:** `transport/devices.py` owns `load_sounddevice()`, the only place that imports
  `sounddevice`. It turns a missing package or missing PortAudio into a short message with the fix
  for that OS. Phase 3's `AudioTransport` should reuse it. A test imports every module in a fresh
  interpreter and fails if `sounddevice` got loaded.
- **`mts devices` output:** grouped by host API on every OS. On Windows, WASAPI and MME come first,
  since those are the ones we expect to use. System-wide defaults are marked on the device, and
  each host API's own defaults are listed under it. Names are cleaned of control characters: real
  Windows WDM-KS drivers put CR/LF in names (seen on Tim's PC). The notes explain the
  "one card, two devices" case and, on Windows, MME's 31-character name limit.
- **Console safety:** `main()` sets `errors="replace"` on stdout and stderr. Device names can hold
  characters that a redirected Windows console (cp1252) cannot encode, and a listing command
  should never crash on that.

## 2026-12-03: CI matrix and triggers
- **Matrix:** Windows, macOS and Ubuntu × Python 3.12 and 3.13, plus Windows × 3.14, because Tim's
  PC has 3.14 (and only 3.14) installed. A full 3.14 row would add two more jobs, one on a 10×-cost
  macOS runner, for little extra coverage.
- **Triggers:** pull requests, pushes to `main`, and manual runs. Not every branch push: the repo is
  private, where macOS minutes count 10× and Windows 2× against the free allowance, and a PR branch
  would otherwise run every job twice.
- **No PortAudio in CI:** Ubuntu runners don't have it, which is exactly what proves imports stay
  lazy. Windows and macOS runners do load sounddevice's bundled PortAudio, so `mts devices` gets a
  real (if device-less) run there through the test suite.

## 2026-12-03: Licence: MIT
- **Options:** MIT; Apache-2.0; GPL-3.0-or-later; AGPL-3.0-or-later.
- **Decision:** MIT (Tim's choice). Copyright is held by "Minitel Studio contributors", which covers
  Tim and the collaborator without listing names in the file.
- **Why:** it is the simplest licence and lets anyone reuse the code, as ARCHITECTURE.md suggested.
  The cost: AGPL code (pynitel) can never be copied in, since that would force the whole project
  under the AGPL. It stays a behavioural reference only, which CLAUDE.md already requires.

## 2026-12-03: CI on every push, full matrix (replaces "CI matrix and triggers")
- **Context:** the repo is now public, so Actions minutes are free and cost no longer limits CI.
- **Decision:** Windows, macOS and Ubuntu × Python 3.12, 3.13 and 3.14 (9 jobs), on pushes to any
  branch, on pull requests, and on manual runs. The job is simply named `test`, and GitHub appends
  the matrix values, e.g. `test (windows, 3.13)`, which keeps `gh pr checks` readable. A custom name
  built from `${{ matrix.* }}` was tried first. It showed up unexpanded on the skipped
  `pull_request` job, because a job-level `if` is evaluated before the matrix expands.
- **No double runs:** a PR from a branch in this repo already gets the push run's checks, so the
  `pull_request` trigger skips its jobs unless the PR comes from a fork. **Option rejected:** letting
  both run, which tests every commit twice and lists 18 checks on each PR.
- **Concurrency:** a newer push to the same branch still cancels the older run, so that results are
  quick, not to save money.

## 2026-12-03: Line endings and identity are pinned in repo-local git config
- **Decision:** `.git/config` sets `core.autocrlf=false`, `core.eol=lf`, `user.name` and `user.email`.
  The remote URL carries the personal login (`https://esidegallery@github.com/...`), so Git Credential
  Manager picks the personal account's sign-in for this repo. A committed `.editorconfig` makes editors
  write LF, UTF-8 and a final newline (4-space indent for Python; 2-space for JS, HTML, CSS, JSON,
  YAML and TOML). Markdown keeps trailing whitespace, since two trailing spaces are a line break.
- **Why repo-local:** this PC also has a work GitHub account and work repos, whose global settings
  (`core.autocrlf=true`, the work identity) must stay untouched. `.gitattributes` already normalises
  the repo; `autocrlf=false` stops git converting LF to CRLF in Tim's working tree, so files on
  disk match the repo byte for byte.
- **Not rewritten:** commits made before this change keep their old author identity, because
  rewriting published history is not worth it.

## 2026-12-03: Minimum Python raised to 3.14
- **Options:** keep supporting 3.12+ and test all three versions on every OS (9 CI jobs); support
  3.12+ but test only one version (CI would not test what we claim); require 3.14.
- **Decision:** `requires-python = ">=3.14"`. CI tests exactly 3.14, so every supported version is tested.
- **Why:** Tim's PC has 3.14, and the Mac can install it from python.org or Homebrew. With one version,
  CI can be one job per OS (see the CI entry below). The `from __future__ import annotations`
  lines are gone, since 3.14 evaluates annotations lazily by default (PEP 649).
- **Dependency floors** were raised to the first releases with Python 3.14 wheels: numpy 2.3.2 and
  aiohttp 3.13 (checked on PyPI). pytest is now 8.4, the first release that supports 3.14.
  sounddevice is pure Python and stays at 0.5.
- **Docs:** CLAUDE.md, README, ARCHITECTURE.md, HARDWARE.md and START-HERE.md now say 3.14
  (`py -3.14` on Windows, `python3.14` on macOS). Older DECISIONS entries stay as history.

## 2026-12-03: CI: one job per OS on Python 3.14, split by event, uv for installs (replaces the two CI entries above)
- **Jobs:** one per OS, Python 3.14 only (the only supported version).
  - Pushes to any branch, `main` included: Windows and Ubuntu.
  - Same-repo pull requests: macOS.
  - Fork PRs and manual runs: all three, since forks trigger no push run in this repo.

  Each PR commit is therefore tested exactly once per OS, and `gh pr checks` shows three rows. The OS
  list comes from one `fromJSON(...)` expression, so no skipped placeholder jobs appear.
- **Why macOS on the PR event:** macOS runners are the slow, scarce resource. Pushes to branches
  without a PR, and pushes to `main` after a merge, still get Windows and Ubuntu.
- **Docs-only changes skip CI** (`paths-ignore`: `docs/**`, `prompts/**`, `**/*.md`, `LICENSE`, on
  both triggers, shared through a YAML anchor). The catch: if the last push to a PR is docs-only,
  its push run (Windows, Ubuntu) is skipped. The PR run (macOS) still happens, because `pull_request`
  filters look at the whole PR diff. So the PR shows only the macOS check for its newest commit.
- `timeout-minutes: 10`; no pip self-upgrade; concurrency cancel kept.
- **uv instead of pip for installing, CI only** (`astral-sh/setup-uv`, pinned to the v10.4.2 commit
  because that repo publishes no moving major tag). Measured on real runs, in seconds, for setup
  (setup-python's pip-cache restore, or setup-uv) plus the Install step:

  | OS | pip + pip cache | uv + uv cache | uv, no cache |
  |---|---|---|---|
  | Ubuntu | 11, 10 | 4, 5, 6 | 2, 4 |
  | Windows | 32, 16 | 9, 16, 9 | 9, 11 |
  | macOS | 12, 11 | 4 | see the PR report |

  Whole-job times went from 16–17 s to 10–12 s on Ubuntu, and from 27–53 s to 25–28 s on Windows.
  The Windows Test step alone varies 1–13 s between identical runs, which is runner noise, so
  single runs are not reliable.
- **No download cache, a deviation from "keep the pip cache":** with uv, the cache never paid
  off. Restoring it from GitHub's cache was as slow as uv downloading the ~30 MB of wheels from
  PyPI (on Windows, restore alone took up to 9 s), and saving it adds a post-job step. Without a
  cache, the workflow is also simpler.
- **macOS queueing** is the largest and least predictable part of a run. The same tiny macOS job
  queued for 4–7 s on some runs and for 10 minutes on others today. Nothing in the workflow
  controls this.

## 2026-12-03: CI: Windows on every push, macOS by hand (replaces the CI entries above)
- **Decision:** every push to any branch (`main` included) runs one job, Windows with Python 3.14,
  installing with uv. There is no `pull_request` trigger and no Ubuntu job. macOS runs only on a manual
  `workflow_dispatch` with the boolean input `macos=true`, which tests Windows and macOS together.
  `paths-ignore` (docs-only), the concurrency cancel and `timeout-minutes: 10` stay.
  `actions/checkout` and `actions/setup-python` are upgraded to v7; the only breaking change in v7 is
  setup-python dropping its `pip-install` input, which we don't use.
- **Options considered:** a separate `macos.yml`, or an input on the main workflow. **Chose the
  input:** one file to maintain, and the steps cannot drift apart between the two OSes.
- **Why:** measured earlier today, macOS runners queued for about 10 minutes on most runs, which
  made each PR wait 10 minutes for a 12-second job. Windows is Tim's platform and covers the real
  development loop. macOS matters most when a version is handed to the Mac user, so it is checked
  deliberately at those points (CLAUDE.md, "Running a macOS check"). Ubuntu is not a target
  platform. The property it guarded, that nothing imports `sounddevice` at import time, is still
  enforced on Windows by a test that checks a fresh interpreter.
- **Trade-offs accepted:** macOS-only breakage is found at the next manual check, not on every push.
  PRs from forks get no CI run, since there is no `pull_request` trigger (fine while the only
  contributors push to this repo). A docs-only push gets no run, so a PR whose newest commit is
  docs-only shows the checks of its last code commit.

## 2026-12-03: The macOS user only runs the app; plan for a no-terminal launcher
- **Requirement:** the macOS user (M1) is not a developer. Everything M1 uses must eventually start
  from a double-click, with no terminal typing, compiler, Xcode or Homebrew.
- **Intended approach (Phase 8):** a `.command` launcher that installs uv if missing (a single
  binary, installed per user without admin rights), runs `uv python install 3.14` (a prebuilt,
  standalone Python), installs the project and its dependencies, then starts the app and opens the
  browser.
- **Options considered:** PyInstaller or py2app bundles (signing, notarisation and Apple Silicon/Intel
  builds to maintain); a python.org installer plus instructions (still needs a terminal); Homebrew
  (developer tooling). uv keeps "one Python, one install" and needs nothing preinstalled.
- **Constraints this puts on every phase:**
  - every dependency must ship binary wheels for macOS arm64 and x86_64. numpy, sounddevice (which
    bundles PortAudio) and aiohttp all do;
  - nothing may need `git`: on macOS, `git` triggers the Xcode command-line tools install. Updates
    will come as a download or through the launcher;
  - nothing M1 must set may be file-only in the long run. The audio device picker and levels should
    become settable in the app (the designer UI is the natural place);
  - the app opens its own browser tab.
- **Open for Phase 8:** a `.command` file downloaded from the internet is quarantined by
  Gatekeeper, so the first launch needs right-click → Open (or a signed/notarised wrapper). The
  launcher opens a Terminal window, though M1 does not type in it. macOS asks for microphone
  permission for Terminal on the first live session.

## 2026-12-03: Cell layout, and how double-size characters are stored
- **Decision:** `Cell` is a frozen, slotted dataclass (`ch`, `mode`, `fg`, `bg`, `blink`, `inverse`,
  `underline`, `conceal`, `size`). Mode is `t` (text), `m` (mosaic) or `_` (covered by a
  neighbouring double-size character). A big character's glyph lives in its bottom-left
  **anchor** cell. Each covered cell reuses `size` to say which way its anchor lies (double
  height: the row below; double width: the column to the left; double size: below-left).
- **Options considered:** a separate "owner" grid; storing the anchor's coordinates in each
  covered cell; storing only the anchor and working out coverage at render time.
- **Why:** a covered cell can find its anchor, and an anchor can check which of its cells are
  still its own, from the cells alone. That makes overwrites and clipping (next entry) simple and
  keeps `Cell` a small value with no references, which the designer can share (one Cell type).
  `underline` means lining in text and "separated" in mosaics, as the protocol does (§10).

## 2026-12-03: Writing over part of a double-size character
- **Decision:** writing over a covered cell makes it an ordinary cell, and the big glyph is drawn
  clipped to the cells it still covers. Writing over the anchor removes the whole glyph; its
  covered cells become spaces in its colours. PROTOCOL.md §16 note, tagged [D], with a HARDWARE.md
  probe line and `tests/data/double_size.vdt`.
- **Options considered:** removing the whole glyph on any overwrite; leaving stale covered cells.
- **Why:** it matches how a character-cell display generator behaves (each cell is drawn from its
  own memory; the anchor holds the code), and it is deterministic for the designer. Tim's Minitel
  will settle it.

## 2026-12-03: Serial attributes: pending and active zones
- **Decision:** the screen keeps per-character attributes, plus two sets of zone attributes
  (background, conceal, lining): *pending* (set by ESC) and *active* (copied from pending at a
  delimiter: a G0 space or any G1 character). A row change clears the active set but keeps the
  pending one, so the next delimiter on the new row applies it again. Delimiters never recolour
  cells already on screen. US, RS and FF reset everything.
- **Why:** this is the simplest model that fits STUM1B §10 and common emulators. The two [D]
  parts (pending survives a row change; no recolouring) are recorded in PROTOCOL.md §10 and each
  has a HARDWARE.md probe line and a labelled case in `tests/data/delimiters.vdt`.

## 2026-12-03: Unknown and malformed input never raises
- **Decision:** the interpreter consumes unknown ESC sequences, PRO1/2/3, CSI (`ESC [` … final
  byte) and stray SEP sequences, and records a warning (`mts render` prints them). A C0 control
  byte inside a sequence aborts it and is then executed. SS2 in G1 is ignored.
- **Why:** `.vdt` files from elsewhere (and line noise in Phase 2) must not crash the renderer, and
  the warnings show what was skipped. Executing the interrupting control is what a byte-driven
  terminal does.

## 2026-12-03: An original 8 × 10 font, generated from a readable source
- **Decision:** `tools/make_font.py` holds every glyph as a small hand-drawn picture (5 columns,
  rows 1–9 of a 10-row cell) and writes `assets/font_g0.json` (hex rows). Accented letters are
  composed at run time from a base letter and an accent overlay. On capitals, accents that sit
  above are made room for by dropping the letter's second row ("squeezing") rather than
  overlapping the letter. The JSON is LF-only and a test checks it matches the generator.
- **Options considered:** hand-editing JSON; deriving from an existing Minitel font (ruled out by
  the licensing rule in CLAUDE.md).
- **Why:** the drawings can be reviewed and changed in a text editor, the same JSON will feed the
  browser renderer, and composing accents keeps the font small. 1-row accents over full-height
  capitals were illegible in `tools/font_preview.py`, which led to the squeeze.

## 2026-12-03: Our own minimal PNG writer
- **Decision:** `emulator/png.py` writes 8-bit RGB PNGs with `zlib` and `struct` (and decodes them
  for tests).
- **Options considered:** Pillow.
- **Why:** about 40 lines, no new dependency (CLAUDE.md limits runtime dependencies), and nothing
  else in the project needs image processing.

## 2026-12-03: Test pages as raw bytes; screenshots committed and checked by pixels
- **Decision:** the `tests/data/*.vdt` pages are written by `tools/make_test_pages.py` from explicit
  bytes, not with the Builder, so they test the interpreter independently. `tools/make_screenshots.py`
  renders them (and the demo) to `docs/screenshots/`. `tests/test_pages.py` fails if either is out
  of date, comparing decoded pixels rather than PNG bytes because zlib output can differ by
  platform.
- **Why:** the screenshots are the visual record that a person (and the reviewer) can inspect, and
  they will be compared against the real Minitel in Phase 2. Checking them in a test means they
  cannot silently drift from the code.

## 2026-12-03: `mts render --text` always writes UTF-8
- **Decision:** text output reconfigures stdout to UTF-8.
- **Why:** on Windows, Python 3.14 encodes a redirected stdout in the ANSI code page, so
  `mts render page.vdt --text > out.txt` failed on the mosaic sextants. A subprocess test covers it.

## 2026-12-07: Roadmap: an MVP editor with send-only audio first
- **Decision:** before the receive modem, the live link and the server, build the smallest thing
  that puts pages drawn by hand onto the Minitel: page model and compiler, a send-only modem and
  audio sender, the browser editor, and a one-command Mac install. The deferred list is in
  ARCHITECTURE.md §9 ("Roadmap from 2026-12-07").
- **Why:** the one-way path is proven on the hardware (the hxc WAVs display on both machines), the
  Minitel is with a collaborator who can only send photos, and Tim can only test the emulator. A
  usable editor with "Send to Minitel" gives both of them something real to try now, while the
  two-way link needs more hardware iteration.
- **Trade-offs:** the compiler aims for correctness over size (pages are larger and slower to send
  than they need to be), and the editor has no regions, shapes or selection yet.

## 2026-12-07: The page model reuses the emulator's cells and placement rules
- **Decision:** `Page` is 24 × 40 of the emulator's own `Cell` (rows 1–24) plus name, regions,
  meta and two options (`cursor`, `clear`). Edits go through the same `place()` and `fit_size()`
  the interpreter uses, now in `emulator/cell.py`, so a double-size character behaves in the
  editor exactly as it does on the screen (clipping, removal, no double height on row 1, no
  double width in column 40). `regions` is stored but not validated yet.
- **Why:** with one set of rules, `emulate(compile(page)) == page` is an exact equality, and
  there is no second model of the screen to drift from the first.

## 2026-12-07: Compiler: a shadow interpreter, a dependency-ordered write, no size tricks yet
- **Decision:** `compile_page` feeds every byte it emits through a shadow `Interpreter` and sends
  an attribute only when that terminal's state differs from what the next cell needs. Cells are
  written in a topological order (a big character before any cell that overwrites part of it;
  a delimiter before the text that takes its zone), kept as close to reading order as possible,
  with a delimiter and its text written together. A text cell whose zone was lost on the way
  (after a US or a wrap) gets it back from a space written in its place, then BS. This is only
  done where the page has the right delimiter on the cell's left, so the result looks the same
  whether the Minitel applies zones when writing or when drawing (PROTOCOL.md §10 note [D]).
  Anything still different becomes a warning with row and column.
- **Options considered:** plain row-by-row order with a repair pass afterwards (fails on
  overlapping big characters); bottom-to-top order (fails on others); tracking terminal state by
  hand (a second model of the protocol).
- **Why:** the round-trip test over 2000 random pages (with overlapping and clipped big characters)
  passes only with the dependency order; the simpler orders each failed on hundreds of pages.
  Size is left for later (roadmap): every content run starts with a US, and only runs of 4 or
  more use REP.
- **Page validity:** a page is valid when every non-space text cell has the zone (background,
  conceal, underline) of the nearest delimiter on its left. The compiler warns about any cell
  that breaks this; `tests/pagegen.py` generates valid pages by the same rule.

## 2026-12-07: The preamble defaults are the measured hxc ones: 2.0 s of mark, no 2100 Hz tone
- **Decision:** `answer_tone_s = 0`, `answer_silence_s = 0`, `lead_in_s = 2.0`,
  `output_level_dbfs = -3`. STUM1B's 2100 Hz tone and silence stay available as settings.
- **Options considered:** the prompt's fallback (3.0 s of 2100 Hz, 75 ms of silence, 1.0 s of
  1300 Hz); the STUM1B sequence with measured lengths.
- **Why:** the prompt says to make the measured values the defaults, and the measurement found no
  2100 Hz tone and no silence at all in either hxc WAV: 2.000 s of 1300 Hz, then data
  (PROTOCOL.md §4 [M]). Those WAVs are what worked on the real Minitel on 2026-12-03, so copying
  them is the lowest-risk choice for the first hardware test. If the Minitel does not lock, the
  2100 Hz tone is the first thing to try (`answer_tone_s = 3.0` in `minitel.toml`).

## 2026-12-07: The modulator is a pull source; the audio callback only renders
- **Decision:** `Modulator` keeps a queue of per-sample frequencies. Sends append to it; the
  audio callback pulls a block at a time from one oscillator whose phase is never reset, and plays
  mark when the queue is empty. Bit lengths come from a fractional bit clock.
- **Options considered:** generating each send as a finished buffer and concatenating buffers
  (the phase at the join depends on how long the line idled in between, so it clicks, and the
  hardware session showed that a click at a join drops the Minitel to F); writing to a blocking
  stream from a thread (any stall leaves PortAudio to fill zeros).
- **Why:** carrier continuity is the one hard rule found on the hardware. With one oscillator
  advanced only by the callback, there is nowhere for a discontinuity to come from; the 60 s
  loopback test checks every sample step.

## 2026-12-07: Output device: the USB card by name, at its own sample rate, "high" latency
- **Decision:** the sender plays to `device_out` if set, else the first output whose name matches
  "USB PnP Sound Device" (also when MME cuts it to 31 characters), else the system default with a
  warning. (Superseded 2026-12-08: no fallback to the system default; see "Refuse to send without
  the USB card".) It always passes the device index to PortAudio, so the Mac's or PC's default output is
  never touched. The stream runs at the device's own default sample rate, in stereo with the same
  samples in both channels, with PortAudio's "high" latency.
- **Why:** the friend's Mac must work without editing a config file, and the card's name is known
  (HARDWARE.md). PortAudio lists MME first on Windows, and MME accepts any rate. The device's own
  rate means WASAPI and Core Audio need no resampling, and the fractional bit clock handles 44.1 kHz.
  A send-only modem has no use for low latency, and a large buffer makes an underflow (a gap in
  the carrier) much less likely. `wait_sent` allows for the output latency, so "sent" means heard.

## 2026-12-07: A test-only demodulator for the 1200-baud channel
- **Decision:** the 1200-baud demodulator used to check the modulator lives in `tests/demod.py`,
  not in the package.
- **Why:** the prompt asks for it there, and the MVP never receives at 1200 baud. The live receive
  modem (75 baud, with our own transmission mixed in) is deferred and will be designed for that
  harder signal. The hxc WAVs decode with it with zero parity errors, which is also how the 2.000 s
  lead-in was measured to the first start bit.

## 2026-12-07: The editor keeps the page in the browser, with JS ports checked against Python
- **Decision:** the browser holds the page being edited in `model.js`, a port of `Page.set_cell`,
  `place`, `fit_size` and `set_mosaic_pixel`, and draws it with `renderer.js`, a port of
  `render_rgb`. The server validates every page it saves, compiles or sends. Everything numeric
  (font bitmaps, colours, grey levels, mosaic bits, flag bits, geometry) comes from `/api/spec`,
  built from `videotex/codes.py`, so the JS has no protocol constants of its own.
- **Options considered:** a server round trip for every edit (simple, but every brush pixel
  waits on HTTP and undo gets awkward); a JS-only model with no checks (the two copies of the rules
  drift apart silently).
- **Why:** drawing must feel instant, and the rules really are small (about 100 lines). The risk
  of two copies is handled by `tests/test_designer_js.py`, which runs the JS under node: the
  renderer must draw exactly `render_rgb`'s pixels for the demo, the test pages and random pages,
  and 150 random edit sequences must give the same saved layers as Python. Node is only a test
  tool (the test skips without node 22+); the app needs no node, npm or build step.

## 2026-12-07: The Virtual Minitel is server-side emulation streamed by server-sent events
- **Decision:** "Send to emulator" posts the page; the server compiles it and feeds the bytes to
  the Python emulator at 120 bytes/s, and streams the screen (the `.mtp.json` layer format, rows
  0-24) to the browser at 10 frames a second over SSE (`EventSource`).
- **Options considered:** a WebSocket (two-way, which the MVP does not need); a JS emulator in the
  browser (a third copy of the Videotex interpreter).
- **Why:** one emulator, the one the tests trust, so the Virtual Minitel shows what the compiled
  bytes really do, at the speed the real Minitel will draw them. SSE is plain HTTP, reconnects by
  itself and works in Safari, Chrome and Edge.

## 2026-12-07: Editor rules for backgrounds, the brush and the eraser
- **Decision:** typing a character whose background differs from its zone recolours the space
  just before it, if there is one, so the band visibly starts one cell early as on the real
  Minitel. Otherwise the compiler's warning marks the cell (a red corner, and the list in the
  status bar). The mosaic brush paints in the current foreground and background; erasing keeps
  the cell's colours. Backspace leaves a space in the old background, so the rest of a coloured
  band keeps its colour. Erasing any part of a big character removes all of it.
- **Why:** these keep what you see in the editor equal to what the Minitel shows, without
  hiding the serial-attribute rule (PROTOCOL.md §10) that a designer has to learn anyway.

## 2026-12-07: Pages live in Documents; the version comes from .git or a VERSION file
- **Decision:** the default pages folder is `~/Documents/Minitel Studio/pages` on both systems
  (`--pages` or `[paths] pages` override it). The version shown is `<version>+<short SHA>`, read
  from `.git` directly, or from a `VERSION` file that the Mac launcher writes.
- **Why:** the Mac launcher replaces the app folder on every update, so pages must live outside
  it, somewhere the friend can find in Finder. `git` is never run: on a Mac without Apple's
  developer tools, running `git` opens an "install the tools?" dialog. macOS may ask once
  whether Terminal may use the Documents folder; MAC-SETUP.md says to click OK.

## 2026-12-07: Mac install: uv plus a GitHub zip, with a self-updating launcher
- **Decision:** one pasted command runs `install/mac/install.sh`, which installs uv for the user
  (no sudo, shell startup files untouched), writes `~/MinitelStudio/run.sh` and
  `~/Desktop/Minitel Studio.command`, and starts the app. On each start `run.sh` downloads the
  branch as a zip from GitHub, swaps it into `~/MinitelStudio/app` only once it is complete,
  writes `app/VERSION`, refreshes itself from the new copy, and runs
  `uv run --python 3.14 --project app mts designer`. Offline it uses the copy it has, with
  `uv run --offline`. The Python environment lives in `~/MinitelStudio/venv`
  (`UV_PROJECT_ENVIRONMENT`), outside `app/`, so updates do not reinstall packages.
- **Options considered:** `git clone`/`pull` (needs git, which on a Mac without developer tools
  means an Xcode install prompt); a packaged `.app` (signing and notarisation, far more work);
  Homebrew (needs admin rights and a long install).
- **Why:** the friend is not a developer and must not see a compiler, Homebrew or git. uv fetches
  a standalone Python 3.14 and binary wheels, and every dependency has macOS arm64 and x86_64
  wheels. The commit for VERSION comes from the zip's own comment (GitHub stores the commit
  there), with the GitHub API as the fallback, so it always names the code that was downloaded.
- **Testing a branch before it is merged:** `... | MTS_BRANCH=<branch> bash`. The launcher
  remembers the branch, and switches to main by itself once the branch is deleted.
- **Checked by CI:** the manual macOS run installs from the commit under test on a clean runner,
  waits for `/api/version` to report that commit, then starts again from the Desktop icon.

## 2026-12-08: A headless-browser test of the designer, over the DevTools protocol
- **Decision:** `tests/test_designer_browser.py` starts `mts designer`, opens it in headless Edge
  or Chrome and drives it with the Chrome DevTools protocol, through a small client in
  `tools/cdp.py` built on aiohttp's websocket client. It checks that the palette tiles have ink
  and that the Virtual Minitel opens beside the canvas and can be dragged. It skips when no
  browser is installed. `tools/designer_screenshots.py` uses the same client.
- **Options considered:** Playwright or Selenium (new dependencies and a browser download);
  node-only checks (they cannot see the start-up order of the real page).
- **Why:** the blank-palette bug was invisible to the node checks: every function was right, but
  the page painted the swatches before the palette tiles existed. Only the real page in a real
  browser shows that. aiohttp is already a dependency, and GitHub's Windows and macOS runners
  have Chrome or Edge installed.

## 2026-12-08: The Virtual Minitel opens beside the canvas
- **Decision:** the Virtual Minitel window opens to the right of the canvas, or below it, at the
  largest of 2×, 1.5× and 1× that fits without covering the canvas or the side panel. If nothing
  fits it floats in the bottom-right corner at 1×. Its title bar drags it, a menu sets the size,
  and once moved by hand it stays where it was put (kept on screen when the window shrinks).
- **Why:** it covered the page being edited. A docked side panel would take width from the
  canvas all the time; a floating window that picks a free spot does not.

## 2026-12-08: The carrier starts first; the lead-in is 6.0 s of mark (replaces the 3.0 s entry)
- **Decision:** from idle, Send to Minitel asks "1. Click OK. 2. Within 5 seconds, press
  Connexion/Fin on the Minitel." On OK the carrier starts at once, the editor counts down
  5, 4, 3, 2, 1 (Cancel hangs up), and the first byte follows after `lead_in_s` = **6.0 s** of
  1300 Hz mark. `lead_in_s` must be at least `CONNECT_WINDOW_S` = 5 s (checked when the config is
  loaded). `mts send` does the same in the terminal. Sends while connected are unchanged.
  Tone, silence and level stay as measured from the hxc WAVs.
- **Options considered:** the earlier flow (press Connexion/Fin, then OK, 3.0 s of mark), which
  Tim found cannot work; looping the answer sequence until the Minitel answers (needs the
  receiver, a later phase); a longer window.
- **Why:** Tim's Minitel drops back to F within about a second of Connexion/Fin unless our carrier
  is already playing (PROTOCOL.md §4 [V], HARDWARE.md 2026-12-08). So the carrier must come first.
  Five seconds is enough to reach the Minitel and press the key; the sixth second lets it settle
  on the carrier before data arrives, whenever in the window the key was pressed. The hxc WAVs'
  2.0 s worked because their users started playback first, exactly this order.

## 2026-12-08: The test demodulator also decodes 75 baud; Tim's keyboard recording is a fixture
- **Decision:** `tests/demod.py` takes a channel: `DOWN` (1200 baud, 1300/2100 Hz) or `UP`
  (75 baud, 390/450 Hz). For `UP` it band-passes 300–560 Hz, mixes at 420 Hz, low-passes at
  110 Hz and uses the same phase discriminator and UART. Its filters are 1/80 s long and all
  filtering is by FFT. `tests/fixtures/minitel_keys_session1_48k.wav` (Tim's own recording, so
  public) is committed, and a test decodes it exactly.
- **Why:** it pins down that the Minitel's keys can be decoded from a real line, with our
  1200-baud carrier 13 dB louder on it, before the live receiver is written. The short 1200-baud
  filters let that carrier through and the recording no longer decodes (checked), hence the long
  ones; the FFT keeps a 49 s recording to about 2 s. The live receiver (a later phase) stays in
  the package and will be designed for streaming, not borrowed from this.

## 2026-12-08: Blinking is drawn by one shared clock; only blinking cells are redrawn
- **Decision:** `renderer.js` draws either phase of a blink (`blinkHidden`: the glyph in the
  background colour, as a concealed cell). `blink.js` holds one timer, driven by the wall clock
  (0.5 s shown, 0.5 s hidden, from `/api/spec`), that calls the editor and the Virtual Minitel at
  each change of phase. Each redraws only its blinking cells (clipped), with the editor's grid
  and caret over them. `render_rgb(blink_hidden=True)` draws the hidden phase in Python, so the
  node test checks both phases pixel for pixel; `render_png` always shows the shown phase.
- **Why:** blink was already stored, compiled and emulated correctly, but nothing drew it
  changing, and the brush did not apply it. A wall-clock phase keeps the two views in step
  and lets a test know which phase it is looking at. The rate is a [C] assumption until it is
  measured (PROTOCOL.md §9).

## 2026-12-08: Keyboard focus goes back to the page after a click on a control
- **Decision:** a click on any button, checkbox, swatch or palette tile hands keyboard focus
  back to the canvas (a select, once a choice is made). The caret does not move. If a control
  still has focus when a key is pressed and the caret is placed, the key goes to the page and
  focus moves to the canvas before the key-up, so Space and Enter type instead of clicking the
  control again. Exceptions: the page-name box keeps focus while edited, and a control reached
  with Tab (`:focus-visible`) keeps its usual keys.
- **Why:** the old key handler ignored every key while an `<input>` had focus, and a ticked
  checkbox is an input, so typing stopped after "Inverse". Handing focus back is what drawing
  programs do; keeping Tab-reached controls usable avoids breaking keyboard-only use.

## 2026-12-08: Refuse to send without the USB card; look for it again on every send
- **Decision:** with `device_out` unset, the only output used is one named like "USB PnP Sound
  Device". If there is none, Send to Minitel, Send test card and `mts send` stop with "Sound card
  not found: plug in the USB sound card (USB PnP Sound Device), then try again." and play
  nothing. `device_out` in `minitel.toml`, or `mts send --device`, chooses another output on
  purpose. Each send from idle looks for the card again: the editor asks the server
  (`POST /api/minitel/device`) before showing the dialog, and the sender looks again when it
  opens its stream.
- **Why:** falling back to the default output sent a loud modem tone through the laptop's
  speakers and could never reach the Minitel. The friend should be able to plug the card in and
  click Send again, without a restart.
- **Superseded 2026-12-14** by "Any sound card, chosen in the editor": any output can now be
  chosen, but the system default is still never used without asking.

## 2026-12-08: Finding a card plugged in later: restart PortAudio (a private sounddevice call)
- **Decision:** before choosing the device for a new connection, `rescan_devices()` calls
  `sounddevice._terminate()` then `sounddevice._initialize()`, only when no stream is open. If the
  module lacks them (an older version, or the tests' stand-in), the list is left as it is.
- **Options considered:** restart the app (what MAC-SETUP.md used to say); poll the OS's own
  device APIs (Core Audio, WASAPI), which needs native code per OS.
- **Why:** PortAudio reads the device list once, at start-up, and has no hot-plug support, so a
  card plugged in later is invisible until the library restarts. These two functions are private
  but have been stable for years and are the usual way to do this with sounddevice; the call is
  isolated in one function and guarded, so a future change would only bring back the restart.

## 2026-12-09: Blink is 1 s shown, 1 s hidden
- **Decision:** `BLINK_SHOWN_S = BLINK_HIDDEN_S = 1.0` (was 0.5 each). The editor, the Virtual
  Minitel and the browser test all read it from `codes.py` through `/api/spec`.
- **Why:** measured on Tim's Minitel (HARDWARE.md 2026-12-08, PROTOCOL.md §9 [V]). The old value
  was a guess.

## 2026-12-09: 0x5E is "↑" in our cells; "^" is only an alias for it
- **Decision:** the Unicode character for G0 0x5E is U+2191 ↑ (`G0_DISPLAY` in `codes.py`). The
  emulator stores ↑ for 0x5E, `decode_text` returns ↑, and both ↑ and ^ encode to 0x5E. A typed
  or pasted `^`, `Page.set_text("^")` and a page file holding `^` all become ↑. The font draws the
  arrow for both characters.
- **Options considered:** keep "^" in cells and only draw it as an arrow. Then the page, its
  JSON and every text export would say "^" while the Minitel shows an arrow, and searching a page
  for "↑" would fail.
- **Why:** the Minitel shows an up arrow there (PROTOCOL.md §12 [V]). The cell should hold what
  the screen shows, as it does for every other character; the alias keeps the key that produces
  it (Shift+6 on most keyboards) working.

## 2026-12-09: Device profiles, starting with `m1-telic`
- **Decision:** `videotex/profiles.py` has a `DeviceProfile`: a name, the characters the model
  lacks, and what it shows for them. `m1-telic` (Tim's Minitel 1) lacks § (SS2 27) and ß (SS2 7B)
  and shows `_`. It is the default for `emulate`, `Interpreter` and `compile_page`. The compiler
  warns for each such cell; the editor dims those palette tiles with a tooltip but still lets
  them be used; Paste replaces ß with "ss". œ stays supported. The device facts themselves
  (`M1_TELIC_MISSING_G2`, `MISSING_G2_SHOWN_AS`) live in `codes.py`.
- **Options considered:** remove § and ß from the G2 table (wrong for a Minitel 1B, and pages
  would fail to load); a per-character flag in `G2_SYMBOLS` (mixes STUM1B facts with one
  device's gaps).
- **Why:** STUM1B describes the 1B, and an early Minitel 1 has gaps. Naming the device keeps the
  standard table intact and makes room for the friend's or another Minitel later. The random
  round-trip test runs with a test profile that has no gaps, so § and ß are still covered.

## 2026-12-09: Underline on pixel row 8 of the cell
- **Decision:** lining is drawn on row 8 of the 10-row cell (`UNDERLINE_ROW`), one row below the
  letters' baseline, leaving row 9 dark. It was on row 9.
- **Why:** in the device photo the underline sits just under the letters with a dark gap below it.
  On row 9 ours touched the next text row and, at the editor's zoom, read as part of that row's
  background, so it was hard to see. Descenders (g, p, q, y) cross the line, as on a typewriter.

## 2026-12-09: Test card 2 is a second button, and `mts demo --card 2`
- **Decision:** a **Test card 2** button sits next to Send test card and sends
  `{"testcard": 2}` (the first button now sends `1`; `true` still means card 1). Card 2 asks the
  open questions in one photo: the ASCII punctuation in double height with each name, the G2
  symbols in double size, a zone over a row change, DEL, double width at column 40, writing over
  a double-size character, the reset after US, and lining over spaces. `mts demo --card 2`
  renders it, and `docs/screenshots/testcard2.png` is the emulator's answer.
- **Options considered:** a dropdown beside Send test card (one more click for the friend, and a
  select is easy to miss).
- **Why:** the friend follows MAC-SETUP.md word by word, and "click Test card 2" is the simplest
  instruction. Every line names what it expects, so the photo can be read without the source.


## 2026-12-09: Paste: convert, then wrap; a hidden textarea receives Ctrl/Cmd+V
- **Decision:** `js/paste.js` converts pasted text character by character (as the reader sees
  characters: `Intl.Segmenter` graphemes, so an emoji with a skin tone is one box): kept if this
  Minitel has it (`^` becomes ↑); else a fixed substitution (quotes, dashes, ellipsis, odd spaces,
  æ, «», €, and ß/œ only when the profile lacks them); else the accented letter without its
  accent (Unicode decomposition); else a dotted box, the separated full block. Then it wraps
  greedily at spaces back to the caret's column; a word longer than the row is split; spaces at a
  wrap are dropped rather than written; tabs go to the next multiple of 4 columns. What goes past
  row 24 is counted and dropped. The editor applies it as one undo step and shows one notice.
  Ctrl/Cmd+V first moves focus to an invisible `<textarea>`, where the browser's paste lands;
  focus then returns to the page.
- **Options considered:** `navigator.clipboard.readText()` (asks for a permission in Chrome and
  shows a confirmation bubble in Safari on every paste); making the canvas `contenteditable`
  (brings a text cursor, spell-check and IME behaviour we would have to fight).
- **Why:** Safari only fires `paste` into something editable, so without the textarea ⌘V would do
  nothing for the Mac user. Dropping spaces at a wrap keeps a paste from blanking cells at the end
  of rows it wraps from. The layout is a pure function, so node tests cover it without a browser.

## 2026-12-09: The Character brush, and one "Lining" toggle for text and mosaics
- **Decision:** a Character brush paints whole cells with one character (default: the full
  block). A key, a palette tile, or Alt+click with the Eyedropper chooses it; a character this
  Minitel lacks is accepted with a warning (see "Unsupported characters" below). It paints single-size cells only (the double-size toggles are greyed
  while it is active, and its panel says so). The attribute toggle "Separated mosaics" becomes
  **"Lining (underline / separated)"**: it separates mosaics, as before, and now also underlines
  text, in the Text tool too.
- **Options considered:** a separate "Underline" checkbox for text.
- **Why:** the brief asks for "separated for mosaics, lining for text". These are one Videotex
  attribute (ESC 5A, PROTOCOL.md §10), the page format stores them in one flag, and before this the
  editor had no way to underline text at all. Text cells keep the zone rule: the space before the
  text takes the lining, as it takes the background.

## 2026-12-09: Shift lines for both brushes
- **Decision:** each brush remembers the last point it painted (a mosaic pixel, or a cell).
  Shift+click paints a Bresenham line from there to the click (`js/lines.js`), and a blue preview
  shows it while Shift is held. Shift+drag keeps the stroke on the row or column of its first
  movement (a tie is horizontal). Right button or Alt erases along the line. A line, or a whole
  drag with its line, is one undo step. The same Bresenham fills the gaps between mouse samples
  in an ordinary drag.
- **Why:** the usual behaviour of drawing programs (Photoshop, GIMP, Aseprite), at the resolution
  each brush actually paints.

## 2026-12-09: Unsupported characters: allowed with a warning, except in paste
- **Decision:** a character the device profile lacks (§ and ß on `m1-telic`) can be typed, chosen
  for the Character brush (by key or from its dimmed palette tile), or picked with the Eyedropper.
  Each time, the same message says what the Minitel shows instead ("ß is not on this Minitel
  (m1-telic): it shows as _"), and the compiler warns for every such cell. **Paste is the one
  exception:** it substitutes them (ß → ss), because pasted text is usually prose that was not
  written for the Minitel. The Character brush used to refuse them (reviewer, PR #5).
- **Options considered:** refuse them everywhere (blocks a page meant for a Minitel 1B, or one
  where `_` is acceptable); substitute when typing too (typing "ß" and getting "ss" surprises).
- **Why:** one rule for every tool that places a chosen character: the author decides, and is
  told. Pasting is not a choice of character, so there the editor converts.

## 2026-12-09: Greyscale stays on by default
- **Decision:** the editor's **Greyscale** view stays ticked when it opens. No change.
- **Why:** most Minitels in circulation, Tim's included, have monochrome screens, so the grey view
  is what a page will look like. Colour is one click away for a colour Minitel.

## 2026-12-14: Any sound card, chosen in the editor (replaces "Refuse to send without the USB card")
- **Decision:** any output device can be used. The status bar's **Audio** button opens a list of
  output devices (name and host API) with Refresh; the choice is saved per user (next entry). The
  device is chosen in this order: `device_out` in `minitel.toml` (or `mts send --device`); the
  device chosen in the editor, matched by name and host API; the first output named like "USB PnP
  Sound Device"; otherwise **ask**: Send to Minitel and the test cards open the list, and nothing
  is sent until a device is chosen and the usual dialog, which now says "Sending to: …", is
  confirmed. If the chosen device is missing (unplugged), it says "<name> not found" and opens the
  list, even when a USB PnP card is plugged in. `mts send` follows the same order; where the editor
  would ask, it prints the outputs and an example `--device`. The devices are looked up again on
  every Send from idle, as before.
- **Options considered:** keep the USB card's name as the only automatic choice and send others
  to `minitel.toml` (the Mac user cannot edit files); fall back to the system default (plays the
  modem tone through the speakers, the reason for the 2026-12-08 entry); let a plugged-in USB PnP
  card replace a missing saved choice (sends to a card the user did not pick, without saying so).
- **Why:** the friend may use another card, and must be able to set it up without a terminal
  (CLAUDE.md). The device index changes when devices come and go, so the name and host API are
  saved instead. A missing choice is reported rather than silently replaced, so the user always
  knows where the tone goes. After choosing, the send carries on to its usual dialog, so a choice
  never sends anything by itself.

## 2026-12-14: The chosen device is saved in a per-user settings file
- **Decision:** `settings.py` keeps app-written settings as JSON in
  `%LOCALAPPDATA%\Minitel Studio\settings.json` on Windows,
  `~/Library/Application Support/Minitel Studio/settings.json` on macOS, and
  `$XDG_CONFIG_HOME/minitel-studio/settings.json` (default `~/.config`) elsewhere. The environment
  variable `MTS_SETTINGS` names another file; the tests always set it, so they never touch the
  real one. A missing or broken file counts as empty, and writes go to a temporary file that is
  then swapped in. `mts devices` and the editor's log name the file.
- **Options considered:** `minitel.toml` (hand-written, lives next to the project, and on the
  Mac inside the folder the launcher replaces); `~/Documents/Minitel Studio/` beside the pages
  (visible and easy to delete by accident, and the Mac asks for permission to use Documents);
  `%APPDATA%` (roaming: a sound card choice belongs to one machine); the browser's localStorage
  (`mts send` could not read it).
- **Why:** each OS's usual place for per-user app data. It is outside `~/MinitelStudio/app`, which
  the Mac launcher replaces on every update, so the choice survives updates. `Application Support`
  needs no permission prompt on the Mac.

## 2026-12-14: Windows: WASAPI is the preferred host API, with a buffer of at least 0.2 s
- **Decision:** on Windows the picker lists WASAPI outputs ("Show all" adds MME, DirectSound and
  WDM-KS), and names (`device_out`, the USB card) are searched under WASAPI first, then MME, then
  the rest. macOS lists Core Audio, its only host API. Each stream now asks for
  `max(the device's "high" latency, 0.2 s)` instead of "high".
- **Options considered:** MME, the old default (PortAudio lists it first); DirectSound; WDM-KS.
- **Why:** WASAPI shows each output once, with its full name (MME cuts names to 31 characters:
  "Headphones (USB PnP Sound Devic"), and has no stand-ins for the default device (MME's
  "Microsoft Sound Mapper - Output", DirectSound's "Primary Sound Driver"), which would play
  wherever Windows sends sound. It runs at the device's own rate, so Windows does no resampling.
  DirectSound is an older layer over the same engine; WDM-KS takes the device exclusively and
  lists unnamed "Output 1 ()" endpoints. But on Tim's PC, PortAudio's "high" latency was 0.196 s
  under MME and only 0.022 s under WASAPI (measured 2026-12-14): two audio callbacks, too little
  to absorb a slow moment in Python without a gap in the carrier. Sending is one-way, so a 0.2 s
  buffer costs nothing (`wait_sent` already allows for it). The Mac's Core Audio "high" value is
  kept if it is larger. Sending under WASAPI still needs checking on the Minitel (HARDWARE.md).

## 2026-12-14: Paste with "Wrap whole words" off: every character in the next cell
- **Decision:** the Text tool's panel has **Wrap whole words**, on by default and remembered by
  each browser (`localStorage`; if storage is blocked, the setting lasts until a reload). On, paste
  works as before. Off, `layoutPaste` puts each character in the next cell and starts a new row
  (at the caret's column) only when the row is full, so words break mid-word at column 40.
  Spaces are kept as typed, including one that lands at the start of a row; a tab still moves to
  the next stop of 4 columns, but never past column 40. Newlines start a new row in both modes.
  **Home** and **End** move the caret to column 1 or 40 of its row, and Enter then comes back to
  that column, as it does after the arrow keys.
- **Options considered:** drop spaces at a break, as word wrap does; store the setting in the
  per-user settings file (settings.py).
- **Why:** off is for text whose layout matters (a pasted table or a line of characters), so it
  places exactly what was pasted. It is a preference of the person at that browser, like the
  zoom, and the editor needs it before the server has answered, so `localStorage` is enough.

## 2026-12-14: Tool shortcuts: Alt+T, B, H, X, P (⌥ on a Mac), not C, E and I
- **Decision:** Alt+letter (⌥+letter on a Mac) selects a tool: **T** Text, **B** Mosaic brush,
  **H** Character brush, **X** Eraser, **P** Eyedropper (`js/shortcuts.js`). Keys are matched by
  `event.code`, only with Alt/Option alone (not with Ctrl, which is AltGr on Windows, nor with
  Shift or ⌘), and `preventDefault()` is called. They work wherever the focus is, except in the
  page-name box and while a dialog is open, then hand the keyboard back to the page. Tool tooltips
  start with the shortcut ("Text (Alt+T): …", "Text (⌥T): …" on a Mac). There is no help overlay to
  update.
- **Options considered:** the letters asked for, C for the Character brush, E for the Eraser and I
  for the Eyedropper; a different modifier on the Mac (⌃).
- **Why not C, E and I:** on a Mac, ⌥C types **ç**, and ⌥E and ⌥I are the dead keys for **é** and
  **ê** (and the other acute and circumflex letters). The Text tool accepts Option+key for exactly
  this, and French text needs them. As shortcuts they would make those letters impossible to type
  on the Mac. H ("cHaracter"), X (delete) and P (picker) make ˙, ≈ and π with ⌥, which the Minitel
  cannot show anyway. T and B (†, ∫) are kept as asked.
- **Checked in the browsers:** `tools/shortcut_check.py` presses each Alt+letter with the
  operating system's own key events in a visible browser window, and watches the screen for a
  menu. In **Edge on Windows** (2026-12-14), without `preventDefault()` the browser acts on Alt+D
  (address bar), Alt+E and Alt+F (its menu); with it, on no letter. In the editor, each of the
  five shortcuts selected its tool, typed nothing and kept the focus. So no letter had to change
  because of the browser. Chrome is not installed on Tim's PC, so **Chrome on Windows** was not
  checked with real keys here; it shares Edge's keyboard handling (both are Chromium). On macOS,
  the CI's browser tests send the Option characters (†, ∫, ˙, ≈, π) with their key codes in Chrome;
  **Safari** and real Mac keyboards are a hardware check (HARDWARE.md).

## 2026-12-14: The tracing image: an `<img>` under the marks, blended by CSS, never kept
- **Decision:** the Trace image section loads a picture (file picker, or dropped on the page) into
  an `<img>` placed over the page canvas, sized to the 40 × 24 page area (not row 0) by Fit or
  Fill and centred (`js/trace.js`). Its opacity and blend mode are CSS (`opacity`,
  `mix-blend-mode`), and `pointer-events: none` lets clicks through. The grid, warnings, hover,
  line preview and caret moved from the page canvas to a second transparent canvas, `#marks`,
  above the image, so they stay visible. The picture is held only as an object URL
  (`URL.createObjectURL`), which is revoked on Remove, New, Load and Upload; nothing stores it, so
  a reload forgets it too.
- **Options considered:** drawing the image into the page canvas with `globalCompositeOperation`
  (the same blend modes); a CSS `background-image` on the canvas box; reading the file as a data
  URL.
- **Why:** with the `<img>`, the page canvas is redrawn as before and the browser does the
  scaling and blending, also when zooming; drawing into the canvas would mean redrawing the
  picture on every edit and every blink. A background sits under the page, so Multiply and the
  others would not apply to it. The box around the image has no stacking context of its own
  (no `opacity`, `transform` or `isolation` on it), so the blend applies to the page canvas
  below, which is what Multiply needs. An object URL keeps the file out of the page's text and
  memory copies, and nothing in the page model refers to it, so it cannot be saved, compiled,
  exported or sent; the browser test checks that no request carries it. Safari has supported
  `mix-blend-mode` on images since version 8 and object URLs for longer; the Safari check is in
  HARDWARE.md.

## 2026-12-14: Alt+O (⌥O) shows and hides the tracing image; the section moves to the bottom
- **Decision:** Alt+O (⌥O on a Mac) toggles the tracing image's **Show**, by the tool shortcuts'
  rules: matched by `event.code` (`KeyO`), Alt/Option alone, `preventDefault()`, wherever the focus
  is except the page-name box and an open dialog; it never types and never changes the Character
  brush. With no image it only shows "No trace image loaded". The Show box's tooltip names the key.
  The Trace image section moves below the Mosaics and Characters palettes, since it is used less
  often than they are.
- **Options considered:** O as asked; another letter if a browser took O.
- **Why O stays:** `tools/shortcut_check.py` pressed Alt+O with real key events in **Edge on
  Windows**: the browser does not act on it even when the page does not call `preventDefault()`
  (Alt+D, E and F, checked in the same run, are taken as before). O is not a Mac dead key: on a UK
  or US Mac, ⌥O types **ø**, which the Minitel cannot show. On a **French** Mac layout ⌥O types
  **œ**, which the Minitel has (G2); a French-layout user would lose that one key in the Text tool
  (œ still pastes, and is in the Characters palette). Chrome on Windows and Safari are hardware checks (HARDWARE.md), as for the
  tool shortcuts.

