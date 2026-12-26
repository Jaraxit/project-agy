"""Project AGY — Unified Core Foundation.

Exports the shared core subsystems so every sibling module can cleanly do::

    from core import config, events, identity, state, chimes
"""

from __future__ import annotations

__version__ = "2.0.0"

from . import chimes, config, events, identity, state

__all__ = [
    "__version__",
    "chimes",
    "config",
    "events",
    "identity",
    "state",
]
