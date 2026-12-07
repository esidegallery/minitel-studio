"""A tone timeline for recordings: which tone plays when, and how loud (``mts analyse``).

The recording is cut into short Hann-windowed frames. Each frame is labelled by where its energy
is: silence, a steady 1300 Hz (mark) or 2100 Hz tone, or "data" when both tones share the frame,
as they do while 1200-baud characters are being sent. Runs of equal labels become segments, and
tone runs too short to be real tones (a few mark bits inside data) are folded into the data.

This is how the preamble timings in PROTOCOL.md §4 were measured [M].
"""

from dataclasses import dataclass

import numpy as np

from minitel_studio.videotex.codes import DOWN_MARK_HZ, DOWN_SPACE_HZ, UP_MARK_HZ, UP_SPACE_HZ

FRAME_S = 0.008  # about 10 bits at 1200 baud: long enough to tell 1300 from 2100 Hz
HOP_S = 0.002
SILENCE_DBFS = -50.0  # quieter frames than this are silence
TONE_SHARE = 0.85  # a frame is a steady tone when one tone has this share of the tone energy
MIN_TONE_S = 0.05  # shorter tone runs between data are mark or space bits, not a tone

TONES = {
    f"{DOWN_MARK_HZ} Hz": DOWN_MARK_HZ,
    f"{DOWN_SPACE_HZ} Hz": DOWN_SPACE_HZ,
    f"{UP_MARK_HZ} Hz": UP_MARK_HZ,
    f"{UP_SPACE_HZ} Hz": UP_SPACE_HZ,
}
SILENCE = "silence"
DATA = "data"


@dataclass(frozen=True)
class Segment:
    start: float  # seconds
    end: float
    label: str  # a TONES key, SILENCE or DATA
    rms_dbfs: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class Summary:
    rate: int
    duration: float
    peak_dbfs: float
    segments: list[Segment]


def dbfs(value: float) -> float:
    return 20.0 * np.log10(max(value, 1e-12))


def frame_labels(samples: np.ndarray, rate: int) -> tuple[list[str], np.ndarray, int, int]:
    """Label each frame. Returns ``(labels, frame rms, frame length, hop)`` in samples."""
    size = max(1, round(FRAME_S * rate))
    hop = max(1, round(HOP_S * rate))
    count = max(0, 1 + (samples.size - size) // hop)
    if count == 0:
        return [], np.zeros(0), size, hop
    index = np.arange(size)[None, :] + hop * np.arange(count)[:, None]
    frames = samples[index]
    rms = np.sqrt(np.mean(frames**2, axis=1))
    windowed = frames * np.hanning(size)
    t = np.arange(size) / rate
    powers = np.stack(
        [np.abs(windowed @ np.exp(-2j * np.pi * hz * t)) ** 2 for hz in TONES.values()], axis=1
    )
    names = list(TONES)
    labels = []
    for level, power in zip(rms, powers, strict=True):
        if dbfs(level) < SILENCE_DBFS:
            labels.append(SILENCE)
            continue
        share = power / max(power.sum(), 1e-30)
        best = int(np.argmax(share))
        labels.append(names[best] if share[best] >= TONE_SHARE else DATA)
    return labels, rms, size, hop


def timeline(samples: np.ndarray, rate: int) -> list[Segment]:
    labels, rms, size, hop = frame_labels(samples, rate)
    if not labels:
        return []
    runs: list[list] = []  # [label, first frame, last frame]
    for i, label in enumerate(labels):
        if runs and runs[-1][0] == label:
            runs[-1][2] = i
        else:
            runs.append([label, i, i])
    # Fold short tone runs inside the recording (a few mark or space bits) into the data.
    min_frames = MIN_TONE_S / HOP_S
    for k in range(1, len(runs) - 1):
        label, first, last = runs[k]
        if label in TONES and last - first + 1 < min_frames:
            runs[k][0] = DATA
    # A frame that straddles a tone and silence is neither: give such slivers to the tone.
    edge_frames = FRAME_S / HOP_S
    for k in range(1, len(runs) - 1):
        label, first, last = runs[k]
        before, after = runs[k - 1][0], runs[k + 1][0]
        if label == DATA and last - first + 1 <= edge_frames and SILENCE in (before, after):
            runs[k][0] = after if before == SILENCE else before
    merged: list[list] = []
    for run in runs:
        if merged and merged[-1][0] == run[0]:
            merged[-1][2] = run[2]
        else:
            merged.append(run)
    segments = []
    for label, first, last in merged:
        # A frame stands for the hop at its centre, so segment edges sit at frame centres.
        start = 0.0 if first == 0 else (first * hop + size / 2) / rate
        end = samples.size / rate if last == len(labels) - 1 else (last * hop + size / 2 + hop) / rate
        level = float(np.sqrt(np.mean(rms[first : last + 1] ** 2)))
        segments.append(Segment(start, end, label, dbfs(level)))
    return segments


def analyse(samples: np.ndarray, rate: int) -> Summary:
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    return Summary(rate, samples.size / rate, dbfs(peak), timeline(samples, rate))


def format_summary(summary: Summary) -> str:
    lines = [
        f"Sample rate {summary.rate} Hz, {summary.duration:.3f} s, peak {summary.peak_dbfs:.1f} dBFS",
        "",
        f"  {'start s':>8}  {'end s':>8}  {'length s':>8}  {'level':>7}  what",
    ]
    for s in summary.segments:
        lines.append(
            f"  {s.start:8.3f}  {s.end:8.3f}  {s.duration:8.3f}  {s.rms_dbfs:5.1f} dB  {s.label}"
        )
    return "\n".join(lines) + "\n"
