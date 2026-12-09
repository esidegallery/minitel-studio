"""Named constants for every Videotex byte and protocol fact we use.

This is the **only** module where protocol numbers may appear (CLAUDE.md, engineering rules).
Each group cites its section of docs/PROTOCOL.md and that section's confidence tag:
[S] STUM1B, [H] hxc2001, [C] common practice in open-source Minitel code, [D] to be verified
on Tim's Minitel.
"""

from enum import IntEnum, IntFlag

# --- Screen geometry: PROTOCOL.md §6 [S]; cell size and mosaic block heights [C] ----------------

STATUS_ROW = 0  # row 0 is the service/status row [S]
FIRST_ROW = 1
LAST_ROW = 24
ROWS = 25  # rows 0..24
FIRST_COL = 1
LAST_COL = 40
COLS = 40  # columns 1..40
CELL_WIDTH = 8  # pixels [C]
CELL_HEIGHT = 10  # pixels [C]
MOSAIC_BLOCK_WIDTH = 4  # two blocks across a cell
MOSAIC_BLOCK_HEIGHTS = (3, 4, 3)  # top, middle, bottom block heights in pixels [C]
# Lining (underline) is drawn on this pixel row of the cell: one below the letters' baseline
# (row 7), leaving a dark row before the next text row, as on Tim's Minitel (PROTOCOL.md §9 [V]).
UNDERLINE_ROW = 8


# --- C0 control codes: PROTOCOL.md §7 [S] (SOH/EOT: §14 [S]) -----------------------------------


class C0(IntEnum):
    NUL = 0x00  # padding, ignored
    SOH = 0x01  # start of an ENQROM reply (§14)
    EOT = 0x04  # end of an ENQROM reply (§14)
    BEL = 0x07  # short beep
    BS = 0x08  # cursor left
    HT = 0x09  # cursor right
    LF = 0x0A  # cursor down
    VT = 0x0B  # cursor up
    FF = 0x0C  # clear rows 1-24, cursor to row 1 col 1
    CR = 0x0D  # cursor to start of row
    SO = 0x0E  # switch to G1 (mosaic)
    SI = 0x0F  # switch back to G0 (text)
    CON = 0x11  # cursor visible
    REP = 0x12  # repeat previous character (§11)
    SEP = 0x13  # separator: prefix of function keys (§13)
    COFF = 0x14  # cursor hidden
    CAN = 0x18  # fill to end of row with spaces, cursor does not move
    SS2 = 0x19  # next character from G2 (§12)
    SUB = 0x1A  # displayed as an error symbol (§3)
    ESC = 0x1B  # attribute or protocol introducer (§9, §14)
    RS = 0x1E  # cursor to row 1 col 1 (article separator)
    US = 0x1F  # cursor addressing (§8)


SPACE = 0x20  # also the serial-attribute delimiter in G0 (§10)
DEL = 0x7F  # §7 "erase position" in G0; the full block in G1 (§12). See PROTOCOL.md §7 note.
PRINTABLE_FIRST = 0x20  # G0 printable range, ASCII 0x20-0x7E (§12)
PRINTABLE_LAST = 0x7E

# G0 codes the Minitel draws differently from ASCII, and the Unicode character we use for each
# (PROTOCOL.md §12 [V]): 0x5E is an up arrow, not a caret. Typing or pasting the ASCII
# character still gives the code, so "^" becomes "↑".
G0_DISPLAY = {0x5E: "↑"}


# --- Cursor addressing: PROTOCOL.md §8 [S] ---------------------------------------------------

US_OFFSET = 0x40  # US, 0x40 + row, 0x40 + col
US_DIGIT_FIRST = 0x30  # the "avoid" form US 3X 3Y (§8 [C], see PROTOCOL.md note)
US_DIGIT_LAST = 0x39


# --- Repetition: PROTOCOL.md §11 [S] -------------------------------------------------------------

REP_OFFSET = 0x40  # <char> REP <0x40 + n> repeats the previous character n more times
REP_COUNT_MASK = 0x3F  # n is the low 6 bits
REP_MAX = 63


# --- ESC attribute codes: PROTOCOL.md §9 [C] -----------------------------------------------------


class Attr(IntEnum):
    FG_BASE = 0x40  # 0x40..0x47: foreground colour 0..7
    BLINK_ON = 0x48
    BLINK_OFF = 0x49  # steady
    NORMAL_SIZE = 0x4C
    DOUBLE_HEIGHT = 0x4D
    DOUBLE_WIDTH = 0x4E
    DOUBLE_SIZE = 0x4F
    BG_BASE = 0x50  # 0x50..0x57: background colour 0..7
    CONCEAL = 0x58  # mask
    LINING_OFF = 0x59  # stop lining (underline off); in G1: joined mosaics
    LINING_ON = 0x5A  # start lining (underline on); in G1: separated mosaics (§10)
    NORMAL_POLARITY = 0x5C
    INVERSE = 0x5D
    REVEAL = 0x5F  # unmask


COLOUR_COUNT = 8

# Blink (ESC 48): a blinking character is shown, then hidden (drawn in its background colour).
# PROTOCOL.md §9 [V]: 1 s shown, 1 s hidden on Tim's Minitel (HARDWARE.md, 2026-12-08).
BLINK_SHOWN_S = 1.0
BLINK_HIDDEN_S = 1.0

ESC_CSI = 0x5B  # ESC [ ...: ANSI-style sequence on the Minitel 1B; consumed (PROTOCOL.md §9 note)
CSI_FINAL_FIRST = 0x40  # a CSI sequence ends with a byte in 0x40..0x7E
CSI_FINAL_LAST = 0x7E

# Full-screen mask/unmask: ESC 23 20 58 / ESC 23 20 5F (§9 [S])
SCREEN_MASK_INTRO = 0x23
SCREEN_MASK_SPACE = 0x20
SCREEN_MASK = Attr.CONCEAL
SCREEN_UNMASK = Attr.REVEAL


class Size(IntFlag):
    """Character size (§9). Double height grows up from the anchor, double width grows right."""

    NORMAL = 0
    DOUBLE_HEIGHT = 1
    DOUBLE_WIDTH = 2
    DOUBLE = DOUBLE_HEIGHT | DOUBLE_WIDTH


SIZE_FROM_ATTR = {
    Attr.NORMAL_SIZE: Size.NORMAL,
    Attr.DOUBLE_HEIGHT: Size.DOUBLE_HEIGHT,
    Attr.DOUBLE_WIDTH: Size.DOUBLE_WIDTH,
    Attr.DOUBLE_SIZE: Size.DOUBLE,
}
ATTR_FROM_SIZE = {size: attr for attr, size in SIZE_FROM_ATTR.items()}


# --- Colours: PROTOCOL.md §6 and §9 [S] ---------------------------------------------------------


class Colour(IntEnum):
    BLACK = 0
    RED = 1
    GREEN = 2
    YELLOW = 3
    BLUE = 4
    MAGENTA = 5
    CYAN = 6
    WHITE = 7


# The Minitel 1 is monochrome: each colour code shows as a grey level (§6 [S]).
GREY_PERCENT = {
    Colour.BLACK: 0,
    Colour.BLUE: 40,
    Colour.RED: 50,
    Colour.MAGENTA: 60,
    Colour.GREEN: 70,
    Colour.CYAN: 80,
    Colour.YELLOW: 90,
    Colour.WHITE: 100,
}
# Darkest to brightest. The designer presents the palette in this order (§6).
GREY_ORDER = tuple(sorted(GREY_PERCENT, key=GREY_PERCENT.__getitem__))

DEFAULT_FG = Colour.WHITE  # attributes after US/RS/FF (§8 [C/D])
DEFAULT_BG = Colour.BLACK


# --- G1 mosaics: PROTOCOL.md §12 [C] -------------------------------------------------------------

MOSAIC_BASE = 0x20  # always set in a G1 mosaic code
# Bit for each block, in reading order: top-left, top-right, middle-left, middle-right,
# bottom-left, bottom-right. Note bottom-right is 0x40, not 0x20.
MOSAIC_BLOCK_BITS = (0x01, 0x02, 0x04, 0x08, 0x10, 0x40)
MOSAIC_RANGES = ((0x20, 0x3F), (0x60, 0x7F))  # byte ranges that are mosaics in G1
G1_LETTER_RANGE = (0x40, 0x5F)  # in G1 these show the G0 capitals (§12 [C/D])


# --- G2 via SS2: PROTOCOL.md §12 [S] -------------------------------------------------------------


class Accent(IntEnum):
    """Non-spacing accents: SS2 <accent> <letter>."""

    GRAVE = 0x41
    ACUTE = 0x42
    CIRCUMFLEX = 0x43
    DIAERESIS = 0x48
    CEDILLA = 0x4B


# The Unicode combining mark that each accent corresponds to.
ACCENT_COMBINING = {
    Accent.GRAVE: "̀",
    Accent.ACUTE: "́",
    Accent.CIRCUMFLEX: "̂",
    Accent.DIAERESIS: "̈",
    Accent.CEDILLA: "̧",
}

# Spacing G2 characters: SS2 <code>.
G2_SYMBOLS = {
    0x23: "£",
    0x27: "§",
    0x2C: "←",
    0x2E: "→",
    0x2F: "↓",
    0x30: "°",
    0x31: "±",
    0x38: "÷",
    0x6A: "Œ",
    0x7A: "œ",
    0x7B: "ß",
}

# Device profile "m1-telic" (Tim's Minitel 1, Telic Alcatel): the G2 codes it does not have.
# It shows "_" in their place (PROTOCOL.md §12 [V], HARDWARE.md 2026-12-08): § and ß.
M1_TELIC_MISSING_G2 = frozenset({0x27, 0x7B})
MISSING_G2_SHOWN_AS = 0x5F  # "_"


# --- Keyboard function keys: SEP + code, PROTOCOL.md §13 [S] ------------------------------------


class Key(IntEnum):
    ENVOI = 0x41  # Send
    RETOUR = 0x42  # Back
    REPETITION = 0x43  # Repeat
    GUIDE = 0x44
    ANNULATION = 0x45  # Cancel
    SOMMAIRE = 0x46  # Index
    CORRECTION = 0x47
    SUITE = 0x48  # Next
    CONNEXION_FIN = 0x49


# --- Protocol sequences: PROTOCOL.md §14 [S for 1B, D for Tim's Minitel 1] -----------------------


class Pro(IntEnum):
    PRO1 = 0x39  # ESC 39 + 1 argument
    PRO2 = 0x3A  # ESC 3A + 2 arguments
    PRO3 = 0x3B  # ESC 3B + 3 arguments


PRO_ARG_COUNT = {Pro.PRO1: 1, Pro.PRO2: 2, Pro.PRO3: 3}
ENQROM = 0x7B  # ESC 39 7B: ask the terminal's identity; reply SOH x y z EOT
ENQROM_REPLY_MAX = 8  # longest SOH...EOT reply we wait for before giving up on it

ROUTING_OFF = 0x60  # PRO3 routing: ESC 3B <on/off> <receiver> <sender>
ROUTING_ON = 0x61


class RoutingReceiver(IntEnum):
    SCREEN = 0x58
    KEYBOARD = 0x59
    MODEM = 0x5A
    SOCKET = 0x5B


class RoutingSender(IntEnum):
    SCREEN = 0x50
    KEYBOARD = 0x51
    MODEM = 0x52
    SOCKET = 0x53


# --- V.23 modem and framing: PROTOCOL.md §2 [S, H, V], §3 [V], §4 [S, M] --------------------------

DOWN_BAUD = 1200  # server -> Minitel
DOWN_MARK_HZ = 1300  # bit 1, and the idle carrier
DOWN_SPACE_HZ = 2100  # bit 0
UP_BAUD = 75  # Minitel -> server [V]
UP_MARK_HZ = 390  # [V]
UP_SPACE_HZ = 450
ANSWER_TONE_HZ = 2100  # the V.25-style answer tone of §4 [S] (not in the hxc WAVs [M])
DATA_BITS = 7  # 7E1: start, 7 data bits LSB first, even parity, stop (§3)
START_BIT = 0
STOP_BIT = 1
