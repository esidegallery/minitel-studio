"""The test-only demodulator in ``demod.py`` on the 75-baud channel (Minitel to server): synthetic
loopback with impairments, then Tim's recording of his Minitel's keyboard.

The live receiver is a later phase. These tests pin down that the recording decodes, and that a
simple band-pass, mix, low-pass and discriminator chain is enough for it, with our own louder
1200-baud carrier on the same line."""

from pathlib import Path

import numpy as np
import pytest
from demod import DOWN, UP, decode

from minitel_studio.modem.modulator import Modulator
from minitel_studio.modem.wavio import read_wav
from minitel_studio.videotex import codes

FIXTURE = Path(__file__).parent / "fixtures" / "minitel_keys_session1_48k.wav"
# The eight function keys (SEP 0x13 + a letter: Envoi, Retour, Répétition, Guide, Annulation,
# Sommaire, Correction, Suite), then A B C 1 2 3, then Connexion/Fin (fixtures/README.md).
RECORDED_KEYS = bytes.fromhex("1341 1342 1343 1344 1345 1346 1347 1348 414243313233 1349")
ALL_BYTES = bytes(range(128))


def minitel(data: bytes, rate: int, *, level_dbfs: float = -28.0, offset_hz: float = 0.0,
            baud: float = codes.UP_BAUD, lead_s: float = 0.5) -> np.ndarray:
    """What the Minitel sends: 390/450 Hz at 75 baud, with a carrier before and after."""
    mod = Modulator(rate, level_dbfs=level_dbfs, baud=baud, mark_hz=codes.UP_MARK_HZ + offset_hz,
                    space_hz=codes.UP_SPACE_HZ + offset_hz)
    mod.queue_mark(lead_s)
    mod.queue_bytes(data)
    mod.queue_mark(0.3)
    return mod.render_all()


def our_carrier(data: bytes, samples: int, rate: int, level_dbfs: float = -15.0) -> np.ndarray:
    """Our own 1200-baud transmission, as it leaks into the recording, sending ``data`` again
    and again for ``samples`` samples."""
    chars_needed = samples / rate * codes.DOWN_BAUD / 10
    mod = Modulator(rate, level_dbfs=level_dbfs)
    mod.queue_mark(0.1)
    mod.queue_bytes(data * (int(chars_needed / len(data)) + 1))
    return mod.render_all()[:samples]


def line(up: np.ndarray, down: np.ndarray, noise_dbfs: float, seed: int = 1) -> np.ndarray:
    n = min(up.size, down.size)
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 10 ** (noise_dbfs / 20), n)
    return up[:n] + down[:n] + noise


def clean(chars) -> bool:
    return all(c.parity_ok and c.stop_ok for c in chars)


@pytest.mark.parametrize("rate", [44100, 48000])
def test_every_byte_at_75_baud(rate: int) -> None:
    chars = decode(minitel(ALL_BYTES, rate, level_dbfs=-3.0), rate, UP)
    assert bytes(c.byte for c in chars) == ALL_BYTES
    assert clean(chars)


def test_back_to_back_characters_at_75_baud() -> None:
    rate = 48000
    chars = decode(minitel(b"\x13\x41\x13\x49", rate), rate, UP)
    assert bytes(c.byte for c in chars) == b"\x13\x41\x13\x49"
    gaps = np.diff([c.start for c in chars]) / (rate / codes.UP_BAUD)
    assert np.allclose(gaps, 10, atol=0.1)  # ten bit times apart: no idle between them


@pytest.mark.parametrize(
    ("offset_hz", "baud", "noise_dbfs"),
    [
        (0.0, 75, -60.0),
        (+6.0, 75, -60.0),  # the Minitel's tones a little high
        (-6.0, 75, -60.0),
        (0.0, 75 * 1.02, -60.0),  # its clock 2 % fast
        (0.0, 75 * 0.98, -60.0),
        (0.0, 75, -45.0),  # noise 17 dB below its carrier
    ],
)
def test_minitel_keys_under_our_louder_carrier(offset_hz: float, baud: float, noise_dbfs: float) -> None:
    """As in the recording: the Minitel at -28 dBFS, our 1200-baud data at -15 dBFS on the same
    line. Both directions decode from the one signal."""
    rate = 48000
    up = minitel(RECORDED_KEYS, rate, offset_hz=offset_hz, baud=baud)
    page = b"\x0cMinitel Studio " * 4
    x = line(up, our_carrier(page, up.size, rate), noise_dbfs)
    chars = decode(x, rate, UP)
    assert bytes(c.byte for c in chars) == RECORDED_KEYS
    assert clean(chars)
    ours = decode(x, rate, DOWN)
    assert bytes(c.byte for c in ours).startswith(page)
    assert clean(ours)


def test_gain_does_not_matter() -> None:
    rate = 48000
    for level in (-45.0, -28.0, -6.0):
        chars = decode(minitel(b"ABC123", rate, level_dbfs=level), rate, UP)
        assert bytes(c.byte for c in chars) == b"ABC123", level


def test_a_steady_carrier_decodes_to_nothing() -> None:
    rate = 48000
    up = minitel(b"", rate, lead_s=3.0)
    assert decode(line(up, our_carrier(b"x" * 40, up.size, rate), -50.0), rate, UP) == []


def test_recording_of_the_minitel_keyboard_decodes_exactly() -> None:
    """Tim's own recording (fixtures/README.md): every key, zero parity or stop-bit errors."""
    if not FIXTURE.exists():
        pytest.skip(f"{FIXTURE.name} is not in tests/fixtures/")
    x, rate = read_wav(FIXTURE)
    assert rate == 48000
    chars = decode(x, rate, UP)
    assert bytes(c.byte for c in chars) == RECORDED_KEYS
    assert clean(chars)
    # Each function key is SEP then its letter, back to back.
    for sep, key in zip(chars[0:16:2], chars[1:16:2], strict=True):
        assert (key.start - sep.start) / (rate / codes.UP_BAUD) == pytest.approx(10, abs=0.5)
