# CLAUDE.md: Minitel Studio

A page designer and programmable server for a real **Minitel 1 (Telic Alcatel, ABCD keyboard)**.
It talks to the Minitel through a USB audio interface wired to the phone jack, using a software
V.23 modem.

## Read first
- `docs/ARCHITECTURE.md`: components, interfaces, file formats, phases. **Follow it.**
- `docs/PROTOCOL.md`: the Minitel facts we build against, with confidence tags [S]/[H]/[C]/[D].
- `docs/HARDWARE.md`: what has been verified on the real device so far.
- `docs/DECISIONS.md`: running log of decisions and their reasons.

## The owner
Tim (UK) works on **Windows 11** and is comfortable on the command line. A friend will also use
the project on a **MacBook**. He wants to
**understand the reasoning** behind technical decisions. When you make a non-obvious choice,
add a short entry to `docs/DECISIONS.md` (date, decision, options considered, why).

## Hard constraints
- Python **3.14+**. Runtime deps are limited to **numpy, sounddevice, aiohttp**. Dev dep: pytest.
  Adding any dependency needs a DECISIONS.md entry and a strong reason.
- Designer UI: **plain HTML/CSS/JS ES modules**. No npm, no bundler, no framework, no CDN.
  Everything is served locally.
- Must run on **Windows 11** (Tim) **and macOS** (a collaborator's MacBook, possibly Apple Silicon).
  - Use `pathlib` and avoid OS-specific APIs. Where they are unavoidable (for example console key
    input), put both implementations behind one helper.
  - Give both PowerShell and macOS Terminal commands in docs.
  - CI runs on Windows for every push. macOS is checked by hand (see "Running a macOS check").
- **The macOS user (M1) is not a developer and only runs the app.** Everything M1 uses must
  eventually work from a double-click launcher, with no terminal typing, compiler or Homebrew.
  The plan (Phase 8) is a `.command` launcher that installs uv if needed and uses it to fetch
  Python 3.14 and the dependencies. Avoid any dependency or design choice that would make that
  hard: every dependency must ship binary wheels for macOS arm64 and x86_64; nothing may need
  Xcode, Homebrew or `git` on the Mac; and anything M1 must set (such as the audio devices) should
  eventually be settable from the app, not only by editing files. See DECISIONS.md.
- Audio may use **one duplex device or separate input and output devices** (USB sound cards with
  separate mic/headphone jacks can appear as two devices). Never assume they are the same device.
- Keep `sounddevice` imports lazy so that everything except live audio works in CI without audio hardware.
- **Licensing:** pynitel (AGPL-3.0) and miedit are behavioural references only. Do not copy their
  code or assets. The G0 bitmap font in `assets/` must be our own original design.

## Layout
```
src/minitel_studio/  videotex/ emulator/ page/ modem/ transport/ server/ designer/ assets/ cli.py
services/            example service scripts
pages/               example .mtp.json pages
tests/               pytest; tests/fixtures/ holds WAV recordings (may be git-ignored)
docs/                ARCHITECTURE, PROTOCOL, HARDWARE, DECISIONS
prompts/             the phase prompts used to build this (history)
```

## Commands
Windows (PowerShell):
```powershell
py -3.14 -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -q                      # all tests (hardware tests skipped unless -m hardware)
mts --help
```
macOS (Terminal). Use Python 3.14 from python.org or `brew install python@3.14`; the system `python3` is too old:
```bash
python3.14 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
mts --help
```

## Engineering rules
- The emulator `Screen` and the designer `Page` share **one `Cell` type**. Preview is always `emulate(compile(page))`.
- Protocol constants live only in `videotex/codes.py`. No magic numbers elsewhere.
- Every protocol behaviour you implement gets a test. Every assumption tagged [C] or [D] in
  PROTOCOL.md gets a comment pointing at that section.
- Use `mts render` to produce PNG screenshots and **look at them** to check visual output.
- Modem code is tested by loopback with impairments (noise, gain, frequency offset, our own TX mixed in).
- Small commits with clear messages. Work on a branch per phase, push, and open a PR with a
  summary that covers what was built, how to try it on Windows, and what Tim should check on the
  hardware.
- When something can only be confirmed on the real Minitel, say so plainly. Add a checklist item
  to `docs/HARDWARE.md` instead of guessing.

## Working agreement (every phase and task)
Tim's prompts are written by a reviewer (Claude, in a separate chat), and Tim passes your final
report back to that reviewer, so reports must be complete and reviewable.

- **Branch per task.** Work on a new branch, push it, and open the PR with `gh pr create`, using the
  final report below as the body.
- **CI must be green.** Wait with `gh pr checks --watch`. If anything fails, read the log
  (`gh run view <id> --log-failed`), fix it, push and repeat until every check passes. Never mark a
  phase done with red CI.
- **Do not merge until Tim says "merge".** Then run `gh pr merge --merge --delete-branch`,
  `git checkout main` and `git pull`, and confirm the result.
- **Unless Tim explicitly asks:** never push directly to `main`, never force-push, never rewrite
  published history, and never change global git config (`git config --global`, the global
  credential helper). This PC also has a work GitHub account; this repo's identity, line endings
  and remote login live in its own `.git/config`.
- **Running a macOS check.** CI only tests macOS on request. Run one when Tim asks, before a
  version is handed to the macOS user, and at each hardware milestone:
  ```
  gh workflow run ci.yml --ref <branch> -f macos=true
  gh run list --workflow ci.yml --event workflow_dispatch --branch <branch> --limit 1   # get the run id
  gh run watch <id> --exit-status
  ```
  The run tests Windows and macOS. Put the result and the run URL in the report. GitHub's macOS
  runners often queue for about 10 minutes before starting.
- **Protocol facts:** do not change `docs/PROTOCOL.md` facts without citing a source or a hardware
  result.
- **Final report format** (also the PR body):
  1. **Summary:** what was built, in a few lines.
  2. **Deviations from the prompt** and why (or "none").
  3. **Decisions** added to DECISIONS.md (titles).
  4. **Tests:** count passed/skipped locally (OS + Python), plus CI status per job (and the macOS
     check, if one was run).
  5. **How Tim can try it:** exact PowerShell commands.
  6. **Hardware to-do:** anything that can only be checked on the Minitel or audio card.
  7. **Open questions** for Tim or the reviewer.
  8. **Links:** PR URL and CI run URL.
