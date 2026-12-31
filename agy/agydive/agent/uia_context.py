"""Persistent low-latency Windows UI Automation context reader for AgyDive.

Runs a single background PowerShell STA worker (loading UIAutomationClient once)
and answers compact JSON queries over stdin/stdout in ~10-40 ms without spawning
a new process per turn. Gracefully returns None on non-Windows hosts, timeouts,
password fields, or apps without UIA text support.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Any

# Hard safety caps so prompts stay fast and never bloat LLM context.
DEFAULT_MAX_TEXT_CHARS = 400
DEFAULT_MAX_RUNS_CHARS = 520
DEFAULT_MAX_TOGGLES = 8
DEFAULT_QUERY_TIMEOUT_S = 0.55
DEFAULT_FIRST_QUERY_TIMEOUT_S = 3.0
DEFAULT_COOLDOWN_S = 3.0

_WORKER_SCRIPT_PATH = Path(__file__).resolve().parent / "_uia_worker.ps1"


def _collapse_runs(
    runs: list[dict[str, Any]],
    *,
    max_chars: int = 300,
    sel_start: int | None = None,
    sel_end: int | None = None,
) -> str:
    """Format UIA bold/italic character runs into compact annotated markup with optional caret/selection."""
    parts: list[str] = []
    total = 0
    u16_pos = 0
    has_sel = isinstance(sel_start, int) and isinstance(sel_end, int) and sel_start >= 0 and sel_end >= sel_start

    def _inject_markers(raw_seg: str, start_u16: int) -> str:
        if not has_sel or not raw_seg:
            return raw_seg.replace("\r", "").replace("\n", "↵")
        assert sel_start is not None and sel_end is not None
        seg_u16 = len(raw_seg.encode("utf-16-le", errors="surrogatepass")) // 2
        end_u16 = start_u16 + seg_u16
        out_chars: list[str] = []
        cur = start_u16
        for ch in raw_seg:
            ch_u16 = len(ch.encode("utf-16-le", errors="surrogatepass")) // 2
            if sel_start == sel_end:
                if cur == sel_start:
                    out_chars.append("⎸")
            else:
                if cur == sel_start:
                    out_chars.append("«")
                if cur == sel_end and cur != start_u16:
                    out_chars.append("»")
            if ch != "\r":
                out_chars.append("↵" if ch == "\n" else ch)
            cur += ch_u16
        if sel_start < sel_end and end_u16 == sel_end:
            out_chars.append("»")
        return "".join(out_chars)

    for run in runs:
        raw = str(run.get("t") or "")
        if not raw:
            continue
        is_b = bool(run.get("b"))
        is_i = bool(run.get("i"))
        seg_u16 = len(raw.encode("utf-16-le", errors="surrogatepass")) // 2
        safe = _inject_markers(raw, u16_pos)
        u16_pos += seg_u16
        if is_b and is_i:
            chunk = f"[BI]{safe}[/BI]"
        elif is_b:
            chunk = f"[B]{safe}[/B]"
        elif is_i:
            chunk = f"[I]{safe}[/I]"
        else:
            chunk = safe
        if total + len(chunk) > max_chars:
            remain = max(0, max_chars - total - 1)
            if remain > 0:
                parts.append(chunk[:remain] + "…")
            break
        parts.append(chunk)
        total += len(chunk)
    if has_sel and sel_start == sel_end and sel_start == u16_pos and total < max_chars:
        parts.append("⎸")
    return "".join(parts)


def format_uia_snapshot(snap: dict[str, Any] | None, *, max_total_chars: int = 1600) -> str:
    """Render a UIA snapshot dict as a compact prompt block, or '' if nothing useful."""
    if not snap or not snap.get("ok"):
        return ""
    ct = str(snap.get("controlType") or "").strip()
    name = str(snap.get("name") or "").strip()
    head_bits: list[str] = []
    if ct:
        label = f'{ct} "{name}"' if name else ct
        head_bits.append(f"Фокус: {label}")
    if snap.get("isPassword"):
        head_bits.append("Текст: <password>")
    if snap.get("toggle"):
        head_bits.append(f"Toggle={snap['toggle']}")

    lines: list[str] = []
    if head_bits:
        lines.append("[UIA] " + " | ".join(head_bits))

    if not snap.get("isPassword"):
        sel_obj = snap.get("selection")
        sel_s = sel_obj.get("start") if (isinstance(sel_obj, dict) and isinstance(sel_obj.get("start"), int)) else None
        sel_e = sel_obj.get("end") if (isinstance(sel_obj, dict) and isinstance(sel_obj.get("end"), int)) else None
        raw_text = str(snap.get("text") or "")
        runs = snap.get("runs")
        # A partial run walk must never replace the full UIA text or imply exact totals.
        if snap.get("runsTruncated") or not (isinstance(runs, list) and runs
                and all(isinstance(r, dict) and isinstance(r.get("t"), str)
                        and isinstance(r.get("b"), bool) and isinstance(r.get("i"), bool) for r in runs)
                and "".join(r["t"] for r in runs) == raw_text):
            runs = []
        count_styles = not snap.get("textTruncated") and bool(raw_text)

        markup = (
            _collapse_runs(runs, max_chars=650, sel_start=sel_s, sel_end=sel_e)
            if (isinstance(runs, list) and runs)
            else ""
        )
        if "text" in snap:
            txt = str(snap.get("text") or "").replace("\r", "").replace("\n", "↵")
            suffix = "…" if snap.get("textTruncated") else ""
            tlen = len(txt)  # Unicode code points, UIA selection offsets remain UTF-16
            doc_attrs: list[str] = []
            if "docBold" in snap:
                doc_attrs.append("B=" + ("ON" if snap["docBold"] else "OFF"))
            if "docItalic" in snap:
                doc_attrs.append("I=" + ("ON" if snap["docItalic"] else "OFF"))
            if snap.get("docFont"):
                doc_attrs.append(f"font={snap['docFont']}" if snap["docFont"] == "mixed" else str(snap["docFont"]))
            if snap.get("docSize") is not None:
                dsz = snap["docSize"]
                doc_attrs.append("size=mixed" if dsz == "mixed" else f"{dsz}pt")
            if count_styles and runs:
                b_cnt = 0
                i_cnt = 0
                bi_cnt = 0
                plain_cnt = 0
                for rn in runs:
                    rt = str(rn.get("t") or "").replace("\r", "")
                    n = len(rt)
                    rb = bool(rn.get("b"))
                    ri = bool(rn.get("i"))
                    if rb and ri:
                        bi_cnt += n
                        b_cnt += n
                        i_cnt += n
                    elif rb:
                        b_cnt += n
                    elif ri:
                        i_cnt += n
                    else:
                        plain_cnt += n
                stat = f"B={b_cnt} I={i_cnt} plain={plain_cnt}"
                if bi_cnt:
                    stat += f" BI={bi_cnt}"
                doc_attrs.insert(0, stat)
            elif count_styles and all(isinstance(snap.get(k), bool) for k in ("docBold", "docItalic")):
                b = tlen if snap["docBold"] else 0
                i = tlen if snap["docItalic"] else 0
                doc_attrs.insert(0, f"B={b} I={i} plain={0 if b or i else tlen} BI={min(b, i)}")
            attr_str = f" ({', '.join(doc_attrs)})" if doc_attrs else ""
            if markup:
                lines.append(f"[UIA] Текст с разметкой({tlen}{suffix}){attr_str}: {markup}")
            else:
                if isinstance(sel_obj, dict) and sel_s is not None and sel_e is not None:
                    raw = str(snap.get("text") or "").encode("utf-16-le", errors="surrogatepass")
                    def offset(n: int) -> int:
                        return len(raw[:max(0, n) * 2].decode("utf-16-le", errors="ignore").replace("\r", ""))
                    s0, s1 = offset(sel_s), offset(sel_e)
                    if sel_s * 2 > len(raw):
                        marked = txt
                    elif s0 == s1:
                        marked = f"{txt[:s0]}⎸{txt[s0:]}"
                    else:
                        marked = f"{txt[:s0]}«{txt[s0:s1]}»{txt[s1:]}"
                    lines.append(f'[UIA] Текст({tlen}{suffix}){attr_str}: "{marked}"')
                else:
                    lines.append(f'[UIA] Текст({tlen}{suffix}){attr_str}: "{txt}"')
        elif "value" in snap and str(snap.get("value") or ""):
            val = str(snap.get("value") or "")
            lines.append(f'[UIA] Значение: "{val}"')

        sel = snap.get("selection")
        if isinstance(sel, dict):
            s0 = sel.get("start")
            s1 = sel.get("end")
            stxt = str(sel.get("text") or "")
            attrs: list[str] = []
            if "bold" in sel:
                bval = sel["bold"]
                attrs.append("B=mixed" if bval == "mixed" else ("B=ON" if bval else "B=OFF"))
            if "italic" in sel:
                ival = sel["italic"]
                attrs.append("I=mixed" if ival == "mixed" else ("I=ON" if ival else "I=OFF"))
            if sel.get("font"):
                attrs.append(f"font={sel['font']}")
            if sel.get("size") is not None:
                attrs.append(f"size={sel['size']}")
            if sel.get("color"):
                attrs.append(f"color={sel['color']}")
            rng = f"[{s0}..{s1}]" if s0 is not None and s1 is not None else ""
            if stxt or attrs:
                lines.append(f'[UIA] Выделение{rng}: "{stxt}" ' + " ".join(attrs))

    toggles = snap.get("toggles")
    if isinstance(toggles, list) and toggles:
        items: list[str] = []
        for t in toggles[:8]:
            nm = str(t.get("name") or "").strip()
            st = str(t.get("state") or "").upper()
            st_short = "ON" if st == "ON" else ("OFF" if st == "OFF" else st)
            if nm:
                items.append(f"{nm}={st_short}({t.get('x')},{t.get('y')})")
        if items:
            lines.append("[UIA] Переключатели: " + ", ".join(items))

    controls = snap.get("controls")
    if isinstance(controls, list) and controls:
        citems: list[str] = []
        for c in controls[:8]:
            ct_i = str(c.get("type") or "").strip()
            nm_i = str(c.get("name") or "").strip()
            if nm_i:
                citems.append(f'{ct_i} "{nm_i}"({c.get("x")},{c.get("y")})')
        if citems:
            lines.append("[UIA] Элементы: " + ", ".join(citems))

    if not snap.get("isPassword"):
        visible = snap.get("visible")
        if isinstance(visible, list):
            # Keep the viewport separate from the editor, omitting duplicate field text.
            rows = [s.strip() for s in visible if isinstance(s, str) and s.strip() != raw_text.strip()]
            viewport = " | ".join(" ".join(s.replace("\ufffc", "").split()) for s in rows if s)
            if viewport:
                lines.append("[UIA] Visible: " + viewport[:850])

    # Avoid emitting a noisy block with nothing actionable (e.g., bare Pane with no text/toggle).
    if len(lines) == 1 and "Текст:" not in lines[0] and "Toggle=" not in lines[0]:
        if ct in ("Pane", "Window", "Document", "Custom", "Group", "Image"):
            return ""

    out = "\n".join(lines).strip()
    if len(out) > max_total_chars:
        out = out[: max_total_chars - 1] + "…"
    return out


class UiaContextReader:
    """Thread-safe persistent Windows UIA reader with bounded timeouts."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        max_text_chars: int = DEFAULT_MAX_TEXT_CHARS,
        max_runs_chars: int = DEFAULT_MAX_RUNS_CHARS,
        max_toggles: int = DEFAULT_MAX_TOGGLES,
        query_timeout_s: float = DEFAULT_QUERY_TIMEOUT_S,
        first_query_timeout_s: float = DEFAULT_FIRST_QUERY_TIMEOUT_S,
        cooldown_s: float = DEFAULT_COOLDOWN_S,
    ) -> None:
        self.enabled = bool(enabled) and sys.platform == "win32" and not os.environ.get("AGYDIVE_DISABLE_UIA")
        self.max_text_chars = max(40, int(max_text_chars))
        self.max_runs_chars = max(0, int(max_runs_chars))
        self.max_toggles = max(0, int(max_toggles))
        self.query_timeout_s = max(0.08, float(query_timeout_s))
        self.first_query_timeout_s = max(self.query_timeout_s, float(first_query_timeout_s))
        self.cooldown_s = max(0.0, float(cooldown_s))

        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._out_q: queue.Queue[str | None] = queue.Queue()
        self._ready = False
        self._stopped = False
        self._first_query_done = False
        self._req_seq = 0
        self._timeout_streak = 0
        self._cooldown_until = 0.0
        self._ocr_tmp_path: Path | None = None

    def start(self) -> bool:
        """Start the persistent PowerShell UIA worker if enabled."""
        if not self.enabled:
            return False
        with self._lock:
            if self._stopped:
                self._stopped = False
            if self._proc is not None and self._proc.poll() is None:
                return True
            return self._spawn_locked()

    def _spawn_locked(self) -> bool:
        self._ready = False
        self._first_query_done = False
        while not self._out_q.empty():
            try:
                self._out_q.get_nowait()
            except queue.Empty:
                break
        if not _WORKER_SCRIPT_PATH.is_file():
            return False
        ps_exe = "powershell.exe"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(
                [
                    ps_exe,
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-STA",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(_WORKER_SCRIPT_PATH),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception:
            self._proc = None
            return False

        proc = self._proc

        def _pump() -> None:
            try:
                assert proc.stdout is not None
                for ln in proc.stdout:
                    self._out_q.put(ln)
            except Exception:
                pass
            finally:
                self._out_q.put(None)

        self._reader_thread = threading.Thread(target=_pump, name="agydive-uia-reader", daemon=True)
        self._reader_thread.start()
        return True

    def _wait_ready_locked(self, timeout_s: float) -> bool:
        if self._ready:
            return True
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            remain = max(0.01, deadline - time.monotonic())
            try:
                ln = self._out_q.get(timeout=remain)
            except queue.Empty:
                return False
            if ln is None:
                return False
            s = ln.strip()
            if '"ready":true' in s or '"ready": true' in s:
                self._ready = True
                return True
        return False

    def _send_cmd(
        self,
        payload_body: dict[str, Any],
        *,
        timeout_s: float | None = None,
        bypass_cooldown: bool = False,
    ) -> dict[str, Any] | None:
        if not self.enabled or self._stopped:
            return None
        with self._lock:
            now = time.monotonic()
            if not bypass_cooldown and self._cooldown_until > now:
                return None
            if self._proc is None or self._proc.poll() is not None:
                if not self._spawn_locked():
                    return None
            if not self._ready:
                if not self._wait_ready_locked(self.first_query_timeout_s):
                    self._kill_locked()
                    self._cooldown_until = time.monotonic() + self.cooldown_s
                    return None
            proc = self._proc
            if proc is None or proc.stdin is None:
                return None
            # Drain stale unread replies buffered while in cooldown.
            while True:
                try:
                    stale = self._out_q.get_nowait()
                except queue.Empty:
                    break
                if stale is None:
                    self._kill_locked()
                    return None
            self._req_seq += 1
            req_id = self._req_seq
            payload = {"id": req_id, **payload_body}
            try:
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
            except Exception:
                self._kill_locked()
                return None

            eff_timeout = (
                self.first_query_timeout_s
                if not self._first_query_done
                else (self.query_timeout_s if timeout_s is None else float(timeout_s))
            )
            deadline = time.monotonic() + eff_timeout
            while True:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    self._timeout_streak += 1
                    self._cooldown_until = time.monotonic() + self.cooldown_s
                    # Only respawn PowerShell after repeated consecutive timeouts to avoid 1.5s kill/compile loops.
                    if self._timeout_streak >= 2:
                        self._kill_locked()
                        self._timeout_streak = 0
                    return None
                try:
                    ln = self._out_q.get(timeout=remain)
                except queue.Empty:
                    self._timeout_streak += 1
                    self._cooldown_until = time.monotonic() + self.cooldown_s
                    if self._timeout_streak >= 2:
                        self._kill_locked()
                        self._timeout_streak = 0
                    return None
                if ln is None:
                    self._kill_locked()
                    return None
                try:
                    data = json.loads(ln.strip())
                except Exception:
                    return None
                if not isinstance(data, dict):
                    return None
                resp_id = data.get("id")
                if resp_id is not None and resp_id != req_id:
                    continue
                self._first_query_done = True
                self._timeout_streak = 0
                self._cooldown_until = 0.0
                return data

    def snapshot(
        self,
        screen_width: int,
        screen_height: int,
        *,
        minimal: bool = False,
        origin_left: int = 0,
        origin_top: int = 0,
    ) -> dict[str, Any] | None:
        """Query focused element text, formatting runs, toggle states, and nearby controls."""
        return self._send_cmd(
            {
                "cmd": "snap",
                "w": int(max(1, screen_width)),
                "h": int(max(1, screen_height)),
                "ox": int(origin_left),
                "oy": int(origin_top),
                "maxText": self.max_text_chars,
                "maxRuns": 0 if minimal else self.max_runs_chars,
                "maxToggles": 0 if minimal else self.max_toggles,
                "minimal": bool(minimal),
            }
        )

    def page_text(self) -> dict[str, Any] | None:
        """Read a bounded accessible document only on an explicit READ_PAGE action."""
        return self._send_cmd({"cmd": "page_text"}, timeout_s=0.35)

    def find_tree_row(self, query: str, anchor: tuple[int, int], frame: Any) -> dict[str, Any] | None:
        """Resolve a visible, exact label near a just-expanded row, without an OCR fallback."""
        hwnd = getattr(frame, "foreground_hwnd", 0)
        if not hwnd or not query.strip():
            return None
        x, y = anchor
        w, h = frame.orig_width, frame.orig_height
        res = self._send_cmd(
            {"cmd": "tree_row", "hwnd": int(hwnd), "x": x, "y": y, "query": query, "w": w, "h": h},
            timeout_s=0.35, bypass_cooldown=True,
        )
        if not isinstance(res, dict) or not res.get("ok") or not res.get("found"):
            return None
        px, py = int(res["px"]), int(res["py"])
        if not (0 <= px - frame.orig_left < w and 0 <= py - frame.orig_top < h
                and abs(px - x) <= w * 0.14 and y + 3 < py <= y + h * 0.25):
            return None
        return dict(res, nx=round(1000 * (px-frame.orig_left) / w), ny=round(1000 * (py-frame.orig_top) / h))

    def find_element_center(
        self,
        query: str,
        screen_width: int,
        screen_height: int,
        *,
        origin_left: int = 0,
        origin_top: int = 0,
    ) -> dict[str, Any] | None:
        """Locate a visible UI element matching `query` via warm bounded UIA scan."""
        q = (query or "").strip()
        if not q:
            return None
        res = self._send_cmd(
            {
                "cmd": "find_element",
                "query": q,
                "w": int(max(1, screen_width)),
                "h": int(max(1, screen_height)),
                "ox": int(origin_left),
                "oy": int(origin_top),
            },
            timeout_s=0.45,
            bypass_cooldown=True,
        )
        return res if (isinstance(res, dict) and res.get("ok") and res.get("found")) else None

    def _get_ocr_tmp_path(self) -> Path:
        import tempfile

        if self._ocr_tmp_path is None:
            fd, tmp_raw = tempfile.mkstemp(prefix="agydive_ocr_", suffix=".png")
            os.close(fd)
            self._ocr_tmp_path = Path(tmp_raw)
        return self._ocr_tmp_path

    def ocr_find_text(
        self,
        query: str,
        screen_width: int,
        screen_height: int,
        *,
        region: tuple[int, int, int, int] | None = None,
        origin_left: int = 0,
        origin_top: int = 0,
    ) -> dict[str, Any] | None:
        """Locate visible screen text via warm cached Windows WinRT OCR (zero LLM tokens)."""
        q = (query or "").strip()
        if not q or not self.enabled or self._stopped:
            return None
        try:
            from PIL import ImageGrab
        except Exception:
            return None
        if region is not None and len(region) == 4:
            x0, y0, x1, y1 = [int(v) for v in region]
            if x1 <= x0 or y1 <= y0:
                return None
            bbox = (x0, y0, x1, y1)
            ox, oy = x0, y0
        else:
            bbox = (int(origin_left), int(origin_top), int(origin_left) + int(max(1, screen_width)), int(origin_top) + int(max(1, screen_height)))
            ox, oy = int(origin_left), int(origin_top)
        try:
            tmp_path = self._get_ocr_tmp_path()
            ImageGrab.grab(bbox=bbox, all_screens=True).save(str(tmp_path), "PNG")
            res = self._send_cmd(
                {
                    "cmd": "ocr_find",
                    "query": q,
                    "path": str(tmp_path),
                    "ox": ox,
                    "oy": oy,
                    "scrLeft": int(origin_left),
                    "scrTop": int(origin_top),
                    "w": int(max(1, screen_width)),
                    "h": int(max(1, screen_height)),
                },
                timeout_s=4.0,
                bypass_cooldown=True,
            )
            return res if (isinstance(res, dict) and res.get("ok") and res.get("found")) else None
        except Exception:
            return None

    def find_text_target(
        self,
        query: str,
        screen_width: int,
        screen_height: int,
        *,
        region: tuple[int, int, int, int] | None = None,
        origin_left: int = 0,
        origin_top: int = 0,
    ) -> dict[str, Any] | None:
        """Find text on screen via fast UIA first, falling back to warm WinRT OCR (optionally cropped)."""
        hit = self.find_element_center(
            query, screen_width, screen_height, origin_left=origin_left, origin_top=origin_top
        )
        if hit is not None:
            return hit
        return self.ocr_find_text(
            query, screen_width, screen_height, region=region, origin_left=origin_left, origin_top=origin_top
        )

    def snapshot_text(
        self,
        screen_width: int,
        screen_height: int,
        *,
        origin_left: int = 0,
        origin_top: int = 0,
    ) -> str:
        """Return compact formatted `[UIA]` prompt block, or '' if unavailable."""
        return format_uia_snapshot(
            self.snapshot(screen_width, screen_height, origin_left=origin_left, origin_top=origin_top)
        )

    def _kill_locked(self) -> None:
        proc = self._proc
        reader = self._reader_thread
        self._proc = None
        self._reader_thread = None
        self._ready = False
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=1.0)
            except Exception:
                pass
            for s_name in ("stdin", "stdout", "stderr"):
                stream = getattr(proc, s_name, None)
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
        if reader is not None and reader is not threading.current_thread() and reader.is_alive():
            reader.join(timeout=0.5)

    def stop(self) -> None:
        """Terminate the background PowerShell UIA worker cleanly."""
        with self._lock:
            self._stopped = True
            proc = self._proc
            if proc is not None and proc.poll() is None and proc.stdin is not None:
                try:
                    proc.stdin.write('{"cmd":"quit"}\n')
                    proc.stdin.flush()
                    proc.wait(timeout=0.8)
                except Exception:
                    pass
            self._kill_locked()
            tmp = self._ocr_tmp_path
            self._ocr_tmp_path = None
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
