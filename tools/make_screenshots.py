"""Render the test pages and the demo to docs/screenshots/ (grey, scale 2).

    python tools/make_screenshots.py

tests/test_pages.py checks that the committed PNGs still match what the emulator draws, so
re-run this after any change to the interpreter, renderer or font, then look at the images.
"""

from pathlib import Path

from minitel_studio.demo import demo_page
from minitel_studio.emulator.interpreter import emulate
from minitel_studio.emulator.render import render_png

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data"
SHOTS = ROOT / "docs" / "screenshots"
WITH_ROW0 = {"cursor"}  # pages that write on the status row
SCALE = 2


def screenshots() -> dict[str, bytes]:
    """File name -> PNG bytes, for every screenshot."""
    out = {}
    for page in sorted(DATA.glob("*.vdt")):
        screen = emulate(page.read_bytes())
        out[f"{page.stem}.png"] = render_png(screen, scale=SCALE, show_row0=page.stem in WITH_ROW0)
    demo = emulate(demo_page())
    out["demo.png"] = render_png(demo, scale=SCALE)
    out["demo_colour.png"] = render_png(demo, scale=SCALE, grey=False)
    return out


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    for name, png in screenshots().items():
        (SHOTS / name).write_bytes(png)
        print(f"wrote docs/screenshots/{name}")


if __name__ == "__main__":
    main()
