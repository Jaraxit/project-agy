"""Low-level Win32 per-pixel-alpha layered window primitives via ctypes."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes
from typing import Callable, Optional, Tuple

import numpy as np
from PIL import Image

from agydive.engine._win32 import (
    WDA_EXCLUDEFROMCAPTURE,
    WDA_NONE,
    ensure_dpi_aware as enable_dpi_awareness,
    get_cursor_pos as get_real_cursor_pos,
    get_window_exclude_from_capture,
    high_res_timer,
    set_window_exclude_from_capture,
)

_log = logging.getLogger("project_agy.agydive.overlay.win32")
_last_wndproc_log_ts = 0.0

# Window styles
WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
GWL_EXSTYLE = -20
SWP_FRAMECHANGED = 0x0020

# Window placement & messages
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0
BI_RGB = 0

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_CXSCREEN = 0
SM_CYSCREEN = 1

MONITOR_DEFAULTTONEAREST = 2
MDT_EFFECTIVE_DPI = 0

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

WM_DESTROY = 0x0002
WM_MOUSEACTIVATE = 0x0021
WM_SETCURSOR = 0x0020
WM_SETFOCUS = 0x0007
WM_KILLFOCUS = 0x0008
WM_KEYDOWN = 0x0100
WM_CHAR = 0x0102
WM_DISPLAYCHANGE = 0x007E
WM_DPICHANGED = 0x02E0
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_MOUSELEAVE = 0x02A3

MA_ACTIVATE = 1
MA_NOACTIVATE = 3
TME_LEAVE = 0x00000002
IDC_ARROW = 32512
IDC_IBEAM = 32513
IDC_HAND = 32649
IDC_SIZEALL = 32646

PM_REMOVE = 0x0001
QS_ALLINPUT = 0x04FF

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("hwndTrack", wintypes.HWND),
        ("dwHoverTime", wintypes.DWORD),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    shcore = ctypes.WinDLL("shcore", use_last_error=True)
except OSError:
    shcore = None

# Explicit 64-bit safe prototypes
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalFree.restype = wintypes.HGLOBAL

user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
user32.UnregisterClassW.restype = wintypes.BOOL
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND,
    wintypes.HDC,
    ctypes.POINTER(POINT),
    ctypes.POINTER(SIZE),
    wintypes.HDC,
    ctypes.POINTER(POINT),
    wintypes.COLORREF,
    ctypes.POINTER(BLENDFUNCTION),
    wintypes.DWORD,
]
user32.UpdateLayeredWindow.restype = wintypes.BOOL
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowDisplayAffinity.restype = wintypes.BOOL
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, WPARAM, LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.MsgWaitForMultipleObjects.argtypes = [
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.BOOL,
    wintypes.DWORD,
    wintypes.DWORD,
]
user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.GetDpiForSystem.argtypes = []
user32.GetDpiForSystem.restype = wintypes.UINT
user32.SetCursor.argtypes = [wintypes.HANDLE]
user32.SetCursor.restype = wintypes.HANDLE
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.SetCapture.argtypes = [wintypes.HWND]
user32.SetCapture.restype = wintypes.HWND
user32.ReleaseCapture.argtypes = []
user32.ReleaseCapture.restype = wintypes.BOOL
user32.SetFocus.argtypes = [wintypes.HWND]
user32.SetFocus.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
user32.TrackMouseEvent.restype = wintypes.BOOL
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL

if shcore is not None:
    try:
        shcore.GetDpiForMonitor.argtypes = [
            wintypes.HMONITOR,
            ctypes.c_int,
            ctypes.POINTER(wintypes.UINT),
            ctypes.POINTER(wintypes.UINT),
        ]
        shcore.GetDpiForMonitor.restype = ctypes.c_long
    except AttributeError:
        pass

_registry_lock = threading.Lock()
_registered_classes: dict[str, WNDPROC] = {}
_hwnd_handlers: dict[int, Callable[[int, int, int, int], int]] = {}


def register_hwnd_handler(hwnd: int, handler: Callable[[int, int, int, int], int]) -> None:
    if hwnd:
        with _registry_lock:
            _hwnd_handlers[int(hwnd)] = handler


def unregister_hwnd_handler(hwnd: int) -> None:
    if hwnd:
        with _registry_lock:
            _hwnd_handlers.pop(int(hwnd), None)


def _dispatch_wndproc(hwnd: int, msg: int, wp: int, lp: int) -> int:
    key = int(hwnd) if hwnd else 0
    with _registry_lock:
        handler = _hwnd_handlers.get(key)
        if msg == WM_DESTROY:
            _hwnd_handlers.pop(key, None)
    if handler is not None:
        try:
            return int(handler(key, int(msg), int(wp), int(lp)))
        except Exception as exc:
            global _last_wndproc_log_ts
            now_m = time.monotonic()
            if now_m - _last_wndproc_log_ts >= 5.0:
                _last_wndproc_log_ts = now_m
                _log.warning("WndProc handler error (msg=0x%X): %s", msg, exc)
    return user32.DefWindowProcW(wintypes.HWND(hwnd), msg, wp, lp)


def get_virtual_screen_bounds() -> Tuple[int, int, int, int]:
    """Return (left, top, right, bottom) covering all connected monitors."""
    left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    if width <= 0 or height <= 0:
        width = user32.GetSystemMetrics(SM_CXSCREEN)
        height = user32.GetSystemMetrics(SM_CYSCREEN)
        left, top = 0, 0
    return (left, top, left + width, top + height)


def get_primary_screen_rect() -> Tuple[int, int, int, int]:
    return (0, 0, user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN))


def get_monitor_work_rect(x: float, y: float) -> Tuple[int, int, int, int]:
    """Return (left, top, right, bottom) work area (excluding taskbar) for (x, y)."""
    pt = POINT(int(round(x)), int(round(y)))
    mon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        r = info.rcWork
        return (r.left, r.top, r.right, r.bottom)
    return get_primary_screen_rect()


def get_dpi_scale(x: float = 0.0, y: float = 0.0) -> float:
    """Return HiDPI scale factor (e.g., 1.0, 1.25, 1.5, 2.0) at (x, y)."""
    if shcore is not None:
        pt = POINT(int(round(x)), int(round(y)))
        mon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        if mon:
            dx = wintypes.UINT(96)
            dy = wintypes.UINT(96)
            if shcore.GetDpiForMonitor(mon, MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                if dx.value > 0:
                    return float(dx.value) / 96.0
    try:
        dpi = user32.GetDpiForSystem()
        if dpi > 0:
            return float(dpi) / 96.0
    except OSError:
        pass
    return 1.0


def _open_clipboard_with_retry(
    hwnd_owner: Optional[int] = None, attempts: int = 3, delay_s: float = 0.01
) -> bool:
    owner = wintypes.HWND(hwnd_owner) if hwnd_owner else None
    for i in range(max(1, attempts)):
        if user32.OpenClipboard(owner):
            return True
        if i + 1 < attempts:
            time.sleep(delay_s)
    return False


def get_clipboard_text(hwnd_owner: Optional[int] = None) -> str:
    if not _open_clipboard_with_retry(hwnd_owner):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_clipboard_text(text: str, hwnd_owner: Optional[int] = None) -> bool:
    if not _open_clipboard_with_retry(hwnd_owner):
        return False
    try:
        user32.EmptyClipboard()
        encoded = (text + "\0").encode("utf-16-le")
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not hmem:
            return False
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            return False
        ctypes.memmove(ptr, encoded, len(encoded))
        kernel32.GlobalUnlock(hmem)
        if not user32.SetClipboardData(CF_UNICODETEXT, hmem):
            kernel32.GlobalFree(hmem)
            return False
        return True
    finally:
        user32.CloseClipboard()


def set_window_click_through(hwnd: int, enabled: bool) -> bool:
    """Toggle WS_EX_TRANSPARENT on an HWND (call from owning window thread to avoid races).

    No Python lock is held across SetWindowLongPtrW/SetWindowPos because Win32 dispatches
    synchronous style/frame messages to the owning window thread.
    """
    if not hwnd:
        return False
    h = wintypes.HWND(hwnd)
    ex_style = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    new_style = (ex_style | WS_EX_TRANSPARENT) if enabled else (ex_style & ~WS_EX_TRANSPARENT)
    if new_style != ex_style:
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            h,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_FRAMECHANGED | SWP_NOZORDER,
        )
    return bool(user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & WS_EX_TRANSPARENT) == bool(enabled)


def get_window_click_through(hwnd: int) -> bool:
    if not hwnd:
        return False
    return bool(user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE) & WS_EX_TRANSPARENT)


def force_foreground_window(hwnd: int) -> bool:
    """Reliably restore focus to another app window using AttachThreadInput fallback."""
    if not hwnd or not user32.IsWindow(wintypes.HWND(hwnd)):
        return False
    target = wintypes.HWND(hwnd)
    if user32.SetForegroundWindow(target):
        return True
    cur_fg = user32.GetForegroundWindow()
    my_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(cur_fg, None) if cur_fg else 0
    tgt_tid = user32.GetWindowThreadProcessId(target, None)
    attached_fg = False
    attached_tgt = False
    try:
        if fg_tid and fg_tid != my_tid:
            attached_fg = bool(user32.AttachThreadInput(my_tid, fg_tid, True))
        if tgt_tid and tgt_tid != my_tid and tgt_tid != fg_tid:
            attached_tgt = bool(user32.AttachThreadInput(my_tid, tgt_tid, True))
        return bool(user32.SetForegroundWindow(target))
    finally:
        if attached_tgt:
            user32.AttachThreadInput(my_tid, tgt_tid, False)
        if attached_fg:
            user32.AttachThreadInput(my_tid, fg_tid, False)


def ensure_window_class(class_name: str) -> None:
    with _registry_lock:
        if class_name in _registered_classes:
            return
        trampoline = WNDPROC(_dispatch_wndproc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = 0
        wc.lpfnWndProc = trampoline
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = hinst
        wc.hIcon = None
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        wc.hbrBackground = None
        wc.lpszMenuName = None
        wc.lpszClassName = class_name
        wc.hIconSm = None
        ctypes.set_last_error(0)
        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if atom == 0:
            err = ctypes.get_last_error()
            # 1410 = ERROR_CLASS_ALREADY_EXISTS
            if err != 1410:
                raise OSError(err, f"RegisterClassExW failed for {class_name}")
        _registered_classes[class_name] = trampoline


def _image_to_premul_bgra_bytes(image: Image.Image) -> Tuple[bytes, int, int]:
    """Fast pure-C Pillow premultiply + BGRa pack (zero numpy overhead)."""
    pm = image if image.mode == "RGBa" else image.convert("RGBa")
    return (pm.tobytes("raw", "BGRa"), pm.width, pm.height)


def _round_dib_dim(dim: int) -> int:
    """Round DIB dimension up to 64px (<512) or 128px (>=512) bucket to eliminate churn."""
    bucket = 128 if dim >= 512 else 64
    return max(bucket, ((dim + bucket - 1) // bucket) * bucket)


class LayeredSurface:
    """Hardware-friendly per-pixel-alpha Win32 layered popup window with bucketed DIB reuse."""

    def __init__(
        self,
        class_name: str,
        title: str,
        *,
        click_through: bool = True,
        no_activate: bool = True,
        exclude_from_capture: bool = True,
        wndproc: Optional[Callable[[int, int, int, int], int]] = None,
    ) -> None:
        self.class_name = class_name
        self.click_through = click_through
        self.no_activate = no_activate
        self._exclude_from_capture = exclude_from_capture
        self._visible = False
        self._x = 0
        self._y = 0
        self._w = 0
        self._h = 0
        self._dib_w = 0
        self._dib_h = 0
        self._mem_dc: Optional[int] = None
        self._bitmap: Optional[int] = None
        self._old_bitmap: Optional[int] = None
        self._bits_ptr: int = 0
        self._dib_view: Optional[np.ndarray] = None
        self._blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        self._handler = wndproc
        self.hwnd: int = 0

        ensure_window_class(class_name)

        ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
        if no_activate:
            ex_style |= WS_EX_NOACTIVATE
        if click_through:
            ex_style |= WS_EX_TRANSPARENT

        hinst = kernel32.GetModuleHandleW(None)
        ctypes.set_last_error(0)
        hwnd = user32.CreateWindowExW(
            ex_style,
            class_name,
            title,
            WS_POPUP,
            0,
            0,
            1,
            1,
            None,
            None,
            hinst,
            None,
        )
        if not hwnd:
            raise OSError(ctypes.get_last_error(), f"CreateWindowExW failed for {title}")
        self.hwnd = int(hwnd)
        try:
            if wndproc is not None:
                register_hwnd_handler(self.hwnd, wndproc)
            ctypes.set_last_error(0)
            mem_dc = int(gdi32.CreateCompatibleDC(None) or 0)
            if not mem_dc:
                raise OSError(ctypes.get_last_error(), f"CreateCompatibleDC failed for {title}")
            self._mem_dc = mem_dc
            if exclude_from_capture:
                set_window_exclude_from_capture(self.hwnd, True)
        except Exception:
            self.destroy()
            raise

    @property
    def visible(self) -> bool:
        return self._visible

    @property
    def constant_alpha(self) -> int:
        return int(self._blend.SourceConstantAlpha)

    @property
    def rect(self) -> Tuple[int, int, int, int]:
        return (self._x, self._y, self._x + self._w, self._y + self._h)

    @property
    def size(self) -> Tuple[int, int]:
        return (self._w, self._h)

    def _free_dib(self) -> None:
        if self._bitmap:
            if self._mem_dc and self._old_bitmap:
                gdi32.SelectObject(wintypes.HDC(self._mem_dc), wintypes.HGDIOBJ(self._old_bitmap))
                self._old_bitmap = None
            gdi32.DeleteObject(wintypes.HGDIOBJ(self._bitmap))
            self._bitmap = None
        self._bits_ptr = 0
        self._dib_view = None
        self._dib_w = 0
        self._dib_h = 0

    def _ensure_dib(self, w: int, h: int) -> None:
        # Reuse existing DIB whenever request fits unless dramatically oversized.
        if self._bitmap and w <= self._dib_w and h <= self._dib_h:
            oversized = (
                self._dib_w * self._dib_h > 512 * 512
                and w * 2 < self._dib_w
                and h * 2 < self._dib_h
            )
            if not oversized:
                return
        self._free_dib()

        cap_w = _round_dib_dim(w)
        cap_h = _round_dib_dim(h)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = cap_w
        bmi.bmiHeader.biHeight = -cap_h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bmi.bmiHeader.biSizeImage = cap_w * cap_h * 4

        bits = ctypes.c_void_p()
        ctypes.set_last_error(0)
        hbmp = gdi32.CreateDIBSection(
            None,
            ctypes.byref(bmi),
            DIB_RGB_COLORS,
            ctypes.byref(bits),
            None,
            0,
        )
        if not hbmp or not bits.value:
            raise OSError(ctypes.get_last_error(), "CreateDIBSection failed")
        self._bitmap = int(hbmp)
        self._bits_ptr = int(bits.value)
        self._old_bitmap = int(gdi32.SelectObject(wintypes.HDC(self._mem_dc), wintypes.HGDIOBJ(self._bitmap)))
        self._dib_w = cap_w
        self._dib_h = cap_h
        arr_type = ctypes.c_uint8 * (cap_w * cap_h * 4)
        self._dib_view = np.frombuffer(arr_type.from_address(self._bits_ptr), dtype=np.uint8).reshape(
            (cap_h, cap_w, 4)
        )

    def _blit_to_dib(self, src_bytes: bytes | np.ndarray, w: int, h: int) -> None:
        if isinstance(src_bytes, np.ndarray):
            if w == self._dib_w and src_bytes.flags.c_contiguous:
                ctypes.memmove(self._bits_ptr, src_bytes.ctypes.data, w * h * 4)
            elif self._dib_view is not None:
                np.copyto(self._dib_view[:h, :w, :], src_bytes[:h, :w, :])
            return
        if w == self._dib_w:
            ctypes.memmove(self._bits_ptr, src_bytes, w * h * 4)
        elif self._dib_view is not None:
            src_view = np.frombuffer(src_bytes, dtype=np.uint8).reshape((h, w, 4))
            np.copyto(self._dib_view[:h, :w, :], src_view)

    def present(
        self,
        bgra_or_image: np.ndarray | Image.Image,
        x: int,
        y: int,
        *,
        alpha: int = 255,
    ) -> None:
        """Upload premultiplied BGRA pixels and show the layered window at (x, y)."""
        if not self.hwnd or not self._mem_dc:
            return
        if isinstance(bgra_or_image, Image.Image):
            raw, w, h = _image_to_premul_bgra_bytes(bgra_or_image)
            if w <= 0 or h <= 0:
                self.hide()
                return
            self._ensure_dib(w, h)
            self._blit_to_dib(raw, w, h)
        else:
            buf = (
                bgra_or_image
                if (bgra_or_image.dtype == np.uint8 and bgra_or_image.flags.c_contiguous)
                else np.ascontiguousarray(bgra_or_image, dtype=np.uint8)
            )
            h, w = buf.shape[0], buf.shape[1]
            if w <= 0 or h <= 0:
                self.hide()
                return
            self._ensure_dib(w, h)
            self._blit_to_dib(buf, w, h)

        self._blend.SourceConstantAlpha = max(0, min(255, int(alpha)))
        pt_dst = POINT(int(x), int(y))
        sz = SIZE(w, h)
        pt_src = POINT(0, 0)
        ctypes.set_last_error(0)
        ok = user32.UpdateLayeredWindow(
            wintypes.HWND(self.hwnd),
            None,
            ctypes.byref(pt_dst),
            ctypes.byref(sz),
            wintypes.HDC(self._mem_dc),
            ctypes.byref(pt_src),
            0,
            ctypes.byref(self._blend),
            ULW_ALPHA,
        )
        if not ok:
            _log.warning("UpdateLayeredWindow failed (hwnd=0x%X, winerr=%d)", self.hwnd, ctypes.get_last_error())
            return
        self._x, self._y, self._w, self._h = int(x), int(y), w, h
        if not self._visible:
            user32.ShowWindow(wintypes.HWND(self.hwnd), SW_SHOWNOACTIVATE)
            user32.SetWindowPos(
                wintypes.HWND(self.hwnd),
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
            )
            self._visible = True
            # Verify DWM display affinity stuck after first ShowWindow
            if self._exclude_from_capture and not get_window_exclude_from_capture(self.hwnd):
                set_window_exclude_from_capture(self.hwnd, True)

    def move(self, x: int, y: int, *, alpha: int | None = None) -> None:
        """Move window with zero pixel re-upload (or optional constant-alpha tweak)."""
        if not self.hwnd or not self._visible:
            return
        ix, iy = int(x), int(y)
        if alpha is None and ix == self._x and iy == self._y:
            return
        if alpha is not None:
            new_alpha = max(0, min(255, int(alpha)))
            self._blend.SourceConstantAlpha = new_alpha
            pt_dst = POINT(ix, iy)
            ctypes.set_last_error(0)
            ok = bool(
                user32.UpdateLayeredWindow(
                    wintypes.HWND(self.hwnd),
                    None,
                    ctypes.byref(pt_dst),
                    None,
                    None,
                    None,
                    0,
                    ctypes.byref(self._blend),
                    ULW_ALPHA,
                )
            )
            if not ok:
                _log.warning("UpdateLayeredWindow(move) failed (winerr=%d)", ctypes.get_last_error())
                return
            if ix != self._x or iy != self._y:
                self.ensure_topmost()
        else:
            ctypes.set_last_error(0)
            ok = bool(
                user32.SetWindowPos(
                    wintypes.HWND(self.hwnd),
                    HWND_TOPMOST,
                    ix,
                    iy,
                    0,
                    0,
                    SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
                )
            )
            if not ok:
                _log.warning("SetWindowPos(move) failed (winerr=%d)", ctypes.get_last_error())
                return
        self._x, self._y = ix, iy

    def ensure_topmost(self) -> None:
        if self.hwnd and self._visible:
            user32.SetWindowPos(
                wintypes.HWND(self.hwnd),
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
            )

    def hide(self) -> None:
        if self.hwnd and self._visible:
            user32.ShowWindow(wintypes.HWND(self.hwnd), SW_HIDE)
            self._visible = False

    def set_exclude_from_capture(self, exclude: bool) -> bool:
        self._exclude_from_capture = exclude
        return set_window_exclude_from_capture(self.hwnd, exclude)

    def set_click_through(self, enabled: bool) -> bool:
        self.click_through = bool(enabled)
        return set_window_click_through(self.hwnd, self.click_through)

    def set_no_activate(self, no_activate: bool) -> None:
        if not self.hwnd or self.no_activate == no_activate:
            return
        h = wintypes.HWND(self.hwnd)
        ex_style = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
        if no_activate:
            ex_style |= WS_EX_NOACTIVATE
        else:
            ex_style &= ~WS_EX_NOACTIVATE
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex_style)
        self.no_activate = no_activate

    def destroy(self) -> None:
        self._free_dib()
        if self._mem_dc:
            gdi32.DeleteDC(wintypes.HDC(self._mem_dc))
            self._mem_dc = None
        if self.hwnd:
            hwnd = self.hwnd
            self.hwnd = 0
            unregister_hwnd_handler(hwnd)
            user32.DestroyWindow(wintypes.HWND(hwnd))
        self._handler = None
        self._visible = False
