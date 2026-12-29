"""Zero-spawn window management, CoreAudio COM controller, and app/URL launcher."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import difflib
import logging
import os
import re
import shutil
import threading
import time
from typing import Any
import winreg

from ._win32 import (
    GUID,
    com_qi,
    com_release,
    com_vcall,
    dwmapi,
    ensure_com_initialized,
    ensure_dpi_aware,
    get_window_rect,
    get_window_text,
    kernel32,
    ole32,
    psapi,
    register_com_thread_cleanup,
    shell32,
    user32,
)
from .input_ctl import send_media_vk

_log = logging.getLogger("project_agy.agydive.windows_audio")

__all__ = [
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
]

# Win32 constants
_SW_RESTORE = 9
_SW_SHOW = 5
_SW_MINIMIZE = 6
_SW_MAXIMIZE = 3
_WM_CLOSE = 0x0010
_DWMWA_CLOAKED = 14
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TH32CS_SNAPPROCESS = 0x00000002

# COM / CoreAudio constants
_CLSCTX_ALL = 23
_eRender = 0
_eConsole = 0
_eMultimedia = 1

_CLSID_MMDeviceEnumerator = GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_IAudioEndpointVolume = GUID.from_str("5CDF2C82-841E-4546-9722-0CF74078229A")
_IID_IAudioSessionManager2 = GUID.from_str("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
_IID_IAudioSessionControl2 = GUID.from_str("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
_IID_ISimpleAudioVolume = GUID.from_str("87CE5498-68D6-44E5-9215-6DA47EF883D8")

_MEDIA_VK_MAP: dict[str, int] = {
    "volume_mute": 0xAD,
    "mute_toggle": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
    "next": 0xB0,
    "media_next": 0xB0,
    "prev": 0xB1,
    "media_prev": 0xB1,
    "stop": 0xB2,
    "media_stop": 0xB2,
    "play_pause": 0xB3,
    "media_play_pause": 0xB3,
}

# Explicit 64-bit safe prototypes
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsZoomed.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindowAsync.restype = wintypes.BOOL
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
user32.MoveWindow.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

shell32.ShellExecuteW.argtypes = [
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.c_int,
]
shell32.ShellExecuteW.restype = wintypes.HINSTANCE
shell32.SHGetKnownFolderPath.argtypes = [
    ctypes.POINTER(GUID),
    wintypes.DWORD,
    wintypes.HANDLE,
    ctypes.POINTER(ctypes.c_void_p),
]
shell32.SHGetKnownFolderPath.restype = ctypes.c_long
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
ole32.CoTaskMemFree.restype = None
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

_FOLDERID_Desktop = GUID.from_str("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")
_FOLDERID_PublicDesktop = GUID.from_str("C4AA340D-F20F-4863-AFEF-F87EF2E6BA25")
_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4
_SHELL_EXEC_ERRORS: dict[int, str] = {
    0: "Out of memory or resources",
    2: "File not found",
    3: "Path not found",
    5: "Access denied",
    8: "Out of memory",
    11: "Invalid executable",
    26: "Sharing violation",
    27: "Incomplete file association",
    29: "DDE failed",
    31: "No application associated with file type",
    32: "DLL not found",
}
_DESKTOP_CLASS_NAMES = frozenset({"Progman", "WorkerW"})
_DESKTOP_QUERY_PREFIX_RE = re.compile(
    r"^(?:папку|папка|ярлык|файл|приложение|программу|folder|shortcut|file|app)\s+",
    re.IGNORECASE,
)
_URI_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]{1,}):")
_ALLOWED_URI_SCHEMES = frozenset({
    "http",
    "https",
    "mailto",
    "ms-settings",
    "ms-windows-store",
    "ms-calculator",
    "ms-clock",
    "ms-photos",
    "tel",
    "tg",
    "discord",
    "spotify",
    "steam",
})
_SAFE_SHELL_URI_RE = re.compile(r"^shell:[A-Za-z0-9_.\-\\{}]+$", re.IGNORECASE)
_EXPLORER_CMD_RE = re.compile(r'^(?:"explorer(?:\.exe)?"|explorer(?:\.exe)?)\s+(.+)$', re.IGNORECASE)
_DRIVE_PATH_RE = re.compile(r"^[a-zA-Z]:[\\/]")
_CONTROL_CHAR_RE = re.compile(r"[\x00\r\n]")


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
psapi.GetProcessMemoryInfo.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
    wintypes.DWORD,
]
psapi.GetProcessMemoryInfo.restype = wintypes.BOOL


@dataclass(slots=True)
class WindowInfo:
    hwnd: int
    title: str
    process: str
    pid: int
    left: int
    top: int
    right: int
    bottom: int
    width: int
    height: int
    visible: bool
    minimized: bool
    maximized: bool
    foreground: bool


@dataclass(slots=True)
class DesktopItem:
    name: str
    stem: str
    path: str
    is_dir: bool
    is_shortcut: bool
    ext: str
    source: str  # "user" or "public"


@dataclass(slots=True)
class AudioStatus:
    volume_percent: int
    muted: bool


@dataclass(slots=True)
class AudioSessionInfo:
    pid: int
    process: str
    state: str
    volume_percent: int
    muted: bool


def _process_name_from_pid(pid: int) -> str:
    if pid <= 0:
        return ""
    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            name = os.path.basename(buf.value)
            if name.lower().endswith(".exe"):
                return name[:-4]
            return name
        return ""
    finally:
        kernel32.CloseHandle(h)


def _is_cloaked(hwnd: int) -> bool:
    val = wintypes.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return hr == 0 and val.value != 0


def _build_window_info(
    hwnd: int,
    fg_hwnd: int,
    pid_cache: dict[int, str] | None = None,
    *,
    title: str | None = None,
) -> WindowInfo:
    if title is None:
        title = get_window_text(hwnd)
    pid_val = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
    pid = int(pid_val.value)
    if pid_cache is not None and pid in pid_cache:
        proc = pid_cache[pid]
    else:
        proc = _process_name_from_pid(pid)
        if pid_cache is not None:
            pid_cache[pid] = proc
    l, t, r, b = get_window_rect(hwnd)
    return WindowInfo(
        hwnd=int(hwnd),
        title=title,
        process=proc,
        pid=pid,
        left=l,
        top=t,
        right=r,
        bottom=b,
        width=max(0, r - l),
        height=max(0, b - t),
        visible=bool(user32.IsWindowVisible(hwnd)),
        minimized=bool(user32.IsIconic(hwnd)),
        maximized=bool(user32.IsZoomed(hwnd)),
        foreground=int(hwnd) == fg_hwnd,
    )


def list_windows(
    *,
    include_untitled: bool = False,
    include_invisible: bool = False,
    skip_cloaked: bool = True,
) -> list[WindowInfo]:
    """Enumerate top-level Windows rapidly with zero subprocess overhead."""
    ensure_dpi_aware()
    fg_hwnd = int(user32.GetForegroundWindow() or 0)
    pid_cache: dict[int, str] = {}
    results: list[WindowInfo] = []

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not include_invisible and not user32.IsWindowVisible(hwnd):
            return True
        if skip_cloaked and _is_cloaked(hwnd):
            return True
        title = get_window_text(hwnd)
        if not include_untitled and not title:
            return True
        results.append(_build_window_info(hwnd, fg_hwnd, pid_cache, title=title))
        return True

    user32.EnumWindows(_ENUM_WINDOWS_PROC(_cb), 0)
    return results


def get_foreground_window() -> WindowInfo | None:
    ensure_dpi_aware()
    fg = int(user32.GetForegroundWindow() or 0)
    if not fg:
        return None
    return _build_window_info(fg, fg)


def is_desktop_foreground() -> bool:
    """Return True when the Windows Desktop (`Progman`/`WorkerW`) has foreground focus."""
    fg = int(user32.GetForegroundWindow() or 0)
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(64)
    n = int(user32.GetClassNameW(fg, buf, 64))
    if n <= 0:
        return False
    return buf.value in _DESKTOP_CLASS_NAMES


def find_windows(target: str | int) -> list[WindowInfo]:
    """Find visible windows matching an hwnd (int) or case-insensitive title/process substring."""
    ensure_dpi_aware()
    if isinstance(target, int):
        if target and user32.IsWindow(target):
            fg = int(user32.GetForegroundWindow() or 0)
            return [_build_window_info(target, fg)]
        return []
    q = str(target or "").strip().lower()
    if not q:
        return []
    return [
        w
        for w in list_windows(skip_cloaked=True)
        if q in w.title.lower() or q in w.process.lower()
    ]


def _force_focus_hwnd(hwnd: int) -> bool:
    """Apply AgyPhone's AttachThreadInput trick to reliably bring a window to foreground."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindowAsync(hwnd, _SW_RESTORE)
        time.sleep(0.03)

    fg = int(user32.GetForegroundWindow() or 0)
    cur_thread = int(kernel32.GetCurrentThreadId())
    dummy = wintypes.DWORD(0)
    fg_thread = int(user32.GetWindowThreadProcessId(fg, ctypes.byref(dummy))) if fg else 0
    target_thread = int(user32.GetWindowThreadProcessId(hwnd, ctypes.byref(dummy)))

    attached_fg = False
    attached_target = False
    try:
        if fg_thread and fg_thread != cur_thread:
            attached_fg = bool(user32.AttachThreadInput(cur_thread, fg_thread, True))
        if target_thread and target_thread != cur_thread and target_thread != fg_thread:
            attached_target = bool(user32.AttachThreadInput(cur_thread, target_thread, True))
        user32.BringWindowToTop(hwnd)
        user32.ShowWindowAsync(hwnd, _SW_RESTORE if user32.IsIconic(hwnd) else _SW_SHOW)
        ok = bool(user32.SetForegroundWindow(hwnd))
    finally:
        if attached_target:
            user32.AttachThreadInput(cur_thread, target_thread, False)
        if attached_fg:
            user32.AttachThreadInput(cur_thread, fg_thread, False)
    return ok or int(user32.GetForegroundWindow() or 0) == int(hwnd)


def focus_window(target: str | int) -> bool:
    matches = find_windows(target)
    if not matches:
        return False
    return _force_focus_hwnd(matches[0].hwnd)


def minimize_window(target: str | int) -> int:
    matches = find_windows(target)
    for w in matches:
        user32.ShowWindowAsync(w.hwnd, _SW_MINIMIZE)
    return len(matches)


def maximize_window(target: str | int) -> int:
    matches = find_windows(target)
    for w in matches:
        user32.ShowWindowAsync(w.hwnd, _SW_MAXIMIZE)
    if matches:
        _force_focus_hwnd(matches[-1].hwnd)
    return len(matches)


def restore_window(target: str | int) -> int:
    matches = find_windows(target)
    for w in matches:
        user32.ShowWindowAsync(w.hwnd, _SW_RESTORE)
    if matches:
        _force_focus_hwnd(matches[-1].hwnd)
    return len(matches)


def close_window(target: str | int) -> int:
    matches = find_windows(target)
    for w in matches:
        user32.PostMessageW(w.hwnd, _WM_CLOSE, 0, 0)
    return len(matches)


def move_window(target: str | int, x: int, y: int, width: int, height: int) -> int:
    matches = find_windows(target)
    for w in matches:
        if w.minimized or w.maximized:
            # Non-blocking restore avoids hanging on unresponsive external windows.
            user32.ShowWindowAsync(w.hwnd, _SW_RESTORE)
            time.sleep(0.03)
        user32.MoveWindow(w.hwnd, int(x), int(y), int(width), int(height), True)
    return len(matches)


def window_action(
    action: str,
    target: str | int = "",
    bounds: tuple[int, int, int, int] | dict[str, int] | None = None,
) -> dict[str, Any]:
    """Convenience dispatcher matching AgyPhone's windowControl API."""
    act = action.strip().lower()
    if act == "list":
        wins = list_windows()
        return {"ok": True, "action": "list", "windows": wins}
    if act == "foreground":
        return {"ok": True, "action": "foreground", "window": get_foreground_window()}
    if act == "focus":
        ok = focus_window(target)
        return {"ok": ok, "action": "focus", "target": target}
    if act == "minimize":
        n = minimize_window(target)
        return {"ok": n > 0, "action": "minimize", "matched": n}
    if act == "maximize":
        n = maximize_window(target)
        return {"ok": n > 0, "action": "maximize", "matched": n}
    if act == "restore":
        n = restore_window(target)
        return {"ok": n > 0, "action": "restore", "matched": n}
    if act == "close":
        n = close_window(target)
        return {"ok": n > 0, "action": "close", "matched": n}
    if act == "move_resize":
        if bounds is None:
            raise ValueError("bounds is required for move_resize")
        if isinstance(bounds, dict):
            x, y, w, h = bounds["x"], bounds["y"], bounds["width"], bounds["height"]
        else:
            x, y, w, h = bounds
        n = move_window(target, x, y, w, h)
        return {"ok": n > 0, "action": "move_resize", "matched": n}
    raise ValueError(f"Unknown window action: {action!r}")


class _ThreadAudioState:
    """Holds per-thread COM pointers released deterministically on the owning thread."""

    def __init__(self) -> None:
        self.owner_tid: int = threading.get_ident()
        self.p_enum: ctypes.c_void_p | None = None
        self.p_vol: ctypes.c_void_p | None = None

    def release(self) -> None:
        if threading.get_ident() != self.owner_tid:
            _log.debug("Skipping cross-thread COM Release (owner=%s, current=%s)", self.owner_tid, threading.get_ident())
            return
        for attr in ("p_vol", "p_enum"):
            obj = getattr(self, attr, None)
            if obj is not None:
                try:
                    com_release(obj)
                except Exception as exc:
                    _log.debug("COM release(%s) failed: %s", attr, exc)
                setattr(self, attr, None)


class CoreAudioController:
    """Zero-spawn Windows CoreAudio controller via pure-ctypes raw COM vtable calls.

    Caches per-thread COM pointers inside `_ThreadAudioState` (released via explicit
    `close()`, context manager, or `uninitialize_com_thread()`) so repeated calls
    complete in ~0.1 ms without risking cross-thread Release() inside `__del__`.
    """

    def __init__(self) -> None:
        self._local = threading.local()

    def _state(self) -> _ThreadAudioState:
        st = getattr(self._local, "state", None)
        if st is None:
            st = _ThreadAudioState()
            self._local.state = st
            register_com_thread_cleanup(st.release)
        return st

    def __enter__(self) -> "CoreAudioController":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _get_default_device(self) -> ctypes.c_void_p:
        ensure_com_initialized()
        st = self._state()
        p_enum = st.p_enum
        if p_enum is None or not p_enum.value:
            p_enum = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(
                ctypes.byref(_CLSID_MMDeviceEnumerator),
                None,
                _CLSCTX_ALL,
                ctypes.byref(_IID_IMMDeviceEnumerator),
                ctypes.byref(p_enum),
            )
            if hr != 0 or not p_enum.value:
                raise OSError(f"CoCreateInstance(MMDeviceEnumerator) failed: 0x{hr & 0xFFFFFFFF:08X}")
            st.p_enum = p_enum

        p_dev = ctypes.c_void_p()
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint = slot 4
        hr = com_vcall(
            p_enum,
            4,
            ctypes.c_long,
            [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)],
            _eRender,
            _eMultimedia,
            ctypes.byref(p_dev),
        )
        if hr != 0 or not p_dev.value:
            # Retry once with eConsole
            hr = com_vcall(
                p_enum,
                4,
                ctypes.c_long,
                [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)],
                _eRender,
                _eConsole,
                ctypes.byref(p_dev),
            )
            if hr != 0 or not p_dev.value:
                raise OSError(f"GetDefaultAudioEndpoint failed: 0x{hr & 0xFFFFFFFF:08X}")
        return p_dev

    def _get_endpoint_volume(self) -> ctypes.c_void_p:
        st = self._state()
        if st.p_vol is not None and st.p_vol.value:
            return st.p_vol
        p_dev = self._get_default_device()
        try:
            p_vol = ctypes.c_void_p()
            # IMMDevice::Activate = slot 3
            hr = com_vcall(
                p_dev,
                3,
                ctypes.c_long,
                [ctypes.POINTER(GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                ctypes.byref(_IID_IAudioEndpointVolume),
                _CLSCTX_ALL,
                None,
                ctypes.byref(p_vol),
            )
            if hr != 0 or not p_vol.value:
                raise OSError(f"Activate(IAudioEndpointVolume) failed: 0x{hr & 0xFFFFFFFF:08X}")
            st.p_vol = p_vol
            return p_vol
        finally:
            com_release(p_dev)

    def _invalidate_cache(self) -> None:
        st = getattr(self._local, "state", None)
        if st is not None:
            st.release()

    def _with_retry(self, fn):
        for attempt in range(2):
            try:
                return fn()
            except OSError:
                if attempt == 0:
                    self._invalidate_cache()
                    continue
                raise
        raise RuntimeError("unreachable")

    def close(self) -> None:
        """Release cached COM pointers on the calling thread.

        Other worker threads auto-release their own `_ThreadAudioState` upon thread exit.
        """
        self._invalidate_cache()

    def _get_session_enumerator(self) -> ctypes.c_void_p:
        p_dev = self._get_default_device()
        p_mgr = ctypes.c_void_p()
        try:
            hr = com_vcall(
                p_dev,
                3,
                ctypes.c_long,
                [ctypes.POINTER(GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                ctypes.byref(_IID_IAudioSessionManager2),
                _CLSCTX_ALL,
                None,
                ctypes.byref(p_mgr),
            )
            if hr != 0 or not p_mgr.value:
                raise OSError(f"Activate(IAudioSessionManager2) failed: 0x{hr & 0xFFFFFFFF:08X}")
            p_se = ctypes.c_void_p()
            # IAudioSessionManager2::GetSessionEnumerator = slot 5
            hr = com_vcall(
                p_mgr,
                5,
                ctypes.c_long,
                [ctypes.POINTER(ctypes.c_void_p)],
                ctypes.byref(p_se),
            )
            if hr != 0 or not p_se.value:
                raise OSError(f"GetSessionEnumerator failed: 0x{hr & 0xFFFFFFFF:08X}")
            return p_se
        finally:
            com_release(p_mgr)
            com_release(p_dev)

    def status(self) -> AudioStatus:
        """Read master volume percent (0..100) and mute state."""
        def _op() -> AudioStatus:
            p_vol = self._get_endpoint_volume()
            lvl = ctypes.c_float(0.0)
            muted = wintypes.BOOL(False)
            # IAudioEndpointVolume::GetMasterVolumeLevelScalar = slot 9, GetMute = slot 15
            hr1 = com_vcall(p_vol, 9, ctypes.c_long, [ctypes.POINTER(ctypes.c_float)], ctypes.byref(lvl))
            hr2 = com_vcall(p_vol, 15, ctypes.c_long, [ctypes.POINTER(wintypes.BOOL)], ctypes.byref(muted))
            if hr1 != 0 or hr2 != 0:
                raise OSError(f"AudioEndpointVolume read failed: {hr1}/{hr2}")
            return AudioStatus(volume_percent=int(round(lvl.value * 100.0)), muted=bool(muted.value))
        return self._with_retry(_op)

    def set_volume(self, percent: int) -> AudioStatus:
        """Set master volume (0..100); unmutes automatically when percent > 0."""
        clamped = max(0, min(100, int(round(percent))))

        def _op() -> None:
            empty_guid = GUID()
            p_vol = self._get_endpoint_volume()
            if clamped > 0:
                hr_m = com_vcall(
                    p_vol, 14, ctypes.c_long, [wintypes.BOOL, ctypes.POINTER(GUID)], False, ctypes.byref(empty_guid)
                )
                if hr_m != 0:
                    raise OSError(f"SetMute(False) failed: 0x{hr_m & 0xFFFFFFFF:08X}")
            # IAudioEndpointVolume::SetMasterVolumeLevelScalar = slot 7
            hr = com_vcall(
                p_vol,
                7,
                ctypes.c_long,
                [ctypes.c_float, ctypes.POINTER(GUID)],
                ctypes.c_float(clamped / 100.0),
                ctypes.byref(empty_guid),
            )
            if hr != 0:
                raise OSError(f"SetMasterVolumeLevelScalar failed: 0x{hr & 0xFFFFFFFF:08X}")

        self._with_retry(_op)
        return self.status()

    def adjust_volume(self, delta: int) -> AudioStatus:
        cur = self.status()
        return self.set_volume(cur.volume_percent + int(delta))

    def set_mute(self, mute: bool, *, also_unmute_sessions: bool = True) -> AudioStatus:
        """Mute or unmute master output. When unmuting, optionally unmutes quiet app sessions."""

        def _op() -> None:
            empty_guid = GUID()
            p_vol = self._get_endpoint_volume()
            # IAudioEndpointVolume::SetMute = slot 14
            hr = com_vcall(
                p_vol,
                14,
                ctypes.c_long,
                [wintypes.BOOL, ctypes.POINTER(GUID)],
                bool(mute),
                ctypes.byref(empty_guid),
            )
            if hr != 0:
                raise OSError(f"SetMute failed: 0x{hr & 0xFFFFFFFF:08X}")

        self._with_retry(_op)
        if not mute and also_unmute_sessions:
            try:
                self.unmute_apps("")
            except Exception as exc:
                _log.debug("set_mute unmute_apps fallback failed: %s", exc)
        return self.status()

    def media_key(self, name: str) -> AudioStatus:
        """Send a media key asynchronously (briefly polls status for volume/mute keys)."""
        key = name.strip().lower()
        vk = _MEDIA_VK_MAP.get(key)
        if vk is None:
            raise ValueError(f"Unknown media key: {name!r}. Valid: {sorted(_MEDIA_VK_MAP)}")
        is_vol_key = vk in (0xAD, 0xAE, 0xAF)
        before = self.status() if is_vol_key else None
        send_media_vk(vk)
        if before is not None:
            deadline = time.perf_counter() + 0.08
            while time.perf_counter() < deadline:
                time.sleep(0.015)
                after = self.status()
                if after != before:
                    return after
        return self.status()

    def _iter_session_entries(self, p_se: ctypes.c_void_p, pid_cache: dict[int, str]):
        """Yield (p_sv, pid, pname, state_str) with HRESULT checks and shared PID cache."""
        count = ctypes.c_int(0)
        # IAudioSessionEnumerator::GetCount = slot 3
        hr = com_vcall(p_se, 3, ctypes.c_long, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(count))
        if hr != 0:
            raise OSError(f"IAudioSessionEnumerator::GetCount failed: 0x{hr & 0xFFFFFFFF:08X}")
        for i in range(int(count.value)):
            p_sc = ctypes.c_void_p()
            p_sc2 = ctypes.c_void_p()
            p_sv = ctypes.c_void_p()
            try:
                # IAudioSessionEnumerator::GetSession = slot 4
                hr = com_vcall(
                    p_se,
                    4,
                    ctypes.c_long,
                    [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)],
                    i,
                    ctypes.byref(p_sc),
                )
                if hr != 0 or not p_sc.value:
                    if (hr & 0xFFFFFFFF) == 0x88890004:  # AUDCLNT_E_DEVICE_INVALIDATED
                        raise OSError(f"GetSession device invalidated: 0x{hr & 0xFFFFFFFF:08X}")
                    continue
                hr_sc2, p_sc2 = com_qi(p_sc, _IID_IAudioSessionControl2)
                hr_sv, p_sv = com_qi(p_sc, _IID_ISimpleAudioVolume)
                if hr_sc2 != 0 or hr_sv != 0:
                    continue
                state_val = ctypes.c_int(0)
                hr_st = int(com_vcall(p_sc2, 3, ctypes.c_long, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(state_val)))
                if hr_st < 0:
                    raise OSError(f"IAudioSessionControl::GetState failed: 0x{hr_st & 0xFFFFFFFF:08X}")
                pid_val = wintypes.DWORD(0)
                hr_pid = int(com_vcall(p_sc2, 14, ctypes.c_long, [ctypes.POINTER(wintypes.DWORD)], ctypes.byref(pid_val)))
                if hr_pid < 0:
                    raise OSError(f"IAudioSessionControl2::GetProcessId failed: 0x{hr_pid & 0xFFFFFFFF:08X}")
                # AUDCLNT_S_NO_SINGLE_PROCESS (0x0889000D) is an S_* success code for multi-process/system sessions.
                pid = 0 if (hr_pid & 0xFFFFFFFF) == 0x0889000D else int(pid_val.value)
                pname = pid_cache.get(pid)
                if pname is None:
                    pname = _process_name_from_pid(pid)
                    pid_cache[pid] = pname
                st = "active" if state_val.value == 1 else ("inactive" if state_val.value == 0 else "expired")
                yield p_sv, pid, pname, st
            finally:
                com_release(p_sv)
                com_release(p_sc2)
                com_release(p_sc)

    def list_sessions(self) -> list[AudioSessionInfo]:
        """List all per-application audio sessions on the default render endpoint."""
        return self._with_retry(self._list_sessions_once)

    def _list_sessions_once(self) -> list[AudioSessionInfo]:
        p_se = self._get_session_enumerator()
        sessions: list[AudioSessionInfo] = []
        pid_cache: dict[int, str] = {}
        try:
            for p_sv, pid, pname, st in self._iter_session_entries(p_se, pid_cache):
                lvl = ctypes.c_float(0.0)
                muted = wintypes.BOOL(False)
                hr1 = int(com_vcall(p_sv, 4, ctypes.c_long, [ctypes.POINTER(ctypes.c_float)], ctypes.byref(lvl)))
                hr2 = int(com_vcall(p_sv, 6, ctypes.c_long, [ctypes.POINTER(wintypes.BOOL)], ctypes.byref(muted)))
                if hr1 < 0 or hr2 < 0:
                    raise OSError(f"ISimpleAudioVolume read failed: 0x{hr1 & 0xFFFFFFFF:08X}/0x{hr2 & 0xFFFFFFFF:08X}")
                sessions.append(
                    AudioSessionInfo(
                        pid=pid,
                        process=pname,
                        state=st,
                        volume_percent=int(round(lvl.value * 100.0)),
                        muted=bool(muted.value),
                    )
                )
            return sessions
        finally:
            com_release(p_se)

    def set_app_volume(self, app_name: str, percent: int) -> dict[str, int]:
        """Set per-app session volume (0..100) for all sessions matching app_name substring."""
        return self._with_retry(lambda: self._set_app_volume_once(app_name, percent))

    def _set_app_volume_once(self, app_name: str, percent: int) -> dict[str, int]:
        clamped = max(0, min(100, int(round(percent))))
        q = str(app_name or "").strip().lower()
        empty_guid = GUID()
        matched = 0
        pid_cache: dict[int, str] = {}
        p_se = self._get_session_enumerator()
        try:
            for p_sv, _pid, pname, _st in self._iter_session_entries(p_se, pid_cache):
                if q and q not in pname.lower():
                    continue
                if clamped > 0:
                    hr_m = int(
                        com_vcall(
                            p_sv, 5, ctypes.c_long, [wintypes.BOOL, ctypes.POINTER(GUID)], False, ctypes.byref(empty_guid)
                        )
                    )
                    if hr_m < 0:
                        raise OSError(f"ISimpleAudioVolume::SetMute failed: 0x{hr_m & 0xFFFFFFFF:08X}")
                hr_v = int(
                    com_vcall(
                        p_sv,
                        3,
                        ctypes.c_long,
                        [ctypes.c_float, ctypes.POINTER(GUID)],
                        ctypes.c_float(clamped / 100.0),
                        ctypes.byref(empty_guid),
                    )
                )
                if hr_v < 0:
                    raise OSError(f"ISimpleAudioVolume::SetMasterVolume failed: 0x{hr_v & 0xFFFFFFFF:08X}")
                matched += 1
            return {"matched": matched, "volume_percent": clamped}
        finally:
            com_release(p_se)

    def unmute_apps(self, app_filter: str = "") -> dict[str, Any]:
        """Unmute matching app audio sessions (lifts only truly 0% volume to a gentle 35%)."""
        return self._with_retry(lambda: self._unmute_apps_once(app_filter))

    def _unmute_apps_once(self, app_filter: str = "") -> dict[str, Any]:
        q = str(app_filter or "").strip().lower()
        empty_guid = GUID()
        touched = 0
        pid_cache: dict[int, str] = {}
        sessions: list[AudioSessionInfo] = []
        p_se = self._get_session_enumerator()
        try:
            for p_sv, pid, pname, st in self._iter_session_entries(p_se, pid_cache):
                lvl = ctypes.c_float(0.0)
                muted = wintypes.BOOL(False)
                hr1 = int(com_vcall(p_sv, 4, ctypes.c_long, [ctypes.POINTER(ctypes.c_float)], ctypes.byref(lvl)))
                hr2 = int(com_vcall(p_sv, 6, ctypes.c_long, [ctypes.POINTER(wintypes.BOOL)], ctypes.byref(muted)))
                if hr1 < 0 or hr2 < 0:
                    raise OSError(f"ISimpleAudioVolume read failed: 0x{hr1 & 0xFFFFFFFF:08X}/0x{hr2 & 0xFFFFFFFF:08X}")
                cur_lvl = float(lvl.value)
                cur_muted = bool(muted.value)
                if (not q or q in pname.lower()) and (cur_muted or cur_lvl == 0.0):
                    if cur_muted:
                        hr_m = int(
                            com_vcall(
                                p_sv, 5, ctypes.c_long, [wintypes.BOOL, ctypes.POINTER(GUID)], False, ctypes.byref(empty_guid)
                            )
                        )
                        if hr_m < 0:
                            raise OSError(f"ISimpleAudioVolume::SetMute failed: 0x{hr_m & 0xFFFFFFFF:08X}")
                        cur_muted = False
                    if cur_lvl == 0.0:
                        hr_v = int(
                            com_vcall(
                                p_sv,
                                3,
                                ctypes.c_long,
                                [ctypes.c_float, ctypes.POINTER(GUID)],
                                ctypes.c_float(0.35),
                                ctypes.byref(empty_guid),
                            )
                        )
                        if hr_v < 0:
                            raise OSError(f"ISimpleAudioVolume::SetMasterVolume failed: 0x{hr_v & 0xFFFFFFFF:08X}")
                        cur_lvl = 0.35
                    touched += 1
                sessions.append(
                    AudioSessionInfo(
                        pid=pid,
                        process=pname,
                        state=st,
                        volume_percent=int(round(cur_lvl * 100.0)),
                        muted=cur_muted,
                    )
                )
            return {"unmuted_count": touched, "sessions": sessions}
        finally:
            com_release(p_se)


def _known_folder_path(folder_id: GUID, fallback: str) -> str:
    ptr = ctypes.c_void_p()
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(ptr))
    if hr == 0 and ptr.value:
        try:
            p = ctypes.wstring_at(ptr.value)
            if p:
                return p
        finally:
            ole32.CoTaskMemFree(ptr)
    return fallback


def get_desktop_dirs() -> list[tuple[str, str]]:
    """Return existing (source, path) tuples for User Desktop and Public Desktop."""
    user_fb = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
    pub_fb = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")
    candidates = [
        ("user", _known_folder_path(_FOLDERID_Desktop, user_fb)),
        ("public", _known_folder_path(_FOLDERID_PublicDesktop, pub_fb)),
    ]
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for src, path in candidates:
        if not path:
            continue
        norm = os.path.normcase(os.path.abspath(path))
        if norm in seen or not os.path.isdir(path):
            continue
        seen.add(norm)
        out.append((src, path))
    return out


def list_desktop_items(*, include_hidden: bool = False) -> list[DesktopItem]:
    """Enumerate files, folders, and `.lnk` shortcuts from User + Public Desktop (<1 ms)."""
    items: list[DesktopItem] = []
    for src, root in get_desktop_dirs():
        try:
            with os.scandir(root) as it:
                for entry in it:
                    name = entry.name
                    if not include_hidden and name.lower() == "desktop.ini":
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        attrs = getattr(st, "st_file_attributes", 0)
                        if not include_hidden and (attrs & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM)):
                            continue
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    stem, ext = (name, "") if is_dir else os.path.splitext(name)
                    ext_l = ext.lower()
                    items.append(
                        DesktopItem(
                            name=name,
                            stem=stem,
                            path=entry.path,
                            is_dir=is_dir,
                            is_shortcut=(ext_l in (".lnk", ".url")),
                            ext=ext_l,
                            source=src,
                        )
                    )
        except OSError:
            continue
    return items


def _norm_desktop_text(text: str) -> str:
    s = str(text or "").strip().strip('"\'«»`')
    s = re.sub(r"\s+", " ", s)
    s = s.casefold().replace("ё", "е")
    if s.endswith(".lnk"):
        s = s[:-4].strip()
    return s


def resolve_desktop_item(
    query: str,
    *,
    include_hidden: bool = False,
    prefer_dirs: bool = False,
    items: list[DesktopItem] | None = None,
) -> DesktopItem | None:
    """Fuzzy case-insensitive Cyrillic/Latin lookup on User + Public Desktop.

    Ranking: exact name/stem -> prefix -> substring -> SequenceMatcher ratio (>= 0.72).
    """
    raw = str(query or "").strip().strip('"\'«»`')
    if not raw:
        return None
    q_full = _norm_desktop_text(raw)
    stripped = _DESKTOP_QUERY_PREFIX_RE.sub("", raw).strip()
    q_core = _norm_desktop_text(stripped) if stripped and stripped != raw else q_full
    if not q_core:
        return None
    if not prefer_dirs and re.search(r"(?i)\b(папк[ауие]|folder)\b", raw):
        prefer_dirs = True

    candidates = items if items is not None else list_desktop_items(include_hidden=include_hidden)
    best_item: DesktopItem | None = None
    best_key: tuple[int, float, int, int, int] = (-1, -1.0, 0, 0, 0)

    for item in candidates:
        n_name = _norm_desktop_text(item.name)
        n_stem = _norm_desktop_text(item.stem)
        tier = -1
        score = 0.0
        for q in (q_full, q_core):
            if not q:
                continue
            if n_name == q or n_stem == q:
                tier = max(tier, 4)
                score = max(score, 1.0)
            elif n_stem.startswith(q) or n_name.startswith(q):
                if tier < 3:
                    tier = 3
                score = max(score, len(q) / max(1, len(n_stem)))
            elif q in n_stem or q in n_name:
                if tier < 2:
                    tier = 2
                score = max(score, len(q) / max(1, len(n_stem)))
            else:
                ratio = max(
                    difflib.SequenceMatcher(None, q, n_stem).ratio(),
                    difflib.SequenceMatcher(None, q, n_name).ratio(),
                )
                if ratio >= 0.72:
                    if tier < 1:
                        tier = 1
                    score = max(score, ratio)
        if tier < 0:
            continue
        dir_bonus = 1 if (prefer_dirs and item.is_dir) else 0
        src_bonus = 1 if item.source == "user" else 0
        # Prefer higher tier, dir match (if requested), higher similarity, user desktop, shorter name.
        key = (tier, round(score, 4), dir_bonus, src_bonus, -len(n_stem))
        if key > best_key:
            best_key = key
            best_item = item
    return best_item


def _strip_outer_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1].strip()
    return s


def _lookup_app_path(name: str) -> str | None:
    """Resolve Windows App Paths registry entries (e.g. chrome.exe, msedge.exe)."""
    cleaned = _strip_outer_quotes(name)
    if not cleaned or any(sep in cleaned for sep in ("\\", "/")):
        return None
    cands = [cleaned] if cleaned.lower().endswith(".exe") else [f"{cleaned}.exe", cleaned]
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for cand in cands:
            try:
                with winreg.OpenKey(
                    root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{cand}"
                ) as key:
                    val, _ = winreg.QueryValueEx(key, None)
                    if isinstance(val, str):
                        path = os.path.expandvars(_strip_outer_quotes(val))
                        if path and os.path.exists(path):
                            return path
            except OSError:
                continue
    return None


def _wait_for_new_window(
    before_hwnds: set[int],
    wait_ms: int,
    *,
    expected_hint: str = "",
) -> WindowInfo | None:
    hint = expected_hint.strip().lower()
    deadline = time.perf_counter() + max(0, int(wait_ms)) / 1000.0
    fallback: WindowInfo | None = None
    while time.perf_counter() < deadline:
        wins = list_windows(skip_cloaked=True)
        for w in wins:
            if w.hwnd not in before_hwnds and w.visible and not w.minimized:
                if not hint:
                    return w
                if hint in w.process.lower() or hint in w.title.lower():
                    return w
                if fallback is None:
                    fallback = w
        time.sleep(0.12)
    return fallback


def _is_explicit_fs_path(raw: str, expanded: str) -> bool:
    return bool(
        _DRIVE_PATH_RE.match(expanded)
        or expanded.startswith("\\\\")
        or expanded.startswith(".")
        or "\\" in raw
        or "/" in raw
    )


def _validate_uri_target(uri: str) -> tuple[bool, str | None]:
    m = _URI_SCHEME_RE.match(uri)
    if not m:
        return True, None
    scheme = m.group(1).lower()
    if scheme == "shell":
        if _SAFE_SHELL_URI_RE.match(uri):
            return True, None
        return False, f"Unsafe or malformed shell URI: {uri!r}"
    if scheme not in _ALLOWED_URI_SCHEMES:
        return False, f"Blocked URI scheme: {scheme!r}"
    return True, None


def _validate_shell_args(extra_args: str, *, for_explorer_dir: bool = False) -> str | None:
    if not extra_args:
        return None
    if _CONTROL_CHAR_RE.search(extra_args):
        return "Arguments contain forbidden control characters"
    if for_explorer_dir and extra_args.lstrip().startswith(("/", "-")):
        return "Explorer switch injection blocked for directory target"
    return None


def open_path_verified(
    path_or_query: str,
    args: str = "",
    *,
    prefer_desktop: bool = True,
    cwd: str | None = None,
    show: bool = True,
    wait_window_ms: int = 0,
) -> dict[str, Any]:
    """Open a folder, file, shortcut, safe URL/URI, app exe, or fuzzy Desktop item.

    Applies a URI scheme allowlist (blocking ``file:``, ``ms-msdt:``, etc.), blocks
    control characters and explorer flag injection, and avoids letting bare CWD files
    shadow Desktop items, PATH executables, or Windows App Paths registry entries.
    """
    raw = str(path_or_query or "").strip()
    extra_args = str(args or "").strip()
    if not raw:
        return {
            "ok": False,
            "code": 2,
            "target": "",
            "args": extra_args,
            "resolved_path": None,
            "kind": "empty",
            "error": "Target is empty",
        }
    if _CONTROL_CHAR_RE.search(raw):
        return {
            "ok": False,
            "code": 5,
            "target": raw,
            "args": extra_args,
            "resolved_path": None,
            "kind": "blocked",
            "error": "Target contains forbidden control characters",
        }
    arg_err = _validate_shell_args(extra_args)
    if arg_err:
        return {
            "ok": False,
            "code": 5,
            "target": raw,
            "args": extra_args,
            "resolved_path": None,
            "kind": "blocked",
            "error": arg_err,
        }

    # Unwrap `explorer <target>` cleanly when passed as a single string.
    m_exp = _EXPLORER_CMD_RE.match(raw)
    if m_exp and not extra_args:
        raw = m_exp.group(1).strip()

    unquoted = _strip_outer_quotes(raw)
    expanded = os.path.expandvars(os.path.expanduser(unquoted))
    explicit_path = _is_explicit_fs_path(unquoted, expanded)

    target = unquoted
    exec_args = extra_args
    resolved_path: str | None = None
    expected_hint = ""
    kind = "shell"

    if unquoted.lower().startswith("shell:"):
        ok_uri, uri_err = _validate_uri_target(unquoted)
        if not ok_uri or extra_args:
            return {
                "ok": False,
                "code": 5,
                "target": unquoted,
                "args": extra_args,
                "resolved_path": None,
                "kind": "blocked_uri",
                "error": uri_err or "Extra arguments are not allowed for shell: URIs",
            }
        target = "explorer.exe"
        exec_args = unquoted
        resolved_path = unquoted
        kind = "shell_uri"
    elif _URI_SCHEME_RE.match(unquoted) and not _DRIVE_PATH_RE.match(unquoted):
        ok_uri, uri_err = _validate_uri_target(unquoted)
        if not ok_uri or extra_args:
            return {
                "ok": False,
                "code": 5,
                "target": unquoted,
                "args": extra_args,
                "resolved_path": None,
                "kind": "blocked_uri",
                "error": uri_err or "Extra arguments are not allowed for URI targets",
            }
        target = unquoted
        exec_args = ""
        kind = "uri"
    elif explicit_path and os.path.isdir(expanded):
        dir_err = _validate_shell_args(extra_args, for_explorer_dir=True)
        if dir_err:
            return {
                "ok": False,
                "code": 5,
                "target": expanded,
                "args": extra_args,
                "resolved_path": None,
                "kind": "blocked",
                "error": dir_err,
            }
        full = os.path.abspath(expanded)
        target = "explorer.exe"
        exec_args = f'"{full}"' if not extra_args else f'"{full}" {extra_args}'
        resolved_path = full
        expected_hint = os.path.basename(full)
        kind = "dir"
    elif explicit_path and os.path.exists(expanded):
        full = os.path.abspath(expanded)
        target = full
        resolved_path = full
        expected_hint = os.path.splitext(os.path.basename(full))[0]
        kind = "shortcut" if full.lower().endswith(".lnk") else "file"
    else:
        matched = False
        if prefer_desktop and not _DRIVE_PATH_RE.match(expanded):
            item = resolve_desktop_item(unquoted)
            if item is not None:
                resolved_path = item.path
                expected_hint = item.stem
                if item.is_dir:
                    dir_err = _validate_shell_args(extra_args, for_explorer_dir=True)
                    if dir_err:
                        return {
                            "ok": False,
                            "code": 5,
                            "target": item.path,
                            "args": extra_args,
                            "resolved_path": None,
                            "kind": "blocked",
                            "error": dir_err,
                        }
                    target = "explorer.exe"
                    exec_args = f'"{item.path}"' if not extra_args else f'"{item.path}" {extra_args}'
                    kind = "desktop_dir"
                else:
                    target = item.path
                    kind = "desktop_shortcut" if item.is_shortcut else "desktop_file"
                matched = True

        # Always resolve PATH executables and Windows App Paths regardless of prefer_desktop.
        if not matched and not _DRIVE_PATH_RE.match(expanded):
            found_exe = shutil.which(unquoted)
            if found_exe:
                target = found_exe
                resolved_path = found_exe
                expected_hint = os.path.splitext(os.path.basename(found_exe))[0]
                kind = "exe"
                matched = True
            else:
                reg_exe = _lookup_app_path(unquoted)
                if reg_exe:
                    target = reg_exe
                    resolved_path = reg_exe
                    expected_hint = os.path.splitext(os.path.basename(reg_exe))[0]
                    kind = "app_path"
                    matched = True

        # Only check bare CWD entries after Desktop / PATH / App Paths lookups fail.
        if not matched and not explicit_path and os.path.exists(expanded):
            full = os.path.abspath(expanded)
            if os.path.isdir(full):
                dir_err = _validate_shell_args(extra_args, for_explorer_dir=True)
                if dir_err:
                    return {
                        "ok": False,
                        "code": 5,
                        "target": full,
                        "args": extra_args,
                        "resolved_path": None,
                        "kind": "blocked",
                        "error": dir_err,
                    }
                target = "explorer.exe"
                exec_args = f'"{full}"' if not extra_args else f'"{full}" {extra_args}'
                resolved_path = full
                expected_hint = os.path.basename(full)
                kind = "dir"
            else:
                target = full
                resolved_path = full
                expected_hint = os.path.splitext(os.path.basename(full))[0]
                kind = "shortcut" if full.lower().endswith(".lnk") else "file"
            matched = True

        if not matched:
            msg = (
                f"Path not found: {expanded}"
                if _DRIVE_PATH_RE.match(expanded)
                else f"Target not found: {unquoted}"
            )
            return {
                "ok": False,
                "code": 2,
                "target": expanded if _DRIVE_PATH_RE.match(expanded) else raw,
                "args": extra_args,
                "resolved_path": None,
                "kind": "not_found",
                "error": msg,
            }

    before_hwnds = {w.hwnd for w in list_windows(skip_cloaked=True)} if wait_window_ms > 0 else set()
    t0 = time.perf_counter()
    res = shell32.ShellExecuteW(
        None,
        "open",
        target,
        exec_args or None,
        cwd or None,
        _SW_SHOW if show else 0,
    )
    code = int(res) if res else 0
    ok = code > 32
    out: dict[str, Any] = {
        "ok": ok,
        "code": code,
        "target": target,
        "args": exec_args,
        "resolved_path": resolved_path,
        "kind": kind,
        "error": None if ok else _SHELL_EXEC_ERRORS.get(code, f"ShellExecuteW failed (code={code})"),
    }
    if ok and wait_window_ms > 0:
        win = _wait_for_new_window(before_hwnds, wait_window_ms, expected_hint=expected_hint)
        out["waited_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        out["window_hwnd"] = win.hwnd if win else 0
        out["window_title"] = win.title if win else ""
    return out


def launch(
    target: str,
    args: str = "",
    *,
    cwd: str | None = None,
    show: bool = True,
) -> dict[str, Any]:
    """Launch an application, file, or allowlisted URI scheme (e.g. `ms-settings:`) via ShellExecuteW."""
    t = str(target or "").strip()
    if not t:
        raise ValueError("target is required")
    if _CONTROL_CHAR_RE.search(t) or _CONTROL_CHAR_RE.search(str(args or "")):
        return {"ok": False, "code": 5, "target": t, "args": args, "error": "Control characters blocked"}
    if not _DRIVE_PATH_RE.match(t):
        ok_uri, uri_err = _validate_uri_target(t)
        if not ok_uri:
            return {"ok": False, "code": 5, "target": t, "args": args, "error": uri_err}
    res = shell32.ShellExecuteW(
        None,
        "open",
        t,
        args or None,
        cwd or None,
        _SW_SHOW if show else 0,
    )
    code = int(res) if res else 0
    ok = code > 32
    # ShellExecuteW returns > 32 on success.
    return {
        "ok": ok,
        "code": code,
        "target": t,
        "args": args,
        "error": None if ok else _SHELL_EXEC_ERRORS.get(code, f"ShellExecuteW failed (code={code})"),
    }


def list_processes(query: str = "", limit: int = 40) -> list[dict[str, Any]]:
    """Fast Toolhelp32 process list sorted by working set memory descending."""
    q = str(query or "").strip().lower()
    snap = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap == wintypes.HANDLE(-1).value or not snap:
        return []
    items: list[dict[str, Any]] = []
    pmc = _PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            name = pe.szExeFile
            if not q or q in name.lower():
                pid = int(pe.th32ProcessID)
                mem_mb = 0.0
                if pid > 0:
                    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                    if h:
                        try:
                            pmc.WorkingSetSize = 0
                            if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                                mem_mb = round(pmc.WorkingSetSize / (1024.0 * 1024.0), 1)
                        finally:
                            kernel32.CloseHandle(h)
                items.append({"pid": pid, "name": name, "mem_mb": mem_mb})
            ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        kernel32.CloseHandle(snap)
    items.sort(key=lambda d: d["mem_mb"], reverse=True)
    return items[: max(1, int(limit))]
