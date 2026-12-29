"""Fast in-process PC control adapter for Project AGY.

Directly binds to ``agydive.engine`` package-level functions (DXGI/GDI capture,
CoreAudio COM, ``DIVE_MAGIC``-tagged Unicode ``SendInput`` mouse & keyboard,
window enum/focus, clipboard, ``open_path_verified``) so clicks, keystrokes,
window ops, and audio control execute in milliseconds with zero ``Add-Type`` C#
compilation and zero ``ctypes.windll.user32`` prototype collisions.
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import asdict, is_dataclass
import io
import json
import os
import re
import secrets
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.ssl_utils import get_ssl_context
from .agy_runner import kill_process_tree

_DPI_AWARE_DONE = False
_ENGINE_CACHE_SET = False
_ENGINE_CACHE_MOD: Any = None
_YT_VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_CLIENT_VERSION = os.environ.get("AGY_YT_CLIENT_VERSION", "2.20261201.00.00")


def _opt_int(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    return int(round(float(val)))


def _ensure_dpi_aware() -> None:
    global _DPI_AWARE_DONE
    if _DPI_AWARE_DONE:
        return
    mod = _import_agydive_engine()
    if mod is not None and hasattr(mod, "ensure_dpi_aware"):
        try:
            mod.ensure_dpi_aware()
            _DPI_AWARE_DONE = True
            return
        except Exception:
            pass
    try:
        u32 = ctypes.WinDLL("user32")
        u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            _DPI_AWARE_DONE = True
            return
        u32.SetProcessDPIAware.argtypes = []
        u32.SetProcessDPIAware.restype = wintypes.BOOL
        if u32.SetProcessDPIAware():
            _DPI_AWARE_DONE = True
    except Exception:
        pass


def _virtual_screen_metrics() -> Dict[str, int]:
    _ensure_dpi_aware()
    mod = _import_agydive_engine()
    if mod is not None and hasattr(mod, "get_virtual_screen_rect"):
        try:
            vl, vt, vw, vh = mod.get_virtual_screen_rect()
            return {"left": int(vl), "top": int(vt), "width": int(vw), "height": int(vh)}
        except Exception:
            pass
    try:
        u32 = ctypes.WinDLL("user32")
        u32.GetSystemMetrics.argtypes = [ctypes.c_int]
        u32.GetSystemMetrics.restype = ctypes.c_int
        return {
            "left": int(u32.GetSystemMetrics(76)),
            "top": int(u32.GetSystemMetrics(77)),
            "width": int(u32.GetSystemMetrics(78)),
            "height": int(u32.GetSystemMetrics(79)),
        }
    except Exception:
        return {"left": 0, "top": 0, "width": 0, "height": 0}


_MOUSE_ACTION_ALIASES = {
    "dblclick": "double_click",
    "double-click": "double_click",
    "doubleclick": "double_click",
    "2x": "double_click",
    "2x_click": "double_click",
    "triple-click": "triple_click",
    "tripleclick": "triple_click",
    "3x": "triple_click",
    "rclick": "right_click",
    "right-click": "right_click",
    "rightclick": "right_click",
    "mclick": "middle_click",
    "middle-click": "middle_click",
    "middleclick": "middle_click",
    "pos": "position",
}


def _to_json_obj(val: Any) -> Any:
    """Recursively convert dataclasses (AudioStatus, AudioSessionInfo, WindowInfo) to dicts."""
    if is_dataclass(val) and not isinstance(val, type):
        return {k: _to_json_obj(v) for k, v in asdict(val).items()}
    if isinstance(val, dict):
        return {k: _to_json_obj(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_to_json_obj(v) for v in val]
    return val


def _audio_status_dict(st: Any) -> Dict[str, Any]:
    raw = _to_json_obj(st)
    if isinstance(raw, dict):
        vol = raw.get("volume_percent", raw.get("volumePercent", 0))
        muted = bool(raw.get("muted", False))
        return {"volumePercent": int(vol), "volume_percent": int(vol), "muted": muted}
    return {"raw": raw}


def _session_list_json(sessions: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in sessions or []:
        d = _to_json_obj(item)
        if isinstance(d, dict):
            vol = d.get("volume_percent", d.get("volumePercent", 0))
            out.append(
                {
                    "pid": int(d.get("pid", 0)),
                    "process": str(d.get("process", "")),
                    "state": str(d.get("state", "")),
                    "volumePercent": int(vol),
                    "volume_percent": int(vol),
                    "muted": bool(d.get("muted", False)),
                }
            )
    return out


def _run_ps(script: str, timeout_s: float = 20.0) -> Dict[str, Any]:
    """Run PowerShell script via stdin (avoids Windows 32K -EncodedCommand limit) and kill process tree on timeout."""
    wrapped = (
        "[Console]::InputEncoding = [System.Text.Encoding]::UTF8\r\n"
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\r\n"
        "$OutputEncoding = [System.Text.Encoding]::UTF8\r\n"
        f"{script}\r\n"
    )
    proc: Optional[subprocess.Popen[str]] = None
    try:
        proc = subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                "-",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        stdout, stderr = proc.communicate(input=wrapped, timeout=timeout_s)
        return {
            "ok": proc.returncode == 0,
            "exitCode": proc.returncode,
            "stdout": stdout or "",
            "stderr": (stderr or "").strip(),
        }
    except subprocess.TimeoutExpired:
        if proc is not None:
            kill_process_tree(proc.pid)
            try:
                proc.communicate(timeout=3.0)
            except Exception:
                pass
        return {"ok": False, "exitCode": -1, "stdout": "", "stderr": f"Timeout after {timeout_s}s"}
    except Exception as exc:
        return {"ok": False, "exitCode": 1, "stdout": "", "stderr": str(exc)}


def _escape_ps(s: str) -> str:
    text = str(s or "")
    for ch in ("'", "\u2018", "\u2019", "\u201a", "\u201b"):
        text = text.replace(ch, ch + ch)
    return text


def search_youtube_top_video(query: str, timeout_s: float = 10.0) -> List[Dict[str, str]]:
    """Search YouTube via Innertube JSON API (no EU consent redirect), HTML fallback."""
    results: List[Dict[str, str]] = []
    ssl_ctx = get_ssl_context()
    try:
        body = json.dumps(
            {
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": _YT_CLIENT_VERSION,
                        "hl": "ru",
                        "gl": "UA",
                    }
                },
                "query": query,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://www.youtube.com/youtubei/v1/search",
            data=body,
            headers={
                "Content-Type": "application/json",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s, context=ssl_ctx) as resp:
            data = json.loads(resp.read(2_000_000).decode("utf-8", errors="replace"))
        sections = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        for sec in sections:
            for item in sec.get("itemSectionRenderer", {}).get("contents", []):
                vr = item.get("videoRenderer")
                if not vr or not vr.get("videoId"):
                    continue
                vid = str(vr["videoId"]).strip()
                if not _YT_VID_RE.fullmatch(vid):
                    continue
                title_runs = vr.get("title", {}).get("runs") or []
                title = "".join(r.get("text", "") for r in title_runs) or vr.get("title", {}).get("simpleText", "")
                owner_runs = vr.get("ownerText", {}).get("runs") or []
                channel = "".join(r.get("text", "") for r in owner_runs)
                duration = vr.get("lengthText", {}).get("simpleText", "")
                results.append(
                    {
                        "videoId": vid,
                        "title": title,
                        "channel": channel,
                        "duration": duration,
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                )
                if len(results) >= 5:
                    return results
    except Exception:
        pass

    try:
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "ru-RU,ru;q=0.9,uk-UA;q=0.8,en;q=0.7",
                "Cookie": "SOCS=CAI; CONSENT=YES+cb",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout_s, context=ssl_ctx) as resp:
            html = resp.read(2_000_000).decode("utf-8", errors="replace")
        m = re.search(r'"videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})"', html)
        if m:
            vid = m.group(1)
            results.append(
                {
                    "videoId": vid,
                    "title": query,
                    "channel": "",
                    "duration": "",
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
            )
    except Exception:
        pass

    return results


def _import_agydive_engine() -> Any:
    global _ENGINE_CACHE_SET, _ENGINE_CACHE_MOD
    if _ENGINE_CACHE_SET:
        return _ENGINE_CACHE_MOD
    try:
        import agydive.engine as eng_mod  # type: ignore

        _ENGINE_CACHE_MOD = eng_mod
    except Exception:
        _ENGINE_CACHE_MOD = None
    _ENGINE_CACHE_SET = True
    return _ENGINE_CACHE_MOD


class FastPCController:
    """Fast unified PC controller backed by ``agydive.engine`` package functions."""

    def __init__(self, agydive: Any = None, screenshots_dir: Optional[Path] = None) -> None:
        self._agydive = agydive
        self._audio_ctl: Any = None
        self.screenshots_dir = Path(screenshots_dir) if screenshots_dir else (Path.cwd() / "data" / "screenshots")

    @property
    def engine(self) -> Any:
        if self._agydive is not None:
            eng = getattr(self._agydive, "engine", None)
            if eng is not None:
                return eng
        return None

    def _get_audio(self) -> Any:
        eng = self.engine
        if eng is not None and getattr(eng, "audio", None) is not None:
            return eng.audio
        if self._audio_ctl is None:
            mod = _import_agydive_engine()
            if mod is not None and hasattr(mod, "CoreAudioController"):
                self._audio_ctl = mod.CoreAudioController()
        return self._audio_ctl

    def _cursor_pos(self) -> Tuple[int, int]:
        _ensure_dpi_aware()
        mod = _import_agydive_engine()
        if mod is not None and hasattr(mod, "get_cursor_pos"):
            try:
                x, y = mod.get_cursor_pos()
                return int(x), int(y)
            except Exception:
                pass
        try:
            u32 = ctypes.WinDLL("user32")
            u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            u32.GetCursorPos.restype = wintypes.BOOL
            pt = wintypes.POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            return int(pt.x), int(pt.y)
        except Exception:
            return 0, 0

    def _foreground_title(self) -> str:
        mod = _import_agydive_engine()
        if mod is not None and hasattr(mod, "get_foreground_window"):
            try:
                fg = mod.get_foreground_window()
                if fg is not None:
                    return str(getattr(fg, "title", "") or "")
            except Exception:
                pass
        try:
            u32 = ctypes.WinDLL("user32")
            u32.GetForegroundWindow.argtypes = []
            u32.GetForegroundWindow.restype = wintypes.HWND
            u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            u32.GetWindowTextLengthW.restype = ctypes.c_int
            u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u32.GetWindowTextW.restype = ctypes.c_int
            hwnd = u32.GetForegroundWindow()
            if not hwnd:
                return ""
            ln = u32.GetWindowTextLengthW(hwnd)
            if ln <= 0:
                return ""
            buf = ctypes.create_unicode_buffer(ln + 1)
            u32.GetWindowTextW(hwnd, buf, ln + 1)
            return buf.value
        except Exception:
            return ""

    # -------- Screenshots --------

    def capture_jpeg_bytes(self, max_edge: int = 1280, quality: int = 68) -> Optional[bytes]:
        if self._agydive is not None and hasattr(self._agydive, "get_last_screenshot_jpeg"):
            try:
                data = self._agydive.get_last_screenshot_jpeg(max_edge=max_edge, quality=quality)
                if data:
                    return bytes(data)
            except Exception:
                pass
        eng = self.engine
        if eng is not None and getattr(eng, "capture", None) is not None:
            try:
                frame = eng.capture.capture_full(max_edge=max_edge, jpeg_quality=quality)
                jbytes = getattr(frame, "jpeg_bytes", None)
                if jbytes:
                    return bytes(jbytes)
            except Exception:
                pass
        try:
            from PIL import ImageGrab

            _ensure_dpi_aware()
            img = ImageGrab.grab(all_screens=False)
            w, h = img.size
            if max(w, h) > max_edge:
                scale = max_edge / float(max(w, h))
                img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=quality)
            return buf.getvalue()
        except Exception:
            return None

    def take_screenshot(self, hover_x: Optional[int] = None, hover_y: Optional[int] = None) -> Dict[str, Any]:
        _ensure_dpi_aware()
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.screenshots_dir / "last_screen.png"
        hx = _opt_int(hover_x)
        hy = _opt_int(hover_y)
        prev_cursor: Optional[Tuple[int, int]] = None
        if hx is not None and hy is not None:
            prev_cursor = self._cursor_pos()
            mod = _import_agydive_engine()
            if mod is not None and hasattr(mod, "move"):
                try:
                    mod.move(hx, hy)
                    time.sleep(0.03)
                except Exception:
                    pass
            else:
                try:
                    u32 = ctypes.WinDLL("user32")
                    u32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
                    u32.SetCursorPos.restype = wintypes.BOOL
                    u32.SetCursorPos(hx, hy)
                    time.sleep(0.03)
                except Exception:
                    pass
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=False)
            tmp_path = self.screenshots_dir / f".last_screen.{os.getpid()}.{secrets.token_hex(6)}.tmp.png"
            try:
                img.save(tmp_path, format="PNG")
                os.replace(tmp_path, out_path)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
            w, h = img.size
            cx, cy = self._cursor_pos()
            vs = _virtual_screen_metrics()
            return {
                "ok": True,
                "path": str(out_path),
                "width": w,
                "height": h,
                "dimensions": f"{w}x{h}",
                "origin": {"x": 0, "y": 0},
                "monitor": "primary",
                "allScreens": False,
                "virtualScreen": vs,
                "dpiAware": True,
                "cursor": {"x": cx, "y": cy},
                "foregroundWindow": self._foreground_title(),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            if prev_cursor is not None:
                px, py = prev_cursor
                mod = _import_agydive_engine()
                if mod is not None and hasattr(mod, "move"):
                    try:
                        mod.move(px, py)
                    except Exception:
                        pass
                else:
                    try:
                        u32 = ctypes.WinDLL("user32")
                        u32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
                        u32.SetCursorPos.restype = wintypes.BOOL
                        u32.SetCursorPos(px, py)
                    except Exception:
                        pass

    # -------- Audio / Media --------

    def media_control(self, action: str, volume_percent: Optional[int] = None, app_name: str = "") -> Dict[str, Any]:
        act = (action or "status").lower()
        audio = self._get_audio()
        if audio is not None:
            try:
                if act == "status":
                    return {"ok": True, "action": act, **_audio_status_dict(audio.status())}
                if act == "unmute":
                    st = audio.set_mute(False)
                    return {"ok": True, "action": act, **_audio_status_dict(st)}
                if act == "mute":
                    st = audio.set_mute(True)
                    return {"ok": True, "action": act, **_audio_status_dict(st)}
                if act == "set_volume":
                    pct = max(0, min(100, int(50 if volume_percent is None else volume_percent)))
                    st = audio.set_volume(pct)
                    return {"ok": True, "action": act, **_audio_status_dict(st)}
                if act in ("volume_up", "volume_down"):
                    delta = 15 if act == "volume_up" else -15
                    st = audio.adjust_volume(delta)
                    return {"ok": True, "action": act, **_audio_status_dict(st)}
                if act in ("play_pause", "next", "prev"):
                    audio.media_key(act)
                    return {"ok": True, "action": act, **_audio_status_dict(audio.status())}
                if act == "list_sessions":
                    return {"ok": True, "action": act, "sessions": _session_list_json(audio.list_sessions())}
                if act == "unmute_all_apps":
                    res = audio.unmute_apps(app_name or None)
                    return {"ok": True, "action": act, "result": _to_json_obj(res)}
                if act == "set_app_volume":
                    if not (app_name or "").strip():
                        return {"ok": False, "action": act, "error": "app_name is required for set_app_volume"}
                    pct = max(0, min(100, int(100 if volume_percent is None else volume_percent)))
                    res = audio.set_app_volume(app_name, pct)
                    return {"ok": True, "action": act, "result": _to_json_obj(res)}
            except Exception as exc:
                return {"ok": False, "action": act, "error": str(exc)}

        if act in ("play_pause", "next", "prev", "volume_up", "volume_down", "mute"):
            vk_map = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}
            vk = vk_map[act]
            mod = _import_agydive_engine()
            if mod is not None and hasattr(mod, "send_media_vk"):
                try:
                    mod.send_media_vk(vk)
                    return {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "fallback": "send_media_vk"}
                except Exception:
                    pass
            try:
                u32 = ctypes.WinDLL("user32")
                u32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]
                u32.keybd_event.restype = None
                u32.keybd_event(vk, 0, 0x01, 0)
                u32.keybd_event(vk, 0, 0x01 | 0x02, 0)
                return {"ok": True, "action": act, "fallback": "vk_media_key"}
            except Exception as exc:
                return {"ok": False, "action": act, "error": str(exc)}
        return {"ok": False, "action": act, "error": "CoreAudio controller unavailable"}

    def play_youtube(self, query: str) -> Dict[str, Any]:
        videos = search_youtube_top_video(query)
        if not videos:
            raise RuntimeError(f'На YouTube ничего не найдено по запросу: "{query}"')
        top = videos[0]
        audio_info: Dict[str, Any] = {}
        try:
            audio_info = self.media_control("unmute")
        except Exception:
            pass
        try:
            os.startfile(top["url"])  # type: ignore[attr-defined]
        except Exception:
            _run_ps(f"Start-Process '{_escape_ps(top['url'])}'")
        return {
            "ok": True,
            "opened": top,
            "alternatives": [{"title": v["title"], "channel": v["channel"], "url": v["url"]} for v in videos[1:4]],
            "audio": audio_info,
        }

    # -------- Windows (uses agydive.engine directly — no EnumWindows argtypes collision!) --------

    def window_control(
        self,
        action: str = "list",
        target: str | int = "",
        x: Optional[int] = None,
        y: Optional[int] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> Dict[str, Any]:
        act = (action or "list").strip().lower()
        valid_actions = ("list", "minimize", "restore", "focus", "maximize", "close", "move_resize")
        if act not in valid_actions:
            return {"ok": False, "action": act, "error": f"Unknown window action: {action}"}
        ix, iy, iw, ih = _opt_int(x), _opt_int(y), _opt_int(width), _opt_int(height)
        if act == "move_resize" and None in (ix, iy, iw, ih):
            return {"ok": False, "action": act, "error": "x, y, width, height are required for move_resize"}
        tgt: str | int = target
        if isinstance(target, str) and target.strip().isascii() and target.strip().isdigit():
            tgt = int(target.strip())

        mod = _import_agydive_engine()
        if mod is not None and hasattr(mod, "list_windows"):
            try:
                if act == "list":
                    wins = [_to_json_obj(w) for w in mod.list_windows()]
                    return {"ok": True, "action": act, "windows": wins}
                if act == "move_resize":
                    matched = mod.find_windows(tgt) if tgt != "" else []
                    if isinstance(tgt, str) and len(matched) > 1:
                        exact = [w for w in matched if str(getattr(w, "title", "")).lower() == tgt.strip().lower()]
                        if exact:
                            matched = exact
                    for w in matched:
                        mod.move_window(w.hwnd, int(ix), int(iy), int(iw), int(ih))  # type: ignore[arg-type]
                    out: Dict[str, Any] = {
                        "ok": len(matched) > 0,
                        "action": act,
                        "query": target,
                        "matchedCount": len(matched),
                        "matched": [_to_json_obj(w) for w in matched],
                    }
                    if not matched:
                        out["error"] = f"No window matching {target!r}"
                    return out
                raw = _to_json_obj(mod.window_action(act, tgt))
                ok_flag = bool(raw.get("ok", True)) if isinstance(raw, dict) else True
                out = {"ok": ok_flag, "action": act, "result": raw}
                if not ok_flag and isinstance(raw, dict):
                    out["error"] = raw.get("error") or f"No window matching {target!r}"
                return out
            except Exception as exc:
                return {"ok": False, "action": act, "error": str(exc)}

        # Private WinDLL instance with explicit 64-bit argtypes avoids cached windll collisions & HWND truncation!
        u32 = ctypes.WinDLL("user32")

        class _RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u32.EnumWindows.argtypes = [cb_type, wintypes.LPARAM]
        u32.EnumWindows.restype = wintypes.BOOL
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.IsWindowVisible.restype = wintypes.BOOL
        u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindowTextLengthW.restype = ctypes.c_int
        u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetWindowTextW.restype = ctypes.c_int
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.GetWindowThreadProcessId.restype = wintypes.DWORD
        u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        u32.GetWindowRect.restype = wintypes.BOOL
        u32.IsIconic.argtypes = [wintypes.HWND]
        u32.IsIconic.restype = wintypes.BOOL
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.ShowWindow.restype = wintypes.BOOL
        u32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.ShowWindowAsync.restype = wintypes.BOOL
        u32.SetForegroundWindow.argtypes = [wintypes.HWND]
        u32.SetForegroundWindow.restype = wintypes.BOOL
        u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.PostMessageW.restype = wintypes.BOOL
        u32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
        u32.MoveWindow.restype = wintypes.BOOL

        wins_out: List[Dict[str, Any]] = []

        @cb_type
        def _cb(hwnd, _lparam):
            if not u32.IsWindowVisible(hwnd):
                return True
            ln = u32.GetWindowTextLengthW(hwnd)
            if ln <= 0:
                return True
            buf = ctypes.create_unicode_buffer(ln + 1)
            u32.GetWindowTextW(hwnd, buf, ln + 1)
            title = buf.value.strip()
            if not title:
                return True
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rect = _RECT()
            u32.GetWindowRect(hwnd, ctypes.byref(rect))
            wins_out.append(
                {
                    "hwnd": int(hwnd),
                    "title": title,
                    "pid": int(pid.value),
                    "minimized": bool(u32.IsIconic(hwnd)),
                    "left": rect.left,
                    "top": rect.top,
                    "right": rect.right,
                    "bottom": rect.bottom,
                }
            )
            return True

        u32.EnumWindows(_cb, 0)
        if act == "list":
            return {"ok": True, "action": act, "windows": wins_out}

        if isinstance(tgt, int):
            matched = [w for w in wins_out if w["hwnd"] == tgt]
            q = str(tgt)
        else:
            q = str(tgt or "").lower().strip()
            matched = [w for w in wins_out if q and q in w["title"].lower()]
            if len(matched) > 1:
                exact = [w for w in matched if w["title"].lower() == q]
                if exact:
                    matched = exact
        for w in matched:
            hwnd = wintypes.HWND(w["hwnd"])
            if act == "minimize":
                u32.ShowWindowAsync(hwnd, 6)
            elif act in ("restore", "focus"):
                u32.ShowWindow(hwnd, 9)
                u32.SetForegroundWindow(hwnd)
            elif act == "maximize":
                u32.ShowWindowAsync(hwnd, 3)
                u32.SetForegroundWindow(hwnd)
            elif act == "close":
                u32.PostMessageW(hwnd, 0x0010, 0, 0)
            elif act == "move_resize":
                u32.ShowWindow(hwnd, 9)
                u32.MoveWindow(hwnd, int(ix), int(iy), int(iw), int(ih), True)  # type: ignore[arg-type]

        return {
            "ok": len(matched) > 0,
            "action": act,
            "query": q,
            "matchedCount": len(matched),
            "matched": matched,
            **({"error": f"No window matching {target!r}"} if not matched else {}),
        }

    # -------- Mouse & Keyboard (DIVE_MAGIC-tagged Unicode SendInput!) --------

    def mouse_control(
        self,
        action: str = "click",
        x: Optional[int] = None,
        y: Optional[int] = None,
        x2: Optional[int] = None,
        y2: Optional[int] = None,
        button: str = "left",
        scroll_amount: int = 0,
        focus_target: str = "",
    ) -> Dict[str, Any]:
        raw_act = (action or "click").strip().lower()
        act = _MOUSE_ACTION_ALIASES.get(raw_act, raw_act)
        focus_ok: Optional[bool] = None
        if focus_target:
            fres = self.window_control("focus", focus_target)
            focus_ok = bool(fres.get("ok"))
            if not focus_ok:
                return {
                    "ok": False,
                    "action": act,
                    "focusOk": False,
                    "error": f"Could not focus target window: {focus_target!r}",
                }
            time.sleep(0.05)
        btn = (button or "left").strip().lower()
        if btn not in ("left", "right", "middle"):
            return {"ok": False, "action": act, "error": f"Invalid mouse button: {button!r}"}

        try:
            ix, iy, ix2, iy2 = _opt_int(x), _opt_int(y), _opt_int(x2), _opt_int(y2)
            iscroll = int(scroll_amount or 0)
        except (TypeError, ValueError) as exc:
            return {"ok": False, "action": act, "error": f"Invalid numeric mouse argument: {exc}"}

        mod = _import_agydive_engine()
        if mod is not None and hasattr(mod, "click"):
            extra: Dict[str, Any] = {}
            if focus_ok is not None:
                extra["focusOk"] = focus_ok
            if hasattr(mod, "clear_last_input_error"):
                try:
                    mod.clear_last_input_error()
                except Exception:
                    pass
            try:
                if act == "move":
                    if ix is None or iy is None:
                        return {"ok": False, "action": act, "error": "x and y are required for move"}
                    mod.move(ix, iy)
                elif act == "click":
                    mod.click(ix, iy, button=btn)
                elif act == "double_click":
                    u32 = ctypes.WinDLL("user32")
                    u32.GetDoubleClickTime.argtypes = []
                    u32.GetDoubleClickTime.restype = wintypes.UINT
                    mod.double_click(ix, iy, button=btn)
                    extra["doubleClickTimeMs"] = int(u32.GetDoubleClickTime() or 500)
                elif act == "triple_click":
                    u32 = ctypes.WinDLL("user32")
                    u32.GetDoubleClickTime.argtypes = []
                    u32.GetDoubleClickTime.restype = wintypes.UINT
                    dct = int(u32.GetDoubleClickTime() or 500)
                    if hasattr(mod, "triple_click"):
                        mod.triple_click(ix, iy, button=btn)
                    else:
                        gap_s = max(0.02, min(0.055, (dct / 1000.0) * 0.2))
                        mod.click(ix, iy, button=btn, hold_ms=20)
                        time.sleep(gap_s)
                        mod.click(None, None, button=btn, duration_ms=0, hold_ms=20)
                        time.sleep(gap_s)
                        mod.click(None, None, button=btn, duration_ms=0, hold_ms=20)
                    extra["doubleClickTimeMs"] = dct
                elif act == "right_click":
                    mod.right_click(ix, iy)
                elif act == "middle_click":
                    mod.middle_click(ix, iy)
                elif act == "down":
                    mod.mouse_down(x=ix, y=iy, button=btn)
                elif act == "up":
                    mod.mouse_up(x=ix, y=iy, button=btn)
                elif act == "drag":
                    if None in (ix, iy, ix2, iy2):
                        return {"ok": False, "action": act, "error": "x, y, x2, y2 are required for drag"}
                    mod.drag(ix, iy, ix2, iy2, button=btn)  # type: ignore[arg-type]
                elif act == "scroll":
                    mod.scroll(iscroll, x=ix, y=iy)
                elif act == "hscroll":
                    mod.hscroll(iscroll, x=ix, y=iy)
                elif act == "position":
                    pass
                else:
                    return {"ok": False, "action": act, "error": f"Unknown mouse action: {action}"}
                input_err = None
                if act != "position" and hasattr(mod, "last_input_error"):
                    try:
                        input_err = mod.last_input_error()
                    except Exception:
                        input_err = None
                cx, cy = mod.position()
                if input_err:
                    return {
                        "ok": False,
                        "action": act,
                        "tagged": "DIVE_MAGIC",
                        "cursor": {"x": int(cx), "y": int(cy)},
                        "error": str(input_err),
                        **extra,
                    }
                return {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "cursor": {"x": int(cx), "y": int(cy)}, **extra}
            except Exception as exc:
                return {"ok": False, "action": act, "error": str(exc), **extra}

        return {"ok": False, "action": act, "error": "agydive.engine input module unavailable"}

    def keyboard_control(
        self,
        action: str = "press",
        keys: str = "",
        text: str = "",
        repeat: int = 1,
        delay_ms: int = 30,
        focus_target: str = "",
    ) -> Dict[str, Any]:
        act = (action or "press").strip().lower()
        focus_ok: Optional[bool] = None
        if focus_target:
            fres = self.window_control("focus", focus_target)
            focus_ok = bool(fres.get("ok"))
            if not focus_ok:
                return {
                    "ok": False,
                    "action": act,
                    "focusOk": False,
                    "error": f"Could not focus target window: {focus_target!r}",
                }
            time.sleep(0.05)

        mod = _import_agydive_engine()
        if mod is not None and hasattr(mod, "type_text"):
            extra: Dict[str, Any] = {}
            if focus_ok is not None:
                extra["focusOk"] = focus_ok
            if hasattr(mod, "clear_last_input_error"):
                try:
                    mod.clear_last_input_error()
                except Exception:
                    pass
            try:
                reps = max(1, min(50, int(1 if repeat is None else repeat)))
                eff_delay = max(0, min(200, int(0 if delay_ms is None else delay_ms)))
                if act == "type":
                    mod.type_text(text, delay_ms=eff_delay)
                    res_d: Dict[str, Any] = {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "length": len(text), **extra}
                elif act in ("press", "hotkey", "down", "up") and not str(keys or "").strip():
                    return {"ok": False, "action": act, "error": f"keys is required for {act}", **extra}
                elif act == "press":
                    mod.press(keys, repeat=reps, delay_ms=eff_delay)
                    res_d = {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "keys": keys, **extra}
                elif act == "hotkey":
                    for i in range(reps):
                        mod.hotkey(keys)
                        if i < reps - 1 and eff_delay > 0:
                            time.sleep(eff_delay / 1000.0)
                    res_d = {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "keys": keys, **extra}
                elif act == "down":
                    mod.key_down(keys)
                    res_d = {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "keys": keys, **extra}
                elif act == "up":
                    mod.key_up(keys)
                    res_d = {"ok": True, "action": act, "tagged": "DIVE_MAGIC", "keys": keys, **extra}
                else:
                    return {"ok": False, "action": act, "error": f"Unknown keyboard action: {action}", **extra}
                if hasattr(mod, "last_input_error"):
                    try:
                        input_err = mod.last_input_error()
                    except Exception:
                        input_err = None
                    if input_err:
                        res_d["ok"] = False
                        res_d["error"] = str(input_err)
                return res_d
            except Exception as exc:
                return {"ok": False, "action": act, "error": str(exc), **extra}

        return {"ok": False, "action": act, "error": "agydive.engine input module unavailable"}

    # -------- Clipboard / Apps / Shell --------

    def clipboard_control(self, action: str = "get", text: str = "") -> Dict[str, Any]:
        act = (action or "get").lower()
        mod = _import_agydive_engine()
        if mod is not None and hasattr(mod, "clipboard_get"):
            try:
                if act == "get":
                    return {"ok": True, "action": act, "text": str(mod.clipboard_get() or "")}
                if act == "set":
                    mod.clipboard_set(text)
                    return {"ok": True, "action": act, "length": len(text)}
                if act == "clear":
                    mod.clipboard_clear()
                    return {"ok": True, "action": act}
            except Exception:
                pass
        if act == "get":
            res = _run_ps("$c = Get-Clipboard -Raw; if ($null -eq $c) { '' } else { [Console]::Out.Write($c) }")
            return {"ok": res["ok"], "action": act, "text": res["stdout"], "error": res["stderr"] if not res["ok"] else ""}
        if act == "set":
            b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
            res = _run_ps(f"$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')); Set-Clipboard -Value $t")
            return {"ok": res["ok"], "action": act, "length": len(text), **({"error": res["stderr"]} if not res["ok"] else {})}
        if act == "clear":
            res = _run_ps("Set-Clipboard -Value $null")
            return {"ok": res["ok"], "action": act, **({"error": res["stderr"]} if not res["ok"] else {})}
        raise ValueError(f"Unknown clipboard action: {action}")

    def app_control(self, action: str = "open", target: str = "", args: str = "") -> Dict[str, Any]:
        act = (action or "open").lower()
        if act == "open":
            if not target:
                raise ValueError("target is required for open")
            if not args:
                mod = _import_agydive_engine()
                if mod is not None and hasattr(mod, "open_path_verified"):
                    try:
                        res = _to_json_obj(mod.open_path_verified(target))
                        ok_flag = bool(res.get("ok", True)) if isinstance(res, dict) else True
                        if ok_flag:
                            return {"ok": True, "action": act, "target": target, "result": res}
                    except Exception:
                        pass
                try:
                    os.startfile(target)  # type: ignore[attr-defined]
                    return {"ok": True, "action": act, "target": target}
                except Exception:
                    pass
            cmd = (
                f"Start-Process -FilePath '{_escape_ps(target)}' -ArgumentList '{_escape_ps(args)}'"
                if args
                else f"Start-Process '{_escape_ps(target)}'"
            )
            res = _run_ps(cmd)
            return {"ok": res["ok"], "action": act, "target": target, "error": res["stderr"] if not res["ok"] else ""}

        if act == "list_processes":
            mod = _import_agydive_engine()
            if mod is not None and hasattr(mod, "list_processes"):
                try:
                    procs = _to_json_obj(mod.list_processes(target or None))
                    return {"ok": True, "action": act, "processes": procs}
                except Exception:
                    pass
            q = _escape_ps(target).lower()
            res = _run_ps(
                f"$q='{q}'; "
                "$p = Get-Process | Where-Object { -not $q -or $_.ProcessName.ToLower().Contains($q) -or $_.MainWindowTitle.ToLower().Contains($q) } | "
                "Sort-Object WorkingSet64 -Descending | Select-Object -First 40 Id, ProcessName, MainWindowTitle, @{N='MemMB';E={[math]::Round($_.WorkingSet64/1MB,1)}}; "
                "ConvertTo-Json -InputObject @($p) -Compress"
            )
            if not res["ok"]:
                return {"ok": False, "action": act, "error": res["stderr"], "processes": []}
            try:
                return {"ok": True, "action": act, "processes": json.loads(res["stdout"].strip() or "[]")}
            except Exception:
                return {"ok": res["ok"], "action": act, "raw": res["stdout"].strip()}

        if act == "kill_process":
            if not target:
                raise ValueError("target is required for kill_process")
            st = _escape_ps(target.strip())
            res = _run_ps(
                f"$t='{st}'; "
                "if ($t -match '^\\d+$') { Stop-Process -Id ([int]$t) -Force -ErrorAction Stop; \"Killed PID $t\" } "
                "else { $tn = $t -replace '(?i)\\.exe$',''; "
                "$m=@(Get-Process -Name $tn -ErrorAction SilentlyContinue); "
                "if ($m.Count -eq 0) { "
                "$cand=@(Get-Process | Where-Object { $_.ProcessName.ToLower().Contains($tn.ToLower()) } | Select-Object -First 8 | ForEach-Object { \"$($_.ProcessName) ($($_.Id))\" }); "
                "if ($cand.Count -gt 0) { throw \"No exact process named '$t'. Ambiguous partial matches: $($cand -join ', '). Pass exact name or PID.\" }; "
                "throw \"Process not found: $t\" }; "
                "$m | Stop-Process -Force; \"Killed $($m.Count) process(es)\" }"
            )
            return {"ok": res["ok"], "action": act, "target": target, "message": res["stdout"].strip(), "error": res["stderr"] if not res["ok"] else ""}

        raise ValueError(f"Unknown app action: {action}")

    def run_shell(self, command: str, timeout_seconds: int = 30) -> Dict[str, Any]:
        if not command.strip():
            raise ValueError("command is required")
        t = max(1, min(120, int(timeout_seconds or 30)))
        res = _run_ps(command, timeout_s=float(t))
        return {
            "ok": res["ok"],
            "exitCode": res["exitCode"],
            "stdout": res["stdout"][:12000],
            "stderr": res["stderr"][:4000],
        }
