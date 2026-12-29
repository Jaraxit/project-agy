"""Shared Win32/COM primitives, DPI initialization, and constants for AgyDive engine."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import threading
from typing import Any, Callable, Iterator

# Magic dwExtraInfo tag stamped on EVERY mouse/keyboard event injected by AgyDive.
# ASCII 'DIVE' = 0x44495645. Low-level hooks in overlay / UserOverrideGuard check this
# to distinguish agent actions from physical user input instantaneously.
DIVE_MAGIC: int = 0x44495645

# Display affinity constant to hide an overlay window from BitBlt / DXGI capture.
WDA_NONE: int = 0x00000000
WDA_MONITOR: int = 0x00000001
WDA_EXCLUDEFROMCAPTURE: int = 0x00000011

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
ole32 = ctypes.windll.ole32
shell32 = ctypes.windll.shell32
dwmapi = ctypes.windll.dwmapi
psapi = ctypes.windll.psapi
winmm = ctypes.WinDLL("winmm", use_last_error=True)

_dpi_lock = threading.Lock()
_dpi_initialized = False
_timer_lock = threading.Lock()
_timer_refs: dict[int, int] = {}
_com_tls = threading.local()
_vtable_lock = threading.Lock()
_wintype_cache: dict[tuple[Any, tuple[Any, ...]], Any] = {}
_vtable_cache: dict[int, dict[tuple[int, Any, tuple[Any, ...]], Any]] = {}
_DWMWA_EXTENDED_FRAME_BOUNDS = 9

# Explicit 64-bit safe prototypes for common Win32 functions.
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
user32.SetProcessDPIAware.argtypes = []
user32.SetProcessDPIAware.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowDisplayAffinity.restype = wintypes.BOOL
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int

ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = ctypes.c_long
ole32.CoUninitialize.argtypes = []
ole32.CoUninitialize.restype = None
ole32.CoCreateInstance.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p),
]
ole32.CoCreateInstance.restype = ctypes.c_long
ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
ole32.CLSIDFromString.restype = ctypes.c_long
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
winmm.timeBeginPeriod.argtypes = [wintypes.UINT]
winmm.timeBeginPeriod.restype = wintypes.UINT
winmm.timeEndPeriod.argtypes = [wintypes.UINT]
winmm.timeEndPeriod.restype = wintypes.UINT

# ULONG_PTR / SIZE_T compatible pointer-sized unsigned int for dwExtraInfo.
ULONG_PTR = ctypes.c_size_t


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class RGBQUAD(ctypes.Structure):
    _fields_ = [
        ("rgbBlue", ctypes.c_ubyte),
        ("rgbGreen", ctypes.c_ubyte),
        ("rgbRed", ctypes.c_ubyte),
        ("rgbReserved", ctypes.c_ubyte),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", RGBQUAD * 1),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", _INPUT_UNION),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, guid_str: str) -> "GUID":
        s = guid_str.strip()
        if not s.startswith("{"):
            s = "{" + s + "}"
        g = cls()
        hr = ole32.CLSIDFromString(s, ctypes.byref(g))
        if hr != 0:
            raise OSError(f"CLSIDFromString failed for {guid_str}: 0x{hr & 0xFFFFFFFF:08X}")
        return g


def ensure_dpi_aware() -> None:
    """Enable Per-Monitor v2 DPI awareness once per process (idempotent)."""
    global _dpi_initialized
    if _dpi_initialized:
        return
    with _dpi_lock:
        if _dpi_initialized:
            return
        try:
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            ok = bool(user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)))
        except Exception:
            ok = False
        if not ok:
            try:
                shcore = ctypes.windll.shcore
                shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
                shcore.SetProcessDpiAwareness.restype = ctypes.c_long
                # PROCESS_PER_MONITOR_DPI_AWARE = 2 (S_OK=0, E_ACCESSDENIED=0x80070005 if already set)
                hr = int(shcore.SetProcessDpiAwareness(2)) & 0xFFFFFFFF
                ok = hr in (0, 0x80070005)
            except Exception:
                ok = False
        if not ok:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
        _dpi_initialized = True


def get_primary_screen_size() -> tuple[int, int]:
    """Return (width, height) in physical pixels of the primary monitor."""
    ensure_dpi_aware()
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def get_virtual_screen_rect() -> tuple[int, int, int, int]:
    """Return (left, top, width, height) in physical pixels of the virtual desktop."""
    ensure_dpi_aware()
    left = int(user32.GetSystemMetrics(76))   # SM_XVIRTUALSCREEN
    top = int(user32.GetSystemMetrics(77))    # SM_YVIRTUALSCREEN
    width = int(user32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
    height = int(user32.GetSystemMetrics(79)) # SM_CYVIRTUALSCREEN
    if width <= 0 or height <= 0:
        pw, ph = get_primary_screen_size()
        return (0, 0, max(1, pw), max(1, ph))
    return (left, top, width, height)


def get_cursor_pos() -> tuple[int, int]:
    """Return current global cursor (x, y) in physical pixels."""
    ensure_dpi_aware()
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        return (0, 0)
    return int(pt.x), int(pt.y)


def get_window_text(hwnd: int) -> str:
    """Fast Unicode window title reader."""
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


@contextmanager
def high_res_timer(period_ms: int = 1) -> Iterator[None]:
    """Ref-counted Windows scheduler resolution boost (e.g. 1ms while animating/gliding)."""
    p = max(1, int(period_ms))
    acquired = False
    with _timer_lock:
        cnt = _timer_refs.get(p, 0)
        if cnt == 0:
            if winmm.timeBeginPeriod(p) == 0:
                _timer_refs[p] = 1
                acquired = True
        else:
            _timer_refs[p] = cnt + 1
            acquired = True
    try:
        yield
    finally:
        if acquired:
            with _timer_lock:
                cnt = _timer_refs.get(p, 0)
                if cnt <= 1:
                    _timer_refs.pop(p, None)
                    winmm.timeEndPeriod(p)
                else:
                    _timer_refs[p] = cnt - 1


def get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) for hwnd."""
    rc = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return (0, 0, 0, 0)
    return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)


def get_extended_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Return DWM visible frame bounds (no drop shadows), falling back to GetWindowRect."""
    if not hwnd:
        return (0, 0, 0, 0)
    rc = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rc), ctypes.sizeof(rc)
    )
    if hr == 0 and rc.right > rc.left and rc.bottom > rc.top:
        return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
    return get_window_rect(hwnd)


def set_window_exclude_from_capture(hwnd: int, exclude: bool = True) -> bool:
    """Exclude (or re-include) a window from BitBlt and DXGI Desktop Duplication capture.

    Helper for the AgyDive overlay: call with exclude=True on the cursor/bubble
    canvas window so the vision model never sees its own UI blocking targets.
    Requires Windows 10 2004 (build 19041) or later for WDA_EXCLUDEFROMCAPTURE (0x11).
    """
    if not hwnd:
        return False
    affinity = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
    return bool(user32.SetWindowDisplayAffinity(int(hwnd), affinity))


def get_window_exclude_from_capture(hwnd: int) -> bool:
    """Return True if WDA_EXCLUDEFROMCAPTURE is currently active on hwnd."""
    if not hwnd:
        return False
    affinity = wintypes.DWORD(0)
    if not user32.GetWindowDisplayAffinity(int(hwnd), ctypes.byref(affinity)):
        return False
    return affinity.value == WDA_EXCLUDEFROMCAPTURE


# Raw COM vtable helpers (zero comtypes dependency).
_IUnknown_Release_type = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
_IUnknown_QI_type = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)
)


def _get_cached_vcall_fn(obj: ctypes.c_void_p, index: int, restype: Any, argtypes: list[Any]) -> Any:
    ptr = int(obj.value or 0)
    if not ptr:
        raise ValueError("COM interface pointer is null")
    arg_key = tuple(argtypes)
    slot_key = (index, restype, arg_key)
    with _vtable_lock:
        per_obj = _vtable_cache.get(ptr)
        if per_obj is not None:
            fn = per_obj.get(slot_key)
            if fn is not None:
                return fn
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        wt_key = (restype, arg_key)
        proto = _wintype_cache.get(wt_key)
        if proto is None:
            if len(_wintype_cache) > 128:
                _wintype_cache.clear()
            proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *arg_key)
            _wintype_cache[wt_key] = proto
        fn = proto(vtbl[index])
        if per_obj is None:
            if len(_vtable_cache) > 256:
                _vtable_cache.clear()
            per_obj = {}
            _vtable_cache[ptr] = per_obj
        per_obj[slot_key] = fn
        return fn


def com_vcall(obj: ctypes.c_void_p, index: int, restype: Any, argtypes: list[Any], *args: Any) -> Any:
    """Call a COM method by vtable slot index (cached per interface pointer)."""
    fn = _get_cached_vcall_fn(obj, index, restype, argtypes)
    return fn(obj, *args)


def com_qi(obj: ctypes.c_void_p, iid: GUID) -> tuple[int, ctypes.c_void_p]:
    """QueryInterface returning (HRESULT, c_void_p)."""
    out = ctypes.c_void_p()
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = _IUnknown_QI_type(vtbl[0])
    hr = fn(obj, ctypes.byref(iid), ctypes.byref(out))
    return int(hr), out


def com_release(obj: ctypes.c_void_p | None) -> int:
    """Safely release a COM interface pointer if non-null."""
    if obj is None or not obj.value:
        return 0
    ptr = int(obj.value)
    with _vtable_lock:
        _vtable_cache.pop(ptr, None)
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = _IUnknown_Release_type(vtbl[2])
    rc = int(fn(obj))
    obj.value = None
    return rc


def register_com_thread_cleanup(cb: Callable[[], None]) -> None:
    """Register a callback to release thread-owned COM pointers before CoUninitialize()."""
    cbs: list[Callable[[], None]] | None = getattr(_com_tls, "cleanups", None)
    if cbs is None:
        cbs = []
        _com_tls.cleanups = cbs
    if cb not in cbs:
        cbs.append(cb)


def ensure_com_initialized() -> bool:
    """Initialize COM once per thread using COINIT_MULTITHREADED (0x0).

    Avoids leaking CoInitializeEx reference counts on repeated calls. If the thread
    is already initialized as STA (RPC_E_CHANGED_MODE = 0x80010106), leaves it as-is
    and marks owns_com=False so uninitialize_com_thread() never corrupts caller STA.
    """
    if getattr(_com_tls, "initialized", False):
        return bool(getattr(_com_tls, "ok", False))
    hr = int(ole32.CoInitializeEx(None, 0)) & 0xFFFFFFFF
    owns = hr in (0, 1)  # S_OK or S_FALSE
    ok = owns or hr == 0x80010106  # RPC_E_CHANGED_MODE
    _com_tls.initialized = True
    _com_tls.owns_com = owns
    _com_tls.ok = ok
    return ok


def uninitialize_com_thread() -> None:
    """Release thread-registered COM pointers and pair CoUninitialize() if owned."""
    if not getattr(_com_tls, "initialized", False):
        return
    cbs: list[Callable[[], None]] = list(getattr(_com_tls, "cleanups", ()))
    _com_tls.cleanups = []
    for cb in cbs:
        try:
            cb()
        except Exception:
            pass
    owns = bool(getattr(_com_tls, "owns_com", False))
    _com_tls.initialized = False
    _com_tls.owns_com = False
    _com_tls.ok = False
    if owns:
        ole32.CoUninitialize()
