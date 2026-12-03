"""Incremental parser for the bytes the Minitel sends us (keyboard and protocol replies).

PROTOCOL.md §13: printable keys arrive as single 7-bit bytes; function keys as SEP + code;
accented letters as SS2 sequences. §14: an ENQROM reply is SOH x y z EOT; PRO replies start
with ESC 39/3A/3B. At 75 baud a sequence can arrive across several reads, so the parser keeps
partial sequences between calls: ``feed(b"\\x13")`` returns nothing, and a following
``feed(b"\\x41")`` returns ``[FunctionKey(Key.ENVOI)]``.

The input is expected to be 7-bit (the UART strips the parity bit). Anything unexpected becomes
an ``Unknown`` event instead of an exception.
"""

from dataclasses import dataclass

from minitel_studio.videotex.charsets import compose_accent, g2_symbol
from minitel_studio.videotex.codes import (
    C0,
    CSI_FINAL_FIRST,
    CSI_FINAL_LAST,
    ENQROM_REPLY_MAX,
    ESC_CSI,
    PRINTABLE_FIRST,
    PRINTABLE_LAST,
    PRO_ARG_COUNT,
    Accent,
    Key,
    Pro,
)


@dataclass(frozen=True)
class Char:
    """A printable key (G0)."""

    ch: str


@dataclass(frozen=True)
class FunctionKey:
    """SEP + code: Envoi, Retour, ..., Connexion/Fin."""

    key: Key


@dataclass(frozen=True)
class Accented:
    """An SS2 sequence: an accented letter (é) or a G2 symbol (£)."""

    ch: str


@dataclass(frozen=True)
class ProtocolReply:
    """A reply to a protocol request: ``SOH ... EOT`` (ENQROM) or ``ESC PROn args``."""

    data: bytes


@dataclass(frozen=True)
class Unknown:
    """Bytes we did not recognise, kept for logging."""

    data: bytes


Event = Char | FunctionKey | Accented | ProtocolReply | Unknown


class KeyboardParser:
    """Feed it bytes as they arrive; it returns the complete events found so far."""

    def __init__(self) -> None:
        self._pending = bytearray()  # an incomplete multi-byte sequence

    def feed(self, data: bytes) -> list[Event]:
        events: list[Event] = []
        for b in data:
            self._pending.append(b)
            # A sequence may turn out to be invalid at this byte. The parser then reports the
            # bytes before it as Unknown and re-reads this byte as the start of something new.
            while self._pending:
                result = self._parse(bytes(self._pending))
                if result is None:  # incomplete: wait for more bytes
                    break
                event, used = result
                events.append(event)
                del self._pending[:used]
        return events

    def flush(self) -> list[Event]:
        """Report any incomplete sequence as Unknown (e.g. when the line drops)."""
        if not self._pending:
            return []
        event = Unknown(bytes(self._pending))
        self._pending.clear()
        return [event]

    # Returns (event, bytes consumed), or None if ``seq`` is a valid but incomplete prefix.
    def _parse(self, seq: bytes) -> tuple[Event, int] | None:
        first = seq[0]
        if PRINTABLE_FIRST <= first <= PRINTABLE_LAST:
            return Char(chr(first)), 1
        if first == C0.SEP:
            return self._parse_sep(seq)
        if first == C0.SS2:
            return self._parse_ss2(seq)
        if first == C0.SOH:
            return self._parse_soh(seq)
        if first == C0.ESC:
            return self._parse_esc(seq)
        return Unknown(bytes([first])), 1

    @staticmethod
    def _parse_sep(seq: bytes) -> tuple[Event, int] | None:
        if len(seq) < 2:
            return None
        try:
            return FunctionKey(Key(seq[1])), 2
        except ValueError:
            if seq[1] < PRINTABLE_FIRST:  # a control byte cannot be a SEP argument
                return Unknown(seq[:1]), 1
            return Unknown(seq[:2]), 2

    @staticmethod
    def _parse_ss2(seq: bytes) -> tuple[Event, int] | None:
        if len(seq) < 2:
            return None
        code = seq[1]
        symbol = g2_symbol(code)
        if symbol is not None:
            return Accented(symbol), 2
        if code in Accent:
            if len(seq) < 3:
                return None
            composed = compose_accent(code, chr(seq[2]))
            if composed is not None:
                return Accented(composed), 3
            return Unknown(seq[:2]), 2  # re-read the third byte on its own
        return Unknown(seq[:1]), 1  # re-read the second byte on its own

    @staticmethod
    def _parse_soh(seq: bytes) -> tuple[Event, int] | None:
        if seq[-1] == C0.EOT:
            return ProtocolReply(seq), len(seq)
        if len(seq) > ENQROM_REPLY_MAX:
            return Unknown(seq[:1]), 1  # no EOT in sight: not a reply after all
        return None

    @staticmethod
    def _parse_esc(seq: bytes) -> tuple[Event, int] | None:
        if len(seq) < 2:
            return None
        second = seq[1]
        if second in Pro:
            need = 2 + PRO_ARG_COUNT[Pro(second)]
            if len(seq) < need:
                return None
            return ProtocolReply(seq[:need]), need
        if second == ESC_CSI:  # ESC [ ... final: e.g. cursor keys on a Minitel 1B
            if len(seq) < 3:
                return None
            if CSI_FINAL_FIRST <= seq[-1] <= CSI_FINAL_LAST and len(seq) > 2:
                return Unknown(seq), len(seq)
            if len(seq) > ENQROM_REPLY_MAX:
                return Unknown(seq), len(seq)
            return None
        return Unknown(seq[:2]), 2
