"""videotex.keyboard: events, and robustness to sequences split across reads."""

import pytest

from minitel_studio.videotex.codes import Key
from minitel_studio.videotex.keyboard import (
    Accented,
    Char,
    FunctionKey,
    KeyboardParser,
    ProtocolReply,
    Unknown,
)


def parse(data: bytes) -> list:
    parser = KeyboardParser()
    return parser.feed(data) + parser.flush()


STREAMS = {
    "chars": (b"AB 1", [Char("A"), Char("B"), Char(" "), Char("1")]),
    "function keys": (
        b"\x13\x41\x13\x42\x13\x43\x13\x44\x13\x45\x13\x46\x13\x47\x13\x48\x13\x49",
        [FunctionKey(k) for k in Key],
    ),
    "accents": (b"\x19\x42e\x19\x41a\x19\x4bc\x19\x23", [Accented(c) for c in "éàç£"]),
    "enqrom reply": (b"\x01Cbz\x04X", [ProtocolReply(b"\x01Cbz\x04"), Char("X")]),
    "pro2 reply": (b"\x1b\x3a\x73\x44Z", [ProtocolReply(b"\x1b\x3a\x73\x44"), Char("Z")]),
    "mixed": (
        b"H\x13\x41\x19\x42eY\x13\x47",
        [Char("H"), FunctionKey(Key.ENVOI), Accented("é"), Char("Y"), FunctionKey(Key.CORRECTION)],
    ),
    "unknown sep": (b"\x13\x5aA", [Unknown(b"\x13\x5a"), Char("A")]),
    "sep then control": (b"\x13\x0dA", [Unknown(b"\x13"), Unknown(b"\x0d"), Char("A")]),
    "bad accent letter": (b"\x19\x42qA", [Unknown(b"\x19\x42"), Char("q"), Char("A")]),
    "unknown ss2": (b"\x19\x07A", [Unknown(b"\x19"), Unknown(b"\x07"), Char("A")]),
    "csi cursor key": (b"\x1b[AB", [Unknown(b"\x1b[A"), Char("B")]),
    "unknown esc": (b"\x1b\x41B", [Unknown(b"\x1b\x41"), Char("B")]),
    "high bit": (b"\xc1A", [Unknown(b"\xc1"), Char("A")]),
    "control": (b"\x07A", [Unknown(b"\x07"), Char("A")]),
}


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_stream(name: str) -> None:
    data, expected = STREAMS[name]
    assert parse(data) == expected


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_split_at_every_position(name: str) -> None:
    data, expected = STREAMS[name]
    for i in range(len(data) + 1):
        parser = KeyboardParser()
        events = parser.feed(data[:i]) + parser.feed(data[i:]) + parser.flush()
        assert events == expected, f"split at {i}"


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_byte_by_byte(name: str) -> None:
    data, expected = STREAMS[name]
    parser = KeyboardParser()
    events = []
    for b in data:
        events += parser.feed(bytes([b]))
    assert events + parser.flush() == expected


def test_incomplete_sequences_wait_for_more() -> None:
    parser = KeyboardParser()
    assert parser.feed(b"\x13") == []
    assert parser.feed(b"\x41") == [FunctionKey(Key.ENVOI)]
    assert parser.feed(b"\x19\x42") == []
    assert parser.feed(b"e") == [Accented("é")]


def test_flush_reports_leftovers() -> None:
    parser = KeyboardParser()
    assert parser.feed(b"\x01Cb") == []
    assert parser.flush() == [Unknown(b"\x01Cb")]
    assert parser.flush() == []


def test_soh_without_eot_gives_up() -> None:
    events = parse(b"\x01ABCDEFGHIJ")
    assert events[0] == Unknown(b"\x01")
    assert events[1:] == [Char(c) for c in "ABCDEFGHIJ"]
