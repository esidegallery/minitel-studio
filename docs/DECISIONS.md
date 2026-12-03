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
