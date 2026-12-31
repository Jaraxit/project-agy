"""Project AGY — Single-Process Unified Daemon Entrypoint.

IMPORTANT: Acquires the Windows named mutex (``Local\\ProjectAGY_SingleInstance_v1``)
FIRST before importing any heavy ML, audio, GUI, or network libraries.
"""

from __future__ import annotations

import argparse
from collections import deque
import inspect
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Any

# Ensure Project AGY root is on sys.path regardless of cwd.
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Lightweight core stdlib-only imports FIRST.
from core import __version__, chimes, config, events, identity, load_monitor, state

_NEV_FALLBACK_INTERRUPT_RE = re.compile(
    r"^\s*(?:(?:эй|слушай|окей|ок)[\s,]+)?невад[аоуеыи]?(?:[\s,:;—-]+(.*))?$",
    re.IGNORECASE,
)
_NEV_PUNCT_RE = re.compile(r"[,.!?;:«»\"'—–-]+")
_NEV_TOKEN_RE = re.compile(r"^(?:невад[аоуеыи]?|неван[ао]?|невар[ао]?|небад[ао]?|nevada)$", re.IGNORECASE)
_NEV_FILLERS = frozenset({"эй", "ну", "слушай", "окей", "ок", "hey", "ok"})


def _ensure_stdio_for_pythonw() -> None:
    """Guarantee valid UTF-8 streams under pythonw.exe and console Python on Windows.

    Prevents uvicorn/logging formatters from crashing on ``sys.stdout.isatty()``
    and stops UTF-8 -> cp1251 mojibake in captured stdout/stderr logs.
    """
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    elif hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    elif hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_dpi_awareness_done = False


def _enable_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness so capture, input, and overlay agree."""
    global _dpi_awareness_done
    if _dpi_awareness_done or sys.platform != "win32":
        return
    _dpi_awareness_done = True
    try:
        import ctypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == (DPI_AWARENESS_CONTEXT)-4
        try:
            user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        except Exception:
            pass
        try:
            shcore = ctypes.WinDLL("shcore", use_last_error=True)
            # PROCESS_PER_MONITOR_DPI_AWARE == 2
            if shcore.SetProcessDpiAwareness(2) == 0:
                return
        except Exception:
            pass
        user32.SetProcessDPIAware()
    except Exception:
        pass


def _install_crash_hooks(logger: Any) -> None:
    """Log unhandled main-thread and worker-thread exceptions under pythonw.exe."""
    def _sys_hook(exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_val, exc_tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc_val, exc_tb))

    def _thread_hook(args: Any) -> None:
        if args.exc_type is SystemExit:
            return
        logger.critical(
            "Unhandled exception in thread %s",
            getattr(getattr(args, "thread", None), "name", "?"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = _sys_hook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_hook


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="project_agy",
        description="Project AGY — Unified Antigravity + Nevada + AgyDive + AgyPhone Daemon",
    )
    parser.add_argument("--port", type=int, default=None, help="Bridge server port (default: 8765)")
    parser.add_argument("--host", type=str, default=None, help="Bridge server bind host (default: 0.0.0.0)")
    parser.add_argument("--no-tray", action="store_true", help="Disable Windows system tray icon")
    parser.add_argument("--no-overlay", action="store_true", help="Disable AgyDive glass overlay HUD")
    parser.add_argument("--no-voice", action="store_true", help="Disable local mic/STT/TTS voice engine")
    parser.add_argument("--silent", action="store_true", help="Start Nevada in silent (HUD-only) mode")
    parser.add_argument("--edition", choices=["agy", "agystorm"], default=None, help="Edition profile (agy or CPU-only agystorm)")
    parser.add_argument("--wait-pid", type=int, default=0, help="Wait for previous daemon PID to exit before acquiring mutex")
    parser.add_argument("--check-update", action="store_true", help="Check GitHub for Project AGY updates and exit")
    parser.add_argument("--update", action="store_true", help="Download and apply the latest GitHub release and exit")
    parser.add_argument("--no-restart", action="store_true", help="Do not relaunch daemon after --update")
    parser.add_argument("--selftest", action="store_true", help="Run subsystem self-check and exit")
    parser.add_argument("--check-only", action="store_true", help="Validate config, models, imports and exit")
    return parser.parse_args(argv)


def _try_import_voice():
    from voice import UnifiedVoiceEngine, VoiceConfig  # type: ignore[import-not-found]
    return UnifiedVoiceEngine, VoiceConfig


def _try_import_agydive():
    from agydive import AgyDiveController  # type: ignore[import-not-found]
    return AgyDiveController


def _try_import_nevada():
    from nevada import NevadaController  # type: ignore[import-not-found]
    return NevadaController


def _try_import_bridge():
    from bridge import BridgeServer  # type: ignore[import-not-found]
    return BridgeServer


def _inspect_models(models_dir: Path) -> dict[str, Any]:
    tiny_model = models_dir / "tinyasr" / "en-ru-uk.tzf"
    tiny_vad = models_dir / "tinyasr" / "silero_vad_v5.onnx"
    gigaam_model = models_dir / "gigaam" / "model.int8.onnx"
    gigaam_tokens = models_dir / "gigaam" / "tokens.txt"
    piper_exe = models_dir / "piper" / "piper.exe"
    piper_dll = models_dir / "piper" / "espeak-ng.dll"
    vits_irina = models_dir / "vits-piper-ru_RU-irina-medium" / "ru_RU-irina-medium.onnx"
    vits_dmitri = models_dir / "vits-piper-ru_RU-dmitri-medium" / "ru_RU-dmitri-medium.onnx"
    return {
        "models_dir": str(models_dir),
        "tinyasr_ready": tiny_model.exists() and tiny_vad.exists(),
        "gigaam_ready": gigaam_model.exists() and gigaam_tokens.exists(),
        "piper_dir_ready": piper_exe.exists() or piper_dll.exists(),
        "vits_irina_ready": vits_irina.exists(),
        "vits_dmitri_ready": vits_dmitri.exists(),
    }


def _try_build_voice(cfg: config.ProjectAgyConfig, bus: events.EventBus, logger: Any) -> Any | None:
    try:
        UnifiedVoiceEngine, VoiceConfig = _try_import_voice()
    except Exception as exc:
        logger.warning("Voice module unavailable (%s); continuing without local voice", exc)
        return None
    try:
        lang_short = str(cfg.language or "ru").split("-")[0].strip().lower() or "ru"
        cpu_only = bool(getattr(cfg, "cpu_only", False))
        low_spec = bool(getattr(cfg, "low_spec", False))
        g_threads = int(getattr(cfg, "gigaam_threads", 0) or 0)
        vcfg_kwargs: dict[str, Any] = {
            "models_dir": str(cfg.models_dir),
            "stt_engine": cfg.stt_engine,
            "language": lang_short,
            "tts_provider": cfg.tts_provider,
            "voice": cfg.voice_name,
            "rate": cfg.voice_rate,
            "wake_enabled": cfg.wake_enabled,
            "wake_engine": getattr(cfg, "wake_engine", "tinyasr"),
            "wake_actors": tuple(getattr(cfg, "wake_actors", ("nevada",))),
            "silent": cfg.nevada_silent,
            "gaming_mode": cfg.gaming_mode,
            "whisper_device": "cpu" if cpu_only else "auto",
            "whisper_compute_type": "int8" if cpu_only else "auto",
            "beam_size_final": int(getattr(cfg, "whisper_beam_size", 5) or 5),
            "use_silero_gate": bool(getattr(cfg, "enable_silero_gate", True)),
            "adaptive_denoise": bool(getattr(cfg, "enable_denoiser", True)),
            "dual_pass_verify": not low_spec,
            "refine_wake_with_whisper": not low_spec,
            "assistant_name": str(getattr(cfg, "assistant_name", "Nevada") or "Nevada"),
        }
        if g_threads > 0:
            vcfg_kwargs["gigaam_threads"] = g_threads
        vcfg = VoiceConfig(**vcfg_kwargs)
        return UnifiedVoiceEngine(config=vcfg, event_bus=bus)
    except Exception:
        logger.exception("Failed to initialize UnifiedVoiceEngine")
        return None


def _try_build_agydive(
    cfg: config.ProjectAgyConfig,
    bus: events.EventBus,
    tracker: identity.IdentityTracker,
    voice: Any | None,
    overlay_enabled: bool,
    logger: Any,
    errors: dict[str, str] | None = None,
) -> Any | None:
    try:
        AgyDiveController = _try_import_agydive()
    except Exception as exc:
        msg = f"{type(exc).__name__}: {exc}"
        logger.exception("AgyDive module failed to import (%s); continuing without AgyDive", msg)
        if errors is not None:
            errors["agydive"] = msg
        return None
    try:
        ctrl = AgyDiveController(
            config=cfg,
            event_bus=bus,
            identity=tracker,
            voice=voice,
            overlay_enabled=overlay_enabled,
        )
        if hasattr(ctrl, "set_language"):
            ctrl.set_language(str(getattr(cfg, "uiLanguage", None) or getattr(cfg, "ui_language", "ru") or "ru"))
        return ctrl
    except Exception as exc:
        msg = f"{type(exc).__name__}: {exc}"
        logger.exception("Failed to initialize AgyDiveController (%s)", msg)
        if errors is not None:
            errors["agydive"] = msg
        return None


def _try_build_nevada(
    cfg: config.ProjectAgyConfig,
    bus: events.EventBus,
    tracker: identity.IdentityTracker,
    voice: Any | None,
    agydive: Any | None,
    chime_player: chimes.ChimePlayer,
    phone_callback: Any,
    logger: Any,
    errors: dict[str, str] | None = None,
) -> Any | None:
    try:
        NevadaController = _try_import_nevada()
    except Exception as exc:
        msg = f"{type(exc).__name__}: {exc}"
        logger.exception("Nevada module failed to import (%s); continuing without Nevada", msg)
        if errors is not None:
            errors["nevada"] = msg
        return None
    try:
        return NevadaController(
            config=cfg,
            event_bus=bus,
            identity=tracker,
            voice=voice,
            agydive=agydive,
            phone_callback=phone_callback,
            chimes=chime_player,
        )
    except Exception as exc:
        msg = f"{type(exc).__name__}: {exc}"
        logger.exception("Failed to initialize NevadaController (%s)", msg)
        if errors is not None:
            errors["nevada"] = msg
        return None


def _try_build_bridge(
    cfg: config.ProjectAgyConfig,
    bus: events.EventBus,
    tracker: identity.IdentityTracker,
    voice: Any | None,
    agydive: Any | None,
    nevada: Any | None,
    chime_player: chimes.ChimePlayer,
    logger: Any,
    on_restart: Any | None = None,
) -> Any | None:
    try:
        BridgeServer = _try_import_bridge()
    except Exception as exc:
        logger.warning("Bridge module unavailable (%s); continuing without HTTP/WS bridge", exc)
        return None
    try:
        return BridgeServer(
            config=cfg,
            event_bus=bus,
            identity=tracker,
            voice=voice,
            agydive=agydive,
            nevada=nevada,
            chimes=chime_player,
            on_restart=on_restart,
        )
    except Exception:
        logger.exception("Failed to initialize BridgeServer")
        return None


class ProjectAgyApp:
    """Orchestrates the entire single-process Project AGY runtime."""

    def __init__(
        self,
        *,
        cfg: config.ProjectAgyConfig | None = None,
        port: int | None = None,
        host: str | None = None,
        no_tray: bool = False,
        no_overlay: bool = False,
        no_voice: bool = False,
        silent: bool = False,
        edition: str | None = None,
        voice: Any | None = None,
        agydive: Any | None = None,
        nevada: Any | None = None,
        bridge: Any | None = None,
        tray: Any | None = None,
        write_runtime_file: bool = True,
        runtime_path: Path | None = None,
        console_log: bool = True,
        restart_launcher: Any | None = None,
    ) -> None:
        _ensure_stdio_for_pythonw()
        _enable_dpi_awareness()
        config.paths.ensure_dirs()
        self.logger = events.setup_logging(config.paths.LOGS_DIR, console=console_log)
        _install_crash_hooks(self.logger)
        self.cfg = cfg if cfg is not None else config.ProjectAgyConfig.load()
        if edition:
            self.cfg.apply_edition_profile(edition)
        try:
            from agydive.overlay.theme import set_overlay_theme
            set_overlay_theme(getattr(self.cfg, "theme", getattr(self.cfg, "edition", "agy")))
        except Exception:
            pass
        identity.set_assistant_name(getattr(self.cfg, "assistant_name", "Nevada"))
        if port is not None:
            self.cfg.port = int(port)
        if host is not None:
            self.cfg.host = str(host)
        if silent:
            self.cfg.nevadaSilent = True

        self.no_tray = bool(no_tray) or not self.cfg.tray_enabled
        self.no_overlay = bool(no_overlay) or not self.cfg.overlay_enabled
        self.no_voice = bool(no_voice)
        self.write_runtime_file = bool(write_runtime_file)
        self.runtime_path = runtime_path or config.paths.RUNTIME_PATH

        self.bus = events.EventBus(maxlen=500)
        self.identity = identity.IdentityTracker(
            event_bus=self.bus,
            initial_actor=self.cfg.active_actor or identity.Actor.NEVADA,
            silent=self.cfg.nevada_silent,
        )
        self.chimes = chimes.ChimePlayer(
            enabled=self.cfg.chimes_enabled,
            silent=self.cfg.nevada_silent,
        )

        # Injected components (tests can pass mocks directly!)
        self.voice = voice
        self.agydive = agydive
        self.nevada = nevada
        self.bridge = bridge
        self.tray = tray

        self._started_at: float = 0.0
        self._stop_event = threading.Event()
        self._restart_requested = False
        self._started = False
        self._state_lock = threading.RLock()
        self._last_level_emit = 0.0
        self._pending_wake_actor: tuple[str, float] | None = None
        self._sync_local = threading.local()
        self._runtime_refresh_thread: threading.Thread | None = None
        self._voice_queue: queue.Queue[str | None] = queue.Queue()
        self._voice_worker_thread: threading.Thread | None = None
        self._bare_nevada_lock = threading.Lock()
        self._bare_nevada_hits: deque[float] = deque(maxlen=10)
        self._last_wake_counted_ts: float = 0.0
        self._pending_wake_dedupe: bool = False
        self._restart_cooldown_until: float = 0.0
        self._restart_triggered: bool = False
        self._restart_launcher = restart_launcher
        self._subsystem_errors: dict[str, str] = {}
        self._exit_reason: str = "normal"
        self.load_monitor = load_monitor.AutoGamingMonitor(
            is_enabled_fn=lambda: bool(getattr(self.cfg, "autoGamingMode", True)),
            is_gaming_fn=lambda: bool(self.cfg.gaming_mode),
            set_gaming_fn=self._on_auto_gaming_change,
            get_threshold_fn=lambda: float(getattr(self.cfg, "autoGamingThreshold", 60) or 60),
            poll_interval_s=3.0,
            enter_hits=2,
            exit_hits=4,
            exit_margin_pct=15.0,
        )

    def _is_syncing_mode(self) -> bool:
        return getattr(self._sync_local, "depth", 0) > 0

    def _enter_sync_mode(self) -> None:
        self._sync_local.depth = getattr(self._sync_local, "depth", 0) + 1

    def _exit_sync_mode(self) -> None:
        self._sync_local.depth = max(0, getattr(self._sync_local, "depth", 1) - 1)

    @staticmethod
    def _call_phone_fn(fn: Any, message: str, actor: str, kwargs: dict[str, Any]) -> dict[str, Any]:
        try:
            sig = inspect.signature(fn)
            params = sig.parameters
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            if has_var_kw:
                return fn(message=message, actor=actor, **kwargs)
            call_kw: dict[str, Any] = {}
            if "message" in params:
                call_kw["message"] = message
            if "actor" in params:
                call_kw["actor"] = actor
            for k, v in kwargs.items():
                if k in params:
                    call_kw[k] = v
            if "message" in call_kw:
                return fn(**call_kw)
            return fn(message)
        except (ValueError, TypeError):
            return fn(message)

    def _phone_callback(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Forward Nevada/timer outbound call requests into BridgeServer."""
        if self.bridge is None:
            return {"ok": False, "error": "bridge_unavailable"}
        # Accept either (message, ...) or keyword args
        message = kwargs.pop("message", None)
        if message is None and args:
            message = str(args[0])
        message = str(message or "Напоминание от Project AGY")
        actor = str(kwargs.pop("actor", "nevada"))
        for attr in ("trigger_agent_call", "agent_call", "start_agent_call"):
            fn = getattr(self.bridge, attr, None)
            if callable(fn):
                return self._call_phone_fn(fn, message, actor, kwargs)
        call_mgr = getattr(self.bridge, "call_manager", None)
        if call_mgr is not None:
            for attr in ("start_agent_call", "agent_call"):
                fn = getattr(call_mgr, attr, None)
                if callable(fn):
                    return self._call_phone_fn(fn, message, actor, kwargs)
        return {"ok": False, "error": "call_api_unavailable"}

    def _wire_callbacks(self) -> None:
        # 1. Identity changes -> Tray + AgyDive HUD pill
        def _on_identity(topic: str, payload: dict[str, Any]) -> None:
            if self.tray is not None:
                try:
                    self.tray.update_from_identity(payload)
                except Exception:
                    self.logger.debug("Tray identity update error", exc_info=True)
            if self.agydive is not None and hasattr(self.agydive, "update_identity"):
                try:
                    self.agydive.update_identity(payload)
                except Exception:
                    self.logger.debug("AgyDive HUD identity update error", exc_info=True)

        self.bus.subscribe(_on_identity, topic="identity.changed")

        # 1b. Sync voice-initiated Nevada mode changes (silent/gaming) into config, chimes, AgyDive & tray
        def _on_nevada_silent(_topic: str, payload: dict[str, Any]) -> None:
            if self._is_syncing_mode() or "silent" not in payload:
                return
            eff = bool(payload["silent"])
            self._enter_sync_mode()
            try:
                self.cfg.update({"nevadaSilent": eff}, persist=True)
                self.chimes.set_silent(eff)
                if self.agydive is not None and hasattr(self.agydive, "set_silent"):
                    try:
                        self.agydive.set_silent(eff)
                    except Exception:
                        self.logger.debug("AgyDive set_silent failed", exc_info=True)
                if self.tray is not None:
                    self.tray.update_state(silent=eff)
            finally:
                self._exit_sync_mode()

        def _on_nevada_gaming(_topic: str, payload: dict[str, Any]) -> None:
            if self._is_syncing_mode() or "gaming_mode" not in payload:
                return
            eff = bool(payload["gaming_mode"])
            self._enter_sync_mode()
            try:
                self.load_monitor.notify_manual_override(eff)
                self.cfg.update({"gamingMode": eff}, persist=True)
                if self.tray is not None:
                    self.tray.update_state(gaming=eff)
            finally:
                self._exit_sync_mode()

        self.bus.subscribe(_on_nevada_silent, topic="nevada.silent")
        self.bus.subscribe(_on_nevada_gaming, topic="nevada.gaming")

        # 2. Voice callbacks -> Nevada / AgyDive / Chimes / Overlay
        if self.voice is not None:
            def _on_wake(result: Any = None) -> None:
                with self._bare_nevada_lock:
                    if self._restart_triggered:
                        return
                wake_actor = str(getattr(result, "actor", "") or "nevada").strip().lower()
                wake_cmd = str(getattr(result, "command", "") or "").strip()
                with self._state_lock:
                    self._pending_wake_actor = (wake_actor, time.monotonic())
                self.logger.info("Voice wake: actor=%s cmd=%r", wake_actor, wake_cmd)

                if wake_actor == "nevada":
                    # 1× Wake Word immediately stops Commentator mode (same UX as AgyDive).
                    if self._is_commentator_active():
                        self._stop_commentator(reason="voice_nevada_interrupt")
                    if not wake_cmd:
                        # Bare wake word ("Невада") counts as 1 hit (no trailing on_final duplicate).
                        if self._record_bare_nevada_hits(1, from_wake=True, expect_dup_final=False, source="wake"):
                            return
                    else:
                        # wake.py already stripped the 1st "Невада" into result.word,
                        # so "Невада, Невада, Невада" arrives as wake_cmd="Невада, Невада" (reps=2).
                        reps = self._count_nevada_repetitions(wake_cmd)
                        if reps > 0:
                            total_reps = 1 + reps
                            if total_reps >= 3:
                                if self._trigger_triple_nevada_restart(source="wake_phrase"):
                                    return
                            if self._record_bare_nevada_hits(total_reps, from_wake=True, expect_dup_final=True, source="wake_phrase"):
                                return
                        else:
                            self._reset_bare_nevada_hits()
                else:
                    self._reset_bare_nevada_hits()

                target_enum = (
                    identity.Actor.AGYDIVE
                    if wake_actor == "agydive"
                    else identity.Actor.ANTIGRAVITY
                    if wake_actor == "antigravity"
                    else identity.Actor.NEVADA
                )
                # Verified wake interrupts any currently playing TTS cleanly before chime.
                tts_obj = getattr(self.voice, "tts", None)
                is_audible = bool(
                    getattr(self.voice, "is_speaking", False)
                    or getattr(tts_obj, "is_speaking", False)
                )
                if is_audible and hasattr(self.voice, "stop_speaking"):
                    try:
                        self.voice.stop_speaking()
                    except Exception:
                        pass
                if not self.cfg.nevada_silent:
                    if hasattr(self.voice, "suppress_echo"):
                        try:
                            self.voice.suppress_echo(0.95)
                        except Exception:
                            pass
                    self.chimes.play("wake", silent=False)
                self.identity.set(
                    target_enum,
                    parent=None,
                    silent=self.cfg.nevada_silent,
                    source="voice",
                    state="listening" if not wake_cmd else "thinking",
                    task="Слушаю команду…" if not wake_cmd else "Выполняю голосовую команду…",
                )
                self.bus.emit("voice.wake", {"actor": wake_actor, "has_command": bool(wake_cmd)})

            def _on_listen_timeout() -> None:
                with self._state_lock:
                    self._pending_wake_actor = None
                self.logger.info("Voice listen window timed out; resetting identity to idle")
                snap = self.identity.snapshot()
                if snap.get("state") == "listening":
                    self.identity.set(
                        self.cfg.active_actor or identity.Actor.NEVADA,
                        parent=None,
                        silent=self.cfg.nevada_silent,
                        source="voice",
                        state="idle",
                        task="",
                    )

            def _on_speech_start() -> None:
                # Do NOT abort TTS on raw 60 ms energy onset (laptop speakers self-trigger echo barge-in).
                # Verified wake / non-echo speech / PTT / Stop interrupt TTS safely instead.
                if self._in_agydive_session() and hasattr(self.agydive, "on_voice_speech_start"):
                    try:
                        self.agydive.on_voice_speech_start()
                    except Exception:
                        pass
                self.bus.emit("voice.speech_start", {})

            def _on_partial(text: str) -> None:
                if self._in_agydive_session() and hasattr(self.agydive, "on_voice_partial"):
                    try:
                        self.agydive.on_voice_partial(str(text))
                    except Exception:
                        pass
                # Never emit raw heard STT text onto PC EventBus/dashboard (keep AgyPhone transcripts separate).
                self.bus.emit("voice.partial", {"active": bool(str(text or "").strip())})

            def _on_final(text: str) -> None:
                clean = str(text or "").strip()
                if not clean:
                    return
                self.logger.info("Voice command received: %r", clean)
                self.bus.emit("voice.final", {"received": True, "length": len(clean)})
                self._enqueue_voice_text(clean)

            def _on_level(level: float) -> None:
                if self._in_agydive_session() and hasattr(self.agydive, "on_voice_level"):
                    try:
                        self.agydive.on_voice_level(float(level))
                    except Exception:
                        pass
                # Throttle level events to avoid saturating the 500-event ring buffer.
                now = time.monotonic()
                if now - self._last_level_emit < 0.25:
                    return
                self._last_level_emit = now
                self.bus.emit("voice.level", {"level": float(level)})

            def _on_interrupt(abort_ms: float = 0.0) -> None:
                self.bus.emit("voice.interrupt", {"abort_ms": float(abort_ms)})
                # Stop speaking locally without killing active AgyDive/background tasks on a 60ms noise burst!
                if self.voice is not None and hasattr(self.voice, "stop_speaking"):
                    try:
                        self.voice.stop_speaking()
                    except Exception:
                        pass

            for setter_name, handler in (
                ("on_wake", _on_wake),
                ("on_listen_timeout", _on_listen_timeout),
                ("on_speech_start", _on_speech_start),
                ("on_partial", _on_partial),
                ("on_final", _on_final),
                ("on_level", _on_level),
                ("on_interrupt", _on_interrupt),
            ):
                attr = getattr(self.voice, setter_name, None)
                if callable(attr):
                    try:
                        # Support both callback-setter methods and assignable attributes.
                        attr(handler)
                    except TypeError:
                        setattr(self.voice, setter_name, handler)
                elif hasattr(self.voice, f"set_{setter_name}"):
                    getattr(self.voice, f"set_{setter_name}")(handler)
                elif hasattr(self.voice, setter_name):
                    try:
                        setattr(self.voice, setter_name, handler)
                    except Exception:
                        pass

        # 3. AgyDive HUD & full-session callbacks -> direct native AgyDive mode + Nevada exit
        if self.agydive is not None and hasattr(self.agydive, "set_session_callbacks"):
            try:
                self.agydive.set_session_callbacks(
                    on_enter=self._on_agydive_session_enter,
                    on_exit=self._on_agydive_session_exit,
                )
            except Exception:
                self.logger.debug("Could not wire AgyDive session callbacks", exc_info=True)
        if self.agydive is not None and hasattr(self.agydive, "set_hud_callbacks"):
            try:
                self.agydive.set_hud_callbacks(
                    on_submit=lambda text: self._handle_hud_submit(text),
                    on_toggle_silent=lambda s: self.set_silent(bool(s)),
                    on_stop=lambda: self.panic_stop(reason="hud_stop"),
                    on_mode_switch=lambda mode: self.switch_mode(
                        f"agydive_{mode}" if str(mode).lower() in ("auto", "guide", "action", "pause") else str(mode)
                    ),
                )
            except Exception:
                self.logger.debug("Could not wire AgyDive HUD callbacks", exc_info=True)

    def _in_agydive_session(self) -> bool:
        if self.agydive is None or not hasattr(self.agydive, "is_session_active"):
            return False
        try:
            return bool(self.agydive.is_session_active())
        except Exception:
            return False

    def _is_agydive_busy_or_watching(self) -> bool:
        if self.agydive is None:
            return False
        for attr in ("is_busy", "is_watching"):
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
                if isinstance(st, dict) and (st.get("busy") or st.get("watching")):
                    return True
            except Exception:
                pass
        return False

    def _match_nevada_interrupt(self, text: str) -> tuple[bool, str]:
        a_name = str(getattr(self.cfg, "assistant_name", "Nevada") or "Nevada")
        try:
            from voice.wake import match_nevada_interrupt  # type: ignore[import-not-found]

            res = match_nevada_interrupt(text, assistant_name=a_name)
            if isinstance(res, tuple) and len(res) == 2:
                return bool(res[0]), str(res[1] or "").strip()
        except Exception:
            pass
        # Fallback if voice.wake helper unavailable (e.g., isolated unit test).
        m = _NEV_FALLBACK_INTERRUPT_RE.match(str(text or "").strip())
        if m:
            tail = str(m.group(1) or "").strip(" ,.!?:;-–—")
            return True, tail
        return False, ""

    def _is_commentator_active(self) -> bool:
        if self.nevada is None:
            return False
        comm = getattr(self.nevada, "commentator", None)
        if comm is not None and getattr(comm, "enabled", False):
            return True
        fn = getattr(self.nevada, "commentator_status", None)
        if callable(fn):
            try:
                st = fn()
                if isinstance(st, dict) and st.get("enabled"):
                    return True
            except Exception:
                pass
        return False

    def _stop_commentator(self, reason: str = "voice_nevada_interrupt") -> None:
        if self.nevada is None:
            return
        self.logger.info("Stopping ScreenCommentator (%s)", reason)
        if hasattr(self.nevada, "set_commentator"):
            try:
                self.nevada.set_commentator(False)
            except Exception:
                self.logger.debug("set_commentator(False) failed", exc_info=True)
        if self.voice is not None and hasattr(self.voice, "stop_speaking"):
            try:
                self.voice.stop_speaking()
            except Exception:
                pass
        self.bus.emit("nevada.commentator", {"enabled": False, "reason": reason})

    def _exit_agydive_for_nevada(self) -> None:
        if self.agydive is None:
            return
        if self._in_agydive_session() and hasattr(self.agydive, "exit_session"):
            try:
                self.agydive.exit_session(reason="voice_nevada_interrupt")
                return
            except Exception:
                self.logger.debug("exit_session failed on Nevada interrupt", exc_info=True)
        if hasattr(self.agydive, "cancel"):
            try:
                self.agydive.cancel(reason="voice_nevada_interrupt")
            except Exception:
                self.logger.debug("cancel failed on Nevada interrupt", exc_info=True)

    def _on_agydive_session_enter(self, mode: str, silent: bool) -> None:
        self.logger.info("Entered full AgyDive mode (mode=%s silent=%s) — disabling wake gate", mode, silent)
        if self.voice is not None and hasattr(self.voice, "set_wake_enabled"):
            try:
                self.voice.set_wake_enabled(False)
            except Exception:
                pass
        if not silent:
            if self.voice is not None and hasattr(self.voice, "suppress_echo"):
                try:
                    self.voice.suppress_echo(0.55)
                except Exception:
                    pass
            self.chimes.play("wake", silent=False)

    def _on_agydive_session_exit(self, reason: str) -> None:
        self.logger.info("Exited full AgyDive mode (%s) — restoring wake gate=%s", reason, self.cfg.wake_enabled)
        if self.voice is not None and hasattr(self.voice, "set_wake_enabled"):
            try:
                self.voice.set_wake_enabled(self.cfg.wake_enabled)
            except Exception:
                pass
        if not self.cfg.nevada_silent and reason != "voice_nevada_interrupt":
            if self.voice is not None and hasattr(self.voice, "suppress_echo"):
                try:
                    self.voice.suppress_echo(0.55)
                except Exception:
                    pass
            self.chimes.play("done", silent=False)

    def _is_exit_dive(self, text: str, *, in_session: bool = False) -> bool:
        a_name = str(getattr(self.cfg, "assistant_name", "Nevada") or "Nevada")
        try:
            from nevada.router import is_exit_agydive_command

            return is_exit_agydive_command(text, in_session=in_session, assistant_name=a_name)
        except Exception:
            return False

    def _is_bare_nevada_wake(self, text: str) -> bool:
        a_name = str(getattr(self.cfg, "assistant_name", "Nevada") or "Nevada")
        try:
            from nevada.router import is_bare_nevada_wake

            return is_bare_nevada_wake(text, assistant_name=a_name)
        except Exception:
            return False

    def _count_nevada_repetitions(self, text: str) -> int:
        a_name = str(getattr(self.cfg, "assistant_name", "Nevada") or "Nevada")
        try:
            from voice.wake import count_nevada_repetitions  # type: ignore[import-not-found]

            return int(count_nevada_repetitions(text, assistant_name=a_name))
        except Exception:
            pass
        # Safe fallback matching utterances composed solely of Nevada wake tokens.
        cleaned = _NEV_PUNCT_RE.sub(" ", str(text or "")).strip()
        if not cleaned:
            return 0
        tokens = [t for t in cleaned.split() if t.lower() not in _NEV_FILLERS]
        if not tokens or not all(_NEV_TOKEN_RE.match(t) for t in tokens):
            return 0
        return len(tokens)

    def _reset_bare_nevada_hits(self) -> None:
        with self._bare_nevada_lock:
            self._bare_nevada_hits.clear()
            self._pending_wake_dedupe = False

    def _record_bare_nevada_hits(
        self,
        count: int,
        *,
        from_wake: bool = False,
        expect_dup_final: bool = False,
        source: str = "voice",
    ) -> bool:
        """Record bare 'Невада' hits in a rolling 15.0s window; trigger restart at 3+."""
        now = time.monotonic()
        should_restart = False
        with self._bare_nevada_lock:
            if now < self._restart_cooldown_until or self._restart_triggered:
                return False
            if (
                not from_wake
                and count < 3
                and self._pending_wake_dedupe
                and (now - self._last_wake_counted_ts) <= 2.2
            ):
                # Consume the single duplicate on_final emitted for the same wake_cmd utterance.
                self._pending_wake_dedupe = False
                return False
            cutoff = now - 15.0
            while self._bare_nevada_hits and self._bare_nevada_hits[0] < cutoff:
                self._bare_nevada_hits.popleft()
            for _ in range(max(1, count)):
                self._bare_nevada_hits.append(now)
            if from_wake:
                self._last_wake_counted_ts = now
                self._pending_wake_dedupe = bool(expect_dup_final)
            else:
                self._pending_wake_dedupe = False
            if len(self._bare_nevada_hits) >= 3:
                should_restart = True
        if should_restart:
            return self._trigger_triple_nevada_restart(source=source)
        return False

    def _ensure_voice_worker(self) -> None:
        with self._state_lock:
            if self._voice_worker_thread is not None and self._voice_worker_thread.is_alive():
                return
            t = threading.Thread(
                target=self._voice_worker_loop,
                name="project-agy-voice-worker",
                daemon=True,
            )
            self._voice_worker_thread = t
            t.start()

    def _voice_worker_loop(self) -> None:
        while True:
            item = self._voice_queue.get()
            if item is None:
                return
            try:
                self._handle_voice_text(item)
            except Exception:
                self.logger.exception("Unhandled error in voice turn worker")

    def _enqueue_voice_text(self, text: str) -> None:
        self._ensure_voice_worker()
        self._voice_queue.put(text)

    def _default_restart_launcher(self) -> None:
        is_storm = str(getattr(self.cfg, "edition", "agy") or "agy").strip().lower() == "agystorm"
        storm_vbs = PROJECT_ROOT / "Start Project AGYstorm.vbs"
        std_vbs = PROJECT_ROOT / "Start Project AGY.vbs"
        if sys.platform == "win32" and is_storm and storm_vbs.exists():
            cmd = ["wscript.exe", str(storm_vbs), "--wait-pid", str(os.getpid())]
        elif sys.platform == "win32" and std_vbs.exists():
            cmd = ["wscript.exe", str(std_vbs), "--wait-pid", str(os.getpid())]
            if is_storm:
                cmd.extend(["--edition", "agystorm"])
        else:
            cmd = [sys.executable, str(PROJECT_ROOT / "project_agy.py"), "--wait-pid", str(os.getpid())]
            if is_storm:
                cmd.extend(["--edition", "agystorm"])
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(cmd, cwd=str(PROJECT_ROOT), creationflags=flags, close_fds=True)

    def _trigger_triple_nevada_restart(self, *, source: str = "triple_nevada") -> bool:
        now = time.monotonic()
        with self._bare_nevada_lock:
            if now < self._restart_cooldown_until or self._restart_triggered:
                return False
            self._restart_triggered = True
            self._restart_cooldown_until = now + 20.0
            self._bare_nevada_hits.clear()

        self.logger.warning("Triple Nevada detected (%s) — restarting Project AGY!", source)
        self.bus.emit("system.restart", {"reason": "triple_nevada", "source": source})
        if self.voice is not None and hasattr(self.voice, "stop_speaking"):
            try:
                self.voice.stop_speaking()
            except Exception:
                self.logger.debug("stop_speaking failed before restart", exc_info=True)
        # Play restart chime synchronously so cue finishes before exit.
        self.chimes.play("restart", silent=self.cfg.nevada_silent, block=True)
        try:
            launcher = self._restart_launcher or self._default_restart_launcher
            launcher()
        except Exception:
            self.logger.exception("Failed spawning restarted Project AGY instance")
            with self._bare_nevada_lock:
                self._restart_triggered = False
                self._restart_cooldown_until = 0.0
            return False
        # Detached launcher spawns the new instance with --wait-pid; prevent main() spawning a duplicate.
        self._restart_requested = False
        self._stop_event.set()
        return True

    def _handle_voice_text(self, text: str) -> None:
        with self._bare_nevada_lock:
            if self._restart_triggered:
                return
        # Triple "Невада" restart check always runs FIRST (whether idle or inside AgyDive!).
        nev_reps = self._count_nevada_repetitions(text)
        if nev_reps >= 3:
            self._trigger_triple_nevada_restart(source="voice_phrase")
            return
        if nev_reps > 0:
            if self._record_bare_nevada_hits(nev_reps, from_wake=False, source="voice"):
                return
        else:
            self._reset_bare_nevada_hits()

        # Instant "Невада" / "Невада, <cmd>" interrupt while AgyDive OR Commentator is active!
        in_dive = self._in_agydive_session()
        dive_active = in_dive or self._is_agydive_busy_or_watching()
        comm_active = self._is_commentator_active()
        if dive_active or comm_active:
            matched, trailing = self._match_nevada_interrupt(text)
            if matched:
                with self._state_lock:
                    self._pending_wake_actor = None
                if dive_active:
                    self._exit_agydive_for_nevada()
                if comm_active:
                    self._stop_commentator(reason="voice_nevada_interrupt")
                if not trailing:
                    self.identity.set(
                        identity.Actor.NEVADA,
                        parent=None,
                        silent=self.cfg.nevada_silent,
                        source="voice",
                        state="listening",
                        task="Слушаю команду…",
                    )
                    if not self.cfg.nevada_silent:
                        if self.voice is not None and hasattr(self.voice, "suppress_echo"):
                            try:
                                self.voice.suppress_echo(0.95)
                            except Exception:
                                pass
                        self.chimes.play("wake", silent=False)
                    if self.voice is not None and hasattr(self.voice, "open_active_window"):
                        try:
                            self.voice.open_active_window(4.0)
                        except Exception:
                            self.logger.debug("open_active_window failed", exc_info=True)
                    return

                # Trailing command immediately runs through Nevada's arsenal!
                self.identity.set(
                    identity.Actor.NEVADA,
                    parent=None,
                    silent=self.cfg.nevada_silent,
                    source="voice",
                    state="thinking",
                    task="Выполняю голосовую команду…",
                )
                use_force: str | None = "nevada"
                try:
                    from nevada.router import explicitly_requests_agydive

                    if explicitly_requests_agydive(trailing):
                        use_force = None
                except Exception:
                    pass
                if self.nevada is not None and hasattr(self.nevada, "handle_command"):
                    try:
                        self.nevada.handle_command(trailing, source="voice", force_target=use_force)
                    except Exception:
                        self.logger.exception("Nevada failed handling interrupt command")
                return

        # Single/double bare "Невада" outside AgyDive: extend listen window instead of slow LLM reply!
        if nev_reps > 0 and not in_dive:
            self.identity.set(
                identity.Actor.NEVADA,
                parent=None,
                silent=self.cfg.nevada_silent,
                source="voice",
                state="listening",
                task="Слушаю команду…",
            )
            if not self.cfg.nevada_silent:
                if self.voice is not None and hasattr(self.voice, "suppress_echo"):
                    try:
                        self.voice.suppress_echo(0.55)
                    except Exception:
                        pass
                self.chimes.play("wake", silent=False)
            if self.voice is not None and hasattr(self.voice, "open_active_window"):
                try:
                    self.voice.open_active_window(4.0)
                except Exception:
                    self.logger.debug("open_active_window failed", exc_info=True)
            return

        # While in full AgyDive mode: behave identically to standalone AgyDive (direct submit + live steering!),
        # except Nevada exit phrases cleanly close AgyDive and return to Nevada.
        if in_dive:
            if self._is_exit_dive(text, in_session=True):
                if self.agydive is not None and hasattr(self.agydive, "exit_session"):
                    self.agydive.exit_session(reason="voice_close")
                return
            if self._is_bare_nevada_wake(text):
                self.logger.info("Ignoring bare Nevada wake utterance while in AgyDive session: %r", text)
                return
            if hasattr(self.agydive, "on_voice_final"):
                self.agydive.on_voice_final(text)
                return

        # Consume wake actor hint (TTL 10 s) so "Агидайв, ..." / "Antigravity, ..." route straight there!
        force_target: str | None = None
        with self._state_lock:
            pending_wake = self._pending_wake_actor
            self._pending_wake_actor = None
        if pending_wake is not None:
            w_actor, w_ts = pending_wake
            if (time.monotonic() - w_ts) <= 10.0 and w_actor in ("agydive", "antigravity"):
                force_target = w_actor
        elif str(self.cfg.active_actor or "").strip().lower() == "agydive":
            force_target = "agydive"

        # Route yes/no reply to pending AgyDive confirmation prompt first.
        if self.agydive is not None and hasattr(self.agydive, "answer_pending_ask"):
            try:
                if self.agydive.answer_pending_ask(text):
                    return
            except Exception:
                pass
        if self.nevada is not None and hasattr(self.nevada, "handle_command"):
            try:
                self.nevada.handle_command(text, source="voice", force_target=force_target)
            except Exception:
                self.logger.exception("Nevada failed handling voice command")
        elif self.agydive is not None and hasattr(self.agydive, "run_task"):
            try:
                self.agydive.run_task(
                    text,
                    mode=self.cfg.agydive_mode,
                    silent=self.cfg.nevada_silent,
                    source="voice",
                    parent=None,
                )
            except Exception:
                self.logger.exception("AgyDive failed handling voice command")

    def _handle_hud_submit(self, text: str) -> None:
        clean = str(text or "").strip()
        if not clean:
            return
        if self._in_agydive_session():
            if self._is_exit_dive(clean, in_session=True):
                if self.agydive is not None and hasattr(self.agydive, "exit_session"):
                    threading.Thread(
                        target=lambda: self.agydive.exit_session(reason="hud_close"),
                        name="project-agy-hud-exit",
                        daemon=True,
                    ).start()
                return
            if hasattr(self.agydive, "app") and hasattr(self.agydive.app, "submit"):
                self.agydive.app.submit(clean)
                return
        if self.nevada is not None and hasattr(self.nevada, "handle_command"):
            threading.Thread(
                target=lambda: self.nevada.handle_command(clean, source="hud"),
                name="project-agy-hud-turn",
                daemon=True,
            ).start()
        elif self.agydive is not None and hasattr(self.agydive, "run_task"):
            threading.Thread(
                target=lambda: self.agydive.run_task(
                    clean,
                    mode=self.cfg.agydive_mode,
                    silent=self.cfg.nevada_silent,
                    source="hud",
                    parent=None,
                ),
                name="project-agy-hud-dive",
                daemon=True,
            ).start()

    def _handle_config_change(self, cfg: config.ProjectAgyConfig, changed: list[str]) -> None:
        self.chimes.set_enabled(cfg.chimes_enabled)
        self.chimes.set_silent(cfg.nevada_silent)
        if self.voice is not None:
            for field_name, method in (
                ("sttEngine", "set_stt_engine"),
                ("ttsProvider", "set_tts_provider"),
                ("voiceName", "set_voice"),
                ("voiceRate", "set_rate"),
                ("nevadaSilent", "set_silent"),
                ("gamingMode", "set_gaming_mode"),
            ):
                if field_name in changed and hasattr(self.voice, method):
                    try:
                        getattr(self.voice, method)(getattr(cfg, field_name))
                    except Exception:
                        self.logger.debug("Voice config sync failed for %s", field_name, exc_info=True)
            if "wakeEnabled" in changed:
                if hasattr(self.voice, "set_wake_enabled"):
                    try:
                        self.voice.set_wake_enabled(bool(cfg.wake_enabled))
                    except Exception:
                        pass
                if hasattr(self.voice, "pause_wake"):
                    try:
                        self.voice.pause_wake(not cfg.wake_enabled)
                    except Exception:
                        pass
            if "assistantName" in changed and hasattr(self.voice, "set_assistant_name"):
                try:
                    self.voice.set_assistant_name(cfg.assistant_name)
                except Exception:
                    pass
        if self.nevada is not None:
            self._enter_sync_mode()
            try:
                if "assistantName" in changed and hasattr(self.nevada, "set_assistant_name"):
                    try:
                        self.nevada.set_assistant_name(cfg.assistant_name)
                    except Exception:
                        self.logger.debug("Nevada set_assistant_name failed", exc_info=True)
                if "nevadaSilent" in changed and hasattr(self.nevada, "set_silent"):
                    try:
                        self.nevada.set_silent(cfg.nevada_silent)
                    except Exception:
                        self.logger.debug("Nevada set_silent failed", exc_info=True)
                if "gamingMode" in changed and hasattr(self.nevada, "set_gaming_mode"):
                    try:
                        self.nevada.set_gaming_mode(cfg.gaming_mode)
                    except Exception:
                        self.logger.debug("Nevada set_gaming_mode failed", exc_info=True)
                if "uiLanguage" in changed and hasattr(self.nevada, "set_language"):
                    try:
                        self.nevada.set_language(str(getattr(cfg, "uiLanguage", None) or getattr(cfg, "ui_language", "ru") or "ru"))
                    except Exception:
                        self.logger.debug("Nevada set_language failed", exc_info=True)
            finally:
                self._exit_sync_mode()
        if self.agydive is not None:
            if "uiLanguage" in changed and hasattr(self.agydive, "set_language"):
                try:
                    self.agydive.set_language(str(getattr(cfg, "uiLanguage", None) or getattr(cfg, "ui_language", "ru") or "ru"))
                except Exception:
                    pass
            if "nevadaSilent" in changed and hasattr(self.agydive, "set_silent"):
                try:
                    self.agydive.set_silent(cfg.nevada_silent)
                except Exception:
                    self.logger.debug("AgyDive config sync failed for nevadaSilent", exc_info=True)
            if any(k in changed for k in ("diveModel", "diveDeepModel", "disableXhigh")) and hasattr(self.agydive, "set_models"):
                try:
                    d_primary = str(getattr(cfg, "dive_model", "") or "gemini-helium-low")
                    d_raw_deep = str(getattr(cfg, "dive_deep_model", "") or "").strip()
                    d_deep = "" if (d_raw_deep.lower() in ("", "off", "none") or getattr(cfg, "disable_xhigh", False)) else d_raw_deep
                    self.agydive.set_models(d_primary, d_deep)
                except Exception:
                    self.logger.debug("AgyDive config sync failed for models", exc_info=True)
        if self.tray is not None:
            self.tray.update_state(
                silent=cfg.nevada_silent,
                gaming=cfg.gaming_mode,
                wake_enabled=cfg.wake_enabled,
                overlay_enabled=cfg.overlay_enabled,
                agydive_mode=cfg.agydive_mode,
            )
        self.bus.emit("config.changed", {"fields": changed})

    def set_silent(self, silent: bool) -> None:
        eff = bool(silent)
        self.cfg.update({"nevadaSilent": eff}, persist=True)
        self.chimes.set_silent(eff)
        if self.voice is not None and hasattr(self.voice, "set_silent"):
            try:
                self.voice.set_silent(eff)
            except Exception:
                pass
        if self.nevada is not None and hasattr(self.nevada, "set_silent"):
            try:
                self.nevada.set_silent(eff)
            except Exception:
                pass
        if self.agydive is not None and hasattr(self.agydive, "set_silent"):
            try:
                self.agydive.set_silent(eff)
            except Exception:
                pass
        self.identity.update(silent=eff)
        if self.tray is not None:
            self.tray.update_state(silent=eff)
        if eff:
            self.chimes.play("silent_tick", force=True)

    def _on_auto_gaming_change(self, enabled: bool, meta: dict[str, Any]) -> None:
        self.set_gaming_mode(enabled, _auto=True, _meta=meta)

    def set_gaming_mode(
        self,
        enabled: bool,
        *,
        _auto: bool = False,
        _meta: dict[str, Any] | None = None,
    ) -> None:
        eff = bool(enabled)
        if not _auto and hasattr(self, "load_monitor") and self.load_monitor is not None:
            self.load_monitor.notify_manual_override(eff)
        self._enter_sync_mode()
        try:
            if _auto and hasattr(self.cfg, "set_transient_gaming_mode"):
                self.cfg.set_transient_gaming_mode(eff)
            else:
                self.cfg.update({"gamingMode": eff}, persist=not _auto)
            if self.voice is not None and hasattr(self.voice, "set_gaming_mode"):
                try:
                    self.voice.set_gaming_mode(eff)
                except Exception:
                    self.logger.debug("Voice set_gaming_mode failed", exc_info=True)
            if self.nevada is not None and hasattr(self.nevada, "set_gaming_mode"):
                try:
                    self.nevada.set_gaming_mode(eff)
                except Exception:
                    self.logger.debug("Nevada set_gaming_mode failed", exc_info=True)
            if self.tray is not None:
                self.tray.update_state(gaming=eff)
        finally:
            self._exit_sync_mode()
        payload: dict[str, Any] = {"enabled": eff, "auto": bool(_auto)}
        if _meta:
            payload.update(_meta)
        self.bus.emit("mode.gaming", payload)
        if _auto:
            self.bus.emit("mode.auto_gaming", payload)

    def switch_mode(self, mode: str) -> None:
        norm = str(mode or "").strip().lower()
        if norm in ("antigravity", "nevada", "nevada_voice", "nevada_silent") and self._in_agydive_session():
            if self.agydive is not None and hasattr(self.agydive, "exit_session"):
                try:
                    self.agydive.exit_session(reason="mode_switch")
                except Exception:
                    self.logger.debug("Could not exit AgyDive session on mode switch", exc_info=True)
        if norm == "antigravity":
            self.cfg.update({"activeActor": "antigravity"}, persist=True)
            self.identity.set(
                identity.Actor.ANTIGRAVITY,
                silent=self.cfg.nevada_silent,
                source="tray",
                state="idle",
                task="",
            )
            self.chimes.play("antigravity", silent=self.cfg.nevada_silent)
        elif norm in ("nevada", "nevada_voice"):
            self.cfg.update({"activeActor": "nevada", "nevadaSilent": False}, persist=True)
            self.set_silent(False)
            self.identity.set(identity.Actor.NEVADA, silent=False, source="tray", state="idle", task="")
            self.chimes.play("nevada")
        elif norm == "nevada_silent":
            self.cfg.update({"activeActor": "nevada", "nevadaSilent": True}, persist=True)
            self.set_silent(True)
            self.identity.set(identity.Actor.NEVADA, silent=True, source="tray", state="idle", task="")
        elif norm == "agydive_guide":
            self.cfg.update({"activeActor": "agydive", "agydiveMode": "guide"}, persist=True)
            self.identity.set(identity.Actor.AGYDIVE, silent=self.cfg.nevada_silent, source="tray", state="idle", task="Guide mode")
            self.chimes.play("agydive", silent=self.cfg.nevada_silent)
        elif norm in ("agydive", "agydive_auto"):
            self.cfg.update({"activeActor": "agydive", "agydiveMode": "auto"}, persist=True)
            self.identity.set(identity.Actor.AGYDIVE, silent=self.cfg.nevada_silent, source="tray", state="idle", task="Auto mode")
            self.chimes.play("agydive", silent=self.cfg.nevada_silent)
        if self.tray is not None:
            self.tray.update_state(agydive_mode=self.cfg.agydive_mode)
        self.bus.emit("mode.switched", {"mode": norm})

    def panic_stop(self, reason: str = "panic") -> None:
        self.logger.warning("Panic stop triggered (%s)", reason)
        # Preserve ScreenCommentator on voice_interrupt (only stop on explicit off, hud_stop, tray_panic, or shutdown).
        if reason != "voice_interrupt" and self.nevada is not None and hasattr(self.nevada, "set_commentator"):
            try:
                self.nevada.set_commentator(False)
            except Exception:
                pass
        if self.voice is not None and hasattr(self.voice, "stop_speaking"):
            try:
                self.voice.stop_speaking()
            except Exception:
                pass
        if self.agydive is not None and hasattr(self.agydive, "cancel"):
            try:
                self.agydive.cancel(reason=reason)
            except Exception:
                pass
        self.identity.set(
            self.cfg.active_actor,
            parent=None,
            silent=self.cfg.nevada_silent,
            source="system",
            state="idle",
            task="",
            step=0,
            total_steps=0,
        )
        self.bus.emit("system.panic_stop", {"reason": reason})

    def _on_tray_action(self, action: str) -> None:
        if action == "open_control_center":
            webbrowser.open(f"http://127.0.0.1:{self.cfg.port}/")
        elif action == "mode_antigravity":
            self.switch_mode("antigravity")
        elif action == "mode_nevada_voice":
            self.switch_mode("nevada_voice")
        elif action == "mode_nevada_silent":
            self.switch_mode("nevada_silent")
        elif action == "mode_agydive_guide":
            self.switch_mode("agydive_guide")
        elif action == "mode_agydive_auto":
            self.switch_mode("agydive_auto")
        elif action == "toggle_wake":
            new_val = not self.cfg.wake_enabled
            self.cfg.update({"wakeEnabled": new_val}, persist=True)
            if self.voice is not None:
                if hasattr(self.voice, "set_wake_enabled"):
                    try:
                        self.voice.set_wake_enabled(bool(new_val))
                    except Exception:
                        pass
                if hasattr(self.voice, "pause_wake"):
                    try:
                        self.voice.pause_wake(not new_val)
                    except Exception:
                        pass
            if self.tray is not None:
                self.tray.update_state(wake_enabled=new_val)
        elif action == "toggle_gaming":
            self.set_gaming_mode(not self.cfg.gaming_mode)
        elif action == "toggle_overlay":
            new_val = not self.cfg.overlay_enabled
            self.cfg.update({"overlayEnabled": new_val}, persist=True)
            if self.agydive is not None and hasattr(self.agydive, "set_overlay_visible"):
                try:
                    self.agydive.set_overlay_visible(new_val)
                except Exception:
                    pass
            if self.tray is not None:
                self.tray.update_state(overlay_enabled=new_val)
        elif action == "test_call":
            self._phone_callback(message="Тестовый звонок из Project AGY! Всё работает.", actor="nevada")
        elif action == "panic_stop":
            self.panic_stop(reason="tray_panic")
        elif action == "restart":
            self.request_restart("tray_restart")
        elif action == "exit":
            self._stop_event.set()

    def request_restart(self, reason: str = "restart") -> None:
        self._exit_reason = reason
        self._restart_requested = True
        self._stop_event.set()

    def health(self) -> dict[str, Any]:
        voice_h: dict[str, Any] = {"enabled": False}
        if self.voice is not None and hasattr(self.voice, "health"):
            try:
                voice_h = self.voice.health()
            except Exception as exc:
                voice_h = {"enabled": True, "error": str(exc)}
        dive_h: dict[str, Any] = {"enabled": False}
        if self.agydive is not None and hasattr(self.agydive, "status"):
            try:
                dive_h = self.agydive.status()
            except Exception as exc:
                dive_h = {"enabled": True, "error": str(exc)}
        nev_h: dict[str, Any] = {"enabled": False}
        if self.nevada is not None and hasattr(self.nevada, "status"):
            try:
                nev_h = self.nevada.status()
            except Exception as exc:
                nev_h = {"enabled": True, "error": str(exc)}
        return {
            "version": __version__,
            "pid": os.getpid(),
            "uptime_s": round(max(0.0, time.time() - self._started_at), 1) if self._started_at else 0.0,
            "identity": self.identity.snapshot(),
            "models": _inspect_models(self.cfg.models_dir),
            "voice": voice_h,
            "agydive": dive_h,
            "nevada": nev_h,
            "load": self.load_monitor.status() if hasattr(self, "load_monitor") else {},
            "bridge_running": self.bridge is not None,
            "tray_running": self.tray is not None,
            "subsystemErrors": dict(self._subsystem_errors),
        }

    def start(self) -> None:
        if self._started:
            return
        self._started_at = time.time()
        self.logger.info("Starting Project AGY v%s on %s:%s", __version__, self.cfg.host, self.cfg.port)

        # Build missing subsystems lazily & gracefully
        if self.voice is None and not self.no_voice:
            self.voice = _try_build_voice(self.cfg, self.bus, self.logger)
        if self.agydive is None:
            self.agydive = _try_build_agydive(
                self.cfg, self.bus, self.identity, self.voice, not self.no_overlay, self.logger, self._subsystem_errors
            )
        if self.nevada is None:
            self.nevada = _try_build_nevada(
                self.cfg,
                self.bus,
                self.identity,
                self.voice,
                self.agydive,
                self.chimes,
                self._phone_callback,
                self.logger,
                self._subsystem_errors,
            )
        if self.bridge is None:
            self.bridge = _try_build_bridge(
                self.cfg,
                self.bus,
                self.identity,
                self.voice,
                self.agydive,
                self.nevada,
                self.chimes,
                self.logger,
                on_restart=self.request_restart,
            )
        if self.bridge is not None:
            try:
                setattr(self.bridge, "subsystem_errors", self._subsystem_errors)
            except Exception:
                pass

        self._wire_callbacks()

        # Start subsystems
        for name, comp in (
            ("voice", self.voice),
            ("agydive", self.agydive),
            ("nevada", self.nevada),
            ("bridge", self.bridge),
        ):
            if comp is not None and hasattr(comp, "start"):
                try:
                    comp.start()
                except Exception:
                    self.logger.exception("Subsystem %s failed to start", name)

        if self.tray is None and not self.no_tray:
            try:
                from core.tray import TrayIcon

                self.tray = TrayIcon(
                    on_action=self._on_tray_action,
                    get_state=lambda: {
                        "actor": self.identity.snapshot().get("actor", "nevada"),
                        "silent": self.cfg.nevada_silent,
                        "gaming": self.cfg.gaming_mode,
                        "wake_enabled": self.cfg.wake_enabled,
                        "overlay_enabled": self.cfg.overlay_enabled,
                        "agydive_mode": self.cfg.agydive_mode,
                        "chain_label": self.identity.snapshot().get("chain_label", "NEVADA"),
                        "state": self.identity.snapshot().get("state", "idle"),
                    },
                )
                self.tray.update_from_identity(self.identity.snapshot())
                self.tray.update_state(
                    gaming=self.cfg.gaming_mode,
                    wake_enabled=self.cfg.wake_enabled,
                    overlay_enabled=self.cfg.overlay_enabled,
                    agydive_mode=self.cfg.agydive_mode,
                )
                self.tray.start()
            except Exception:
                self.logger.exception("Failed starting system tray icon")
                self.tray = None

        self.cfg.start_watcher(self._handle_config_change, poll_interval=1.5)
        self.load_monitor.start()

        if self.write_runtime_file:
            self._write_runtime_snapshot()

            def _refresh_runtime_loop() -> None:
                while not self._stop_event.wait(30.0):
                    if not self._started:
                        break
                    try:
                        self._write_runtime_snapshot()
                    except Exception:
                        self.logger.debug("runtime.json refresh failed", exc_info=True)

            self._runtime_refresh_thread = threading.Thread(
                target=_refresh_runtime_loop,
                name="project-agy-runtime-refresh",
                daemon=True,
            )
            self._runtime_refresh_thread.start()

        self._started = True
        self.bus.emit("system.started", {"version": __version__, "port": self.cfg.port})

    def _write_runtime_snapshot(self) -> None:
        state.write_runtime(
            self.runtime_path,
            port=self.cfg.port,
            host=self.cfg.host,
            version=__version__,
            started_at=self._started_at,
            health=self.health(),
            status="running",
        )

    def stop(self) -> None:
        if not self._started:
            return
        self.logger.info("Stopping Project AGY...")
        self._stop_event.set()
        if self._runtime_refresh_thread is not None and self._runtime_refresh_thread.is_alive():
            self._runtime_refresh_thread.join(timeout=1.0)
        self._runtime_refresh_thread = None
        if self._voice_worker_thread is not None and self._voice_worker_thread.is_alive():
            self._voice_queue.put(None)
            self._voice_worker_thread.join(timeout=1.0)
        self._voice_worker_thread = None
        self.load_monitor.stop()
        self.cfg.stop_watcher()

        for name, comp in (
            ("tray", self.tray),
            ("bridge", self.bridge),
            ("nevada", self.nevada),
            ("agydive", self.agydive),
            ("voice", self.voice),
        ):
            if comp is not None and hasattr(comp, "stop"):
                try:
                    comp.stop()
                except Exception:
                    self.logger.debug("Error stopping %s", name, exc_info=True)

        if self.write_runtime_file:
            state.clear_runtime(self.runtime_path, only_if_pid=os.getpid())

        self._started = False
        self.bus.emit("system.stopped", {})

    def run_forever(self) -> bool:
        """Start app and block until SIGINT/SIGTERM/tray exit.

        Returns ``True`` if a restart was requested.
        """
        self.start()

        def _handle_sig(signum: int, _frame: Any) -> None:
            self._exit_reason = f"signal_{signum}"
            self.logger.warning("Received signal %s (pid=%d); shutting down", signum, os.getpid())
            self._stop_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _handle_sig)
            except Exception:
                pass

        try:
            self._stop_event.wait()
        except KeyboardInterrupt:
            pass
        finally:
            self.logger.info("Project AGY exiting (pid=%d, reason=%s, restart=%s)", os.getpid(), self._exit_reason, self._restart_requested)
            self.stop()

        return self._restart_requested


def run_check_only(args: argparse.Namespace) -> int:
    """Validate core config, models, and optional sibling imports without starting daemon."""
    import json

    config.paths.ensure_dirs()
    events.setup_logging(config.paths.LOGS_DIR, console=False)
    cfg = config.ProjectAgyConfig.load()
    if getattr(args, "edition", None):
        cfg.apply_edition_profile(args.edition)
    if args.port is not None:
        cfg.port = int(args.port)
    if args.host is not None:
        cfg.host = str(args.host)

    # Probe sibling module availability safely (no heavy instantiation)
    modules: dict[str, str] = {}
    for mod_name in ("voice", "agydive", "nevada", "bridge"):
        try:
            __import__(mod_name)
            modules[mod_name] = "ok"
        except Exception as exc:
            modules[mod_name] = f"missing_or_error: {type(exc).__name__}: {exc}"

    # Load mcp/project_agy_mcp.py via spec_from_file_location so local mcp/ never shadows PyPI mcp
    mcp_file = PROJECT_ROOT / "mcp" / "project_agy_mcp.py"
    if not mcp_file.exists():
        modules["mcp.project_agy_mcp"] = "missing_or_error: FileNotFoundError"
    else:
        try:
            import importlib.util

            spec = importlib.util.spec_from_file_location("project_agy_mcp_check", str(mcp_file))
            if spec is None or spec.loader is None:
                raise ImportError(f"Could not build module spec for {mcp_file}")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            modules["mcp.project_agy_mcp"] = "ok"
        except Exception as exc:
            modules["mcp.project_agy_mcp"] = f"missing_or_error: {type(exc).__name__}: {exc}"

    probe_mutex = state.SingleInstanceMutex()
    already_running = not probe_mutex.acquire()
    if not already_running:
        probe_mutex.release()

    report = {
        "ok": True,
        "version": __version__,
        "python": sys.version,
        "config_path": str(config.paths.CONFIG_PATH),
        "port": cfg.port,
        "edition": getattr(cfg, "edition", "agy"),
        "theme": getattr(cfg, "theme", "agy"),
        "disable_xhigh": bool(getattr(cfg, "disableXhigh", False)),
        "voice_model": cfg.voice_model,
        "chat_model": cfg.chat_model,
        "stt_engine": cfg.stt_engine,
        "tts_provider": cfg.tts_provider,
        "voice_name": cfg.voice_name,
        "voice_rate": cfg.voice_rate,
        "already_running_mutex": already_running,
        "models": _inspect_models(cfg.models_dir),
        "modules": modules,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def run_selftest(args: argparse.Namespace) -> int:
    """Run a quick core self-test with synthetic mocks (no side effects)."""
    import json

    cfg = config.ProjectAgyConfig.load(create_if_missing=False)
    bus = events.EventBus(maxlen=50)
    tracker = identity.IdentityTracker(event_bus=bus, initial_actor="nevada", silent=True)
    with tracker.scope("agydive", parent="nevada", silent=True, source="phone", task="test"):
        snap = tracker.snapshot()
        assert snap["chain_label"] == "PHONE → AGYQUICKTASK → AGYDIVE", snap
    assert tracker.snapshot()["actor"] == "nevada"
    pcm = chimes.synthesize_cue_pcm16("wake")
    assert len(pcm) > 100
    models_info = _inspect_models(cfg.models_dir)
    print(
        json.dumps(
            {
                "ok": True,
                "version": __version__,
                "chain_check": snap["chain_label"],
                "chime_pcm_bytes": len(pcm),
                "models": models_info,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _wait_for_pid_exit(pid: int, timeout_s: float = 10.0) -> bool:
    """Wait until ``pid`` exits (used by --wait-pid during triple-Nevada restart)."""
    target = int(pid or 0)
    if target <= 0 or target == os.getpid():
        return True
    deadline = time.monotonic() + max(0.5, float(timeout_s))
    while time.monotonic() < deadline:
        if not state.is_pid_running(target):
            return True
        time.sleep(0.15)
    return not state.is_pid_running(target)


def run_check_update(args: argparse.Namespace) -> int:
    import json
    from core import updater as _upd

    cfg = config.ProjectAgyConfig.load(create_if_missing=False)
    edition = args.edition or cfg.edition or "agy"
    info = _upd.check_for_update(
        repo=cfg.updateRepo or _upd.DEFAULT_REPO,
        current_version=__version__,
        token=cfg.updateGithubToken or "",
        edition=edition,
        root_dir=PROJECT_ROOT,
    )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info.get("ok") else 1


def run_cli_update(args: argparse.Namespace) -> int:
    from core import updater as _upd

    cfg = config.ProjectAgyConfig.load(create_if_missing=False)
    edition = args.edition or cfg.edition or "agy"
    repo = cfg.updateRepo or _upd.DEFAULT_REPO
    print(f"Checking {repo} (current: v{__version__}, edition: {edition})...")
    info = _upd.check_for_update(
        repo=repo,
        current_version=__version__,
        token=cfg.updateGithubToken or "",
        edition=edition,
        root_dir=PROJECT_ROOT,
    )
    if not info.get("ok"):
        print(f"[ERROR] {info.get('error', 'Update check failed')}")
        return 1
    if not info.get("updateAvailable"):
        print(f"[OK] Project AGY v{__version__} is already up to date.")
        return 0
    print(f"Updating v{__version__} -> v{info.get('latestVersion')} ({info.get('method')})...")
    res = _upd.apply_update(
        root_dir=PROJECT_ROOT,
        repo=repo,
        current_version=__version__,
        token=cfg.updateGithubToken or "",
        edition=edition,
        sync_deps=True,
        sync_console=True,
    )
    if not res.get("ok"):
        print(f"[ERROR] {res.get('error', 'Update failed')}")
        return 1
    print(
        f"[OK] Updated to v{res.get('updatedVersion')} "
        f"(files: {res.get('filesUpdated', 0)}, consoleSynced: {res.get('agyConsoleSynced', False)}, "
        f"depsSynced: {res.get('depsSynced', False)})."
    )
    for w in res.get("warnings") or []:
        print(f"[WARN] {w}")
    if not args.no_restart:
        r = _upd.schedule_daemon_restart(PROJECT_ROOT, edition=edition)
        if r.get("ok"):
            print(f"[OK] Relaunched Project AGY (pid={r.get('pid')}).")
        else:
            print(f"[WARN] Auto-restart failed: {r.get('error')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    _ensure_stdio_for_pythonw()
    _enable_dpi_awareness()
    args = parse_args(argv)
    if args.check_update:
        return run_check_update(args)
    if args.update:
        return run_cli_update(args)
    if args.check_only:
        return run_check_only(args)
    if args.selftest:
        return run_selftest(args)

    if getattr(args, "wait_pid", 0):
        _wait_for_pid_exit(args.wait_pid, timeout_s=10.0)

    # CRITICAL: Acquire single-instance mutex FIRST before loading heavy libs!
    mutex = state.SingleInstanceMutex()
    if not mutex.acquire():
        sys.stderr.write("Project AGY is already running (mutex locked).\n")
        return 0

    restart = False
    try:
        app = ProjectAgyApp(
            port=args.port,
            host=args.host,
            no_tray=args.no_tray,
            no_overlay=args.no_overlay,
            no_voice=args.no_voice,
            silent=args.silent,
            edition=args.edition,
        )
        restart = app.run_forever()
    finally:
        mutex.release()

    if restart:
        cmd = [sys.executable, str(PROJECT_ROOT / "project_agy.py")]
        for flag, val in (
            ("--port", args.port),
            ("--host", args.host),
            ("--edition", args.edition),
        ):
            if val is not None:
                cmd.extend([flag, str(val)])
        for enabled, flag in (
            (args.no_tray, "--no-tray"),
            (args.no_overlay, "--no-overlay"),
            (args.no_voice, "--no-voice"),
            (args.silent, "--silent"),
        ):
            if enabled:
                cmd.append(flag)
        subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),
            close_fds=True,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
