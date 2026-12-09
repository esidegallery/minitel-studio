"""Character sets: G1 mosaics, Unicode <-> G0/G2 text, and Unicode sextants for text rendering.

PROTOCOL.md §12. A G1 mosaic is a 2 x 3 grid of blocks. In this module a mosaic's blocks are
given as ``bits6``: a 6-bit number whose bit 0 is the top-left block, bit 1 top-right, bit 2
middle-left, bit 3 middle-right, bit 4 bottom-left and bit 5 bottom-right (reading order).
On the wire the bottom-right block is 0x40, not 0x20 (§12 [C]); ``mosaic_code`` handles that.
"""

import unicodedata

from minitel_studio.videotex.codes import (
    ACCENT_COMBINING,
    C0,
    G0_DISPLAY,
    G1_LETTER_RANGE,
    G2_SYMBOLS,
    MOSAIC_BASE,
    MOSAIC_BLOCK_BITS,
    MOSAIC_RANGES,
    PRINTABLE_FIRST,
    PRINTABLE_LAST,
    Accent,
)

MOSAIC_BLOCKS = len(MOSAIC_BLOCK_BITS)  # 6
ALL_BLOCKS = (1 << MOSAIC_BLOCKS) - 1  # bits6 value with every block set

_SYMBOL_TO_CODE = {ch: code for code, ch in G2_SYMBOLS.items()}
_COMBINING_TO_ACCENT = {mark: accent for accent, mark in ACCENT_COMBINING.items()}
_DISPLAY_TO_G0 = {ch: code for code, ch in G0_DISPLAY.items()}
_G0_ALIASES = {chr(code): ch for code, ch in G0_DISPLAY.items()}  # "^" -> "↑"


# --- G1 mosaics ------------------------------------------------------------------------------


def mosaic_code(bits6: int) -> int:
    """Return the G1 byte for a mosaic whose blocks are ``bits6`` (see module docstring)."""
    if not 0 <= bits6 <= ALL_BLOCKS:
        raise ValueError(f"mosaic bits must be 0..{ALL_BLOCKS}, got {bits6}")
    code = MOSAIC_BASE
    for i, bit in enumerate(MOSAIC_BLOCK_BITS):
        if bits6 & (1 << i):
            code |= bit
    return code


def is_mosaic_code(code: int) -> bool:
    """True if ``code`` is a mosaic in G1 (0x20-0x3F or 0x60-0x7F)."""
    return any(lo <= code <= hi for lo, hi in MOSAIC_RANGES)


def is_g1_letter(code: int) -> bool:
    """True if ``code`` shows a G0 capital letter while in G1 (0x40-0x5F, §12 [C/D])."""
    lo, hi = G1_LETTER_RANGE
    return lo <= code <= hi


def mosaic_bits(code: int) -> int:
    """Return the ``bits6`` blocks of a G1 mosaic byte. Inverse of :func:`mosaic_code`."""
    if not is_mosaic_code(code):
        raise ValueError(f"0x{code:02X} is not a G1 mosaic code")
    return sum(1 << i for i, bit in enumerate(MOSAIC_BLOCK_BITS) if code & bit)


# Unicode "Symbols for Legacy Computing" sextants (U+1FB00-U+1FB3B) cover the 60 patterns that
# are not already in older blocks: empty, full, left half and right half. Their numbering uses
# the same reading order as bits6 (cell 1 = top-left = bit 0).
_SEXTANT_FIRST = 0x1FB00
_LEFT_HALF = 0b010101  # top-left, middle-left, bottom-left
_RIGHT_HALF = 0b101010


def mosaic_to_sextant(bits6: int) -> str:
    """Return the Unicode character that draws the ``bits6`` mosaic."""
    if not 0 <= bits6 <= ALL_BLOCKS:
        raise ValueError(f"mosaic bits must be 0..{ALL_BLOCKS}, got {bits6}")
    if bits6 == 0:
        return " "
    if bits6 == ALL_BLOCKS:
        return "█"  # full block
    if bits6 == _LEFT_HALF:
        return "▌"  # left half block
    if bits6 == _RIGHT_HALF:
        return "▐"  # right half block
    skipped = (bits6 > _LEFT_HALF) + (bits6 > _RIGHT_HALF)
    return chr(_SEXTANT_FIRST + bits6 - 1 - skipped)


# --- G0 / G2 text ------------------------------------------------------------------------------


def g0_char(code: int) -> str:
    """The Unicode character the Minitel draws for G0 ``code``: ASCII, except 0x5E is ↑ (§12 [V])."""
    return G0_DISPLAY.get(code, chr(code))


def normalize_char(ch: str) -> str:
    """The character a text cell holds for ``ch``: "^" becomes "↑", since 0x5E shows as ↑."""
    return _G0_ALIASES.get(ch, ch)


def compose_accent(accent: int, letter: str) -> str | None:
    """Combine a G2 accent code with a base letter, e.g. (ACUTE, 'e') -> 'é'.

    Returns None if the result is not a single Unicode character (no precomposed form).
    """
    try:
        mark = ACCENT_COMBINING[Accent(accent)]
    except ValueError:
        return None
    composed = unicodedata.normalize("NFC", letter + mark)
    return composed if len(composed) == 1 else None


def g2_symbol(code: int) -> str | None:
    """The spacing G2 character for ``SS2 code``, or None."""
    return G2_SYMBOLS.get(code)


def encode_char(ch: str) -> bytes:
    """Encode one Unicode character as G0 bytes (plain, or an SS2 sequence).

    Raises ValueError for characters the Minitel cannot show.
    """
    code = ord(ch)
    if ch in _DISPLAY_TO_G0:
        return bytes([_DISPLAY_TO_G0[ch]])
    if PRINTABLE_FIRST <= code <= PRINTABLE_LAST:
        return bytes([code])
    if ch in _SYMBOL_TO_CODE:
        return bytes([C0.SS2, _SYMBOL_TO_CODE[ch]])
    decomposed = unicodedata.normalize("NFD", ch)
    if len(decomposed) == 2 and decomposed[1] in _COMBINING_TO_ACCENT:
        base = ord(decomposed[0])
        if PRINTABLE_FIRST < base <= PRINTABLE_LAST:
            return bytes([C0.SS2, _COMBINING_TO_ACCENT[decomposed[1]], base])
    raise ValueError(f"cannot encode {ch!r} (U+{code:04X}) for the Minitel")


def encode_text(text: str, errors: str = "strict") -> bytes:
    """Encode Unicode text as G0 bytes, using SS2 sequences for accents and symbols.

    ``encode_text("Café £3") == b"Caf\\x19\\x42e \\x19\\x233"``. With ``errors="replace"``,
    characters that cannot be shown become ``?``; with ``"strict"`` they raise ValueError.
    """
    if errors not in ("strict", "replace"):
        raise ValueError("errors must be 'strict' or 'replace'")
    out = bytearray()
    for ch in unicodedata.normalize("NFC", text):
        try:
            out += encode_char(ch)
        except ValueError:
            if errors == "strict":
                raise
            out += b"?"
    return bytes(out)


def decode_text(data: bytes) -> str:
    """Decode G0 bytes with SS2 sequences back to Unicode. Inverse of :func:`encode_text`,
    except that 0x5E always decodes as "↑".

    Only text is understood: any other control byte raises ValueError.
    """
    out: list[str] = []
    i = 0
    while i < len(data):
        b = data[i]
        if PRINTABLE_FIRST <= b <= PRINTABLE_LAST:
            out.append(g0_char(b))
            i += 1
        elif b == C0.SS2 and i + 1 < len(data):
            nxt = data[i + 1]
            symbol = g2_symbol(nxt)
            if symbol is not None:
                out.append(symbol)
                i += 2
                continue
            if i + 2 < len(data):
                composed = compose_accent(nxt, chr(data[i + 2]))
                if composed is not None:
                    out.append(composed)
                    i += 3
                    continue
            raise ValueError(f"bad SS2 sequence at offset {i}: {data[i:i + 3].hex(' ')}")
        else:
            raise ValueError(f"not a text byte at offset {i}: 0x{b:02X}")
    return "".join(out)
