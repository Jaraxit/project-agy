"""Zero-dependency Windows external-CPU load monitor & Auto Gaming Mode controller.

Uses Win32 ``GetSystemTimes`` + ``GetProcessTimes`` (plus child process tree via
``CreateToolhelp32Snapshot``) so Project AGY can detect when the PC is loaded
above ``threshold_pct`` (default 60%) by OTHER apps (games, renders, browsers)
and automatically switch into Gaming Mode (GigaAM CPU / 0 VRAM).

Built with hysteresis (enter >= 60% for 2 ticks, exit <= 45% for 4 ticks) and
strictly respects manual user overrides.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import sys
import threading
import time
from typing import Any, Callable

from .events import get_logger

log = get_logger("load_monitor")


def _filetime_to_int(ft: wintypes.FILETIME) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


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


_KERNEL32: Any = None
if sys.platform == "win32":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.GetSystemTimes.argtypes = [
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    _KERNEL32.GetSystemTimes.restype = wintypes.BOOL
    _KERNEL32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _KERNEL32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _KERNEL32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _KERNEL32.Process32FirstW.restype = wintypes.BOOL
    _KERNEL32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _KERNEL32.Process32NextW.restype = wintypes.BOOL
    _KERNEL32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _KERNEL32.OpenProcess.restype = wintypes.HANDLE
    _KERNEL32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    _KERNEL32.GetProcessTimes.restype = wintypes.BOOL
    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL


def _win32_system_times() -> tuple[int, int, int] | None:
    if sys.platform != "win32" or _KERNEL32 is None:
        return None
    idle = wintypes.FILETIME()
    kernel = wintypes.FILETIME()
    user = wintypes.FILETIME()
    try:
        ok = _KERNEL32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        )
        if not ok:
            return None
        return _filetime_to_int(idle), _filetime_to_int(kernel), _filetime_to_int(user)
    except Exception:
        return None


def _win32_descendant_pids(root_pid: int) -> set[int]:
    """Return ``{root_pid}`` plus all live descendant PIDs via Toolhelp32."""
    result = {int(root_pid)}
    if sys.platform != "win32" or _KERNEL32 is None:
        return result
    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE = ctypes.c_void_p(-1).value
    snap = _KERNEL32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE:
        return result
    children: dict[int, list[int]] = {}
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if _KERNEL32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                pid = int(entry.th32ProcessID)
                ppid = int(entry.th32ParentProcessID)
                children.setdefault(ppid, []).append(pid)
                if not _KERNEL32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    except Exception:
        log.debug("Toolhelp32 snapshot iteration failed", exc_info=True)
    finally:
        try:
            _KERNEL32.CloseHandle(snap)
        except Exception:
            pass

    stack = [int(root_pid)]
    while stack:
        cur = stack.pop()
        for child in children.get(cur, ()):
            if child not in result:
                result.add(child)
                stack.append(child)
    return result


def _win32_process_cpu_time(pid: int) -> int | None:
    if sys.platform != "win32" or _KERNEL32 is None:
        return None
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = _KERNEL32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return None
    try:
        creation = wintypes.FILETIME()
        exit_t = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        if not _KERNEL32.GetProcessTimes(
            h,
            ctypes.byref(creation),
            ctypes.byref(exit_t),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            return None
        return _filetime_to_int(kernel) + _filetime_to_int(user)
    except Exception:
        return None
    finally:
        try:
            _KERNEL32.CloseHandle(h)
        except Exception:
            pass


class SystemLoadSampler:
    """Computes total PC CPU% and AGY process-tree CPU% using delta sampling."""

    def __init__(self, root_pid: int | None = None) -> None:
        self.root_pid = int(root_pid or os.getpid())
        self._prev_sys: tuple[int, int, int] | None = None
        self._prev_proc: dict[int, int] = {}

    def sample(self) -> dict[str, float] | None:
        sys_now = _win32_system_times()
        if sys_now is None:
            return None
        pids = _win32_descendant_pids(self.root_pid)
        proc_now: dict[int, int] = {}
        for pid in pids:
            t = _win32_process_cpu_time(pid)
            if t is not None:
                proc_now[pid] = t

        if self._prev_sys is None:
            self._prev_sys = sys_now
            self._prev_proc = proc_now
            return None

        di = max(0, sys_now[0] - self._prev_sys[0])
        dk = max(0, sys_now[1] - self._prev_sys[1])
        du = max(0, sys_now[2] - self._prev_sys[2])
        # Win32 GetSystemTimes kernel time already includes idle time.
        total_cpu_units = max(0, dk + du)
        busy_cpu_units = max(0, total_cpu_units - di)

        agy_cpu_units = 0
        for pid, cur_t in proc_now.items():
            prev_t = self._prev_proc.get(pid)
            if prev_t is not None and cur_t >= prev_t:
                agy_cpu_units += cur_t - prev_t

        self._prev_sys = sys_now
        self._prev_proc = proc_now

        if total_cpu_units <= 0:
            return None

        total_pct = max(0.0, min(100.0, (busy_cpu_units / total_cpu_units) * 100.0))
        agy_pct = max(0.0, min(100.0, (agy_cpu_units / total_cpu_units) * 100.0))
        ext_pct = max(0.0, min(100.0, total_pct - agy_pct))
        return {
            "totalCpu": round(total_pct, 1),
            "agyCpu": round(agy_pct, 1),
            "externalCpu": round(ext_pct, 1),
        }


class AutoGamingMonitor:
    """Monitors non-AGY CPU load and toggles Gaming Mode automatically."""

    def __init__(
        self,
        *,
        is_enabled_fn: Callable[[], bool],
        is_gaming_fn: Callable[[], bool],
        set_gaming_fn: Callable[[bool, dict[str, Any]], Any],
        get_threshold_fn: Callable[[], float] | None = None,
        sample_fn: Callable[[], dict[str, float] | None] | None = None,
        poll_interval_s: float = 3.0,
        enter_hits: int = 2,
        exit_hits: int = 4,
        exit_margin_pct: float = 15.0,
        manual_cooldown_s: float = 120.0,
    ) -> None:
        self._is_enabled_fn = is_enabled_fn
        self._is_gaming_fn = is_gaming_fn
        self._set_gaming_fn = set_gaming_fn
        self._get_threshold_fn = get_threshold_fn or (lambda: 60.0)
        self._sampler = SystemLoadSampler() if sample_fn is None else None
        self._sample_fn = sample_fn or self._sampler.sample
        self.poll_interval_s = max(0.5, float(poll_interval_s))
        self.enter_hits = max(1, int(enter_hits))
        self.exit_hits = max(1, int(exit_hits))
        self.exit_margin_pct = max(5.0, float(exit_margin_pct))
        self.manual_cooldown_s = max(0.0, float(manual_cooldown_s))

        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._auto_active = False
        self._override_gen = 0
        self._high_streak = 0
        self._low_streak = 0
        self._cooldown_until = 0.0
        self._last_sample: dict[str, float] = {
            "totalCpu": 0.0,
            "agyCpu": 0.0,
            "externalCpu": 0.0,
        }

    def notify_manual_override(self, enabled: bool) -> None:
        """Called when the user explicitly toggles Gaming Mode manually."""
        with self._lock:
            self._override_gen += 1
            self._auto_active = False
            self._high_streak = 0
            self._low_streak = 0
            if not enabled:
                self._cooldown_until = time.monotonic() + self.manual_cooldown_s
            else:
                self._cooldown_until = 0.0

    def status(self) -> dict[str, Any]:
        with self._lock:
            thr = float(self._get_threshold_fn() or 60.0)
            return {
                "enabled": bool(self._is_enabled_fn()),
                "thresholdPct": round(thr, 1),
                "exitThresholdPct": round(max(10.0, thr - self.exit_margin_pct), 1),
                "autoActive": bool(self._auto_active),
                "highStreak": int(self._high_streak),
                "lowStreak": int(self._low_streak),
                "cooldownActive": time.monotonic() < self._cooldown_until,
                **dict(self._last_sample),
            }

    def tick(self) -> dict[str, Any] | None:
        """Run one sample + hysteresis step (safe to call directly in tests)."""
        if not self._is_enabled_fn():
            with self._lock:
                self._high_streak = 0
                self._low_streak = 0
            return None

        sample = self._sample_fn()
        if not sample:
            return None

        ext_cpu = float(sample.get("externalCpu", 0.0))
        thr = max(20.0, min(95.0, float(self._get_threshold_fn() or 60.0)))
        exit_thr = max(10.0, thr - self.exit_margin_pct)
        currently_gaming = bool(self._is_gaming_fn())
        now = time.monotonic()

        action: str | None = None
        meta: dict[str, Any] = {
            "totalCpu": round(float(sample.get("totalCpu", 0.0)), 1),
            "agyCpu": round(float(sample.get("agyCpu", 0.0)), 1),
            "externalCpu": round(ext_cpu, 1),
            "thresholdPct": round(thr, 1),
        }

        with self._lock:
            gen = self._override_gen
            self._last_sample = {
                "totalCpu": meta["totalCpu"],
                "agyCpu": meta["agyCpu"],
                "externalCpu": meta["externalCpu"],
            }
            if currently_gaming:
                self._high_streak = 0
                if self._auto_active:
                    if ext_cpu <= exit_thr:
                        self._low_streak += 1
                        if self._low_streak >= self.exit_hits:
                            self._low_streak = 0
                            action = "exit"
                    else:
                        self._low_streak = 0
                else:
                    self._low_streak = 0
            else:
                self._auto_active = False
                self._low_streak = 0
                if now >= self._cooldown_until and ext_cpu > thr:
                    self._high_streak += 1
                    if self._high_streak >= self.enter_hits:
                        self._high_streak = 0
                        action = "enter"
                else:
                    self._high_streak = 0

        if action == "enter":
            with self._lock:
                if self._override_gen != gen:
                    return None
                self._auto_active = True
            log.info(
                "Auto-enabling Gaming Mode (external CPU %.1f%% > %.1f%%, total %.1f%%, AGY %.1f%%)",
                meta["externalCpu"],
                thr,
                meta["totalCpu"],
                meta["agyCpu"],
            )
            try:
                self._set_gaming_fn(True, {**meta, "reason": "high_external_load"})
            except Exception:
                with self._lock:
                    if self._override_gen == gen:
                        self._auto_active = False
                raise
            return {"action": "enter", **meta}
        if action == "exit":
            with self._lock:
                if self._override_gen != gen:
                    return None
            log.info(
                "Auto-disabling Gaming Mode (external CPU %.1f%% <= %.1f%%)",
                meta["externalCpu"],
                exit_thr,
            )
            self._set_gaming_fn(False, {**meta, "reason": "external_load_normal"})
            with self._lock:
                if self._override_gen == gen:
                    self._auto_active = False
            return {"action": "exit", **meta}
        return None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()

        def _loop() -> None:
            # Prime baseline delta immediately on startup.
            try:
                self._sample_fn()
            except Exception:
                pass
            while not self._stop.wait(self.poll_interval_s):
                try:
                    self.tick()
                except Exception:
                    log.debug("AutoGamingMonitor tick failed", exc_info=True)

        t = threading.Thread(target=_loop, name="project-agy-auto-gaming", daemon=True)
        self._thread = t
        t.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None


__all__ = [
    "AutoGamingMonitor",
    "SystemLoadSampler",
]
