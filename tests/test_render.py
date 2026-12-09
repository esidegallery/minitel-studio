"""emulator.render and emulator.png: sizes, pixels and text output."""

from pathlib import Path

import pytest

from minitel_studio.emulator.interpreter import emulate
from minitel_studio.emulator.png import decode_png_rgb, encode_png
from minitel_studio.emulator.render import COLOUR_RGB, grey_rgb, render_png, render_text
from minitel_studio.emulator.screen import Screen
from minitel_studio.videotex.builder import B
from minitel_studio.videotex.codes import CELL_HEIGHT, CELL_WIDTH, UNDERLINE_ROW, Colour, Size

WHITE, BLACK = (255, 255, 255), (0, 0, 0)


class Image:
    """A decoded scale-1 render, addressed by screen cell and pixel within the cell."""

    def __init__(self, data: B | bytes, **kwargs) -> None:
        raw = data.bytes() if isinstance(data, B) else data
        self.screen = emulate(raw)
        self.width, self.height, self.rgb = decode_png_rgb(render_png(self.screen, scale=1, **kwargs))

    def px(self, row: int, col: int, x: int, y: int) -> tuple[int, int, int]:
        gx = (col - 1) * CELL_WIDTH + x
        gy = (row - 1) * CELL_HEIGHT + y
        i = (gy * self.width + gx) * 3
        return tuple(self.rgb[i : i + 3])

    def cell(self, row: int, col: int) -> set[tuple[int, int, int]]:
        return {self.px(row, col, x, y) for y in range(CELL_HEIGHT) for x in range(CELL_WIDTH)}


def test_png_round_trip() -> None:
    rgb = bytes(range(2 * 3 * 3))
    assert decode_png_rgb(encode_png(3, 2, rgb)) == (3, 2, rgb)


def test_png_size() -> None:
    w, h, _ = decode_png_rgb(render_png(Screen(), scale=1))
    assert (w, h) == (320, 240)
    w, h, _ = decode_png_rgb(render_png(Screen(), scale=2, show_row0=True))
    assert (w, h) == (640, 500)


def test_bad_scale() -> None:
    with pytest.raises(ValueError):
        render_png(Screen(), scale=0)


def test_render_png_writes_file(tmp_path: Path) -> None:
    out = tmp_path / "a" / "b.png"
    data = render_png(Screen(), out)
    assert out.read_bytes() == data and data.startswith(b"\x89PNG")


def test_grey_levels() -> None:
    assert grey_rgb(Colour.BLUE) == (102, 102, 102) and grey_rgb(Colour.WHITE) == WHITE
    img = Image(B().bg(Colour.BLUE).text(" "))
    assert img.cell(1, 1) == {(102, 102, 102)}
    img = Image(B().bg(Colour.BLUE).text(" "), grey=False)
    assert img.cell(1, 1) == {COLOUR_RGB[Colour.BLUE]}


def test_full_block_fills_the_cell() -> None:
    assert Image(B().mosaic(0b111111)).cell(1, 1) == {WHITE}


def test_mosaic_blocks_are_4_wide_and_3_4_3_tall() -> None:
    img = Image(B().mosaic(0b100000))  # bottom-right only (bit 0x40)
    for y in range(CELL_HEIGHT):
        for x in range(CELL_WIDTH):
            expected = WHITE if (x >= 4 and y >= 7) else BLACK
            assert img.px(1, 1, x, y) == expected, (x, y)
    img = Image(B().mosaic(0b000100))  # middle-left: rows 3-6
    assert [img.px(1, 1, 0, y) == WHITE for y in range(CELL_HEIGHT)] == [
        False, False, False, True, True, True, True, False, False, False,
    ]


def test_separated_mosaics_have_a_gap() -> None:
    img = Image(B().g1().separated().mosaic(0b111111))
    assert img.px(1, 1, 0, 0) == WHITE
    assert img.px(1, 1, 3, 0) == BLACK and img.px(1, 1, 7, 0) == BLACK  # gap on the right
    assert img.px(1, 1, 0, 2) == BLACK and img.px(1, 1, 0, 6) == BLACK  # gap below
    assert img.px(1, 1, 0, 3) == WHITE


def test_text_glyph_has_ink() -> None:
    img = Image(B().text("A"))
    assert img.cell(1, 1) == {WHITE, BLACK}


def test_inverse_swaps_colours() -> None:
    img = Image(B().inverse().text("A"))
    assert img.px(1, 1, 7, 0) == WHITE and BLACK in img.cell(1, 1)


def test_underline_sits_below_the_letters() -> None:
    """PROTOCOL.md §9 [V]: a solid line the full cell width, one row below the baseline, with a
    dark row under it so it does not merge into the next text row (as in the device photo)."""
    img = Image(B().underline().text(" A"))
    assert all(img.px(1, 2, x, UNDERLINE_ROW) == WHITE for x in range(CELL_WIDTH))
    assert UNDERLINE_ROW == CELL_HEIGHT - 2
    assert all(img.px(1, 2, x, CELL_HEIGHT - 1) == BLACK for x in range(CELL_WIDTH))
    assert img.px(1, 2, 0, UNDERLINE_ROW - 1) == BLACK


def test_conceal_hides_the_glyph_until_revealed() -> None:
    hidden = B().bg(Colour.BLUE).conceal().text(" A")
    assert Image(hidden).cell(1, 2) == {(102, 102, 102)}
    revealed = hidden.raw(b"\x1b\x23\x20\x5f")
    assert WHITE in Image(revealed).cell(1, 2)


def test_double_height_spans_two_rows() -> None:
    img = Image(B().pos(5, 5).size(Size.DOUBLE_HEIGHT).text("A"))
    assert WHITE in img.cell(4, 5) and WHITE in img.cell(5, 5)


def test_double_width_spans_two_columns() -> None:
    img = Image(B().pos(5, 5).size(Size.DOUBLE_WIDTH).text("M"))
    assert WHITE in img.cell(5, 5) and WHITE in img.cell(5, 6)


def test_overwritten_covered_cell_clips_the_big_glyph() -> None:
    # PROTOCOL.md §16 note [D]: the top half goes, the bottom half stays.
    img = Image(B().pos(5, 5).size(Size.DOUBLE_HEIGHT).text("A").pos(4, 5).text(" "))
    assert img.cell(4, 5) == {BLACK} and WHITE in img.cell(5, 5)


def test_overwritten_anchor_removes_the_big_glyph() -> None:
    img = Image(B().pos(5, 5).size(Size.DOUBLE).text("A").pos(5, 5).text(" "))
    for r, c in [(4, 5), (4, 6), (5, 5), (5, 6)]:
        assert img.cell(r, c) == {BLACK}


def test_render_text_with_sextants() -> None:
    s = emulate(B().text("Hi").mosaic(0b000001).mosaic(0b111111).bytes())
    lines = render_text(s).split("\n")
    assert len(lines) == 24
    assert lines[0].startswith("Hi\U0001fb00█")


def test_render_text_covered_cells_and_row0() -> None:
    s = emulate(B().pos(0, 1).text("st").pos(5, 1).size(Size.DOUBLE_WIDTH).text("AB").bytes())
    lines = render_text(s, show_row0=True).split("\n")
    assert len(lines) == 25 and lines[0].startswith("st") and lines[5].startswith("A B ")


def test_render_text_hides_concealed() -> None:
    s = emulate(B().conceal().text(" secret").bytes())
    assert render_text(s).split("\n")[0].strip() == ""


def test_render_text_ansi() -> None:
    s = emulate(B().fg(Colour.BLUE).text("A").bytes())
    text = render_text(s, ansi=True)
    assert "\x1b[38;2;102;102;102m\x1b[48;2;0;0;0mA" in text
    assert text.endswith("\x1b[0m")
    assert "\x1b[38;2;50;80;230m" in render_text(s, ansi=True, grey=False)
