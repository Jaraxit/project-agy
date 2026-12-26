"""Unified 3-tier TTS engine with voice/rate honoring and sub-5 ms barge-in abort.

Synthesis chain (`provider="auto"`):
  1. `local_piper`: Offline `sherpa_onnx` + Piper Dmitri resolved from `<models_dir>`
     (~30-100 ms, zero network, strips espeak `(en)`/`(ru)` markers, honors `rate` via `speed`!).
  2. `edge`: `edge_tts` (`ru-RU-SvetlanaNeural`, `ru-RU-DmitryNeural`, `en-US-AndrewNeural`, ...)
     decoded in memory via pure-ctypes Windows Media Foundation (zero ffmpeg / PyAV).
  3. `sapi`: Windows SAPI5 (`SpMemoryStream` -> float32 PCM) honoring voice hint and rate.

Playback uses a dedicated chunked `sounddevice.OutputStream` (~20 ms blocks) so `stop()` aborts
in <5 ms without interfering with active microphone capture.
"""

from __future__ import annotations

import asyncio
import ctypes
from collections import deque
from dataclasses import dataclass
import logging
import os
import queue
import re
import threading
import time
import unicodedata
from typing import Any, Callable

import numpy as np

from .audio_utils import (
    clean_text_for_speech,
    decode_mp3_to_pcm_windows,
    discover_local_piper_assets,
    encode_wav_bytes,
    rate_to_speed_factor,
    speed_factor_to_rate,
    strip_espeak_markers,
)
from .stt_unified import AUDIO_IO_LOCK, _ACTIVE_OUTPUT_STREAMS, register_output_stream_active

log = logging.getLogger("project_agy.voice.tts")

# espeak-ng.dll keeps process-global state; serialize init and phonemization.
_ESPEAK_LOCK = threading.Lock()
_ESPEAK_LIB: Any = None


def _run_coro_sync(coro: Any, timeout_s: float) -> Any:
    """Run an async coroutine safely whether or not an asyncio event loop is active."""
    try:
        asyncio.get_running_loop()
        in_loop = True
    except RuntimeError:
        in_loop = False

    if not in_loop:
        return asyncio.run(asyncio.wait_for(coro, timeout=timeout_s))

    result_box: list[Any] = []
    error_box: list[BaseException] = []

    def _runner() -> None:
        try:
            result_box.append(asyncio.run(asyncio.wait_for(coro, timeout=timeout_s)))
        except BaseException as exc:
            error_box.append(exc)

    t = threading.Thread(target=_runner, name="agy-voice-edge-loop", daemon=True)
    t.start()
    t.join(timeout=timeout_s + 1.5)
    if error_box:
        raise error_box[0]
    if not result_box:
        raise TimeoutError(f"edge_tts timed out after {timeout_s:.1f}s")
    return result_box[0]


@dataclass(slots=True)
class TTSConfig:
    silent: bool = False
    provider: str = "local_piper"  # "auto" | "silero" | "local_piper" | "edge" | "sapi"
    voice: str = "ru_RU-irina-medium"
    rate: str = "+0%"
    sapi_voice_hint: str = "Irina"
    volume: float = 0.9
    max_chars: int = 240
    output_device: int | str | None = None
    models_dir: str | None = None
    edge_timeout_s: float = 4.0
    edge_retries: int = 2
    edge_total_budget_s: float = 5.0
    edge_fail_threshold: int = 2
    edge_cooldown_s: float = 45.0


@dataclass(slots=True)
class SynthesizedAudio:
    samples: np.ndarray
    sample_rate: int
    provider: str
    elapsed_ms: float
    decode_ms: float
    text: str
    voice: str = ""
    rate: str = ""


class UnifiedTTS:
    """Thread-safe, non-blocking, barge-in-safe 3-tier TTS controller."""

    def __init__(
        self,
        config: TTSConfig | None = None,
        *,
        on_speaking_changed: Callable[[bool], None] | None = None,
    ) -> None:
        self.config = config or TTSConfig()
        self.on_speaking_changed = on_speaking_changed

        self._silent: bool = bool(self.config.silent)
        self._provider: str = self._normalize_provider(self.config.provider)
        self._voice: str = self.config.voice or "ru-RU-SvetlanaNeural"
        self._rate: str = self._normalize_rate(self.config.rate)

        self._speaking: bool = False
        self._synthesizing: bool = False
        self._cancel_gen: int = 0
        self._gen_lock = threading.Lock()
        self._next_utt_id: int = 0

        # Edge TTS circuit breaker (prevents 22s stalls when Microsoft throttles/drops 1006)
        self._edge_cb_lock = threading.Lock()
        self._edge_fail_streak: int = 0
        self._edge_cooldown_until: float = 0.0
        self._edge_last_error: str = ""
        self._last_provider_used: str = ""
        self._last_play_error: str = ""

        # Recent spoken phrases for mic echo / self-trigger suppression
        self._spoken_lock = threading.Lock()
        self._recent_spoken: deque[tuple[float, str]] = deque(maxlen=12)
        self._last_tts_end_monotonic: float = 0.0

        self._active_stream: Any = None
        self._stream_lock = threading.Lock()

        # Lazy local Piper state
        self._piper_engine: Any = None
        self._piper_espeak: Any = None
        self._piper_assets: dict[str, str] | None = None
        self._piper_lock = threading.Lock()
        self._piper_load_ms: float = 0.0
        self._piper_error: str = ""

        # Worker queue: (utt_id, gen, text, voice, rate, provider, actor, on_done)
        self._req_queue: queue.Queue[
            tuple[int, int, str, str | None, str | None, str | None, str, Callable[[], None] | None] | None
        ] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._worker_lock = threading.Lock()
        self._shutdown: bool = False

    @staticmethod
    def _normalize_provider(provider: str | None) -> str:
        p = (provider or "auto").strip().lower()
        aliases = {
            "auto": "auto",
            "silero": "silero",
            "silero_v5": "silero",
            "silero_v4": "silero",
            "piper": "local_piper",
            "local": "local_piper",
            "local_piper": "local_piper",
            "edge": "edge",
            "edge_tts": "edge",
            "sapi": "sapi",
            "sapi5": "sapi",
        }
        if p not in aliases:
            raise ValueError(f"Unsupported TTS provider: {provider!r} (expected auto|silero|local_piper|edge|sapi)")
        return aliases[p]

    @staticmethod
    def _normalize_rate(rate: str | float | int | None) -> str:
        if rate is None:
            return "+0%"
        if isinstance(rate, (int, float)):
            return speed_factor_to_rate(float(rate))
        raw = str(rate).strip()
        if not raw:
            return "+0%"
        if raw.endswith("%"):
            return speed_factor_to_rate(rate_to_speed_factor(raw, 1.0))
        return speed_factor_to_rate(rate_to_speed_factor(raw, 1.0))

    @property
    def silent(self) -> bool:
        return self._silent

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def voice(self) -> str:
        return self._voice

    @property
    def rate(self) -> str:
        return self._rate

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    @property
    def is_synthesizing(self) -> bool:
        return self._synthesizing

    @property
    def is_busy(self) -> bool:
        return self._speaking or self._synthesizing

    @property
    def last_tts_end_monotonic(self) -> float:
        return self._last_tts_end_monotonic

    def _record_spoken_text(self, text: str) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        with self._spoken_lock:
            self._recent_spoken.append((time.monotonic(), cleaned))

    def recent_spoken_texts(self, max_age_s: float = 12.0) -> list[str]:
        cutoff = time.monotonic() - max(0.0, float(max_age_s))
        with self._spoken_lock:
            return [txt for ts, txt in self._recent_spoken if ts >= cutoff]

    def _edge_circuit_open(self) -> tuple[bool, float]:
        with self._edge_cb_lock:
            rem = self._edge_cooldown_until - time.monotonic()
            return (rem > 0.0, max(0.0, rem))

    def _edge_record_success(self) -> None:
        with self._edge_cb_lock:
            self._edge_fail_streak = 0
            self._edge_cooldown_until = 0.0
            self._edge_last_error = ""

    def _edge_record_failure(self, err: str) -> bool:
        """Record Edge failure; return True if circuit breaker just opened."""
        with self._edge_cb_lock:
            self._edge_fail_streak += 1
            self._edge_last_error = str(err or "edge_error")
            thresh = max(1, int(self.config.edge_fail_threshold))
            if self._edge_fail_streak >= thresh:
                self._edge_cooldown_until = time.monotonic() + max(5.0, float(self.config.edge_cooldown_s))
                return True
            return False

    def reset_edge_circuit(self) -> None:
        """Clear Edge TTS cooldown so the next call probes Microsoft Edge immediately."""
        self._edge_record_success()

    def set_silent(self, silent: bool) -> None:
        self._silent = bool(silent)
        self.config.silent = self._silent
        if self._silent:
            self.stop()

    def set_provider(self, provider: str) -> None:
        self._provider = self._normalize_provider(provider)
        self.config.provider = self._provider

    def set_voice(self, voice: str) -> None:
        cleaned = (voice or "").strip()
        if cleaned:
            self._voice = cleaned
            self.config.voice = cleaned

    def set_rate(self, rate: str | float | int) -> None:
        norm = self._normalize_rate(rate)
        self._rate = norm
        self.config.rate = norm

    def status(self) -> dict[str, Any]:
        assets = self._piper_assets or discover_local_piper_assets(self.config.models_dir)
        cb_open, cb_rem = self._edge_circuit_open()
        with self._edge_cb_lock:
            fail_streak = self._edge_fail_streak
            edge_err = self._edge_last_error
        return {
            "silent": self._silent,
            "provider": self._provider,
            "voice": self._voice,
            "rate": self._rate,
            "speed_factor": round(rate_to_speed_factor(self._rate, 1.0), 3),
            "speaking": self._speaking,
            "synthesizing": self._synthesizing,
            "last_provider_used": self._last_provider_used,
            "last_play_error": self._last_play_error,
            "edge_circuit_open": cb_open,
            "edge_cooldown_remaining_s": round(cb_rem, 1),
            "edge_fail_streak": fail_streak,
            "edge_last_error": edge_err,
            "edge_timeout_s": self.config.edge_timeout_s,
            "edge_total_budget_s": self.config.edge_total_budget_s,
            "local_piper_assets": bool(assets),
            "local_piper_loaded": self._piper_engine is not None,
            "local_piper_load_ms": round(self._piper_load_ms, 1),
            "local_piper_error": self._piper_error,
            "sapi_voice_hint": self.config.sapi_voice_hint,
        }

    def _set_speaking(self, state: bool) -> None:
        if state == self._speaking:
            return
        self._speaking = state
        if self.on_speaking_changed:
            try:
                self.on_speaking_changed(state)
            except Exception:
                pass

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._worker and self._worker.is_alive():
                return
            self._shutdown = False
            self._worker = threading.Thread(target=self._worker_loop, name="agy-voice-tts", daemon=True)
            self._worker.start()

    def _current_gen(self) -> int:
        with self._gen_lock:
            return self._cancel_gen

    def _is_cancelled(self, gen: int) -> bool:
        return self._shutdown or self._current_gen() != gen

    def stop(self) -> float:
        """Instant <5 ms barge-in abort: cancel queued/running synthesis and abort OutputStream."""
        t0 = time.perf_counter()
        with self._gen_lock:
            self._cancel_gen += 1

        while True:
            try:
                item = self._req_queue.get_nowait()
                if item is not None and item[7] is not None:
                    self._fire_done_async(item[7])
            except queue.Empty:
                break

        with self._stream_lock:
            stream = self._active_stream
            if stream is not None:
                try:
                    stream.abort()
                except Exception:
                    pass
        self._set_speaking(False)
        return (time.perf_counter() - t0) * 1000.0

    def close(self) -> None:
        self._shutdown = True
        self.stop()
        self._req_queue.put(None)
        if self._worker:
            self._worker.join(timeout=1.0)
            self._worker = None

    @staticmethod
    def _fire_done_async(cb: Callable[[], None] | None) -> None:
        if cb is None:
            return
        try:
            cb()
        except Exception:
            pass

    def speak(
        self,
        text: str,
        *,
        force: bool = False,
        interrupt: bool = True,
        actor: str = "nevada",
        voice: str | None = None,
        rate: str | None = None,
        provider: str | None = None,
        on_done: Callable[[], None] | None = None,
    ) -> bool:
        """Queue text for non-blocking spoken playback honoring the `silent` gate."""
        if self._silent and not force:
            return False
        cleaned = clean_text_for_speech(text, max_chars=self.config.max_chars)
        if not cleaned:
            return False

        if interrupt:
            self.stop()
        self._ensure_worker()

        with self._gen_lock:
            self._next_utt_id += 1
            utt_id = self._next_utt_id
            gen = self._cancel_gen
        self._req_queue.put((utt_id, gen, cleaned, voice, rate, provider, actor, on_done))
        return True

    def warmup(self, *, provider: str | None = None, background: bool = False) -> bool:
        target = self._normalize_provider(provider or self._provider)
        if target not in ("auto", "local_piper"):
            return True
        if background:
            t = threading.Thread(target=self._ensure_piper_loaded, name="agy-voice-tts-warmup", daemon=True)
            t.start()
            return True
        return self._ensure_piper_loaded()

    @staticmethod
    def _detect_lang_code(text: str) -> str:
        cyr = sum(1 for ch in text if "\u0400" <= ch <= "\u04ff")
        lat = sum(1 for ch in text if ("a" <= ch.lower() <= "z"))
        return "en" if lat > cyr * 1.5 and lat >= 3 else "ru"

    # ------------------------------------------------------------------
    # Backend 1: Local offline sherpa_onnx + Piper Dmitri
    # ------------------------------------------------------------------

    def _ensure_piper_loaded(self) -> bool:
        global _ESPEAK_LIB
        with self._piper_lock:
            if self._piper_engine is not None and self._piper_espeak is not None:
                return True
            self._piper_error = ""
            assets = discover_local_piper_assets(self.config.models_dir)
            if not assets:
                self._piper_error = "Local Piper assets not found under models/"
                return False
            try:
                import sherpa_onnx
            except Exception as exc:
                self._piper_error = f"sherpa_onnx unavailable: {exc}"
                return False

            t0 = time.perf_counter()
            try:
                piper_dir = assets["piper_dir"]
                if hasattr(os, "add_dll_directory"):
                    try:
                        os.add_dll_directory(piper_dir)
                    except OSError:
                        pass
                with _ESPEAK_LOCK:
                    if _ESPEAK_LIB is None:
                        lib = ctypes.CDLL(assets["espeak_dll"])
                        lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
                        lib.espeak_Initialize.restype = ctypes.c_int
                        rc = lib.espeak_Initialize(0x0002, 0, piper_dir.encode("utf-8"), 0)
                        if rc <= 0:
                            raise RuntimeError(f"espeak_Initialize failed with code {rc}")
                        lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
                        lib.espeak_SetVoiceByName.restype = ctypes.c_int
                        lib.espeak_TextToPhonemes.argtypes = [
                            ctypes.POINTER(ctypes.c_char_p),
                            ctypes.c_int,
                            ctypes.c_int,
                        ]
                        lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
                        _ESPEAK_LIB = lib
                    self._piper_espeak = _ESPEAK_LIB

                cfg = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                            model=assets["onnx_path"],
                            tokens=assets["tokens_path"],
                        ),
                        num_threads=4,
                    )
                )
                self._piper_engine = sherpa_onnx.OfflineTts(cfg)
                self._piper_assets = assets
                self._piper_load_ms = (time.perf_counter() - t0) * 1000.0
                return True
            except Exception as exc:
                self._piper_error = str(exc)
                return False

    def _synthesize_piper(self, text: str, *, voice: str, rate: str) -> SynthesizedAudio:
        if not self._ensure_piper_loaded():
            raise RuntimeError(self._piper_error or "Local Piper unavailable")
        import sherpa_onnx

        # Honor explicit English voice request (e.g. en-US-AndrewNeural) or English text
        lang = "en" if (voice.lower().startswith("en") or self._detect_lang_code(text) == "en") else "ru"
        speed = rate_to_speed_factor(rate, default=1.0)
        raw_parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", text) if p.strip()] or [text]

        t0 = time.perf_counter()
        with self._piper_lock:
            with _ESPEAK_LOCK:
                self._piper_espeak.espeak_SetVoiceByName(b"en-us" if lang == "en" else b"ru")
                sentences: list[list[int]] = []
                for part in raw_parts:
                    buf = ctypes.create_string_buffer(part.encode("utf-8"))
                    ptr = ctypes.c_char_p(ctypes.addressof(buf))
                    clause_ipa: list[str] = []
                    while ptr.value:
                        p = self._piper_espeak.espeak_TextToPhonemes(ctypes.byref(ptr), 1, 2)
                        if p:
                            raw_ipa = strip_espeak_markers(p.decode("utf-8", errors="ignore"))
                            clause_ipa.append(raw_ipa)
                    joined = unicodedata.normalize("NFD", " ".join(clause_ipa).strip())
                    if joined:
                        sentences.append([ord(c) for c in joined])
            if not sentences:
                return SynthesizedAudio(
                    np.zeros(0, dtype=np.float32), 22050, "local_piper", 0.0, 0.0, text, "ru_RU-irina-medium", rate
                )
            gcfg = sherpa_onnx.GenerationConfig()
            gcfg.sid = 0
            gcfg.speed = float(speed)
            gcfg.phoneme_codepoints = sentences
            audio = self._piper_engine.generate("", gcfg)

        samples = np.asarray(audio.samples, dtype=np.float32)
        sr = int(audio.sample_rate)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SynthesizedAudio(samples, sr, "local_piper", elapsed_ms, 0.0, text, "ru_RU-irina-medium", rate)

    # ------------------------------------------------------------------
    # Backend 2: edge_tts + Windows Media Foundation MP3 -> PCM decoder
    # ------------------------------------------------------------------

    def _synthesize_silero(self, text: str, *, voice: str, rate: str) -> SynthesizedAudio:
        """Offline Russian neural TTS via Silero TTS v5_ru on CPU (~275–400 ms, 0 MB VRAM)."""
        import torch

        vlow = (voice or "baya").strip().lower()
        for prefix in ("silero_v5:", "silero_v4:", "silero:"):
            if vlow.startswith(prefix):
                vlow = vlow[len(prefix):]
        spk = vlow if vlow in ("baya", "kseniya", "xenia", "aidar", "eugene") else "baya"

        t0 = time.perf_counter()
        if getattr(self, "_silero_model", None) is None:
            torch.set_num_threads(min(4, max(1, (os.cpu_count() or 4))))
            model, _ = torch.hub.load(
                repo_or_dir="snakers4/silero-models",
                model="silero_tts",
                language="ru",
                speaker="v5_ru",
                trust_repo=True,
            )
            model.to(torch.device("cpu"))
            self._silero_model = model
        model = self._silero_model
        audio_t = model.apply_tts(text=text, speaker=spk, sample_rate=48000)
        samples = audio_t.detach().cpu().numpy().astype(np.float32).reshape(-1)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SynthesizedAudio(
            samples=samples,
            sample_rate=48000,
            provider="silero",
            elapsed_ms=elapsed_ms,
            decode_ms=0.0,
            text=text,
            voice=spk,
            rate=rate,
        )

    def _resolve_edge_voice(self, text: str, requested_voice: str) -> str:
        v = (requested_voice or self._voice or "ru-RU-DmitryNeural").strip()
        low = v.lower()
        # Clean shorthand aliases -> exact Microsoft neural voices
        aliases = {
            "svetlana": "ru-RU-SvetlanaNeural",
            "ru-ru-svetlananeural": "ru-RU-SvetlanaNeural",
            "dmitry": "ru-RU-DmitryNeural",
            "dmitri": "ru-RU-DmitryNeural",
            "ru-ru-dmitryneural": "ru-RU-DmitryNeural",
            "ru-ru-dmitri-medium": "ru-RU-DmitryNeural",
            "andrew": "en-US-AndrewNeural",
            "en-us-andrewneural": "en-US-AndrewNeural",
        }
        resolved = aliases.get(low, v)
        if self._detect_lang_code(text) == "en" and resolved.lower().startswith("ru-"):
            return "en-US-AndrewNeural"
        return resolved

    def _synthesize_edge(
        self,
        text: str,
        *,
        voice: str,
        rate: str,
        cancel_gen: int | None = None,
    ) -> SynthesizedAudio:
        import edge_tts

        resolved_voice = self._resolve_edge_voice(text, voice)
        resolved_rate = self._normalize_rate(rate)

        async def _fetch_mp3() -> bytes:
            comm = edge_tts.Communicate(text, voice=resolved_voice, rate=resolved_rate)
            chunks: list[bytes] = []
            async for msg in comm.stream():
                if cancel_gen is not None and self._is_cancelled(cancel_gen):
                    return b""
                if msg["type"] == "audio":
                    chunks.append(msg["data"])
            return b"".join(chunks)

        t0 = time.perf_counter()
        mp3_bytes = b""
        last_err: Exception | None = None
        attempts = max(1, int(self.config.edge_retries))
        total_budget = max(1.0, float(self.config.edge_total_budget_s))
        wall_deadline = time.monotonic() + total_budget
        for attempt in range(attempts):
            if cancel_gen is not None and self._is_cancelled(cancel_gen):
                return SynthesizedAudio(
                    np.zeros(0, dtype=np.float32), 24000, "edge", 0.0, 0.0, text, resolved_voice, resolved_rate
                )
            rem = wall_deadline - time.monotonic()
            if rem <= 0.15:
                if last_err is None:
                    last_err = TimeoutError(f"edge_tts total budget exhausted ({total_budget:.1f}s)")
                break
            req_timeout = max(0.5, min(float(self.config.edge_timeout_s), rem))
            try:
                mp3_bytes = _run_coro_sync(_fetch_mp3(), req_timeout)
                # Re-check cancellation BEFORE raising empty-audio warning or tripping circuit breaker!
                if cancel_gen is not None and self._is_cancelled(cancel_gen):
                    return SynthesizedAudio(
                        np.zeros(0, dtype=np.float32), 24000, "edge", 0.0, 0.0, text, resolved_voice, resolved_rate
                    )
                if mp3_bytes:
                    break
                last_err = RuntimeError("edge_tts returned empty audio")
            except Exception as exc:
                if cancel_gen is not None and self._is_cancelled(cancel_gen):
                    return SynthesizedAudio(
                        np.zeros(0, dtype=np.float32), 24000, "edge", 0.0, 0.0, text, resolved_voice, resolved_rate
                    )
                last_err = exc
                if attempt + 1 < attempts:
                    backoff_s = min(0.25 * (attempt + 1), max(0.0, wall_deadline - time.monotonic() - 0.5))
                    log.debug(
                        "edge_tts attempt %d/%d failed (%s); retrying in %.2fs",
                        attempt + 1, attempts, exc, backoff_s,
                    )
                    deadline = time.monotonic() + backoff_s
                    while time.monotonic() < deadline:
                        if cancel_gen is not None and self._is_cancelled(cancel_gen):
                            return SynthesizedAudio(
                                np.zeros(0, dtype=np.float32), 24000, "edge", 0.0, 0.0, text, resolved_voice, resolved_rate
                            )
                        time.sleep(0.05)
        if not mp3_bytes:
            if cancel_gen is not None and self._is_cancelled(cancel_gen):
                return SynthesizedAudio(
                    np.zeros(0, dtype=np.float32), 24000, "edge", 0.0, 0.0, text, resolved_voice, resolved_rate
                )
            if last_err is not None:
                raise last_err
            raise RuntimeError("edge_tts returned empty audio")

        td = time.perf_counter()
        pcm, sr = decode_mp3_to_pcm_windows(mp3_bytes)
        decode_ms = (time.perf_counter() - td) * 1000.0
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SynthesizedAudio(pcm, sr, "edge", elapsed_ms, decode_ms, text, resolved_voice, resolved_rate)

    # ------------------------------------------------------------------
    # Backend 3: Windows SAPI5 SpMemoryStream -> PCM
    # ------------------------------------------------------------------

    def _synthesize_sapi(self, text: str, *, voice: str, rate: str) -> SynthesizedAudio:
        import pythoncom
        import win32com.client

        speed = rate_to_speed_factor(rate, default=1.0)
        v_low = (voice or "").lower()
        is_en = v_low.startswith("en") or "andrew" in v_low or self._detect_lang_code(text) == "en"

        if "svetlana" in v_low or "irina" in v_low:
            hint_order = ["irina", "svetlana", "russian"]
        elif "dmitr" in v_low or "pavel" in v_low:
            hint_order = ["pavel", "dmitr", "irina", "russian"]
        else:
            hint_order = [self.config.sapi_voice_hint.lower(), "irina", "russian"]

        t0 = time.perf_counter()
        pythoncom.CoInitialize()
        try:
            sp = win32com.client.Dispatch("SAPI.SpVoice")
            voices = sp.GetVoices()
            chosen = None
            chosen_desc = ""
            if is_en:
                for i in range(voices.Count):
                    v = voices.Item(i)
                    desc = v.GetDescription()
                    if "english" in desc.lower():
                        chosen, chosen_desc = v, desc
                        break
            else:
                for hint in hint_order:
                    for i in range(voices.Count):
                        v = voices.Item(i)
                        desc = v.GetDescription()
                        if hint and hint in desc.lower():
                            chosen, chosen_desc = v, desc
                            break
                    if chosen is not None:
                        break
            if chosen is not None:
                sp.Voice = chosen
            sp.Rate = max(-10, min(10, int(round((speed - 1.0) * 12.0))))
            sp.Volume = max(0, min(100, int(round(self.config.volume * 100))))

            mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
            fmt = win32com.client.Dispatch("SAPI.SpAudioFormat")
            fmt.Type = 22  # SAFT22kHz16BitMono
            mem.Format = fmt
            sp.AudioOutputStream = mem
            sp.Speak(text)
            raw = bytes(mem.GetData())
            pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return SynthesizedAudio(pcm, 22050, "sapi", elapsed_ms, 0.0, text, chosen_desc or "sapi-default", rate)
        finally:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Public synthesis APIs
    # ------------------------------------------------------------------

    def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        rate: str | None = None,
        provider: str | None = None,
        cancel_gen: int | None = None,
    ) -> SynthesizedAudio:
        """Synthesize text directly to mono float32 PCM honoring voice/rate/provider."""
        cleaned = clean_text_for_speech(text, max_chars=self.config.max_chars)
        use_voice = (voice or self._voice or "ru-RU-DmitryNeural").strip()
        use_rate = self._normalize_rate(rate if rate is not None else self._rate)
        if not cleaned:
            return SynthesizedAudio(np.zeros(0, dtype=np.float32), 22050, "none", 0.0, 0.0, "", use_voice, use_rate)

        req = self._normalize_provider(provider or self._provider)
        if req == "silero":
            chain = ["silero", "local_piper", "sapi"]
        elif req == "edge":
            # Honor Edge first (with transient retry), falling back to Silero/Piper/SAPI.
            chain = ["edge", "silero", "sapi", "local_piper"]
        elif req == "auto":
            if use_voice.lower().startswith("silero") or use_voice.lower() in ("baya", "kseniya", "xenia", "aidar", "eugene"):
                chain = ["silero", "local_piper", "sapi"]
            elif "svetlana" in use_voice.lower():
                chain = ["silero", "edge", "sapi", "local_piper"]
            else:
                chain = ["local_piper", "silero", "sapi"]
        else:
            chain = [req]

        errors: list[str] = []
        edge_cb_open, edge_cb_rem = self._edge_circuit_open()
        for name in chain:
            if cancel_gen is not None and self._is_cancelled(cancel_gen):
                return SynthesizedAudio(np.zeros(0, dtype=np.float32), 22050, name, 0.0, 0.0, cleaned, use_voice, use_rate)
            if name == "edge" and edge_cb_open and len(chain) > 1:
                log.debug("TTS edge circuit open (%.1fs left); skipping straight to fallback", edge_cb_rem)
                errors.append(f"edge: cooldown ({edge_cb_rem:.1f}s remaining)")
                continue
            try:
                if name == "silero":
                    res = self._synthesize_silero(cleaned, voice=use_voice, rate=use_rate)
                elif name == "local_piper":
                    res = self._synthesize_piper(cleaned, voice=use_voice, rate=use_rate)
                elif name == "edge":
                    res = self._synthesize_edge(cleaned, voice=use_voice, rate=use_rate, cancel_gen=cancel_gen)
                    if cancel_gen is None or not self._is_cancelled(cancel_gen):
                        self._edge_record_success()
                elif name == "sapi":
                    res = self._synthesize_sapi(cleaned, voice=use_voice, rate=use_rate)
                else:
                    continue
                if cancel_gen is None or not self._is_cancelled(cancel_gen):
                    self._last_provider_used = res.provider
                    if name != chain[0]:
                        log.info("TTS fallback succeeded via %s (%s, %.0f ms)", res.provider, res.voice, res.elapsed_ms)
                return res
            except Exception as exc:
                if cancel_gen is not None and self._is_cancelled(cancel_gen):
                    return SynthesizedAudio(np.zeros(0, dtype=np.float32), 22050, name, 0.0, 0.0, cleaned, use_voice, use_rate)
                err_msg = str(exc).strip() or f"{type(exc).__name__} (timeout/no details)"
                if name == "edge":
                    opened = self._edge_record_failure(err_msg)
                    if opened:
                        log.warning(
                            "TTS provider edge failed (%s); circuit open for %.0fs -> fast fallback",
                            err_msg, float(self.config.edge_cooldown_s),
                        )
                    else:
                        log.warning("TTS provider edge failed: %s", err_msg)
                else:
                    log.warning("TTS provider %s failed: %s", name, err_msg)
                errors.append(f"{name}: {err_msg}")

        raise RuntimeError("All TTS providers failed: " + " | ".join(errors))

    def synthesize_wav_bytes(
        self,
        text: str,
        *,
        voice: str | None = None,
        rate: str | None = None,
        provider: str | None = None,
    ) -> tuple[bytes, str]:
        """Synthesize speech to PCM16 WAV bytes and return `(wav_bytes, provider_used)`."""
        res = self.synthesize(text, voice=voice, rate=rate, provider=provider)
        if res.samples.size == 0:
            return b"", res.provider
        return encode_wav_bytes(res.samples, res.sample_rate), res.provider

    # ------------------------------------------------------------------
    # Chunked OutputStream playback (<5 ms abort, PortAudio-safe)
    # ------------------------------------------------------------------

    def _play_pcm(self, samples: np.ndarray, sample_rate: int, gen: int) -> None:
        if samples.size == 0 or self._is_cancelled(gen):
            return
        import sounddevice as sd

        audio = np.clip(
            np.asarray(samples, dtype=np.float32).reshape(-1) * float(self.config.volume),
            -1.0,
            1.0,
        )
        chunk_size = max(256, int(round(sample_rate * 0.02)))  # ~20 ms blocks

        stream = None
        stream_registered = False
        import voice.stt_unified as _stt_mod
        for open_attempt in range(2):
            with AUDIO_IO_LOCK:
                if self._is_cancelled(gen):
                    return
                try:
                    stream = sd.OutputStream(
                        samplerate=sample_rate,
                        channels=1,
                        dtype="float32",
                        blocksize=chunk_size,
                        device=self.config.output_device,
                    )
                    _stt_mod._ACTIVE_OUTPUT_STREAMS += 1
                    stream_registered = True
                    break
                except Exception as exc:
                    self._last_play_error = str(exc)
                    log.warning("TTS OutputStream open failed (attempt %d/2): %s", open_attempt + 1, exc)
            if open_attempt == 0 and self.config.output_device is None:
                _stt_mod.reinit_portaudio_if_idle(wait_s=0.5)
        if stream is None:
            return

        with self._stream_lock:
            if self._is_cancelled(gen):
                with AUDIO_IO_LOCK:
                    try:
                        stream.close()
                    except Exception:
                        pass
                    if stream_registered:
                        _stt_mod._ACTIVE_OUTPUT_STREAMS = max(0, _stt_mod._ACTIVE_OUTPUT_STREAMS - 1)
                        stream_registered = False
                return
            self._active_stream = stream

        self._set_speaking(True)
        try:
            with AUDIO_IO_LOCK:
                if self._is_cancelled(gen):
                    return
                stream.start()
            pos = 0
            while pos < audio.size and not self._is_cancelled(gen):
                end = min(audio.size, pos + chunk_size)
                block = audio[pos:end].reshape(-1, 1)
                if block.shape[0] < chunk_size:
                    padded = np.zeros((chunk_size, 1), dtype=np.float32)
                    padded[: block.shape[0], :] = block
                    block = padded
                stream.write(block)
                pos = end
            self._last_play_error = ""
        except Exception as exc:
            if not self._is_cancelled(gen):
                self._last_play_error = str(exc)
                log.warning("TTS playback error: %s", exc)
        finally:
            with self._stream_lock:
                if self._active_stream is stream:
                    self._active_stream = None
                with AUDIO_IO_LOCK:
                    try:
                        if self._is_cancelled(gen):
                            stream.abort()
                        else:
                            stream.stop()
                    except Exception:
                        pass
                    try:
                        stream.close()
                    except Exception:
                        pass
            if stream_registered:
                register_output_stream_active(-1)
            self._last_tts_end_monotonic = time.monotonic()
            if self._current_gen() == gen:
                self._set_speaking(False)

    def _worker_loop(self) -> None:
        while not self._shutdown:
            item = self._req_queue.get()
            if item is None:
                break
            _, gen, text, voice, rate, provider, _actor, on_done = item
            try:
                if self._is_cancelled(gen):
                    continue
                self._record_spoken_text(text)
                self._synthesizing = True
                synth = self.synthesize(text, voice=voice, rate=rate, provider=provider, cancel_gen=gen)
                self._synthesizing = False
                if synth.samples.size > 0 and not self._is_cancelled(gen):
                    self._record_spoken_text(text)
                    self._play_pcm(synth.samples, synth.sample_rate, gen)
            except Exception as exc:
                self._synthesizing = False
                log.warning("TTS worker error: %s", exc)
                if self._current_gen() == gen:
                    self._set_speaking(False)
            finally:
                self._synthesizing = False
                self._fire_done_async(on_done)
