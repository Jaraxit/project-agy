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
        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._state: str = "stopped"  # stopped | downloading | starting | running | error
        self._url: str = ""
        self._error: str = ""

    @staticmethod
    def _bin_path() -> Path:
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local_app) / "Project AGY" / "bin" / "cloudflared.exe"

    def _find_binary(self) -> Path | None:
        found = shutil.which("cloudflared")
        if found:
            return Path(found)
        cand = self._bin_path()
        return cand if cand.is_file() and cand.stat().st_size > 1_000_000 else None

    def status(self) -> dict[str, Any]:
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
                "installed": self._find_binary() is not None,
            }

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None and self._state in ("starting", "running"):
                return {"ok": True, **self.status()}
            if self._state == "downloading":
                return {"ok": True, **self.status()}
            self._error = ""
            self._url = ""
            self._state = "starting" if self._find_binary() else "downloading"

        t = threading.Thread(target=self._worker, name="agy-cloudflare-tunnel", daemon=True)
        t.start()
        return {"ok": True, **self.status()}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._url = ""
            self._state = "stopped"
            self._error = ""
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self.on_url:
            try:
                self.on_url("")
            except Exception:
                pass
        return {"ok": True, **self.status()}

    def _ensure_binary(self) -> Path:
        exe = self._find_binary()
        if exe is not None:
            return exe
        dest = self._bin_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".exe.part")
        log.info("Downloading cloudflared to %s ...", dest)
        req = urllib.request.Request(_CF_URL, headers={"User-Agent": "ProjectAGY/2.2"})
        with urllib.request.urlopen(req, timeout=180) as resp:
            with open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out, length=256 * 1024)
        os.replace(tmp, dest)
        return dest

    def _worker(self) -> None:
        try:
            exe = self._ensure_binary()
            with self._lock:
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
                self._proc = proc
            deadline = time.monotonic() + 30.0
            found_url = ""
            assert proc.stdout is not None
            for line in proc.stdout:
                m = _TRYCF_RE.search(line)
                if m and not found_url:
                    found_url = m.group(0).rstrip("/")
                    with self._lock:
                        self._url = found_url
                        self._state = "running"
                    log.info("Cloudflare Tunnel live: %s", found_url)
                    if self.on_url:
                        try:
                            self.on_url(found_url)
                        except Exception:
                            pass
                if not found_url and time.monotonic() > deadline:
                    raise TimeoutError("Timed out waiting for trycloudflare.com URL")
            rc = proc.wait()
            with self._lock:
                if self._proc is proc:
                    self._proc = None
                    if self._state == "running":
                        self._state = "stopped"
                        self._url = ""
                    elif not self._error and rc not in (0, -15, 1):
                        self._state = "error"
                        self._error = f"cloudflared exited with code {rc}"
        except Exception as exc:
            log.warning("Cloudflare Tunnel error: %s", exc)
            with self._lock:
                self._state = "error"
                self._error = str(exc)[:220]
                self._url = ""
