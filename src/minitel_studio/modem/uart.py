"""Bytes to 7E1 bit frames (PROTOCOL.md §3).

A frame is a start bit (0), 7 data bits least significant first, an even-parity bit and a stop
bit (1): ten bits per byte, so 120 bytes/s at 1200 baud.
"""

import numpy as np

from minitel_studio.videotex.codes import DATA_BITS, START_BIT, STOP_BIT

BITS_PER_FRAME = 1 + DATA_BITS + 1 + 1
_DATA_MASK = (1 << DATA_BITS) - 1


def even_parity(value: int) -> int:
    """The parity bit that makes the number of 1 bits in ``value`` plus the bit even."""
    return (value & _DATA_MASK).bit_count() & 1


def frame(byte: int) -> list[int]:
    """The ten bits of one byte, in the order they go on the line."""
    if not 0 <= byte <= _DATA_MASK:
        raise ValueError(f"byte 0x{byte:02X} does not fit in {DATA_BITS} bits")
    data = [(byte >> i) & 1 for i in range(DATA_BITS)]
    return [START_BIT, *data, even_parity(byte), STOP_BIT]


# All 128 frames, built once: framing a page is then one table lookup per byte.
_FRAMES = np.array([frame(b) for b in range(_DATA_MASK + 1)], dtype=np.uint8)


def frame_bytes(data: bytes) -> np.ndarray:
    """The bits of ``data`` sent back to back, as a uint8 array of 0 and 1."""
    codes = np.frombuffer(bytes(data), dtype=np.uint8)
    if codes.size and int(codes.max()) > _DATA_MASK:
        bad = int(codes[codes > _DATA_MASK][0])
        raise ValueError(f"byte 0x{bad:02X} does not fit in {DATA_BITS} bits")
    return _FRAMES[codes].reshape(-1)
