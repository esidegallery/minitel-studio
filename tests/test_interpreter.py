"""emulator.interpreter: one test per control code and attribute, delimiters, double size,
page mode, row 0, and robustness to chunking. Section numbers refer to docs/PROTOCOL.md."""

import pytest

from minitel_studio.demo import demo_page
from minitel_studio.emulator.cell import BLANK, MODE_COVERED, MODE_MOSAIC, MODE_TEXT, Cell
from minitel_studio.emulator.interpreter import ERROR_GLYPH, Interpreter, emulate
from minitel_studio.emulator.screen import Screen
from minitel_studio.videotex.builder import B
from minitel_studio.videotex.codes import C0, Colour, Size
from minitel_studio.videotex.profiles import DeviceProfile

BLUE, RED = int(Colour.BLUE), int(Colour.RED)
BS, LF = bytes([C0.BS]), bytes([C0.LF])


def run(data: bytes | B) -> Interpreter:
    it = Interpreter()
    it.feed(data.bytes() if isinstance(data, B) else data)
    return it


def screen(data: bytes | B) -> Screen:
    return run(data).screen


def row_text(s: Screen, row: int) -> str:
    """The row as text; covered cells of double-size characters show as '_'."""
    return "".join("_" if c.mode == MODE_COVERED else c.ch for c in s.row_cells(row)).rstrip()


def cursor(s: Screen) -> tuple[int, int]:
    return s.row, s.col


# --- C0 control codes (§7) -------------------------------------------------------------------


def test_nul_is_ignored() -> None:
    s = screen(b"A\x00B")
    assert row_text(s, 1) == "AB" and cursor(s) == (1, 3)


def test_bel_beeps_without_moving() -> None:
    s = screen(b"\x07\x07")
    assert s.beeps == 2 and cursor(s) == (1, 1)


def test_bs_moves_left() -> None:
    s = screen(b"AB\x08C")
    assert row_text(s, 1) == "AC" and cursor(s) == (1, 3)


def test_bs_from_top_left_wraps_to_bottom_right() -> None:
    assert cursor(screen(BS)) == (24, 40)  # page mode (§7 note [C])


def test_bs_on_row0_stops_at_column1() -> None:
    assert cursor(screen(B().pos(0, 1).raw(BS))) == (0, 1)


def test_ht_moves_right_without_writing() -> None:
    s = screen(b"A\x09B")
    assert row_text(s, 1) == "A B" and s[1, 2] == BLANK


def test_ht_at_column40_wraps() -> None:
    assert cursor(screen(B().pos(3, 40).raw([C0.HT]))) == (4, 1)


def test_lf_moves_down() -> None:
    assert cursor(screen(B().pos(3, 5).raw(LF))) == (4, 5)


def test_lf_on_row24_wraps_to_row1_without_scrolling() -> None:
    s = screen(B().pos(24, 1).text("X").pos(24, 7).raw(LF))
    assert cursor(s) == (1, 7) and row_text(s, 24) == "X"  # §7 note [C]: no roll mode


def test_vt_moves_up_and_wraps() -> None:
    assert cursor(screen(B().pos(3, 5).raw([C0.VT]))) == (2, 5)
    assert cursor(screen(B().pos(1, 5).raw([C0.VT]))) == (24, 5)


def test_cr_returns_to_column1() -> None:
    assert cursor(screen(B().pos(3, 5).text("X").raw([C0.CR]))) == (3, 1)


def test_ff_clears_rows_1_to_24_keeps_row0_and_resets() -> None:
    s = screen(B().pos(0, 1).text("S").pos(5, 1).text("X").fg(Colour.RED).bg(Colour.BLUE).clear())
    assert row_text(s, 5) == "" and row_text(s, 0) == "S"
    assert cursor(s) == (1, 1)
    assert s.attrs.fg == Colour.WHITE and s.pending.bg == Colour.BLACK


def test_rs_homes_and_resets_but_keeps_content() -> None:
    s = screen(B().pos(5, 5).fg(Colour.RED).text("X").home())
    assert cursor(s) == (1, 1) and row_text(s, 5) == "    X" and s.attrs.fg == Colour.WHITE


def test_so_si_switch_sets() -> None:
    s = screen(b"\x0e\x21\x0f\x21")
    assert s[1, 1].mode == MODE_MOSAIC and s[1, 1].ch == "!"
    assert s[1, 2].mode == MODE_TEXT and s[1, 2].ch == "!"


def test_con_coff_cursor_visibility() -> None:
    assert screen(b"\x11").cursor_visible
    assert not screen(b"\x11\x14").cursor_visible


def test_rep_repeats_text() -> None:
    s = screen(b"A\x12\x43")  # §11: n more times
    assert row_text(s, 1) == "AAAA" and cursor(s) == (1, 5)


def test_rep_repeats_mosaic_and_accent() -> None:
    s = screen(b"\x0e\x7f\x12\x42")
    assert [s[1, c].mode for c in (1, 2, 3)] == [MODE_MOSAIC] * 3 and s[1, 4] == BLANK
    assert row_text(screen(b"\x19\x42e\x12\x41"), 1) == "éé"


def test_rep_without_previous_character_is_ignored() -> None:
    it = run(b"\x12\x43A")
    assert row_text(it.screen, 1) == "A" and it.warnings


def test_rep_bad_count_byte_is_ignored() -> None:
    it = run(b"A\x12\x20")
    assert row_text(it.screen, 1) == "A" and it.warnings


def test_sep_sent_to_terminal_is_consumed() -> None:
    it = run(b"\x13\x41B")
    assert row_text(it.screen, 1) == "B" and it.warnings


def test_can_clears_to_end_of_row_without_moving() -> None:
    s = screen(b"ABCDE\x08\x08\x08\x18")
    assert row_text(s, 1) == "AB" and cursor(s) == (1, 3)


def test_can_uses_current_fg_and_active_bg() -> None:
    # §7 note [D]
    s = screen(B().text("AB").bg(Colour.BLUE).text(" C").fg(Colour.RED).raw(BS * 2 + b"\x18"))
    assert all(s[1, c].bg == BLUE and s[1, c].fg == RED for c in range(3, 41))
    assert s[1, 2].bg == Colour.BLACK


def test_ss2_accents_and_symbols() -> None:
    s = screen(b"\x19\x42e\x19\x41a\x19\x4bc\x19\x23\x19\x7a")
    assert row_text(s, 1) == "éàç£œ" and cursor(s) == (1, 6)


def test_m1_telic_shows_underscore_for_missing_g2() -> None:
    """PROTOCOL.md §12 [V]: Tim's Minitel 1 shows "_" for § (SS2 27) and ß (SS2 7B)."""
    s = screen(b"\x19\x27\x19\x7b\x19\x7a\x19\x6a")
    assert row_text(s, 1) == "__œŒ" and cursor(s) == (1, 5)
    every = DeviceProfile("every-char", "test: nothing missing", frozenset(), "_")
    assert row_text(emulate(b"\x19\x27\x19\x7b", every), 1) == "§ß"


def test_g0_5e_shows_up_arrow() -> None:
    """PROTOCOL.md §12 [V]: 0x5E is drawn as ↑ on the Minitel, so the cell holds "↑"."""
    s = screen(b"A^B")
    assert row_text(s, 1) == "A↑B" and cursor(s) == (1, 4)
    assert row_text(screen(b"^\x12\x42"), 1) == "↑↑↑"  # REP repeats it


def test_ss2_accent_without_composed_form_shows_letter() -> None:
    it = run(b"\x19\x42q")
    assert row_text(it.screen, 1) == "q" and it.warnings


def test_ss2_unknown_code_is_ignored() -> None:
    it = run(b"\x19\x24A")
    assert row_text(it.screen, 1) == "A" and it.warnings


def test_ss2_in_g1_is_ignored() -> None:
    it = run(b"\x0e\x19\x21")
    assert it.screen[1, 1].mode == MODE_MOSAIC and it.warnings


def test_sub_shows_error_symbol() -> None:
    s = screen(b"\x1a")
    assert s[1, 1].ch == ERROR_GLYPH and cursor(s) == (1, 2)


def test_del_in_g0_erases_in_place() -> None:
    s = screen(b"AB\x08\x7f")  # §7 note [D]
    assert row_text(s, 1) == "A" and cursor(s) == (1, 2)


def test_del_in_g1_is_full_block() -> None:
    s = screen(b"\x0e\x7f")  # §12
    assert s[1, 1].mode == MODE_MOSAIC and s[1, 1].ch == "\x7f" and cursor(s) == (1, 2)


@pytest.mark.parametrize("byte", [0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x10, 0x15, 0x16, 0x17, 0x1C, 0x1D])
def test_unused_controls_are_ignored(byte: int) -> None:
    it = run(bytes([byte]) + b"A")
    assert row_text(it.screen, 1) == "A" and it.warnings


# --- US addressing (§8) -----------------------------------------------------------------------


def test_us_stum_example() -> None:
    s = screen(bytes([0x1F, 0x45, 0x59, 0x41]))
    assert s[5, 25].ch == "A" and cursor(s) == (5, 26)


def test_us_resets_attributes() -> None:
    s = screen(b"\x1b\x41\x1b\x54\x0e\x1f\x45\x41")  # §8 [C/D]
    assert s.attrs.fg == Colour.WHITE and s.pending.bg == Colour.BLACK and not s.g1


def test_us_digit_form_is_row_column1() -> None:
    it = run(b"\x1f\x31\x32A")  # §8 note [C]: row 12, column 1
    assert it.screen[12, 1].ch == "A" and it.warnings


@pytest.mark.parametrize("data", [b"\x1f\x33\x39A", b"\x1f\x5a\x41A", b"\x1f\x45\x69A"])
def test_us_out_of_range_is_ignored(data: bytes) -> None:
    it = run(data)
    assert it.screen[1, 1].ch == "A" and it.warnings


# --- ESC attributes (§9, §10) -------------------------------------------------------------------


@pytest.mark.parametrize("colour", list(Colour))
def test_foreground(colour: Colour) -> None:
    assert screen(bytes([0x1B, 0x40 + colour]) + b"A")[1, 1].fg == colour


@pytest.mark.parametrize("colour", list(Colour))
def test_background_after_delimiter(colour: Colour) -> None:
    s = screen(bytes([0x1B, 0x50 + colour]) + b" A")
    assert s[1, 1].bg == colour and s[1, 2].bg == colour


def test_blink_on_off() -> None:
    s = screen(b"\x1b\x48A\x1b\x49B")
    assert s[1, 1].blink and not s[1, 2].blink


@pytest.mark.parametrize("size", list(Size))
def test_size(size: Size) -> None:
    s = screen(B().pos(5, 5).size(size).text("A"))
    assert s[5, 5].size == size and s[5, 5].ch == "A"
    assert (s[4, 5].mode == MODE_COVERED) == bool(size & Size.DOUBLE_HEIGHT)
    assert (s[5, 6].mode == MODE_COVERED) == bool(size & Size.DOUBLE_WIDTH)
    assert (s[4, 6].mode == MODE_COVERED) == (size == Size.DOUBLE)
    assert cursor(s) == (5, 7 if size & Size.DOUBLE_WIDTH else 6)


def test_conceal_and_reveal_are_serial() -> None:
    s = screen(b"\x1b\x58 A\x1b\x5f B")
    assert s[1, 1].conceal and s[1, 2].conceal
    assert not s[1, 3].conceal and not s[1, 4].conceal


def test_conceal_needs_a_delimiter() -> None:
    assert not screen(b"\x1b\x58A")[1, 1].conceal


def test_lining_in_g0_is_serial_underline() -> None:
    s = screen(b"\x1b\x5aA \x1b\x59B C")
    assert not s[1, 1].underline  # no delimiter yet
    assert s[1, 2].underline and s[1, 3].underline
    assert not s[1, 5].underline


def test_lining_in_g1_is_separated_and_immediate() -> None:
    s = screen(b"\x0e\x1b\x5a\x7f\x1b\x59\x7f")
    assert s[1, 1].underline and not s[1, 2].underline


def test_so_si_clear_separated() -> None:
    # §10 [C/D]: both lining and disjoint are cleared on any SO/SI.
    assert not screen(b"\x0e\x1b\x5a\x0f\x0e\x7f")[1, 1].underline
    assert not screen(b"\x0e\x1b\x5a\x0e\x7f")[1, 1].underline


def test_so_si_clear_lining() -> None:
    assert not screen(b"\x1b\x5a\x0e\x0f A")[1, 2].underline
    assert not screen(b"\x1b\x5a \x0f A")[1, 3].underline


def test_inverse_on_off() -> None:
    s = screen(b"\x1b\x5dA\x1b\x5cB")
    assert s[1, 1].inverse and not s[1, 2].inverse


def test_inverse_does_not_apply_to_mosaics() -> None:
    assert not screen(b"\x1b\x5d\x0e\x7f")[1, 1].inverse


def test_full_screen_mask_and_unmask() -> None:
    assert screen(b"\x1b\x23\x20\x5f").reveal  # §9 [S]
    assert not screen(b"\x1b\x23\x20\x5f\x1b\x23\x20\x58").reveal


def test_unknown_esc_23_is_consumed() -> None:
    it = run(b"\x1b\x23\x21\x21A")
    assert row_text(it.screen, 1) == "A" and it.warnings


@pytest.mark.parametrize(
    "data",
    [b"\x1b\x39\x7bA", b"\x1b\x3a\x69\x43A", b"\x1b\x3b\x61\x58\x51A"],
    ids=["PRO1 ENQROM", "PRO2", "PRO3 routing"],
)
def test_protocol_sequences_are_consumed(data: bytes) -> None:
    it = run(data)  # §14: not acted on by the emulator
    assert row_text(it.screen, 1) == "A" and it.warnings


def test_csi_is_consumed_to_its_final_byte() -> None:
    it = run(b"\x1b[2;5HA")
    assert row_text(it.screen, 1) == "A" and cursor(it.screen) == (1, 2) and it.warnings


def test_unterminated_csi_gives_up() -> None:
    it = run(b"\x1b[" + b"1" * 20)
    assert any("unterminated" in w for w in it.warnings)


def test_unknown_esc_is_consumed() -> None:
    it = run(b"\x1b\x30A")
    assert row_text(it.screen, 1) == "A" and it.warnings


@pytest.mark.parametrize(
    ("data", "where"),
    [(b"\x1b\x0aA", (2, 1)), (b"\x1f\x45\x0dA", (1, 1)), (b"\x12\x0cA", (1, 1))],
    ids=["ESC LF", "US row CR", "REP FF"],
)
def test_control_interrupts_a_sequence_and_is_executed(data: bytes, where: tuple[int, int]) -> None:
    it = run(data)
    assert it.screen[where].ch == "A"
    assert any("interrupted" in w for w in it.warnings)


# --- delimiters (§10) ------------------------------------------------------------------------


def test_delimiter_bg_then_space_in_text() -> None:
    s = screen(B().text("ab").bg(Colour.BLUE).text(" cd"))
    assert [s[1, c].bg for c in range(1, 6)] == [0, 0, BLUE, BLUE, BLUE]


def test_delimiter_bg_without_space_has_no_effect() -> None:
    s = screen(B().bg(Colour.BLUE).text("cd e"))
    assert s[1, 1].bg == Colour.BLACK and s[1, 2].bg == Colour.BLACK
    assert s[1, 3].bg == BLUE and s[1, 4].bg == BLUE  # the later space validates it


def test_delimiter_bg_in_g1_is_immediate() -> None:
    s = screen(B().bg(Colour.BLUE).mosaic(0b111111).text("X"))
    assert s[1, 1].bg == BLUE
    assert s[1, 2].bg == BLUE  # the mosaic was the delimiter, so the zone carries on into text


def test_g1_letters_are_delimiters() -> None:
    s = screen(B().g1().bg(Colour.BLUE).raw(b"A"))  # §12 [C/D]: G1 0x40-0x5F
    assert s[1, 1].ch == "A" and s[1, 1].mode == MODE_TEXT and s[1, 1].bg == BLUE


def test_double_height_on_row1_is_ignored() -> None:
    s = screen(B().pos(1, 5).size(Size.DOUBLE_HEIGHT).text("A"))
    assert s[1, 5].size == Size.NORMAL and s[0, 5] == BLANK  # §16 [S]
    s = screen(B().pos(1, 5).size(Size.DOUBLE).text("A"))
    assert s[1, 5].size == Size.DOUBLE_WIDTH and s[0, 5] == BLANK


def test_delimiter_does_not_recolour_cells_to_its_right() -> None:
    # §10 note [D]: the delimiter starts the zone from itself onward; old cells keep their bg.
    s = screen(B().text("abc").raw(BS * 3).bg(Colour.BLUE).text(" "))
    assert s[1, 1].bg == BLUE and s[1, 2].bg == Colour.BLACK and s[1, 3].bg == Colour.BLACK


def test_zone_ends_at_end_of_row_on_wrap() -> None:
    s = screen(B().pos(3, 39).bg(Colour.BLUE).text(" xy"))  # §10 note [C]
    assert s[3, 39].bg == BLUE and s[3, 40].bg == BLUE and s[4, 1].bg == Colour.BLACK


def test_zone_ends_on_lf() -> None:
    s = screen(B().pos(3, 1).bg(Colour.BLUE).text(" ").raw(LF).text("z"))
    assert s[4, 2].ch == "z" and s[4, 2].bg == Colour.BLACK


# --- double size (§16 and its overwrite note [D]) ---------------------------------------------


def test_double_size_placement() -> None:
    it = run(B().pos(5, 5).size(Size.DOUBLE).text("A"))
    s = it.screen
    assert s[5, 5].is_anchor
    assert s[4, 5].size == Size.DOUBLE_HEIGHT and s[5, 6].size == Size.DOUBLE_WIDTH
    assert s[4, 6].size == Size.DOUBLE
    assert {it.anchor_of(r, c) for r, c in [(4, 5), (5, 6), (4, 6)]} == {(5, 5)}
    assert it.anchor_of(5, 5) is None


def test_double_width_text_advances_two_columns() -> None:
    s = screen(B().pos(3, 1).size(Size.DOUBLE_WIDTH).text("AB"))
    assert row_text(s, 3) == "A_B_" and cursor(s) == (3, 5)


def test_double_width_at_column40_is_normal_width() -> None:
    s = screen(B().pos(3, 40).size(Size.DOUBLE_WIDTH).text("A"))  # §16 note [D]
    assert s[3, 40].size == Size.NORMAL and cursor(s) == (4, 1) and s[4, 1] == BLANK
    s = screen(B().pos(3, 40).size(Size.DOUBLE).text("A"))
    assert s[3, 40].size == Size.DOUBLE_HEIGHT


def test_overwriting_a_covered_cell_keeps_the_anchor() -> None:
    it = run(B().pos(5, 5).size(Size.DOUBLE_HEIGHT).text("A").pos(4, 5).text("x"))
    s = it.screen
    assert s[4, 5].ch == "x" and s[4, 5].mode == MODE_TEXT
    assert s[5, 5].is_anchor and s[5, 5].ch == "A"


def test_overwriting_the_anchor_removes_the_whole_glyph() -> None:
    s = screen(B().pos(5, 5).fg(Colour.RED).size(Size.DOUBLE).text("A").pos(5, 5).text("y"))
    assert s[5, 5].ch == "y" and s[5, 5].size == Size.NORMAL
    for r, c in [(4, 5), (5, 6), (4, 6)]:
        assert s[r, c] == Cell(" ", MODE_TEXT, RED, int(Colour.BLACK))


def test_overlapping_big_characters() -> None:
    it = run(B().pos(5, 5).size(Size.DOUBLE).text("A").pos(5, 6).size(Size.DOUBLE).text("B"))
    s = it.screen
    assert s[5, 5].ch == "A" and s[5, 5].is_anchor  # clipped, but still there
    assert s[5, 6].ch == "B" and s[5, 6].is_anchor
    assert it.anchor_of(4, 5) == (5, 5)
    assert it.anchor_of(4, 6) == (5, 6) and it.anchor_of(4, 7) == (5, 6)


def test_big_character_covering_an_old_anchor_removes_it() -> None:
    s = screen(
        B().pos(5, 5).size(Size.DOUBLE_HEIGHT).text("A").pos(6, 5).size(Size.DOUBLE_HEIGHT).text("B")
    )
    assert s[4, 5] == Cell(" ", MODE_TEXT)  # A's top half is gone
    assert s[5, 5].mode == MODE_COVERED and s[6, 5].ch == "B"


def test_can_over_a_big_character_removes_it() -> None:
    s = screen(B().pos(5, 5).size(Size.DOUBLE).text("A").pos(5, 1).raw([C0.CAN]))
    assert row_text(s, 5) == "" and row_text(s, 4) == ""


# --- row 0 and page mode (§6, §7 note [C]) ------------------------------------------------------


def test_writing_past_row24_column40_wraps_to_row1() -> None:
    s = screen(B().pos(24, 40).text("AB"))
    assert s[24, 40].ch == "A" and s[1, 1].ch == "B"


def test_lf_from_row0_returns_to_saved_position() -> None:
    s = screen(B().pos(5, 7).raw(b"\x1f\x40\x41abc").raw(LF))
    assert row_text(s, 0) == "abc" and cursor(s) == (5, 7)


def test_row0_does_not_wrap() -> None:
    s = screen(B().pos(0, 1).text("x" * 39 + "yz"))
    assert s[0, 40].ch == "z" and cursor(s) == (0, 40) and row_text(s, 1) == ""


def test_rs_leaves_row0_and_forgets_saved_position() -> None:
    s = screen(B().pos(5, 7).pos(0, 1).home().raw(LF))
    assert cursor(s) == (2, 1)


# --- Builder scripts -> cells, chunking ---------------------------------------------------------


def test_builder_script_gives_expected_cells() -> None:
    data = B().clear().pos(2, 3).fg(Colour.YELLOW).text("Hi").mosaic(0b000011).rep(2).text(" é")
    s = screen(data)
    assert row_text(s, 2) == "  Hi### é"
    assert all(s[2, c].fg == Colour.YELLOW for c in range(3, 10))
    assert [s[2, c].mode for c in range(3, 10)] == ["t", "t", "m", "m", "m", "t", "t"]


def test_demo_page_has_no_warnings() -> None:
    assert run(demo_page()).warnings == []


MIXED = (
    B().clear().pos(3, 2).fg(Colour.RED).bg(Colour.BLUE).text(" Café £ ").rep(3)
    .size(Size.DOUBLE).text("Hi").size().mosaic(0b101010).rep(5).separated().mosaic(7)
    .pos(0, 1).text("status").raw(LF).raw(b"\x1b[2J\x1b\x39\x7b\x1b\x23\x20\x5f\x1b\x0a\x1f\x31\x30")
    .raw(b"\x13\x41\x19\x42\x7f\x18\x1a").bytes()
)


def test_any_split_gives_the_same_screen() -> None:
    expected = emulate(MIXED)
    for i in range(len(MIXED) + 1):
        it = Interpreter()
        it.feed(MIXED[:i])
        it.feed(MIXED[i:])
        assert it.screen == expected, f"split at {i}"


def test_byte_by_byte_gives_the_same_screen() -> None:
    for data in (MIXED, demo_page()):
        it = Interpreter()
        for b in data:
            it.feed(bytes([b]))
        assert it.screen == emulate(data)
