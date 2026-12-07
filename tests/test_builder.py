"""videotex.builder."""

import pytest

from minitel_studio.videotex.builder import B, Builder
from minitel_studio.videotex.codes import Colour, Size


def test_stum_example_cursor_addressing() -> None:
    # STUM1B: US 45 59 41 writes "A" at row 5, column 25 (PROTOCOL.md §8).
    assert B().pos(5, 25).text("A").bytes() == bytes([0x1F, 0x45, 0x59, 0x41])


def test_stum_example_rep() -> None:
    # STUM1B: 20 12 4A gives 11 spaces (PROTOCOL.md §11).
    assert B().text(" ").rep(10).bytes() == bytes([0x20, 0x12, 0x4A])


def test_rep_chains_beyond_63() -> None:
    assert B().text("x").rep(100).bytes() == b"x\x12\x7f\x12\x65"  # 63 + 37
    assert B().text("x").rep(63).bytes() == b"x\x12\x7f"
    assert B().text("x").rep(126).bytes() == b"x\x12\x7f\x12\x7f"


def test_rep_validation() -> None:
    with pytest.raises(ValueError):
        B().text("x").rep(0)
    with pytest.raises(ValueError):
        B().rep(3)  # nothing to repeat
    with pytest.raises(ValueError):
        B().text("x").pos(2, 1).rep(3)  # US resets: no previous character


@pytest.mark.parametrize(("row", "col"), [(-1, 1), (25, 1), (1, 0), (1, 41)])
def test_pos_validation(row: int, col: int) -> None:
    with pytest.raises(ValueError):
        B().pos(row, col)


def test_pos_row0_and_corners() -> None:
    assert B().pos(0, 1).bytes() == b"\x1f\x40\x41"
    assert B().pos(24, 40).bytes() == b"\x1f\x58\x68"


def test_screen_and_cursor_controls() -> None:
    assert B().clear().home().cursor(True).cursor(False).beep().bytes() == b"\x0c\x1e\x11\x14\x07"


def test_attributes() -> None:
    b = (
        B().fg(Colour.RED).bg(Colour.BLUE).blink().blink(False).inverse().inverse(False)
        .underline().underline(False).conceal().conceal(False)
    )
    assert b.bytes() == bytes.fromhex("1b41 1b54 1b48 1b49 1b5d 1b5c 1b5a 1b59 1b58 1b5f")


@pytest.mark.parametrize(
    ("size", "code"),
    [(Size.NORMAL, 0x4C), (Size.DOUBLE_HEIGHT, 0x4D), (Size.DOUBLE_WIDTH, 0x4E), (Size.DOUBLE, 0x4F)],
)
def test_sizes(size: Size, code: int) -> None:
    assert B().size(size).bytes() == bytes([0x1B, code])


def test_colour_validation() -> None:
    with pytest.raises(ValueError):
        B().fg(8)


def test_text_and_mosaic_switch_sets_only_when_needed() -> None:
    b = B().text("A").mosaic(0b111111).mosaic(0).text("B").text("C")
    assert b.bytes() == b"A\x0e\x7f\x20\x0fBC"


def test_pos_returns_to_g0() -> None:
    # US resets attributes and the character set (PROTOCOL.md §8), so no SI is needed.
    assert B().mosaic(1).pos(2, 1).text("A").bytes() == b"\x0e\x21\x1f\x42\x41A"


def test_explicit_g0_g1_raw_and_accents() -> None:
    assert B().g1().g0().raw(b"\x00").text("é").bytes() == b"\x0e\x0f\x00\x19\x42e"
    assert len(Builder().text("abc")) == 3
