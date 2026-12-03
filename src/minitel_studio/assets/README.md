# Package assets

Data files shipped inside the `minitel_studio` package (they end up in the wheel).
Read them with `importlib.resources.files("minitel_studio") / "assets" / NAME`.

- `font_g0.json` (**Phase 1**): an **original** 8 × 10 bitmap font for G0 0x20–0x7E plus
  accent marks, shared by the PNG renderer and the browser. It must be our own design:
  do not copy fonts from pynitel, miedit or any other project (see CLAUDE.md).
