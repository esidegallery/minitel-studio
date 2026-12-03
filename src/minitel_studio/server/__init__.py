"""The programmable part: sessions, services and server-side field input.

Responsibilities (ARCHITECTURE.md §4.6):

- ``Service``: a Python script whose page handlers return the name of the next page.
- ``Session``: ``show``, ``input``, ``wait_key``, ``write``, ``text``, ``clear``, ``beep``,
  ``cursor``, ``flash``, per-session ``state`` and ``hangup``.
- Field editing: echo, Correction/Annulation, Suite/Retour between fields, Envoi to submit.
- The runner: loads a service by path, one session at a time per transport, shows an error
  page on handler exceptions and hot-reloads the service file on save.

Implemented in **Phase 5** (server framework).
"""
