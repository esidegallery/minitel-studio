# Minitel Studio kickoff pack: start here

This pack goes into the root of your new GitHub repo, `minitel-studio`. Claude Code reads it on
every phase.

```
CLAUDE.md                 ← Claude Code loads this automatically: constraints and conventions
docs/ARCHITECTURE.md      ← the design plan: stack, components, formats, phases
docs/PROTOCOL.md          ← Minitel facts with confidence tags and sources
docs/HARDWARE.md          ← your test log and capability table (you fill this in)
docs/DECISIONS.md         ← running "why" log, seeded with the stack decisions
prompts/00 … 08           ← one prompt per phase, pasted into Claude Code in order
```

## Setting up
1. Create the empty repo on GitHub and clone it.
2. Copy this pack into the repo root and commit it (`git add . ; git commit -m "Kickoff docs"`), then push.
3. Open Claude Code in the repo, paste `prompts/00-bootstrap.md` (the part below the `---`), and let it run.
4. Review and merge each PR before starting the next phase. The prompts ask Claude Code to plan first,
   so you'll see its reasoning before it writes code. You can also press Shift+Tab to enter plan mode yourself.
5. Tell me the repo's owner/name when it exists, and I can read it and review progress with you.

## Tonight's hardware session

1. **Windows audio first:** go through the setup checklist at the top of `docs/HARDWARE.md`.
   This means disabling enhancements, setting 48 kHz, and setting Communications to "Do nothing".
2. **One-way test:** wire the interface's output to the phone jack (the "branchement simple" wiring
   on the hxc2001 page). Start one of the page's test WAVs, *then* press **Connexion/Fin**. Start at a
   modest volume and raise it gradually.
   If nothing shows:
   - check the status row for **C**;
   - try more and less volume;
   - try the other WAV.
3. **Bidirectional wiring:** once pages display, switch to the bidirectional diagram.
4. **Record fixtures.** These are very valuable for Phase 2, so record in Audacity at 48 kHz mono:
   - **(a)** while a test WAV plays and the Minitel connects, then press Envoi, Retour, Répétition,
     Guide, Annulation, Sommaire, Correction and Suite, and type "ABC 123". Note the order you pressed them.
   - **(b)** about 10 s of the line with the Minitel connected and idle (its 390 Hz carrier).
   - **(c)** the moment you press Connexion/Fin to hang up.

   Save them as WAV, for example `minitel_keys_ENVOI-RETOUR-..._48k.wav`, and keep them for
   `tests/fixtures/private/`.
5. Note which test WAVs worked, the volume settings, and anything odd in `docs/HARDWARE.md`.

## Your friend's Mac
Everything is cross-platform: Windows 11 and macOS, Intel or Apple Silicon. On the Mac:
- install Python 3.12+ from python.org or Homebrew (not the built-in `python3`);
- allow Microphone access for Terminal;
- set the USB card to 48 kHz in Audio MIDI Setup.

The checklist is in `docs/HARDWARE.md`. Use the same USB sound card on both machines so the levels you
find tonight carry over.

## Phase overview

| Phase | You get | Try on hardware |
|---|---|---|
| 0 Bootstrap | Installable package, CLI skeleton, CI | – |
| 1 Videotex core | Emulator, PNG screenshots, font | – |
| 2 Modem | `mts wav` / `play` / `decode` / `analyse` | **Your own test page on the Minitel** |
| 3 Live link | `mts term`, `mts probe` | **Two-way typing; capability table** |
| 4 Pages | `.mtp.json`, compiler, `.vdt` import | Compiled pages match the previews |
| 5 Server | Services, virtual Minitel in the browser | **Guestbook service on the Minitel** |
| 6 Designer | Web designer: text, mosaic brush, palettes, send | **Draw → send → see it** |
| 7 Tools | Undo, selection, shapes, fill, input/output regions | Full menu page with fields |
| 8 Polish | Image import, diff sending, Windows launcher | – |

You don't have to wait for the designer to make pages. From Phase 4 onward you can draw pages in
**miedit** (https://pamal.org/miedit), export a `.vdt`, and import it with `mts import-vdt`.
