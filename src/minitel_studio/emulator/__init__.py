"""Videotex interpreter: bytes in, screen out (standard library only).

Responsibilities (ARCHITECTURE.md §4.2):

- ``Screen``: 25 × 40 ``Cell`` objects plus cursor and current attribute state. The
  ``Cell`` type is shared with the designer's ``Page``, so a page preview is always
  ``emulate(compile(page))``.
- ``Interpreter.feed(bytes)``: C0 controls, US addressing, ESC attributes, serial/zone
  attribute rules with delimiters, REP, SO/SI, SS2, double size and wrap.
- ``render_text(screen)``: a Unicode dump, with mosaics as sextant characters.
- ``render_png(screen, scale, grey=True)``: a minimal stdlib PNG writer using the shared
  bitmap font in ``minitel_studio/assets``.

Implemented in **Phase 1** (Videotex core + emulator).
"""
