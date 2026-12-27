"""Project AGY — Unified Core Foundation.

Exports the shared core subsystems so every sibling module can cleanly do::

    from core import config, events, identity, state, chimes
"""

from __future__ import annotations

__version__ = "2.4.0beta3"

from . import chimes, config, events, identity, load_monitor, prompt_builder, state, updater

__all__ = [
    "__version__",
    "chimes",
    "config",
    "events",
    "identity",
    "load_monitor",
    "prompt_builder",
    "state",
    "updater",
]
