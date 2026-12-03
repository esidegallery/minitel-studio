"""Software V.23 modem (numpy).

Responsibilities (ARCHITECTURE.md §4.4):

- ``uart.py``: byte ↔ 7E1 bit frames with parity checking.
- ``modulator.py``: phase-continuous FSK with a fractional bit clock (1200 baud down,
  1300/2100 Hz).
- ``preamble.py``: the answer sequence (2100 Hz → silence → 1300 Hz), timings from config.
- ``demodulator.py``: band-limit, I/Q mix, phase discriminator, bit slicer and UART state
  machine, for both the 75-baud (live) and 1200-baud (WAV decoding, loopback) channels.
  Also reports carrier present/lost and signal level.
- ``wavio.py``: mono WAV read/write through the stdlib ``wave`` module, with resampling.

Implemented in **Phase 2** (modem + WAV).
"""
