# Test fixtures

## `minitel_keys_session1_48k.wav`
Tim's own recording of his Minitel 1 (Telic Alcatel, ABCD keyboard) on 2026-12-03, so it is
public. Windows, 48 kHz, mono, 16-bit, 49 s, through the hxc "simple bidirectional" circuit
(see `docs/HARDWARE.md`, session log).

- Our 1200-baud carrier at about −15 dBFS and the Minitel's 75-baud carrier (390 Hz mark) at
  about −28 dBFS; no clipping. The Minitel's carrier is continuous.
- Decoded (75 baud, 7E1) with **zero parity errors** as:

  ```
  13 41  13 42  13 43  13 44  13 45  13 46  13 47  13 48   the eight function keys, Envoi … Suite
  41 42 43 31 32 33                                        A B C 1 2 3
  13 49                                                    Connexion/Fin (the line drops)
  ```

`tests/test_demod.py` decodes it with `tests/demod.py` (channel `UP`) and checks every byte.
Tests that need it skip when it is missing.

## `private/`
Git-ignored. Holds the two hxc2001 test WAVs (`minitel_txt_test_page.wav`,
`minitel_graph_test_page.wav`), from https://hxc2001.free.fr/minitel/, whose licence is unclear.
Download them there to run the tests that use them; those tests skip otherwise.
