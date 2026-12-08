"""Page source model and compiler.

Responsibilities (ARCHITECTURE.md §4.3):

- ``model.py``: ``Page``: 24 × 40 of the emulator's ``Cell``, with regions (stored, not yet
  used) and metadata. Edits follow the emulator's placement rules.
- ``io.py``: load and save ``.mtp.json`` (schema in ARCHITECTURE.md §5), strictly validated.
- ``compiler.py``: ``Page`` → Videotex bytes, exact rather than small for now (REP for runs,
  only changed attributes, serial attributes before their delimiter), with a warning for each
  cell that cannot be reproduced.

Still to come (roadmap, ARCHITECTURE.md §9): size optimisation, ``.vdt`` import, region checks.
"""
