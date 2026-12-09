"""videotex.codes and videotex.charsets."""

import pytest

from minitel_studio.videotex import codes
from minitel_studio.videotex.charsets import (
    ALL_BLOCKS,
    compose_accent,
    decode_text,
    encode_text,
    g0_char,
    is_mosaic_code,
    mosaic_bits,
    mosaic_code,
    mosaic_to_sextant,
    normalize_char,
)
from minitel_studio.videotex.codes import Accent, Colour
from minitel_studio.videotex.profiles import DEFAULT_PROFILE, PROFILES


def test_grey_order_is_dark_to_bright() -> None:
    assert codes.GREY_ORDER == (
        Colour.BLACK, Colour.BLUE, Colour.RED, Colour.MAGENTA,
        Colour.GREEN, Colour.CYAN, Colour.YELLOW, Colour.WHITE,
    )
    percents = [codes.GREY_PERCENT[c] for c in codes.GREY_ORDER]
    assert percents == [0, 40, 50, 60, 70, 80, 90, 100]


def test_key_codes_match_protocol_table() -> None:
    assert [k.value for k in codes.Key] == list(range(0x41, 0x4A))
    assert codes.Key.ENVOI == 0x41 and codes.Key.CONNEXION_FIN == 0x49


def test_attribute_codes() -> None:
    assert codes.Attr.FG_BASE == 0x40 and codes.Attr.BG_BASE == 0x50
    assert codes.SIZE_FROM_ATTR[codes.Attr.DOUBLE_SIZE] == codes.Size.DOUBLE
    assert codes.Size.DOUBLE == codes.Size.DOUBLE_HEIGHT | codes.Size.DOUBLE_WIDTH


def test_mosaic_bottom_right_is_0x40() -> None:
    assert mosaic_code(0) == 0x20
    assert mosaic_code(0b000001) == 0x21  # top-left
    assert mosaic_code(0b100000) == 0x60  # bottom-right: 0x40, not 0x20
    assert mosaic_code(ALL_BLOCKS) == 0x7F  # full block


def test_mosaic_round_trip_all_64() -> None:
    codes_seen = {mosaic_code(bits) for bits in range(64)}
    assert len(codes_seen) == 64
    for bits in range(64):
        code = mosaic_code(bits)
        assert is_mosaic_code(code)
        assert mosaic_bits(code) == bits
    for code in range(0x20, 0x80):
        assert is_mosaic_code(code) == (code < 0x40 or code >= 0x60)


@pytest.mark.parametrize("bad", [-1, 64])
def test_mosaic_code_rejects_bad_bits(bad: int) -> None:
    with pytest.raises(ValueError):
        mosaic_code(bad)


def test_mosaic_bits_rejects_letters() -> None:
    with pytest.raises(ValueError):
        mosaic_bits(0x41)


def test_sextants_are_distinct_and_correct() -> None:
    chars = [mosaic_to_sextant(bits) for bits in range(64)]
    assert len(set(chars)) == 64
    assert chars[0] == " " and chars[63] == "\u2588"
    assert chars[0b010101] == "\u258c" and chars[0b101010] == "\u2590"
    assert chars[0b000001] == "\U0001fb00"  # BLOCK SEXTANT-1
    assert chars[0b111110] == "\U0001fb3b"  # BLOCK SEXTANT-23456


def test_encode_text_cafe() -> None:
    assert encode_text("Café £3") == b"Caf\x19\x42e \x19\x233"


@pytest.mark.parametrize(
    ("text", "data"),
    [
        ("é", b"\x19\x42e"),
        ("è", b"\x19\x41e"),
        ("ê", b"\x19\x43e"),
        ("ë", b"\x19\x48e"),
        ("ç", b"\x19\x4bc"),
        ("Œ", b"\x19\x6a"),
        ("œ", b"\x19\x7a"),
        ("ß", b"\x19\x7b"),
        ("§°±÷", b"\x19\x27\x19\x30\x19\x31\x19\x38"),
        ("←→↓", b"\x19\x2c\x19\x2e\x19\x2f"),
    ],
)
def test_encode_and_decode(text: str, data: bytes) -> None:
    assert encode_text(text) == data
    assert decode_text(data) == text


def test_up_arrow_is_0x5e() -> None:
    """PROTOCOL.md §12 [V]: the Minitel draws 0x5E as ↑. Both ↑ and ^ encode to it, and it
    decodes as ↑."""
    assert encode_text("↑") == encode_text("^") == b"\x5e"
    assert decode_text(b"a^b") == "a↑b"
    assert g0_char(0x5E) == "↑" and g0_char(0x41) == "A"
    assert normalize_char("^") == "↑" and normalize_char("a") == "a"


def test_m1_telic_profile() -> None:
    """PROTOCOL.md §12 [V]: the default profile lacks § and ß (shown as "_"), keeps œ."""
    assert DEFAULT_PROFILE is PROFILES["m1-telic"]
    assert DEFAULT_PROFILE.unsupported == {"§", "ß"}
    assert DEFAULT_PROFILE.shown("ß") == "_" and DEFAULT_PROFILE.shown("œ") == "œ"
    assert DEFAULT_PROFILE.supports("œ") and not DEFAULT_PROFILE.supports("§")


def test_encode_unmappable() -> None:
    with pytest.raises(ValueError):
        encode_text("€")
    assert encode_text("5€", errors="replace") == b"5?"


def test_decode_rejects_controls() -> None:
    with pytest.raises(ValueError):
        decode_text(b"A\x0dB")


def test_compose_accent() -> None:
    assert compose_accent(Accent.ACUTE, "E") == "É"
    assert compose_accent(Accent.CEDILLA, "c") == "ç"
    assert compose_accent(Accent.ACUTE, "q") is None  # no precomposed q-acute
    assert compose_accent(0x99, "e") is None
