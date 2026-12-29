"""AgyDive native Windows engine package.

Zero-spawn-overhead desktop capture, DPI-aware SendInput injection with DIVE_MAGIC
tagging, physical user override guard, window management, and CoreAudio COM control.
"""

from ._win32 import (
    DIVE_MAGIC,
    WDA_EXCLUDEFROMCAPTURE,
    WDA_MONITOR,
    WDA_NONE,
    ensure_dpi_aware,
    get_cursor_pos,
    get_primary_screen_size,
    get_virtual_screen_rect,
    get_window_exclude_from_capture,
    set_window_exclude_from_capture,
)
from .capture import (
    CaptureFrame,
    ScreenCapture,
    compute_dhash,
    compute_frame_signature,
    frame_mse,
    hamming_distance,
)
from .input_ctl import (
    EXTENDED_KEYS,
    KEY_MAP,
    UserOverrideGuard,
    clear_last_input_error,
    click,
    clipboard_clear,
    clipboard_get,
    clipboard_set,
    double_click,
    drag,
    drag_circle,
    drag_infinity,
    drag_path,
    hotkey,
    hscroll,
    key_down,
    key_up,
    last_input_error,
    middle_click,
    mouse_down,
    mouse_up,
    move,
    position,
    press,
    resolve_vk,
    right_click,
    scroll,
    triple_click,
    type_text,
)
from .windows_audio import (
    AudioSessionInfo,
    AudioStatus,
    CoreAudioController,
    DesktopItem,
    WindowInfo,
    close_window,
    find_windows,
    focus_window,
    get_desktop_dirs,
    get_foreground_window,
    is_desktop_foreground,
    launch,
    list_desktop_items,
    list_processes,
    list_windows,
    maximize_window,
    minimize_window,
    move_window,
    open_path_verified,
    resolve_desktop_item,
    restore_window,
    window_action,
)

__all__ = [
    # Constants & DPI / overlay helpers
    "DIVE_MAGIC",
    "WDA_NONE",
    "WDA_MONITOR",
    "WDA_EXCLUDEFROMCAPTURE",
    "ensure_dpi_aware",
    "get_primary_screen_size",
    "get_virtual_screen_rect",
    "get_cursor_pos",
    "set_window_exclude_from_capture",
    "get_window_exclude_from_capture",
    # Capture
    "CaptureFrame",
    "ScreenCapture",
    "compute_dhash",
    "compute_frame_signature",
    "frame_mse",
    "hamming_distance",
    # Input
    "KEY_MAP",
    "EXTENDED_KEYS",
    "resolve_vk",
    "position",
    "move",
    "click",
    "double_click",
    "triple_click",
    "right_click",
    "middle_click",
    "mouse_down",
    "mouse_up",
    "drag",
    "drag_path",
    "drag_circle",
    "drag_infinity",
    "scroll",
    "hscroll",
    "press",
    "hotkey",
    "key_down",
    "key_up",
    "type_text",
    "clipboard_get",
    "clipboard_set",
    "clipboard_clear",
    "last_input_error",
    "clear_last_input_error",
    "UserOverrideGuard",
    # Windows & Audio
    "WindowInfo",
    "DesktopItem",
    "AudioStatus",
    "AudioSessionInfo",
    "list_windows",
    "get_foreground_window",
    "is_desktop_foreground",
    "find_windows",
    "focus_window",
    "minimize_window",
    "maximize_window",
    "restore_window",
    "close_window",
    "move_window",
    "window_action",
    "CoreAudioController",
    "get_desktop_dirs",
    "list_desktop_items",
    "resolve_desktop_item",
    "open_path_verified",
    "launch",
    "list_processes",
    # Facade
    "DesktopEngine",
]


class DesktopEngine:
    """Convenience facade combining ScreenCapture, CoreAudioController, and UserOverrideGuard."""

    def __init__(
        self,
        *,
        capture_backend: str = "auto",
        max_edge: int | None = 1280,
        jpeg_quality: int = 75,
        on_override=None,
        on_emergency_stop=None,
        move_threshold_px: int = 14,
    ) -> None:
        ensure_dpi_aware()
        self.capture = ScreenCapture(
            backend=capture_backend,  # type: ignore[arg-type]
            max_edge=max_edge,
            jpeg_quality=jpeg_quality,
        )
        self.audio = CoreAudioController()
        self.guard = UserOverrideGuard(
            on_override=on_override,
            on_emergency_stop=on_emergency_stop,
            move_threshold_px=move_threshold_px,
        )

    def close(self) -> None:
        self.guard.stop()
        self.capture.close()
        self.audio.close()

    def __enter__(self) -> "DesktopEngine":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
