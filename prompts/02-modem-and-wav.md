# Phase 2: V.23 software modem and WAV tools (first hardware milestone)

Before running this, put the two hxc2001 test WAVs, and any recordings you made of the Minitel,
in `tests/fixtures/private/`. That folder is git-ignored, and Claude Code cannot download from that site.
Name your recordings descriptively, for example `minitel_keys_ENVOI_ABC_48k.wav`.

---

Read `CLAUDE.md`, `docs/ARCHITECTURE.md` §4.4 and `docs/PROTOCOL.md` §2–§4. Build the modem in
`minitel_studio/modem/` with numpy. Plan mode first: explain your demodulator design (filtering, I/Q
discriminator vs matched filters, bit timing recovery), why it suits the narrow 60 Hz tone spacing on
the 75-baud channel, and the trade-offs, before coding.

## Deliverables

### `uart.py`
7E1 framing in both directions:
- `frame(byte) -> bits` (start 0, 7 data bits LSB-first, even parity, stop 1);
- a receiver state machine that finds the start-bit edge, samples mid-bit, checks parity and stop, and reports errors.

### `modulator.py`
- A phase-continuous NCO with a fractional bit clock that works at 44.1 kHz and 48 kHz.
- Channel presets `DOWN_1200` (1300/2100) and `UP_75` (390/450). The 75-baud one is needed for loopback tests and the virtual Minitel.
- `idle(seconds)` (mark), `tone(freq, s)`, `silence(s)`, `push(bytes)`.
- A short raised-cosine fade on start and stop.
- Output float32, level set in dBFS.

### `preamble.py`
The answer sequence from PROTOCOL.md §4, built from config values.

### `demodulator.py`
A streaming `Demodulator(channel, rate)` with `process(samples) -> list[Event]`, where events are
`Byte(value, parity_ok)`, `CarrierUp(level_db)`, `CarrierDown` and `FramingError`.
- Band-limit to the channel. For the 75-baud channel, the 1300/2100 Hz TX must be rejected by at least 40 dB.
- Discriminate, slice, and recover bit timing from each start bit.
- Carrier detection with hysteresis.
- It must work on arbitrary block sizes (streaming) and give the same result as one big block.

### `wavio.py`
Read and write mono 16-bit WAV (stdlib `wave`), mix stereo down, and resample with numpy linear or polyphase interpolation if the rate differs.

### `analysis.py`
`analyse(samples, rate)` returns a timeline of dominant tones with start/end times and levels.
Use it to **measure the answer preamble in the hxc fixture WAVs**: 2100 Hz duration, silence, the
1300 Hz lead-in before the first start bit. Put the measured values in PROTOCOL.md §4 (with a new
tag [M]) and make them the defaults in config.

## CLI
- `mts analyse in.wav`: prints the tone timeline.
- `mts decode in.wav [--baud 1200|75] [--channel auto]`:
  - demodulates and prints a hex dump;
  - feeds 1200-baud output into the Phase 1 emulator and writes `in.png` (decoded screen);
  - feeds 75-baud output into `KeyboardParser` and prints events.
- `mts wav FILE(.vdt) -o out.wav [--no-preamble] [--level -6]`: preamble, then a short mark, then data, then 1 s of mark.
- `mts play FILE(.vdt)` (lazy sounddevice): plays the same signal live on the configured output device.
- Also add a built-in test page generator `mts wav --test-page -o test.wav` that makes a page with the
  text "MINITEL STUDIO", the 8 grey levels as labelled bars, and a mosaic pattern, using the Phase 1 Builder.

## Tests
- UART round trip for all 128 values.
- Loopback for both channels: random bytes → modulate → demodulate → identical bytes, under:
  - white noise down to a documented SNR threshold;
  - ±1 % sample-rate mismatch;
  - −30…0 dBFS levels;
  - block sizes 1…4096;
  - **the 1200-baud TX mixed into the 75-baud RX at +20 dB** (the echo case).
- The fixtures (skipped if absent) must show:
  - both hxc WAVs decode with zero parity errors after the preamble;
  - the emulator screenshot is a sensible page (look at it and describe it);
  - my keystroke recordings decode to the keys I pressed.

## Acceptance
I can run `mts wav --test-page -o test.wav`, play it into the Minitel, press Connexion/Fin, and see
the page. Write the exact steps for doing that on Windows into the PR description, and add a row
to `docs/HARDWARE.md`. Branch `phase-2-modem`.
