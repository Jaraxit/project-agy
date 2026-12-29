"""NevadaController — unified fast voice & desktop assistant for Project AGY.

Combines Nevada's strengths (fast Russian routing, concise SILENT/SAY UX,
authenticated desktop PowerShell bridge) with AgyDive's techniques (warm
`agy acp --stdio`, fast local path, live overlay bubbles, zero-block chimes)
and fixes every bug identified in the Nevada v1 audit.
"""

from __future__ import annotations

import base64
import logging
import re
import threading
import time
from typing import Any, Callable

from .acp_client import AntigravityDelegator, NevadaAcpClient
from .commentator import ScreenCommentator
from .desktop_bridge import DesktopBridge, create_desktop_bridge
from .extras import (
    ActionHistory,
    TimerManager,
    build_briefing,
    check_command_safety,
    easter_egg_reply,
    format_duration_ru,
    get_clipboard,
)
from .router import (
    _FALLBACK_APPS,
    build_system_prompt,
    parse_llm_directive,
    real_desktop_path,
    route_intent,
    split_ps_and_say,
    try_agydive_fast_path,
)

log = logging.getLogger("project_agy.nevada")

_EXTRA_LAUNCH_TARGETS = frozenset({
    "antigravity",
    "agy",
    "vscode",
    "code",
    "obsidian",
    "telegram",
    "discord",
    "spotify",
    "steam",
    "chrome",
    "edge",
    "firefox",
})


def _is_known_launch_target(target: str) -> bool:
    key = (target or "").strip(" \"'«»").lower()
    if not key:
        return False
    if key in _FALLBACK_APPS or key in _EXTRA_LAUNCH_TARGETS:
        return True
    return any(key == label.lower() for _, label in _FALLBACK_APPS.values())


def _clean_for_speech(text: str, max_words: int = 32) -> str:
    clean = re.sub(r"[*_`#~>\[\]]+", " ", str(text or ""))
    clean = re.sub(r"\s+", " ", clean).strip()
    words = clean.split()
    if len(words) > max_words:
        return " ".join(words[:max_words]) + "."
    return clean


def _cfg_get(config: Any, key: str, default: Any) -> Any:
    if config is None:
        return default
    if isinstance(config, dict):
        if key in config:
            return config[key]
        snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key).lower()
        return config.get(snake, default)
    if hasattr(config, key):
        return getattr(config, key)
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key).lower()
    return getattr(config, snake, default)


class NevadaController:
    """High-level coordinator for Nevada's voice/text commands, timers, and delegation."""

    def __init__(
        self,
        config: Any = None,
        event_bus: Any = None,
        identity: Any = None,
        voice: Any = None,
        agydive: Any = None,
        phone_callback: Callable[..., Any] | None = None,
        chimes: Any = None,
        *,
        acp_client: Any = None,
        delegator: Any = None,
        bridge: DesktopBridge | None = None,
        commentator: Any = None,
        vocab: Any = None,
    ) -> None:
        self.config = config
        self.event_bus = event_bus
        self.identity = identity
        self.voice = voice
        self.agydive = agydive
        self.phone_callback = phone_callback
        self.chimes = chimes
        self._vocab = vocab
        self._owns_commentator = commentator is None
        self.commentator = commentator

        self._lock = threading.RLock()
        self._lifecycle_lock = threading.Lock()
        self._cmd_lock = threading.Lock()
        self._delegation_lock = threading.Lock()
        self._silent: bool = bool(_cfg_get(config, "nevadaSilent", False))
        self._gaming_mode: bool = bool(_cfg_get(config, "gamingMode", False))
        self._jarvis_mode: bool = bool(_cfg_get(config, "jarvisMode", False))
        self._lang: str = (
            "en"
            if str(_cfg_get(config, "ui_language", None) or _cfg_get(config, "uiLanguage", "ru") or "ru")
            .strip()
            .lower()
            .startswith("en")
            else "ru"
        )
        self._assistant_name: str = (
            " ".join(
                str(_cfg_get(config, "assistant_name", None) or _cfg_get(config, "assistantName", "Nevada") or "Nevada")
                .strip()
                .split()
            )[:32]
            or "Nevada"
        )
        self._started = False
        self._abort_event = threading.Event()

        # Pending confirmation state (for destructive PowerShell actions)
        self._pending_ps: str | None = None
        self._pending_expires_at: float = 0.0

        # History & Timers
        self.history = ActionHistory(maxlen=50)
        self.timers = TimerManager(on_expire=self._on_timer_expired)

        # Authenticated ephemeral-port PowerShell bridge
        self._owns_bridge = bridge is None
        self.bridge = bridge

        # Persistent ACP client & Antigravity delegator
        self._owns_acp = acp_client is None
        self.acp_client = acp_client
        self.delegator = delegator

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start desktop bridge, timer scheduler, and warm up persistent ACP client."""
        with self._lifecycle_lock:
            with self._lock:
                if self._started:
                    return
                self._started = True
                self._abort_event.clear()

            if self.bridge is None:
                self.bridge = create_desktop_bridge(
                    safety_check=self._bridge_safety_check,
                )
            elif not self.bridge.is_running:
                self.bridge.start()

            extra_env = self.bridge.env_for_subprocess()
            disable_xhigh = bool(_cfg_get(self.config, "disableXhigh", False) or _cfg_get(self.config, "disable_xhigh", False))
            model = str(_cfg_get(self.config, "voiceModel", "gemini-helium-low"))
            if disable_xhigh and "xhigh" in model.lower():
                model = "gemini-helium-low"
            if disable_xhigh:
                fallback_model = ""
            else:
                fallback_model = str(
                    _cfg_get(self.config, "fallbackModel", "")
                    or _cfg_get(self.config, "escalationModel", "")
                    or "gemini-helium-xhigh"
                )
            chat_model = str(_cfg_get(self.config, "chatModel", "gemini-helium-low"))
            if disable_xhigh and "xhigh" in chat_model.lower():
                chat_model = "gemini-helium-low"
            agy_path = _cfg_get(self.config, "agyPath", None)
            comm_interval = 25.0 if bool(_cfg_get(self.config, "lowSpec", False)) else 15.0

            if self.acp_client is None:
                self.acp_client = NevadaAcpClient(
                    agy_path=agy_path,
                    model=model,
                    fallback_model=fallback_model,
                    extra_env=extra_env,
                    on_status=lambda s: self._emit("nevada.status", {"text": s}),
                )
            if self.delegator is None:
                self.delegator = AntigravityDelegator(
                    agy_path=agy_path,
                    model=chat_model,
                    fallback_model=fallback_model,
                    conversation_id=_cfg_get(self.config, "activeConversationId", None),
                    extra_env=extra_env,
                )
            if self.commentator is None:
                self.commentator = ScreenCommentator(
                    agy_path=agy_path,
                    model=model,
                    fallback_model=fallback_model,
                    interval_s=comm_interval,
                    speak_fn=self._speak_text,
                    is_silent_fn=lambda: self._silent,
                    is_tts_busy_fn=self._is_tts_busy,
                    is_agydive_busy_fn=self._is_agydive_busy,
                    event_bus=self.event_bus,
                    extra_env=extra_env,
                    lang=self._lang,
                    assistant_name=self._assistant_name,
                )
            if hasattr(self.commentator, "start"):
                self.commentator.start()

            self.timers.start()
            acp_ref = self.acp_client
            bridge_ref = self.bridge
            abort_ev = self._abort_event
            if self._owns_acp and hasattr(acp_ref, "start"):
                # Warm ACP asynchronously so startup doesn't block UI/tray/bridge.
                def _warm() -> None:
                    if abort_ev.is_set():
                        return
                    try:
                        acp_ref.start()
                        if not abort_ev.is_set():
                            self._emit("nevada.ready", {"model": model, "bridge_port": bridge_ref.port if bridge_ref else 0})
                    except FileNotFoundError as exc:
                        log.warning("Nevada ACP unavailable (agy.exe not found): %s", exc)
                    except Exception as exc:
                        log.warning("Nevada ACP background warm-up deferred: %s", exc)

                threading.Thread(target=_warm, name="nevada-acp-warmup", daemon=True).start()

            log.info(
                "NevadaController started (silent=%s gaming=%s desktop=%s)",
                self._silent,
                self._gaming_mode,
                real_desktop_path(),
            )

    def stop(self) -> None:
        """Stop timers, commentator, cancel active work, close ACP, and stop bridge."""
        with self._lifecycle_lock:
            self._abort_event.set()
            if self._owns_commentator and self.commentator is not None and hasattr(self.commentator, "stop"):
                try:
                    self.commentator.stop()
                except Exception:
                    pass
            self.timers.stop()
            if self.delegator is not None and hasattr(self.delegator, "cancel"):
                try:
                    self.delegator.cancel()
                except Exception:
                    pass
            if self.acp_client is not None and hasattr(self.acp_client, "cancel"):
                try:
                    self.acp_client.cancel()
                except Exception:
                    pass
            # Briefly wait for any in-flight command turn to unwind before closing owned resources.
            acquired = self._cmd_lock.acquire(timeout=2.0)
            try:
                if self._owns_acp and self.acp_client is not None and hasattr(self.acp_client, "close"):
                    try:
                        self.acp_client.close()
                    except Exception:
                        pass
                if self._owns_bridge and self.bridge is not None:
                    try:
                        self.bridge.stop()
                    except Exception:
                        pass
                with self._lock:
                    self._started = False
            finally:
                if acquired:
                    self._cmd_lock.release()

    # ── Mode & state ──────────────────────────────────────────────────────────

    def set_models(self, primary: str, fallback: str, chat: str) -> None:
        # ACP selects the requested model on its next turn.
        if self.acp_client is not None:
            self.acp_client.model = primary
            self.acp_client.fallback_model = fallback
        if self.delegator is not None:
            self.delegator.model = chat
            self.delegator.fallback_model = fallback
        if getattr(self, "commentator", None) is not None:
            self.commentator.model = primary
            self.commentator.fallback_model = fallback

    def set_silent(self, enabled: bool) -> None:
        val = bool(enabled)
        with self._lock:
            self._silent = val
        if self.voice is not None and hasattr(self.voice, "set_silent"):
            try:
                self.voice.set_silent(val)
            except Exception:
                pass
        self._update_identity(silent=val)
        self._emit("nevada.silent", {"silent": val})

    def set_gaming_mode(self, enabled: bool) -> None:
        val = bool(enabled)
        with self._lock:
            self._gaming_mode = val
        if self.voice is not None and hasattr(self.voice, "set_gaming_mode"):
            try:
                self.voice.set_gaming_mode(val)
            except Exception:
                pass
        self._emit("nevada.gaming", {"gaming_mode": val})

    def set_assistant_name(self, name: str | None) -> str:
        """Hot-update assistant name and reset ACP session so the LLM drops the old name."""
        cleaned = " ".join(str(name or "").strip().split())[:32] or "Nevada"
        changed = cleaned != self._assistant_name
        self._assistant_name = cleaned
        if getattr(self, "commentator", None) is not None:
            setattr(self.commentator, "assistant_name", cleaned)
        if self.acp_client is not None:
            if changed and hasattr(self.acp_client, "request_session_reset"):
                self.acp_client.request_session_reset()
            elif hasattr(self.acp_client, "needs_system_prompt"):
                self.acp_client.needs_system_prompt = True
        self._emit("nevada.assistant_name", {"assistant_name": cleaned})
        return cleaned

    def set_language(self, lang: str | None) -> str:
        norm = "en" if str(lang or "ru").strip().lower().startswith("en") else "ru"
        changed = norm != self._lang
        self._lang = norm
        if getattr(self, "commentator", None) is not None:
            setattr(self.commentator, "lang", norm)
        if self.acp_client is not None and changed:
            if hasattr(self.acp_client, "request_session_reset"):
                self.acp_client.request_session_reset()
            elif hasattr(self.acp_client, "needs_system_prompt"):
                self.acp_client.needs_system_prompt = True
        self._emit("nevada.language", {"lang": norm})
        return norm

    def set_jarvis_mode(self, enabled: bool) -> None:
        with self._lock:
            self._jarvis_mode = bool(enabled)
        if self.acp_client is not None and hasattr(self.acp_client, "needs_system_prompt"):
            self.acp_client.needs_system_prompt = True
        self._emit("nevada.jarvis", {"jarvis_mode": bool(enabled)})

    def set_commentator(self, enabled: bool, interval_s: float = 15.0) -> dict[str, Any]:
        """Enable/disable Feature #19 15s screen commentator."""
        if self.commentator is None:
            model = str(_cfg_get(self.config, "voiceModel", "gemini-helium-low"))
            disable_xhigh = bool(_cfg_get(self.config, "disableXhigh", False) or _cfg_get(self.config, "disable_xhigh", False))
            if disable_xhigh:
                fallback_model = ""
            else:
                fallback_model = str(
                    _cfg_get(self.config, "fallbackModel", "")
                    or _cfg_get(self.config, "escalationModel", "")
                    or "gemini-helium-xhigh"
                )
            self.commentator = ScreenCommentator(
                agy_path=_cfg_get(self.config, "agyPath", None),
                model=model,
                fallback_model=fallback_model,
                interval_s=interval_s,
                speak_fn=self._speak_text,
                is_silent_fn=lambda: self._silent,
                is_tts_busy_fn=self._is_tts_busy,
                is_agydive_busy_fn=self._is_agydive_busy,
                event_bus=self.event_bus,
                extra_env=self.bridge.env_for_subprocess() if self.bridge is not None else None,
                lang=self._lang,
                assistant_name=self._assistant_name,
            )
        st = self.commentator.set_enabled(bool(enabled), interval_s=interval_s)
        return st

    def _is_tts_busy(self) -> bool:
        if self.voice is None:
            return False
        tts = getattr(self.voice, "tts", None)
        return bool(
            getattr(self.voice, "is_tts_busy", False)
            or getattr(self.voice, "is_speaking", False)
            or getattr(tts, "is_busy", False)
            or getattr(tts, "is_speaking", False)
        )

    def _is_agydive_busy(self) -> bool:
        if self.agydive is None:
            return False
        for attr in ("is_busy", "is_session_active", "is_watching"):
            fn = getattr(self.agydive, attr, None)
            if callable(fn):
                try:
                    if fn():
                        return True
                except Exception:
                    pass
        st_fn = getattr(self.agydive, "status", None)
        if callable(st_fn):
            try:
                st = st_fn()
                if isinstance(st, dict) and (st.get("busy") or st.get("watching") or st.get("session_active")):
                    return True
            except Exception:
                pass
        return False

    def _get_vocab(self) -> Any:
        if self._vocab is not None:
            return self._vocab
        try:
            from voice.personal_vocab import get_personal_vocab  # type: ignore[import-not-found]

            return get_personal_vocab()
        except Exception as exc:
            log.warning("Personal vocab unavailable: %s", exc)
            return None

    def status(self) -> dict[str, Any]:
        with self._lock:
            silent = self._silent
            gaming = self._gaming_mode
            jarvis = self._jarvis_mode
            started = self._started
            pending = bool(self._pending_ps and time.time() < self._pending_expires_at)
        comm_status = (
            self.commentator.status()
            if self.commentator is not None and hasattr(self.commentator, "status")
            else {"enabled": False, "interval_s": 15.0, "model": "gemini-helium-low"}
        )
        return {
            "started": started,
            "silent": silent,
            "gaming_mode": gaming,
            "jarvis_mode": jarvis,
            "desktop_path": str(real_desktop_path()),
            "pending_confirm": pending,
            "timers": self.timers.list_timers(),
            "bridge": self.bridge.stats() if self.bridge is not None else {"running": False},
            "acp_alive": bool(getattr(self.acp_client, "is_alive", False)),
            "acp_model": getattr(self.acp_client, "current_model", None) or getattr(self.acp_client, "model", None),
            "acp_escalation_model": getattr(self.acp_client, "fallback_model", None),
            "commentator": comm_status,
            "history_count": self.history.count(),
        }

    # ── Timers & history ──────────────────────────────────────────────────────

    def list_timers(self) -> list[dict[str, Any]]:
        return self.timers.list_timers()

    def add_timer(
        self,
        seconds: float,
        label: str = "Таймер",
        call_on_done: bool = False,
        *,
        from_voice: bool = False,
    ) -> dict[str, Any]:
        entry = self.timers.add_timer(seconds, label=label, call_on_done=call_on_done)
        ev_timer = dict(entry)
        if from_voice:
            ev_timer["label"] = "Голосовой таймер"
            ev_timer["from_voice"] = True
        self._emit("nevada.timer", {"event": "created", "timer": ev_timer})
        return entry

    def cancel_timer(self, timer_id: str | None = None) -> bool:
        ok = self.timers.cancel_timer(timer_id)
        if ok:
            self._emit("nevada.timer", {"event": "cancelled", "timer_id": timer_id})
        return ok

    def recent_history(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.history.recent(limit=limit)

    # ── Main command entry point ──────────────────────────────────────────────

    def handle_command(
        self,
        text: str,
        source: str = "voice",
        silent: bool | None = None,
        force_target: str | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        wait_dive: bool = True,
    ) -> dict[str, Any]:
        """Process one voice/text/phone command and return the unified result dict."""
        t0 = time.perf_counter()
        raw_text = (text or "").strip()

        with self._lock:
            effective_silent = self._silent if silent is None else bool(silent)
            if force_target and str(force_target).lower() == "nevada_silent":
                effective_silent = True
            has_pending = bool(self._pending_ps and time.time() < self._pending_expires_at)

        result: dict[str, Any] = {
            "ok": True,
            "reply": "",
            "actor": "nevada",
            "parent": None,
            "silent": effective_silent,
            "action_type": "none",
            "delegated_to": None,
            "screenshot_b64": None,
            "steps": [],
            "duration_ms": 0.0,
        }

        if not raw_text:
            result["ok"] = False
            result["reply"] = ""
            return result

        prev_snapshot = self._snapshot_identity()
        is_voice = str(source or "").strip().lower() == "voice"
        display_task = "Голосовая команда" if is_voice else raw_text[:80]
        log.info("Nevada command (src=%s silent=%s force=%s): %r", source, effective_silent, force_target, raw_text)
        self._update_identity(actor="nevada", parent=None, silent=effective_silent, source=source, state="thinking", task=display_task)
        self._emit(
            "nevada.command",
            {
                "text": display_task if is_voice else raw_text,
                "from_voice": is_voice,
                "source": source,
                "silent": effective_silent,
                "force_target": force_target,
            },
        )

        try:
            acquired = self._cmd_lock.acquire(timeout=1.5)
            if not acquired:
                with self._lock:
                    has_pending = bool(self._pending_ps and time.time() < self._pending_expires_at)
                decision_fast = route_intent(raw_text, force_target=force_target, has_pending_confirm=has_pending)
                if decision_fast.kind == "stop":
                    self._cancel_everything()
                    result["action_type"] = "stop"
                    result["reply"] = "Остановлено."
                    if effective_silent:
                        self._show_silent_bubble(result["reply"], actor="nevada")
                    else:
                        self._speak_text(result["reply"])
                        self._play_chime("done")
                    return result
                result["ok"] = False
                result["action_type"] = "busy"
                result["reply"] = "Я ещё выполняю прошлую команду. Скажи «стоп», если нужно прервать."
                log.warning("Nevada busy: dropped command %r while previous turn holds lock", raw_text)
                if effective_silent:
                    self._show_silent_bubble(result["reply"], actor="nevada")
                else:
                    self._speak_text(result["reply"])
                return result
            lock_state = [True]

            def _release_cmd_lock() -> None:
                if lock_state[0]:
                    lock_state[0] = False
                    self._cmd_lock.release()

            try:
                # Re-read confirmation state after acquiring _cmd_lock to avoid stale routing.
                with self._lock:
                    has_pending = bool(self._pending_ps and time.time() < self._pending_expires_at)
                decision = route_intent(raw_text, force_target=force_target, has_pending_confirm=has_pending)
                result["action_type"] = decision.kind
                if decision.kind != "stop":
                    self._abort_event.clear()
                log.info("Nevada route: kind=%s target=%s payload=%r", decision.kind, decision.target, decision.payload[:80])

                if decision.kind == "stop":
                    self._cancel_everything()
                    result["reply"] = "Остановлено."
                elif decision.kind == "confirm_yes":
                    result = self._run_pending_confirm(result, effective_silent, source)
                elif decision.kind == "confirm_no":
                    self._clear_pending_confirm()
                    result["reply"] = "Отменено."
                elif decision.kind == "mode":
                    result["reply"] = self._apply_mode_command(decision.payload, source=source)
                    if decision.payload == "silent_on":
                        effective_silent = True
                        result["silent"] = True
                        if prev_snapshot is not None:
                            prev_snapshot["silent"] = True
                    elif decision.payload == "silent_off":
                        effective_silent = False
                        result["silent"] = False
                        if prev_snapshot is not None:
                            prev_snapshot["silent"] = False
                    elif decision.payload in ("agydive_on", "agydive_guide_on"):
                        if result["reply"] == "":
                            result["delegated_to"] = "agydive"
                            result["actor"] = "agydive"
                            result["parent"] = "nevada"
                            prev_snapshot = {
                                "actor": "agydive",
                                "parent": "nevada",
                                "silent": effective_silent,
                                "source": source,
                                "state": "idle",
                                "task": "Готов к задаче на экране",
                            }
                        else:
                            result["ok"] = False
                    elif decision.payload == "agydive_off":
                        prev_snapshot = {
                            "actor": "nevada",
                            "parent": None,
                            "silent": effective_silent,
                            "source": source,
                            "state": "idle",
                            "task": "",
                        }
                elif decision.kind == "status":
                    result["reply"] = self._format_status_reply()
                elif decision.kind == "commentator":
                    if decision.payload == "on":
                        iv = float(decision.meta.get("interval_s", 15.0))
                        st = self.set_commentator(True, interval_s=iv)
                        sec = int(round(st.get("interval_s", iv)))
                        result["reply"] = f"Режим комментатора включён (каждые {sec} секунд)."
                    else:
                        self.set_commentator(False)
                        result["reply"] = "Комментатор выключен."
                elif decision.kind == "vocab_add":
                    vocab = self._get_vocab()
                    if vocab is None:
                        result["ok"] = False
                        result["reply"] = "Личный словарь сейчас недоступен."
                    else:
                        vres = vocab.add_word(decision.payload)
                        vok = bool(vres.get("ok", True)) if isinstance(vres, dict) else bool(vres if vres is not None else True)
                        result["ok"] = vok
                        if vok:
                            result["reply"] = "Слово добавлено." if is_voice else f"Добавлено в словарь: «{decision.payload}»."
                        else:
                            result["reply"] = "Не удалось добавить слово."
                elif decision.kind == "vocab_remove":
                    vocab = self._get_vocab()
                    if vocab is None:
                        result["ok"] = False
                        result["reply"] = "Личный словарь сейчас недоступен."
                    else:
                        vres = vocab.remove_word(decision.payload)
                        if isinstance(vres, dict):
                            removed = bool(vres.get("changed", False))
                        else:
                            removed = bool(vres)
                        if is_voice:
                            result["reply"] = "Слово удалено из словаря." if removed else "Такого слова в словаре нет."
                        else:
                            result["reply"] = (
                                f"Удалено «{decision.payload}» из словаря."
                                if removed
                                else f"Слова «{decision.payload}» нет в словаре."
                            )
                elif decision.kind == "vocab_correct":
                    vocab = self._get_vocab()
                    if vocab is None:
                        result["ok"] = False
                        result["reply"] = "Личный словарь сейчас недоступен."
                    else:
                        wrong = str(decision.meta.get("wrong") or "")
                        right = str(decision.meta.get("right") or "")
                        vres = vocab.learn_correction(wrong, right)
                        vok = bool(vres.get("ok", True)) if isinstance(vres, dict) else bool(vres if vres is not None else True)
                        result["ok"] = vok
                        if vok:
                            result["reply"] = "Исправление сохранено." if is_voice else f"Сохранено: «{wrong}» → «{right}»."
                        else:
                            result["reply"] = "Не удалось запомнить исправление."
                elif decision.kind == "vocab_list":
                    vocab = self._get_vocab()
                    if vocab is None:
                        result["ok"] = False
                        result["reply"] = "Личный словарь сейчас недоступен."
                    else:
                        data = vocab.list_vocab()
                        nw = len(data.get("hotwords") or [])
                        nc = len(data.get("corrections") or {})
                        na = len(data.get("wake_aliases") or [])
                        result["reply"] = f"В словаре слов: {nw}, исправлений: {nc}, псевдонимов: {na}."
                elif decision.kind == "phone_call":
                    result = self._trigger_phone_call(decision.payload, result)
                elif decision.kind == "window_control":
                    wact = str(decision.meta.get("action") or "restore")
                    wtgt = str(decision.payload or "").strip()
                    result = self._handle_window_control(wact, wtgt, result)
                elif decision.kind == "screenshot":
                    result = self._take_screenshot(result)
                elif decision.kind == "timer":
                    entry = self.add_timer(
                        seconds=decision.meta["seconds"],
                        label=decision.meta["label"],
                        call_on_done=decision.meta.get("call_on_done", False),
                        from_voice=is_voice,
                    )
                    dur_label = format_duration_ru(decision.meta["seconds"])
                    suffix = " и позвоню" if entry["call_on_done"] else ""
                    if is_voice:
                        result["reply"] = f"Таймер на {dur_label}{suffix} запущен."
                    else:
                        result["reply"] = f"Таймер «{entry['label']}» на {dur_label}{suffix} запущен."
                elif decision.kind == "timer_list":
                    items = self.list_timers()
                    if not items:
                        result["reply"] = "Активных таймеров нет."
                    else:
                        parts = [f"«{t['label']}» ({format_duration_ru(t['remaining_s'])})" for t in items[:3]]
                        result["reply"] = "Таймеры: " + ", ".join(parts) + "."
                elif decision.kind == "timer_cancel":
                    query = (decision.payload or "").strip()
                    ok = self.cancel_timer(query or None)
                    if ok:
                        result["reply"] = "Таймер отменён." if (is_voice or not query) else f"Таймер «{query}» отменён."
                    else:
                        if query:
                            result["reply"] = "Такой таймер не найден." if is_voice else f"Таймер «{query}» не найден."
                        else:
                            result["reply"] = "Активных таймеров нет."
                elif decision.kind == "clipboard_read":
                    clip = get_clipboard().strip()
                    result["reply"] = f"В буфере: {clip[:220]}" if clip else "Буфер обмена пуст."
                elif decision.kind == "clipboard_translate":
                    clip = get_clipboard().strip()
                    if not clip:
                        result["reply"] = "Буфер обмена пуст."
                    else:
                        prompt = f"Переведи этот текст на {decision.payload} и ответь только SAY: <перевод>:\n{clip[:1500]}"
                        result = self._run_llm(
                            prompt,
                            result,
                            effective_silent,
                            source,
                            on_progress=on_progress,
                            max_speech_words=250,
                            release_cmd_lock=_release_cmd_lock,
                        )
                        result["action_type"] = "clipboard_translate"
                elif decision.kind == "easter_egg":
                    if decision.payload == "briefing":
                        result["reply"] = build_briefing(
                            silent=effective_silent,
                            gaming_mode=self._gaming_mode,
                            phone_online=None,
                            timer_count=len(self.list_timers()),
                            jarvis=self._jarvis_mode,
                        )
                    else:
                        result["reply"] = easter_egg_reply(
                            decision.payload,
                            jarvis=self._jarvis_mode,
                            assistant_name=self._assistant_name,
                        )
                elif decision.kind in ("dive", "dive_guide"):
                    mode = "guide" if decision.kind == "dive_guide" else "auto"
                    result = self._delegate_agydive(
                        goal=decision.payload,
                        mode=mode,
                        effective_silent=effective_silent,
                        source=source,
                        on_progress=on_progress,
                        wait_dive=wait_dive,
                        result=result,
                    )
                    if result.get("ok") and source in ("voice", "hud") and hasattr(self.agydive, "enter_session"):
                        prev_snapshot = {
                            "actor": "agydive",
                            "parent": "nevada",
                            "silent": effective_silent,
                            "source": source,
                            "state": "acting",
                            "task": "Выполняю голосовую команду…" if is_voice else decision.payload[:80],
                        }
                elif decision.kind == "antigravity":
                    result = self._delegate_antigravity(
                        task_text=decision.payload,
                        effective_silent=effective_silent,
                        source=source,
                        on_progress=on_progress,
                        result=result,
                        release_cmd_lock=_release_cmd_lock,
                    )
                else:
                    # Try AgyDive's <35 ms local fast path first (if agydive engine is available)
                    fp = try_agydive_fast_path(raw_text, engine=getattr(self.agydive, "engine", None))
                    if fp.get("handled"):
                        result["action_type"] = "fast_path"
                        if fp.get("blocked_reason"):
                            result["ok"] = False
                        result["reply"] = fp.get("blocked_reason") or fp.get("say") or "Готово."
                    elif decision.kind == "fast_path" and decision.meta.get("fallback_exe"):
                        exe = decision.meta["fallback_exe"]
                        label = decision.meta["label"]
                        ps_res = self._exec_ps(f'Start-Process "{exe}"')
                        result["action_type"] = "fast_path"
                        result["ok"] = ps_res.returncode == 0
                        result["reply"] = f"Открываю {label}." if result["ok"] else f"Не удалось открыть {label}."
                    else:
                        result = self._run_llm(
                            raw_text,
                            result,
                            effective_silent,
                            source,
                            on_progress=on_progress,
                            wait_dive=wait_dive,
                            release_cmd_lock=_release_cmd_lock,
                        )
            finally:
                _release_cmd_lock()

        # Output delivery: strictly ZERO speaker/chime output when silent=True!
        # Simple successful actions play ONLY the "done" chime (reversed wake) without TTS chatter;
        # TTS speaks strictly when an actual answer/info/confirmation/error is needed.
            reply_text = str(result.get("reply") or "").strip()
            entered_full_dive = bool(
                result.get("delegated_to") == "agydive"
                and result.get("action_type") in ("mode", "dive", "dive_guide")
            )
            _quiet_action_types = {
                "fast_path",
                "window_control",
                "powershell",
                "powershell_confirmed",
                "stop",
                "confirm_no",
                "confirm_yes",
                "timer",
                "timer_cancel",
                "vocab_add",
                "vocab_remove",
                "vocab_correct",
                "mode",
                "commentator",
                "screenshot",
                "phone_call",
            }
            act_type = str(result.get("action_type") or "")
            should_speak = bool(
                reply_text
                and result.get("delegated_to") is None
                and (
                    not result.get("ok")
                    or (self._pending_ps is not None and time.time() < self._pending_expires_at)
                    or act_type not in _quiet_action_types
                )
            )
            did_speak = False
            if reply_text and effective_silent:
                self._show_silent_bubble(reply_text, actor=result.get("delegated_to") or "nevada")
            elif should_speak:
                speak_payload = _clean_for_speech(reply_text, max_words=32) if act_type == "clipboard_translate" else reply_text
                did_speak = self._speak_text(speak_payload)
            if not effective_silent and not entered_full_dive:
                # Play "done" (reversed wake) for simple successful actions; never beep over queued TTS!
                if not result.get("ok"):
                    self._play_chime("error")
                elif not did_speak:
                    self._play_chime("done")
        except Exception as exc:
            log.exception("NevadaController error handling command")
            result["ok"] = False
            result["reply"] = f"Ошибка: {exc}"
            self._emit("nevada.error", {"error": str(exc), "text": "Голосовая команда" if is_voice else raw_text, "from_voice": is_voice})
            if effective_silent:
                self._show_silent_bubble(result["reply"], actor="nevada")
            else:
                self._play_chime("error")
        finally:
            result["duration_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
            self.history.record(
                text=raw_text,
                reply=result.get("reply", ""),
                actor=result.get("actor", "nevada"),
                parent=result.get("parent"),
                silent=effective_silent,
                source=source,
                action_type=result.get("action_type", "llm"),
                delegated_to=result.get("delegated_to"),
                ok=bool(result.get("ok", False)),
                duration_ms=result["duration_ms"],
            )
            log.info(
                "Nevada done (%.0f ms, ok=%s, type=%s, delegated=%s): %r",
                result["duration_ms"],
                result.get("ok"),
                result.get("action_type"),
                result.get("delegated_to"),
                str(result.get("reply") or "")[:120],
            )
            self._emit("nevada.reply", dict(result))
            in_dive = False
            if self.agydive is not None and hasattr(self.agydive, "is_session_active"):
                try:
                    in_dive = bool(self.agydive.is_session_active())
                except Exception:
                    pass
            if not in_dive:
                self._restore_identity(prev_snapshot, fallback_silent=self._silent)

        return result

    # ── Execution helpers ─────────────────────────────────────────────────────

    def _run_llm(
        self,
        prompt_text: str,
        result: dict[str, Any],
        effective_silent: bool,
        source: str,
        *,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        wait_dive: bool = True,
        max_speech_words: int = 32,
        release_cmd_lock: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        if self.acp_client is None:
            result["ok"] = False
            result["reply"] = f"Модель {self._assistant_name} не инициализирована."
            return result

        sys_prompt = build_system_prompt(jarvis=self._jarvis_mode, assistant_name=self._assistant_name, lang=self._lang)
        cur_prompt = f"Запрос пользователя: {prompt_text}"
        escalated_ps = False
        primary_model = getattr(self.acp_client, "model", None)
        esc_model = getattr(self.acp_client, "fallback_model", None)
        use_model_override: str | None = None

        # Allow up to 3 turns for QUERY_PS probe or one escalation to helium-xhigh on failed PS command.
        for hop in range(3):
            ask_kwargs: dict[str, Any] = {
                "system_prompt": sys_prompt,
                "abort_event": self._abort_event,
            }
            if use_model_override is not None:
                ask_kwargs["model"] = use_model_override
            turn = self.acp_client.ask(cur_prompt, **ask_kwargs)
            use_model_override = None
            if not turn.ok:
                result["ok"] = False
                result["reply"] = "Остановлено." if turn.cancelled else (turn.error or "Не удалось получить ответ модели.")
                return result

            directive, arg = parse_llm_directive(turn.text)
            if directive == "SILENT":
                result["ok"] = True
                result["reply"] = ""
                result["action_type"] = "silent"
                return result
            if directive == "SAY":
                result["ok"] = True
                result["reply"] = _clean_for_speech(arg, max_words=max_speech_words)
                result["action_type"] = "say"
                return result
            if directive == "RUN_PS":
                ps_cmd, inline_say = split_ps_and_say(arg)
                safety = check_command_safety(ps_cmd)
                if not safety.allowed:
                    if safety.needs_confirm:
                        self._set_pending_confirm(ps_cmd, safety.reason)
                    result["ok"] = False
                    result["action_type"] = "confirm_required"
                    result["reply"] = safety.reason
                    return result
                ps_res = self._exec_ps(ps_cmd)
                result["action_type"] = "powershell"
                result["ok"] = ps_res.returncode == 0
                if not result["ok"]:
                    err = (ps_res.stderr or ps_res.stdout).strip()[:160]
                    if (
                        not escalated_ps
                        and esc_model
                        and esc_model != primary_model
                        and not self._abort_event.is_set()
                    ):
                        escalated_ps = True
                        use_model_override = esc_model
                        log.info("Nevada RUN_PS failed on %s; escalating once to %s", primary_model, esc_model)
                        cur_prompt = (
                            f"Предыдущая команда PowerShell завершилась с ошибкой (код {ps_res.returncode}):\n"
                            f"{ps_cmd}\nОшибка: {err}\n\n"
                            f"Исправь и выполни запрос «{prompt_text}» строго одной директивой (RUN_PS:/DIVE:/SAY:)."
                        )
                        continue
                    result["reply"] = f"Команда завершилась с ошибкой: {err}" if err else "Команда завершилась с ошибкой."
                else:
                    result["reply"] = _clean_for_speech(inline_say) if inline_say else ""
                return result
            if directive == "QUERY_PS":
                if hop > 0 and not escalated_ps:
                    result["ok"] = False
                    result["reply"] = "Не удалось получить данные для ответа."
                    return result
                if hop > 1:
                    result["ok"] = False
                    result["reply"] = "Не удалось получить данные для ответа."
                    return result
                safety = check_command_safety(arg)
                if not safety.allowed:
                    if safety.needs_confirm:
                        self._set_pending_confirm(arg, safety.reason)
                    result["ok"] = False
                    result["action_type"] = "confirm_required"
                    result["reply"] = safety.reason
                    return result
                ps_res = self._exec_ps(arg)
                snippet = ps_res.combined.strip()[:2000]
                cur_prompt = (
                    f"Результат QUERY_PS (код {ps_res.returncode}):\n{snippet}\n\n"
                    f"Теперь ответь на запрос «{prompt_text}» строго в формате SAY: <кратко до 30 слов>."
                )
                continue
            if directive in ("DIVE", "DIVE_GUIDE"):
                mode = "guide" if directive == "DIVE_GUIDE" else "auto"
                return self._delegate_agydive(
                    goal=arg or prompt_text,
                    mode=mode,
                    effective_silent=effective_silent,
                    source=source,
                    on_progress=on_progress,
                    wait_dive=wait_dive,
                    result=result,
                )
            if directive == "ANTIGRAVITY":
                return self._delegate_antigravity(
                    task_text=arg or prompt_text,
                    effective_silent=effective_silent,
                    source=source,
                    on_progress=on_progress,
                    result=result,
                    release_cmd_lock=release_cmd_lock,
                )
            if directive == "CALL_PHONE":
                return self._trigger_phone_call(arg or f"Запрос от {self._assistant_name}.", result)

            result["reply"] = _clean_for_speech(arg or turn.text)
            return result

        result["reply"] = "Не удалось завершить запрос."
        result["ok"] = False
        return result

    def _delegate_agydive(
        self,
        *,
        goal: str,
        mode: str,
        effective_silent: bool,
        source: str,
        on_progress: Callable[[dict[str, Any]], None] | None,
        wait_dive: bool,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        result["action_type"] = "dive_guide" if mode == "guide" else "dive"
        result["delegated_to"] = "agydive"

        if self.agydive is None or (
            not hasattr(self.agydive, "run_task") and not hasattr(self.agydive, "enter_session")
        ):
            result["ok"] = False
            result["reply"] = "AgyDive сейчас недоступен."
            return result

        is_voice = str(source or "").strip().lower() == "voice"
        display_goal = "Выполняю голосовую команду…" if is_voice else goal[:80]
        self._emit(
            "nevada.delegate",
            {
                "from": "nevada",
                "to": "agydive",
                "goal": display_goal if is_voice else goal,
                "from_voice": is_voice,
                "mode": mode,
                "silent": effective_silent,
                "source": source,
            },
        )
        self._update_identity(
            actor="agydive",
            parent="nevada",
            silent=effective_silent,
            source=source,
            state="acting",
            task=display_goal,
        )

        def _forward_event(topic: Any, payload: Any = None) -> None:
            if on_progress is None:
                return
            try:
                if payload is None and isinstance(topic, dict):
                    evt = dict(topic)
                elif isinstance(payload, dict):
                    evt = dict(payload)
                    evt.setdefault("type", str(topic))
                else:
                    evt = {"type": str(topic), "payload": payload}
                on_progress(evt)
            except Exception:
                pass

        # When launched from voice/HUD with an active session API, enter FULL standalone AgyDive mode!
        if source in ("voice", "hud") and wait_dive and hasattr(self.agydive, "enter_session"):
            res = self.agydive.enter_session(
                mode=mode,
                initial_goal=goal,
                silent=effective_silent,
                source=source,
                parent="nevada",
            )
            ok = bool(res.get("ok", True)) if isinstance(res, dict) else bool(res if res is not None else True)
            result["ok"] = ok
            if ok:
                result["reply"] = ""  # AgyDive handles its own live bubble/status immediately!
            else:
                err = str(res.get("error") or "") if isinstance(res, dict) else ""
                result["reply"] = err or "Не удалось запустить AgyDive."
            return result

        dive_res = self.agydive.run_task(
            goal,
            mode=mode,
            silent=effective_silent,
            source=source,
            parent="nevada",
            on_event=_forward_event,
            wait=wait_dive,
        )
        if isinstance(dive_res, dict):
            result["ok"] = bool(dive_res.get("ok", False))
            result["reply"] = str(dive_res.get("summary") or dive_res.get("reply") or ("Готово." if result["ok"] else "Не получилось."))
            result["steps"] = list(dive_res.get("steps") or [])
            result["screenshot_b64"] = dive_res.get("screenshot_b64")
        else:
            result["ok"] = bool(dive_res)
            result["reply"] = "AgyDive завершил задачу." if result["ok"] else "AgyDive не справился."
        return result

    def _delegate_antigravity(
        self,
        *,
        task_text: str,
        effective_silent: bool,
        source: str,
        on_progress: Callable[[dict[str, Any]], None] | None,
        result: dict[str, Any],
        release_cmd_lock: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        result["action_type"] = "antigravity"
        result["delegated_to"] = "antigravity"

        if self.delegator is None:
            result["ok"] = False
            result["reply"] = "Делегирование в Antigravity недоступно."
            return result

        if not self._delegation_lock.acquire(blocking=False):
            result["ok"] = False
            result["action_type"] = "busy"
            result["reply"] = "Antigravity уже выполняет прошлую задачу."
            return result

        try:
            is_voice = str(source or "").strip().lower() == "voice"
            display_task = "Выполняю голосовую команду…" if is_voice else task_text[:80]
            self._emit(
                "nevada.delegate",
                {
                    "from": "nevada",
                    "to": "antigravity",
                    "task": display_task if is_voice else task_text,
                    "from_voice": is_voice,
                    "silent": effective_silent,
                    "source": source,
                },
            )
            self._update_identity(
                actor="antigravity",
                parent="nevada",
                silent=effective_silent,
                source=source,
                state="thinking",
                task=display_task,
            )

            def _prog(chunk: str) -> None:
                if on_progress is not None:
                    try:
                        on_progress({"type": "antigravity_chunk", "text": chunk})
                    except Exception:
                        pass

            # Release _cmd_lock before a potentially 120s delegation so stop/status/quick commands remain responsive.
            if release_cmd_lock is not None:
                release_cmd_lock()
            d_res = self.delegator.run(task_text, on_progress=_prog, abort_event=self._abort_event)
            result["ok"] = bool(d_res.ok)
            result["reply"] = _clean_for_speech(d_res.response) if d_res.response else (d_res.error or "Задача передана в Antigravity.")
            return result
        finally:
            self._delegation_lock.release()

    def _trigger_phone_call(self, message: str, result: dict[str, Any]) -> dict[str, Any]:
        result["action_type"] = "phone_call"
        if self.phone_callback is None:
            result["ok"] = False
            result["reply"] = "Связь с телефоном не подключена."
            return result
        try:
            self.phone_callback(message, actor="nevada")
            result["ok"] = True
            result["reply"] = "Звоню на телефон."
        except TypeError:
            self.phone_callback(message)
            result["ok"] = True
            result["reply"] = "Звоню на телефон."
        except Exception as exc:
            result["ok"] = False
            result["reply"] = f"Не удалось позвонить: {exc}"
        return result

    def _handle_window_control(self, action: str, target: str, result: dict[str, Any]) -> dict[str, Any]:
        """Instant Win32 window restore/maximize/focus/minimize/close with tray/launch fallback."""
        result["action_type"] = "window_control"
        win_mod = getattr(getattr(self.agydive, "engine", None), "windows", None)
        win_action_fn = getattr(win_mod, "window_action", None)
        open_verified_fn = getattr(win_mod, "open_path_verified", None)
        if win_action_fn is None or open_verified_fn is None:
            try:
                from agydive import engine as _eng_mod
                if win_action_fn is None:
                    win_action_fn = getattr(_eng_mod, "window_action", None)
                if open_verified_fn is None:
                    open_verified_fn = getattr(_eng_mod, "open_path_verified", None)
            except Exception as exc:
                log.debug("agydive.engine window helpers unavailable: %s", exc)

        if callable(win_action_fn):
            try:
                res = win_action_fn(action, target)
                if isinstance(res, dict) and res.get("ok"):
                    result["ok"] = True
                    result["reply"] = f"Окно «{target}»: {action}."
                    return result
            except Exception as exc:
                log.warning("window_action(%s, %r) failed: %s", action, target, exc)

        # If hidden to tray or not yet open during restore/maximize, only launch known apps!
        if action in ("restore", "maximize", "focus") and callable(open_verified_fn) and _is_known_launch_target(target):
            try:
                open_res = open_verified_fn(target)
                if isinstance(open_res, dict) and open_res.get("ok"):
                    if action == "maximize" and callable(win_action_fn):
                        abort_ev = self._abort_event

                        def _delayed_maximize() -> None:
                            if abort_ev.wait(timeout=0.55):
                                return
                            try:
                                win_action_fn("maximize", target)
                            except Exception:
                                pass

                        threading.Thread(target=_delayed_maximize, name="nevada-win-max", daemon=True).start()
                    result["ok"] = True
                    result["reply"] = f"Открываю «{target}»."
                    return result
            except Exception as exc:
                log.warning("open_path_verified(%r) fallback failed: %s", target, exc)

        result["ok"] = False
        result["reply"] = f"Окно «{target}» не найдено."
        return result

    def _take_screenshot(self, result: dict[str, Any]) -> dict[str, Any]:
        result["action_type"] = "screenshot"
        if self.agydive is not None and hasattr(self.agydive, "get_last_screenshot_jpeg"):
            try:
                jpg = self.agydive.get_last_screenshot_jpeg()
                if jpg:
                    result["screenshot_b64"] = base64.b64encode(jpg).decode("ascii")
                    result["reply"] = "Скриншот готов."
                    return result
            except Exception:
                pass
        eng = getattr(self.agydive, "engine", None)
        if eng is not None:
            if hasattr(eng, "capture_jpeg"):
                try:
                    jpg = eng.capture_jpeg()
                    if jpg:
                        result["screenshot_b64"] = base64.b64encode(jpg).decode("ascii")
                        result["reply"] = "Скриншот готов."
                        return result
                except Exception:
                    pass
            cap = getattr(eng, "capture", None)
            if cap is not None and hasattr(cap, "capture_full"):
                try:
                    frame = cap.capture_full()
                    jpg = getattr(frame, "jpeg_bytes", None)
                    if jpg:
                        result["screenshot_b64"] = base64.b64encode(jpg).decode("ascii")
                        result["reply"] = "Скриншот готов."
                        return result
                except Exception:
                    pass
        result["ok"] = False
        result["reply"] = "Захват экрана сейчас недоступен."
        return result

    def _run_pending_confirm(self, result: dict[str, Any], effective_silent: bool, source: str) -> dict[str, Any]:
        with self._lock:
            script = self._pending_ps
            expires_at = self._pending_expires_at
            self._pending_ps = None
            self._pending_expires_at = 0.0
        if not script:
            result["ok"] = False
            result["reply"] = "Нет ожидающего подтверждения."
            return result
        if expires_at and time.time() >= expires_at:
            result["ok"] = False
            result["reply"] = "Время подтверждения истекло — повтори команду."
            return result
        # Bypass safety check only for this explicitly confirmed call (never mutate shared bridge state!).
        if self.bridge is not None:
            try:
                ps_res = self.bridge.execute(script, bypass_safety=True)
            except TypeError:
                from .desktop_bridge import run_powershell

                ps_res = run_powershell(script)
        else:
            from .desktop_bridge import run_powershell

            ps_res = run_powershell(script)
        result["action_type"] = "powershell_confirmed"
        result["ok"] = ps_res.returncode == 0
        result["reply"] = "Выполнено." if result["ok"] else f"Ошибка: {ps_res.combined.strip()[:140]}"
        return result

    def _set_pending_confirm(self, ps_script: str, reason: str) -> None:
        del reason
        with self._lock:
            self._pending_ps = ps_script
            self._pending_expires_at = time.time() + 60.0

    def _clear_pending_confirm(self) -> None:
        with self._lock:
            self._pending_ps = None
            self._pending_expires_at = 0.0

    def _bridge_safety_check(self, script: str) -> tuple[bool, str]:
        dec = check_command_safety(script)
        return (dec.allowed, dec.reason)

    def _exec_ps(self, script: str):
        if self.bridge is not None:
            return self.bridge.execute(script)
        from .desktop_bridge import run_powershell

        return run_powershell(script)

    def _apply_mode_command(self, mode_cmd: str, *, source: str = "voice") -> str:
        with self._lock:
            cur_silent = self._silent
        if mode_cmd == "silent_on":
            self.set_silent(True)
            return "Тихий режим включён."
        if mode_cmd == "silent_off":
            self.set_silent(False)
            return "Голосовой режим включён."
        if mode_cmd == "gaming_on":
            self.set_gaming_mode(True)
            return "Игровой режим включён (экономия VRAM)."
        if mode_cmd == "gaming_off":
            self.set_gaming_mode(False)
            return "Обычный режим включён."
        if mode_cmd == "jarvis_on":
            self.set_jarvis_mode(True)
            return "Режим Джарвиса активирован, сэр."
        if mode_cmd == "jarvis_off":
            self.set_jarvis_mode(False)
            return "Режим Джарвиса выключен."
        if mode_cmd in ("agydive_on", "agydive_guide_on"):
            if self.agydive is None:
                return "AgyDive сейчас недоступен."
            eff = "guide" if mode_cmd == "agydive_guide_on" else "auto"
            if hasattr(self.agydive, "enter_session"):
                res = self.agydive.enter_session(
                    mode=eff,
                    initial_goal=None,
                    silent=cur_silent,
                    source=source,
                    parent="nevada",
                )
                if isinstance(res, dict) and not res.get("ok", True):
                    return str(res.get("error") or "Не удалось включить AgyDive.")
            else:
                app = getattr(self.agydive, "app", None)
                if app is not None and hasattr(app, "set_mode"):
                    try:
                        app.set_mode(eff)
                    except Exception:
                        pass
                if hasattr(self.agydive, "set_overlay_visible"):
                    try:
                        self.agydive.set_overlay_visible(True)
                    except Exception:
                        pass
                self._update_identity(
                    actor="agydive",
                    parent="nevada",
                    silent=cur_silent,
                    state="idle",
                    task="Готов к задаче на экране",
                )
            return ""
        if mode_cmd == "agydive_off":
            if self.agydive is not None:
                if hasattr(self.agydive, "exit_session"):
                    self.agydive.exit_session(reason="nevada_close")
                else:
                    if hasattr(self.agydive, "cancel"):
                        try:
                            self.agydive.cancel("agydive_off")
                        except Exception:
                            pass
                    if hasattr(self.agydive, "set_overlay_visible"):
                        try:
                            self.agydive.set_overlay_visible(False)
                        except Exception:
                            pass
            self._update_identity(actor="nevada", parent=None, silent=cur_silent, state="idle", task="")
            return "AgyDive выключен."
        return "Готово."

    def _format_status_reply(self) -> str:
        with self._lock:
            mode = "режим AgyQuickTask" if self._silent else ("игровой режим" if self._gaming_mode else "обычный режим")
        timers = len(self.list_timers())
        disp_name = "Невада" if self._assistant_name.lower() == "nevada" else self._assistant_name
        return f"{disp_name} на связи, {mode}, таймеров: {timers}."

    def _cancel_everything(self) -> None:
        self._abort_event.set()
        self._clear_pending_confirm()
        if self.commentator is not None and hasattr(self.commentator, "set_enabled"):
            try:
                if getattr(self.commentator, "enabled", False):
                    self.commentator.set_enabled(False)
            except Exception:
                pass
        if self.acp_client is not None and hasattr(self.acp_client, "cancel"):
            try:
                self.acp_client.cancel()
            except Exception:
                pass
        if self.agydive is not None and hasattr(self.agydive, "cancel"):
            try:
                self.agydive.cancel("user_stop")
            except Exception:
                pass
        if self.delegator is not None and hasattr(self.delegator, "cancel"):
            try:
                self.delegator.cancel()
            except Exception:
                pass
        if self.voice is not None and hasattr(self.voice, "stop_speaking"):
            try:
                self.voice.stop_speaking()
            except Exception:
                pass

    def _on_timer_expired(self, timer: dict[str, Any]) -> None:
        msg = f"Таймер сработал: {timer.get('label', 'Таймер')}."
        self._emit("nevada.timer", {"event": "expired", "timer": timer, "message": msg})
        call_phone = bool(timer.get("call_on_done"))
        with self._lock:
            silent = self._silent

        def _notify() -> None:
            if call_phone and self.phone_callback is not None:
                try:
                    self.phone_callback(msg, actor="nevada")
                except TypeError:
                    try:
                        self.phone_callback(msg)
                    except Exception as exc:
                        log.warning("Timer phone callback failed: %s", exc)
                except Exception as exc:
                    log.warning("Timer phone callback failed: %s", exc)
            elif silent:
                self._show_silent_bubble(msg, actor="nevada")
            else:
                self._play_chime("done")
                self._speak_text(msg)

        # Dispatch off TimerManager scheduler thread so blocking callbacks never delay other timers.
        threading.Thread(target=_notify, name="nevada-timer-notify", daemon=True).start()

    # ── Output & telemetry helpers ────────────────────────────────────────────

    def _speak_text(self, text: str) -> bool:
        if self.voice is None or not hasattr(self.voice, "speak"):
            log.warning("Nevada cannot speak (voice engine unavailable): %r", text[:80])
            return False
        try:
            res = self.voice.speak(text, actor="nevada")
        except TypeError:
            try:
                res = self.voice.speak(text)
            except Exception as exc:
                log.warning("Nevada voice.speak failed: %s", exc)
                return False
        except Exception as exc:
            log.warning("Nevada voice.speak failed: %s", exc)
            return False
        ok = True if res is None else bool(res)
        if not ok:
            log.warning("Nevada voice.speak refused/dropped reply (silent or empty): %r", text[:80])
        return ok

    def _play_chime(self, name: str) -> None:
        if self.chimes is None:
            return
        if self.voice is not None and hasattr(self.voice, "suppress_echo"):
            try:
                self.voice.suppress_echo(0.95)
            except Exception:
                pass
        try:
            if hasattr(self.chimes, "play"):
                self.chimes.play(name, silent=False)
        except TypeError:
            try:
                self.chimes.play(name)
            except Exception:
                pass
        except Exception:
            pass

    def _show_silent_bubble(self, text: str, *, actor: str = "nevada") -> None:
        self._emit("overlay.bubble", {"text": text, "actor": actor, "silent": True})
        if self.agydive is None:
            return
        for obj in (self.agydive, getattr(self.agydive, "overlay", None)):
            if obj is not None and hasattr(obj, "show_bubble"):
                try:
                    obj.show_bubble(text, actor=actor, duration_s=5.0)
                    return
                except TypeError:
                    try:
                        obj.show_bubble(text)
                        return
                    except Exception:
                        pass
                except Exception:
                    pass

    def _emit(self, topic: str, payload: dict[str, Any]) -> None:
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            try:
                self.event_bus.emit(topic, payload)
            except Exception:
                pass

    def _snapshot_identity(self) -> dict[str, Any] | None:
        if self.identity is not None and hasattr(self.identity, "snapshot"):
            try:
                snap = self.identity.snapshot()
                return dict(snap) if isinstance(snap, dict) else None
            except Exception:
                pass
        return None

    def _update_identity(self, **kwargs: Any) -> None:
        if self.identity is None:
            return
        has_explicit_parent = "parent" in kwargs
        if has_explicit_parent:
            # Prefer `set` (keep_parent=False) so explicit `parent=None` always clears stale parent.
            set_fn = getattr(self.identity, "set", None)
            if callable(set_fn):
                try:
                    set_fn(**kwargs)
                    return
                except TypeError:
                    pass
                except Exception:
                    return
            for method_name in ("update", "set_active"):
                fn = getattr(self.identity, method_name, None)
                if callable(fn):
                    try:
                        fn(keep_parent=False, **kwargs)
                        return
                    except TypeError:
                        try:
                            fn(**kwargs)
                            return
                        except TypeError:
                            continue
                        except Exception:
                            return
                    except Exception:
                        return
            return

        # No explicit `parent` passed -> preserve existing `parent` and `actor` cleanly.
        for method_name in ("update", "set_active", "set"):
            fn = getattr(self.identity, method_name, None)
            if callable(fn):
                try:
                    if method_name == "set":
                        fn(keep_parent=True, **kwargs)
                    else:
                        fn(**kwargs)
                    return
                except TypeError:
                    if method_name == "set":
                        try:
                            fn(**kwargs)
                            return
                        except TypeError:
                            continue
                    continue
                except Exception:
                    return

    def _restore_identity(self, prev: dict[str, Any] | None, *, fallback_silent: bool) -> None:
        if prev:
            self._update_identity(
                actor=prev.get("actor", "nevada"),
                parent=prev.get("parent"),
                silent=bool(prev.get("silent", fallback_silent)),
                source=prev.get("source", "voice"),
                state="idle",
                task="",
            )
        else:
            self._update_identity(actor="nevada", parent=None, silent=fallback_silent, state="idle", task="")
