"""The web designer: an aiohttp app serving a plain HTML/CSS/JS editor and a JSON API.

- ``server.py``: ``mts designer``. Serves ``static/`` and the API (pages, compile, export,
  the Virtual Minitel stream, send to Minitel) on http://127.0.0.1:8370.
- ``spec.py``: ``/api/spec``, everything the browser needs (font, colours, mosaic layout, page
  format) built from the Python sources, so the JavaScript holds no protocol numbers.
- ``static/``: ES modules with no build step, no npm and no CDN. ``renderer.js`` draws both the
  editor canvas and the Virtual Minitel; ``model.js`` holds the page and its editing rules;
  ``editor.js`` is the UI. ``tests/test_designer_js.py`` checks both against Python.
"""
