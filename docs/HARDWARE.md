# Hardware log

Device: **Minitel 1, Telic Alcatel, ABCD keyboard** (early Minitel 1, monochrome).
Interface: USB audio interface → phone jack, wired as on https://hxc2001.free.fr/minitel/
("branchement simple" for one-way, then the bidirectional wiring).

Record what has actually been seen on the device. Tim fills this in, and Claude Code adds checklist items.

**Any sound card** can be used (Round 3): it must be wired like the hxc2001 circuit above, with
its **output volume at 100%** (the page is sent at −3 dBFS, as in the hxc test WAVs). Choose it
in the editor (click **Audio** in the status bar) or with `mts send --device`; a "USB PnP Sound
Device" is used without asking.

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

### 2026-12-08: the test card on the friend's M1 MacBook (`main` at 99a0e6b)
Pictures in [`docs/hardware/2026-12-08/`](hardware/2026-12-08/):
[the Minitel](hardware/2026-12-08/testcard_minitel.jpg),
[the editor's Virtual Minitel](hardware/2026-12-08/testcard_emulator.png) and
[the Terminal window](hardware/2026-12-08/terminal_macos.jpg) (the user's name is blacked out).

- **Install [V]:** the one-command install (`curl … install.sh | bash`, MAC-SETUP.md §1) worked
  first time on the M1. On first launch uv printed a yellow "Failed to patch the install name of
  the dynamic library for …/python3.14" warning; it is harmless (everything after it worked).
- **Hot-plug [V]:** Minitel Studio started with the card unplugged ("Audio output: none. Sound card
  not found…"). After the card was plugged in, the next Send found it without a restart:
  "Audio output: USB PnP Sound Device (Core Audio, #1) (USB card)".
- **Connect [V]:** OK, then Connexion/Fin: connecting at 12:05:50, connected at 12:05:56, so the
  6 s lead-in works (PROTOCOL.md §4).
- **Repeated sends [V]:** four test cards sent while connected, each straight through with no
  reconnect.
- **What the test card shows on the Minitel** (photo against the Virtual Minitel):
  - **Lower case [V]:** "Bonjour Minitel" shows small letters.
  - **G0 0x5E [V]:** `^` shows as **↑** (an up arrow), on both "small letters" lines.
  - **Grey levels [V]:** the 8 bars run dark to bright in the expected order (PROTOCOL.md §6).
    Blue, red and magenta are hard to tell apart on the CRT, so avoid relying on them as three
    distinct shades.
  - **Mosaics [V]:** the 64 joined forms and the separated row look as expected.
  - **G2 [V]:** é è à ç ê ë î ô ù û, £ ° ± ÷ ← → ↓ Œ and œ all show (œ is small in the photo but
    present). **§ (SS2 27) and ß (SS2 7B) show as `_`**: this Minitel lacks them.
  - **Sizes [V]:** double height ("Tall"), double width ("wide") and double size ("Big").
  - **Inverse, lining (underline), conceal [V]:** "Inverse" is inverted, "Lined" has a solid
    underline the full width of each cell, and the concealed word is hidden ("<-conceal" shows).
    The device's underline sits just under the letters with a dark gap below; ours was on the
    cell's last row and merged with the next row, so it was moved up one row. The space before
    "Lined" (the delimiter that starts the lining) is **not** underlined on the device; the
    emulator underlines it (see Round 2 checks).
  - **Background at a delimiter [V]:** "Bg: blue red white" has its backgrounds from the spaces,
    and "no-space:X" stays uncoloured (a background change with no delimiter does nothing).
  - **Blink [V]:** Tim reports "Blink" is **1 s shown, 1 s hidden** (a 2 s period). In the
    photo it is in its hidden phase.

### MVP checks (from the Mac)
- [x] `mts send` / "Send to Minitel" plays to **USB PnP Sound Device** without changing the Mac's
      default output (the device is named in Terminal and in the editor's status bar). (2026-12-08)
- [x] With the card unplugged at start, plugging it in and clicking Send again works without
      restarting the app. (2026-12-08)
- [ ] With the card unplugged, Send opens the device list (Round 3: it used to say "Sound card
      not found") and nothing plays through the Mac's speakers.
- [x] Carrier first: click **OK**, press **Connexion/Fin** during the countdown: the Minitel shows
      **C** and the page follows after 6 s of carrier (PROTOCOL.md §4 [V]). (2026-12-08)
- [ ] **Cancel** during the countdown stops the carrier: the Minitel goes back to **F**.
- [x] At −3 dBFS the page displays without SUB error blocks (2026-12-08; the card's output
      volume was not recorded).
- [x] A second send while still connected goes straight through, with no new preamble and no
      drop to F (the carrier is held between sends). (2026-12-08, four sends)
- [ ] "Hang up" brings the Minitel back to **F**.
- [x] The test card matches the editor's Virtual Minitel (photo of both), apart from ↑ for `^`,
      `_` for § and ß, and the heavier underline. (2026-12-08)
- [x] "Blink" on the test card blinks on the Minitel: 1 s shown, 1 s hidden (PROTOCOL.md §9 [V]).

### Round 3 checks (choosing the sound card)
- [ ] **Windows, WASAPI:** Send test card from the editor on Tim's PC. The status bar should now
      say "Headphones (USB PnP Sound Device) (Windows WASAPI, #…)" (it used to pick MME). Does
      the Minitel connect and show the page with no error blocks? The stream asks for a 0.2 s
      buffer (WASAPI's own "high" was 0.022 s); note any `underflows` warning in the log.
- [ ] **Mac:** click **Audio** in the status bar: the list shows Core Audio outputs only, with
      the USB card ticked. Choose it, close Minitel Studio, start it again from the Desktop icon:
      still chosen (the choice is in `~/Library/Application Support/Minitel Studio`).
- [ ] With a device chosen, unplug it and click Send: "… not found" and the list opens; nothing
      plays through the speakers. Plug it in, click **Refresh**: it is listed again.
- [ ] If another USB card is available: choose it in the list and send the test card (with its
      output at 100%).

### Round 3 checks (tool shortcuts)
- [ ] **Mac, Safari and Chrome:** ⌥T, ⌥B, ⌥H, ⌥X and ⌥P select Text, Mosaic brush, Character
      brush, Eraser and Eyedropper, and type nothing (with the Text tool's caret placed, nothing
      appears on the page). Hovering a tool shows "(⌥T)" and so on.
- [ ] **Mac:** in the Text tool, ⌥C still types ç, and ⌥E then e still types é (why C and E are
      not shortcuts, DECISIONS.md 2026-12-14).
- [ ] **Windows, Chrome:** the same five with Alt; Chrome's menu must not open (Edge checked with
      `tools/shortcut_check.py`; Chrome is not installed on Tim's PC).

### Round 3 checks (tracing image, on the Mac)
- [ ] **Safari:** open Trace image, Load image… a photo (JPEG or PNG, also one from the iPhone if
      it is a JPEG). Then drag a picture from Finder onto the page. Opacity and each blend mode
      change the picture; the grid stays visible; drawing over it works.
- [ ] **⌥O** hides and shows the picture, the Show box follows, and nothing is typed on the page.
      Safari and Chrome. With no picture loaded, ⌥O only says "No trace image loaded".
- [ ] Reload the page (⌘R): the picture is gone.

### Round 2 checks (Test card 2)
Click **Test card 2** in the editor (next to Send test card), or run `mts demo --card 2`, and
photograph the Minitel. Each line says what it expects. The emulator's version is
[`docs/screenshots/testcard2.png`](screenshots/testcard2.png).
- [ ] Row by row: which of `` ` { | } ~ [ \ ] _ # @ `` show their ASCII shape, and what the others show.
- [ ] The G2 line (`œ Œ ß § £ ° ± ÷ ← → ↓`, spaced out): confirm œ, and that ß and § show `_`.
- [ ] Background carried over a row change: the second row starts on black and turns blue only
      after its first space (PROTOCOL.md §10 [D]).
- [ ] DEL (0x7F) in text: the marked letter is erased and the cursor does not move (§7 [D]).
- [ ] Double width at column 40: drawn at normal width, and the next character wraps (§16 [D]).
- [ ] Overwriting part of a double-size character: the big glyph is clipped (§16 [D]).
- [ ] Attributes reset after US: text after the US is white on black, normal size (§8 [C/D]).
- [ ] Lining with spaces inside: is the space that starts the zone underlined? Are the spaces
      between the lined words? (PROTOCOL.md §9 [D])

## Milestone log

| Date | Test | Result | Notes |
|---|---|---|---|
| 2026-12-03 | hxc2001 test WAV 1, one-way wiring | works | Windows and M1 Mac |
| 2026-12-03 | hxc2001 test WAV 2, one-way wiring | works | Windows and M1 Mac |
| 2026-12-03 | Recording of Minitel keystrokes (75 baud) saved to `tests/fixtures/` | works | zero parity errors; see the session log |
| 2026-12-08 | Test card from the editor, friend's M1 MacBook, one-command install | works | 6 s connect, four sends while connected; see the session log |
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
| Lower-case display | yes [V] | 2026-12-08 test card |
| G2 accents (é è à ç ...) | yes [V] | 2026-12-08 test card |
| G2 symbols (£ ° ± ÷ ← → ↓ § œ) | mostly [V] | £ ° ± ÷ ← → ↓ Œ œ show; **§ and ß show `_`** (2026-12-08) |
| G0 0x5E (`^`) | ↑ [V] | an up arrow, not a caret (2026-12-08) |
| All 64 mosaics, joined | yes [V] | 2026-12-08 test card |
| Separated mosaics | yes [V] | 2026-12-08 test card |
| 8 grey levels distinguishable | in order [V] | blue, red and magenta are hard to tell apart on the CRT |
| Double height / width / size | yes [V] | 2026-12-08 test card |
| Blink | yes [V] | 1 s shown, 1 s hidden (2026-12-08) |
| Inverse | yes [V] | 2026-12-08 test card |
| Underline (lining) | yes [V] | a solid line the full cell width, heavier than our first emulator drawing |
| Conceal / reveal | conceal [V] | the concealed word is hidden; reveal untested |
| Background change only at delimiter (as spec) | yes [V] | "no-space:X" stays uncoloured (2026-12-08) |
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
