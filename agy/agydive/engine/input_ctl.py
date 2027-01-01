"""Zero-spawn Win32 SendInput injector, clipboard helper, and UserOverrideGuard.

Every mouse and keyboard event injected by this module is stamped with
`dwExtraInfo = DIVE_MAGIC` (0x44495645 = 'DIVE') so both the overlay and
`UserOverrideGuard` instantaneously separate agent actions from physical user input.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import math
import queue
import threading
import time
from typing import Any, Callable, Literal, Sequence

import win32clipboard
import win32con

from ._win32 import (
    INPUT,
    KEYBDINPUT,
    MOUSEINPUT,
    DIVE_MAGIC,
    ULONG_PTR,
    ensure_dpi_aware,
    get_cursor_pos,
    get_virtual_screen_rect,
    high_res_timer,
    kernel32,
    user32,
)

__all__ = [
    "DIVE_MAGIC",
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
]

_log = logging.getLogger("project_agy.agydive.input")

# Private user32 handle with use_last_error=True so SendInput/SetWindowsHookExW
# errors (e.g. ERROR_ACCESS_DENIED=5 from UIPI on elevated windows) are captured race-free.
_user32_err = ctypes.WinDLL("user32", use_last_error=True)
_err_lock = threading.Lock()
_last_input_error: dict[str, Any] | None = None

# Win32 SendInput constants
_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1

_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x1000
_MOUSEEVENTF_VIRTUALDESK = 0x4000
_MOUSEEVENTF_ABSOLUTE = 0x8000

_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

# Low-level hook constants
_WH_KEYBOARD_LL = 13
_WH_MOUSE_LL = 14
_LLMHF_INJECTED = 0x00000001
_LLKHF_INJECTED = 0x00000010

_WM_QUIT = 0x0012
_WM_KEYDOWN = 0x0100
_WM_SYSKEYDOWN = 0x0104

_WM_MOUSEMOVE = 0x0200
_WM_LBUTTONDOWN = 0x0201
_WM_RBUTTONDOWN = 0x0204
_WM_MBUTTONDOWN = 0x0207
_WM_MOUSEWHEEL = 0x020A
_WM_XBUTTONDOWN = 0x020B
_WM_MOUSEHWHEEL = 0x020E

# Explicit 64-bit safe prototypes
_user32_err.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
_user32_err.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetDoubleClickTime.argtypes = []
user32.GetDoubleClickTime.restype = wintypes.UINT
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_longlong
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_user32_err.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
_user32_err.SetWindowsHookExW.restype = wintypes.HHOOK


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


# Full VK map matching AgyPhone's pc-control.js KeyMap (case-insensitive lookup).
KEY_MAP: dict[str, int] = {
    "backspace": 0x08, "bs": 0x08, "back": 0x08, "bksp": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D,
    "shift": 0x10, "lshift": 0xA0, "rshift": 0xA1,
    "ctrl": 0x11, "control": 0x11, "lctrl": 0xA2, "rctrl": 0xA3,
    "alt": 0x12, "menu": 0x12, "lalt": 0xA4, "ralt": 0xA5,
    "pause": 0x13, "capslock": 0x14, "caps": 0x14, "capslk": 0x14, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "spacebar": 0x20, "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdn": 0x22,
    "end": 0x23, "home": 0x24,
    "left": 0x25, "arrowleft": 0x25, "up": 0x26, "arrowup": 0x26,
    "right": 0x27, "arrowright": 0x27, "down": 0x28, "arrowdown": 0x28,
    "printscreen": 0x2C, "prtsc": 0x2C, "prtscn": 0x2C, "insert": 0x2D, "ins": 0x2D, "delete": 0x2E, "del": 0x2E,
    "win": 0x5B, "lwin": 0x5B, "winleft": 0x5B, "windows": 0x5B, "meta": 0x5B, "super": 0x5B,
    "rwin": 0x5C, "winright": 0x5C, "apps": 0x5D, "contextmenu": 0x5D,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "f13": 0x7C, "f14": 0x7D, "f15": 0x7E, "f16": 0x7F, "f17": 0x80, "f18": 0x81,
    "f19": 0x82, "f20": 0x83, "f21": 0x84, "f22": 0x85, "f23": 0x86, "f24": 0x87,
    "numlock": 0x90, "scrolllock": 0x91,
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    "media_next": 0xB0, "media_prev": 0xB1, "media_stop": 0xB2, "media_play_pause": 0xB3,
    "semicolon": 0xBA, ";": 0xBA, "equal": 0xBB, "=": 0xBB, "plus": 0xBB, "+": 0xBB,
    "comma": 0xBC, ",": 0xBC, "minus": 0xBD, "-": 0xBD, "period": 0xBE, ".": 0xBE,
    "slash": 0xBF, "/": 0xBF, "grave": 0xC0, "backtick": 0xC0, "`": 0xC0,
    "lbracket": 0xDB, "[": 0xDB, "backslash": 0xDC, "\\": 0xDC,
    "rbracket": 0xDD, "]": 0xDD, "quote": 0xDE, "'": 0xDE,
}

EXTENDED_KEYS: frozenset[int] = frozenset({
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
    0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90, 0xA3, 0xA5,
    0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3,
})

_INPUT_SIZE = ctypes.sizeof(INPUT)
_BUTTON_FLAGS: dict[str, tuple[int, int]] = {
    "left": (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP),
    "right": (_MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP),
    "middle": (_MOUSEEVENTF_MIDDLEDOWN, _MOUSEEVENTF_MIDDLEUP),
}


def resolve_vk(token: str) -> int:
    """Resolve a key name/alias or single ASCII alphanumeric character to a Windows VK code."""
    t = token.strip()
    if len(t) == 1:
        ch = t.upper()
        if ("A" <= ch <= "Z") or ("0" <= ch <= "9"):
            return ord(ch)
    vk = KEY_MAP.get(t.lower())
    if vk is not None:
        return vk
    raise ValueError(f"Unknown key token: {token!r}")


def last_input_error() -> dict[str, Any] | None:
    """Return details of the most recent failed/partial SendInput call, or None."""
    with _err_lock:
        return dict(_last_input_error) if _last_input_error is not None else None


def clear_last_input_error() -> None:
    """Clear the last recorded SendInput error (call before an input sequence)."""
    global _last_input_error
    with _err_lock:
        _last_input_error = None


def _record_input_error(sent: int, expected: int, err_code: int) -> None:
    global _last_input_error
    uipi = err_code == 5
    reason = (
        "UIPI blocked SendInput (target window may be elevated/admin)"
        if uipi
        else f"SendInput partial/failed (sent={sent}/{expected}, winerr={err_code})"
    )
    info: dict[str, Any] = {
        "sent": sent,
        "expected": expected,
        "error_code": err_code,
        "uipi_blocked": uipi,
        "message": reason,
        "ts": time.time(),
    }
    with _err_lock:
        _last_input_error = info
    _log.warning("%s", reason)


def _send_inputs_ex(items: list[INPUT]) -> tuple[int, int]:
    n = len(items)
    if n == 0:
        return 0, 0
    total_sent = 0
    offset = 0
    last_err = 0
    for attempt in range(2):
        rem = items[offset:]
        count = len(rem)
        if count <= 0:
            break
        arr = (INPUT * count)(*rem)
        ctypes.set_last_error(0)
        sent = int(_user32_err.SendInput(count, arr, _INPUT_SIZE))
        err = int(ctypes.get_last_error()) if sent < count else 0
        total_sent += sent
        last_err = err
        if sent == count:
            return total_sent, 0
        if sent > 0 and attempt == 0 and err != 5:
            offset += sent
            time.sleep(0.005)
            continue
        _record_input_error(total_sent, n, err)
        break
    return total_sent, last_err


def _send_inputs(items: list[INPUT]) -> int:
    sent, _ = _send_inputs_ex(items)
    return sent


def _make_mouse_input(dx: int, dy: int, flags: int, mouse_data: int = 0) -> INPUT:
    inp = INPUT()
    inp.type = _INPUT_MOUSE
    inp.u.mi = MOUSEINPUT(
        dx=dx,
        dy=dy,
        mouseData=mouse_data & 0xFFFFFFFF,
        dwFlags=flags,
        time=0,
        dwExtraInfo=DIVE_MAGIC,
    )
    return inp


def _make_key_input(vk: int, scan: int, flags: int) -> INPUT:
    inp = INPUT()
    inp.type = _INPUT_KEYBOARD
    inp.u.ki = KEYBDINPUT(
        wVk=vk,
        wScan=scan,
        dwFlags=flags,
        time=0,
        dwExtraInfo=DIVE_MAGIC,
    )
    return inp


def _to_virtual_abs(x: int, y: int) -> tuple[int, int]:
    """Convert physical screen coordinates to 0..65535 SendInput virtual desktop coords."""
    vleft, vtop, vw, vh = get_virtual_screen_rect()
    # Adding 0.5px center bias before scaling ensures exact pixel landing under truncation.
    ax = int(round((x - vleft + 0.5) * 65535.0 / max(1, vw)))
    ay = int(round((y - vtop + 0.5) * 65535.0 / max(1, vh)))
    return max(0, min(65535, ax)), max(0, min(65535, ay))


def _send_abs_move(x: int, y: int) -> None:
    ax, ay = _to_virtual_abs(x, y)
    _send_inputs([_make_mouse_input(ax, ay, _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK)])


def _sleep_cancelable(seconds: float, abort_event: threading.Event | None) -> bool:
    """Sleep up to `seconds`; returns True if aborted early."""
    if seconds <= 0:
        return bool(abort_event and abort_event.is_set())
    if abort_event is not None:
        return abort_event.wait(seconds)
    time.sleep(seconds)
    return False


def position() -> tuple[int, int]:
    """Return current DPI-aware cursor position (x, y)."""
    return get_cursor_pos()


def move(
    x: int,
    y: int,
    *,
    duration_ms: int = 110,
    fps: int = 120,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    """Move cursor to (x, y) using SendInput stamped with DIVE_MAGIC.

    When duration_ms > 0, glides with cubic ease-out interpolation so the user can
    track the motion cleanly like OpenAI Skydive. Aborts immediately if abort_event is set.
    """
    ensure_dpi_aware()
    if abort_event and abort_event.is_set():
        return get_cursor_pos()
    tx, ty = _clamp_virtual_point(x, y)
    if duration_ms <= 0:
        _send_abs_move(tx, ty)
        return get_cursor_pos()

    sx, sy = get_cursor_pos()
    if sx == tx and sy == ty:
        return sx, sy

    dist = math.hypot(tx - sx, ty - sy)
    if dist < 2.0:
        _send_abs_move(tx, ty)
        return get_cursor_pos()

    dur_s = max(0.01, duration_ms / 1000.0)
    step_s = 1.0 / max(30, min(240, fps))
    t0 = time.perf_counter()

    with high_res_timer(1):
        while True:
            if abort_event and abort_event.is_set():
                return get_cursor_pos()
            elapsed = time.perf_counter() - t0
            u = min(1.0, elapsed / dur_s)
            # Cubic ease-out: crisp fast start, gentle deceleration onto target.
            eased = 1.0 - (1.0 - u) ** 3
            nx = int(round(sx + (tx - sx) * eased))
            ny = int(round(sy + (ty - sy) * eased))
            _send_abs_move(nx, ny)
            if u >= 1.0:
                break
            remaining = dur_s - (time.perf_counter() - t0)
            if _sleep_cancelable(min(step_s, max(0.001, remaining)), abort_event):
                return get_cursor_pos()

    return get_cursor_pos()


def _send_button(button: str, is_down: bool) -> None:
    btn = button.lower()
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")
    flag = _BUTTON_FLAGS[btn][0] if is_down else _BUTTON_FLAGS[btn][1]
    _send_inputs([_make_mouse_input(0, 0, flag)])


def _snap_to_target(tx: int, ty: int, tol_sq: int = 1) -> None:
    cur_x, cur_y = get_cursor_pos()
    if (cur_x - tx) ** 2 + (cur_y - ty) ** 2 > tol_sq:
        _send_abs_move(tx, ty)


def _double_click_timings(hold_ms: int, interval_ms: int, clicks: int = 2) -> tuple[int, int]:
    """Compute press hold & inter-click gap guaranteed to fit inside OS GetDoubleClickTime()."""
    sys_dct = int(user32.GetDoubleClickTime() or 500)
    # Windows 15.6ms sleep quantization can add jitter; leave generous headroom.
    eff_hold = max(12, min(int(hold_ms), max(12, sys_dct // 6)))
    max_gap = max(20, sys_dct // 2 - eff_hold) if clicks == 2 else max(18, sys_dct // 3 - eff_hold)
    eff_interval = max(20, min(int(interval_ms), max_gap))
    return eff_hold, eff_interval


def mouse_down(
    x: int | None = None,
    y: int | None = None,
    button: Literal["left", "right", "middle"] = "left",
    *,
    duration_ms: int = 110,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    btn = button.lower()
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")
    if x is not None and y is not None:
        move(x, y, duration_ms=duration_ms, abort_event=abort_event)
        if abort_event and abort_event.is_set():
            return get_cursor_pos()
    _send_button(btn, True)
    return get_cursor_pos()


def mouse_up(
    x: int | None = None,
    y: int | None = None,
    button: Literal["left", "right", "middle"] = "left",
    *,
    duration_ms: int = 0,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    btn = button.lower()
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")
    if x is not None and y is not None:
        move(x, y, duration_ms=duration_ms, abort_event=abort_event)
    _send_button(btn, False)
    return get_cursor_pos()


def click(
    x: int | None = None,
    y: int | None = None,
    button: Literal["left", "right", "middle", "double", "triple"] = "left",
    *,
    duration_ms: int = 110,
    hold_ms: int = 18,
    settle_ms: int = 0,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    ensure_dpi_aware()
    btn = str(button or "left").strip().lower()
    if btn == "double":
        return double_click(
            x, y, button="left", duration_ms=duration_ms, hold_ms=max(18, hold_ms), abort_event=abort_event
        )
    if btn == "triple":
        return triple_click(
            x, y, button="left", duration_ms=duration_ms, hold_ms=max(18, hold_ms), abort_event=abort_event
        )
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")
    if x is not None and y is not None:
        tx, ty = _clamp_virtual_point(x, y)
        move(tx, ty, duration_ms=duration_ms, abort_event=abort_event)
        if abort_event and abort_event.is_set():
            return get_cursor_pos()
        _snap_to_target(tx, ty, tol_sq=1)
        if settle_ms > 0 and _sleep_cancelable(settle_ms / 1000.0, abort_event):
            return get_cursor_pos()
    _send_button(btn, True)
    try:
        if hold_ms > 0:
            time.sleep(hold_ms / 1000.0)
    finally:
        _send_button(btn, False)
    return get_cursor_pos()


def double_click(
    x: int | None = None,
    y: int | None = None,
    button: Literal["left", "right", "middle", "double"] = "left",
    *,
    duration_ms: int = 110,
    hold_ms: int = 25,
    interval_ms: int = 60,
    settle_ms: int = 12,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    """Double-click tuned for Windows 11 Desktop/Explorer/Electron reliability.

    Respects `GetDoubleClickTime()`, settles hover briefly before click 1, and
    keeps click 2 locked to the exact same pixel (Windows `SM_CXDOUBLECLK` is +-2px).
    """
    ensure_dpi_aware()
    raw_btn = str(button or "left").strip().lower()
    btn = "left" if raw_btn == "double" else raw_btn
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")

    eff_hold, eff_interval = _double_click_timings(hold_ms, interval_ms, clicks=2)

    if x is not None and y is not None:
        tx, ty = _clamp_virtual_point(x, y)
        move(tx, ty, duration_ms=duration_ms, abort_event=abort_event)
        if abort_event and abort_event.is_set():
            return get_cursor_pos()
        _snap_to_target(tx, ty, tol_sq=1)
        if settle_ms > 0 and _sleep_cancelable(settle_ms / 1000.0, abort_event):
            return get_cursor_pos()
    else:
        tx, ty = get_cursor_pos()

    click(None, None, button=btn, duration_ms=0, hold_ms=eff_hold, abort_event=abort_event)  # type: ignore[arg-type]
    if _sleep_cancelable(eff_interval / 1000.0, abort_event):
        return get_cursor_pos()
    _snap_to_target(tx, ty, tol_sq=1)
    click(None, None, button=btn, duration_ms=0, hold_ms=eff_hold, abort_event=abort_event)  # type: ignore[arg-type]
    return get_cursor_pos()


def triple_click(
    x: int | None = None,
    y: int | None = None,
    button: Literal["left", "right", "middle"] = "left",
    *,
    duration_ms: int = 110,
    hold_ms: int = 20,
    interval_ms: int = 45,
    settle_ms: int = 12,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    """Triple-click locked to exact coordinates within OS `GetDoubleClickTime()`."""
    ensure_dpi_aware()
    btn = str(button or "left").strip().lower()
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")

    eff_hold, eff_interval = _double_click_timings(hold_ms, interval_ms, clicks=3)

    if x is not None and y is not None:
        tx, ty = _clamp_virtual_point(x, y)
        move(tx, ty, duration_ms=duration_ms, abort_event=abort_event)
        if abort_event and abort_event.is_set():
            return get_cursor_pos()
        _snap_to_target(tx, ty, tol_sq=1)
        if settle_ms > 0 and _sleep_cancelable(settle_ms / 1000.0, abort_event):
            return get_cursor_pos()
    else:
        tx, ty = get_cursor_pos()

    for i in range(3):
        if i > 0:
            if _sleep_cancelable(eff_interval / 1000.0, abort_event):
                return get_cursor_pos()
            _snap_to_target(tx, ty, tol_sq=1)
        click(None, None, button=btn, duration_ms=0, hold_ms=eff_hold, abort_event=abort_event)  # type: ignore[arg-type]
    return get_cursor_pos()


def right_click(
    x: int | None = None,
    y: int | None = None,
    *,
    duration_ms: int = 110,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    return click(x, y, button="right", duration_ms=duration_ms, abort_event=abort_event)


def middle_click(
    x: int | None = None,
    y: int | None = None,
    *,
    duration_ms: int = 110,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    return click(x, y, button="middle", duration_ms=duration_ms, abort_event=abort_event)


def drag(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    *,
    button: Literal["left", "right", "middle"] = "left",
    move_duration_ms: int = 90,
    drag_duration_ms: int = 200,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    ensure_dpi_aware()
    btn = str(button or "left").strip().lower()
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")
    sx, sy = _clamp_virtual_point(x1, y1)
    ex, ey = _clamp_virtual_point(x2, y2)
    move(sx, sy, duration_ms=move_duration_ms, abort_event=abort_event)
    if abort_event and abort_event.is_set():
        return get_cursor_pos()
    _snap_to_target(sx, sy, tol_sq=1)
    if _sleep_cancelable(0.012, abort_event):
        return get_cursor_pos()
    _send_button(btn, True)
    try:
        if _sleep_cancelable(0.025, abort_event):
            return get_cursor_pos()
        move(ex, ey, duration_ms=max(20, drag_duration_ms), abort_event=abort_event)
        _sleep_cancelable(0.02, abort_event)
    finally:
        _send_button(btn, False)
    return get_cursor_pos()


def _clamp_virtual_point(x: int, y: int) -> tuple[int, int]:
    vleft, vtop, vw, vh = get_virtual_screen_rect()
    cx = max(vleft, min(vleft + max(1, vw) - 1, int(round(x))))
    cy = max(vtop, min(vtop + max(1, vh) - 1, int(round(y))))
    return cx, cy


def drag_path(
    points: Sequence[tuple[int, int]],
    *,
    button: Literal["left", "right", "middle"] = "left",
    hold: bool = True,
    duration_ms: int = 700,
    move_duration_ms: int = 70,
    abort_event: threading.Event | None = None,
    on_point: Callable[[int, int], None] | None = None,
) -> tuple[int, int]:
    """Glide smoothly along a continuous sequence of (x, y) screen pixels.

    Uses arc-length pacing via `time.perf_counter()`, stamps every `SendInput`
    event with `DIVE_MAGIC`, throttles `on_point(x, y)` to ~60 Hz (plus endpoints),
    and guarantees button release in `finally:` even when `abort_event` fires.
    """
    ensure_dpi_aware()
    btn = str(button or "left").strip().lower()
    if btn not in _BUTTON_FLAGS:
        raise ValueError(f"Unknown mouse button: {button!r}")
    if not points:
        return get_cursor_pos()

    pts = [_clamp_virtual_point(px, py) for px, py in points]
    move(pts[0][0], pts[0][1], duration_ms=move_duration_ms, abort_event=abort_event)
    if abort_event and abort_event.is_set():
        return get_cursor_pos()

    def _emit_cb(x: int, y: int) -> None:
        if on_point is not None:
            try:
                on_point(x, y)
            except Exception as exc:
                _log.debug("drag_path on_point callback error: %s", exc)

    pressed = False
    try:
        with high_res_timer(1):
            if hold:
                _send_button(btn, True)
                pressed = True
                if _sleep_cancelable(0.02, abort_event):
                    return get_cursor_pos()

            _emit_cb(pts[0][0], pts[0][1])
            last_cb_t = time.perf_counter()

            if len(pts) >= 2:
                cum: list[float] = [0.0]
                for i in range(1, len(pts)):
                    dx = pts[i][0] - pts[i - 1][0]
                    dy = pts[i][1] - pts[i - 1][1]
                    cum.append(cum[-1] + math.hypot(dx, dy))
                total_len = cum[-1]
                dur_s = max(0.01, duration_ms / 1000.0)
                n_seg = len(pts) - 1
                t0 = time.perf_counter()

                for i in range(1, len(pts)):
                    if abort_event and abort_event.is_set():
                        break
                    frac = (cum[i] / total_len) if total_len > 0.0 else (i / n_seg)
                    target_t = t0 + dur_s * frac
                    rem = target_t - time.perf_counter()
                    if rem > 0.001:
                        if _sleep_cancelable(rem, abort_event):
                            break
                    px, py = pts[i]
                    _send_abs_move(px, py)
                    now = time.perf_counter()
                    if i == n_seg or (now - last_cb_t) >= (1.0 / 60.0):
                        _emit_cb(px, py)
                        last_cb_t = now

            if hold and not (abort_event and abort_event.is_set()):
                _sleep_cancelable(0.02, abort_event)
    finally:
        if pressed:
            _send_button(btn, False)
    return get_cursor_pos()


def drag_circle(
    cx: int,
    cy: int,
    radius_px: int,
    *,
    steps: int = 144,
    duration_ms: int = 850,
    start_angle_deg: float = 0.0,
    button: Literal["left", "right", "middle"] = "left",
    hold: bool = True,
    close_overshoot_deg: float = 4.0,
    abort_event: threading.Event | None = None,
    on_point: Callable[[int, int], None] | None = None,
) -> tuple[int, int]:
    """Trace a mathematically round pixel circle centered at (cx, cy)."""
    ensure_dpi_aware()
    n = max(12, int(steps))
    r = max(1, int(round(radius_px)))
    total_deg = 360.0 + float(close_overshoot_deg)
    pts: list[tuple[int, int]] = []
    for i in range(n + 1):
        theta = math.radians(start_angle_deg + total_deg * (i / n))
        pts.append((int(round(cx + r * math.cos(theta))), int(round(cy + r * math.sin(theta)))))
    return drag_path(
        pts,
        button=button,
        hold=hold,
        duration_ms=duration_ms,
        abort_event=abort_event,
        on_point=on_point,
    )


def drag_infinity(
    cx: int,
    cy: int,
    radius_px: int,
    *,
    steps: int = 144,
    duration_ms: int = 950,
    button: Literal["left", "right", "middle"] = "left",
    hold: bool = False,
    abort_event: threading.Event | None = None,
    on_point: Callable[[int, int], None] | None = None,
) -> tuple[int, int]:
    """Trace a smooth parametric figure-8 (infinity) curve centered at (cx, cy)."""
    ensure_dpi_aware()
    n = max(24, int(steps))
    r = max(1, int(round(radius_px)))
    rx = r * 1.45
    ry = r * 0.95
    pts: list[tuple[int, int]] = []
    for i in range(n + 1):
        t = 2.0 * math.pi * (i / n)
        pts.append((int(round(cx + rx * math.sin(t))), int(round(cy + ry * math.sin(2.0 * t) * 0.5))))
    return drag_path(
        pts,
        button=button,
        hold=hold,
        duration_ms=duration_ms,
        abort_event=abort_event,
        on_point=on_point,
    )


def scroll(
    amount: int,
    x: int | None = None,
    y: int | None = None,
    *,
    duration_ms: int = 80,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    """Vertical wheel scroll in notches (positive = up, negative = down)."""
    ensure_dpi_aware()
    if x is not None and y is not None:
        move(x, y, duration_ms=duration_ms, abort_event=abort_event)
    if abort_event and abort_event.is_set():
        return get_cursor_pos()
    delta = int(round(amount * 120))
    _send_inputs([_make_mouse_input(0, 0, _MOUSEEVENTF_WHEEL, delta)])
    return get_cursor_pos()


def hscroll(
    amount: int,
    x: int | None = None,
    y: int | None = None,
    *,
    duration_ms: int = 80,
    abort_event: threading.Event | None = None,
) -> tuple[int, int]:
    """Horizontal wheel scroll in notches (positive = right, negative = left)."""
    ensure_dpi_aware()
    if x is not None and y is not None:
        move(x, y, duration_ms=duration_ms, abort_event=abort_event)
    if abort_event and abort_event.is_set():
        return get_cursor_pos()
    delta = int(round(amount * 120))
    _send_inputs([_make_mouse_input(0, 0, _MOUSEEVENTF_HWHEEL, delta)])
    return get_cursor_pos()


def _vk_input(vk: int, is_up: bool) -> INPUT:
    scan = int(user32.MapVirtualKeyW(vk, 0)) & 0xFFFF
    flags = _KEYEVENTF_KEYUP if is_up else 0
    if vk in EXTENDED_KEYS:
        flags |= _KEYEVENTF_EXTENDEDKEY
    return _make_key_input(vk, scan, flags)


def _parse_combo(keys: str) -> list[int]:
    s = str(keys or "").strip()
    if not s:
        raise ValueError("Empty key combo")
    parts = [p.strip() for p in s.split("+")]
    # Standalone "+" -> ["", ""]; trailing plus key e.g. "ctrl++" or "ctrl + +" -> [..., "", ""].
    if len(parts) >= 2 and parts[-1] == "" and parts[-2] == "":
        parts = parts[:-2] + ["+"]
    if any(not p for p in parts):
        raise ValueError(f"Invalid key combo: {keys!r}")
    return [resolve_vk(p) for p in parts]


def key_down(keys: str) -> None:
    """Press and hold a key or '+'-separated combo."""
    vks = _parse_combo(keys)
    _send_inputs([_vk_input(vk, False) for vk in vks])


def key_up(keys: str) -> None:
    """Release a key or '+'-separated combo (reverse order)."""
    vks = _parse_combo(keys)
    _send_inputs([_vk_input(vk, True) for vk in reversed(vks)])


def press(keys: str, *, repeat: int = 1, hold_ms: int = 15, delay_ms: int = 25) -> None:
    """Press and release a key or '+'-separated hotkey combo (always releases modifiers)."""
    vks = _parse_combo(keys)
    reps = max(1, min(100, int(repeat)))
    for r in range(reps):
        if len(vks) == 1 and hold_ms <= 0:
            _send_inputs([_vk_input(vks[0], False), _vk_input(vks[0], True)])
        else:
            _send_inputs([_vk_input(vk, False) for vk in vks])
            try:
                if hold_ms > 0:
                    time.sleep(hold_ms / 1000.0)
            finally:
                _send_inputs([_vk_input(vk, True) for vk in reversed(vks)])
        if r < reps - 1 and delay_ms > 0:
            time.sleep(delay_ms / 1000.0)


def hotkey(keys: str, *, repeat: int = 1, hold_ms: int = 15, delay_ms: int = 25) -> None:
    """Alias for `press(keys)` matching AgyPhone's keyboardControl API."""
    press(keys, repeat=repeat, hold_ms=hold_ms, delay_ms=delay_ms)


def send_media_vk(vk: int) -> None:
    """Send a single media/volume virtual key stamped with DIVE_MAGIC."""
    _send_inputs([_vk_input(vk, False), _vk_input(vk, True)])


def type_text(text: str, *, delay_ms: int = 0) -> None:
    """Type arbitrary Unicode text (Cyrillic, Ukrainian, English, emoji) without layout switch.

    Uses UTF-16LE code units with KEYEVENTF_UNICODE so surrogate pairs (emoji) work cleanly.
    When delay_ms == 0, sends events in compact batches for blazing speed.
    """
    if not text:
        return
    # Normalize CRLF and bare CR so every line break sends a single Enter press.
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    d = max(0, min(200, int(delay_ms)))
    if d == 0:
        batch: list[INPUT] = []
        for ch in normalized:
            if ch == "\n":
                batch.append(_vk_input(0x0D, False))
                batch.append(_vk_input(0x0D, True))
            elif ch == "\t":
                batch.append(_vk_input(0x09, False))
                batch.append(_vk_input(0x09, True))
            else:
                cp = ord(ch)
                if 0xD800 <= cp <= 0xDFFF:
                    continue
                raw = ch.encode("utf-16-le")
                for i in range(0, len(raw), 2):
                    unit = int.from_bytes(raw[i : i + 2], "little")
                    batch.append(_make_key_input(0, unit, _KEYEVENTF_UNICODE))
                    batch.append(_make_key_input(0, unit, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP))
            if len(batch) >= 128:
                sent, err = _send_inputs_ex(batch)
                batch.clear()
                if err == 5 or sent == 0:
                    return
        if batch:
            _send_inputs_ex(batch)
        return

    chars = [ch for ch in normalized if ch in ("\n", "\t") or not (0xD800 <= ord(ch) <= 0xDFFF)]
    last_idx = len(chars) - 1
    for idx, ch in enumerate(chars):
        if ch == "\n":
            sent, err = _send_inputs_ex([_vk_input(0x0D, False), _vk_input(0x0D, True)])
        elif ch == "\t":
            sent, err = _send_inputs_ex([_vk_input(0x09, False), _vk_input(0x09, True)])
        else:
            raw = ch.encode("utf-16-le")
            seq: list[INPUT] = []
            for i in range(0, len(raw), 2):
                unit = int.from_bytes(raw[i : i + 2], "little")
                seq.append(_make_key_input(0, unit, _KEYEVENTF_UNICODE))
                seq.append(_make_key_input(0, unit, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP))
            sent, err = _send_inputs_ex(seq)
        if err == 5 or sent == 0:
            return
        if idx < last_idx:
            time.sleep(d / 1000.0)


def _open_clipboard_retry(retries: int = 8, delay_s: float = 0.015) -> None:
    last_err: Exception | None = None
    for _ in range(retries):
        try:
            win32clipboard.OpenClipboard()
            return
        except Exception as exc:
            last_err = exc
            time.sleep(delay_s)
    if last_err is not None:
        raise last_err


def clipboard_get() -> str:
    """Read Unicode text from the Windows clipboard (empty string if non-text/empty)."""
    _open_clipboard_retry()
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
            return data if isinstance(data, str) else ""
        return ""
    finally:
        win32clipboard.CloseClipboard()


def clipboard_begin_plain_text_read(sentinel: str) -> str | None:
    """Atomically guard READ_PAGE's temporary clipboard use.

    Only plain Unicode text (and Windows' text-format aliases) can be safely
    restored by our text helpers. Refuse images, HTML, files, custom formats,
    and unreadable clipboards before any mutation. None means truly empty.
    """
    _open_clipboard_retry()
    try:
        formats = set()
        fmt = 0
        while True:
            fmt = win32clipboard.EnumClipboardFormats(fmt)
            if not fmt:
                break
            formats.add(fmt)
        plain = {win32con.CF_UNICODETEXT, win32con.CF_TEXT, win32con.CF_OEMTEXT, win32con.CF_LOCALE}
        if formats - plain or (formats and win32con.CF_UNICODETEXT not in formats):
            raise ValueError("clipboard contains formats READ_PAGE cannot safely restore")
        original = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) if formats else None
        if original is not None and not isinstance(original, str):
            raise ValueError("clipboard text unavailable")
        win32clipboard.EmptyClipboard()
        try:
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, sentinel)
        except Exception:
            if original is not None:
                win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, original)
            raise
        return original
    finally:
        win32clipboard.CloseClipboard()


def clipboard_set(text: str) -> None:
    """Write Unicode text to the Windows clipboard."""
    _open_clipboard_retry()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, str(text))
    finally:
        win32clipboard.CloseClipboard()


def clipboard_clear() -> None:
    """Clear the Windows clipboard."""
    _open_clipboard_retry()
    try:
        win32clipboard.EmptyClipboard()
    finally:
        win32clipboard.CloseClipboard()


class UserOverrideGuard:
    """Low-level hook watcher that detects physical user mouse takeover & emergency stop hotkeys.

    Runs WH_MOUSE_LL and WH_KEYBOARD_LL on a dedicated background thread with a Win32 message loop.
    Events stamped with `dwExtraInfo == magic` (DIVE_MAGIC) or marked `LLMHF_INJECTED`/`LLKHF_INJECTED`
    are instantaneously ignored so agent cursor glides never trigger self-override.

    Typical usage:
        guard = UserOverrideGuard(
            on_override=lambda reason, info: abort_event.set(),
            on_emergency_stop=lambda hk: stop_all(),
            move_threshold_px=14,
            esc_stops=True,
        )
        guard.start()
        guard.arm()     # while agent is actively acting
        ...
        guard.disarm()  # idle
        guard.stop()
    """

    def __init__(
        self,
        on_override: Callable[[str, dict[str, int | str]], None] | None = None,
        on_emergency_stop: Callable[[str], None] | None = None,
        *,
        move_threshold_px: int = 14,
        ignore_all_injected: bool = True,
        magic: int = DIVE_MAGIC,
        esc_stops: bool = True,
        enable_keyboard_hook: bool = True,
        stop_on_any_key: bool = False,
        cooldown_ms: int = 250,
    ) -> None:
        self.on_override = on_override
        self.on_emergency_stop = on_emergency_stop
        self.move_threshold_px = max(2, int(move_threshold_px))
        self.ignore_all_injected = bool(ignore_all_injected)
        self.magic = int(magic)
        self.esc_stops = bool(esc_stops)
        self.enable_keyboard_hook = bool(enable_keyboard_hook)
        self.stop_on_any_key = stop_on_any_key
        self.cooldown_s = max(0.0, cooldown_ms / 1000.0)

        self._lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._armed = False
        self._turn_active = False
        self._overridden = False
        self._anchor: tuple[int, int] | None = None
        self._last_override: dict[str, int | str] | None = None
        self._last_override_ts = 0.0
        self._last_stop_ts = 0.0
        self._last_hook_err_ts = 0.0

        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._ready = threading.Event()
        self._hook_mouse: int = 0
        self._hook_kbd: int = 0
        self._mouse_cb_ref = None
        self._kbd_cb_ref = None
        self._running = False
        self._cb_queue: queue.SimpleQueue[tuple[Callable, tuple] | None] = queue.SimpleQueue()
        self._cb_thread: threading.Thread | None = None
        self._fallback_cb_sem = threading.BoundedSemaphore(2)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def both_hooks_active(self) -> bool:
        return bool(self._running and self._hook_mouse and self._hook_kbd)

    @property
    def is_armed(self) -> bool:
        return self._armed

    @property
    def is_turn_active(self) -> bool:
        return self._turn_active

    def set_turn_active(self, active: bool) -> None:
        """Mark whether an agent turn is active so Esc aborts during LLM thinking too.

        Mouse movement/click override stays strictly tied to `arm()` so accidental
        hand nudges while waiting on LLM do not cancel turns.
        """
        with self._lock:
            self._turn_active = bool(active)

    @property
    def is_overridden(self) -> bool:
        return self._overridden

    @property
    def last_override(self) -> dict[str, int | str] | None:
        with self._lock:
            return dict(self._last_override) if self._last_override is not None else None

    def arm(self) -> None:
        """Start treating physical mouse movement/clicks as user override."""
        ensure_dpi_aware()
        with self._lock:
            self._armed = True
            self._overridden = False
            self._anchor = get_cursor_pos()

    def disarm(self) -> None:
        """Stop triggering override callbacks on mouse events (emergency hotkeys stay active)."""
        with self._lock:
            self._armed = False
            self._anchor = None

    def reset_anchor(self, pos: tuple[int, int] | None = None) -> None:
        """Update the anchor position used to measure physical mouse displacement."""
        with self._lock:
            self._anchor = pos if pos is not None else get_cursor_pos()
            self._overridden = False

    def _evaluate_mouse_locked(
        self, msg: int, x: int, y: int, flags: int, extra_info: int
    ) -> str | None:
        if (extra_info & 0xFFFFFFFFFFFFFFFF) == self.magic:
            return None
        if self.ignore_all_injected and (flags & _LLMHF_INJECTED):
            return None
        if not self._armed:
            return None
        if msg in (_WM_LBUTTONDOWN, _WM_RBUTTONDOWN, _WM_MBUTTONDOWN, _WM_XBUTTONDOWN):
            return "mouse_click"
        if msg in (_WM_MOUSEWHEEL, _WM_MOUSEHWHEEL):
            return "mouse_wheel"
        if msg == _WM_MOUSEMOVE:
            if self._anchor is None:
                self._anchor = (x, y)
                return None
            dx = x - self._anchor[0]
            dy = y - self._anchor[1]
            if dx * dx + dy * dy >= self.move_threshold_px * self.move_threshold_px:
                return "mouse_move"
        return None

    def evaluate_mouse_event(
        self, msg: int, x: int, y: int, flags: int, extra_info: int
    ) -> str | None:
        """Pure event classifier used by the WH_MOUSE_LL hook and unit tests.

        Returns override reason string ("mouse_move", "mouse_click", "mouse_wheel")
        if this event should trigger user override, or None if it should be ignored.
        """
        with self._lock:
            return self._evaluate_mouse_locked(msg, x, y, flags, extra_info)

    def _evaluate_key_locked(
        self, msg: int, vk: int, flags: int, extra_info: int, *, ctrl_down: bool, shift_down: bool
    ) -> str | None:
        if msg not in (_WM_KEYDOWN, _WM_SYSKEYDOWN):
            return None
        if (extra_info & 0xFFFFFFFFFFFFFFFF) == self.magic:
            return None
        if self.ignore_all_injected and (flags & _LLKHF_INJECTED):
            return None
        if self.stop_on_any_key and self._armed:
            return "keyboard"
        if vk == 0x13:  # VK_PAUSE
            return "pause"
        if vk == 0x1B and ctrl_down and shift_down:  # Ctrl+Shift+Esc
            return "ctrl+shift+esc"
        if vk == 0x1B and self.esc_stops and (self._armed or self._turn_active):
            return "esc"
        return None

    def evaluate_key_event(
        self, msg: int, vk: int, flags: int, extra_info: int, *, ctrl_down: bool, shift_down: bool
    ) -> str | None:
        """Pure hotkey classifier for Emergency Stop detection."""
        with self._lock:
            return self._evaluate_key_locked(
                msg, vk, flags, extra_info, ctrl_down=ctrl_down, shift_down=shift_down
            )

    def _log_hook_exc(self, label: str, exc: Exception) -> None:
        now_m = time.monotonic()
        if now_m - self._last_hook_err_ts >= 5.0:
            self._last_hook_err_ts = now_m
            _log.warning("%s error: %s", label, exc)

    def _cb_worker(self) -> None:
        while True:
            item = self._cb_queue.get()
            if item is None:
                break
            cb, args = item
            try:
                cb(*args)
            except Exception as exc:
                _log.warning("UserOverrideGuard callback failed: %s", exc)

    def _enqueue_callback(self, cb: Callable | None, *args: object) -> None:
        if cb is None:
            return
        cbt = self._cb_thread
        if cbt is not None and cbt.is_alive():
            self._cb_queue.put((cb, args))
            return
        # Bounded fallback dispatcher with error containment if called without start().
        if not self._fallback_cb_sem.acquire(blocking=False):
            _log.warning("Dropping override callback because fallback queue is full")
            return

        def _runner() -> None:
            try:
                cb(*args)
            except Exception as exc:
                _log.warning("UserOverrideGuard fallback callback failed: %s", exc)
            finally:
                self._fallback_cb_sem.release()

        threading.Thread(target=_runner, daemon=True, name="agydive-guard-cb").start()

    def _mouse_hook_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code >= 0 and l_param:
            try:
                info = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                msg = int(w_param)
                x = int(info.pt.x)
                y = int(info.pt.y)
                flags = int(info.flags)
                extra = int(info.dwExtraInfo)
                now = time.perf_counter()
                cb = None
                reason: str | None = None
                payload: dict[str, int | str] | None = None
                with self._lock:
                    reason = self._evaluate_mouse_locked(msg, x, y, flags, extra)
                    if reason is not None and not self._overridden and (now - self._last_override_ts) >= self.cooldown_s:
                        payload = {"reason": reason, "x": x, "y": y, "msg": msg}
                        self._overridden = True
                        self._armed = False
                        self._last_override = payload
                        self._last_override_ts = now
                        cb = self.on_override
                if cb is not None and reason is not None and payload is not None:
                    self._enqueue_callback(cb, reason, payload)
            except Exception as exc:
                self._log_hook_exc("WH_MOUSE_LL", exc)
        return user32.CallNextHookEx(self._hook_mouse, n_code, w_param, l_param)

    def _kbd_hook_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code >= 0 and l_param:
            try:
                msg = int(w_param)
                if msg in (_WM_KEYDOWN, _WM_SYSKEYDOWN):
                    info = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                    vk = int(info.vkCode)
                    # Only query modifier state on Esc (avoids GetAsyncKeyState on every global keystroke).
                    if vk == 0x1B:
                        ctrl_down = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
                        shift_down = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
                    else:
                        ctrl_down = False
                        shift_down = False
                    flags = int(info.flags)
                    extra = int(info.dwExtraInfo)
                    now = time.perf_counter()
                    cb = None
                    hk: str | None = None
                    with self._lock:
                        hk = self._evaluate_key_locked(
                            msg, vk, flags, extra, ctrl_down=ctrl_down, shift_down=shift_down
                        )
                        if hk is not None and (now - self._last_stop_ts) >= self.cooldown_s:
                            self._last_stop_ts = now
                            self._overridden = True
                            self._armed = False
                            cb = self.on_emergency_stop
                    if cb is not None and hk is not None:
                        self._enqueue_callback(cb, hk)
            except Exception as exc:
                self._log_hook_exc("WH_KEYBOARD_LL", exc)
        return user32.CallNextHookEx(self._hook_kbd, n_code, w_param, l_param)

    def _unhook_all(self) -> None:
        if self._hook_mouse:
            user32.UnhookWindowsHookEx(self._hook_mouse)
            self._hook_mouse = 0
        if self._hook_kbd:
            user32.UnhookWindowsHookEx(self._hook_kbd)
            self._hook_kbd = 0

    def _thread_main(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        try:
            if self._stop_event.is_set():
                self._running = False
                return
            # Keep ctypes callback objects alive for the lifetime of the hooks.
            self._mouse_cb_ref = _HOOKPROC(self._mouse_hook_proc)
            ctypes.set_last_error(0)
            self._hook_mouse = _user32_err.SetWindowsHookExW(_WH_MOUSE_LL, self._mouse_cb_ref, None, 0) or 0
            if not self._hook_mouse:
                _log.warning("SetWindowsHookExW(WH_MOUSE_LL) failed: winerr=%d", int(ctypes.get_last_error()))
            if self.enable_keyboard_hook and not self._stop_event.is_set():
                self._kbd_cb_ref = _HOOKPROC(self._kbd_hook_proc)
                ctypes.set_last_error(0)
                self._hook_kbd = _user32_err.SetWindowsHookExW(_WH_KEYBOARD_LL, self._kbd_cb_ref, None, 0) or 0
                if not self._hook_kbd:
                    _log.warning("SetWindowsHookExW(WH_KEYBOARD_LL) failed: winerr=%d", int(ctypes.get_last_error()))

            if self._stop_event.is_set():
                self._running = False
                return

            self._running = bool(self._hook_mouse or self._hook_kbd)
            self._ready.set()

            msg = wintypes.MSG()
            while self._running and not self._stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0 or msg.message == _WM_QUIT:
                    break
        finally:
            self._unhook_all()
            self._running = False
            self._thread_id = 0
            self._ready.set()

    def start(self, timeout: float = 2.0) -> bool:
        """Install hooks on a dedicated background thread and wait until ready."""
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return self._running
            self._stop_event.clear()
            self._thread_id = 0
            # Start async callback dispatcher so WH_MOUSE_LL / WH_KEYBOARD_LL never block.
            self._cb_queue = queue.SimpleQueue()
            self._cb_thread = threading.Thread(
                target=self._cb_worker, name="agydive-override-dispatch", daemon=True
            )
            self._cb_thread.start()
            self._ready.clear()
            self._thread = threading.Thread(target=self._thread_main, name="agydive-override-guard", daemon=True)
            self._thread.start()
            ready = self._ready.wait(timeout)
            if not ready:
                self._stop_locked(timeout=min(0.5, timeout))
                return False
            return self._running

    def _stop_locked(self, timeout: float = 1.5) -> None:
        self._stop_event.set()
        self._running = False
        with self._lock:
            self._armed = False
            self._turn_active = False
        tid = self._thread_id
        if tid:
            for _ in range(10):
                if user32.PostThreadMessageW(tid, _WM_QUIT, 0, 0):
                    break
                time.sleep(0.02)
        t = self._thread
        if t is not None and t.is_alive() and threading.current_thread() is not t:
            t.join(timeout=timeout)
        self._thread = None
        self._thread_id = 0
        cbt = self._cb_thread
        if cbt is not None and cbt.is_alive():
            self._cb_queue.put(None)
            if threading.current_thread() is not cbt:
                cbt.join(timeout=min(0.5, timeout))
        self._cb_thread = None

    def stop(self, timeout: float = 1.5) -> None:
        """Unhook cleanly and terminate hook and callback-dispatcher threads."""
        self._stop_event.set()
        self._running = False
        with self._lifecycle_lock:
            self._stop_locked(timeout=timeout)

    def __enter__(self) -> "UserOverrideGuard":
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.stop()
