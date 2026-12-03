"""Byte pipes to a Minitel (real or virtual), with connection events.

Responsibilities (ARCHITECTURE.md §4.5):

- ``Transport`` ABC: ``start``, ``wait_connected``, ``read``, ``write`` (resolves when the
  data has actually been *played*), ``hangup``.
- ``AudioTransport``: live audio through ``sounddevice``, in ``split`` (separate input and
  output streams, the default) or ``duplex`` (one stream) mode, with the answer state
  machine. **Phase 3.**
- ``LoopbackTransport``: an in-process emulator, for tests. **Phase 5.**
- ``WebSocketTransport`` and ``TcpTransport``: the virtual Minitel in the browser and
  third-party emulators. **Phase 5.**
- ``devices.py``: audio device listing for ``mts devices``. **Phase 0.**

``sounddevice`` (and so PortAudio) is imported lazily, only by code that really needs live
audio. Nothing in this package may import it at module import time.
"""
