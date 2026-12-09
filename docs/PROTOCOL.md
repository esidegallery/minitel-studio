# Minitel protocol reference (project working copy)

This is the reference the code in this repo is built against. Every fact carries a
confidence tag. If code and this file disagree, fix one of them and log why in
`docs/DECISIONS.md`.

| Tag | Meaning |
|-----|---------|
| **[S]** | From STUM1B (*Spécifications Techniques d'Utilisation du Minitel 1B*), online at https://jbellue.github.io/stum1b/ |
| **[H]** | From the hxc2001 Minitel audio page, https://hxc2001.free.fr/minitel/ |
| **[C]** | Common practice in existing open-source Minitel code (pynitel, miedit, the Rust `minitel` crate). Believed correct; cross-check before relying on it. |
| **[D]** | Must be verified on Tim's device. Record results in `docs/HARDWARE.md`. |
| **[V]** | Verified on Tim's hardware (the session is logged in `docs/HARDWARE.md`). |
| **[M]** | Measured from the hxc2001 test WAVs, which are known to work on Tim's Minitel (`mts analyse`, and the test demodulator in `tests/demod.py`). |

**Target device:** Minitel 1 Telic Alcatel with the ABCD (alphabetical) keyboard. This is
an *early* Minitel 1 that predates the 1B described by STUM1B. Basic Videotex (Teletel /
CEPT profile 2) is common to every model. The 1B-specific extras (PRO protocol
sequences, Fnct key, 80-column mode, cursor keys) may be **missing**. Design for the
common subset and treat everything else as an optional, probed capability. The hxc2001 page
lists this exact model as working with a direct audio connection, with no line power needed [H].

---

## 1. Physical line

- The phone jack is a 2-wire pair. When driving it directly from an audio output, polarity does not matter [H].
- For reference, a real French line idles at about 48 V DC (44–55 V), has an impedance near 600 Ω, and an off-hook device draws 30–50 mA, which pulls the line down to about 15–20 V [H]. Some Minitels refuse to connect without line voltage, but Tim's model is reported to work without it [H].
- **Bidirectional wiring:** transmit and receive share the same pair, so the computer's input *will* hear our own 1200-baud transmission, usually much louder than the Minitel's reply. The two directions occupy separate bands (§2), so the receiver must band-limit its input (low-pass at about 600–700 Hz) before demodulating.

## 2. Modem: V.23, standard (non-reversed) state

| Direction | Baud | Mark = bit 1 | Space = bit 0 |
|-----------|------|--------------|---------------|
| Server → Minitel ("down") | 1200 | 1300 Hz | 2100 Hz |
| Minitel → Server ("up") | 75 | 390 Hz | 450 Hz [V] |

Sources: [H], and [S], which gives the 75-baud carrier as 420 Hz with bit 0 at 450 Hz and bit 1 at 390 Hz.
STUM1B also describes a reversed state (Minitel sends at 1200, receives at 75). It is not used here.

The 75-baud channel is **verified [V]** (2026-12-03): a 48 kHz recording of Tim's Minitel shows a
continuous 390 Hz carrier and decodes with zero parity errors (`tests/fixtures/README.md`).

- An idle line sits on **mark**, a continuous carrier.
- **Carrier continuity [V]:** any break in our carrier, even a short one at a join where a tone
  was appended, makes the Minitel drop back to **F** (disconnected). Once connected, the sender
  must never stop or zero-fill its output until it means to hang up.
- Modulation must be **phase-continuous**: one oscillator that changes frequency, never restarting phase. This avoids spurious tones [H].
- Bit times at 48 kHz: 1200 baud = 40 samples; 75 baud = 640 samples. At 44.1 kHz these are not integers, so use a fractional bit clock.
- Tone separation on the 75-baud channel is only 60 Hz (modulation index about 0.8). A demodulator needs roughly one bit period (13.3 ms) of integration to separate the tones. Use I/Q mixing at the 420 Hz centre plus a phase discriminator, or per-tone matched filters over one bit. A plain short FFT will not resolve them.
- A reference implementation uses a non-coherent demodulator that compares energy at the mark and space frequencies after a low-pass FIR [H].

## 3. Character framing [V]

- 1 start bit (0), 7 data bits (LSB first), **even parity**, 1 stop bit (1). This is "7E1" [H]. Verified on the
  75-baud channel with Tim's recording, zero parity errors [V].
- Implementation trick: 7E1 on the wire is identical to 8N1 with bit 7 set to the even-parity bit of bits 0–6. Strip bit 7 on receive after checking parity.
- On a parity or framing error, STUM1B says the terminal substitutes SUB (0x1A), which it displays as an error symbol [S]. Our receiver should log the error and drop or flag the byte.
- Throughput: about **120 bytes/s down** and **7.5 bytes/s up**. A busy full-screen page of 1–2 KB takes 8–16 s, so compiler output size matters.

## 4. Connection sequence

1. The user presses **Connexion/Fin**. The Minitel goes "off-hook" and listens.
2. Within a **40 s** window, the Minitel modem waits for **2100 Hz, then silence, then 1300 Hz** [S].
   Tim's Minitel 1 does not wait: without a carrier it is back on **F** within about a second
   (see "Carrier first" below [V]).
3. Once it locks, the status row shows **C** (connected) instead of **F** (row 0, column 39) [S]. The Minitel starts its 75-baud carrier (390 Hz mark) [C/D].
4. The server detects that carrier and treats it as session start.
5. **Hang-up:** when the user presses Connexion/Fin again, the Minitel drops its carrier, and the server should treat about 200 ms or more of no energy at 390/450 Hz as session end. The server can hang up by stopping its own carrier [C/D].

**Timings measured from the hxc2001 WAVs [M]** (2026-12-07). Both test WAVs
(`minitel_txt_test_page.wav`, `minitel_graph_test_page.wav`: 22050 Hz mono, 16-bit, peak
−3.1 dBFS) were analysed with a tone timeline (`mts analyse`) and decoded with the test
demodulator:

| Part | Measured |
|------|----------|
| 2100 Hz answer tone | **none** |
| Silence | **none** |
| 1300 Hz mark before the first start bit | **2.000 s** in both files |
| Data | 850 and 807 characters, zero parity or framing errors, no gaps between characters |
| Character spacing | 10.29–10.39 bit times (19 samples per bit at 22050 Hz, about 1160 baud) |
| After the last stop bit | 9 ms and 13 ms of 1300 Hz, then the file ends |
| Level | −3.1 dBFS peak |

So step 2 above is not what the Minitel needs here: after Connexion/Fin, a steady 1300 Hz carrier
alone is enough to reach **C** [V: the hxc one-way test, `docs/HARDWARE.md` 2026-12-03].

**Carrier first [V]** (Tim, 2026-12-08, `docs/HARDWARE.md` session log): after Connexion/Fin, his
Minitel 1 drops back to **F** within about a second unless our 1300 Hz carrier is **already**
playing. So in practice the 40 s window of step 2 does not apply to it: the carrier must start
before the key is pressed. (The hxc one-way test fits this: playback starts first, then
Connexion/Fin.)

Our defaults copy the measurement: no tone, no silence, −3 dBFS, except the length of the mark.
The carrier starts when the user clicks OK; the user then presses Connexion/Fin within 5 s while
it plays, and the first byte follows after **6.0 s** of mark (`lead_in_s`, at least 5): a choice,
not a protocol fact (DECISIONS.md 2026-12-08). STUM1B's 2100 Hz tone
and silence remain settings (`answer_tone_s`, `answer_silence_s`) in case another set needs them.
The Minitel also tolerated characters about 3% slower than 1200 baud; we send at exactly 1200.

**6 s lead-in and repeated sends [V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): with this flow the Minitel reached C and
the page followed after the 6 s lead-in. While connected, four further pages went straight
through on the held carrier, with no new lead-in and no drop to F.

Because the server cannot hear the Minitel before the Minitel has a carrier, the server's "ringing" state should **loop** the answer sequence (2100 → silence → 1300 for N seconds → repeat) until a 390 Hz carrier appears. Manual mode (answer on a keypress) should also be available.

On the hxc2001 page, the one-way test works as follows: the user starts playback of a test WAV and then presses Connexion/Fin [H]. So our exported WAVs must include the answer preamble.

## 5. Default routing and echo (connected state)

- Connected: keyboard → modem, modem → screen. **Typed characters are not shown locally; the server must echo them** [S].
- In local (unconnected) state the keyboard echoes locally through a modem loopback [S]. This does not matter to us.
- Standard routing is restored at power-on, connect and disconnect [S].
- The PRO3 routing commands (§13) can change this on terminals that support them. Do not rely on them for the Minitel 1 [D].

## 6. Screen geometry

- 25 rows numbered **0–24** × 40 columns numbered **1–40** [S].
- **Row 0 is the service/status row.** Columns 37–40 hold terminal indicators. Do not design content there [S].
- Usable area: rows 1–24 × cols 1–40 = 960 cells.
- Character cell is 8 × 10 px, so the screen is 320 × 250 px [C].
- Mosaic resolution: each cell is 2 × 3 blocks, giving **80 × 72 "pixels"** over rows 1–24.
- **Minitel 1 is monochrome.** Colour codes render as grey levels [S]:

| Code | Colour | Grey | | Code | Colour | Grey |
|---|---|---|---|---|---|---|
| 0 | black | 0 % | | 2 | green | 70 % |
| 4 | blue | 40 % | | 6 | cyan | 80 % |
| 1 | red | 50 % | | 3 | yellow | 90 % |
| 5 | magenta | 60 % | | 7 | white | 100 % |

  Sorted by brightness: black, blue, red, magenta, green, cyan, yellow, white. The designer
  must offer a greyscale preview and should present the palette in this order.
  **[V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): the eight levels show in this order. On the CRT blue, red and magenta
  (40–60 %) are hard to tell apart, so a page should not rely on them as distinct shades.

## 7. C0 control codes (Videotex mode) [S]

| Hex | Name | Effect |
|-----|------|--------|
| 00 | NUL | padding, ignored |
| 07 | BEL | short beep |
| 08 | BS | cursor left |
| 09 | HT | cursor right |
| 0A | LF | cursor down (scrolls only in roll mode) |
| 0B | VT | cursor up |
| 0C | FF | clear rows 1–24, cursor to row 1 col 1 (article separator) |
| 0D | CR | cursor to start of row |
| 0E | SO | switch to G1 (mosaic) set |
| 0F | SI | back to G0 (alphanumeric) set |
| 11 | Con | cursor visible |
| 12 | REP | repeat previous character (§11) |
| 13 | SEP | separator; prefix for function keys and some protocol messages |
| 14 | Coff | cursor hidden |
| 18 | CAN | fill from cursor to end of row with spaces; cursor does not move |
| 19 | SS2 | next character comes from G2 (accents and symbols) |
| 1A | SUB | displayed as an error symbol |
| 1B | ESC | attribute or protocol introducer |
| 1E | RS | cursor to row 1 col 1 (article separator) |
| 1F | US | cursor addressing (§8) / sub-article separator |
| 7F | DEL | erase position |

Notes on §7 (emulator behaviour; the Phase 1 test pages show each one):
- **DEL (0x7F)** in G0 erases the cell under the cursor and **does not move** the cursor [D].
  In G1 the same byte is the full block (§12) [C].
- **CAN** fills with spaces in the current foreground and the active background (§10) [D].
- **Page mode** [C]: there is no scrolling. Moving past row 24 (by writing, HT or LF) goes to
  row 1; moving before row 1 (by BS or VT) goes to row 24. Writing at row 24 column 40 leaves
  the cursor at row 1 column 1.
- **Row 0** [C]: the cursor gets there only with `US 40 <col>`. Text there does not wrap: at
  column 40 the cursor stays put and the next character overwrites it. LF leaves row 0 and
  returns to where the cursor was before the US. US, RS and FF also leave it. FF does not clear it.

## 8. Cursor addressing [S]

`US, 0x40 + row, 0x40 + col`. Example from the spec: `1F 45 59 41` writes "A" at row 5, column 25.
Row 0 is addressed with `US 0x40 <col>`. Avoid the alternative `US 0x3X 0x3Y` form.
If one arrives, the emulator reads `US 3X 3Y` as **row 10X+Y, column 1** and logs a warning [C].

**Attribute reset after US / RS / FF [C/D]:** these are article and sub-article separators, and
common practice is to assume the current attributes return to defaults (white on black, G0, normal
size, no flags) after them. The compiler must always re-emit the attributes it needs after any
US/RS/FF. Confirm on the device.

## 9. Attributes: `ESC` + code [C, consistent with pynitel; the STUM1B figure holding these is an image]

| Code | Effect | Code | Effect |
|------|--------|------|--------|
| 40–47 | foreground colour 0–7 | 50–57 | background colour 0–7 |
| 48 | blink on | 49 | blink off (steady) |
| 4C | normal size | 4D | double height |
| 4E | double width | 4F | double size |
| 58 | conceal (mask) | 5F | reveal (unmask) |
| 59 | stop lining (underline off) | 5A | start lining (underline on) |
| 5C | normal polarity | 5D | inverse video |

Colour index: 0 black, 1 red, 2 green, 3 yellow, 4 blue, 5 magenta, 6 cyan, 7 white.
STUM1B lists 29 attribute codes: 8 foreground, 8 background, 4 sizes, 2 blink, 2 mask, 2 lining, 2 polarity [S].
Full-screen mask and unmask are `ESC 23 20 58` and `ESC 23 20 5F` [S].

**Verified on the device [V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): double height, double width and double size; inverse;
lining (underline: a solid line the full width of each cell, just under the letters, with a dark
gap before the next row); conceal (the concealed text is hidden). Reveal is untested.
In the photo, the **space that starts the lining zone is not underlined**; the letters after it
are. The emulator underlines that space too. Whether the device skips the delimiter or every
space in a lined zone is **[D]**: Test card 2 has a lined line with spaces inside it.

**Blink rate [V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): a blinking character is shown for **1 s**, then hidden for
**1 s** (a 2 s period). The designer hides it by drawing its foreground in the background colour,
as for a concealed cell (`BLINK_SHOWN_S`, `BLINK_HIDDEN_S` in `codes.py`). Still images
(`mts render`) show the shown phase.

How the emulator treats sequences it does not act on (an emulator choice, not a device fact):
`ESC [` (the Minitel 1B's ANSI-style CSI) is consumed up to its final byte (0x40–0x7E); PRO1/2/3
are consumed with their arguments (§14); any other `ESC x` is consumed as two bytes. A C0 control
byte inside a sequence aborts the sequence and is then executed. Each case logs a warning.

## 10. Per-character vs serial ("zone") attributes [S]. This is the subtle part.

- **Per-character** attributes apply to the next character written:
  - G0 (text): foreground, blink, height, width, inverse.
  - G1 (mosaic): foreground, blink, **background**, disjoint (separated).
- **Serial** attributes (**background colour, conceal, underline** in text mode) are only *latched*.
  They take effect at the next **delimiter**:
  - In text (G0) mode the delimiter is a **space (0x20)**.
  - In mosaic (G1) mode **any G1 character** is a delimiter for background colour.
  - The first space after a serial attribute counts as a delimiter even if nothing changes.
  - **[V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): "Bg: blue red white" took each background at its space, and a
    background change written directly before a letter ("no-space:X") left the letter uncoloured.
- In G1 mode, "lining" means **separated (disjoint) mosaics**. STUM1B says lining is cleared on
  leaving G1 and disjoint on entering it [S]. Every SO or SI enters one set and leaves the other,
  so we read this as **lining and disjoint are both cleared on any SO/SI** [C/D]. Clearing only
  the attribute of the set being entered would show the same result now, but could let a stale
  value come back after a later switch; clearing both cannot.
- **Zones end at the end of a row** [C]. A character on a new row (reached by wrapping, LF, VT,
  BS, HT or CR to another row) has the default background, no conceal and no lining until the
  next delimiter. The *latched* value is not cleared by a row change, only by US, RS and FF, so
  the first delimiter on the new row applies it again [D].
- **A delimiter does not recolour cells already on the screen** [D]. The zone applies to the
  delimiter and to the characters written after it; cells to its right that were written
  earlier keep their background.
- A mosaic is a delimiter, and the zone it starts carries on into text written after SI. G1
  bytes 0x40–0x5F (capitals, §12) are delimiters too [C/D].

**Consequence for the designer:** in a run of text, the background can only change at a space
(or at a mosaic cell). A word cannot start with a new background colour unless the cell before it
is a space or a mosaic. The page model can store a background per cell, but the **validator** must
flag cells whose background change has no preceding delimiter. The **compiler** must place the
`ESC 5x` before that delimiter. The designer should show these warnings live.

## 11. REP (repetition) [S]

`<char> REP <0x40 + n>` repeats the previous character **n more times**. Example: `20 12 4A` gives 11 spaces.
n is the low 6 bits, so at most 63 repeats per REP. Chain REPs for longer runs. This is the main size optimisation.

## 12. Character sets

### G0 (alphanumeric)
ASCII 0x20–0x7E. The keyboard defaults to upper case in Videotex [S]. Lower-case letters display
on Tim's Minitel 1 **[V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session).

**0x5E shows as ↑ [V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): an up arrow, not a caret. The emulator draws ↑, the editor shows ↑, and
typing `^` in the editor enters it; in Unicode, 0x5E maps to U+2191 ↑ and back.

Whether `` \ ` { | } ~ `` (0x5C, 0x60, 0x7B–0x7E) show their ASCII shapes on the Minitel 1 is
**[D]**; the emulator draws ASCII. Test card 2 shows each one, labelled. Avoid them in pages
until it has answered.

### G1 (mosaic / semigraphic) [C]
After SO, bytes 0x20–0x3F and 0x60–0x7F are 2 × 3 block patterns. Bit 0x20 is always set, and the other bits map to blocks:

```
+----+----+
| 01 | 02 |   top
+----+----+
| 04 | 08 |   middle
+----+----+
| 10 | 40 |   bottom   (note: bottom-right is 0x40, not 0x20)
+----+----+
code = 0x20 | sum(bits)      0x20 = empty, 0x7F = full block
```
Cell block heights in pixels are 3/4/3 of the 10 rows [C]. There are 128 forms: 64 joined plus 64 disjoint (separated) [S].
In G1, bytes 0x40–0x5F show the G0 capital letters [C/D].
0x7F in G1 is the full block [C]; in G0 it is DEL (§7).
All 64 joined forms and the separated forms display as drawn above **[V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session).

### G2 via SS2 [S]
Accents are **non-spacing**: `SS2 <accent> <letter>`. For example, é = `19 42 65`.

| SS2 + | Meaning | SS2 + | Meaning |
|------|---------|------|---------|
| 41 | grave ` | 23 | £ |
| 42 | acute ´ | 27 | § |
| 43 | circumflex ^ | 2C | ← |
| 48 | diaeresis ¨ | 2E | → |
| 4B 63 | ç | 2F | ↓ |
| 6A | Œ | 30 | ° |
| 7A | œ | 31 | ± |
| 7B | ß | 38 | ÷ |

On Tim's Minitel 1 **[V]** (`docs/HARDWARE.md`, 2026-12-08 Mac session): the accents (é è à ç ê ë î ô ù û) and £ ° ± ÷ ← → ↓ Œ œ
display. **§ (SS2 27) and ß (SS2 7B) display as `_`**: this Minitel does not have them. The
device profile `m1-telic` (the default) lists them as unsupported, so the emulator draws `_` and
the editor warns.

## 13. Keyboard → server [S, V]

- Printable keys arrive as single 7-bit bytes, upper case by default.
- **Function keys** arrive as `SEP (0x13)` followed by:

| Key | Code | | Key | Code |
|-----|------|-|-----|------|
| Envoi (Send) | 41 | | Annulation (Cancel) | 45 |
| Retour (Back) | 42 | | Sommaire (Index) | 46 |
| Répétition (Repeat) | 43 | | Correction | 47 |
| Guide | 44 | | Suite (Next) | 48 |
| Connexion/Fin | 49 | | | |

Verified on Tim's Minitel [V]: the eight function keys arrive as `13 41` … `13 48` in this order,
and **Connexion/Fin sends `SEP 49` (`13 49`)** as the line drops. Letters and digits arrive as
single bytes (`41 42 43 31 32 33`). The space key is untested.

- Accented characters typed by the user arrive as SS2 sequences.
- The parser must handle sequences split across reads, since at 75 baud a key sequence arrives over 25+ ms.

## 14. Protocol sequences (PRO1/2/3). Optional, probably absent on Minitel 1 [S for 1B, D for Tim's]

- `ESC 39` = PRO1 (one argument), `ESC 3A` = PRO2, `ESC 3B` = PRO3.
- **ENQROM:** `ESC 39 7B`. The reply is `SOH x y z EOT`, where the three bytes are manufacturer, terminal type and software version [S]. Use it with a timeout as the capability probe. No answer means "assume basic Minitel 1".
- **Routing (PRO3):** `ESC 3B <ON 61 | OFF 60> <receiver> <sender>`. Receivers: screen 58, keyboard 59, modem 5A, socket 5B. Senders: screen 50, keyboard 51, modem 52, socket 53 [S]. So local keyboard echo on would be `ESC 3B 61 58 51`. This is inferred from the table, not given as an example in the spec.
- Do not make any core feature depend on these sequences.

## 15. `.vdt` files [C]

A `.vdt` file is simply the raw Videotex byte stream: the exact bytes you would send down the
line. It is the de-facto interchange format (miedit, MiniPavi and image converters all use it). It is a
*stream of commands*, not a grid, so it is lossy for editing (for example it holds no input-field
definitions). To import one, run it through the emulator and read back the resulting screen.

## 16. Gotchas checklist

- [ ] Always re-emit attributes after US/RS/FF.
- [ ] A background change in text needs a delimiter space; validate and warn.
- [ ] Double height/size characters sit on the **lower** row and extend **up** into the row above. They are ignored on rows 0 and 1 [S]. Double width covers the cell to the right.
  - On row 1, double size keeps its double width and drops only the height [D].
  - **Double width at column 40** has no room, so the emulator draws it at normal width (double
    size becomes double height) [D].
  - **Writing over part of a big character** [D]. The bottom-left cell (the *anchor*) holds the
    glyph; the others are *covered*. Writing over a covered cell turns that cell into an ordinary
    cell, and the big glyph is drawn clipped to the cells it still covers. Writing over the
    anchor removes the whole glyph: its covered cells become spaces in its colours. This applies
    to text, mosaics, CAN, DEL and other big characters alike.
- [ ] Writing at column 40 wraps the cursor. Be careful with the last cell of row 24.
- [ ] Our RX input contains our TX. Band-limit before demodulating.
- [ ] Echo typed characters from the server; Correction and Annulation are handled server-side.
- [ ] Windows audio "enhancements", AGC and communications ducking corrupt modem audio. Turn them off.
- [ ] Do not copy code from AGPL/GPL references into this repo unless the licence choice allows it. Read them for behaviour only.

## Sources

- STUM1B online: https://jbellue.github.io/stum1b/
- hxc2001 Minitel audio interface page: https://hxc2001.free.fr/minitel/ (the `pages-perso` URL redirects here)
- 1982 peripheral-interface spec for the original Minitel (relevant to early Minitel 1): https://www.histelfrance.fr/storage/2025/07/1982SpecificationsTechniquesInterfacePeriInformatiqueTerminalMinitel.pdf
- pynitel (Python, AGPL-3.0, reference only): https://github.com/cquest/pynitel
- miedit page editor and emulator (JavaScript, reference only): https://github.com/Zigazou/miedit
- Rust `minitel` crate (STUM1B constants with spec links): https://docs.rs/crate/minitel/latest
- linmodem V.23 constants: https://cgit.osmocom.org/retro-bbs/linmodem/tree/v23.c
- jfdelnero/minitel ("French Minitel terminal code examples", possibly holding the hxc VDT2BMP soft-modem; not yet inspected): https://github.com/jfdelnero/minitel
