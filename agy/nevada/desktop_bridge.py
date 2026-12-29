"""Authenticated ephemeral-port desktop PowerShell bridge for Nevada.

Fixes Nevada v1's unauthenticated localhost RCE on port 47831:
- Binds exclusively to 127.0.0.1:0 (ephemeral port).
- Requires a per-session random token verified with `hmac.compare_digest`.
- Enforces socket timeouts, bounded worker concurrency, and payload caps.
- Forces UTF-8 stdout/stderr and SW_SHOWNORMAL so launched GUI apps appear visibly.
- Uses Windows process-tree kill (`taskkill /T /F /PID`) on timeout.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hmac
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import threading
import time
from typing import Callable

log = logging.getLogger("project_agy.nevada.bridge")

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
DEFAULT_POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
MAX_PAYLOAD_BYTES = 512 * 1024
MAX_CONCURRENT_REQUESTS = 8
MAX_HEADER_LINE_BYTES = 2048
MAX_B64_LINE_BYTES = int(MAX_PAYLOAD_BYTES * 1.4) + 128

_CSC_CANDIDATES = (
    r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe",
)

BIN_DIR = Path(__file__).resolve().parent / "bin"
SHIM_SOURCE = BIN_DIR / "powershell_shim.cs"
SHIM_EXE = BIN_DIR / "powershell.exe"


def _real_powershell() -> str:
    if os.name == "nt" and Path(DEFAULT_POWERSHELL).exists():
        return DEFAULT_POWERSHELL
    found = shutil.which("powershell.exe") or shutil.which("pwsh")
    return found or DEFAULT_POWERSHELL


def kill_process_tree(pid: int) -> None:
    """Terminate a process and all its descendants cleanly on Windows."""
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(pid)],
                capture_output=True,
                timeout=5.0,
                creationflags=CREATE_NO_WINDOW,
            )
            return
        except Exception:
            pass
    try:
        os.kill(pid, getattr(signal, "SIGKILL", 9))
    except Exception:
        pass


@dataclass(frozen=True)
class PowerShellResult:
    """Structured result of one UTF-8 PowerShell execution."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_ms: float = 0.0

    @property
    def combined(self) -> str:
        if self.stdout and self.stderr:
            return f"{self.stdout}\n{self.stderr}"
        return self.stdout or self.stderr


_LEADING_SPECIAL_STMT_RE = re.compile(
    r"^(?:param\s*\(|#requires\b|using\s+(?:namespace|module|assembly)\b)",
    re.IGNORECASE,
)


def _needs_first_token(script: str) -> bool:
    """Return True if script starts with param()/#requires/using (ignoring whitespace/comments)."""
    s = (script or "").lstrip("\ufeff")
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if s.startswith("<#", i):
            end = s.find("#>", i + 2)
            if end == -1:
                return False
            i = end + 2
            continue
        if ch == "#" and not s.lower().startswith("#requires", i):
            nl = s.find("\n", i)
            if nl == -1:
                return False
            i = nl + 1
            continue
        return bool(_LEADING_SPECIAL_STMT_RE.match(s[i:]))
    return False


def _stripped_ps_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("NEVADA_BRIDGE_TOKEN", None)
    env.pop("NEVADA_BRIDGE_PORT", None)
    return env


def _read_script_for_safety(path: str) -> str | None:
    try:
        if os.path.getsize(path) > MAX_PAYLOAD_BYTES:
            return None
        raw = Path(path).read_bytes()
    except OSError:
        return None
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    try:
        return raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


def _exec_ps_args(
    ps_args: list[str],
    *,
    timeout_s: float,
    show_window: bool,
    cwd: str | None,
    on_proc: Callable[[subprocess.Popen[str] | None], None] | None = None,
) -> PowerShellResult:
    t0 = time.perf_counter()
    kwargs: dict = {
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": cwd,
        "env": _stripped_ps_env(),
    }
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 1 if show_window else 0  # SW_SHOWNORMAL / SW_HIDE
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = CREATE_NO_WINDOW

    proc: subprocess.Popen[str] | None = None
    try:
        proc = subprocess.Popen(
            ps_args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
        if on_proc is not None:
            on_proc(proc)
        stdout, stderr = proc.communicate(timeout=timeout_s)
        return PowerShellResult(
            returncode=int(proc.returncode or 0),
            stdout=stdout or "",
            stderr=stderr or "",
            timed_out=False,
            duration_ms=(time.perf_counter() - t0) * 1000.0,
        )
    except subprocess.TimeoutExpired:
        if proc is not None:
            kill_process_tree(proc.pid)
            try:
                stdout, stderr = proc.communicate(timeout=2.0)
            except Exception:
                stdout, stderr = "", ""
        else:
            stdout, stderr = "", ""
        return PowerShellResult(
            returncode=124,
            stdout=stdout or "",
            stderr=(stderr or "") + f"\nPowerShell timed out after {timeout_s:.1f}s",
            timed_out=True,
            duration_ms=(time.perf_counter() - t0) * 1000.0,
        )
    except Exception as exc:
        return PowerShellResult(
            returncode=1,
            stdout="",
            stderr=f"PowerShell launch error: {exc}",
            timed_out=False,
            duration_ms=(time.perf_counter() - t0) * 1000.0,
        )
    finally:
        if on_proc is not None and proc is not None:
            on_proc(None)


def run_powershell(
    script: str,
    *,
    timeout_s: float = 60.0,
    show_window: bool = True,
    cwd: str | None = None,
    powershell_exe: str | None = None,
    _on_proc: Callable[[subprocess.Popen[str] | None], None] | None = None,
) -> PowerShellResult:
    """Run PowerShell directly with forced UTF-8 output and visible GUI child windows."""
    ps = powershell_exe or _real_powershell()
    if _needs_first_token(script):
        full_cmd = script
    else:
        utf8_prelude = (
            "$utf8 = [System.Text.UTF8Encoding]::new($false); "
            "try { [Console]::InputEncoding = $utf8; [Console]::OutputEncoding = $utf8 } catch {}; "
            "$OutputEncoding = $utf8; "
        )
        full_cmd = utf8_prelude + script
    return _exec_ps_args(
        [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", full_cmd],
        timeout_s=timeout_s,
        show_window=show_window,
        cwd=cwd,
        on_proc=_on_proc,
    )


def run_powershell_file(
    script_path: str,
    *,
    timeout_s: float = 60.0,
    show_window: bool = True,
    cwd: str | None = None,
    powershell_exe: str | None = None,
    _on_proc: Callable[[subprocess.Popen[str] | None], None] | None = None,
) -> PowerShellResult:
    """Run a .ps1 file via native -File (preserves $PSScriptRoot, param(), and encoding)."""
    ps = powershell_exe or _real_powershell()
    return _exec_ps_args(
        [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script_path],
        timeout_s=timeout_s,
        show_window=show_window,
        cwd=cwd,
        on_proc=_on_proc,
    )


def ensure_shim_compiled(*, force: bool = False) -> Path | None:
    """Compile `nevada/bin/powershell.exe` via .NET Framework csc.exe if available."""
    if os.name != "nt" or not SHIM_SOURCE.exists():
        return None
    if SHIM_EXE.exists() and not force:
        try:
            if SHIM_EXE.stat().st_mtime >= SHIM_SOURCE.stat().st_mtime and SHIM_EXE.stat().st_size > 0:
                return SHIM_EXE
        except OSError:
            pass

    csc = next((p for p in _CSC_CANDIDATES if Path(p).exists()), None)
    if not csc:
        log.warning("csc.exe not found; using direct PowerShell execution fallback.")
        return None

    BIN_DIR.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            csc,
            "/nologo",
            "/optimize+",
            "/target:exe",
            "/platform:anycpu",
            f"/out:{SHIM_EXE}",
            str(SHIM_SOURCE),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30.0,
        creationflags=CREATE_NO_WINDOW,
    )
    if res.returncode != 0 or not SHIM_EXE.exists():
        log.warning("Failed to compile PowerShell shim (code=%s): %s", res.returncode, (res.stdout + res.stderr)[:300])
        return None
    log.info("Compiled authenticated PowerShell shim: %s (%d bytes)", SHIM_EXE, SHIM_EXE.stat().st_size)
    return SHIM_EXE


class _BufferedLineReader:
    """Chunk-buffered LF line reader with a strict byte ceiling."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._buf = bytearray()

    def readline_bounded(self, max_bytes: int, *, deadline: float | None = None) -> bytes | None:
        while True:
            nl = self._buf.find(b"\n")
            if nl != -1:
                line = bytes(self._buf[:nl])
                del self._buf[: nl + 1]
                if line.endswith(b"\r"):
                    line = line[:-1]
                if len(line) > max_bytes:
                    raise ValueError("Line exceeds maximum permitted size")
                return line
            if len(self._buf) > max_bytes and not (len(self._buf) == max_bytes + 1 and self._buf[-1:] == b"\r"):
                raise ValueError("Line exceeds maximum permitted size")
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise socket.timeout("Request header deadline exceeded")
                self._sock.settimeout(max(0.01, remaining))
            read_sz = min(8192, max_bytes + 2 - len(self._buf))
            chunk = self._sock.recv(max(1, read_sz))
            if not chunk:
                if not self._buf:
                    return None
                line = bytes(self._buf)
                self._buf.clear()
                if line.endswith(b"\r"):
                    line = line[:-1]
                if len(line) > max_bytes:
                    raise ValueError("Line exceeds maximum permitted size")
                return line
            self._buf.extend(chunk)


class DesktopBridge:
    """Authenticated localhost TCP PowerShell bridge bound to an ephemeral port."""

    def __init__(
        self,
        *,
        command_timeout_s: float = 60.0,
        socket_timeout_s: float = 10.0,
        safety_check: Callable[[str], tuple[bool, str]] | None = None,
        compile_shim: bool = True,
        powershell_exe: str | None = None,
    ) -> None:
        self.command_timeout_s = float(command_timeout_s)
        self.socket_timeout_s = float(socket_timeout_s)
        self.safety_check = safety_check
        self.powershell_exe = powershell_exe or _real_powershell()

        self.token: str = secrets.token_urlsafe(32)
        self.port: int = 0
        self.shim_path: Path | None = ensure_shim_compiled() if compile_shim else (SHIM_EXE if SHIM_EXE.exists() else None)

        self._server: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._sem = threading.Semaphore(MAX_CONCURRENT_REQUESTS)
        self._active_lock = threading.Lock()
        self._active_conns: set[socket.socket] = set()
        self._active_procs: set[subprocess.Popen[str]] = set()
        self._stats_lock = threading.Lock()
        self.accepted_count = 0
        self.rejected_count = 0
        self.executed_count = 0

    @property
    def is_running(self) -> bool:
        return self._server is not None and not self._stop_event.is_set()

    def start(self) -> int:
        """Bind `127.0.0.1:0` and start accepting authenticated shim connections."""
        if self.is_running:
            return self.port
        self._stop_event.clear()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        srv.bind(("127.0.0.1", 0))
        srv.listen(16)
        srv.settimeout(0.5)
        self._server = srv
        self.port = int(srv.getsockname()[1])

        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="nevada-desktop-bridge",
            daemon=True,
        )
        self._accept_thread.start()
        log.info("Nevada DesktopBridge listening on 127.0.0.1:%d (token auth enabled)", self.port)
        return self.port

    def stop(self) -> None:
        """Stop the bridge cleanly and terminate any active connections/children."""
        self._stop_event.set()
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        with self._active_lock:
            conns = list(self._active_conns)
            procs = list(self._active_procs)
        for conn in conns:
            try:
                conn.close()
            except OSError:
                pass
        for proc in procs:
            try:
                kill_process_tree(getattr(proc, "pid", 0))
            except Exception:
                pass
        if self._accept_thread is not None and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=2.0)
        self._accept_thread = None

    def env_for_subprocess(self, base_env: dict[str, str] | None = None) -> dict[str, str]:
        """Return environment dictionary wired to this authenticated bridge."""
        env = dict(os.environ if base_env is None else base_env)
        if self.is_running and self.shim_path is not None and self.shim_path.exists():
            env["PATH"] = f"{self.shim_path.parent}{os.pathsep}{env.get('PATH', '')}"
            env["NEVADA_BRIDGE_PORT"] = str(self.port)
            env["NEVADA_BRIDGE_TOKEN"] = self.token
            env["NEVADA_REAL_POWERSHELL"] = self.powershell_exe
        return env

    def execute(
        self,
        script: str,
        *,
        timeout_s: float | None = None,
        show_window: bool = True,
        bypass_safety: bool = False,
    ) -> PowerShellResult:
        """Execute a PowerShell command directly using this bridge's UTF-8 + SW_SHOWNORMAL settings."""
        if not bypass_safety and self.safety_check is not None:
            allowed, reason = self.safety_check(script)
            if not allowed:
                return PowerShellResult(returncode=126, stdout="", stderr=reason)
        with self._stats_lock:
            self.executed_count += 1
        log.info("[PowerShell direct] %s", script.strip()[:200])
        res = run_powershell(
            script,
            timeout_s=self.command_timeout_s if timeout_s is None else timeout_s,
            show_window=show_window,
            powershell_exe=self.powershell_exe,
        )
        log.info("[PowerShell direct] code=%s ms=%.0f out=%s", res.returncode, res.duration_ms, res.combined.strip()[:160])
        return res

    def stats(self) -> dict[str, object]:
        with self._stats_lock:
            return {
                "running": self.is_running,
                "port": self.port,
                "shim_available": bool(self.shim_path and self.shim_path.exists()),
                "accepted": self.accepted_count,
                "rejected": self.rejected_count,
                "executed": self.executed_count,
            }

    def _accept_loop(self) -> None:
        while not self._stop_event.is_set():
            srv = self._server
            if srv is None:
                break
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            if not addr or addr[0] not in ("127.0.0.1", "::1"):
                try:
                    conn.close()
                except OSError:
                    pass
                with self._stats_lock:
                    self.rejected_count += 1
                continue

            if not self._sem.acquire(blocking=False):
                log.warning("DesktopBridge concurrency limit reached; rejecting connection.")
                try:
                    conn.close()
                except OSError:
                    pass
                with self._stats_lock:
                    self.rejected_count += 1
                continue

            try:
                threading.Thread(
                    target=self._handle_conn,
                    args=(conn,),
                    name="nevada-bridge-worker",
                    daemon=True,
                ).start()
            except Exception as exc:
                log.warning("DesktopBridge failed to start worker thread: %s", exc)
                try:
                    conn.close()
                except OSError:
                    pass
                self._sem.release()
                with self._stats_lock:
                    self.rejected_count += 1

    def _track_proc(self, slot: list[subprocess.Popen[str] | None], proc: subprocess.Popen[str] | None) -> None:
        with self._active_lock:
            prev = slot[0]
            if prev is not None:
                self._active_procs.discard(prev)
            slot[0] = proc
            if proc is not None:
                self._active_procs.add(proc)
        if proc is not None and self._stop_event.is_set():
            kill_process_tree(getattr(proc, "pid", 0))

    def _handle_conn(self, conn: socket.socket) -> None:
        proc_slot: list[subprocess.Popen[str] | None] = [None]
        with self._active_lock:
            self._active_conns.add(conn)
        try:
            with conn:
                deadline = time.monotonic() + self.socket_timeout_s
                reader = _BufferedLineReader(conn)
                raw_token = reader.readline_bounded(MAX_HEADER_LINE_BYTES, deadline=deadline)
                if not raw_token:
                    self._mark_rejected("empty token")
                    return
                if not hmac.compare_digest(raw_token, self.token.encode("ascii")):
                    self._mark_rejected("invalid token")
                    return

                line2 = reader.readline_bounded(MAX_B64_LINE_BYTES, deadline=deadline)
                if not line2:
                    self._mark_rejected("missing payload")
                    return

                req_cwd: str | None = None
                if line2.startswith(b"CWD:"):
                    if len(line2) > MAX_HEADER_LINE_BYTES:
                        self._mark_rejected("cwd header too large")
                        return
                    cwd_bytes = base64.b64decode(line2[4:], validate=True)
                    cand_cwd = cwd_bytes.decode("utf-8", errors="strict")
                    if "\x00" in cand_cwd or (cand_cwd and not os.path.isabs(cand_cwd)):
                        self._mark_rejected("invalid cwd")
                        return
                    if cand_cwd and os.path.isdir(cand_cwd):
                        req_cwd = cand_cwd
                    raw_payload = reader.readline_bounded(MAX_B64_LINE_BYTES, deadline=deadline)
                    if not raw_payload:
                        self._mark_rejected("missing payload")
                        return
                else:
                    raw_payload = line2

                file_path: str | None = None
                if raw_payload.startswith(b"FILE:"):
                    if len(raw_payload) > MAX_HEADER_LINE_BYTES:
                        self._mark_rejected("file path too large")
                        return
                    path_bytes = base64.b64decode(raw_payload[5:], validate=True)
                    cand_path = path_bytes.decode("utf-8", errors="strict")
                    if "\x00" in cand_path or not os.path.isabs(cand_path) or not os.path.isfile(cand_path):
                        self._mark_rejected("invalid file path")
                        return
                    script_text = _read_script_for_safety(cand_path)
                    if script_text is None:
                        self._mark_rejected("file unreadable or too large")
                        return
                    file_path = cand_path
                    script = script_text
                else:
                    script_bytes = base64.b64decode(raw_payload, validate=True)
                    if len(script_bytes) > MAX_PAYLOAD_BYTES:
                        self._mark_rejected("payload too large")
                        return
                    script = script_bytes.decode("utf-8", errors="replace")

                with self._stats_lock:
                    self.accepted_count += 1

                if self.safety_check is not None:
                    allowed, reason = self.safety_check(script)
                    if not allowed:
                        self._send_reply(conn, PowerShellResult(returncode=126, stdout="", stderr=reason))
                        return

                with self._stats_lock:
                    self.executed_count += 1

                if file_path is not None:
                    log.info("[PowerShell -File] %s", file_path[:240])
                    res = run_powershell_file(
                        file_path,
                        timeout_s=self.command_timeout_s,
                        show_window=True,
                        cwd=req_cwd,
                        powershell_exe=self.powershell_exe,
                        _on_proc=lambda p: self._track_proc(proc_slot, p),
                    )
                else:
                    log.info("[PowerShell] %s", script.strip()[:240])
                    res = run_powershell(
                        script,
                        timeout_s=self.command_timeout_s,
                        show_window=True,
                        cwd=req_cwd,
                        powershell_exe=self.powershell_exe,
                        _on_proc=lambda p: self._track_proc(proc_slot, p),
                    )
                log.info("[PowerShell] code=%s ms=%.0f out=%s", res.returncode, res.duration_ms, res.combined.strip()[:160])
                self._send_reply(conn, res)
        except (ConnectionResetError, BrokenPipeError, TimeoutError, socket.timeout):
            log.warning("DesktopBridge client disconnected before reply.")
        except Exception as exc:
            log.warning("DesktopBridge rejected/failed request: %s", type(exc).__name__)
            self._mark_rejected(type(exc).__name__)
        finally:
            with self._active_lock:
                self._active_conns.discard(conn)
                if proc_slot[0] is not None:
                    self._active_procs.discard(proc_slot[0])
            self._sem.release()

    def _mark_rejected(self, reason: str) -> None:
        with self._stats_lock:
            self.rejected_count += 1
        log.warning("DesktopBridge rejected request (%s)", reason)

    @staticmethod
    def _send_reply(conn: socket.socket, res: PowerShellResult) -> None:
        out_b64 = base64.b64encode(res.stdout.encode("utf-8", errors="replace")).decode("ascii")
        err_b64 = base64.b64encode(res.stderr.encode("utf-8", errors="replace")).decode("ascii")
        payload = f"{res.returncode}\n{out_b64}\n{err_b64}\n".encode("ascii")
        conn.settimeout(10.0)
        conn.sendall(payload)


def create_desktop_bridge(**kwargs) -> DesktopBridge:
    """Create and start an authenticated ephemeral-port DesktopBridge."""
    bridge = DesktopBridge(**kwargs)
    bridge.start()
    return bridge
