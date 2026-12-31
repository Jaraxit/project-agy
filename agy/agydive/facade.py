"""Programmatic in-process facade (`AgyDiveController`, `DiveConfig`, `DiveResult`) for Project AGY."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field
import io
import logging
import threading
from typing import Any, Callable

from PIL import Image

from .agent.config import (
    AppConfig, DEFAULT_SCOUT_MAX_EDGE, DEFAULT_SESSION_MAX_IMAGES,
    find_default_agy_path, default_runtime_dir,
)
from .agent.events import AgentStateEvent, DslAction, EventBus as LocalEventBus, SafetyPromptEvent
from .agent.orchestrator import AgyDiveApp
from .engine import DesktopEngine
from .overlay import OverlayController
from .timelapse import (
    TimelapseRecorder,
    extract_action_badge,
    extract_target_norm,
    is_click_action_badge,
    render_timelapse,
)

_log = logging.getLogger("project_agy.agydive.facade")


def _resize_jpeg(jpeg_bytes: bytes, max_edge: int = 960, quality: int = 65) -> bytes:
    """Re-encode JPEG down to `max_edge` only when larger (keeps payloads lean for phone/WS)."""
    if not jpeg_bytes:
        return b""
    try:
        with Image.open(io.BytesIO(jpeg_bytes)) as img:
            w, h = img.size
            if max(w, h) <= max_edge:
                return jpeg_bytes
            scale = max_edge / float(max(w, h))
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            resized = img.convert("RGB").resize((nw, nh), Image.Resampling.BILINEAR)
            out = io.BytesIO()
            resized.save(out, format="JPEG", quality=max(30, min(95, int(quality))), subsampling="4:2:0")
            return out.getvalue()
    except Exception:
        return jpeg_bytes


def _format_chain(actor: str, parent: str | None, silent: bool, source: str | None = None) -> str:
    parts: list[str] = []
    if source and str(source).strip().lower() == "phone":
        if not parent or str(parent).strip().lower() != "phone":
            parts.append("PHONE")
    if parent:
        p = str(parent).strip().lower()
        if p in ("nevada", "nevada_silent", "agyquicktask"):
            if silent or p in ("nevada_silent", "agyquicktask"):
                parts.append("AGYQUICKTASK")
            else:
                try:
                    from core.identity import get_assistant_name
                    parts.append(get_assistant_name().upper())
                except Exception:
                    parts.append("NEVADA")
        elif p in ("agydive", "dive", "skydive"):
            parts.append("AGYDIVE")
        elif p in ("antigravity", "agy"):
            parts.append("ANTIGRAVITY")
        elif p == "phone":
            if "PHONE" not in parts:
                parts.append("PHONE")
        else:
            parts.append(p.upper())
    a = str(actor or "agydive").strip().lower()
    src = str(source or "").strip().lower()
    if a == "agydive" and src == "tester":
        a_lbl = "TESTER (AGYDIVE)"
    elif a == "nevada" and silent:
        a_lbl = "AGYQUICKTASK"
    elif a == "nevada":
        try:
            from core.identity import get_assistant_name
            a_lbl = get_assistant_name().upper()
        except Exception:
            a_lbl = "NEVADA"
    else:
        a_lbl = a.upper()
    if not parts or parts[-1] != a_lbl:
        parts.append(a_lbl)
    return " → ".join(parts)


@dataclass
class DiveConfig:
    """Configuration for the unified Project AGY AgyDive controller."""

    model: str = "gemini-helium-low"
    fallback_model: str = "gemini-helium-xhigh"
    escalation_model: str = "gemini-helium-xhigh"
    mode: str = "auto"
    max_steps: int = 16
    agy_path: str = field(default_factory=find_default_agy_path)
    acp_cwd: str = field(default_factory=default_runtime_dir)
    session_rotate_turns: int = 30
    session_max_images: int = DEFAULT_SESSION_MAX_IMAGES
    acp_timeout_s: float = 20.0
    escalation_timeout_s: float = 60.0

    direct_gemini: bool = False
    direct_gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str | None = field(default=None, repr=False)

    overlay_enabled: bool = True
    exclude_from_capture: bool = True
    target_fps: int = 60
    hud_position: str = "bottom"
    bubble_fade_after_s: float = 5.0

    scout_max_edge: int = DEFAULT_SCOUT_MAX_EDGE
    scout_quality: int = 52
    turbo: bool = False
    dense_max_edge: int = 1280
    dense_quality: int = 68
    capture_backend: str = "auto"

    tts_enabled: bool = False
    silent: bool = False
    fast_path_enabled: bool = True
    trace_logs: bool = True
    move_threshold_px: int = 14
    esc_stops: bool = True
    cursor_glide_ms: int = 25
    settle_delay_ms: int = 35
    transition_settle_ms: int = 495
    quick_finish: bool = True
    extra_system_prompt: str = ""
    hotkey_toggle: str = "ctrl+alt+space"

    def to_app_config(self, *, overlay_enabled_override: bool | None = None) -> AppConfig:
        ov = self.overlay_enabled if overlay_enabled_override is None else bool(overlay_enabled_override)
        return AppConfig(
            model=self.model,
            fallback_model=self.fallback_model,
            escalation_model=self.escalation_model,
            mode=self.mode,  # type: ignore[arg-type]
            max_steps=self.max_steps,
            agy_path=self.agy_path,
            acp_cwd=self.acp_cwd,
            session_rotate_turns=self.session_rotate_turns,
            session_max_images=self.session_max_images,
            acp_timeout_s=self.acp_timeout_s,
            escalation_timeout_s=self.escalation_timeout_s,
            direct_gemini=self.direct_gemini,
            direct_gemini_model=self.direct_gemini_model,
            gemini_api_key=self.gemini_api_key,
            overlay_enabled=ov,
            exclude_from_capture=self.exclude_from_capture,
            target_fps=self.target_fps,
            hud_position=self.hud_position,
            bubble_fade_after_s=self.bubble_fade_after_s,
            scout_max_edge=self.scout_max_edge,
            scout_quality=self.scout_quality,
            turbo=self.turbo,
            dense_max_edge=self.dense_max_edge,
            dense_quality=self.dense_quality,
            capture_backend=self.capture_backend,
            voice_enabled=False,  # UnifiedVoiceEngine is injected externally by Project AGY
            tts_enabled=self.tts_enabled,
            silent=self.silent,
            fast_path_enabled=self.fast_path_enabled,
            trace_logs=self.trace_logs,
            move_threshold_px=self.move_threshold_px,
            esc_stops=self.esc_stops,
            cursor_glide_ms=self.cursor_glide_ms,
            settle_delay_ms=self.settle_delay_ms,
            transition_settle_ms=self.transition_settle_ms,
            quick_finish=self.quick_finish,
            extra_system_prompt=self.extra_system_prompt,
            hotkey_toggle=self.hotkey_toggle,
        )


@dataclass
class DiveResult:
    """Typed result returned by `AgyDiveController.run_task`."""

    ok: bool
    summary: str
    steps: int
    stopped_reason: str
    actor: str = "agydive"
    parent: str | None = "nevada"
    silent: bool = False
    screenshot_b64: str | None = None
    timelapse_path: str | None = None
    timelapse_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgyDiveController:
    """Unified Project AGY controller wrapping AgyDive's agent, engine, and 5-layer overlay."""

    def __init__(
        self,
        config: DiveConfig | AppConfig | dict[str, Any] | None = None,
        event_bus: Any | None = None,
        identity: Any | None = None,
        voice: Any | None = None,
        overlay_enabled: bool | None = None,
        *,
        backend: Any | None = None,
        engine: Any | None = None,
        overlay: Any | None = None,
        input_bridge: Any | None = None,
    ) -> None:
        if isinstance(config, DiveConfig):
            self.config = config
            app_cfg = config.to_app_config(overlay_enabled_override=overlay_enabled)
        elif isinstance(config, AppConfig):
            dc_fields = {
                name: getattr(config, name)
                for name in DiveConfig.__dataclass_fields__
                if hasattr(config, name)
            }
            dc_fields["overlay_enabled"] = bool(overlay_enabled is not False and config.overlay_enabled)
            self.config = DiveConfig(**dc_fields)
            app_cfg = config
            app_cfg.overlay_enabled = dc_fields["overlay_enabled"]
            app_cfg.voice_enabled = False
        elif isinstance(config, dict):
            valid = {f for f in DiveConfig.__dataclass_fields__}
            self.config = DiveConfig(**{k: v for k, v in config.items() if k in valid})
            app_cfg = self.config.to_app_config(overlay_enabled_override=overlay_enabled)
        elif config is not None and (hasattr(config, "voiceModel") or hasattr(config, "disableXhigh")):
            # Propagate ProjectAgyConfig settings cleanly instead of silently ignoring them!
            theme_name = str(getattr(config, "theme", getattr(config, "edition", "agy")) or "agy")
            try:
                from .overlay.theme import set_overlay_theme
                set_overlay_theme(theme_name)
            except Exception:
                pass
            disable_xhigh = bool(getattr(config, "disableXhigh", getattr(config, "disable_xhigh", False)))
            low_spec = bool(getattr(config, "lowSpec", getattr(config, "low_spec", False)))
            primary = str(getattr(config, "diveModel", "") or getattr(config, "voiceModel", getattr(config, "voice_model", "gemini-helium-low")) or "gemini-helium-low")
            if disable_xhigh and "xhigh" in primary.lower():
                primary = "gemini-helium-low"
            fb_raw = str(getattr(config, "diveDeepModel", "") or getattr(config, "fallbackModel", getattr(config, "fallback_model", "gemini-helium-xhigh")) or "").strip()
            if disable_xhigh or fb_raw.lower() in ("", "off", "none"):
                fb_model = ""
            else:
                fb_model = fb_raw
            dive_mode = str(getattr(config, "agydiveMode", getattr(config, "agydive_mode", "auto")) or "auto").strip().lower()
            if dive_mode not in ("auto", "guide", "action", "pause"):
                dive_mode = "auto"
            kwargs_dc: dict[str, Any] = {
                "model": primary,
                "fallback_model": fb_model,
                "escalation_model": fb_model,
                "mode": dive_mode,
                "overlay_enabled": bool(overlay_enabled is not False and getattr(config, "overlayEnabled", True)),
                "silent": bool(getattr(config, "nevadaSilent", getattr(config, "nevada_silent", False))),
            }
            agy_exe = str(getattr(config, "agyPath", getattr(config, "agy_path", "")) or "").strip()
            if agy_exe:
                kwargs_dc["agy_path"] = agy_exe
            if low_spec:
                kwargs_dc.update(
                    {
                        "turbo": True,
                        "scout_max_edge": 640,
                        "scout_quality": 48,
                        "dense_max_edge": 960,
                        "dense_quality": 58,
                        "target_fps": 20,
                    }
                )
            self.config = DiveConfig(**kwargs_dc)
            app_cfg = self.config.to_app_config(overlay_enabled_override=overlay_enabled)
        else:
            self.config = DiveConfig(overlay_enabled=overlay_enabled is not False)
            app_cfg = self.config.to_app_config(overlay_enabled_override=overlay_enabled)

        self.event_bus = event_bus
        self.identity = identity
        self.voice = voice
        self._overlay_enabled = bool(app_cfg.overlay_enabled)
        self._local_bus = LocalEventBus()

        self._lock = threading.RLock()
        self._busy = False
        self._started = False
        self._session_active = False
        self._silent = bool(app_cfg.silent)
        self._pinned_visible = False
        self._vis_gen = 0
        self._hide_timer: threading.Timer | None = None
        self._hide_delay_s = 1.5
        self._last_jpeg: bytes | None = None
        self._last_compact_jpeg: tuple[int, int, bytes] | None = None
        self._last_timelapse: dict[str, Any] | None = None
        self._timelapse_recorder: TimelapseRecorder | None = None
        self._last_error: str | None = None
        self._active_task_thread: threading.Thread | None = None
        self._active_on_event: Callable[[str, dict[str, Any]], None] | None = None
        self._active_parent: str | None = None
        self._active_silent: bool = self._silent
        self._active_source: str = "nevada"
        self._pre_session_identity: dict[str, Any] | None = None
        self._identity_sub_active = False
        self._last_result: DiveResult | None = None

        self._ext_on_submit: Callable[[str], None] | None = None
        self._ext_on_toggle_silent: Callable[[bool], None] | None = None
        self._ext_on_stop: Callable[[], None] | None = None
        self._ext_on_mode_switch: Callable[[str], None] | None = None
        self._on_session_enter: Callable[[str, bool], None] | None = None
        self._on_session_exit: Callable[[str], None] | None = None

        self.app = AgyDiveApp(
            app_cfg,
            engine=engine,
            overlay=overlay,
            voice=voice,
            backend=backend,
            input_bridge=input_bridge,
            event_bus=self._local_bus,
        )
        self.app._on_step_callback = self._handle_step_callback
        self._wire_local_bus()
        self._subscribe_external_identity()

    @property
    def engine(self) -> DesktopEngine | Any | None:
        return self.app.engine

    @property
    def overlay(self) -> OverlayController | Any | None:
        return self.app.overlay

    def _wire_local_bus(self) -> None:
        def _on_local(evt: Any) -> None:
            name = getattr(evt, "event", "")
            with self._lock:
                parent = self._active_parent
                silent = self._active_silent
            if name == "safety.confirm_needed" and isinstance(evt, SafetyPromptEvent):
                payload = {
                    "reason": evt.reason,
                    "risk": evt.risk,
                    "verb": evt.action.verb,
                    "actor": "agydive",
                    "parent": parent,
                    "silent": silent,
                }
                self._emit_event("agydive.ask", payload)
            elif name == "agent.action" and isinstance(evt, DslAction) and evt.verb == "SAY":
                payload = {
                    "text": evt.text,
                    "actor": "agydive",
                    "parent": parent,
                    "silent": silent,
                }
                self._emit_event("agydive.say", payload)
            elif name == "agent.state" and isinstance(evt, AgentStateEvent):
                with self._lock:
                    if evt.state == "error":
                        self._last_error = evt.status_text
                    elif evt.state == "idle":
                        self._last_error = None

        self._local_bus.subscribe("*", _on_local)

    def _subscribe_external_identity(self) -> None:
        if self.event_bus is None or not hasattr(self.event_bus, "subscribe"):
            return
        try:
            self.event_bus.subscribe(self._on_identity_event, topic="identity.changed")
            self._identity_sub_active = True
        except TypeError:
            try:
                self.event_bus.subscribe(self._on_identity_event)
                self._identity_sub_active = True
            except Exception as exc:
                _log.debug("Failed to subscribe identity event: %s", exc)
        except Exception as exc:
            _log.debug("Failed to subscribe identity event: %s", exc)

    def _on_identity_event(self, topic: str, payload: dict[str, Any]) -> None:
        if topic == "identity.changed" and isinstance(payload, dict):
            self.update_identity(payload)

    def _emit_event(self, topic: str, payload: dict[str, Any], *, owner=None) -> None:
        if topic == "agydive.timelapse":
            callback = owner
        else:
            with self._lock:
                callback = self._active_on_event
        if callback is not None:
            try:
                callback(topic, payload)
            except Exception as exc:
                _log.debug("AgyDive event callback failed for %s: %s", topic, exc)
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            try:
                self.event_bus.emit(topic, payload)
            except Exception as exc:
                _log.debug("EventBus emit failed for %s: %s", topic, exc)

    def _handle_step_callback(self, info: dict[str, Any]) -> None:
        with self._lock:
            parent = self._active_parent
            silent = self._active_silent
            rec = self._timelapse_recorder
        frame_jpeg = info.get("frame_jpeg")
        if isinstance(frame_jpeg, (bytes, bytearray)) and frame_jpeg:
            raw = bytes(frame_jpeg)
            compact = _resize_jpeg(raw, max_edge=960, quality=62)
            with self._lock:
                self._last_jpeg = raw
                self._last_compact_jpeg = (960, 62, compact)
            b64 = base64.b64encode(compact).decode("ascii")
            self._emit_event(
                "agydive.screenshot",
                {
                    "step": int(info.get("step", 0)),
                    "screenshot_b64": b64,
                    "actor": "agydive",
                    "parent": parent,
                    "silent": silent,
                },
            )

        step_num = int(info.get("step", 0))
        total = int(info.get("total_steps", self.config.max_steps))
        action_str = str(info.get("action", ""))
        if rec is not None and isinstance(frame_jpeg, (bytes, bytearray)) and frame_jpeg:
            raw_badge = str(info.get("action_badge") or "") or extract_action_badge(action_str)
            t_norm = info.get("target_norm")
            if not (isinstance(t_norm, (tuple, list)) and len(t_norm) == 2):
                t_norm = extract_target_norm(action_str)
            else:
                t_norm = (float(t_norm[0]), float(t_norm[1]))
            rec.record(
                bytes(frame_jpeg),
                step=step_num,
                total_steps=total,
                action_badge=raw_badge,
                target_norm=t_norm,
                is_click=bool(info.get("is_click", is_click_action_badge(raw_badge))),
            )
        # Drop duplicate screenshot_b64 from agydive.step (already emitted in agydive.screenshot).
        step_payload = {
            "step": step_num,
            "total_steps": total,
            "say": str(info.get("say", "")),
            "action": action_str,
            "model": str(info.get("model", "")),
            "latency_ms": float(info.get("latency_ms", 0.0)),
            "done": bool(info.get("done", False)),
            "actor": "agydive",
            "parent": parent,
            "silent": silent,
        }
        if self.identity is not None and hasattr(self.identity, "update"):
            try:
                self.identity.update(
                    step=step_num,
                    total_steps=total,
                    state="done" if info.get("done") else "acting",
                )
            except Exception:
                pass
        self._emit_event("agydive.step", step_payload)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start AgyDive engine, optional overlay, and warm ACP backend (never hijacks global voice)."""
        if self._started:
            return
        self.app.start(start_worker=True, register_hotkey=False)
        self._started = True
        self._apply_ext_callbacks()
        # Keep overlay strictly hidden at idle startup unless user explicitly pinned it visible.
        if not self._pinned_visible:
            self._hide_overlay_now()
        if self.identity is not None and hasattr(self.identity, "snapshot"):
            try:
                self.update_identity(self.identity.snapshot())
            except Exception:
                pass
        elif self.app.overlay is not None and hasattr(self.app.overlay, "set_actor"):
            self.app.overlay.set_actor("nevada", silent=self._silent)

    def stop(self) -> None:
        """Cleanly cancel any active task and stop AgyDive subsystems."""
        self._cancel_hide_timer()
        if self._identity_sub_active and self.event_bus is not None and hasattr(self.event_bus, "unsubscribe"):
            try:
                self.event_bus.unsubscribe(self._on_identity_event, topic="identity.changed")
            except TypeError:
                try:
                    self.event_bus.unsubscribe(self._on_identity_event)
                except Exception as exc:
                    _log.debug("Failed to unsubscribe identity event: %s", exc)
            except Exception as exc:
                _log.debug("Failed to unsubscribe identity event: %s", exc)
            self._identity_sub_active = False
        self._hide_overlay_now()
        self.app.stop()
        self._started = False
        with self._lock:
            self._busy = False
            self._session_active = False
            self._pinned_visible = False

    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def is_session_active(self) -> bool:
        """True while running in full standalone-style AgyDive mode until Nevada closes it."""
        with self._lock:
            return self._session_active

    def set_session_callbacks(
        self,
        *,
        on_enter: Callable[[str, bool], None] | None = None,
        on_exit: Callable[[str], None] | None = None,
    ) -> None:
        self._on_session_enter = on_enter
        self._on_session_exit = on_exit

    def enter_session(
        self,
        mode: str = "auto",
        initial_goal: str | None = None,
        *,
        silent: bool = False,
        source: str = "nevada",
        parent: str | None = "nevada",
    ) -> dict[str, Any]:
        """Switch into full standalone-style AgyDive mode (HUD + direct voice + live steering).

        Stays open across turns until ``exit_session()`` is called by Nevada, user, or UI.
        """
        if not self._started:
            self.start()
        eff_mode = str(mode or self.config.mode or "auto").strip().lower()
        if eff_mode not in ("auto", "guide", "action"):
            eff_mode = "auto"

        with self._lock:
            was_session_active = self._session_active
            if not was_session_active and self.identity is not None and hasattr(self.identity, "snapshot"):
                try:
                    self._pre_session_identity = self.identity.snapshot()
                except Exception:
                    self._pre_session_identity = None
            self._session_active = True
            self._pinned_visible = True
            self._active_parent = parent
            self._active_silent = bool(silent)
            self._active_source = str(source or "nevada")

        # Ensure AgyDive worker loop is live for direct submit()/voice steering.
        self.app.ensure_worker()

        self.app.set_silent(bool(silent))
        self.app.set_mode(eff_mode)  # type: ignore[arg-type]
        self._show_overlay_full()

        if self.identity is not None and hasattr(self.identity, "set"):
            try:
                _src_low = str(source or "").strip().lower()
                if _src_low == "voice" and initial_goal:
                    _task_label = "Голосовая команда"
                elif _src_low == "tester":
                    _task_label = (initial_goal or "Режим тестирования (Tester)")[:80]
                else:
                    _task_label = (initial_goal or "Полный режим AgyDive")[:80]
                self.identity.set(
                    "agydive",
                    parent=parent,
                    silent=bool(silent),
                    source=source,
                    state="acting" if initial_goal else "idle",
                    task=_task_label,
                )
            except Exception:
                pass
        if self.app.overlay is not None and hasattr(self.app.overlay, "set_actor"):
            chain = _format_chain("agydive", parent, bool(silent), source=source)
            self.app.overlay.set_actor("agydive", silent=bool(silent), chain_label=chain)

        if self._on_session_enter is not None:
            try:
                self._on_session_enter(eff_mode, bool(silent))
            except Exception:
                pass
        self._emit_event(
            "agydive.session_started",
            {"mode": eff_mode, "silent": bool(silent), "parent": parent, "source": source},
        )

        goal = (initial_goal or "").strip()
        if goal:
            self.app.submit(goal, mode=eff_mode)  # type: ignore[arg-type]
        return {
            "ok": True,
            "mode": eff_mode,
            "session_active": True,
            "submitted_goal": goal or None,
        }

    def exit_session(self, reason: str = "nevada_close") -> dict[str, Any]:
        """Leave full AgyDive mode, cancel active work, hide overlay, and restore prior actor."""
        with self._lock:
            was_active = self._session_active
            is_busy_now = self._busy
            pre_snap = self._pre_session_identity
            self._session_active = False
            self._pinned_visible = False
            self._pre_session_identity = None
        self.app.cancel_active(reason, pause_ui=False)
        self.app.set_silent(self._silent)
        self._hide_overlay_now()
        # If run_task() is currently unwinding, let its finally: restore identity cleanly to avoid double-pop.
        if self.identity is not None and not is_busy_now:
            try:
                if (
                    str(reason or "").startswith("tester")
                    and pre_snap is not None
                    and hasattr(self.identity, "restore")
                ):
                    self.identity.restore(pre_snap)
                elif hasattr(self.identity, "set"):
                    self.identity.set(
                        "nevada",
                        parent=None,
                        silent=self._silent,
                        source="voice",
                        state="idle",
                        task="",
                        step=0,
                        total_steps=0,
                    )
            except Exception as exc:
                _log.debug("exit_session identity restore failed: %s", exc)
        if self._on_session_exit is not None:
            try:
                self._on_session_exit(reason)
            except Exception:
                pass
        self._emit_event("agydive.session_ended", {"reason": reason, "was_active": was_active})
        return {"ok": True, "was_active": was_active, "session_active": False}

    def on_voice_speech_start(self) -> None:
        self.app._on_voice_speech_start()

    def on_voice_partial(self, text: str) -> None:
        self.app._on_voice_partial(text)

    def on_voice_final(self, text: str) -> None:
        self.app._on_voice_final(text)

    def on_voice_level(self, level: float) -> None:
        self.app._on_voice_level(level)

    def is_watching(self) -> bool:
        """True while AgyDive is waiting in persistent WATCH mode for a new quest/screen change."""
        fn = getattr(self.app, "is_watching", None)
        return bool(fn()) if callable(fn) else False

    def get_last_timelapse(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self._last_timelapse) if self._last_timelapse is not None else None

    def status(self) -> dict[str, Any]:
        with self._lock:
            busy = self._busy
            last_err = self._last_error
            last_res = self._last_result.to_dict() if self._last_result is not None else None
            has_shot = self._last_jpeg is not None
            last_tl = self._last_timelapse["path"] if self._last_timelapse is not None else None
            silent = self._active_silent if busy else self._silent
        return {
            "started": self._started,
            "busy": busy,
            "watching": self.is_watching(),
            "session_active": self._session_active,
            "timelapse_path": last_tl,
            "mode": self.app.safety.mode,
            "model": self.config.model,
            "escalation_model": self.config.escalation_model,
            "silent": silent,
            "overlay_enabled": self._overlay_enabled,
            "overlay_running": bool(self.app.overlay is not None and getattr(self.app.overlay, "is_running", False)),
            "has_screenshot": has_shot,
            "last_error": last_err,
            "last_result": last_res,
            "pending_ask": self.app._pending_confirm is not None,
        }

    def get_last_screenshot_jpeg(self, max_edge: int = 960, quality: int = 65) -> bytes | None:
        """Return the latest captured JPEG (reusing cached resized bytes when available)."""
        with self._lock:
            cached_compact = self._last_compact_jpeg
            cached = self._last_jpeg
        if cached_compact is not None and cached_compact[0] == max_edge and abs(cached_compact[1] - quality) <= 5:
            return cached_compact[2]
        if cached:
            resized = _resize_jpeg(cached, max_edge=max_edge, quality=quality)
            with self._lock:
                self._last_compact_jpeg = (max_edge, quality, resized)
            return resized
        eng = self.app.engine
        if eng is None:
            return None
        try:
            frame = eng.capture.capture_full(max_edge=max_edge, jpeg_quality=quality)
            with self._lock:
                self._last_jpeg = frame.jpeg_bytes
                self._last_compact_jpeg = (max_edge, quality, frame.jpeg_bytes)
            return frame.jpeg_bytes
        except Exception:
            return None

    # ── Task Execution ────────────────────────────────────────────────────────

    def run_task(
        self,
        goal: str,
        mode: str = "auto",
        silent: bool = False,
        source: str = "nevada",
        parent: str | None = "nevada",
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        wait: bool = True,
        continuous: bool | None = None,
    ) -> dict[str, Any]:
        """Run a visual computer-use task and return a `DiveResult` dictionary.

        Updates `identity` to `actor="agydive", parent=parent, silent=silent` and
        always restores the previous actor cleanly in `finally:`.
        """
        clean_goal = (goal or "").strip()
        if not clean_goal:
            return DiveResult(
                ok=False,
                summary="Пустая задача.",
                steps=0,
                stopped_reason="empty_goal",
                actor="agydive",
                parent=parent,
                silent=bool(silent),
            ).to_dict()

        if not self._started:
            self.start()

        with self._lock:
            if self._busy or self.app._is_turn_active():
                return DiveResult(
                    ok=False,
                    summary="AgyDive уже выполняет задачу.",
                    steps=0,
                    stopped_reason="busy",
                    actor="agydive",
                    parent=parent,
                    silent=bool(silent),
                ).to_dict()
            self._busy = True
            self._last_error = None
            self._last_jpeg = None
            self._last_compact_jpeg = None
            self._active_on_event = on_event
            self._active_parent = parent
            self._active_silent = bool(silent)
            self._active_source = str(source or "nevada")

        def _execute() -> dict[str, Any]:
            prev_snap: dict[str, Any] | None = None
            used_push = False
            prev_silent = self.app._silent
            prev_mode = self.app.safety.mode
            steps_count = 0
            stopped_reason = "completed"
            ok = True
            summary = ""

            # Track step count & Director Mode frames locally for exact return value
            step_counter = {"n": 0}
            recorder = TimelapseRecorder(max_frames=36)
            with self._lock:
                self._timelapse_recorder = recorder
            orig_cb = self.app._on_step_callback

            def _counting_cb(info: dict[str, Any]) -> None:
                step_counter["n"] = max(step_counter["n"], int(info.get("step", 0)))
                if orig_cb is not None:
                    orig_cb(info)

            try:
                self.app._on_step_callback = _counting_cb
                self.app.set_silent(bool(silent))
                self._show_overlay_full()
                # Push / update unified identity to AGYDIVE (with parent chain!)
                # Never expose raw recognized voice STT text on PC identity surfaces.
                _display_task = (
                    "Голосовая команда"
                    if str(source or "").strip().lower() == "voice"
                    else clean_goal
                )
                if self.identity is not None:
                    if hasattr(self.identity, "push"):
                        self.identity.push(
                            "agydive",
                            parent=parent,
                            silent=bool(silent),
                            source=source,
                            state="working",
                            task=_display_task,
                            step=0,
                            total_steps=self.config.max_steps,
                        )
                        used_push = True
                    elif hasattr(self.identity, "snapshot") and hasattr(self.identity, "set"):
                        prev_snap = self.identity.snapshot()
                        self.identity.set(
                            "agydive",
                            parent=parent,
                            silent=bool(silent),
                            source=source,
                            state="working",
                            task=_display_task,
                            step=0,
                            total_steps=self.config.max_steps,
                        )
                if self.app.overlay is not None and hasattr(self.app.overlay, "set_actor"):
                    chain = _format_chain("agydive", parent, bool(silent), source=source)
                    self.app.overlay.set_actor("agydive", silent=bool(silent), chain_label=chain)

                eff_mode = str(mode or self.config.mode).strip().lower()
                if eff_mode not in ("auto", "guide", "action", "pause"):
                    eff_mode = "auto"

                metrics = self.app.run_turn(clean_goal, mode=eff_mode, continuous=continuous)  # type: ignore[arg-type]
                steps_count = step_counter["n"] if step_counter["n"] > 0 else (1 if metrics is not None else 0)
                summary = self.app.last_say or ("Готово." if metrics is not None else "")
                confirm_res = getattr(self.app, "last_confirm_result", None)

                with self._lock:
                    last_err = self._last_error
                if last_err:
                    ok = False
                    stopped_reason = f"error: {last_err}"
                    summary = stopped_reason
                elif self.app._pending_confirm is not None:
                    ok = True
                    stopped_reason = "needs_confirmation"
                    summary = self.app._pending_confirm.reason
                elif self.app._abort_event.is_set():
                    ok = False
                    stopped_reason = "cancelled"
                    if not summary:
                        summary = "Остановлено."
                elif metrics is None and confirm_res is not None:
                    ok = bool(confirm_res)
                    stopped_reason = "confirmation_handled" if ok else "confirmation_failed"
                elif metrics is None and not summary:
                    ok = False
                    stopped_reason = "no_result"
                else:
                    if not summary:
                        summary = "Готово."
            except Exception as exc:
                ok = False
                stopped_reason = f"exception: {exc}"
                summary = f"Ошибка AgyDive: {exc}"
                with self._lock:
                    self._last_error = str(exc)
            finally:
                self.app._on_step_callback = orig_cb
                with self._lock:
                    self._timelapse_recorder = None
                try:
                    self.app.set_silent(prev_silent)
                except Exception:
                    pass
                try:
                    if stopped_reason == "completed" and self.app.safety.mode != prev_mode:
                        restore_mode = prev_mode if prev_mode != "pause" else (self.config.mode if self.config.mode != "pause" else "auto")
                        self.app.set_mode(restore_mode)
                    elif stopped_reason == "completed" and self.app.safety.mode == "pause":
                        restore_mode = self.config.mode if self.config.mode != "pause" else "auto"
                        self.app.set_mode(restore_mode)
                except Exception:
                    pass
                # Always restore previous Project AGY actor cleanly!
                if self.identity is not None:
                    try:
                        if used_push and hasattr(self.identity, "pop"):
                            restored = self.identity.pop()
                            if isinstance(restored, dict):
                                self.update_identity(restored)
                        elif prev_snap is not None and hasattr(self.identity, "restore"):
                            restored = self.identity.restore(prev_snap)
                            if isinstance(restored, dict):
                                self.update_identity(restored)
                    except Exception:
                        pass
                with self._lock:
                    self._busy = False
                    self._active_on_event = None
                    self._active_parent = None
                    self._active_task_thread = None
                if not self._pinned_visible and not self._session_active:
                    if stopped_reason == "needs_confirmation":
                        self._show_overlay_full()
                    elif stopped_reason == "cancelled":
                        self._hide_overlay_now()
                    else:
                        self._schedule_overlay_hide(self._hide_delay_s)

            shot_bytes = self.get_last_screenshot_jpeg(max_edge=960, quality=65)
            shot_b64 = base64.b64encode(shot_bytes).decode("ascii") if shot_bytes else None

            tl_info: dict[str, Any] | None = None
            tl_frames = recorder.snapshot()
            has_real_action = any(
                str(tf.action_badge or "").strip().upper() not in ("", "DONE", "IDLE", "START")
                for tf in tl_frames
            )
            if tl_frames and (has_real_action or len(tl_frames) >= 2):
                # Ensure single-step tasks get a genuine before -> after transition frame.
                if len(tl_frames) == 1:
                    try:
                        post_frame = self.app.engine.capture.capture_full()
                        post_bytes = bytes(getattr(post_frame, "jpeg_bytes", b"") or b"")
                        if post_bytes:
                            recorder.record(
                                post_bytes,
                                step=max(2, steps_count + 1),
                                total_steps=max(2, steps_count + 1),
                                action_badge="DONE",
                                target_norm=tl_frames[-1].target_norm,
                                is_click=False,
                            )
                            tl_frames = recorder.snapshot()
                    except Exception:
                        pass
                try:
                    tl_info = render_timelapse(tl_frames, keep_latest=15, target_duration_s=10.0)
                except Exception:
                    tl_info = None
            if tl_info is not None:
                with self._lock:
                    self._last_timelapse = tl_info
                self._emit_event(
                    "agydive.timelapse",
                    {
                        "path": tl_info["path"],
                        "filename": tl_info["filename"],
                        "url": tl_info["url"],
                        "mediaType": tl_info["mediaType"],
                        "duration_s": tl_info["duration_s"],
                        "steps": steps_count,
                        "ok": ok,
                        "summary": summary,
                        "actor": "agydive",
                        "parent": parent,
                        "silent": bool(silent),
                    }, owner=on_event,
                )

            res = DiveResult(
                ok=ok,
                summary=summary,
                steps=steps_count,
                stopped_reason=stopped_reason,
                actor="agydive",
                parent=parent,
                silent=bool(silent),
                screenshot_b64=shot_b64,
                timelapse_path=tl_info["path"] if tl_info else None,
                timelapse_url=tl_info["url"] if tl_info else None,
            )
            with self._lock:
                self._last_result = res
            return res.to_dict()

        if wait:
            return _execute()

        t = threading.Thread(target=_execute, name="agydive-task", daemon=True)
        with self._lock:
            self._active_task_thread = t
        t.start()
        return {
            "ok": True,
            "summary": "Задача AgyDive запущена.",
            "steps": 0,
            "stopped_reason": "running",
            "actor": "agydive",
            "parent": parent,
            "silent": bool(silent),
            "screenshot_b64": None,
        }

    # ── Controls & External HUD Integration ───────────────────────────────────

    def answer_pending_ask(self, answer: str) -> bool:
        """Answer a pending safety ASK confirmation ('да'/'нет')."""
        handled = self.app.answer_pending_ask(answer)
        if handled and not self._pinned_visible and not self._busy:
            self._schedule_overlay_hide(self._hide_delay_s)
        return handled

    def cancel(self, reason: str = "user") -> None:
        """Immediately abort active AgyDive task, LLM stream, and cursor glide."""
        self.app.cancel_active(reason, pause_ui=True, toast="Остановлено")
        if not self._pinned_visible:
            self._hide_overlay_now()

    def _cancel_hide_timer(self) -> None:
        with self._lock:
            self._vis_gen += 1
            t = self._hide_timer
            self._hide_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _show_overlay_full(self) -> None:
        self._cancel_hide_timer()
        ov = self.app.overlay
        if ov is None:
            return
        if hasattr(ov, "set_hud_visible"):
            ov.set_hud_visible(True)
        if hasattr(ov, "set_cursor_visible"):
            ov.set_cursor_visible(True)
        if hasattr(ov, "set_visible"):
            ov.set_visible(True)

    def _hide_overlay_now(self) -> None:
        self._cancel_hide_timer()
        ov = self.app.overlay
        if ov is None:
            return
        if hasattr(ov, "set_visible"):
            ov.set_visible(False)

    def _schedule_overlay_hide(self, delay_s: float) -> None:
        with self._lock:
            self._vis_gen += 1
            gen = self._vis_gen
            old = self._hide_timer
            if old is not None:
                try:
                    old.cancel()
                except Exception:
                    pass
            delay = max(0.05, float(delay_s))

            def _do_hide() -> None:
                with self._lock:
                    if gen != self._vis_gen or self._busy or self._pinned_visible or self._session_active:
                        return
                    self._hide_timer = None
                ov = self.app.overlay
                if ov is not None and hasattr(ov, "set_visible"):
                    try:
                        ov.set_visible(False)
                    except Exception:
                        pass

            timer = threading.Timer(delay, _do_hide)
            timer.daemon = True
            self._hide_timer = timer
        timer.start()

    def update_identity(self, snapshot: dict[str, Any]) -> None:
        """Reflect an external Project AGY identity snapshot without revealing hidden HUD."""
        if not isinstance(snapshot, dict):
            return
        actor = str(snapshot.get("actor", "nevada")).strip().lower()
        silent = bool(snapshot.get("silent", self._silent))
        chain_label = snapshot.get("chain_label")
        ov = self.app.overlay
        if ov is not None and hasattr(ov, "set_actor"):
            try:
                ov.set_actor(actor, silent=silent, chain_label=str(chain_label) if chain_label else None)
            except Exception:
                pass

    def set_models(self, primary: str, deep: str) -> None:
        clean_primary = str(primary or "").strip()
        raw_deep = str(deep or "").strip()
        clean_deep = "" if raw_deep.lower() in ("", "off", "none") else raw_deep
        with self._lock:
            for cfg in (self.config, self.app.config):
                if clean_primary:
                    cfg.model = clean_primary
                cfg.fallback_model = cfg.escalation_model = clean_deep
            backend = self.app.backend
        # Invoke backend RPC outside self._lock so status()/is_busy() never stall.
        if clean_primary and hasattr(backend, "model"):
            backend.model = clean_primary
        if hasattr(backend, "fallback_model"):
            backend.fallback_model = clean_deep
        if clean_primary and hasattr(backend, "set_model"):
            try:
                backend.set_model(clean_primary)
            except Exception as exc:
                _log.debug("set_models backend.set_model failed: %s", exc)

    def set_silent(self, silent: bool) -> None:
        self._silent = bool(silent)
        self.config.silent = self._silent
        self.app.set_silent(self._silent)
        ov = self.app.overlay
        if ov is not None and hasattr(ov, "set_silent"):
            try:
                ov.set_silent(self._silent, notify=False)
            except Exception:
                pass

    def set_language(self, lang: str) -> None:
        norm = "en" if str(lang or "ru").strip().lower().startswith("en") else "ru"
        setattr(self.config, "language", norm)
        setattr(self.app.config, "language", norm)

    def set_overlay_visible(self, visible: bool) -> None:
        flag = bool(visible)
        with self._lock:
            self._pinned_visible = flag
        if flag:
            self._show_overlay_full()
        else:
            self._hide_overlay_now()

    def show_bubble(
        self,
        text: str,
        actor: str | None = None,
        duration_s: float = 4.0,
        *,
        silent: bool | None = None,
        chain_label: str | None = None,
    ) -> None:
        """Show a crisp transient bubble (keeps bottom HUD hidden when idle & unpinned)."""
        ov = self.app.overlay
        if ov is None:
            return
        eff_actor = str(actor or "nevada").strip().lower()
        eff_silent = self._silent if silent is None else bool(silent)
        with self._lock:
            idle_unpinned = (not self._busy) and (not self._pinned_visible)
        if idle_unpinned:
            # Show ONLY the transient bubble — never pop the bottom HUD pill or AI cursor!
            if hasattr(ov, "set_hud_visible"):
                ov.set_hud_visible(False)
            if hasattr(ov, "set_cursor_visible"):
                ov.set_cursor_visible(False)
            if hasattr(ov, "set_visible"):
                ov.set_visible(True)
        try:
            ov.show_bubble(
                text,
                actor=eff_actor,
                silent=eff_silent,
                chain_label=chain_label,
                duration_s=float(duration_s),
                streaming=False,
            )
        except TypeError:
            # Backwards compatibility if a mock overlay doesn't accept new kwargs
            ov.show_bubble(text, ttl_s=float(duration_s), streaming=False)
        if idle_unpinned:
            self._schedule_overlay_hide(max(0.2, float(duration_s) + 0.35))

    def _apply_ext_callbacks(self) -> None:
        self.app._on_hud_submit_ext = self._ext_on_submit
        self.app._on_hud_silent_ext = self._ext_on_toggle_silent
        self.app._on_hud_stop_ext = self._ext_on_stop
        self.app._on_hud_mode_ext = self._ext_on_mode_switch
        ov = self.app.overlay
        if ov is not None and hasattr(ov, "set_callbacks"):
            try:
                ov.set_callbacks(
                    on_submit=self.app._on_hud_submit,
                    on_silent_toggle=(
                        lambda s: (self.set_silent(s), self._ext_on_toggle_silent(s) if self._ext_on_toggle_silent else None)
                    ),
                    on_stop=self.app._on_hud_stop,
                    on_mode_change=self.app._on_hud_mode_change,
                )
            except Exception:
                pass

    def set_hud_callbacks(
        self,
        on_submit: Callable[[str], None] | None = None,
        on_toggle_silent: Callable[[bool], None] | None = None,
        on_stop: Callable[[], None] | None = None,
        on_mode_switch: Callable[[str], None] | None = None,
    ) -> None:
        """Route HUD input, Silent toggle, Stop, and Mode clicks into Nevada / Project AGY."""
        if on_submit is not None:
            self._ext_on_submit = on_submit
        if on_toggle_silent is not None:
            self._ext_on_toggle_silent = on_toggle_silent
        if on_stop is not None:
            self._ext_on_stop = on_stop
        if on_mode_switch is not None:
            self._ext_on_mode_switch = on_mode_switch
        self._apply_ext_callbacks()
