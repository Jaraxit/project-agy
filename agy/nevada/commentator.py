"""Feature #19 — 15-second «Игровой комментатор» (ScreenCommentator) for Nevada.

Captures lightweight JPEG frames (800px, q55) without moving the mouse, asks
``gemini-helium-low`` (fallback ``gemini-helium-xhigh``) for 1–2 short
witty Russian commentary sentences (<= 22 words, avoids repeating last 3 remarks),
and speaks via Nevada TTS without ever holding ``NevadaController._cmd_lock``.
"""

from __future__ import annotations

from collections import deque
import logging
import re
import threading
import time
from typing import Any, Callable

from .acp_client import NevadaAcpClient

log = logging.getLogger("project_agy.nevada.commentator")

DEFAULT_INTERVAL_S = 15.0
MIN_INTERVAL_S = 5.0
MAX_INTERVAL_S = 300.0
DEFAULT_MAX_EDGE = 800
DEFAULT_JPEG_QUALITY = 55
MAX_WORDS = 22


def _clean_remark(text: str, max_words: int = MAX_WORDS) -> str:
    clean = re.sub(r"^\s*(?:SAY|COMMENT|КОММЕНТАРИЙ)\s*:\s*", "", str(text or ""), flags=re.I)
    clean = re.sub(r"[*_`#~>\[\]]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip(" \"'«»")
    if not clean or clean.upper() in ("SILENT", "SKIP", "NONE"):
        return ""
    words = clean.split()
    if len(words) > max_words:
        clean = " ".join(words[:max_words]).rstrip(",.;:!?") + "."
    return clean


class _LazyScreenCapturer:
    """Lazily caches one ScreenCapture instance and recreates it only on error."""

    def __init__(self, max_edge: int = DEFAULT_MAX_EDGE, quality: int = DEFAULT_JPEG_QUALITY) -> None:
        self._max_edge = max_edge
        self._quality = quality
        self._lock = threading.Lock()
        self._cap: Any | None = None

    def capture(self) -> bytes | None:
        with self._lock:
            try:
                if self._cap is None:
                    from agydive.engine.capture import ScreenCapture  # type: ignore

                    self._cap = ScreenCapture(max_edge=self._max_edge, jpeg_quality=self._quality)
                frame = self._cap.capture_full(max_edge=self._max_edge, jpeg_quality=self._quality)
                return bytes(frame.jpeg_bytes) if getattr(frame, "jpeg_bytes", None) else None
            except Exception as exc:
                log.warning("ScreenCommentator capture failed: %s", exc)
                self._close_locked()
                return None

    def _close_locked(self) -> None:
        cap = self._cap
        self._cap = None
        if cap is not None and hasattr(cap, "close"):
            try:
                cap.close()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            self._close_locked()


_DEFAULT_CAPTURER = _LazyScreenCapturer()


def _default_capture_jpeg(max_edge: int = DEFAULT_MAX_EDGE, quality: int = DEFAULT_JPEG_QUALITY) -> bytes | None:
    """Capture a lightweight full-screen JPEG without touching the mouse."""
    if max_edge == DEFAULT_MAX_EDGE and quality == DEFAULT_JPEG_QUALITY:
        return _DEFAULT_CAPTURER.capture()
    cap = _LazyScreenCapturer(max_edge=max_edge, quality=quality)
    try:
        return cap.capture()
    finally:
        cap.close()


class ScreenCommentator:
    """Periodic lightweight screen commentary daemon using ``gemini-helium-low``."""

    def __init__(
        self,
        *,
        agy_path: str | None = None,
        model: str = "gemini-helium-low",
        fallback_model: str = "gemini-helium-xhigh",
        interval_s: float = DEFAULT_INTERVAL_S,
        acp_client: Any | None = None,
        capture_fn: Callable[[], bytes | None] | None = None,
        speak_fn: Callable[[str], Any] | None = None,
        is_silent_fn: Callable[[], bool] | None = None,
        is_tts_busy_fn: Callable[[], bool] | None = None,
        is_agydive_busy_fn: Callable[[], bool] | None = None,
        event_bus: Any | None = None,
        extra_env: dict[str, str] | None = None,
        lang: str = "ru",
        assistant_name: str = "Nevada",
    ) -> None:
        self.agy_path = agy_path
        self.model = str(model or "gemini-helium-low")
        self.fallback_model = "" if fallback_model is None else str(fallback_model)
        self._interval_s = self._clamp_interval(interval_s)
        self._extra_env = dict(extra_env) if extra_env else None
        self._lang = "en" if str(lang or "ru").strip().lower().startswith("en") else "ru"
        self._assistant_name = str(assistant_name or "Nevada").strip() or "Nevada"

        self._owns_acp = acp_client is None
        self._acp: Any | None = acp_client
        self._owned_capturer: _LazyScreenCapturer | None = _LazyScreenCapturer() if capture_fn is None else None
        self._capture_fn = capture_fn or self._owned_capturer.capture  # type: ignore[union-attr]
        self._speak_fn = speak_fn
        self._is_silent_fn = is_silent_fn
        self._is_tts_busy_fn = is_tts_busy_fn
        self._is_agydive_busy_fn = is_agydive_busy_fn
        self._event_bus = event_bus

        self._lock = threading.RLock()
        self._wake_cond = threading.Condition(self._lock)
        self._wake_seq = 0
        self._enabled = False
        self._gen = 0
        self._stop_event = threading.Event()
        self._abort_event = threading.Event()
        self._abort_event.set()
        self._thread: threading.Thread | None = None
        self._recent_remarks: deque[str] = deque(maxlen=3)
        self._last_remark = ""
        self._last_tick_ts = 0.0
        self._last_skip_reason = ""
        self._remarks_count = 0

    @property
    def lang(self) -> str:
        with self._lock:
            return self._lang

    @lang.setter
    def lang(self, value: str | None) -> None:
        norm = "en" if str(value or "ru").strip().lower().startswith("en") else "ru"
        with self._lock:
            self._lang = norm

    @property
    def assistant_name(self) -> str:
        with self._lock:
            return self._assistant_name

    @assistant_name.setter
    def assistant_name(self, value: str | None) -> None:
        clean = str(value or "Nevada").strip() or "Nevada"
        with self._lock:
            self._assistant_name = clean

    @staticmethod
    def _clamp_interval(interval_s: float | None) -> float:
        if interval_s is None:
            return DEFAULT_INTERVAL_S
        try:
            val = float(interval_s)
        except (TypeError, ValueError):
            return DEFAULT_INTERVAL_S
        return max(MIN_INTERVAL_S, min(MAX_INTERVAL_S, val))

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def interval_s(self) -> float:
        with self._lock:
            return self._interval_s

    def start(self) -> None:
        """Start background scheduler thread (remains idle until enabled)."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="nevada-commentator",
                daemon=True,
            )
            self._thread.start()

    @staticmethod
    def _close_acp_async(acp: Any) -> None:
        def _do_close() -> None:
            if hasattr(acp, "cancel"):
                try:
                    acp.cancel()
                except Exception:
                    pass
            if hasattr(acp, "close"):
                try:
                    acp.close()
                except Exception:
                    pass

        threading.Thread(target=_do_close, name="nevada-commentator-close", daemon=True).start()

    def stop(self) -> None:
        """Disable commentary, cancel in-flight calls, close owned ACP, and join thread."""
        with self._lock:
            self._gen += 1
            self._abort_event.set()
            self._enabled = False
            acp = self._acp
            owns = self._owns_acp
            if owns:
                self._acp = None
            t = self._thread
            self._thread = None
            self._stop_event.set()
            self._wake_seq += 1
            self._wake_cond.notify_all()
        if owns and acp is not None:
            self._close_acp_async(acp)
        elif acp is not None and hasattr(acp, "cancel"):
            try:
                acp.cancel()
            except Exception:
                pass
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        if self._owned_capturer is not None:
            self._owned_capturer.close()

    def set_enabled(self, enabled: bool, interval_s: float | None = None) -> dict[str, Any]:
        """Enable or disable periodic 15s screen commentary."""
        eff = bool(enabled)
        close_acp: Any | None = None
        with self._lock:
            if interval_s is not None:
                self._interval_s = self._clamp_interval(interval_s)
            self._enabled = eff
            self._gen += 1
            if eff:
                self._abort_event = threading.Event()
                self._last_skip_reason = ""
            else:
                self._abort_event.set()
                if self._owns_acp and self._acp is not None:
                    close_acp = self._acp
                    self._acp = None
            self._wake_seq += 1
            self._wake_cond.notify_all()
        if eff:
            self.start()
        elif close_acp is not None:
            self._close_acp_async(close_acp)
        st = self.status()
        self._emit({"event": "state", **st})
        return st

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._enabled,
                "interval_s": self._interval_s,
                "model": self.model,
                "fallback_model": self.fallback_model,
                "remarks_count": self._remarks_count,
                "last_remark": self._last_remark,
                "last_tick_ts": self._last_tick_ts,
                "last_skip_reason": self._last_skip_reason,
                "recent_remarks": list(self._recent_remarks),
            }

    def _ensure_acp(self) -> Any:
        with self._lock:
            if self._acp is not None:
                return self._acp
            self._acp = NevadaAcpClient(
                agy_path=self.agy_path,
                model=self.model,
                fallback_model=self.fallback_model,
                default_timeout_s=14.0,
                extra_env=self._extra_env,
            )
            return self._acp

    def _skip(self, reason: str) -> dict[str, Any]:
        with self._lock:
            self._last_skip_reason = reason
            self._last_tick_ts = time.time()
        return {"ok": True, "skipped": True, "reason": reason, "remark": ""}

    def _build_prompt(self, recent: list[str]) -> str:
        with self._lock:
            name = self._assistant_name
            lang = self._lang
        name = str(name or "Nevada").strip() or "Nevada"
        lang = str(lang or "ru").strip().lower()
        if lang.startswith("en"):
            avoid_en = ""
            if recent:
                joined = " | ".join(f'"{r}"' for r in recent)
                avoid_en = f"\nDo NOT repeat recent remarks: {joined}."
            return (
                f'You are "{name}", a witty, friendly screen/game commentator. '
                "Look at the screenshot and give 1–2 short, fun sentences (up to 20 words) about what is happening on screen. "
                "Default to natural English (matching the UI language), without strictly locking out another language if explicitly requested or clearly intended on screen. "
                "No markdown, no quotes, no greetings."
                f"{avoid_en}"
            )
        ru_name = "Невада" if name.lower() in ("nevada", "невада") else name
        avoid = ""
        if recent:
            joined = " | ".join(f"«{r}»" for r in recent)
            avoid = f"\nНЕ повторяй недавние реплики: {joined}."
        return (
            f"Ты — остроумный, добрый игровой комментатор «{ru_name}». "
            "Посмотри на скриншот и дай 1–2 коротких весёлых предложения (до 20 слов) о том, что происходит на экране. "
            "По умолчанию отвечай на русском (язык интерфейса), но не фиксируй язык жёстко, если явно нужен другой. "
            "Без маркдауна, без кавычек, без приветствий."
            f"{avoid}"
        )

    def _should_skip_busy(self) -> str | None:
        for reason, fn in (
            ("silent", self._is_silent_fn),
            ("tts_busy", self._is_tts_busy_fn),
            ("agydive_busy", self._is_agydive_busy_fn),
        ):
            if fn is not None:
                try:
                    if fn():
                        return reason
                except Exception:
                    pass
        return None

    def _is_gen_active(self, gen: int, abort_ev: threading.Event, *, force: bool) -> bool:
        if abort_ev.is_set() and not force:
            return False
        if force:
            return True
        with self._lock:
            return self._enabled and self._gen == gen

    def run_once(self, *, force: bool = False) -> dict[str, Any]:
        """Run one commentary tick cleanly (used by scheduler loop and unit tests)."""
        with self._lock:
            if not force and not self._enabled:
                return self._skip("disabled")
            recent = list(self._recent_remarks)
            gen = self._gen
            abort_ev = self._abort_event
            if abort_ev.is_set() and not force:
                return self._skip("aborted")

        busy = self._should_skip_busy()
        if busy is not None:
            return self._skip(busy)

        try:
            jpg = self._capture_fn()
        except Exception as exc:
            log.warning("ScreenCommentator capture error: %s", exc)
            return self._skip("capture_error")

        if not jpg:
            return self._skip("no_capture")

        if not self._is_gen_active(gen, abort_ev, force=force):
            return self._skip("disabled")
        if not force:
            busy = self._should_skip_busy()
            if busy is not None:
                return self._skip(busy)

        try:
            acp = self._ensure_acp()
            turn = acp.ask(
                self._build_prompt(recent),
                model=self.model,
                image_bytes=jpg,
                image_mime="image/jpeg",
                abort_event=abort_ev,
                timeout_s=14.0,
            )
        except Exception as exc:
            log.warning("ScreenCommentator ACP error: %s", exc)
            with self._lock:
                self._last_skip_reason = "acp_error"
                self._last_tick_ts = time.time()
            return {"ok": False, "skipped": False, "reason": "acp_error", "error": str(exc), "remark": ""}

        if not getattr(turn, "ok", False):
            reason = "cancelled" if getattr(turn, "cancelled", False) else "llm_error"
            with self._lock:
                self._last_skip_reason = reason
                self._last_tick_ts = time.time()
            return {"ok": False, "skipped": reason == "cancelled", "reason": reason, "remark": ""}

        remark = _clean_remark(getattr(turn, "text", ""))
        if not remark:
            return self._skip("empty_remark")

        if not self._is_gen_active(gen, abort_ev, force=force):
            return self._skip("disabled")
        if not force:
            busy = self._should_skip_busy()
            if busy is not None:
                return self._skip(busy)

        norm_new = remark.lower().strip(" .!?")
        with self._lock:
            if not self._is_gen_active(gen, abort_ev, force=force):
                return self._skip("disabled")
            if any(norm_new == old.lower().strip(" .!?") for old in self._recent_remarks):
                return self._skip("repeat_remark")
            self._recent_remarks.append(remark)
            self._last_remark = remark
            self._last_skip_reason = ""
            self._last_tick_ts = time.time()
            self._remarks_count += 1
            count = self._remarks_count
            interval = self._interval_s

        if self._speak_fn is not None:
            try:
                self._speak_fn(remark)
            except Exception as exc:
                log.warning("ScreenCommentator speak error: %s", exc)

        self._emit(
            {
                "event": "remark",
                "enabled": self.enabled,
                "interval_s": interval,
                "remark": remark,
                "remarks_count": count,
                "model": getattr(turn, "model", self.model),
                "ok": True,
                "ts": time.time(),
            }
        )
        return {"ok": True, "skipped": False, "remark": remark, "model": getattr(turn, "model", self.model)}

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                enabled = self._enabled
                interval = self._interval_s
                seq = self._wake_seq
            if not enabled:
                with self._lock:
                    if self._wake_seq == seq and not self._stop_event.is_set():
                        self._wake_cond.wait(timeout=1.0)
                continue
            try:
                self.run_once()
            except Exception as exc:
                log.warning("ScreenCommentator loop tick failed (continuing): %s", exc)
                with self._lock:
                    self._last_skip_reason = "loop_error"
                    self._last_tick_ts = time.time()
            with self._lock:
                if self._wake_seq == seq and not self._stop_event.is_set():
                    self._wake_cond.wait(timeout=interval)

    def _emit(self, payload: dict[str, Any]) -> None:
        if self._event_bus is not None and hasattr(self._event_bus, "emit"):
            try:
                self._event_bus.emit("nevada.commentator", payload)
            except Exception:
                pass
