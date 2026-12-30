"""Single-instance Windows mutex, atomic runtime.json, and safe PID shutdown."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from typing import Any

MUTEX_NAME = r"Local\ProjectAGY_SingleInstance_v1"
_ERROR_ALREADY_EXISTS = 183
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_UNSET_PID = object()

_KERNEL32: Any = None
if sys.platform == "win32":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _KERNEL32.CreateMutexW.restype = wintypes.HANDLE
    _KERNEL32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _KERNEL32.OpenProcess.restype = wintypes.HANDLE
    _KERNEL32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _KERNEL32.GetExitCodeProcess.restype = wintypes.BOOL
    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL


class SingleInstanceMutex:
    """Windows named mutex preventing duplicate Project AGY processes.

    Acquire FIRST before importing heavy ML/audio/GUI libraries!
    """

    def __init__(self, name: str = MUTEX_NAME) -> None:
        self.name = name
        self._handle: int | None = None
        self.already_running: bool = False

    def acquire(self) -> bool:
        """Attempt to acquire the mutex. Returns ``True`` if we own it."""
        if sys.platform != "win32" or _KERNEL32 is None:
            self.already_running = False
            return True

        ctypes.set_last_error(0)
        handle = _KERNEL32.CreateMutexW(None, False, self.name)
        err = ctypes.get_last_error()
        if not handle:
            raise OSError(err, f"CreateMutexW failed for {self.name}")

        if err == _ERROR_ALREADY_EXISTS:
            _KERNEL32.CloseHandle(handle)
            self._handle = None
            self.already_running = True
            return False

        self._handle = int(handle)
        self.already_running = False
        return True

    def release(self) -> None:
        if self._handle is not None and sys.platform == "win32" and _KERNEL32 is not None:
            _KERNEL32.CloseHandle(self._handle)
        self._handle = None

    def __enter__(self) -> "SingleInstanceMutex":
        self.acquire()
        return self

    def __exit__(self, *_: Any) -> None:
        self.release()


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    text = json.dumps(data, ensure_ascii=False, indent=2)
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.025 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def write_runtime(
    path: str | Path,
    *,
    port: int,
    host: str = "0.0.0.0",
    version: str = "2.4.5.2",
    started_at: float | None = None,
    health: dict[str, Any] | None = None,
    status: str = "running",
    pid: int | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically write ``data/runtime.json`` with process metadata and health."""
    payload: dict[str, Any] = {
        "pid": int(os.getpid() if pid is None else pid),
        "started_at": float(time.time() if started_at is None else started_at),
        "updated_at": time.time(),
        "host": str(host),
        "port": int(port),
        "version": str(version),
        "status": str(status),
        "executable": sys.executable,
        "health": dict(health) if health is not None else {},
    }
    if extra:
        payload.update(extra)
    _atomic_write_json(Path(path), payload)
    return payload


def read_runtime(path: str | Path) -> dict[str, Any] | None:
    """Read ``data/runtime.json`` if present and valid."""
    target = Path(path)
    if not target.exists():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def clear_runtime(
    path: str | Path,
    only_if_pid: int | None = None,
    *,
    only_if_raw_pid: Any = _UNSET_PID,
) -> bool:
    """Remove ``data/runtime.json`` cleanly (optionally only if owned by PID)."""
    target = Path(path)
    if not target.exists():
        return False
    if only_if_raw_pid is not _UNSET_PID:
        info = read_runtime(target)
        if info is None or info.get("pid") != only_if_raw_pid:
            return False
    elif only_if_pid is not None:
        info = read_runtime(target)
        try:
            rec_pid = int(info.get("pid", -1)) if info else -1
        except (TypeError, ValueError):
            rec_pid = -1
        if info and rec_pid != int(only_if_pid):
            return False
    try:
        target.unlink()
        return True
    except OSError:
        return False


def is_pid_running(pid: int) -> bool:
    """Check whether a numeric PID currently refers to a live process."""
    if pid <= 0:
        return False
    if sys.platform == "win32" and _KERNEL32 is not None:
        handle = _KERNEL32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = wintypes.DWORD(0)
            if not _KERNEL32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return int(code.value) == _STILL_ACTIVE
        finally:
            _KERNEL32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _get_process_cmdline_win32(pid: int) -> str:
    """Best-effort command line check via PowerShell CIM to guard against PID reuse."""
    real_ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    ps_exe = real_ps if Path(real_ps).exists() else "powershell.exe"
    try:
        out = subprocess.check_output(
            [
                ps_exe,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"(Get-CimInstance Win32_Process -Filter \"ProcessId={int(pid)}\").CommandLine",
            ],
            stderr=subprocess.DEVNULL,
            timeout=3.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return out.decode("utf-8", errors="ignore").strip()
    except Exception:
        return ""


def stop_pid_cleanly(
    pid: int,
    *,
    timeout: float = 5.0,
    verify_substring: str | None = None,
) -> bool:
    """Stop ONLY the specified PID (and its child tree on timeout).

    Never performs global image-name kills (e.g. never kills all ``agy.exe``).
    """
    target_pid = int(pid)
    if target_pid <= 0 or target_pid == os.getpid():
        return False
    if not is_pid_running(target_pid):
        return True

    if verify_substring and sys.platform == "win32":
        cmdline = _get_process_cmdline_win32(target_pid)
        if not cmdline or verify_substring.lower() not in cmdline.lower():
            return False

    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        # First request graceful tree termination (no /F)
        try:
            subprocess.run(
                ["taskkill", "/T", "/PID", str(target_pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5.0,
                creationflags=flags,
            )
        except (subprocess.TimeoutExpired, OSError):
            pass
        deadline = time.monotonic() + max(0.5, float(timeout))
        while time.monotonic() < deadline:
            if not is_pid_running(target_pid):
                return True
            time.sleep(0.15)
        # Force kill ONLY that PID tree
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(target_pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5.0,
                creationflags=flags,
            )
        except (subprocess.TimeoutExpired, OSError):
            pass
        time.sleep(0.25)
        return not is_pid_running(target_pid)

    try:
        os.kill(target_pid, signal.SIGTERM)
    except OSError:
        return not is_pid_running(target_pid)
    deadline = time.monotonic() + max(0.5, float(timeout))
    while time.monotonic() < deadline:
        if not is_pid_running(target_pid):
            return True
        time.sleep(0.15)
    try:
        os.kill(target_pid, signal.SIGKILL)
    except OSError:
        pass
    return not is_pid_running(target_pid)


def stop_running_instance(
    runtime_path: str | Path,
    *,
    timeout: float = 5.0,
    verify_substring: str | None = "project_agy",
) -> dict[str, Any]:
    """Read ``runtime.json`` and cleanly terminate only the recorded PID."""
    info = read_runtime(runtime_path)
    if not info:
        return {"ok": True, "stopped": False, "reason": "no_runtime_file", "pid": None}
    raw_pid = info.get("pid")
    try:
        pid = int(raw_pid or 0)
    except (TypeError, ValueError):
        pid = 0
    if pid <= 0:
        clear_runtime(runtime_path, only_if_raw_pid=raw_pid)
        return {"ok": True, "stopped": False, "reason": "stale_pid", "pid": pid}
    if not is_pid_running(pid):
        clear_runtime(runtime_path, only_if_pid=pid)
        return {"ok": True, "stopped": False, "reason": "stale_pid", "pid": pid}
    stopped = stop_pid_cleanly(pid, timeout=timeout, verify_substring=verify_substring)
    if stopped:
        clear_runtime(runtime_path, only_if_pid=pid)
    return {
        "ok": stopped,
        "stopped": stopped,
        "reason": "terminated" if stopped else "still_running",
        "pid": pid,
    }


__all__ = [
    "MUTEX_NAME",
    "SingleInstanceMutex",
    "clear_runtime",
    "is_pid_running",
    "read_runtime",
    "stop_pid_cleanly",
    "stop_running_instance",
    "write_runtime",
]
