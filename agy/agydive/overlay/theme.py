"""Design tokens, typography, and DPI helpers for the AgyDive overlay."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, fields
from enum import Enum
from functools import lru_cache
from typing import Tuple

from PIL import ImageFont

RGBA = Tuple[int, int, int, int]
RGB = Tuple[int, int, int]


class CursorState(str, Enum):
    """Visual state of the AI software cursor and its halo."""

    IDLE = "idle"
    WATCHING = "watching"
    LISTENING = "listening"
    THINKING = "thinking"
    ACTING = "acting"
    GUIDING = "guiding"
    PAUSED = "paused"


class OverlayMode(str, Enum):
    """Interactive mode displayed in the floating Command HUD."""

    AUTO = "Auto"
    GUIDE = "Guide"
    ACTION = "Action"
    PAUSE = "Pause"


MODE_CYCLE: tuple[OverlayMode, ...] = (
    OverlayMode.AUTO,
    OverlayMode.GUIDE,
    OverlayMode.ACTION,
    OverlayMode.PAUSE,
)


@dataclass(frozen=True)
class Theme:
    """Color and geometry palette — Black + Red (AGY) / + #7A14FF Purple (AGYstorm)."""

    # Deep pitch-black glass surfaces with crisp signal-red edge
    glass_bg: RGBA = (9, 8, 11, 236)
    glass_bg_elevated: RGBA = (15, 11, 14, 244)
    glass_input_bg: RGBA = (255, 255, 255, 14)
    glass_input_focus_bg: RGBA = (230, 28, 29, 24)
    glass_border: RGBA = (230, 28, 29, 96)
    glass_highlight_top: RGBA = (230, 28, 29, 54)
    shadow_color: RGBA = (2, 2, 4, 165)

    # Typography
    text_primary: RGBA = (246, 244, 242, 255)
    text_secondary: RGBA = (196, 186, 188, 245)
    text_muted: RGBA = (146, 134, 138, 230)

    # Brand & semantic accents (Signal Red #E61C1D + AGYstorm Purple #7A14FF)
    cyan: RGB = (230, 28, 29)
    sky: RGB = (239, 68, 68)
    indigo: RGB = (122, 20, 255)
    violet: RGB = (122, 20, 255)
    emerald: RGB = (34, 197, 94)
    amber: RGB = (245, 158, 11)
    rose: RGB = (230, 28, 29)
    slate: RGB = (148, 163, 184)

    # Cursor body
    cursor_fill_top: RGBA = (255, 255, 255, 255)
    cursor_fill_bottom: RGBA = (255, 224, 226, 255)
    cursor_stroke_outer: RGBA = (10, 8, 12, 250)
    cursor_stroke_inner: RGBA = (230, 28, 29, 225)

    # Chip tints
    chip_bg_alpha: int = 52
    chip_border_alpha: int = 135


DIVE_THEME = Theme()
STORM_THEME = Theme(
    glass_bg=(8, 6, 13, 242),
    glass_bg_elevated=(16, 10, 26, 248),
    glass_input_focus_bg=(122, 20, 255, 28),
    glass_border=(122, 20, 255, 128),
    glass_highlight_top=(230, 28, 29, 68),
    cursor_fill_bottom=(235, 220, 255, 255),
    cursor_stroke_inner=(122, 20, 255, 235),
)

STATE_COLORS: dict[CursorState, RGB] = {
    CursorState.IDLE: DIVE_THEME.sky,
    CursorState.WATCHING: DIVE_THEME.cyan,
    CursorState.LISTENING: DIVE_THEME.cyan,
    CursorState.THINKING: DIVE_THEME.indigo,
    CursorState.ACTING: DIVE_THEME.sky,
    CursorState.GUIDING: DIVE_THEME.emerald,
    CursorState.PAUSED: DIVE_THEME.amber,
}

STATE_SECONDARY_COLORS: dict[CursorState, RGB] = {
    CursorState.IDLE: DIVE_THEME.indigo,
    CursorState.WATCHING: DIVE_THEME.indigo,
    CursorState.LISTENING: DIVE_THEME.emerald,
    CursorState.THINKING: DIVE_THEME.cyan,
    CursorState.ACTING: DIVE_THEME.violet,
    CursorState.GUIDING: DIVE_THEME.cyan,
    CursorState.PAUSED: DIVE_THEME.rose,
}

MODE_COLORS: dict[OverlayMode, RGB] = {
    OverlayMode.AUTO: DIVE_THEME.cyan,
    OverlayMode.GUIDE: DIVE_THEME.emerald,
    OverlayMode.ACTION: DIVE_THEME.violet,
    OverlayMode.PAUSE: DIVE_THEME.amber,
}

ACTION_COLORS: dict[str, RGB] = {
    "CLICK": DIVE_THEME.cyan,
    "DOUBLE": DIVE_THEME.cyan,
    "DCLICK": DIVE_THEME.cyan,
    "RCLICK": DIVE_THEME.violet,
    "TYPE": DIVE_THEME.emerald,
    "SCROLL": DIVE_THEME.sky,
    "POINT": DIVE_THEME.emerald,
    "GUIDE": DIVE_THEME.emerald,
    "HOTKEY": DIVE_THEME.indigo,
    "DRAG": DIVE_THEME.violet,
    "WAIT": DIVE_THEME.amber,
    "WATCH": DIVE_THEME.cyan,
    "PAUSE": DIVE_THEME.amber,
    "STOP": DIVE_THEME.rose,
}

# Unified Project AGY actor identity palette
ACTOR_COLORS: dict[str, RGB] = {
    "antigravity": (0x7C, 0x5C, 0xFC),   # #7C5CFC indigo
    "nevada": (0x00, 0xC2, 0xA8),        # #00C2A8 teal
    "nevada_silent": (0x64, 0x74, 0x8B), # #64748B slate
    "agydive": (0xE6, 0x1C, 0x1D),       # #E61C1D signal red (matches AGY icon)
}


_theme_lock = threading.Lock()
_theme_version = 0


def get_theme_version() -> int:
    """Monotonic version bumped whenever `set_overlay_theme` swaps the live palette."""
    with _theme_lock:
        return _theme_version


def set_overlay_theme(theme_name: str) -> str:
    """Switch live overlay accent palette between ``agy`` (red) and ``agystorm`` (purple) in place."""
    global _theme_version

    is_storm = str(theme_name or "agy").strip().lower() in ("agystorm", "storm", "agy_storm", "agy-storm")
    target = STORM_THEME if is_storm else Theme()
    with _theme_lock:
        # Mutate DIVE_THEME in place so modules importing it by value see the updated palette.
        for f in fields(Theme):
            object.__setattr__(DIVE_THEME, f.name, getattr(target, f.name))
        ACTOR_COLORS["agydive"] = (0x7A, 0x14, 0xFF) if is_storm else (0xE6, 0x1C, 0x1D)
        STATE_COLORS.update({
            CursorState.IDLE: DIVE_THEME.sky,
            CursorState.WATCHING: DIVE_THEME.cyan,
            CursorState.LISTENING: DIVE_THEME.cyan,
            CursorState.THINKING: DIVE_THEME.indigo,
            CursorState.ACTING: DIVE_THEME.sky,
            CursorState.GUIDING: DIVE_THEME.emerald,
            CursorState.PAUSED: DIVE_THEME.amber,
        })
        STATE_SECONDARY_COLORS.update({
            CursorState.IDLE: DIVE_THEME.indigo,
            CursorState.WATCHING: DIVE_THEME.indigo,
            CursorState.LISTENING: DIVE_THEME.emerald,
            CursorState.THINKING: DIVE_THEME.cyan,
            CursorState.ACTING: DIVE_THEME.violet,
            CursorState.GUIDING: DIVE_THEME.cyan,
            CursorState.PAUSED: DIVE_THEME.rose,
        })
        MODE_COLORS.update({
            OverlayMode.AUTO: DIVE_THEME.cyan,
            OverlayMode.GUIDE: DIVE_THEME.emerald,
            OverlayMode.ACTION: DIVE_THEME.violet,
            OverlayMode.PAUSE: DIVE_THEME.amber,
        })
        ACTION_COLORS.update({
            "CLICK": DIVE_THEME.cyan,
            "DOUBLE": DIVE_THEME.cyan,
            "DCLICK": DIVE_THEME.cyan,
            "RCLICK": DIVE_THEME.violet,
            "TYPE": DIVE_THEME.emerald,
            "SCROLL": DIVE_THEME.sky,
            "POINT": DIVE_THEME.emerald,
            "GUIDE": DIVE_THEME.emerald,
            "HOTKEY": DIVE_THEME.indigo,
            "DRAG": DIVE_THEME.violet,
            "WAIT": DIVE_THEME.amber,
            "WATCH": DIVE_THEME.cyan,
            "PAUSE": DIVE_THEME.amber,
            "STOP": DIVE_THEME.rose,
        })
        _theme_version += 1
    return "agystorm" if is_storm else "agy"

ACTOR_LABELS: dict[str, str] = {
    "antigravity": "ANTIGRAVITY",
    "nevada": "NEVADA",
    "nevada_silent": "AGYQUICKTASK",
    "agydive": "AGYDIVE",
}


def resolve_actor_style(
    actor: str | None,
    *,
    silent: bool = False,
    chain_label: str | None = None,
) -> tuple[str, RGB]:
    """Return `(badge_text, rgb_color)` for the active Project AGY actor."""
    key = str(actor or "agydive").strip().lower()
    if key == "nevada" and silent:
        style_key = "nevada_silent"
    elif key in ACTOR_COLORS:
        style_key = key
    elif "quicktask" in key or ("nevada" in key and ("тихо" in key or "silent" in key)):
        style_key = "nevada_silent"
    elif "antigravity" in key:
        style_key = "antigravity"
    elif "nevada" in key:
        style_key = "nevada"
    else:
        style_key = "agydive"

    color = ACTOR_COLORS.get(style_key, ACTOR_COLORS["agydive"])
    if chain_label and chain_label.strip():
        return (chain_label.strip().upper(), color)
    label = ACTOR_LABELS.get(style_key, "AGYDIVE")
    return (label, color)

FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "regular": ("segoeui.ttf", "UmbrellaInterVariable.ttf", "arial.ttf"),
    "semibold": ("seguisb.ttf", "segoeuib.ttf", "UmbrellaInterVariable.ttf", "arialbd.ttf"),
    "bold": ("segoeuib.ttf", "seguisb.ttf", "UmbrellaInterVariable.ttf", "arialbd.ttf"),
    "mono": ("consola.ttf", "cascadiamono.ttf", "cour.ttf"),
}


def rgba(rgb: RGB, alpha: int) -> RGBA:
    return (rgb[0], rgb[1], rgb[2], max(0, min(255, int(alpha))))


def latency_color(
    latency_ms: int | None,
    *,
    good_ms: int = 1600,
    warn_ms: int = 2800,
) -> RGB:
    """Color latency indicator tuned for real ACP / Gemini turn times."""
    if latency_ms is None or latency_ms <= good_ms:
        return DIVE_THEME.emerald
    if latency_ms <= warn_ms:
        return DIVE_THEME.amber
    return DIVE_THEME.rose


def lerp_rgb(a: RGB, b: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def parse_hex_color(value: str | RGB | RGBA | None, default: RGB) -> RGB:
    if value is None:
        return default
    if isinstance(value, tuple):
        return (int(value[0]), int(value[1]), int(value[2]))
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) >= 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            return default
    return default


def s_px(value: float, scale: float) -> int:
    """Scale logical pixels by DPI factor and round to an integer."""
    return int(round(value * scale))


def _find_font_path(weight: str) -> str | None:
    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    candidates = FONT_CANDIDATES.get(weight, FONT_CANDIDATES["regular"])
    for name in candidates:
        path = os.path.join(fonts_dir, name)
        if os.path.isfile(path):
            return path
    return None


@lru_cache(maxsize=64)
def load_font(weight: str, size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a Cyrillic-capable crisp UI font cached by (weight, size_px)."""
    size_px = max(8, int(round(size_px)))
    path = _find_font_path(weight)
    if path:
        try:
            font = ImageFont.truetype(path, size_px)
            # Handle variable fonts if UmbrellaInterVariable was picked
            if "variable" in os.path.basename(path).lower() and hasattr(font, "set_variation_by_axes"):
                try:
                    wval = {"regular": 400, "semibold": 600, "bold": 700}.get(weight, 400)
                    font.set_variation_by_axes([wval])
                except Exception:
                    pass
            return font
        except OSError:
            pass
    return ImageFont.load_default()
