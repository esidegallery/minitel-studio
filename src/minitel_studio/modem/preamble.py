"""The answer preamble played before the first byte of a session (PROTOCOL.md §4).

STUM1B describes 2100 Hz, then silence, then 1300 Hz [S]. The hxc2001 test WAVs, which are
known to work on Tim's Minitel, contain none of the first two: they open with about 2 s of
steady 1300 Hz mark and go straight into data [M]. So the defaults in ``config.py`` are the
measured ones (no answer tone, no silence; 3 s of mark, a second more than measured, for time
to press Connexion/Fin) and the 2100 Hz tone and the silence
stay available as settings in case another Minitel needs them.
"""

from minitel_studio.config import ModemConfig
from minitel_studio.modem.modulator import Modulator
from minitel_studio.videotex.codes import ANSWER_TONE_HZ


def queue_preamble(modulator: Modulator, modem: ModemConfig) -> int:
    """Queue the preamble on ``modulator``. Returns the position where it ends."""
    if modem.answer_tone_s > 0:
        modulator.queue_tone(ANSWER_TONE_HZ, modem.answer_tone_s)
    if modem.answer_silence_s > 0:
        modulator.queue_silence(modem.answer_silence_s)
    return modulator.queue_mark(modem.lead_in_s)


def preamble_seconds(modem: ModemConfig) -> float:
    return modem.answer_tone_s + modem.answer_silence_s + modem.lead_in_s
