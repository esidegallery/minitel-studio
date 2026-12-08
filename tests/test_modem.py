"""The send-only modem: 7E1 framing, the phase-continuous modulator, the preamble, WAV io and
the tone timeline. Checked by loopback through the test demodulator in ``demod.py``."""

import math
from pathlib import Path

import numpy as np
import pytest
from demod import decode, decode_bytes

from minitel_studio.config import ModemConfig
from minitel_studio.modem.analysis import DATA, SILENCE, analyse, format_summary, timeline
from minitel_studio.modem.modulator import Modulator, dbfs_to_amplitude, to_channels
from minitel_studio.modem.preamble import preamble_seconds, queue_preamble
from minitel_studio.modem.uart import BITS_PER_FRAME, even_parity, frame, frame_bytes
from minitel_studio.modem.wavio import WavError, read_wav, write_wav

PRIVATE = Path(__file__).parent / "fixtures" / "private"
HXC = ["minitel_txt_test_page.wav", "minitel_graph_test_page.wav"]
ALL_BYTES = bytes(range(128))


# --- framing (PROTOCOL.md §3) -----------------------------------------------------------------


def test_frame_is_start_lsb_first_even_parity_stop() -> None:
    # 'A' = 0x41 = 100 0001: two 1 bits, so even parity adds 0.
    assert frame(0x41) == [0, 1, 0, 0, 0, 0, 0, 1, 0, 1]
    # 'C' = 0x43 = 100 0011: three 1 bits, so parity is 1.
    assert frame(0x43) == [0, 1, 1, 0, 0, 0, 0, 1, 1, 1]
    assert len(frame(0)) == BITS_PER_FRAME == 10


def test_parity_is_even_for_every_byte() -> None:
    for b in range(128):
        bits = frame(b)
        assert sum(bits[1:9]) % 2 == 0
        assert even_parity(b) == bits[8]


def test_frame_bytes_matches_frame() -> None:
    bits = frame_bytes(b"\x0c\x41\x7f")
    assert bits.tolist() == frame(0x0C) + frame(0x41) + frame(0x7F)


@pytest.mark.parametrize("bad", [b"\x80", b"A\xff"])
def test_eight_bit_bytes_are_refused(bad: bytes) -> None:
    with pytest.raises(ValueError, match="7 bits"):
        frame_bytes(bad)
    with pytest.raises(ValueError):
        frame(bad[-1])


# --- modulator ----------------------------------------------------------------------------------


@pytest.mark.parametrize("rate", [48000, 44100, 22050])
def test_loopback_every_byte(rate: int) -> None:
    mod = Modulator(rate)
    mod.queue_mark(0.05)
    mod.queue_bytes(ALL_BYTES * 2)
    mod.queue_mark(0.02)
    chars = decode(mod.render_all(), rate)
    assert bytes(c.byte for c in chars) == ALL_BYTES * 2
    assert all(c.parity_ok and c.stop_ok for c in chars)


@pytest.mark.parametrize("rate", [48000, 44100])
def test_characters_are_back_to_back(rate: int) -> None:
    """No idle time between characters: start bits exactly 10 bit times apart (to a sample)."""
    mod = Modulator(rate)
    mod.queue_mark(0.05)
    mod.queue_bytes(b"\x00" * 200)  # all-zero data: each start bit follows a stop bit
    mod.queue_mark(0.02)
    starts = np.array([c.start for c in decode(mod.render_all(), rate)])
    assert starts.size == 200
    spacing = np.diff(starts) / (rate / 1200)
    assert np.all(np.abs(spacing - 10) < 1.5 / (rate / 1200) + 0.05)


def test_fractional_bit_clock_does_not_drift() -> None:
    rate = 44100  # 36.75 samples per bit
    mod = Modulator(rate)
    end = mod.queue_bytes(b"U" * 1200)  # 12000 bits = exactly 10 s
    assert end == 10 * rate


def test_queued_bytes_split_across_sends_stay_back_to_back() -> None:
    rate = 44100
    mod = Modulator(rate)
    mod.queue_mark(0.05)
    for chunk in (b"AB", b"C", b"DEF"):
        mod.queue_bytes(chunk)
    mod.queue_mark(0.02)
    chars = decode(mod.render_all(), rate)
    assert bytes(c.byte for c in chars) == b"ABCDEF"
    spacing = np.diff([c.start for c in chars]) / (rate / 1200)
    assert np.all(np.abs(spacing - 10) < 0.1)


def test_level_is_minus_3_dbfs_by_default() -> None:
    mod = Modulator(48000)
    mod.queue_bytes(ALL_BYTES)
    peak = float(np.max(np.abs(mod.render_all())))
    assert peak == pytest.approx(dbfs_to_amplitude(-3.0), rel=1e-3)
    assert Modulator(48000, level_dbfs=-12).amplitude == pytest.approx(10 ** (-12 / 20))


def test_empty_queue_plays_mark_not_silence() -> None:
    rate = 48000
    mod = Modulator(rate)
    out = mod.render(4800)  # nothing queued
    assert np.max(np.abs(out)) > 0.9 * mod.amplitude
    freq = _dominant_hz(out, rate)
    assert freq == pytest.approx(1300, abs=15)
    mod.fill_with_mark = False
    assert not np.any(mod.render(480))


def test_clear_drops_queued_audio() -> None:
    mod = Modulator(48000)
    mod.queue_bytes(b"HELLO")
    assert mod.pending() > 0
    mod.clear()
    assert mod.pending() == 0
    assert mod.position_of_end() == mod.rendered


def test_positions_count_from_the_session_start() -> None:
    mod = Modulator(48000)
    mod.render(1000)  # mark filler while nothing was queued
    end = mod.queue_bytes(b"A")
    assert end == 1000 + 400  # 10 bits of 40 samples, starting at the next rendered sample
    assert mod.pending() == 400


def test_sixty_seconds_of_carrier_have_no_phase_discontinuity() -> None:
    """Hold the carrier for 60 s in uneven audio blocks with sends landing at random moments:
    no sample-to-sample jump bigger than the fastest tone allows, and no dip in level."""
    rate = 48000
    mod = Modulator(rate)
    rng = np.random.default_rng(7)
    blocks = []
    total = 0
    while total < 60 * rate:
        if rng.random() < 0.02:
            mod.queue_bytes(bytes(rng.integers(0, 128, int(rng.integers(1, 40))).tolist()))
        size = int(rng.integers(64, 2048))
        blocks.append(mod.render(size))
        total += size
    x = np.concatenate(blocks).astype(np.float64)
    amplitude = mod.amplitude
    max_step = amplitude * 2 * math.sin(math.pi * 2100 / rate)  # the steepest legal step
    assert np.max(np.abs(np.diff(x))) <= max_step * 1.001
    # Every millisecond window reaches the full level: never zero-filled, never a gap.
    window = rate // 1000
    peaks = np.abs(x[: x.size // window * window]).reshape(-1, window).max(axis=1)
    assert peaks.min() > 0.85 * amplitude


def test_to_channels_duplicates_samples() -> None:
    mono = np.arange(4, dtype=np.float32)
    stereo = to_channels(mono, 2)
    assert stereo.shape == (4, 2)
    assert np.array_equal(stereo[:, 0], stereo[:, 1])


def test_sample_rate_too_low_is_refused() -> None:
    with pytest.raises(ValueError, match="too low"):
        Modulator(4000)


# --- preamble (PROTOCOL.md §4 [M]) ------------------------------------------------------------


def test_default_preamble_is_three_seconds_of_mark() -> None:
    rate = 48000
    modem = ModemConfig()
    assert preamble_seconds(modem) == 3.0
    mod = Modulator(rate)
    end = queue_preamble(mod, modem)
    assert end == 3 * rate
    mod.queue_bytes(b"\x0c")
    x = mod.render_all()
    (char,) = decode(x, rate)
    assert char.byte == 0x0C
    assert char.start / rate == pytest.approx(3.0, abs=0.001)
    segments = timeline(x, rate)
    assert segments[0].label == "1300 Hz"
    assert segments[0].duration == pytest.approx(3.0, abs=0.01)


def test_stum1b_style_preamble_when_configured() -> None:
    rate = 48000
    modem = ModemConfig(answer_tone_s=1.0, answer_silence_s=0.1, lead_in_s=0.5)
    mod = Modulator(rate)
    queue_preamble(mod, modem)
    labels = [(s.label, round(s.duration, 2)) for s in timeline(mod.render_all(), rate)]
    assert [label for label, _ in labels] == ["2100 Hz", SILENCE, "1300 Hz"]
    # Edges are found to within one 8 ms analysis frame.
    assert [d for _, d in labels] == pytest.approx([1.0, 0.1, 0.5], abs=0.01 + 0.008)


# --- WAV io and the timeline --------------------------------------------------------------------


def test_wav_round_trip(tmp_path: Path) -> None:
    mod = Modulator(22050)
    mod.queue_mark(0.05)
    mod.queue_bytes(b"Minitel")
    mod.queue_mark(0.05)
    x = mod.render_all()
    write_wav(tmp_path / "a.wav", x, 22050)
    write_wav(tmp_path / "b.wav", to_channels(x, 2), 22050)
    for name in ("a.wav", "b.wav"):
        y, rate = read_wav(tmp_path / name)
        assert rate == 22050
        assert np.max(np.abs(y - x)) < 1e-4
        assert decode_bytes(y, rate) == b"Minitel"


def test_read_wav_rejects_other_files(tmp_path: Path) -> None:
    (tmp_path / "x.wav").write_bytes(b"not a wav at all")
    with pytest.raises(WavError):
        read_wav(tmp_path / "x.wav")


def test_timeline_of_a_sent_page() -> None:
    rate = 48000
    mod = Modulator(rate)
    queue_preamble(mod, ModemConfig())
    mod.queue_bytes(ALL_BYTES)
    mod.queue_mark(1.0)
    summary = analyse(mod.render_all(), rate)
    labels = [s.label for s in summary.segments]
    assert labels == ["1300 Hz", DATA, "1300 Hz"]
    assert summary.peak_dbfs == pytest.approx(-3.0, abs=0.05)
    text = format_summary(summary)
    assert "1300 Hz" in text and "peak -3.0 dBFS" in text


# --- the hxc2001 WAVs (private, git-ignored: see tests/fixtures/README.md) ---------------------


@pytest.mark.parametrize("name", HXC)
def test_hxc_wavs_decode_cleanly_after_two_seconds_of_mark(name: str) -> None:
    path = PRIVATE / name
    if not path.exists():
        pytest.skip(f"{path.name} is not in tests/fixtures/private/")
    x, rate = read_wav(path)
    chars = decode(x, rate)
    assert len(chars) > 800
    assert all(c.parity_ok and c.stop_ok for c in chars)
    assert chars[0].byte == 0x0C  # FF: every hxc page starts by clearing the screen
    assert chars[0].start / rate == pytest.approx(2.0, abs=0.002)
    labels = [s.label for s in timeline(x, rate)]
    assert labels[:2] == ["1300 Hz", DATA]  # no 2100 Hz answer tone, no silence [M]


def _dominant_hz(x: np.ndarray, rate: int) -> float:
    spectrum = np.abs(np.fft.rfft(x * np.hanning(x.size)))
    return float(np.argmax(spectrum) * rate / x.size)
