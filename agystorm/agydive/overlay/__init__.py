"""AgyDive Windows 60fps transparent click-through overlay package."""

from .controller import OverlayConfig, OverlayController, place_bubble_rect
from .theme import (
    ACTOR_COLORS,
    ACTOR_LABELS,
    DIVE_THEME,
    CursorState,
    OverlayMode,
    Theme,
    resolve_actor_style,
)
from .win32_layered import (
    WDA_EXCLUDEFROMCAPTURE,
    WDA_NONE,
    enable_dpi_awareness,
    get_window_click_through,
    get_window_exclude_from_capture,
    set_window_click_through,
    set_window_exclude_from_capture,
)

__all__ = [
    "ACTOR_COLORS",
    "ACTOR_LABELS",
    "CursorState",
    "OverlayConfig",
    "OverlayController",
    "OverlayMode",
    "DIVE_THEME",
    "Theme",
    "WDA_EXCLUDEFROMCAPTURE",
    "WDA_NONE",
    "enable_dpi_awareness",
    "get_window_click_through",
    "get_window_exclude_from_capture",
    "place_bubble_rect",
    "resolve_actor_style",
    "set_window_click_through",
    "set_window_exclude_from_capture",
]
