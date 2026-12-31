"""Pure Win32 ctypes Shell_NotifyIconW system tray icon for Project AGY.

Renders dynamic color-coded circular icons using Pillow matching the active
actor (#7C5CFC Antigravity / #00C2A8 Nevada / #64748B Nevada Silent /
#FF8A00 AgyDive) and runs a non-blocking Win32 message loop on a daemon thread.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import importlib.util
from pathlib import Path
import sys
import tempfile
import threading
from typing import Any, Callable

from . import __version__
from .events import get_logger
from .identity import Actor, SILENT_COLOR, get_actor_meta, get_assistant_name

# Win32 constants
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 42
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_APP_UPDATE = WM_USER + 43

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
MF_CHECKED = 0x0008
MF_UNCHECKED = 0x0000
TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

# Menu command IDs
IDM_OPEN_CC = 1001
IDM_MODE_ANTIGRAVITY = 1010
IDM_MODE_NEVADA_VOICE = 1011
IDM_MODE_NEVADA_SILENT = 1012
IDM_MODE_AGYDIVE_GUIDE = 1013
IDM_MODE_AGYDIVE_AUTO = 1014
IDM_TOGGLE_WAKE = 1020
IDM_TOGGLE_GAMING = 1021
IDM_TOGGLE_OVERLAY = 1022
IDM_TEST_CALL = 1030
IDM_PANIC_STOP = 1031
IDM_RESTART = 1040
IDM_EXIT = 1041

_USER32_POST: Any = None
if sys.platform == "win32":
    _USER32_POST = ctypes.WinDLL("user32", use_last_error=True)
    _USER32_POST.PostMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    ]
    _USER32_POST.PostMessageW.restype = wintypes.BOOL


def _hex_to_rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    raw = color.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(c * 2 for c in raw)
    if len(raw) != 6:
        return (0, 194, 168, alpha)
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), alpha)


def render_actor_icon_ico(
    output_path: str | Path,
    *,
    color: str = "#00C2A8",
    silent: bool = False,
    gaming: bool = False,
    busy: bool = False,
    size: int = 64,
) -> Path:
    """Render a crisp anti-aliased actor status badge to an ``.ico`` file."""
    from PIL import Image, ImageDraw

    hi = max(64, int(size) * 2)
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    fill_color = SILENT_COLOR if silent else color
    r, g, b, _ = _hex_to_rgba(fill_color)

    # Outer subtle glow ring when busy or gaming
    pad = int(hi * 0.08)
    if busy:
        draw.ellipse(
            (pad - 4, pad - 4, hi - pad + 4, hi - pad + 4),
            outline=(min(255, r + 40), min(255, g + 40), min(255, b + 40), 190),
            width=max(4, hi // 18),
        )

    # Main filled circle with crisp dark rim for readability on light/dark taskbars
    draw.ellipse(
        (pad, pad, hi - pad, hi - pad),
        fill=(r, g, b, 255),
        outline=(20, 24, 34, 210),
        width=max(3, hi // 24),
    )

    # Subtle top-left specular highlight dot
    spec_r = hi // 6
    cx, cy = int(hi * 0.36), int(hi * 0.32)
    draw.ellipse(
        (cx - spec_r // 2, cy - spec_r // 2, cx + spec_r // 2, cy + spec_r // 2),
        fill=(255, 255, 255, 95),
    )

    # State micro-indicator
    if silent:
        # Clean diagonal slash
        m = int(hi * 0.28)
        draw.line((m, hi - m, hi - m, m), fill=(255, 255, 255, 235), width=max(5, hi // 14))
    elif gaming:
        # Small corner green dot indicating zero-VRAM gaming mode
        dot = int(hi * 0.28)
        draw.ellipse(
            (hi - dot - 6, hi - dot - 6, hi - 6, hi - 6),
            fill=(34, 197, 94, 255),
            outline=(15, 23, 42, 255),
            width=max(2, hi // 32),
        )
    else:
        # Crisp inner core circle
        in_pad = int(hi * 0.33)
        draw.ellipse(
            (in_pad, in_pad, hi - in_pad, hi - in_pad),
            fill=(255, 255, 255, 215),
        )

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48)])
    return target


def _build_win32_types():
    """Lazily define 64-bit-safe ctypes structs/prototypes for Win32 tray API."""
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(
        LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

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

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
        ]

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    return WNDPROC, WNDCLASSEXW, NOTIFYICONDATAW, POINT


class TrayIcon:
    """Thread-isolated Windows system tray icon with dynamic actor badge & menu."""

    def __init__(
        self,
        *,
        on_action: Callable[[str], Any] | None = None,
        get_state: Callable[[], dict[str, Any]] | None = None,
        tooltip_prefix: str = "Project AGY",
    ) -> None:
        self._on_action = on_action
        self._get_state = get_state
        self._tooltip_prefix = tooltip_prefix
        self._logger = get_logger("tray")

        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._running = False
        self._hwnd: int | None = None
        self._hicon: int | None = None
        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None

        self._actor = Actor.NEVADA.value
        self._silent = False
        self._gaming = False
        self._busy = False
        self._wake_enabled = True
        self._overlay_enabled = True
        self._agydive_mode = "auto"
        self._chain_label = "NEVADA"
        self._state_text = "idle"
        self._icon_seq = 0
        self._wndproc_ref: Any = None  # prevent GC

    def start(self, wait_timeout: float = 2.0) -> bool:
        """Start the tray icon message loop on a daemon thread."""
        if sys.platform != "win32":
            self._logger.info("Tray icon disabled on non-Windows platform")
            return False
        if importlib.util.find_spec("PIL") is None:
            self._logger.warning("Pillow unavailable; system tray icon disabled")
            return False

        with self._lock:
            if self._running:
                return True
            self._running = True
            self._ready.clear()
            self._tmpdir = tempfile.TemporaryDirectory(prefix="project_agy_tray_")
            self._thread = threading.Thread(
                target=self._run_loop, name="project-agy-tray", daemon=True
            )
            self._thread.start()

        ok = self._ready.wait(timeout=max(0.2, wait_timeout))
        if not ok:
            self._logger.warning("Tray icon startup timed out after %.1fs", wait_timeout)
            with self._lock:
                if self._hwnd is None:
                    self._running = False
            return False
        with self._lock:
            return self._hwnd is not None

    def stop(self, timeout: float = 2.5) -> None:
        """Destroy the tray window, remove the icon, and stop the daemon thread."""
        with self._lock:
            self._running = False
            hwnd = self._hwnd
            thread = self._thread

        if hwnd and sys.platform == "win32" and _USER32_POST is not None:
            try:
                _USER32_POST.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception:
                self._logger.debug("Tray WM_CLOSE PostMessageW failed", exc_info=True)

        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)

        still_alive = bool(thread and thread.is_alive())
        with self._lock:
            if not still_alive:
                if self._tmpdir is not None:
                    try:
                        self._tmpdir.cleanup()
                    except Exception:
                        self._logger.debug("Tray tempdir cleanup failed", exc_info=True)
                    self._tmpdir = None
                self._thread = None
                self._hwnd = None
            else:
                self._logger.warning("Tray thread still alive after stop timeout; deferring tempdir cleanup to thread exit")

    def update_state(
        self,
        *,
        actor: str | None = None,
        silent: bool | None = None,
        gaming: bool | None = None,
        busy: bool | None = None,
        wake_enabled: bool | None = None,
        overlay_enabled: bool | None = None,
        agydive_mode: str | None = None,
        chain_label: str | None = None,
        state: str | None = None,
    ) -> None:
        """Thread-safe update of tray icon color, tooltip, and menu checkmarks."""
        with self._lock:
            if actor is not None:
                self._actor = Actor.coerce(actor).value
            if silent is not None:
                self._silent = bool(silent)
            if gaming is not None:
                self._gaming = bool(gaming)
            if busy is not None:
                self._busy = bool(busy)
            if wake_enabled is not None:
                self._wake_enabled = bool(wake_enabled)
            if overlay_enabled is not None:
                self._overlay_enabled = bool(overlay_enabled)
            if agydive_mode is not None:
                self._agydive_mode = str(agydive_mode)
            if chain_label is not None:
                self._chain_label = str(chain_label)
            if state is not None:
                self._state_text = str(state)
            hwnd = self._hwnd

        if hwnd and sys.platform == "win32" and _USER32_POST is not None:
            try:
                _USER32_POST.PostMessageW(hwnd, WM_APP_UPDATE, 0, 0)
            except Exception:
                self._logger.debug("Tray WM_APP_UPDATE PostMessageW failed", exc_info=True)

    def update_from_identity(self, snap: dict[str, Any]) -> None:
        """Convenience adapter accepting an :class:`IdentityTracker` snapshot dict."""
        state = str(snap.get("state", "idle"))
        busy = state not in ("idle", "ready", "stopped", "")
        self.update_state(
            actor=str(snap.get("actor", Actor.NEVADA.value)),
            silent=bool(snap.get("silent", False)),
            busy=busy,
            chain_label=str(snap.get("chain_label", "NEVADA")),
            state=state,
        )

    def _dispatch(self, action: str) -> None:
        cb = self._on_action
        if cb is None:
            return

        def _worker() -> None:
            try:
                cb(action)
            except Exception:
                self._logger.exception("Tray action %s failed", action)

        threading.Thread(
            target=_worker, name=f"project-agy-tray-{action}", daemon=True
        ).start()

    def _current_menu_state(self) -> dict[str, Any]:
        external: dict[str, Any] = {}
        if self._get_state is not None:
            try:
                external = self._get_state() or {}
            except Exception:
                pass
        with self._lock:
            return {
                "actor": external.get("actor", self._actor),
                "silent": bool(external.get("silent", self._silent)),
                "gaming": bool(external.get("gaming", self._gaming)),
                "busy": bool(external.get("busy", self._busy)),
                "wake_enabled": bool(external.get("wake_enabled", self._wake_enabled)),
                "overlay_enabled": bool(external.get("overlay_enabled", self._overlay_enabled)),
                "agydive_mode": str(external.get("agydive_mode", self._agydive_mode)),
                "chain_label": str(external.get("chain_label", self._chain_label)),
                "state": str(external.get("state", self._state_text)),
            }

    def _render_hicon(self, user32: Any) -> int | None:
        with self._lock:
            if self._tmpdir is None:
                return None
            self._icon_seq += 1
            ico_path = Path(self._tmpdir.name) / f"icon_{self._icon_seq % 4}.ico"
            actor = self._actor
            silent = self._silent
            gaming = self._gaming
            busy = self._busy

        meta = get_actor_meta(actor, silent=silent)
        render_actor_icon_ico(
            ico_path,
            color=meta["color"],
            silent=silent,
            gaming=gaming,
            busy=busy,
        )
        hicon = user32.LoadImageW(
            None, str(ico_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )
        return int(hicon) if hicon else None

    def _format_tooltip(self) -> str:
        with self._lock:
            label = self._chain_label or self._actor.upper()
            st = self._state_text or "idle"
            gaming_tag = " [GAME]" if self._gaming else ""
        tip = f"{self._tooltip_prefix} v{__version__} — {label}{gaming_tag} ({st})"
        return tip[:127]

    def _show_context_menu(self, user32: Any, hwnd: int, POINT: Any) -> None:
        st = self._current_menu_state()
        actor = str(st["actor"]).lower()
        silent = bool(st["silent"])
        gaming = bool(st["gaming"])
        wake = bool(st["wake_enabled"])
        overlay = bool(st["overlay_enabled"])
        dive_mode = str(st["agydive_mode"]).lower()

        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            def add(flags: int, cmd_id: int, label: str) -> None:
                user32.AppendMenuW(hmenu, flags, cmd_id, label)

            add(MF_STRING, IDM_OPEN_CC, f"Открыть AgyHub (v{__version__})")
            add(MF_SEPARATOR, 0, "")
            add(
                MF_STRING | (MF_CHECKED if actor == "antigravity" else MF_UNCHECKED),
                IDM_MODE_ANTIGRAVITY,
                "Режим: Antigravity",
            )
            a_name = get_assistant_name()
            add(
                MF_STRING | (MF_CHECKED if actor == "nevada" and not silent else MF_UNCHECKED),
                IDM_MODE_NEVADA_VOICE,
                f"Режим: {a_name} (Голос)",
            )
            add(
                MF_STRING | (MF_CHECKED if actor == "nevada" and silent else MF_UNCHECKED),
                IDM_MODE_NEVADA_SILENT,
                "Режим: AgyQuickTask",
            )
            add(
                MF_STRING | (MF_CHECKED if actor == "agydive" and dive_mode == "guide" else MF_UNCHECKED),
                IDM_MODE_AGYDIVE_GUIDE,
                "Режим: AgyDive (Guide)",
            )
            add(
                MF_STRING | (MF_CHECKED if actor == "agydive" and dive_mode != "guide" else MF_UNCHECKED),
                IDM_MODE_AGYDIVE_AUTO,
                "Режим: AgyDive (Auto)",
            )
            add(MF_SEPARATOR, 0, "")
            add(
                MF_STRING | (MF_CHECKED if wake else MF_UNCHECKED),
                IDM_TOGGLE_WAKE,
                "Wake Word (Микрофон)",
            )
            add(
                MF_STRING | (MF_CHECKED if gaming else MF_UNCHECKED),
                IDM_TOGGLE_GAMING,
                "Игровой режим (0 VRAM)",
            )
            add(
                MF_STRING | (MF_CHECKED if overlay else MF_UNCHECKED),
                IDM_TOGGLE_OVERLAY,
                "Показывать оверлей",
            )
            add(MF_SEPARATOR, 0, "")
            add(MF_STRING, IDM_TEST_CALL, "Тестовый звонок на телефон")
            add(MF_STRING, IDM_PANIC_STOP, "Паническая остановка")
            add(MF_SEPARATOR, 0, "")
            add(MF_STRING, IDM_RESTART, "Перезапуск")
            add(MF_STRING, IDM_EXIT, "Выход")

            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(
                hmenu,
                TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD,
                pt.x,
                pt.y,
                0,
                hwnd,
                None,
            )
            user32.PostMessageW(hwnd, 0, 0, 0)
            if cmd:
                self._handle_command(int(cmd))
        finally:
            user32.DestroyMenu(hmenu)

    def _handle_command(self, cmd_id: int) -> None:
        mapping = {
            IDM_OPEN_CC: "open_control_center",
            IDM_MODE_ANTIGRAVITY: "mode_antigravity",
            IDM_MODE_NEVADA_VOICE: "mode_nevada_voice",
            IDM_MODE_NEVADA_SILENT: "mode_nevada_silent",
            IDM_MODE_AGYDIVE_GUIDE: "mode_agydive_guide",
            IDM_MODE_AGYDIVE_AUTO: "mode_agydive_auto",
            IDM_TOGGLE_WAKE: "toggle_wake",
            IDM_TOGGLE_GAMING: "toggle_gaming",
            IDM_TOGGLE_OVERLAY: "toggle_overlay",
            IDM_TEST_CALL: "test_call",
            IDM_PANIC_STOP: "panic_stop",
            IDM_RESTART: "restart",
            IDM_EXIT: "exit",
        }
        action = mapping.get(cmd_id)
        if action:
            self._dispatch(action)

    def _run_loop(self) -> None:
        WNDPROC, WNDCLASSEXW, NOTIFYICONDATAW, POINT = _build_win32_types()

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        # Configure critical 64-bit pointer signatures
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW.restype = wintypes.ATOM
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DefWindowProcW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.TrackPopupMenu.argtypes = [
            wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, wintypes.HWND, wintypes.LPVOID,
        ]
        user32.TrackPopupMenu.restype = wintypes.UINT
        user32.PostMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT
        ]
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        hinstance = kernel32.GetModuleHandleW(None)
        class_name = f"ProjectAGYTray_{id(self)}"

        def apply_icon_update(hwnd: int) -> None:
            try:
                new_hicon = self._render_hicon(user32)
            except Exception:
                self._logger.debug("Failed rendering tray icon", exc_info=True)
                new_hicon = None
            old_hicon = self._hicon
            if new_hicon:
                self._hicon = new_hicon
                nid.hIcon = new_hicon
                nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            else:
                nid.uFlags = NIF_MESSAGE | NIF_TIP
            nid.szTip = self._format_tooltip()
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
            if old_hicon and old_hicon != self._hicon:
                user32.DestroyIcon(old_hicon)

        def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            try:
                if msg == WM_TRAYICON:
                    ev = lparam & 0xFFFF
                    if ev == WM_RBUTTONUP:
                        self._show_context_menu(user32, hwnd, POINT)
                        return 0
                    if ev == WM_LBUTTONDBLCLK:
                        self._dispatch("open_control_center")
                        return 0
                elif msg == WM_APP_UPDATE:
                    apply_icon_update(hwnd)
                    return 0
                elif msg == WM_COMMAND:
                    self._handle_command(wparam & 0xFFFF)
                    return 0
                elif msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                elif msg == WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
            except Exception:
                get_logger("tray").exception("Tray wndproc error (msg=%s)", msg)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = class_name

        if not user32.RegisterClassExW(ctypes.byref(wc)):
            self._logger.warning("RegisterClassExW failed for tray window")
            with self._lock:
                self._running = False
            self._ready.set()
            return

        hwnd = user32.CreateWindowExW(
            0, class_name, "ProjectAGYTray", 0, 0, 0, 0, 0, None, None, hinstance, None
        )
        if not hwnd:
            self._logger.warning("CreateWindowExW failed for tray window")
            user32.UnregisterClassW(class_name, hinstance)
            with self._lock:
                self._running = False
            self._ready.set()
            return

        with self._lock:
            self._hwnd = int(hwnd)

        initial_icon = None
        try:
            initial_icon = self._render_hicon(user32)
        except Exception:
            self._logger.debug("Initial tray icon render failed", exc_info=True)
        self._hicon = initial_icon

        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_TIP | (NIF_ICON if initial_icon else 0)
        nid.uCallbackMessage = WM_TRAYICON
        if initial_icon:
            nid.hIcon = initial_icon
        nid.szTip = self._format_tooltip()
        added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        if not added:
            self._logger.warning("Shell_NotifyIconW(NIM_ADD) failed (err=%s); retrying once", ctypes.get_last_error())
            added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
            if not added:
                self._logger.warning("Shell_NotifyIconW(NIM_ADD) retry failed (err=%s)", ctypes.get_last_error())
        self._ready.set()

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            if self._hicon:
                user32.DestroyIcon(self._hicon)
                self._hicon = None
            user32.UnregisterClassW(class_name, hinstance)
            with self._lock:
                self._hwnd = None
                self._running = False
                if self._tmpdir is not None:
                    try:
                        self._tmpdir.cleanup()
                    except Exception:
                        self._logger.debug("Tray tempdir cleanup in thread failed", exc_info=True)
                    self._tmpdir = None


__all__ = [
    "TrayIcon",
    "render_actor_icon_ico",
]
