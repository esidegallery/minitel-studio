"""Videotex protocol vocabulary (standard library only).

Responsibilities (ARCHITECTURE.md §4.1):

- ``codes.py``: named constants for every byte in docs/PROTOCOL.md (C0 controls, ESC
  attributes, SEP function keys, the SS2/G2 table, PRO sequences). Protocol constants live
  **only** here; no magic numbers anywhere else in the code base.
- ``builder.py``: a fluent byte builder, e.g.
  ``B().clear().pos(1, 1).fg(WHITE).text("HELLO").mosaic(0b111111).rep(10).bytes()``,
  mapping Unicode text to G0/G2 (é → SS2 42 65).
- ``keyboard.py``: an incremental parser for bytes coming *from* the Minitel, producing
  events (``Char``, ``Key.ENVOI``, ``Accented``, ``Unknown``) and tolerating sequences split
  across reads.
- ``charsets.py``: the G1 bit ↔ 2 × 3 block mapping and the G2 tables.

Implemented in **Phase 1** (Videotex core + emulator).
"""
