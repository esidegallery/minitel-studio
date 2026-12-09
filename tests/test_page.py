"""page.model, page.io and page.compiler, including the emulate(compile(page)) round trip."""

import json
import random
from pathlib import Path

import pytest
from pagegen import fix_zones, random_page

from minitel_studio import cli
from minitel_studio.emulator.cell import BLANK, MODE_COVERED, MODE_MOSAIC, MODE_TEXT, Cell
from minitel_studio.emulator.interpreter import ERROR_GLYPH, emulate
from minitel_studio.page.compiler import compile_page, write_order
from minitel_studio.page.io import PageFormatError, dumps, load, loads, page_to_dict, save
from minitel_studio.page.model import Page, mosaic_char
from minitel_studio.emulator.render import render_rgb
from minitel_studio.videotex.codes import C0, CELL_HEIGHT, CELL_WIDTH, FIRST_ROW, Attr, Colour, Size
from minitel_studio.videotex.profiles import DEFAULT_PROFILE, DeviceProfile

ROUND_TRIP_PAGES = 2000
CHUNK = 250


# A Minitel with every character in our tables, so the round trip covers § and ß too. Tim's
# m1-telic shows "_" for those (PROTOCOL.md §12 [V]); see test_unsupported_characters_warn.
EVERY_CHAR = DeviceProfile("every-char", "test: nothing missing", frozenset(), "_")


def round_trip(page: Page, profile: DeviceProfile = EVERY_CHAR) -> Page:
    return Page.from_screen(emulate(compile_page(page, profile).data, profile))


# --- model -------------------------------------------------------------------------------------


def test_new_page_is_blank() -> None:
    page = Page()
    assert len(page.grid) == 24 and all(len(r) == 40 for r in page.grid)
    assert page[1, 1] == BLANK and page[24, 40] == BLANK
    assert page.regions == [] and page.clear and not page.cursor


@pytest.mark.parametrize("pos", [(0, 1), (25, 1), (1, 0), (1, 41)])
def test_bounds(pos: tuple[int, int]) -> None:
    with pytest.raises(IndexError):
        Page()[pos]


def test_set_text_and_returned_column() -> None:
    page = Page()
    assert page.set_text(3, 5, "Hé!", fg=Colour.RED) == 8
    assert [page[3, c].ch for c in (5, 6, 7)] == ["H", "é", "!"]
    assert page[3, 6].fg == Colour.RED
    assert page.set_text(3, 39, "abc") == 41  # stops at the end of the row
    assert page[3, 40].ch == "b" and page[4, 1] == BLANK


def test_set_text_double_width_advances_two() -> None:
    page = Page()
    assert page.set_text(5, 1, "AB", size=Size.DOUBLE_WIDTH) == 5
    assert page[5, 2].mode == MODE_COVERED and page[5, 3].ch == "B"


def test_set_cell_fits_sizes_like_the_minitel() -> None:
    page = Page()
    assert page.set_cell(1, 5, Cell("A", size=Size.DOUBLE)).size == Size.DOUBLE_WIDTH
    assert page.set_cell(5, 40, Cell("B", size=Size.DOUBLE)).size == Size.DOUBLE_HEIGHT
    assert page.set_cell(5, 3, Cell(mosaic_char(1), MODE_MOSAIC, size=Size.DOUBLE)).size == Size.NORMAL


def test_set_cell_follows_overwrite_rules() -> None:
    page = Page()
    page.set_cell(5, 5, Cell("A", size=Size.DOUBLE))
    assert page[4, 5].mode == MODE_COVERED
    page.set_cell(4, 5, Cell("x"))  # clips the big character
    assert page[4, 5].ch == "x" and page[5, 5].is_anchor
    page.set_cell(5, 5, Cell("y"))  # removes it
    assert page[4, 6] == Cell(" ") and page[5, 6] == Cell(" ")


def test_mosaic_pixels() -> None:
    page = Page()
    page.set_mosaic_pixel(0, 0, True)  # top-left block of (1, 1)
    page.set_mosaic_pixel(3, 5, True)  # bottom-right block of (2, 2)
    assert page[1, 1] == Cell(mosaic_char(0b000001), MODE_MOSAIC)
    assert page[2, 2].ch == mosaic_char(0b100000) == "`"
    page.set_mosaic_pixel(0, 0, False)
    assert page[1, 1] == Cell(mosaic_char(0), MODE_MOSAIC)
    page.set_mosaic_pixel(79, 71, True, fg=Colour.RED, bg=Colour.BLUE)
    assert page[24, 40] == Cell(mosaic_char(0b100000), MODE_MOSAIC, Colour.RED, Colour.BLUE)
    with pytest.raises(IndexError):
        page.set_mosaic_pixel(80, 0, True)


def test_mosaic_pixel_on_text_keeps_colours_and_off_does_nothing() -> None:
    page = Page()
    page.set_text(1, 1, "A", fg=Colour.GREEN, bg=Colour.BLUE)
    page.set_mosaic_pixel(0, 0, False)
    assert page[1, 1].ch == "A"
    page.set_mosaic_pixel(0, 0, True)
    assert page[1, 1] == Cell(mosaic_char(1), MODE_MOSAIC, Colour.GREEN, Colour.BLUE)


def test_blink_round_trip_through_compiler_and_emulator() -> None:
    """Blink on text, on a double-size character and on brushed mosaics: the compiler sends
    ESC 48 / ESC 49 (PROTOCOL.md §9) and the emulator puts blink back on exactly those cells."""
    page = Page()
    col = page.set_text(3, 1, "Blink", blink=True)
    page.set_text(3, col, "Steady")  # straight after: no US in between, so ESC 49 is needed
    page.set_text(8, 1, "BIG", blink=True, size=Size.DOUBLE)
    for x in range(6):
        page.set_mosaic_pixel(x, 30, True, fg=Colour.WHITE, blink=True)  # the brush with Blink on
    page.set_mosaic_pixel(20, 30, True, fg=Colour.WHITE)
    data = compile_page(page).data
    assert bytes([C0.ESC, Attr.BLINK_ON]) in data
    assert bytes([C0.ESC, Attr.BLINK_OFF]) in data
    back = round_trip(page)
    assert back.same_cells(page)
    assert [back[3, c].blink for c in range(1, 7)] == [True] * 5 + [False]
    assert back[8, 1].blink and back[8, 1].size == Size.DOUBLE
    assert all(back[11, c].blink and back[11, c].mode == MODE_MOSAIC for c in range(1, 4))
    assert not back[11, 11].blink
    # Turning a pixel on with blink unset keeps the cell's blink.
    page.set_mosaic_pixel(1, 31, True)
    assert page[11, 1].blink


def test_blinking_cells_hide_in_the_other_phase() -> None:
    page = Page()
    page.set_text(3, 1, "B", blink=True)
    page.set_text(3, 3, "S")
    screen = page.to_screen()
    width, _, shown = render_rgb(screen)
    _, _, hidden = render_rgb(screen, blink_hidden=True)

    def cell_pixels(rgb: bytes, row: int, col: int) -> bytes:
        top = (row - FIRST_ROW) * CELL_HEIGHT
        x0 = (col - 1) * CELL_WIDTH
        return b"".join(rgb[((top + y) * width + x0) * 3 : ((top + y) * width + x0 + CELL_WIDTH) * 3]
                        for y in range(CELL_HEIGHT))

    assert cell_pixels(shown, 3, 1) != cell_pixels(hidden, 3, 1)
    assert set(cell_pixels(hidden, 3, 1)) == {0}  # only the black background is left
    assert cell_pixels(shown, 3, 3) == cell_pixels(hidden, 3, 3)  # steady cells do not change


def test_clear_and_screen_conversion() -> None:
    page = Page()
    page.set_text(24, 40, "Z")
    screen = page.to_screen()
    assert screen[24, 40].ch == "Z" and screen[0, 1] == BLANK
    assert Page.from_screen(screen).same_cells(page)
    page.clear_all()
    assert page.same_cells(Page())


# --- io ----------------------------------------------------------------------------------------


def sample_page() -> Page:
    page = Page(name="sample", meta={"notes": "x"}, cursor=True)
    page.set_text(2, 3, "Café £", fg=Colour.YELLOW)
    page.set_cell(3, 1, Cell(" ", bg=Colour.BLUE, underline=True))
    page.set_text(3, 2, "Lined", bg=Colour.BLUE, underline=True, blink=True, inverse=True)
    page.set_cell(6, 10, Cell("A", size=Size.DOUBLE))
    page.set_cell(5, 10, Cell("x"))
    page.set_mosaic_pixel(10, 30, True, fg=Colour.RED)
    page.set_cell(12, 1, Cell(mosaic_char(63), MODE_MOSAIC, underline=True, conceal=True))
    page.set_cell(13, 1, Cell(ERROR_GLYPH))
    return page


def test_io_round_trip_and_stable_text(tmp_path: Path) -> None:
    page = sample_page()
    path = tmp_path / "sample.mtp.json"
    save(page, path)
    text = path.read_text(encoding="utf-8")
    again = load(path)
    assert again == page
    assert dumps(again) == text
    assert path.read_bytes().count(b"\r") == 0


def test_io_layout_is_one_string_per_row() -> None:
    data = json.loads(dumps(sample_page()))
    assert data["format"] == "minitel-page" and data["version"] == 1
    assert set(data["layers"]) == {"text", "mode", "fg", "bg", "flags"}
    for rows in data["layers"].values():
        assert len(rows) == 24 and all(len(r) == 40 for r in rows)
    assert data["layers"]["text"][1][2:8] == "Café £"
    assert data["layers"]["mode"][5][9] == "t" and data["layers"]["mode"][4][10] == "_"
    assert data["page"] == {"cursor": True, "clear": True}
    assert "\n    " in dumps(sample_page())  # one row per line, for readable diffs


def test_random_pages_survive_io() -> None:
    for seed in range(30):
        page = random_page(random.Random(seed))
        assert loads(dumps(page)) == page


def _corrupt(change) -> str:
    data = page_to_dict(sample_page())
    change(data)
    return json.dumps(data)


def _set_char(layer: str, row: int, col: int, ch: str):
    def change(data):
        s = data["layers"][layer][row - 1]
        data["layers"][layer][row - 1] = s[: col - 1] + ch + s[col:]
    return change


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(format="other"), "format"),
        (lambda d: d.update(version=2), "version"),
        (lambda d: d.update(extra=1), "unknown keys"),
        (lambda d: d["layers"].pop("fg"), "layers"),
        (lambda d: d["layers"]["fg"].pop(), "list of 24"),
        (lambda d: d["layers"]["bg"].__setitem__(0, "0" * 39), "40 characters"),
        (_set_char("mode", 1, 1, "x"), "row 1, column 1"),
        (_set_char("fg", 1, 2, "9"), "colour"),
        (_set_char("flags", 1, 3, "~"), "flag"),
        (_set_char("text", 1, 4, "€"), "cannot be shown"),
        (_set_char("mode", 2, 3, "m"), "mosaic"),  # "C" is not a mosaic character
        (_set_char("flags", 6, 10, "0"), "covered cell without"),  # anchor made normal
        (_set_char("flags", 1, 1, chr(0x30 + 16)), "does not fit"),  # tall on row 1
        (lambda d: d["page"].update(cursor="yes"), "true or false"),
        (lambda d: d.update(regions={}), "regions"),
    ],
)
def test_io_rejects_bad_pages(change, message: str) -> None:
    with pytest.raises(PageFormatError, match=message):
        loads(_corrupt(change))


def test_io_rejects_bad_json() -> None:
    with pytest.raises(PageFormatError, match="JSON"):
        loads("{nope")


# --- compiler ----------------------------------------------------------------------------------


def test_golden_text_and_rep() -> None:
    page = Page()
    page.set_text(2, 3, "Hello", fg=Colour.YELLOW)
    page.set_text(5, 1, "-" * 10)
    result = compile_page(page)
    assert result.data == bytes.fromhex(
        "0c 14"            # FF, Coff
        "1f 42 43 1b 43"   # US row 2 col 3, yellow
        "48 65 6c 6c 6f"   # Hello
        "1f 45 41 2d 12 49"  # US row 5 col 1 (attributes reset), '-', REP 9
    )
    assert result.size == 18 and result.seconds_at_1200 == pytest.approx(0.15)
    assert result.warnings == []


def test_golden_zone_mosaic_and_double_size() -> None:
    page = Page(cursor=True)
    page.set_cell(3, 1, Cell(" ", bg=Colour.BLUE))
    page.set_text(3, 2, "AB", bg=Colour.BLUE)
    page.set_cell(4, 10, Cell(mosaic_char(63), MODE_MOSAIC, fg=Colour.RED, underline=True))
    page.set_cell(6, 5, Cell("X", size=Size.DOUBLE))
    result = compile_page(page)
    assert result.data == bytes.fromhex(
        "0c 14"
        "1f 43 41 1b 54 20 41 42"      # US 3,1; bg blue latched; space (delimiter); AB
        "1f 44 4a 0e 1b 41 1b 5a 7f"   # US 4,10; SO; red; separated; full block
        "1f 46 45 1b 4f 58"            # US 6,5; double size; X (covers 5,5 5,6 6,6)
        "11"                           # Con
    )
    assert result.warnings == []


def test_background_without_delimiter_warns_with_position() -> None:
    page = Page()
    page.set_text(2, 2, "AB", bg=Colour.BLUE)
    result = compile_page(page)
    assert [(w.row, w.col) for w in result.warnings] == [(2, 2), (2, 3)]
    assert "space" in str(result.warnings[0]) and "row 2, column 2" in str(result.warnings[0])
    shown = round_trip(page)
    assert shown[2, 2] == Cell("A")  # the nearest valid result: default background


def test_no_clear_page_starts_with_a_us() -> None:
    page = Page(clear=False)
    page.set_text(1, 1, "A")
    assert compile_page(page).data == b"\x14\x1f\x41\x41A"


def test_blank_page() -> None:
    assert compile_page(Page()).data == b"\x0c\x14"


def test_clipped_tall_character_is_written_before_the_clip() -> None:
    page = Page()
    page.set_cell(5, 5, Cell("A", size=Size.DOUBLE_HEIGHT))
    page.set_cell(4, 5, Cell("x"))
    order = write_order(page)
    assert order.index((5, 5)) < order.index((4, 5))
    assert round_trip(page).same_cells(page)


def test_zone_survives_a_wrap_after_a_wide_character() -> None:
    page = Page()
    page.set_cell(7, 30, Cell(" ", bg=Colour.BLUE))
    page.set_cell(7, 39, Cell("W", bg=Colour.BLUE, size=Size.DOUBLE_WIDTH))
    page.set_cell(7, 40, Cell("z", bg=Colour.BLUE))  # clips W; reached after the wrap
    fix_zones(page)
    result = compile_page(page)
    assert result.warnings == []
    assert round_trip(page).same_cells(page)


@pytest.mark.parametrize("start", range(0, ROUND_TRIP_PAGES, CHUNK))
def test_round_trip_random_pages(start: int) -> None:
    """emulate(compile(page)) == page for thousands of random valid pages."""
    for seed in range(start, start + CHUNK):
        page = random_page(random.Random(seed))
        result = compile_page(page, EVERY_CHAR)
        assert result.warnings == [], f"seed {seed}"
        assert round_trip(page).same_cells(page), f"seed {seed}"


def test_unsupported_characters_warn() -> None:
    """m1-telic lacks § and ß: the emulator shows "_" and the compiler says why (§12 [V])."""
    page = Page()
    page.set_text(3, 2, "a§bßcœ")
    result = compile_page(page)
    assert DEFAULT_PROFILE.name == "m1-telic"
    assert [(w.row, w.col) for w in result.warnings] == [(3, 3), (3, 5)]
    assert all("not on this Minitel (m1-telic): it shows as _" in w.message
               for w in result.warnings)
    shown = round_trip(page, DEFAULT_PROFILE)
    assert "".join(shown[3, c].ch for c in range(2, 8)) == "a_b_cœ"
    assert compile_page(page, EVERY_CHAR).warnings == []


def test_caret_loads_as_up_arrow() -> None:
    """0x5E shows as ↑ (§12 [V]): a page file holding "^" loads as "↑" and compiles to 0x5E."""
    page = Page()
    page.set_text(2, 2, "↑")
    data = page_to_dict(page)
    data["layers"]["text"][1] = data["layers"]["text"][1].replace("↑", "^")
    loaded = loads(json.dumps(data))
    assert loaded[2, 2].ch == "↑"
    assert b"^" in compile_page(loaded).data
    assert round_trip(loaded).same_cells(loaded)


# --- CLI ---------------------------------------------------------------------------------------


def test_cli_compile_and_render(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = tmp_path / "p.mtp.json"
    save(sample_page(), src)
    assert cli.main(["compile", str(src)]) == cli.EXIT_OK
    vdt = tmp_path / "p.vdt"
    assert vdt.read_bytes() == compile_page(load(src)).data
    assert "bytes" in capsys.readouterr().err
    assert cli.main(["render", str(src)]) == cli.EXIT_OK
    assert (tmp_path / "p.png").exists()


def test_cli_compile_reports_warnings(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    page = Page()
    page.set_text(2, 2, "A", bg=Colour.BLUE)
    src = tmp_path / "w.mtp.json"
    save(page, src)
    assert cli.main(["compile", str(src), "-o", str(tmp_path / "o.vdt")]) == cli.EXIT_OK
    assert "warning: row 2, column 2" in capsys.readouterr().err


def test_cli_compile_needs_a_page(tmp_path: Path) -> None:
    assert cli.main(["compile", str(tmp_path / "x.vdt")]) == cli.EXIT_USAGE


def test_mode_text_constant() -> None:
    assert MODE_TEXT == "t"
