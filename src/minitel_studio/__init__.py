"""Minitel Studio: a page designer and programmable server for a real Minitel 1.

The Minitel is reached through a USB audio interface wired to its phone jack, using a
software V.23 modem. See ``docs/ARCHITECTURE.md`` for the component map.

Importing this package (or any subpackage) must never import ``sounddevice``: PortAudio
is only loaded when live audio is actually used, so CI and audio-less machines work.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("minitel-studio")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0+unknown"
