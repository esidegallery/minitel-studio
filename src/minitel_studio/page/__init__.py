"""Page source model and compiler.

Responsibilities (ARCHITECTURE.md §4.3):

- ``model.py``: ``Cell`` and ``Page`` (24 × 40 cells, input/output regions, metadata).
- ``io.py``: load and save ``.mtp.json`` (schema in ARCHITECTURE.md §5).
- ``compiler.py``: ``Page`` → Videotex bytes, minimising size (REP, US jumps, only
  changed attributes, serial attributes placed before delimiters).
- ``validator.py``: structured warnings (missing delimiters, double height on row 1,
  overlapping regions, pages that take too long to send, ...).
- ``importer.py``: ``.vdt`` → ``Page`` by way of the emulator.

Implemented in **Phase 4** (page model + compiler).
"""
