"""Write the example pages in ``pages/`` (run from the repo root: ``python tools/make_example_pages.py``).

``welcome.mtp.json`` uses what the MVP editor can make: a double-size title, text in colours with
background bands that start at a space, and a mosaic drawing done pixel by pixel.
"""

import math
from pathlib import Path

from minitel_studio.page.io import save
from minitel_studio.page.model import Page
from minitel_studio.videotex.codes import Colour, Size

PAGES = Path(__file__).resolve().parents[1] / "pages"


def welcome() -> Page:
    page = Page(name="welcome")
    # Title: double size, anchored on row 3 so it fills rows 2-3.
    page.set_text(3, 7, "MINITEL STUDIO", fg=Colour.WHITE, size=Size.DOUBLE)
    page.set_text(5, 9, "a page editor for 3615", fg=Colour.CYAN)

    # A sun over the sea, drawn with mosaic pixels (80 x 72 grid).
    cx, cy, radius = 40, 30, 9
    for y in range(18, 43):
        for x in range(24, 57):
            if math.hypot((x - cx) * 1.0, (y - cy) * 1.5) <= radius:
                page.set_mosaic_pixel(x, y, True, fg=Colour.YELLOW)
    for y in range(43, 52):
        for x in range(0, 80):
            if (x + 2 * (y // 2)) % 6 < 4 or y > 46:
                page.set_mosaic_pixel(x, y, True, fg=Colour.BLUE)
    for i, angle in enumerate(range(0, 360, 30)):
        for r in range(12, 15 + i % 2):
            x = round(cx + r * math.cos(math.radians(angle)))
            y = round(cy + r / 1.5 * math.sin(math.radians(angle)))
            if 0 <= y < 43:
                page.set_mosaic_pixel(x, y, True, fg=Colour.YELLOW)

    # Text with background bands: each band starts at a space in its colour (PROTOCOL.md §10).
    page.set_text(19, 4, " Bienvenue sur le Minitel ! ", fg=Colour.BLACK, bg=Colour.YELLOW)
    page.set_text(21, 3, "Draw with the mosaic brush, type text,", fg=Colour.WHITE)
    page.set_text(22, 3, "then press", fg=Colour.WHITE)
    page.set_text(22, 13, " Send to Minitel ", fg=Colour.WHITE, bg=Colour.RED)
    page.set_text(24, 1, " Connexion/Fin ", fg=Colour.BLACK, bg=Colour.WHITE)
    page.set_text(24, 16, " to start or stop", fg=Colour.GREEN)
    return page


def main() -> None:
    PAGES.mkdir(exist_ok=True)
    for page in (welcome(),):
        path = PAGES / f"{page.name}.mtp.json"
        save(page, path)
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
