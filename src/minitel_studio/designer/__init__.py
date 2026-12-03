"""The web designer: an aiohttp app serving a plain HTML/CSS/JS front end and a JSON API.

Responsibilities (ARCHITECTURE.md §4.7):

- ``mts designer`` serves ``static/`` and the API (pages, compile, preview, import-vdt,
  export, send, font) on http://127.0.0.1:8370.
- ``static/``: ES modules with no build step, no npm and no CDN. The grid renderer is
  shared with the virtual Minitel.

Foundation (renderer, text tool, palettes, save/load, preview, send) in **Phase 6**;
drawing tools (mosaic brush, shapes, fill, selection, regions, undo, warnings) in **Phase 7**.
"""
