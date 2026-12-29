"""1-click Cloudflare Quick Tunnel manager for outside-home AgyPhone access.

Uses official ``cloudflared`` (auto-downloads to ``%LOCALAPPDATA%\\Project AGY\\bin\\``
on first click if not already installed) to expose ``http://127.0.0.1:<port>`` over
HTTPS without router port-forwarding, VPNs, or manual configs.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable
import urllib.request

log = logging.getLogger("project_agy.tunnel")

_CF_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
_TRYCF_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.I)
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class CloudflareTunnelManager:
    """Thread-safe controller for a local ``cloudflared`` quick tunnel."""

    def __init__(
        self,
        local_port: int = 8765,
        on_url: Callable[[str], None] | None = None,
    ) -> None:
        self.local_port = int(local_port)
        self.on_url = on_url
        self._lock = threading.RLock()
        self._cb_lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._cancel_event = threading.Event()
        self._run_gen: int = 0
        self._state: str = "stopped"  # stopped | downloading | starting | running | error
        self._url: str = ""
        self._error: str = ""
        self._last_emitted_url: str = ""
        self._bin_cache: tuple[float, Path | None] = (0.0, None)

    @staticmethod
    def _bin_path() -> Path:
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local_app) / "Project AGY" / "bin" / "cloudflared.exe"

    def _find_binary(self, *, force: bool = False) -> Path | None:
        now = time.monotonic()
        cached_ts, cached_path = self._bin_cache
        if not force and cached_ts > 0.0 and (now - cached_ts) < 10.0:
            return cached_path
        found = shutil.which("cloudflared")
        res: Path | None = None
        if found:
            res = Path(found)
        else:
            cand = self._bin_path()
            try:
                if cand.is_file() and cand.stat().st_size > 1_000_000:
                    res = cand
            except OSError:
                res = None
        self._bin_cache = (now, res)
        return res

    @staticmethod
    def _verify_authenticode_cloudflare(exe_path: Path) -> None:
        if os.name != "nt":
            return
        escaped = str(exe_path).replace("'", "''")
        for q in ("\u2018", "\u2019", "\u201a", "\u201b"):
            escaped = escaped.replace(q, q + q)
        ps = (
            f"$s = Get-AuthenticodeSignature -LiteralPath '{escaped}'; "
            "$subj = if ($s.SignerCertificate) { [string]$s.SignerCertificate.Subject } else { '' }; "
            "if ($s.Status -ne 'Valid' -or $subj -notmatch 'Cloudflare') { "
            "Write-Error ('Invalid signature: ' + $s.Status + ' / ' + $subj); exit 1 }"
        )
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"cloudflared Authenticode verification failed: {(proc.stderr or proc.stdout).strip()[:240]}"
            )

    @staticmethod
    def _kill_proc(proc: subprocess.Popen[str] | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=4.0,
                    creationflags=_CREATE_NO_WINDOW,
                )
            else:
                proc.terminate()
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def status(self) -> dict[str, Any]:
        installed = self._find_binary() is not None
        with self._lock:
            alive = self._proc is not None and self._proc.poll() is None
            if self._state == "running" and not alive:
                self._state = "stopped"
                self._url = ""
            return {
                "state": self._state,
                "running": alive and bool(self._url),
                "url": self._url,
                "error": self._error,
                "installed": installed,
            }

    def start(self) -> dict[str, Any]:
        has_bin = self._find_binary() is not None
        with self._lock:
            if self._proc is not None and self._proc.poll() is None and self._state in ("starting", "running"):
                return {"ok": True, **self.status()}
            if self._state == "downloading":
                return {"ok": True, **self.status()}
            self._cancel_event = threading.Event()
            cancel_ev = self._cancel_event
            self._run_gen += 1
            gen = self._run_gen
            self._error = ""
            self._url = ""
            self._state = "starting" if has_bin else "downloading"

        t = threading.Thread(
            target=self._worker,
            args=(gen, cancel_ev),
            name="agy-cloudflare-tunnel",
            daemon=True,
        )
        t.start()
        return {"ok": True, **self.status()}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._cancel_event.set()
            self._run_gen += 1
            stop_gen = self._run_gen
            proc = self._proc
            self._proc = None
            prev_url = self._last_emitted_url or self._url
            self._url = ""
            self._last_emitted_url = ""
            self._state = "stopped"
            self._error = ""
        self._kill_proc(proc)
        # Only notify clear if this manager actually emitted a trycloudflare URL!
        if prev_url and self.on_url:
            with self._cb_lock:
                with self._lock:
                    should_clear = (self._run_gen == stop_gen and not self._last_emitted_url)
                if should_clear:
                    try:
                        self.on_url("")
                    except Exception:
                        log.debug("Tunnel on_url('') callback failed on stop", exc_info=True)
        return {"ok": True, **self.status()}

    def _ensure_binary(self, cancel_ev: threading.Event, gen: int = 0) -> Path:
        exe = self._find_binary(force=True)
        if exe is not None:
            return exe
        dest = self._bin_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(f".{gen}.{os.getpid()}.part")
        log.info("Downloading cloudflared to %s ...", dest)
        req = urllib.request.Request(_CF_URL, headers={"User-Agent": "ProjectAGY/2.4"})
        try:
            from core.ssl_utils import get_ssl_context

            with urllib.request.urlopen(req, timeout=180, context=get_ssl_context()) as resp:
                with open(tmp, "wb") as out:
                    while True:
                        if cancel_ev.is_set():
                            raise InterruptedError("Tunnel start cancelled during download")
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
            if cancel_ev.is_set():
                raise InterruptedError("Tunnel start cancelled during download")
            self._verify_authenticode_cloudflare(tmp)
            os.replace(tmp, dest)
            self._bin_cache = (time.monotonic(), dest)
            return dest
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def _worker(self, gen: int, cancel_ev: threading.Event) -> None:
        proc: subprocess.Popen[str] | None = None
        watchdog: threading.Timer | None = None
        timed_out = threading.Event()
        try:
            exe = self._ensure_binary(cancel_ev, gen)
            with self._lock:
                if cancel_ev.is_set() or self._run_gen != gen:
                    return
                self._state = "starting"
            cmd = [
                str(exe),
                "tunnel",
                "--url",
                f"http://127.0.0.1:{self.local_port}",
                "--no-autoupdate",
            ]
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_CREATE_NO_WINDOW,
            )
            with self._lock:
                if cancel_ev.is_set() or self._run_gen != gen:
                    self._kill_proc(proc)
                    return
                self._proc = proc

            found_url = ""

            def _on_timeout() -> None:
                if not found_url and not cancel_ev.is_set():
                    timed_out.set()
                    self._kill_proc(proc)

            watchdog = threading.Timer(30.0, _on_timeout)
            watchdog.daemon = True
            watchdog.start()

            assert proc.stdout is not None
            for line in proc.stdout:
                if cancel_ev.is_set():
                    break
                m = _TRYCF_RE.search(line)
                if m and not found_url:
                    found_url = m.group(0).rstrip("/")
                    if watchdog is not None:
                        watchdog.cancel()
                    emit_url = ""
                    with self._lock:
                        if cancel_ev.is_set() or self._run_gen != gen:
                            break
                        self._url = found_url
                        self._last_emitted_url = found_url
                        self._state = "running"
                        emit_url = found_url
                    log.info("Cloudflare Tunnel live: %s", emit_url)
                    if self.on_url and not cancel_ev.is_set():
                        with self._cb_lock:
                            with self._lock:
                                still_live = (self._run_gen == gen and self._url == emit_url and not cancel_ev.is_set())
                            if still_live:
                                try:
                                    self.on_url(emit_url)
                                except Exception:
                                    log.debug("Tunnel on_url callback failed", exc_info=True)

            if watchdog is not None:
                watchdog.cancel()
            rc = proc.wait()
            if timed_out.is_set() and not found_url:
                raise TimeoutError("Timed out waiting for trycloudflare.com URL")
            clear_cb = False
            with self._lock:
                if self._run_gen == gen and self._proc is proc:
                    self._proc = None
                    was_running = self._state == "running" and bool(self._last_emitted_url)
                    if cancel_ev.is_set():
                        self._state = "stopped"
                        self._url = ""
                    elif was_running:
                        self._state = "stopped"
                        self._url = ""
                        self._last_emitted_url = ""
                        clear_cb = True
                    elif rc != 0:
                        self._state = "error"
                        self._error = f"cloudflared exited with code {rc}"
                    else:
                        self._state = "stopped"
                        self._url = ""
            if clear_cb and self.on_url:
                with self._cb_lock:
                    with self._lock:
                        still_clear = (self._run_gen == gen and not self._last_emitted_url)
                    if still_clear:
                        try:
                            self.on_url("")
                        except Exception:
                            log.debug("Tunnel on_url('') callback failed on exit", exc_info=True)
        except InterruptedError:
            with self._lock:
                if self._run_gen == gen:
                    self._state = "stopped"
                    self._url = ""
        except Exception as exc:
            log.warning("Cloudflare Tunnel error: %s", exc)
            with self._lock:
                if self._run_gen == gen:
                    self._state = "error"
                    self._error = str(exc)[:220]
                    self._url = ""
        finally:
            if watchdog is not None:
                watchdog.cancel()
            self._kill_proc(proc)
            with self._lock:
                if self._proc is proc:
                    self._proc = None
