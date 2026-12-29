"""Unified 3-tier offline TTS engine with voice/rate honoring and sub-5 ms barge-in abort.

Synthesis chain (`provider="auto"`):
  1. `silero`: Offline `Silero TTS v5_ru` (`baya` / `kseniya` / `xenia`, 48 kHz CPU, ~350 ms warm).
  2. `local_piper`: Offline `sherpa_onnx` + Piper (`ru_RU-irina-medium` / `ru_RU-dmitri-medium`, ~30–100 ms).
  3. `sapi`: Windows SAPI5 (`SpMemoryStream` -> float32 PCM) honoring voice hint and rate.

Playback uses a dedicated chunked `sounddevice.OutputStream` (~20 ms blocks) so `stop()` aborts
in <5 ms without interfering with active microphone capture.
"""

from __future__ import annotations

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
    discover_local_piper_assets,
    encode_wav_bytes,
    rate_to_speed_factor,
    speed_factor_to_rate,
    strip_espeak_markers,
)
from .stt_unified import AUDIO_IO_LOCK, register_output_stream_active

log = logging.getLogger("project_agy.voice.tts")

# espeak-ng.dll keeps process-global state; serialize init and phonemization.
_ESPEAK_LOCK = threading.Lock()
_ESPEAK_LIB: Any = None
# torch.hub / torch.set_num_threads mutate process-global state; serialize hub loads.
_TORCH_HUB_GLOBAL_LOCK = threading.Lock()
_SILERO_SPEAKERS = ("baya", "kseniya", "xenia", "aidar", "eugene")


@dataclass(slots=True)
class TTSConfig:
    silent: bool = False
    provider: str = "silero"  # "auto" | "silero" | "local_piper" | "sapi"
    voice: str = "baya"
    rate: str = "+0%"
    sapi_voice_hint: str = "Irina"
    volume: float = 0.9
    max_chars: int = 240
    output_device: int | str | None = None
    models_dir: str | None = None


@dataclass(slots=True)
class SynthesizedAudio:
    samples: np.ndarray
    sample_rate: int
    provider: str
    elapsed_ms: float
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
        self._voice: str = self.config.voice or "baya"
        self._rate: str = self._normalize_rate(self.config.rate)

        self._speaking: bool = False
        self._synthesizing: bool = False
        self._cancel_gen: int = 0
        self._gen_lock = threading.Lock()

        self._last_provider_used: str = ""
        self._last_play_error: str = ""

        # Recent spoken phrases for mic echo / self-trigger suppression
        self._spoken_lock = threading.Lock()
        self._recent_spoken: deque[tuple[float, str]] = deque(maxlen=12)
        self._last_tts_end_monotonic: float = 0.0

        self._active_stream: Any = None
        self._stream_lock = threading.Lock()

        # Lazy local Piper state (cached per ONNX voice path)
        self._piper_engines: dict[str, tuple[Any, dict[str, str]]] = {}
        self._piper_engine: Any = None
        self._piper_espeak: Any = None
        self._piper_assets: dict[str, str] | None = None
        self._piper_lock = threading.Lock()
        self._silero_lock = threading.Lock()
        self._sapi_cache_lock = threading.Lock()
        self._sapi_voice_meta: list[tuple[str, str, str]] | None = None
        self._piper_load_ms: float = 0.0
        self._piper_error: str = ""

        # Worker queue: (gen, text, voice, rate, provider, actor, on_done)
        self._req_queue: queue.Queue[
            tuple[int, str, str | None, str | None, str | None, str, Callable[[], None] | None] | None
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
            "sapi": "sapi",
            "sapi5": "sapi",
        }
        if p in aliases:
            return aliases[p]
        # Legacy removed cloud providers fall back cleanly to offline auto routing.
        if p in ("edge", "edge_tts"):
            return "auto"
        raise ValueError(f"Unsupported TTS provider: {provider!r} (expected auto|silero|local_piper|sapi)")

    @staticmethod
    def _normalize_rate(rate: str | float | int | None) -> str:
        if rate is None:
            return "+0%"
        if isinstance(rate, (int, float)):
            return speed_factor_to_rate(float(rate))
        raw = str(rate).strip()
        if not raw:
            return "+0%"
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

        pending_cbs: list[Callable[[], None]] = []
        while True:
            try:
                item = self._req_queue.get_nowait()
                if item is not None and item[6] is not None:
                    pending_cbs.append(item[6])
            except queue.Empty:
                break

        with self._stream_lock:
            stream = self._active_stream
            if stream is not None:
                with AUDIO_IO_LOCK:
                    try:
                        stream.abort()
                    except Exception:
                        pass
        self._set_speaking(False)
        for cb in pending_cbs:
            self._fire_done_async(cb)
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

        def _run() -> None:
            try:
                cb()
            except Exception:
                pass

        try:
            threading.Thread(target=_run, name="agy-voice-tts-done", daemon=True).start()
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
            gen = self._cancel_gen
        self._req_queue.put((gen, cleaned, voice, rate, provider, actor, on_done))
        return True

    @staticmethod
    def _resolve_silero_speaker(voice: str | None) -> str:
        vlow = (voice or "baya").strip().lower()
        for prefix in ("silero_v5:", "silero_v4:", "silero:"):
            if vlow.startswith(prefix):
                vlow = vlow[len(prefix):]
        return vlow if vlow in _SILERO_SPEAKERS else "baya"

    def warmup(self, *, provider: str | None = None, background: bool = False) -> bool:
        target = self._normalize_provider(provider or self._provider)
        if target not in ("auto", "local_piper", "silero"):
            return True

        def _do_warm() -> bool:
            ok = True
            if target in ("auto", "silero"):
                from core.ssl_utils import find_silero_v5_pt

                # Pre-warm Silero v5_ru when already downloaded locally (never trigger an unexpected download).
                if find_silero_v5_pt(getattr(self.config, "models_dir", None)) is not None:
                    try:
                        model = self._ensure_silero_loaded()
                        spk = self._resolve_silero_speaker(self._voice)
                        with self._silero_lock:
                            model.apply_tts(text="ок.", speaker=spk, sample_rate=48000)
                    except Exception as exc:
                        log.warning("Silero v5 warmup failed: %s", exc)
                        ok = False
                elif target == "silero":
                    ok = False
            if target in ("auto", "local_piper"):
                if target == "local_piper":
                    ok = self._ensure_piper_loaded()
                elif not ok:
                    ok = self._ensure_piper_loaded()
            return ok

        if background:
            t = threading.Thread(target=_do_warm, name="agy-voice-tts-warmup", daemon=True)
            t.start()
            return True
        return _do_warm()

    @staticmethod
    def _detect_lang_code(text: str) -> str:
        cyr = sum(1 for ch in text if "\u0400" <= ch <= "\u04ff")
        lat = sum(1 for ch in text if ("a" <= ch.lower() <= "z"))
        return "en" if (cyr == 0 and lat >= 3) or (lat > cyr * 4 and cyr <= 2 and lat >= 6) else "ru"

    # ------------------------------------------------------------------
    # Backend 1: Local offline sherpa_onnx + Piper Dmitri
    # ------------------------------------------------------------------

    def _ensure_piper_loaded(self, voice_name: str | None = None) -> bool:
        global _ESPEAK_LIB
        with self._piper_lock:
            assets = discover_local_piper_assets(self.config.models_dir, voice_name=voice_name or self._voice)
            if not assets:
                self._piper_error = "Local Piper assets not found under models/"
                return False
            onnx_key = assets["onnx_path"]
            cached = self._piper_engines.get(onnx_key)
            if cached is not None and self._piper_espeak is not None:
                self._piper_engine, self._piper_assets = cached
                return True
            self._piper_error = ""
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
                            model=onnx_key,
                            tokens=assets["tokens_path"],
                        ),
                        num_threads=4,
                    )
                )
                engine = sherpa_onnx.OfflineTts(cfg)
                self._piper_engines[onnx_key] = (engine, assets)
                self._piper_engine = engine
                self._piper_assets = assets
                self._piper_load_ms = (time.perf_counter() - t0) * 1000.0
                return True
            except Exception as exc:
                self._piper_error = str(exc)
                return False

    def _synthesize_piper(self, text: str, *, voice: str, rate: str) -> SynthesizedAudio:
        if not self._ensure_piper_loaded(voice_name=voice):
            raise RuntimeError(self._piper_error or "Local Piper unavailable")
        import sherpa_onnx

        speed = rate_to_speed_factor(rate, default=1.0)
        raw_parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", text) if p.strip()] or [text]

        t0 = time.perf_counter()
        with self._piper_lock:
            assets = discover_local_piper_assets(self.config.models_dir, voice_name=voice or self._voice)
            cached = self._piper_engines.get(assets["onnx_path"]) if assets else None
            if cached is not None:
                engine, active_assets = cached
            else:
                engine, active_assets = self._piper_engine, (self._piper_assets or {})
            if engine is None:
                raise RuntimeError(self._piper_error or "Local Piper unavailable")
            active_voice = active_assets.get("voice", voice or "ru_RU-irina-medium")
            want_en = active_voice.lower().startswith("en")
            if self._detect_lang_code(text) == "en" and not want_en:
                raise RuntimeError("No English Piper voice loaded — falling back to Windows SAPI")
            lang = "en" if want_en else "ru"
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
                    np.zeros(0, dtype=np.float32), 22050, "local_piper", 0.0, text, active_voice, rate
                )
            gcfg = sherpa_onnx.GenerationConfig()
            gcfg.sid = 0
            gcfg.speed = float(speed)
            gcfg.phoneme_codepoints = sentences
            audio = engine.generate("", gcfg)

        samples = np.asarray(audio.samples, dtype=np.float32)
        sr = int(audio.sample_rate)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SynthesizedAudio(samples, sr, "local_piper", elapsed_ms, text, active_voice, rate)

    # ------------------------------------------------------------------
    # Backend 2: Offline Silero TTS v5_ru (CPU, 48 kHz)
    # ------------------------------------------------------------------

    def _ensure_silero_loaded(self) -> Any:
        import torch
        from core.ssl_utils import apply_certifi_env, find_silero_v5_pt, safe_torch_hub_dir

        with self._silero_lock:
            model = getattr(self, "_silero_model", None)
            if model is not None:
                return model
            now = time.monotonic()
            fail_until = float(getattr(self, "_silero_fail_until", 0.0) or 0.0)
            if now < fail_until:
                raise RuntimeError("Silero v5 temporarily skipped after load error (falling back to Piper/SAPI).")
            try:
                # Serialize global torch.hub / env / thread mutations across the whole process
                # without monkey-patching ssl._create_default_https_context (apply_certifi_env sets SSL_CERT_FILE).
                with _TORCH_HUB_GLOBAL_LOCK:
                    apply_certifi_env()
                    models_dir = getattr(self.config, "models_dir", None)
                    hub_dir = safe_torch_hub_dir(models_dir)
                    torch_home = str(hub_dir.parent) if hub_dir.name == "hub" else str(hub_dir)
                    os.environ.setdefault("TORCH_HOME", torch_home)
                    torch.set_num_threads(min(4, max(1, (os.cpu_count() or 4))))
                    torch.hub.set_dir(str(hub_dir))
                    local_repo = hub_dir / "snakers4_silero-models_master"
                    has_local = local_repo.is_dir() and find_silero_v5_pt(models_dir) is not None
                    if has_local:
                        try:
                            model, _ = torch.hub.load(
                                repo_or_dir=str(local_repo),
                                model="silero_tts",
                                language="ru",
                                speaker="v5_ru",
                                source="local",
                                trust_repo=True,
                            )
                        except Exception as local_exc:
                            log.warning("Silero local cache load failed (%s); falling back to github hub", local_exc)
                            model, _ = torch.hub.load(
                                repo_or_dir="snakers4/silero-models",
                                model="silero_tts",
                                language="ru",
                                speaker="v5_ru",
                                trust_repo=True,
                            )
                    else:
                        model, _ = torch.hub.load(
                            repo_or_dir="snakers4/silero-models",
                            model="silero_tts",
                            language="ru",
                            speaker="v5_ru",
                            trust_repo=True,
                        )
                model.to(torch.device("cpu"))
                self._silero_model = model
                self._silero_fail_until = 0.0
                return model
            except Exception:
                self._silero_fail_until = time.monotonic() + 120.0
                raise

    def _synthesize_silero(self, text: str, *, voice: str, rate: str) -> SynthesizedAudio:
        """Offline Russian neural TTS via Silero TTS v5_ru on CPU (~100–350 ms warm, 0 MB VRAM)."""
        spk = self._resolve_silero_speaker(voice)

        t0 = time.perf_counter()
        speed = rate_to_speed_factor(rate, default=1.0)
        use_ssml = abs(speed - 1.0) > 0.03
        model = self._ensure_silero_loaded()
        with self._silero_lock:
            if use_ssml:
                from xml.sax.saxutils import escape as _xml_escape
                pct = max(50, min(200, int(round(speed * 100))))
                ssml = f'<speak><prosody rate="{pct}%">{_xml_escape(text)}</prosody></speak>'
                try:
                    audio_t = model.apply_tts(ssml_text=ssml, speaker=spk, sample_rate=48000)
                except Exception:
                    audio_t = model.apply_tts(text=text, speaker=spk, sample_rate=48000)
            else:
                audio_t = model.apply_tts(text=text, speaker=spk, sample_rate=48000)
        samples = audio_t.detach().cpu().numpy().astype(np.float32).reshape(-1)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SynthesizedAudio(
            samples=samples,
            sample_rate=48000,
            provider="silero",
            elapsed_ms=elapsed_ms,
            text=text,
            voice=spk,
            rate=rate,
        )

    # ------------------------------------------------------------------
    # Backend 3: Windows SAPI5 SpMemoryStream -> PCM
    # ------------------------------------------------------------------

    def _synthesize_sapi(self, text: str, *, voice: str, rate: str) -> SynthesizedAudio:
        import pythoncom
        import win32com.client

        speed = rate_to_speed_factor(rate, default=1.0)
        v_low = (voice or "").lower()
        is_en = v_low.startswith("en") or self._detect_lang_code(text) == "en"

        if "irina" in v_low:
            hint_order = ["irina", "russian"]
        elif "dmitr" in v_low or "pavel" in v_low:
            hint_order = ["pavel", "dmitr", "irina", "russian"]
        else:
            hint_order = [self.config.sapi_voice_hint.lower(), "irina", "russian"]

        t0 = time.perf_counter()
        co_inited = False
        try:
            pythoncom.CoInitialize()
            co_inited = True
        except Exception as exc:
            # RPC_E_CHANGED_MODE (-2147417850): COM already initialized as MTA on this thread — continue safely.
            if getattr(exc, "hresult", None) != -2147417850:
                raise
        try:
            sp = voices = chosen = v = tok = mem = fmt = None
            try:
                sp = win32com.client.Dispatch("SAPI.SpVoice")
                with self._sapi_cache_lock:
                    cached_meta = self._sapi_voice_meta
                if cached_meta is None:
                    voices = sp.GetVoices()
                    cached_meta = []
                    for i in range(voices.Count):
                        v = voices.Item(i)
                        desc = v.GetDescription()
                        vid = v.Id
                        cached_meta.append((vid, desc, desc.lower()))
                    v = None
                    voices = None
                    with self._sapi_cache_lock:
                        self._sapi_voice_meta = cached_meta
                chosen_id = ""
                chosen_desc = ""
                if is_en:
                    for vid, desc, dlow in cached_meta:
                        if "english" in dlow:
                            chosen_id, chosen_desc = vid, desc
                            break
                else:
                    for hint in hint_order:
                        for vid, desc, dlow in cached_meta:
                            if hint and hint in dlow:
                                chosen_id, chosen_desc = vid, desc
                                break
                        if chosen_id:
                            break
                if chosen_id:
                    try:
                        tok = win32com.client.Dispatch("SAPI.SpObjectToken")
                        tok.SetId(chosen_id)
                        sp.Voice = tok
                        chosen = tok
                    except Exception:
                        tok = None
                        voices = sp.GetVoices()
                        for i in range(voices.Count):
                            v = voices.Item(i)
                            if v.Id == chosen_id:
                                chosen = v
                                sp.Voice = chosen
                                break
                        v = None
                        voices = None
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
                return SynthesizedAudio(pcm, 22050, "sapi", elapsed_ms, text, chosen_desc or "sapi-default", rate)
            finally:
                # Release all COM proxies strictly BEFORE CoUninitialize().
                fmt = None
                mem = None
                tok = None
                v = None
                chosen = None
                voices = None
                sp = None
        finally:
            if co_inited:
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
        use_voice = (voice or self._voice or "baya").strip()
        use_rate = self._normalize_rate(rate if rate is not None else self._rate)
        if not cleaned:
            return SynthesizedAudio(np.zeros(0, dtype=np.float32), 22050, "none", 0.0, "", use_voice, use_rate)

        req = self._normalize_provider(provider or self._provider)
        is_en_req = use_voice.lower().startswith("en_") or use_voice.lower().startswith("en-") or self._detect_lang_code(cleaned) == "en"
        if req == "silero":
            # Silero v5_ru is Russian-only; route English requests cleanly to English Piper/SAPI!
            chain = ["local_piper", "sapi"] if is_en_req else ["silero", "local_piper", "sapi"]
        elif req == "auto":
            if is_en_req:
                chain = ["local_piper", "sapi"]
            elif use_voice.lower().startswith("silero") or use_voice.lower() in _SILERO_SPEAKERS:
                chain = ["silero", "local_piper", "sapi"]
            else:
                chain = ["local_piper", "silero", "sapi"]
        else:
            chain = [req]

        errors: list[str] = []
        for name in chain:
            if cancel_gen is not None and self._is_cancelled(cancel_gen):
                return SynthesizedAudio(np.zeros(0, dtype=np.float32), 22050, name, 0.0, cleaned, use_voice, use_rate)
            try:
                if name == "silero":
                    res = self._synthesize_silero(cleaned, voice=use_voice, rate=use_rate)
                elif name == "local_piper":
                    res = self._synthesize_piper(cleaned, voice=use_voice, rate=use_rate)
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
                    return SynthesizedAudio(np.zeros(0, dtype=np.float32), 22050, name, 0.0, cleaned, use_voice, use_rate)
                err_msg = str(exc).strip() or f"{type(exc).__name__}"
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

    def _play_pcm(self, samples: np.ndarray, sample_rate: int, gen: int, spoken_text: str = "") -> None:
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
            if self._is_cancelled(gen):
                return
            register_output_stream_active(1)
            stream_registered = True
            try:
                with AUDIO_IO_LOCK:
                    if self._is_cancelled(gen):
                        break
                    stream = sd.OutputStream(
                        samplerate=sample_rate,
                        channels=1,
                        dtype="float32",
                        blocksize=chunk_size,
                        device=self.config.output_device,
                    )
                    break
            except Exception as exc:
                register_output_stream_active(-1)
                stream_registered = False
                self._last_play_error = str(exc)
                log.warning("TTS OutputStream open failed (attempt %d/2): %s", open_attempt + 1, exc)
            if open_attempt == 0 and self.config.output_device is None:
                _stt_mod.reinit_portaudio_if_idle(wait_s=0.5)
        if stream is None:
            if stream_registered:
                register_output_stream_active(-1)
            return

        with self._stream_lock:
            if self._is_cancelled(gen):
                with AUDIO_IO_LOCK:
                    try:
                        stream.close()
                    except Exception:
                        pass
                if stream_registered:
                    register_output_stream_active(-1)
                return
            self._active_stream = stream

        started_speaking = False
        wrote_samples = 0
        try:
            if self._is_cancelled(gen):
                return
            # Invoke speaking-changed callback outside AUDIO_IO_LOCK so callback calling tts.stop() cannot deadlock.
            self._set_speaking(True)
            started_speaking = True
            with AUDIO_IO_LOCK:
                if self._is_cancelled(gen):
                    return
                stream.start()
            if spoken_text:
                self._record_spoken_text(spoken_text)
            pos = 0
            while pos < audio.size and not self._is_cancelled(gen):
                end = min(audio.size, pos + chunk_size)
                block = audio[pos:end].reshape(-1, 1)
                if block.shape[0] < chunk_size:
                    padded = np.zeros((chunk_size, 1), dtype=np.float32)
                    padded[: block.shape[0], :] = block
                    block = padded
                stream.write(block)
                wrote_samples += end - pos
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
            if wrote_samples > 0:
                self._last_tts_end_monotonic = time.monotonic()
            if started_speaking or self._current_gen() == gen:
                self._set_speaking(False)

    def _worker_loop(self) -> None:
        while not self._shutdown:
            item = self._req_queue.get()
            if item is None:
                break
            gen, text, voice, rate, provider, _actor, on_done = item
            try:
                if self._is_cancelled(gen):
                    continue
                self._synthesizing = True
                synth = self.synthesize(text, voice=voice, rate=rate, provider=provider, cancel_gen=gen)
                self._synthesizing = False
                if synth.samples.size > 0 and not self._is_cancelled(gen):
                    self._play_pcm(synth.samples, synth.sample_rate, gen, spoken_text=text)
            except Exception as exc:
                self._synthesizing = False
                log.warning("TTS worker error: %s", exc)
                if self._current_gen() == gen:
                    self._set_speaking(False)
            finally:
                self._synthesizing = False
                self._fire_done_async(on_done)
