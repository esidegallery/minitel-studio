"""Device profiles: what a particular Minitel model can and cannot show.

Every Minitel speaks the same Videotex, but an early Minitel 1 lacks some of the G2 characters
that STUM1B lists for the 1B (PROTOCOL.md §12 [V]). A profile names the characters a model does
not have and what it shows instead, so that:

- the emulator draws what the device draws (``_`` for § and ß on Tim's Minitel);
- the compiler warns about a page cell the device will not show;
- the editor dims those characters in its palette, and Paste replaces them (ß → ss).

Only ``m1-telic`` exists so far. It is the default everywhere.
"""

from dataclasses import dataclass

from minitel_studio.videotex.codes import G2_SYMBOLS, M1_TELIC_MISSING_G2, MISSING_G2_SHOWN_AS


@dataclass(frozen=True)
class DeviceProfile:
    name: str
    description: str
    unsupported: frozenset[str]  # Unicode characters the device cannot show
    shown_as: str  # what it shows for each of them

    def supports(self, ch: str) -> bool:
        return ch not in self.unsupported

    def shown(self, ch: str) -> str:
        """The character the device actually draws for ``ch``."""
        return self.shown_as if ch in self.unsupported else ch


M1_TELIC = DeviceProfile(
    name="m1-telic",
    description="Minitel 1, Telic Alcatel, ABCD keyboard (Tim's)",
    unsupported=frozenset(G2_SYMBOLS[code] for code in M1_TELIC_MISSING_G2),
    shown_as=chr(MISSING_G2_SHOWN_AS),
)

PROFILES = {M1_TELIC.name: M1_TELIC}
DEFAULT_PROFILE = M1_TELIC
