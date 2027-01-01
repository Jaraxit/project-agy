"""Unified in-process Project AGY voice engine facade.

Combines:
- Zero-VRAM GigaAM v3 CPU always-on wake-word gating & gaming-mode fallback
- Whisper `large-v3-turbo-ct2` (`int8_float16`) CUDA active commands, streaming partials, and Phone WAV API
- Smart `WakeWordDetector` with false-positive guard & clean span stripping
- 3-tier `UnifiedTTS` (`local_piper` -> `edge` -> `sapi`) with `<5 ms` barge-in abort
- Bluetooth hot-swap `MicStreamer` watchdog & thread-safe GPU/PortAudio arbitration
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import logging
import os
import re
import threading
import time
from typing import Any, Callable

import numpy as np

from .audio_utils import (
    DEFAULT_HOTWORDS,
    DEFAULT_INITIAL_PROMPT,
    discover_cached_models,
    discover_denoiser_asset,
    discover_gigaam_assets,
    discover_local_piper_assets,
    discover_silero_vad_asset,
    discover_tinyasr_assets,
    normalize_for_diff,
    resample_audio,
    wav_bytes_to_float32,
)
from .personal_vocab import PersonalVocab, get_personal_vocab
from .stt_unified import (
    STT_GPU_LOCK,
    EnergyVAD,
    GigaAMStt,
    MicStreamer,
    SileroSpeechGate,
    TinyASRStt,
    TranscriptionResult,
    VADConfig,
    WhisperTurboStt,
)
from .tts_unified import TTSConfig, UnifiedTTS
from .wake import WakeResult, WakeWordDetector

log = logging.getLogger("project_agy.voice")


@dataclass(slots=True)
class VoiceConfig:
    models_dir: str | None = None
    # STT routing
    stt_engine: str = "tinyasr"  # "tinyasr" (default CPU EN/RU/UK) | "smart" (large-v3 fp16 + GigaAM) | "whisper_large_v3" | "whisper_turbo" | "gigaam"
    language: str = "ru"  # "ru" | "auto" (ru/uk/en) | "en" | "uk"
    whisper_device: str = "auto"  # "auto" | "cuda" | "cpu"
    whisper_compute_type: str = "auto"
    beam_size_final: int = 5
    initial_prompt: str = DEFAULT_INITIAL_PROMPT
    hotwords: str = DEFAULT_HOTWORDS
    gaming_mode: bool = False
    unload_whisper_on_gaming: bool = True
    refine_wake_with_whisper: bool = True
    use_silero_gate: bool = True
    adaptive_denoise: bool = True
    dual_pass_verify: bool = True
    prefer_wasapi: bool = True
    # Live VAD / streaming
    mode: str = "vad"  # "vad" | "ptt"
    sample_rate: int = 16000
    frame_ms: int = 30
    first_partial_ms: float = 380.0
    partial_interval_ms: float = 560.0
    min_partial_audio_ms: float = 360.0
    end_silence_ms: float = 950.0
    wake_end_silence_ms: float = 340.0
    pre_roll_ms: float = 520.0
    min_speech_ms: float = 160.0
    energy_threshold: float = 0.007
    max_utterance_s: float = 24.0
    barge_in_guard: bool = True
    energy_barge_in: bool = False  # Disabled by default: laptop speakers trigger false self-barge-in without AEC
    barge_in_multiplier: float = 2.0
    post_tts_echo_guard_s: float = 1.1
    # Wake word & personal vocab
    wake_enabled: bool = True
    wake_engine: str = "tinyasr"  # "tinyasr" (default CPU EN/RU/UK) | "whisper" (CUDA + GigaAM verify) | "gigaam" (CPU RU)
    wake_cooldown_s: float = 2.0
    wake_min_duration_s: float = 0.38
    wake_max_no_speech_prob: float = 0.45
    wake_min_avg_logprob: float = -1.05
    wake_actors: tuple[str, ...] = ("nevada",)
    extra_wake_words: dict[str, list[str]] | None = None
    assistant_name: str = "Nevada"
    personal_vocab_path: str | None = None
    active_listen_timeout_s: float = 9.0
    # TTS (default: offline Silero TTS v5_ru 'baya' — fast ~350ms CPU, zero timeouts)
    tts_provider: str = "silero"  # "auto" | "silero" | "local_piper" | "sapi"
    voice: str = "baya"
    rate: str = "+0%"
    silent: bool = False
    tts_volume: float = 0.9
    tts_max_chars: int = 240
    # Devices & recovery
    input_device: int | str | None = None
    output_device: int | str | None = None
    mic_watchdog_enabled: bool = True
    gigaam_threads: int = field(default_factory=lambda: min(6, max(2, os.cpu_count() or 4)))


class UnifiedVoiceEngine:
    """In-process unified STT/VAD/Wake/TTS engine shared by Nevada, AgyDive, and Phone."""

    def __init__(
        self,
        config: VoiceConfig | None = None,
        *,
        event_bus: Any = None,
        on_wake: Callable[[WakeResult], None] | None = None,
        on_speech_start: Callable[[], None] | None = None,
        on_partial: Callable[[str], None] | None = None,
        on_final: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_interrupt: Callable[[float], None] | None = None,
    ) -> None:
        self.config = config or VoiceConfig()
        self._event_bus = event_bus
        self._stt_engine: str = self._normalize_stt_engine(self.config.stt_engine)
        self._gaming_mode: bool = bool(self.config.gaming_mode)
        self._wake_enabled: bool = bool(self.config.wake_enabled)
        self._wake_paused: bool = False
        self._mode: str = self.config.mode if self.config.mode in ("vad", "ptt") else "vad"
        self._muted: bool = False
        self._active_listen_until: float = 0.0
        self._echo_suppress_until: float = 0.0
        self._gpu_lock = STT_GPU_LOCK
        self._state_lock = threading.Lock()

        # Callbacks
        self._cb_wake = on_wake
        self._cb_speech_start = on_speech_start
        self._cb_partial = on_partial
        self._cb_final = on_final
        self._cb_level = on_level
        self._cb_interrupt = on_interrupt
        self._cb_listen_timeout: Callable[[], None] | None = None

        # Sub-components
        self.personal_vocab: PersonalVocab = get_personal_vocab(self.config.personal_vocab_path)
        self.wake = WakeWordDetector(
            enabled_actors=self.config.wake_actors,
            extra_wake_words=self.config.extra_wake_words,
            personal_vocab=self.personal_vocab,
            assistant_name=self.config.assistant_name,
        )
        self.silero_gate = SileroSpeechGate(
            models_dir=self.config.models_dir,
            sample_rate=self.config.sample_rate,
        )
        self.tinyasr = TinyASRStt(
            models_dir=self.config.models_dir,
            num_threads=self.config.gigaam_threads,
            sample_rate=self.config.sample_rate,
            language=self.config.language,
            hotwords=self.config.hotwords,
            personal_vocab=self.personal_vocab,
        )
        self.gigaam = GigaAMStt(
            models_dir=self.config.models_dir,
            num_threads=self.config.gigaam_threads,
            sample_rate=self.config.sample_rate,
            personal_vocab=self.personal_vocab,
        )
        whisper_model_alias = "turbo" if self._stt_engine == "whisper_turbo" else "large-v3"
        self.whisper = WhisperTurboStt(
            model=whisper_model_alias,
            device=self.config.whisper_device,
            compute_type=self.config.whisper_compute_type,
            language=self.config.language,
            sample_rate=self.config.sample_rate,
            beam_size_final=self.config.beam_size_final,
            initial_prompt=self.config.initial_prompt,
            hotwords=self.config.hotwords,
            personal_vocab=self.personal_vocab,
            adaptive_denoise=self.config.adaptive_denoise,
            models_dir=self.config.models_dir,
            gpu_lock=self._gpu_lock,
        )
        self.vad = EnergyVAD(
            VADConfig(
                sample_rate=self.config.sample_rate,
                frame_ms=self.config.frame_ms,
                energy_threshold=self.config.energy_threshold,
                end_silence_ms=self.config.end_silence_ms,
                pre_roll_ms=self.config.pre_roll_ms,
                min_speech_ms=self.config.min_speech_ms,
                max_utterance_s=self.config.max_utterance_s,
                barge_in_multiplier=self.config.barge_in_multiplier,
            )
        )
        self.tts = UnifiedTTS(
            TTSConfig(
                silent=self.config.silent,
                provider=self.config.tts_provider,
                voice=self.config.voice,
                rate=self.config.rate,
                volume=self.config.tts_volume,
                max_chars=self.config.tts_max_chars,
                output_device=self.config.output_device,
                models_dir=self.config.models_dir,
            ),
            on_speaking_changed=self._on_speaking_changed,
        )
        self.mic = MicStreamer(
            sample_rate=self.config.sample_rate,
            frame_ms=self.config.frame_ms,
            input_device=self.config.input_device,
            prefer_wasapi=self.config.prefer_wasapi,
            on_chunk=self._process_chunk,
            on_status=self._on_mic_status,
            watchdog_enabled=self.config.mic_watchdog_enabled,
        )

        # Runtime pipeline state
        self._running: bool = False
        self._stop_event = threading.Event()
        self._work_event = threading.Event()
        self._job_lock = threading.Lock()
        self._idle_cond = threading.Condition(self._job_lock)
        self._in_flight: int = 0
        self._final_cb_in_flight: int = 0
        self._engine_gen: int = 0
        self._final_queue: deque[tuple[int, np.ndarray, str | None, bool]] = deque()
        self._pending_partial: tuple[int, np.ndarray, str | None] | None = None
        self._residual = np.zeros(0, dtype=np.float32)
        self._utt_id: int = 0
        self._last_partial_submit: float = 0.0
        self._first_partial_sent: bool = False
        self._last_partial_norm: str = ""
        self._last_partial_lang: tuple[str, float] | None = None
        self._last_end_silence_ms: float | None = None
        self._base_hotwords: str = (self.config.hotwords or "").strip()
        self._ptt_lock = threading.Lock()
        self._ptt_active: bool = False
        self._ptt_audio: list[np.ndarray] = []
        self._ptt_samples: int = 0
        self._worker_thread: threading.Thread | None = None
        self._last_error: str = ""
        self._last_wake_reject_log: float = 0.0
        self._last_wake_ts: float = 0.0

    # ------------------------------------------------------------------
    # Callback setters
    # ------------------------------------------------------------------

    def on_wake(self, cb: Callable[[WakeResult], None] | None) -> "UnifiedVoiceEngine":
        self._cb_wake = cb
        return self

    def on_speech_start(self, cb: Callable[[], None] | None) -> "UnifiedVoiceEngine":
        self._cb_speech_start = cb
        return self

    def on_partial(self, cb: Callable[[str], None] | None) -> "UnifiedVoiceEngine":
        self._cb_partial = cb
        return self

    def on_final(self, cb: Callable[[str], None] | None) -> "UnifiedVoiceEngine":
        self._cb_final = cb
        return self

    def on_level(self, cb: Callable[[float], None] | None) -> "UnifiedVoiceEngine":
        self._cb_level = cb
        return self

    def on_interrupt(self, cb: Callable[[float], None] | None) -> "UnifiedVoiceEngine":
        self._cb_interrupt = cb
        return self

    def on_listen_timeout(self, cb: Callable[[], None] | None) -> "UnifiedVoiceEngine":
        self._cb_listen_timeout = cb
        return self

    def open_active_window(self, seconds: float = 4.0) -> None:
        """Open a direct active listening window for `seconds` (bypasses wake gate), then auto-expire."""
        dur = max(0.2, float(seconds))
        with self._state_lock:
            self._active_listen_until = time.monotonic() + dur
        self._work_event.set()
        self._emit_bus("listen_window", {"open": True, "seconds": round(dur, 2)})

    def close_active_window(self) -> None:
        """Close the active listening window immediately and return to wake-word gating."""
        with self._state_lock:
            was_open = self._active_listen_until > 0.0
            self._active_listen_until = 0.0
        if was_open:
            self._emit_bus("listen_window", {"open": False})

    def suppress_echo(self, duration_s: float = 0.45) -> None:
        """Raise VAD threshold briefly after playing a wake chime without dropping leading speech.

        Previously this discarded 450 ms of mic audio and reset VAD, clipping soft initial
        Russian consonants (e.g. 'Включи AgyDive' -> 'ключи AgyDive').
        """
        self._echo_suppress_until = max(self._echo_suppress_until, time.monotonic() + max(0.0, float(duration_s)))
        self._apply_echo_threshold()

    # ------------------------------------------------------------------
    # Control setters
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_stt_engine(mode: str) -> str:
        m = (mode or "tinyasr").strip().lower()
        aliases = {
            "auto": "tinyasr",
            "tinyasr": "tinyasr",
            "tiny": "tinyasr",
            "smart": "smart",
            "turbo": "whisper_turbo",
            "whisper": "whisper_turbo",
            "whisper_turbo": "whisper_turbo",
            "large-v3": "whisper_large_v3",
            "whisper_large_v3": "whisper_large_v3",
            "gigaam": "gigaam",
            "cpu": "gigaam",
        }
        if m not in aliases:
            raise ValueError(f"Unsupported STT engine mode: {mode!r} (expected tinyasr|smart|whisper_turbo|whisper_large_v3|gigaam)")
        return aliases[m]

    def pause_wake(self, paused: bool) -> None:
        with self._state_lock:
            self._wake_paused = bool(paused)
            if self._wake_paused:
                self._active_listen_until = 0.0
        self._emit_bus("wake_paused", {"paused": self._wake_paused})

    def set_wake_enabled(self, enabled: bool) -> None:
        """Toggle wake-word gating at runtime (False = direct live VAD for full AgyDive mode)."""
        with self._state_lock:
            self._wake_enabled = bool(enabled)
            self.config.wake_enabled = self._wake_enabled
            if not self._wake_enabled:
                self._active_listen_until = 0.0
        self._emit_bus("wake_enabled", {"enabled": self._wake_enabled})

    def set_silent(self, silent: bool) -> None:
        self.config.silent = bool(silent)
        self.tts.set_silent(bool(silent))
        self._emit_bus("silent", {"silent": bool(silent)})

    def set_assistant_name(self, name: str | None) -> str:
        """Hot-swap the wake-word assistant name without restarting the voice engine."""
        updated = self.wake.set_assistant_name(name)
        self.config.assistant_name = updated
        base_hw = self._base_hotwords
        if updated.lower() not in ("nevada", "невада") and updated.lower() not in base_hw.lower():
            new_hw = f"{updated}, {base_hw}" if base_hw else updated
        else:
            new_hw = base_hw
        self.config.hotwords = new_hw
        if hasattr(self, "tinyasr") and self.tinyasr is not None:
            try:
                self.tinyasr.hotwords = new_hw
            except Exception:
                pass
        if hasattr(self, "whisper") and self.whisper is not None:
            try:
                self.whisper.hotwords = new_hw
            except Exception:
                pass
        self._emit_bus("assistant_name", {"assistant_name": updated})
        return updated

    def set_stt_engine(self, mode: str) -> None:
        norm = self._normalize_stt_engine(mode)
        with self._state_lock:
            self._engine_gen += 1
            my_gen = self._engine_gen
            self._stt_engine = norm
            self.config.stt_engine = norm
            if norm == "whisper_turbo":
                self.whisper.requested_model = "turbo"
            elif norm in ("smart", "whisper_large_v3"):
                self.whisper.requested_model = "large-v3"
            running = self._running
            gaming = self._gaming_mode
        # Hot-load the chosen engine in background without blocking HTTP /api/config.
        if running:
            def _reload() -> None:
                try:
                    if norm == "tinyasr":
                        if not self.tinyasr.is_ready and self.tinyasr.has_assets():
                            self.tinyasr.load()
                        if self.config.unload_whisper_on_gaming and self._stt_engine == "tinyasr":
                            return
                    elif norm == "gigaam":
                        if not self.gigaam.is_ready and self.gigaam.has_assets():
                            self.gigaam.load()
                        if self.config.unload_whisper_on_gaming and self._stt_engine == "gigaam":
                            return
                    elif not gaming:
                        alias = "turbo" if norm == "whisper_turbo" else "large-v3"
                        if (not self.whisper.is_ready) or (self.whisper._loaded_alias and self.whisper._loaded_alias != alias):
                            self.whisper.load(model=alias, warmup=True)
                        with self._state_lock:
                            stale = (
                                self._stop_event.is_set()
                                or self._gaming_mode
                                or self._stt_engine in ("gigaam", "tinyasr")
                                or self._engine_gen != my_gen
                            )
                        if stale and self.config.unload_whisper_on_gaming:
                            self.whisper.unload()
                except Exception:
                    pass

            threading.Thread(target=_reload, name="agy-stt-hot-reload", daemon=True).start()
        self._emit_bus("stt_engine", {"engine": norm})

    def set_tts_provider(self, mode: str) -> None:
        self.tts.set_provider(mode)
        self.config.tts_provider = self.tts.provider
        self._emit_bus("tts_provider", {"provider": self.tts.provider})

    def set_voice(self, name: str) -> None:
        self.tts.set_voice(name)
        self.config.voice = self.tts.voice
        self._emit_bus("voice", {"voice": self.tts.voice})

    def set_rate(self, rate: str) -> None:
        self.tts.set_rate(rate)
        self.config.rate = self.tts.rate
        self._emit_bus("rate", {"rate": self.tts.rate})

    def set_gaming_mode(self, enabled: bool) -> None:
        with self._state_lock:
            self._engine_gen += 1
            self._gaming_mode = bool(enabled)
            self.config.gaming_mode = self._gaming_mode
        if self._gaming_mode and self.config.unload_whisper_on_gaming:
            self.whisper.unload()
        self._emit_bus("gaming_mode", {"enabled": self._gaming_mode})

    def set_mode(self, mode: str) -> None:
        if mode not in ("vad", "ptt"):
            raise ValueError(f"Unsupported capture mode: {mode!r}")
        self._mode = mode
        with self._ptt_lock:
            self._ptt_active = False
            self._ptt_audio.clear()
            self._ptt_samples = 0
        self.vad.reset()
        self._residual = np.zeros(0, dtype=np.float32)

    def mute(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self._muted:
            self.vad.reset()
            with self._ptt_lock:
                self._ptt_active = False
                self._ptt_audio.clear()
                self._ptt_samples = 0
            if self._cb_level:
                try:
                    self._cb_level(0.0)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Lifecycle & warmup
    # ------------------------------------------------------------------

    def start(self, *, warmup: bool = True, open_mic: bool = True) -> None:
        if self._running:
            return
        self._stop_event.clear()
        self._running = True
        self._residual = np.zeros(0, dtype=np.float32)

        self._worker_thread = threading.Thread(
            target=self._stt_loop, name="agy-voice-worker", daemon=True
        )
        self._worker_thread.start()

        if open_mic:
            self.mic.start()
        if warmup:
            threading.Thread(target=self._warmup_bg, name="agy-voice-warmup", daemon=True).start()
        self._emit_bus("started", {"open_mic": open_mic, "stt_engine": self._stt_engine})

    def _warmup_bg(self) -> None:
        with self._state_lock:
            my_gen = self._engine_gen
            want_engine = self._stt_engine
            gaming = self._gaming_mode
        try:
            if self.config.use_silero_gate and self.silero_gate.has_assets():
                self.silero_gate.load()
            if self.config.adaptive_denoise and self.whisper.denoiser.has_assets():
                self.whisper.denoiser.load()
            if self.tinyasr.has_assets():
                self.tinyasr.load()
            if (want_engine in ("gigaam", "smart") or not self.tinyasr.has_assets()) and self.gigaam.has_assets():
                self.gigaam.load()
            if not gaming and want_engine in ("smart", "whisper_large_v3", "whisper_turbo") and not self._stop_event.is_set():
                alias = "turbo" if want_engine == "whisper_turbo" else "large-v3"
                self.whisper.load(model=alias, warmup=True)
                with self._state_lock:
                    stale = (
                        self._stop_event.is_set()
                        or self._gaming_mode
                        or self._stt_engine in ("gigaam", "tinyasr")
                        or self._engine_gen != my_gen
                    )
                if stale and self.config.unload_whisper_on_gaming:
                    self.whisper.unload()
            if self.tts.provider in ("auto", "local_piper", "silero") and not self._stop_event.is_set():
                self.tts.warmup(background=False)
        except Exception as exc:
            self._last_error = str(exc)

    def stop(self) -> None:
        with self._state_lock:
            self._engine_gen += 1
        if not self._running:
            self.tts.close()
            return
        self._running = False
        self._stop_event.set()
        with self._ptt_lock:
            self._ptt_active = False
            self._ptt_audio.clear()
            self._ptt_samples = 0
        self.mic.stop()
        self.tts.close()
        with self._job_lock:
            self._utt_id += 1
            self._final_queue.clear()
            self._pending_partial = None
            self._last_partial_lang = None
            self._last_partial_norm = ""
            self._idle_cond.notify_all()
        self._residual = np.zeros(0, dtype=np.float32)
        self._work_event.set()
        if self._worker_thread:
            self._worker_thread.join(timeout=1.5)
            self._worker_thread = None
        self.vad.reset()
        self._emit_bus("stopped", {})

    # ------------------------------------------------------------------
    # Direct STT & TTS APIs (used by Bridge/Phone/Nevada/AgyDive)
    # ------------------------------------------------------------------

    def _effective_command_engine(self, explicit_engine: str | None = None) -> str:
        if explicit_engine:
            req = self._normalize_stt_engine(explicit_engine)
        else:
            req = self._stt_engine
        if self._gaming_mode and explicit_engine is None:
            return "tinyasr" if self.tinyasr.is_ready else "gigaam"
        if req == "gigaam":
            return "gigaam"
        if req == "tinyasr":
            if self.tinyasr.is_ready or self.tinyasr.has_assets() or not self.gigaam.is_ready:
                return "tinyasr"
            return "gigaam"
        # Out-of-the-box fallback: if chosen Whisper model isn't ready/downloaded yet,
        # use TinyASR (or GigaAM) CPU automatically while preserving the user's preferred sttEngine!
        if explicit_engine is None and not self.whisper.is_ready:
            if self.tinyasr.is_ready:
                return "tinyasr"
            if self.gigaam.is_ready:
                return "gigaam"
        if req == "smart":
            # Full Whisper large-v3 float16 CUDA + adaptive GTCRN + GigaAM verify!
            return "whisper_large_v3"
        return req

    def _transcribe_with_routing(
        self,
        audio_16k: np.ndarray,
        *,
        engine: str | None = None,
        language: str | None = None,
        is_final: bool = True,
        lang_hint: str | None = None,
        unbiased: bool = False,
    ) -> TranscriptionResult:
        target = self._effective_command_engine(engine)
        req_lang = self.config.language if language is None else language

        if target == "gigaam":
            return self.gigaam.transcribe_array(audio_16k, is_final=is_final)

        if target == "tinyasr":
            try:
                return self.tinyasr.transcribe_array(
                    audio_16k,
                    language=req_lang,
                    is_final=is_final,
                    unbiased=unbiased,
                )
            except Exception as exc:
                self._last_error = f"TinyASR fallback -> GigaAM: {exc}"
                if self.gigaam.has_assets():
                    return self.gigaam.transcribe_array(audio_16k, is_final=is_final)
                raise

        # Whisper target with graceful fallback to GigaAM CPU (zero crash on CUDA loss)
        whisper_alias = "turbo" if target == "whisper_turbo" else "large-v3"
        try:
            if not self.whisper.is_ready or (
                self.whisper._loaded_alias and self.whisper._loaded_alias != whisper_alias
            ):
                if not self.whisper.load(model=whisper_alias, warmup=True):
                    raise RuntimeError(self.whisper.last_error or "Whisper unavailable")
            res = self.whisper.transcribe_array(
                audio_16k,
                language=req_lang,
                is_final=is_final,
                lang_hint=lang_hint,
                unbiased=unbiased,
            )
            # Dual-pass Russian safety net: if Whisper returned empty or ultra-low-confidence
            # pure-Cyrillic text, consult GigaAM v3 CTC (0 MB VRAM, ~140 ms CPU).
            if (
                is_final
                and self.config.dual_pass_verify
                and self._stt_engine == "smart"
                and (req_lang in ("ru", "auto"))
                and self.gigaam.has_assets()
                and (audio_16k.size / float(self.config.sample_rate)) >= 0.35
            ):
                has_latin = any("a" <= ch.lower() <= "z" for ch in res.text)
                whisper_weak = (not res.text) or (not has_latin and res.avg_logprob < -0.90)
                if whisper_weak:
                    try:
                        gres = self.gigaam.transcribe_array(audio_16k, is_final=True)
                        if gres.text and not res.text:
                            res = TranscriptionResult(
                                text=gres.text,
                                language="ru",
                                language_probability=0.75,
                                duration_s=res.duration_s,
                                elapsed_ms=round(res.elapsed_ms + gres.elapsed_ms, 1),
                                device=gres.device,
                                model=f"{res.model}+gigaam_rescue",
                                engine=res.engine,
                                is_final=True,
                                avg_logprob=res.avg_logprob,
                                no_speech_prob=res.no_speech_prob,
                                denoised=res.denoised,
                                fallback_used="gigaam_empty_rescue",
                            )
                        elif gres.text and not has_latin and res.avg_logprob < -0.90 and not self._is_tts_echo(gres.text):
                            res = TranscriptionResult(
                                text=gres.text,
                                language="ru",
                                language_probability=0.80,
                                duration_s=res.duration_s,
                                elapsed_ms=round(res.elapsed_ms + gres.elapsed_ms, 1),
                                device=gres.device,
                                model=f"{res.model}+gigaam_verify",
                                engine=res.engine,
                                is_final=True,
                                avg_logprob=res.avg_logprob,
                                no_speech_prob=res.no_speech_prob,
                                denoised=res.denoised,
                                fallback_used="gigaam_low_conf_rescue",
                            )
                    except Exception:
                        pass
            return res
        except Exception as exc:
            self._last_error = f"Whisper fallback -> CPU: {exc}"
            if self.tinyasr.has_assets():
                return self.tinyasr.transcribe_array(
                    audio_16k,
                    language=req_lang,
                    is_final=is_final,
                    unbiased=unbiased,
                )
            if self.gigaam.has_assets():
                return self.gigaam.transcribe_array(audio_16k, is_final=is_final)
            raise

    def transcribe_wav_bytes(
        self,
        wav_bytes: bytes,
        engine: str | None = None,
        language: str = "auto",
    ) -> dict[str, Any]:
        """Transcribe WAV bytes via the routed STT engine with automatic CUDA->GigaAM fallback."""
        audio_16k = wav_bytes_to_float32(wav_bytes, target_rate=self.config.sample_rate)
        res = self._transcribe_with_routing(audio_16k, engine=engine, language=language, is_final=True)
        out = res.to_dict()
        out["ok"] = True
        return out

    def synthesize_wav_bytes(
        self,
        text: str,
        voice: str | None = None,
        rate: str | None = None,
        provider: str | None = None,
    ) -> tuple[bytes, str]:
        """Synthesize text to PCM16 WAV bytes returning `(wav_bytes, provider_used)`."""
        return self.tts.synthesize_wav_bytes(text, voice=voice, rate=rate, provider=provider)

    def speak(
        self,
        text: str,
        force: bool = False,
        actor: str = "nevada",
        on_done: Callable[[], None] | None = None,
    ) -> bool:
        """Speak text non-blockingly honoring `silent` gate; returns True if queued."""
        queued = self.tts.speak(text, force=force, actor=actor, on_done=on_done)
        if queued:
            self._emit_bus("tts_queued", {"actor": actor, "chars": len(text), "force": force})
        return queued

    def stop_speaking(self) -> float:
        """Abort active TTS in <5 ms and return abort latency in ms."""
        return self.tts.stop()

    @property
    def is_speaking(self) -> bool:
        """True only while audio samples are actively playing out of the speaker."""
        return self.tts.is_speaking

    @property
    def is_tts_busy(self) -> bool:
        """True while synthesizing OR actively playing TTS."""
        return self.tts.is_busy

    def _is_tts_echo(self, text: str) -> bool:
        """Detect our own recent TTS playback leaking back into the microphone."""
        if not text:
            return False
        norm = re.sub(r"[^a-zа-я0-9]+", " ", normalize_for_diff(text).replace("ё", "е")).strip()
        if not norm:
            return False
        speaking = self.tts.is_speaking
        post_window_s = 3.5
        tts_recent = speaking or (
            self.tts.last_tts_end_monotonic > 0.0
            and (time.monotonic() - self.tts.last_tts_end_monotonic) <= post_window_s
        )
        recent_spoken = self.tts.recent_spoken_texts(max_age_s=14.0 if speaking else post_window_s)
        known_greetings = (
            "готов какую задачу выполнить",
            "агидайв готов",
            "выключаю режим dive",
            "агидайв выключен",
            "агидайв включен",
        )
        if (tts_recent or recent_spoken) and any(g in norm for g in known_greetings):
            return True
        if not recent_spoken:
            return False
        hyp_tokens = [tok for tok in norm.split() if len(tok) >= 3]
        if len(hyp_tokens) < 2:
            return False
        hyp_set = set(hyp_tokens)
        for spoken in recent_spoken:
            sp_norm = re.sub(r"[^a-zа-я0-9]+", " ", normalize_for_diff(spoken).replace("ё", "е")).strip()
            if not sp_norm:
                continue
            sp_tokens = [tok for tok in sp_norm.split() if len(tok) >= 3]
            if not sp_tokens:
                continue
            shared = hyp_set & set(sp_tokens)
            if speaking:
                if (len(norm) >= 8 and norm in sp_norm) or (len(sp_norm) >= 12 and sp_norm in norm):
                    return True
                if len(shared) >= 2 and (len(shared) / float(len(hyp_set))) >= 0.72:
                    return True
            else:
                # Tighter post-TTS matching avoids swallowing short follow-up commands ("тихий режим").
                if len(sp_norm) >= 12 and sp_norm in norm:
                    return True
                if len(hyp_tokens) >= 3 and len(norm) >= 0.6 * len(sp_norm) and norm in sp_norm:
                    return True
                if len(shared) >= 3 and (len(shared) / float(len(hyp_set))) >= 0.75:
                    return True
        return False

    def health(self) -> dict[str, Any]:
        return {
            "ok": True,
            "running": self._running,
            "mode": self._mode,
            "muted": self._muted,
            "stt_engine": self._stt_engine,
            "effective_command_engine": self._effective_command_engine(),
            "gaming_mode": self._gaming_mode,
            "wake_enabled": self._wake_enabled,
            "wake_paused": self._wake_paused,
            "active_listening": self._is_active_listening(),
            "silent": self.tts.silent,
            "tinyasr": self.tinyasr.status(),
            "gigaam": self.gigaam.status(),
            "whisper": self.whisper.status(),
            "silero_vad": self.silero_gate.status(),
            "personal_vocab": self.personal_vocab.list_vocab()["counts"],
            "tts": self.tts.status(),
            "mic": self.mic.status(),
            "assets": {
                "tinyasr": bool(discover_tinyasr_assets(self.config.models_dir)),
                "gigaam": bool(discover_gigaam_assets(self.config.models_dir)),
                "piper": bool(discover_local_piper_assets(self.config.models_dir)),
                "silero_vad": bool(discover_silero_vad_asset(self.config.models_dir)),
                "denoiser": bool(discover_denoiser_asset(self.config.models_dir)),
                "whisper_cache": list(discover_cached_models().keys()),
            },
            "last_error": self._last_error,
        }

    # ------------------------------------------------------------------
    # Live VAD / PTT / Wake pipeline
    # ------------------------------------------------------------------

    def feed_audio(self, pcm_float32: np.ndarray, sample_rate: int | None = None) -> None:
        if sample_rate and sample_rate != self.config.sample_rate:
            pcm = resample_audio(pcm_float32, sample_rate, self.config.sample_rate)
        else:
            pcm = np.asarray(pcm_float32, dtype=np.float32).reshape(-1)
        if pcm.size == 0:
            return
        self._process_chunk(pcm)

    def start_ptt(self) -> None:
        if self._muted:
            return
        if self.tts.is_speaking:
            abort_ms = self.tts.stop()
            self._emit_bus("interrupt", {"abort_ms": round(abort_ms, 2), "reason": "ptt"})
            if self._cb_interrupt:
                try:
                    self._cb_interrupt(abort_ms)
                except Exception:
                    pass
        with self._ptt_lock:
            self._ptt_active = True
            self._ptt_audio.clear()
            self._ptt_samples = 0
        self._begin_utterance()
        self._handle_speech_start()

    def stop_ptt(self) -> None:
        with self._ptt_lock:
            if not self._ptt_active:
                return
            self._ptt_active = False
            audio = (
                np.concatenate(self._ptt_audio).astype(np.float32, copy=False)
                if self._ptt_audio
                else np.zeros(0, dtype=np.float32)
            )
            self._ptt_audio.clear()
            self._ptt_samples = 0
        self._enqueue_final(audio, force_direct=True, copy=False)

    def flush_pending(self, timeout_s: float = 10.0) -> None:
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        with self._idle_cond:
            while (
                self._final_queue
                or self._pending_partial is not None
                or self._in_flight > 0
                or self._final_cb_in_flight > 0
            ):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                self._idle_cond.wait(timeout=remaining)

    def _is_active_listening(self) -> bool:
        return time.monotonic() < self._active_listen_until

    def _need_wake_gate(self, force_direct: bool = False) -> bool:
        if force_direct or not self._wake_enabled or self._mode == "ptt":
            return False
        if self._is_active_listening():
            return False
        return True

    def _emit_bus(self, topic: str, payload: dict[str, Any]) -> None:
        if self._event_bus is None:
            return
        try:
            self._event_bus.emit(f"voice.{topic}", payload)
        except Exception:
            pass

    def _apply_echo_threshold(self) -> None:
        mult = 1.0
        if self.config.barge_in_guard and self.tts.is_speaking:
            mult = max(mult, self.config.barge_in_multiplier)
        if time.monotonic() < self._echo_suppress_until:
            mult = max(mult, 2.3)
        self.vad.set_threshold_multiplier(mult)

    def _on_speaking_changed(self, speaking: bool) -> None:
        if speaking:
            self._apply_echo_threshold()
        else:
            # Guard post-TTS speaker reverb tail so TTS never self-triggers wake ~1s later!
            guard_s = max(0.0, float(self.config.post_tts_echo_guard_s))
            if guard_s > 0.0:
                self._echo_suppress_until = max(self._echo_suppress_until, time.monotonic() + guard_s)
            self._apply_echo_threshold()
        self._emit_bus("tts_speaking", {"speaking": speaking})

    def _on_mic_status(self, st: dict[str, Any]) -> None:
        self._emit_bus("mic_status", st)

    def _handle_speech_start(self) -> None:
        # Raw 60 ms energy onset must NOT abort TTS by default (no AEC on laptop speakers -> self-kill).
        # Verified wake / non-echo speech / PTT / Stop abort TTS cleanly instead.
        if self.config.energy_barge_in and self.tts.is_speaking:
            abort_ms = self.tts.stop()
            self._emit_bus("interrupt", {"abort_ms": round(abort_ms, 2), "reason": "energy_barge_in"})
            if self._cb_interrupt:
                try:
                    self._cb_interrupt(abort_ms)
                except Exception:
                    pass
        self._emit_bus("speech_start", {})
        if self._cb_speech_start:
            try:
                self._cb_speech_start()
            except Exception:
                pass

    def _begin_utterance(self) -> None:
        now = time.monotonic()
        with self._job_lock:
            self._utt_id += 1
            self._last_partial_submit = now
            self._first_partial_sent = False
            self._last_partial_norm = ""
            self._last_partial_lang = None
            self._pending_partial = None

    def _partial_interval_now(self) -> float:
        return self.config.partial_interval_ms if self._first_partial_sent else self.config.first_partial_ms

    def _maybe_submit_partial(self, audio: np.ndarray, *, copy: bool = True) -> None:
        if not self._cb_partial or self._need_wake_gate():
            return
        now = time.monotonic()
        audio_ms = (audio.size / float(self.config.sample_rate)) * 1000.0
        if audio_ms < self.config.min_partial_audio_ms:
            return
        with self._job_lock:
            if (now - self._last_partial_submit) * 1000.0 < self._partial_interval_now():
                return
            self._last_partial_submit = now
            self._first_partial_sent = True
            hint = self._last_partial_lang[0] if (self._last_partial_lang and self._last_partial_lang[1] >= 0.70) else None
            self._pending_partial = (self._utt_id, audio.copy() if copy else audio, hint)
        self._work_event.set()

    def _enqueue_final(self, audio: np.ndarray, *, force_direct: bool = False, copy: bool = True) -> None:
        with self._job_lock:
            utt_id = self._utt_id
            self._utt_id += 1
            hint = self._last_partial_lang[0] if (self._last_partial_lang and self._last_partial_lang[1] >= 0.70) else None
            self._last_partial_lang = None
            self._last_partial_norm = ""
            self._pending_partial = None
            if audio.size > 0:
                self._final_queue.append((utt_id, audio.copy() if copy else audio, hint, force_direct))
        self._work_event.set()

    def _dispatch_final_cb(self, text: str) -> None:
        cb = self._cb_final
        if cb is None:
            return
        with self._job_lock:
            self._final_cb_in_flight += 1

        def _run() -> None:
            try:
                cb(text)
            except Exception as exc:
                log.warning("on_final callback failed: %s", exc)
            finally:
                with self._job_lock:
                    self._final_cb_in_flight = max(0, self._final_cb_in_flight - 1)
                    self._idle_cond.notify_all()

        try:
            threading.Thread(target=_run, name="agy-voice-final-cb", daemon=True).start()
        except Exception:
            with self._job_lock:
                self._final_cb_in_flight = max(0, self._final_cb_in_flight - 1)
                self._idle_cond.notify_all()

    def _process_chunk(self, chunk: np.ndarray) -> None:
        if self._muted:
            return
        # Dynamically relax echo threshold guard once chime/TTS tail window expires (never discards audio!)
        self._apply_echo_threshold()
        data = np.concatenate([self._residual, chunk]) if self._residual.size else chunk
        step = self.vad.frame_samples
        pos = 0
        while pos + step <= data.size:
            frame = data[pos : pos + step]
            pos += step
            self._handle_frame(frame)
        self._residual = data[pos:].copy()

    def _handle_frame(self, frame: np.ndarray) -> None:
        # Fast wake reaction (~340 ms vs ~950 ms) while keeping full pause tolerance for active commands.
        target_end_ms = (
            float(self.config.wake_end_silence_ms)
            if self._need_wake_gate()
            else float(self.config.end_silence_ms)
        )
        if target_end_ms != self._last_end_silence_ms:
            self._last_end_silence_ms = target_end_ms
            if hasattr(self.vad, "set_end_silence_ms"):
                self.vad.set_end_silence_ms(target_end_ms)
            else:
                self.vad.config.end_silence_ms = target_end_ms
        if self._mode == "ptt":
            rms = float(np.sqrt(np.mean(frame * frame))) if frame.size else 0.0
            level = self.vad._update_level(rms)
            if self._cb_level:
                try:
                    self._cb_level(level)
                except Exception:
                    pass
            partial_snapshot: np.ndarray | None = None
            hit_max = False
            with self._ptt_lock:
                if self._ptt_active:
                    self._ptt_audio.append(frame.copy())
                    self._ptt_samples += frame.size
                    total_samples = self._ptt_samples
                    if total_samples >= int(self.config.sample_rate * self.config.max_utterance_s):
                        hit_max = True
                    elif (
                        self._cb_partial
                        and total_samples >= int(self.config.sample_rate * self.config.min_partial_audio_ms / 1000.0)
                        and (time.monotonic() - self._last_partial_submit) * 1000.0 >= self._partial_interval_now()
                    ):
                        partial_snapshot = np.concatenate(self._ptt_audio)
            if hit_max:
                self.stop_ptt()
            elif partial_snapshot is not None:
                self._maybe_submit_partial(partial_snapshot, copy=False)
            return

        events = self.vad.process_frame(frame)
        if self._cb_level:
            try:
                self._cb_level(self.vad._smoothed_level)
            except Exception:
                pass

        for ev in events:
            if ev.kind == "speech_start":
                self._begin_utterance()
                self._handle_speech_start()
            elif ev.kind == "speech_frame":
                if self._cb_partial and not self._need_wake_gate():
                    if (time.monotonic() - self._last_partial_submit) * 1000.0 >= self._partial_interval_now():
                        self._maybe_submit_partial(self.vad.get_current_audio(), copy=False)
            elif ev.kind == "speech_end" and ev.utterance_audio is not None:
                self._enqueue_final(ev.utterance_audio, force_direct=False, copy=False)

    def _process_final_utterance(self, audio: np.ndarray, lang_hint: str | None, force_direct: bool) -> None:
        # Neural Silero VAD gate (CPU, ~3 ms, 0 MB VRAM): rejects fan bursts / clicks / creaks
        # without ever clipping the 520 ms EnergyVAD pre-roll!
        if self.config.use_silero_gate and self.silero_gate.has_assets() and not force_direct:
            if not self.silero_gate.contains_speech(audio):
                log.debug("Silero gate rejected non-speech utterance (dur=%.2fs)", audio.size / float(self.config.sample_rate))
                return

        use_wake_gate = self._need_wake_gate(force_direct=force_direct)

        if use_wake_gate:
            if self._wake_paused:
                return
            audio_dur_s = audio.size / float(self.config.sample_rate)
            min_wake_s = max(0.2, float(getattr(self.config, "wake_min_duration_s", 0.38)))
            if audio_dur_s < min_wake_s or audio_dur_s > 12.0:
                return
            now_wake = time.monotonic()
            cooldown_s = max(0.0, float(getattr(self.config, "wake_cooldown_s", 2.0)))
            if cooldown_s > 0.0 and (now_wake - self._last_wake_ts) < cooldown_s:
                return

            pref_wake = str(getattr(self.config, "wake_engine", "tinyasr") or "tinyasr").strip().lower()
            use_tinyasr_primary = (
                pref_wake in ("tinyasr", "tiny")
                and (self.tinyasr.is_ready or self.tinyasr.has_assets())
            )
            use_whisper_primary = (
                not use_tinyasr_primary
                and pref_wake == "whisper"
                and not self._gaming_mode
                and self.whisper.is_ready
            )

            res = None
            w = None
            max_nsp = float(getattr(self.config, "wake_max_no_speech_prob", 0.45))
            min_alp = float(getattr(self.config, "wake_min_avg_logprob", -1.05))

            def _log_reject(reason: str, txt: str) -> None:
                now_r = time.monotonic()
                if (now_r - self._last_wake_reject_log) >= 3.0:
                    self._last_wake_reject_log = now_r
                    log.info("Wake rejected (%s): %r", reason, (txt or "")[:80])

            def _gigaam_corroborates(g_text: str, hit: WakeResult) -> bool:
                gw = self.wake.detect(g_text)
                if gw.matched and gw.actor == hit.actor:
                    return True
                norm_g = re.sub(r"[^a-zа-я0-9]+", " ", g_text.lower().replace("ё", "е")).strip()
                # Only allow an actual standalone clipped name. A prefix in
                # unrelated speech must not override the detector's rejection.
                words = norm_g.split()
                stems: list[str] = []
                if hit.actor == "nevada":
                    base = str(hit.wake_word or self.wake.assistant_name or "невада").lower().replace("ё", "е").strip()
                    if len(base) >= 3:
                        stems.append(base[:4] if len(base) >= 4 else base[:3])
                    if self.wake.is_default_assistant_name():
                        stems.extend(["нева", "нива", "neva"])
                elif hit.actor == "agydive":
                    stems.extend(["агид", "дайв", "agyd", "dive"])
                elif hit.actor == "antigravity":
                    stems.extend(["антиг", "грави", "antig", "gravi"])
                else:
                    base = str(hit.wake_word or "").lower().strip()
                    if len(base) >= 3:
                        stems.append(base[:4] if len(base) >= 4 else base[:3])
                return len(words) == 1 and words[0] in stems

            if use_tinyasr_primary:
                try:
                    res = self.tinyasr.transcribe_array(
                        audio,
                        language=self.config.language,
                        is_final=True,
                        unbiased=True,
                    )
                except Exception as exc:
                    self._last_error = f"TinyASR wake fallback: {exc}"
                    res = None
                    # A failed recognizer is different from a valid no-match.
                    # Never run several recognizers on ordinary background speech.
                    use_tinyasr_primary = False
                    if self.gigaam.is_ready or self.gigaam.has_assets():
                        try:
                            res = self.gigaam.transcribe_array(audio, is_final=True)
                        except Exception as fallback_exc:
                            self._last_error = f"GigaAM wake fallback: {fallback_exc}"
                    if res is not None:
                        # Reuse the CPU detector and echo guards below.
                        use_tinyasr_primary = True
                    elif not self._gaming_mode and self.whisper.is_ready:
                        use_whisper_primary = True
                    else:
                        return
            if use_tinyasr_primary:
                if res is not None and res.text:
                    if self._is_tts_echo(res.text):
                        log.info("Ignored TTS self-echo on wake gate: %r", res.text)
                        return
                    w = self.wake.detect(res.text)
                    if not w.matched and w.reason != "no_match":
                        _log_reject(w.reason, res.text)
            elif use_whisper_primary:
                # Primary wake engine: UNBIASED Whisper (hotwords=None, initial_prompt=None)
                # eliminates phantom "Невада." hallucinations from prompt/hotword echoing.
                try:
                    wres = self.whisper.transcribe_array(
                        audio,
                        language=self.config.language,
                        beam_size=1,
                        is_final=False,
                        unbiased=True,
                    )
                except Exception:
                    wres = None
                if wres is not None and wres.text:
                    if self._is_tts_echo(wres.text):
                        log.info("Ignored TTS self-echo on wake gate: %r", wres.text)
                        return
                    w_cand = self.wake.detect(wres.text)
                    if w_cand.matched:
                        if wres.no_speech_prob > max_nsp or wres.avg_logprob < min_alp:
                            _log_reject(
                                f"low_confidence:nsp={wres.no_speech_prob:.2f},alp={wres.avg_logprob:.2f}",
                                wres.text,
                            )
                            return
                        # Bare standalone wake words are the #1 source of false triggers:
                        # cross-check against zero-VRAM GigaAM CPU when available.
                        if len(w_cand.command) < 2 and self.gigaam.is_ready:
                            gigaam_text_cache: str | None = None
                            try:
                                g_res = self.gigaam.transcribe_array(audio, is_final=True)
                                gigaam_text_cache = (g_res.text or "").strip()
                            except Exception:
                                gigaam_text_cache = None
                            if gigaam_text_cache is not None:
                                g_alnum = "".join(ch for ch in gigaam_text_cache if ch.isalnum())
                                if len(g_alnum) >= 3:
                                    if not _gigaam_corroborates(gigaam_text_cache, w_cand):
                                        _log_reject(
                                            f"whisper_unconfirmed_by_gigaam:{gigaam_text_cache[:30]}",
                                            wres.text,
                                        )
                                        return
                                else:
                                    # GigaAM heard silence/mumble (<3 chars): accept ONLY very confident exact Whisper hit.
                                    if (
                                        w_cand.score < 1.0
                                        or wres.no_speech_prob > 0.25
                                        or wres.avg_logprob < -0.70
                                        or audio_dur_s < 0.42
                                    ):
                                        _log_reject("whisper_soft_unconfirmed", wres.text)
                                        return
                        res = wres
                        w = w_cand
                    elif w_cand.reason != "no_match":
                        _log_reject(w_cand.reason, wres.text)
            elif self.gigaam.has_assets():
                # CPU fallback (AGYstorm, Gaming Mode, or Whisper not loaded yet).
                res = self.gigaam.transcribe_array(audio, is_final=True)
                if res.text:
                    if self._is_tts_echo(res.text):
                        log.info("Ignored TTS self-echo on wake gate: %r", res.text)
                        return
                    w = self.wake.detect(res.text)
                    if not w.matched and w.reason != "no_match":
                        _log_reject(w.reason, res.text)
            else:
                res = self._transcribe_with_routing(
                    audio,
                    language=self.config.language,
                    is_final=False,
                    unbiased=True,
                )
                if res.text:
                    if self._is_tts_echo(res.text):
                        log.info("Ignored TTS self-echo on wake gate: %r", res.text)
                        return
                    w = self.wake.detect(res.text)

            if w is None or not w.matched:
                return

            # In smart mode, refine trailing command with Whisper beam=5 for crisp EN/RU accuracy
            if (
                self.config.refine_wake_with_whisper
                and self._stt_engine in ("smart", "whisper_large_v3", "whisper_turbo")
                and not self._gaming_mode
                and self.whisper.is_ready
                and len(w.command) >= 3
            ):
                try:
                    wres = self.whisper.transcribe_array(audio, language=self.config.language, is_final=True)
                    if (
                        wres.text
                        and not self._is_tts_echo(wres.text)
                        and wres.no_speech_prob <= max_nsp
                        and wres.avg_logprob >= min_alp
                    ):
                        w2 = self.wake.detect(wres.text)
                        if w2.matched and w2.command:
                            w = w2
                except Exception:
                    pass

            self._last_wake_ts = time.monotonic()

            if self.tts.is_speaking:
                abort_ms = self.tts.stop()
                self._emit_bus("interrupt", {"abort_ms": round(abort_ms, 2), "reason": "verified_wake"})
                if self._cb_interrupt:
                    try:
                        self._cb_interrupt(abort_ms)
                    except Exception:
                        pass

            self._emit_bus(
                "wake",
                {
                    "actor": w.actor,
                    "wake_word": w.wake_word,
                    "command": w.command,
                    "score": w.score,
                    "reason": w.reason,
                },
            )
            log.info(
                "Wake detected: actor=%s word=%r cmd=%r reason=%s",
                w.actor,
                w.wake_word,
                w.command,
                w.reason,
            )
            if self._cb_wake:
                try:
                    self._cb_wake(w)
                except Exception:
                    pass

            if len(w.command) >= 2:
                self._active_listen_until = 0.0
                self._emit_bus("final", {"text": w.command, "actor": w.actor, "via_wake": True})
                self._dispatch_final_cb(w.command)
            else:
                # Standalone wake word -> open active listening window for next utterance
                self._active_listen_until = time.monotonic() + self.config.active_listen_timeout_s
            return

        # Direct active utterance (wake disabled, active listening window, or PTT)
        res = self._transcribe_with_routing(audio, language=self.config.language, is_final=True, lang_hint=lang_hint)
        if not res.text:
            # Keep active-listen window alive on empty noise/cough/chime echo!
            log.debug("Empty active-window transcript ignored (remaining=%.1fs)", max(0.0, self._active_listen_until - time.monotonic()))
            return
        if self._is_tts_echo(res.text):
            log.info("Ignored TTS self-echo in active window: %r", res.text)
            return
        if self.tts.is_speaking:
            abort_ms = self.tts.stop()
            self._emit_bus("interrupt", {"abort_ms": round(abort_ms, 2), "reason": "verified_speech"})
            if self._cb_interrupt:
                try:
                    self._cb_interrupt(abort_ms)
                except Exception:
                    pass
        self._active_listen_until = 0.0
        log.info("Voice final (%s/%s, %.0f ms): %r", res.engine, res.device, res.elapsed_ms, res.text)
        self._emit_bus(
            "final",
            {
                "text": res.text,
                "engine": res.engine,
                "device": res.device,
                "language": res.language,
                "elapsed_ms": res.elapsed_ms,
                "via_wake": False,
            },
        )
        self._dispatch_final_cb(res.text)

    def _stt_loop(self) -> None:
        while not self._stop_event.is_set():
            self._work_event.wait(timeout=0.1)
            self._work_event.clear()

            # Fire listen-timeout event once when a standalone wake window expires with no command.
            if self._active_listen_until > 0.0 and time.monotonic() >= self._active_listen_until:
                self._active_listen_until = 0.0
                log.info("Active listening window timed out without command")
                self._emit_bus("listen_timeout", {})
                if self._cb_listen_timeout:
                    try:
                        self._cb_listen_timeout()
                    except Exception:
                        pass

            while not self._stop_event.is_set():
                final_job = None
                partial_job = None
                with self._job_lock:
                    if self._final_queue:
                        final_job = self._final_queue.popleft()
                        self._in_flight += 1
                    elif self._pending_partial is not None:
                        partial_job = self._pending_partial
                        self._pending_partial = None
                        self._in_flight += 1

                if final_job is not None:
                    _, audio, lang_hint, force_direct = final_job
                    try:
                        self._process_final_utterance(audio, lang_hint, force_direct)
                    except Exception as exc:
                        self._last_error = str(exc)
                    finally:
                        with self._job_lock:
                            self._in_flight = max(0, self._in_flight - 1)
                            self._idle_cond.notify_all()
                    continue

                if partial_job is not None:
                    utt_id, audio, lang_hint = partial_job
                    try:
                        with self._job_lock:
                            if utt_id != self._utt_id:
                                continue
                        res = self._transcribe_with_routing(
                            audio,
                            language=self.config.language,
                            is_final=False,
                            lang_hint=lang_hint,
                        )
                        emit_text: str | None = None
                        with self._job_lock:
                            if utt_id != self._utt_id:
                                continue
                            if res.language and res.language_probability >= 0.65:
                                self._last_partial_lang = (res.language, res.language_probability)
                            if res.text:
                                norm = normalize_for_diff(res.text)
                                if norm and norm != self._last_partial_norm:
                                    self._last_partial_norm = norm
                                    emit_text = res.text
                        if emit_text:
                            self._emit_bus("partial", {"text": emit_text, "engine": res.engine})
                            if self._cb_partial:
                                try:
                                    self._cb_partial(emit_text)
                                except Exception:
                                    pass
                    except Exception as exc:
                        self._last_error = str(exc)
                    finally:
                        with self._job_lock:
                            self._in_flight = max(0, self._in_flight - 1)
                            self._idle_cond.notify_all()
                    continue

                break

    def __enter__(self) -> "UnifiedVoiceEngine":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()
