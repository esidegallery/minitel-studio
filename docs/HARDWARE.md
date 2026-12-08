# Hardware log

Device: **Minitel 1, Telic Alcatel, ABCD keyboard** (early Minitel 1, monochrome).
Interface: USB audio interface → phone jack, wired as on https://hxc2001.free.fr/minitel/
("branchement simple" for one-way, then the bidirectional wiring).

Record what has actually been seen on the device. Tim fills this in, and Claude Code adds checklist items.

## Windows audio setup (do this before any test)
- [ ] Sound settings → the interface's output and input → Properties → **disable all enhancements / audio effects**.
- [ ] Advanced → default format **48000 Hz, 16-bit**, on both input and output.
- [ ] Sound Control Panel → Communications tab → **"Do nothing"** (stops volume ducking).
- [ ] Input level: Minitel's carrier peaks at about −20 to −6 dBFS, never clipping. Output level: start low and raise it until the Minitel locks.
- [ ] Note the device name as shown by `mts devices`.
- [ ] With the card plugged in, check `mts devices` lists it as an input and an output under WASAPI and under MME, and note the indexes and names here: ___

## macOS audio setup
- [ ] Python 3.14 from python.org or `brew install python@3.14`. The system `python3` is too old.
- [ ] **System Settings → Privacy & Security → Microphone:** allow Terminal (or iTerm or VS Code, whichever runs `mts`). Without this, input is silently all zeros. Restart the terminal after granting it.
- [ ] **Audio MIDI Setup** (Applications/Utilities): select the USB card and set its input and output format to **48,000 Hz**. Set the input gain there, or under System Settings → Sound → Input.
- [ ] Don't pick the MacBook's built-in combo jack. Use the USB card in both directions.
- [ ] Run `mts devices` with the card plugged in. Does it appear as **one** Core Audio device with both input and output, or as two? Note the name(s) here: ___
- [ ] The Control Centre "Mic Mode" (Voice Isolation) only affects apps using Apple's voice processing, so it shouldn't touch `mts`. Note it here if it ever seems to.

## Interface: StarTech ICUSBAUDIOB
- C-Media CM108AH chipset (CM108B on some listings, likely a newer revision).
- USB Audio Class 1.0, so no drivers are needed on Windows or macOS.
- Stereo headphone output; **mono** mic input; 16-bit at 44.1 or 48 kHz. Use 48 kHz.
- Windows shows it as separate playback and recording endpoints, so use split mode with `device_in` and `device_out` both matching "USB Audio Device". macOS shows one device with both directions, so either mode works there.
- CM108-family adapters are widely used as sound-card modems for 1200-baud amateur packet radio, which is the same kind of job as this.
- Windows: under Recording → Microphone (USB Audio Device) → Properties → Levels/Advanced, turn **Microphone Boost down or off**, and turn off **AGC** if it is offered.
- [ ] Measure the DC voltage on the mic jack tip with nothing plugged in, and record it here: ___ V. Anything above about 0.5 V is plug-in power and needs a blocking capacitor.

## USB sound card: separate mic and headphone jacks
- These cards often show up as **two devices**, one input and one output. `mts devices` lists both. Set `device_in` and `device_out` separately in `minitel.toml` (split mode).
- The **mic input is mono and high-gain**, and often carries **plug-in power** (a DC bias of a few volts on the tip). Make sure the bidirectional circuit has DC blocking (a series capacitor or the transformer) on the path to the mic input. Also attenuate the line signal, for example with a resistor divider, so the Minitel's carrier doesn't clip. Check the hxc2001 diagram for where it feeds the input, and adapt it for a mic-level input if it assumes line level.
- The headphone output is fine for driving the line; keep the level moderate.

## Session log

### 2026-12-03: one-way display and a keyboard recording (Windows PC and M1 MacBook)
- **Circuit:** the hxc "simple bidirectional" wiring:
  - audio OUT tip + ring → 470 Ω → line pin 1;
  - audio IN tip → coupling capacitor (value: ___, Tim to confirm) → line pin 1;
  - sleeves → line pin 2.
- **Device name** on macOS: **"USB PnP Sound Device"**.
- **Volumes:** the output must be at **100 %**. The hxc test WAV peaks at −3 dBFS. Input at 50 %.
- **One-way test:** the hxc test WAV displays its page on both machines.
- **Carrier continuity:** any break in our carrier, including at a join where a tone was
  appended, makes the Minitel drop back to **F**. (PROTOCOL.md §2.)
- **Recording** (Windows, 48 kHz mono, 49 s; `tests/fixtures/minitel_keys_session1_48k.wav`):
  - our carrier at −15 dBFS and the Minitel's 390 Hz carrier at −28 dBFS, no clipping;
  - the Minitel's carrier is continuous;
  - decoded with zero parity errors as `13 41 … 13 48` (the eight function keys, matching
    PROTOCOL.md §13), then `41 42 43 31 32 33`, then `13 49`;
  - **Connexion/Fin sends `SEP 49`**;
  - the space key is untested.

### 2026-12-08: carrier first (Tim, testing `mvp-editor`, Windows)
- After pressing **Connexion/Fin**, the Minitel returns to **F** in under a second unless our
  carrier is **already** playing. So the old flow (press Connexion/Fin, then click OK) cannot work.
  The flow is now: click OK (the carrier starts), then press Connexion/Fin within 5 s, and the
  page follows after 6 s of carrier (PROTOCOL.md §4 [V]).

### MVP checks (to do, from the Mac)
- [ ] `mts send` / "Send to Minitel" plays to **USB PnP Sound Device** without changing the Mac's
      default output (the device is named in Terminal and in the editor's status bar).
- [ ] With the card unplugged, Send says "Sound card not found: plug in the USB sound card (USB
      PnP Sound Device), then try again." and nothing plays through the Mac's speakers. Plugging
      the card in and clicking Send again works without restarting the app.
- [ ] Carrier first: click **OK** (the carrier starts and the countdown shows 5, 4, 3, 2, 1),
      press **Connexion/Fin** during the countdown: the Minitel shows **C** and stays on it, and
      the page follows after 6 s of carrier (no 2100 Hz tone; PROTOCOL.md §4 [V]).
- [ ] **Cancel** during the countdown stops the carrier: the Minitel goes back to **F**.
- [ ] At −3 dBFS with the card's output at 100 % the page displays without SUB error blocks.
      If not, note the output volume that works.
- [ ] A second send while still connected goes straight through, with no new preamble and no
      drop to F (the carrier is held between sends).
- [ ] "Hang up" brings the Minitel back to **F**.
- [ ] The test card matches the editor's Virtual Minitel (photo of both).
- [ ] "Blink" on the test card blinks on the Minitel. A short phone video gives its rate; the
      designer assumes 0.5 s shown, 0.5 s hidden (PROTOCOL.md §9 [C]).

## Milestone log

| Date | Test | Result | Notes |
|---|---|---|---|
| 2026-12-03 | hxc2001 test WAV 1, one-way wiring | works | Windows and M1 Mac |
| 2026-12-03 | hxc2001 test WAV 2, one-way wiring | works | Windows and M1 Mac |
| 2026-12-03 | Recording of Minitel keystrokes (75 baud) saved to `tests/fixtures/` | works | zero parity errors; see the session log |
| | A: own `mts wav` page displays | | |
| | B: two-way `mts term` | | |
| | C: compiled designer pages | | |
| | D: example service | | |

## Capability probe results (Phase 3)

The test pages in `tests/data/` (screenshots in `docs/screenshots/`) can be played to the
Minitel with `mts send PAGE` and compared with the screenshots. The last rows of the
table name the page to use and what to look for.

| Feature | Works? | Notes |
|---|---|---|
| Lower-case display | | |
| G2 accents (é è à ç ...) | | |
| G2 symbols (£ ° ± ÷ ← → ↓ § œ) | | |
| All 64 mosaics, joined | | |
| Separated mosaics | | |
| 8 grey levels distinguishable | | |
| Double height / width / size | | |
| Blink | | |
| Inverse | | |
| Underline (lining) | | |
| Conceal / reveal | | |
| Background change only at delimiter (as spec) | | |
| Attributes reset after US | | |
| REP | | |
| ENQROM answer (`ESC 39 7B`) | | |
| PRO3 echo routing | | |
| Function keys: Envoi, Retour, Répétition, Guide, Annulation, Sommaire, Correction, Suite | | |
| How lower case / accents are typed on the ABCD keyboard | | |
| Zone ends at end of row (`delimiters.vdt` 5): "round" on the next row is on black, and after LF "black" is on black but " blue-again[D]" is blue | | |
| Delimiter does not recolour to its right (`delimiters.vdt` 4): only the first cell is blue, "bcdef" stays on black | | |
| DEL (0x7F) in G0 (`cursor.vdt`): "expect A C" shows `A C`, and the cursor does not move | | |
| Double width at column 40 (`double_size.vdt`): "B" at column 40 is normal width, "C" wraps to the next row | | |
| Double size over double size (`double_size.vdt`): x clips C's top-left, y removes D entirely, F clips E to its left half, "+" replaces W's right half | | |
| Page mode (`cursor.vdt`): "Z" at row 24 column 40 puts "*" at row 1 column 1 with no scrolling | | |
| Row 0 (`cursor.vdt`): the status-row text ends `...012345Z` (no wrap), and LF returns to row 18 ("ok") | | |
| G0 `` ^ \ ` { \| } ~ `` (`charsets.vdt` row 13): ASCII shapes, or other symbols? Note which | | |

## Measured line values
- Answer preamble that works: 2100 Hz for ___ s, silence ___ ms, then 1300 Hz.
- Output level that works: ___ dBFS. Input level of the Minitel carrier: ___ dBFS.
- Our TX level as seen on our RX input: ___ dBFS (echo).
