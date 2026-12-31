"""Unified dual-engine STT stack: GigaAM v3 CPU (ONNX) + Whisper Turbo CUDA + hot-swap MicStreamer.

Key capabilities:
- `EnergyVAD`: 30 ms frames, 60 ms onset, 360 ms pre-roll, 600 ms endpointing, 1.6x barge-in guard.
- `GigaAMStt`: Sber GigaAM v3 int8 ONNX via `sherpa_onnx` (~243 ms CPU, 0 MB VRAM, zero cloud).
- `WhisperTurboStt`: `faster-whisper` (`large-v3-turbo-ct2` `int8_float16` default, `large-v3` selectable),
  PyAV stub, CUDA DLL loader, neutral verb-free prompt, `{ru,uk,en}` auto-detect fallback, anti-loop decoding.
- `MicStreamer`: `sounddevice.InputStream` with CoreAudio default-endpoint change detector & stall watchdog
  for automatic Bluetooth headset connect/disconnect recovery.
- Shared `STT_GPU_LOCK` and `AUDIO_IO_LOCK` to serialize GPU inference and PortAudio stream/reinit ops
  across Nevada, AgyDive, and Phone calls.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from enum import Enum
import gc
import logging
import os
import queue
import re
import threading
import time
from typing import Any, Callable

log = logging.getLogger("project_agy.voice.stt")

import numpy as np

from .audio_utils import (
    ALLOWED_AUTO_LANGS,
    DEFAULT_HOTWORDS,
    DEFAULT_INITIAL_PROMPT,
    StreamingResampler,
    add_nvidia_dll_dirs,
    clean_transcript_text,
    compute_rms,
    discover_denoiser_asset,
    discover_gigaam_assets,
    discover_silero_vad_asset,
    get_windows_default_endpoint_id,
    normalize_audio,
    resample_audio,
    resolve_whisper_model,
    rms_to_level,
    stub_pyav_if_missing,
    wav_bytes_to_float32,
)

# Process-wide arbitration locks so Phone / Nevada / AgyDive never collide.
STT_GPU_LOCK = threading.Lock()
AUDIO_IO_LOCK = threading.Lock()

# Counters of currently active sounddevice streams (guarded by AUDIO_IO_LOCK).
_ACTIVE_OUTPUT_STREAMS = 0
_ACTIVE_INPUT_STREAMS = 0


def register_input_stream_active(delta: int) -> int:
    """Track active InputStream count so PortAudio reinit never tears down a live mic callback."""
    global _ACTIVE_INPUT_STREAMS
    with AUDIO_IO_LOCK:
        _ACTIVE_INPUT_STREAMS = max(0, _ACTIVE_INPUT_STREAMS + delta)
        return _ACTIVE_INPUT_STREAMS


def register_output_stream_active(delta: int) -> int:
    """Track active OutputStream count so PortAudio reinit waits for TTS playback."""
    global _ACTIVE_OUTPUT_STREAMS
    with AUDIO_IO_LOCK:
        _ACTIVE_OUTPUT_STREAMS = max(0, _ACTIVE_OUTPUT_STREAMS + delta)
        return _ACTIVE_OUTPUT_STREAMS


def reinit_portaudio_if_idle(*, wait_s: float = 0.0) -> bool:
    """Safely refresh PortAudio's device list when no output stream is active."""
    import sounddevice as sd

    deadline = time.monotonic() + max(0.0, wait_s)
    while True:
        with AUDIO_IO_LOCK:
            if _ACTIVE_OUTPUT_STREAMS == 0 and _ACTIVE_INPUT_STREAMS == 0:
                try:
                    sd._terminate()
                except Exception:
                    pass
                sd._initialize()
                return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


# ---------------------------------------------------------------------------
# Adaptive Energy VAD (ported & refined from AgySkydive)
# ---------------------------------------------------------------------------


class VADState(Enum):
    IDLE = "idle"
    SPEAKING = "speaking"


@dataclass(slots=True)
class VADConfig:
    sample_rate: int = 16000
    frame_ms: int = 30
    energy_threshold: float = 0.007
    noise_multiplier: float = 2.6
    min_threshold: float = 0.005
    max_threshold: float = 0.090
    noise_alpha: float = 0.06
    start_trigger_frames: int = 2  # ~60 ms onset
    end_silence_ms: float = 950.0  # absorbs natural Russian thinking pauses (fixes mid-sentence splits)
    pre_roll_ms: float = 520.0  # preserves soft initial Russian consonants ('в', 'с', 'п', 'к')
    min_speech_ms: float = 160.0  # catches quick soft "Невада" / "Стоп" / "Нет"
    max_utterance_s: float = 24.0
    barge_in_multiplier: float = 2.0


@dataclass(slots=True)
class VADEvent:
    kind: str  # "speech_start" | "speech_frame" | "speech_end"
    rms: float
    level: float
    threshold: float
    utterance_audio: np.ndarray | None = None
    duration_s: float = 0.0


class EnergyVAD:
    """Zero-dependency adaptive frame-level energy VAD with pre-roll and endpointing."""

    def __init__(self, config: VADConfig | None = None) -> None:
        self.config = config or VADConfig()
        self.frame_samples = max(1, int(self.config.sample_rate * self.config.frame_ms / 1000))
        self.pre_roll_frames = max(1, int(round(self.config.pre_roll_ms / self.config.frame_ms)))
        self.end_silence_frames = max(1, int(round(self.config.end_silence_ms / self.config.frame_ms)))
        self.min_speech_frames = max(1, int(round(self.config.min_speech_ms / self.config.frame_ms)))
        self.max_utterance_frames = max(
            self.min_speech_frames + 1,
            int(round(self.config.max_utterance_s * 1000.0 / self.config.frame_ms)),
        )

        self.state: VADState = VADState.IDLE
        self.noise_floor: float = 0.003
        self._threshold_mult: float = 1.0
        self._onset_count: int = 0
        self._silence_count: int = 0
        self._speech_frames_count: int = 0
        self._voiced_frames: int = 0
        self._pre_roll: deque[np.ndarray] = deque(maxlen=self.pre_roll_frames)
        self._utterance: list[np.ndarray] = []
        self._utt_rms: list[float] = []
        self._smoothed_level: float = 0.0

    def set_end_silence_ms(self, ms: float) -> None:
        val = max(60.0, float(ms))
        self.config.end_silence_ms = val
        self.end_silence_frames = max(1, int(round(val / self.config.frame_ms)))

    @property
    def current_threshold(self) -> float:
        adaptive = max(self.config.energy_threshold, self.noise_floor * self.config.noise_multiplier)
        base = min(max(adaptive, self.config.min_threshold), self.config.max_threshold)
        return base * self._threshold_mult

    def set_threshold_multiplier(self, mult: float) -> None:
        self._threshold_mult = max(1.0, float(mult))

    def reset(self) -> None:
        self.state = VADState.IDLE
        self._onset_count = 0
        self._silence_count = 0
        self._speech_frames_count = 0
        self._voiced_frames = 0
        self._pre_roll.clear()
        self._utterance.clear()
        self._utt_rms.clear()

    def get_current_audio(self) -> np.ndarray:
        if not self._utterance:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(self._utterance).astype(np.float32, copy=False)

    def _update_level(self, rms: float) -> float:
        raw_level = rms_to_level(rms)
        if raw_level >= self._smoothed_level:
            self._smoothed_level = 0.65 * raw_level + 0.35 * self._smoothed_level
        else:
            self._smoothed_level = 0.28 * raw_level + 0.72 * self._smoothed_level
        return self._smoothed_level

    def process_frame(self, frame: np.ndarray) -> list[VADEvent]:
        """Process one mono float32 frame of length `frame_samples`."""
        f = np.asarray(frame, dtype=np.float32).reshape(-1)
        rms = compute_rms(f)
        level = self._update_level(rms)
        thresh = self.current_threshold
        is_voiced = rms >= thresh
        events: list[VADEvent] = []

        if self.state is VADState.IDLE:
            self._pre_roll.append(f.copy())
            if is_voiced:
                self._onset_count += 1
                if self._onset_count >= self.config.start_trigger_frames:
                    self.state = VADState.SPEAKING
                    self._silence_count = 0
                    self._voiced_frames = self._onset_count
                    self._utterance = list(self._pre_roll)
                    self._speech_frames_count = len(self._utterance)
                    self._pre_roll.clear()
                    events.append(VADEvent("speech_start", rms, level, thresh))
            else:
                self._onset_count = 0
                a = self.config.noise_alpha
                self.noise_floor = min(0.025, max(0.0008, (1.0 - a) * self.noise_floor + a * rms))
            return events

        self._utterance.append(f.copy())
        self._utt_rms.append(rms)
        self._speech_frames_count += 1
        events.append(VADEvent("speech_frame", rms, level, thresh))

        if is_voiced:
            self._silence_count = 0
            self._voiced_frames += 1
        else:
            self._silence_count += 1

        reached_max = self._speech_frames_count >= self.max_utterance_frames
        reached_end = self._silence_count >= self.end_silence_frames
        # Adapt noise floor upward slowly when sustained flat noise (fan/AC) keeps VAD locked open
        flat_fan_lock = False
        if self._speech_frames_count >= 167 and len(self._utt_rms) >= 167:
            recent = self._utt_rms[-167:]
            p10 = float(np.percentile(recent, 10))
            p90 = float(np.percentile(recent, 90))
            if p10 > 0.002 and (p90 / max(p10, 1e-6)) < 1.5:
                flat_fan_lock = True
                target_floor = float(np.percentile(recent, 30)) * 0.85
                self.noise_floor = min(0.025, max(self.noise_floor, 0.90 * self.noise_floor + 0.10 * target_floor))
        if reached_end or reached_max or flat_fan_lock:
            if reached_max and self._utt_rms:
                p10 = float(np.percentile(self._utt_rms, 10))
                p90 = float(np.percentile(self._utt_rms, 90))
                if p10 > 0.002 and (p90 / max(p10, 1e-6)) < 1.8:
                    target_floor = float(np.percentile(self._utt_rms, 30)) * 0.85
                    self.noise_floor = min(0.025, max(self.noise_floor, target_floor))
            audio = np.concatenate(self._utterance).astype(np.float32, copy=False)
            duration_s = audio.size / float(self.config.sample_rate)
            valid = (not flat_fan_lock) and (reached_max or self._voiced_frames >= self.min_speech_frames)
            self.reset()
            if valid and duration_s >= (self.config.min_speech_ms / 1000.0):
                events.append(VADEvent("speech_end", rms, level, thresh, audio, duration_s))
        return events


# ---------------------------------------------------------------------------
# Transcription Result
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class TranscriptionResult:
    text: str
    language: str
    language_probability: float
    duration_s: float
    elapsed_ms: float
    device: str
    model: str
    engine: str = "unknown"
    is_final: bool = True
    avg_logprob: float = 0.0
    no_speech_prob: float = 0.0
    denoised: bool = False
    fallback_used: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["lang"] = self.language
        d["duration"] = round(self.duration_s, 3)
        d["elapsed"] = round(self.elapsed_ms / 1000.0, 3)
        return d


# ---------------------------------------------------------------------------
# Neural Silero VAD Gate & Adaptive GTCRN Speech Denoiser (0 MB VRAM, CPU)
# ---------------------------------------------------------------------------


class SileroSpeechGate:
    """Utterance-level neural Silero VAD verifier via sherpa_onnx (0 MB VRAM).

    Runs in ~3 ms on CPU after EnergyVAD captures a full utterance (preserving
    520 ms pre-roll with zero clipped consonants) and rejects fan noise,
    keyboard clicks, chair creaks, and mouse clicks before GPU Whisper runs.
    """

    def __init__(
        self,
        models_dir: str | os.PathLike[str] | None = None,
        *,
        sample_rate: int = 16000,
        threshold: float = 0.32,
        min_speech_duration: float = 0.06,
        min_silence_duration: float = 0.25,
    ) -> None:
        self.models_dir = str(models_dir) if models_dir else None
        self.sample_rate = sample_rate
        self.threshold = float(threshold)
        self.min_speech_duration = float(min_speech_duration)
        self.min_silence_duration = float(min_silence_duration)
        self._vad: Any = None
        self._model_path: str = ""
        self._lock = threading.Lock()
        self._load_ms: float = 0.0
        self._last_error: str = ""
        self._fail_until: float = 0.0

    @property
    def is_ready(self) -> bool:
        return self._vad is not None

    def has_assets(self) -> bool:
        return discover_silero_vad_asset(self.models_dir) is not None

    def status(self) -> dict[str, Any]:
        path = self._model_path or (discover_silero_vad_asset(self.models_dir) or "")
        return {
            "ready": self._vad is not None,
            "assets_found": bool(path),
            "model_path": path,
            "threshold": self.threshold,
            "load_ms": round(self._load_ms, 1),
            "error": self._last_error,
        }

    def load(self) -> bool:
        with self._lock:
            if self._vad is not None:
                return True
            if time.monotonic() < self._fail_until:
                return False
            self._last_error = ""
            path = discover_silero_vad_asset(self.models_dir)
            if not path:
                self._last_error = "Silero VAD asset not found under models/vad/"
                self._fail_until = time.monotonic() + 120.0
                return False
            try:
                import sherpa_onnx

                t0 = time.perf_counter()
                cfg = sherpa_onnx.VadModelConfig(
                    silero_vad=sherpa_onnx.SileroVadModelConfig(
                        model=path,
                        threshold=self.threshold,
                        min_silence_duration=self.min_silence_duration,
                        min_speech_duration=self.min_speech_duration,
                        window_size=512,
                    ),
                    sample_rate=self.sample_rate,
                    num_threads=1,
                )
                self._vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=35)
                self._model_path = path
                self._load_ms = (time.perf_counter() - t0) * 1000.0
                self._fail_until = 0.0
                return True
            except Exception as exc:
                self._last_error = str(exc)
                self._fail_until = time.monotonic() + 120.0
                return False

    def contains_speech(self, audio_16k: np.ndarray) -> bool:
        """Return True if neural Silero VAD detects human speech inside `audio_16k`.

        Fails open (returns True) if assets are missing or loading fails so live
        voice never breaks silently on stripped environments.
        """
        if self._vad is None and not self.load():
            return True
        arr = np.asarray(audio_16k, dtype=np.float32).reshape(-1)
        if arr.size < 512:
            return False
        # Gentle DC removal + soft scaling if ultra-quiet (without boosting pure hiss)
        arr = arr - float(np.mean(arr))
        peak = float(np.max(np.abs(arr)))
        if peak < 0.003:
            return False
        # Scale only when speech-like crest factor is plausible (avoids amplifying flat hiss)
        if 0.003 <= peak < 0.12:
            rms = float(np.sqrt(np.mean(arr * arr)))
            crest = peak / max(rms, 1e-6)
            if crest >= 3.5:
                arr = np.clip(arr * min(0.35 / peak, 12.0), -1.0, 1.0).astype(np.float32)

        win = 512
        # Add short trailing silence so pending speech segments flush cleanly
        padded = np.pad(arr, (0, int(self.sample_rate * 0.35)))
        with self._lock:
            try:
                self._vad.reset()
                saw_speech = False
                for pos in range(0, padded.size, win):
                    chunk = padded[pos : pos + win]
                    if chunk.size < win:
                        chunk = np.pad(chunk, (0, win - chunk.size))
                    self._vad.accept_waveform(chunk)
                    if self._vad.is_speech_detected() or not self._vad.empty():
                        saw_speech = True
                        break
                if not saw_speech:
                    self._vad.flush()
                    saw_speech = self._vad.is_speech_detected() or not self._vad.empty()
                # Drain any queued segments
                while not self._vad.empty():
                    self._vad.pop()
                return saw_speech
            except Exception as exc:
                self._last_error = str(exc)
                return True


class AdaptiveSpeechDenoiser:
    """Adaptive GTCRN CPU speech denoiser via sherpa_onnx (0 MB VRAM).

    Empirically benchmarked: running GTCRN on clean speech HURT WER (+8.0 pp),
    while running it on noisy/low-SNR laptop-mic speech IMPROVED WER (-6.7 pp).
    Therefore this denoiser activates ONLY when estimated SNR is low (< 16 dB)
    or ambient noise floor is elevated.
    """

    def __init__(
        self,
        models_dir: str | os.PathLike[str] | None = None,
        *,
        sample_rate: int = 16000,
        snr_threshold_db: float = 16.0,
        num_threads: int = 2,
    ) -> None:
        self.models_dir = str(models_dir) if models_dir else None
        self.sample_rate = sample_rate
        self.snr_threshold_db = float(snr_threshold_db)
        self.num_threads = max(1, int(num_threads))
        self._denoiser: Any = None
        self._model_path: str = ""
        self._lock = threading.Lock()
        self._load_ms: float = 0.0
        self._last_error: str = ""
        self._fail_until: float = 0.0

    @property
    def is_ready(self) -> bool:
        return self._denoiser is not None

    def has_assets(self) -> bool:
        return discover_denoiser_asset(self.models_dir) is not None

    def status(self) -> dict[str, Any]:
        path = self._model_path or (discover_denoiser_asset(self.models_dir) or "")
        return {
            "ready": self._denoiser is not None,
            "assets_found": bool(path),
            "model_path": path,
            "snr_threshold_db": self.snr_threshold_db,
            "load_ms": round(self._load_ms, 1),
            "error": self._last_error,
        }

    def load(self) -> bool:
        with self._lock:
            if self._denoiser is not None:
                return True
            if time.monotonic() < self._fail_until:
                return False
            self._last_error = ""
            path = discover_denoiser_asset(self.models_dir)
            if not path:
                self._last_error = "GTCRN denoiser asset not found under models/denoiser/"
                self._fail_until = time.monotonic() + 120.0
                return False
            try:
                import sherpa_onnx

                t0 = time.perf_counter()
                cfg = sherpa_onnx.OfflineSpeechDenoiserConfig(
                    model=sherpa_onnx.OfflineSpeechDenoiserModelConfig(
                        gtcrn=sherpa_onnx.OfflineSpeechDenoiserGtcrnModelConfig(model=path),
                        num_threads=self.num_threads,
                    )
                )
                self._denoiser = sherpa_onnx.OfflineSpeechDenoiser(cfg)
                self._model_path = path
                self._load_ms = (time.perf_counter() - t0) * 1000.0
                self._fail_until = 0.0
                return True
            except Exception as exc:
                self._last_error = str(exc)
                self._fail_until = time.monotonic() + 120.0
                return False

    @staticmethod
    def estimate_snr_db(audio_16k: np.ndarray, sample_rate: int = 16000) -> tuple[float, float]:
        """Return `(estimated_snr_db, noise_floor_rms)` using 20 ms frame energy percentiles."""
        arr = np.asarray(audio_16k, dtype=np.float32).reshape(-1)
        arr = arr - float(np.mean(arr)) if arr.size else arr
        frame_len = max(64, int(sample_rate * 0.02))
        n_frames = arr.size // frame_len
        if n_frames < 5:
            return 99.0, 0.0
        frames = arr[: n_frames * frame_len].reshape(n_frames, frame_len)
        rms = np.sqrt(np.mean(frames * frames, axis=1))
        noise_rms = float(np.percentile(rms, 15))
        speech_rms = float(np.percentile(rms, 95))
        if noise_rms <= 1e-6:
            return 60.0, noise_rms
        snr = 20.0 * float(np.log10(max(speech_rms, 1e-6) / noise_rms))
        return snr, noise_rms

    def process_if_noisy(self, audio_16k: np.ndarray) -> tuple[np.ndarray, bool]:
        """Denoise `audio_16k` with GTCRN only when estimated SNR indicates noisy mic audio."""
        arr = np.asarray(audio_16k, dtype=np.float32).reshape(-1)
        if arr.size < 1600:
            return arr, False
        snr_db, noise_rms = self.estimate_snr_db(arr, self.sample_rate)
        # Skip clean studio/headset audio (where GTCRN can degrade WER)
        if noise_rms < 0.0012 or snr_db >= self.snr_threshold_db:
            return arr, False
        if self._denoiser is None and not self.load():
            return arr, False
        try:
            dc_free = arr - float(np.mean(arr))
            with self._lock:
                out = self._denoiser(dc_free, self.sample_rate)
            cleaned = np.asarray(out.samples, dtype=np.float32)
            if cleaned.size == 0 or compute_rms(cleaned) < 1e-5:
                return arr, False
            return cleaned, True
        except Exception as exc:
            self._last_error = str(exc)
            return arr, False


# ---------------------------------------------------------------------------
# Engine 1: GigaAM v3 int8 ONNX via sherpa_onnx (0 MB VRAM, CPU-only)
# ---------------------------------------------------------------------------


class GigaAMStt:
    """Offline Russian/loanword CTC recognizer using Sber GigaAM v3 int8 ONNX (0 MB VRAM)."""

    def __init__(
        self,
        models_dir: str | os.PathLike[str] | None = None,
        *,
        num_threads: int | None = None,
        sample_rate: int = 16000,
        personal_vocab: object | None = None,
    ) -> None:
        self.models_dir = str(models_dir) if models_dir else None
        self.num_threads = num_threads or min(6, max(2, os.cpu_count() or 4))
        self.sample_rate = sample_rate
        self.personal_vocab = personal_vocab

        self._recognizer: Any = None
        self._assets: dict[str, str] | None = None
        self._lock = threading.Lock()
        self._load_ms: float = 0.0
        self._last_error: str = ""

    @property
    def is_ready(self) -> bool:
        return self._recognizer is not None

    @property
    def last_error(self) -> str:
        return self._last_error

    def has_assets(self) -> bool:
        return discover_gigaam_assets(self.models_dir) is not None

    def status(self) -> dict[str, Any]:
        assets = self._assets or discover_gigaam_assets(self.models_dir)
        return {
            "ready": self._recognizer is not None,
            "assets_found": bool(assets),
            "model": "gigaam-v3-ctc",
            "device": "cpu/onnx-int8",
            "num_threads": self.num_threads,
            "load_ms": round(self._load_ms, 1),
            "error": self._last_error,
            "model_path": assets["model_path"] if assets else "",
        }

    def load(self) -> bool:
        with self._lock:
            if self._recognizer is not None:
                return True
            self._last_error = ""
            assets = discover_gigaam_assets(self.models_dir)
            if not assets:
                self._last_error = "GigaAM v3 assets not found under models/gigaam/"
                return False
            try:
                import sherpa_onnx

                t0 = time.perf_counter()
                rec = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                    model=assets["model_path"],
                    tokens=assets["tokens_path"],
                    num_threads=self.num_threads,
                )
                self._recognizer = rec
                self._assets = assets
                self._load_ms = (time.perf_counter() - t0) * 1000.0
                return True
            except Exception as exc:
                self._last_error = str(exc)
                return False

    def transcribe_array(
        self,
        audio_16k: np.ndarray,
        *,
        is_final: bool = True,
        apply_dsp: bool = True,
    ) -> TranscriptionResult:
        if self._recognizer is None and not self.load():
            raise RuntimeError(self._last_error or "GigaAM STT unavailable")

        audio = np.asarray(audio_16k, dtype=np.float32).reshape(-1)
        duration_s = audio.size / float(self.sample_rate)
        if duration_s < 0.16 or compute_rms(audio) < 0.002:
            return TranscriptionResult(
                text="",
                language="ru",
                language_probability=1.0 if duration_s >= 0.16 else 0.0,
                duration_s=round(duration_s, 3),
                elapsed_ms=0.0,
                device="cpu/onnx-int8",
                model="gigaam-v3-ctc",
                engine="gigaam",
                is_final=is_final,
            )

        proc = normalize_audio(audio, sample_rate=self.sample_rate) if apply_dsp else audio
        # GigaAM CTC benefits from >= 0.5 s audio padded gently with silence
        min_samples = int(self.sample_rate * 0.5)
        if proc.size < min_samples:
            proc = np.pad(proc, (0, min_samples - proc.size))

        t0 = time.perf_counter()
        with self._lock:
            stream = self._recognizer.create_stream()
            stream.accept_waveform(self.sample_rate, proc)
            self._recognizer.decode_stream(stream)
            raw_text = (stream.result.text or "").strip()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        cleaned = clean_transcript_text(raw_text, duration_s=duration_s)
        if cleaned and self.personal_vocab is not None and is_final:
            try:
                cleaned = self.personal_vocab.apply_corrections(cleaned)  # type: ignore[attr-defined]
            except Exception:
                pass
        return TranscriptionResult(
            text=cleaned,
            language="ru",
            language_probability=0.95 if cleaned else 0.0,
            duration_s=round(duration_s, 3),
            elapsed_ms=round(elapsed_ms, 1),
            device="cpu/onnx-int8",
            model="gigaam-v3-ctc",
            engine="gigaam",
            is_final=is_final,
        )

    def transcribe_wav(self, wav_bytes: bytes) -> TranscriptionResult:
        audio = wav_bytes_to_float32(wav_bytes, target_rate=self.sample_rate)
        return self.transcribe_array(audio, is_final=True)


# ---------------------------------------------------------------------------
# Engine 2: Whisper Turbo / Large-v3 CUDA via faster-whisper
# ---------------------------------------------------------------------------


_HAS_LATIN_OR_CYR_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ]")


class WhisperTurboStt:
    """CUDA-accelerated faster-whisper engine (default large-v3 float16) with CPU fallback and GPU arbitration."""

    def __init__(
        self,
        *,
        model: str = "large-v3",
        device: str = "auto",
        compute_type: str = "auto",
        language: str = "ru",
        sample_rate: int = 16000,
        beam_size_partial: int = 1,
        beam_size_final: int = 5,
        patience: float = 1.0,
        no_speech_threshold: float = 0.60,
        hallucination_silence_threshold: float | None = None,
        initial_prompt: str = DEFAULT_INITIAL_PROMPT,
        hotwords: str = DEFAULT_HOTWORDS,
        personal_vocab: object | None = None,
        adaptive_denoise: bool = True,
        models_dir: str | os.PathLike[str] | None = None,
        cpu_threads: int | None = None,
        gpu_lock: threading.Lock | None = None,
        local_files_only: bool | None = None,
    ) -> None:
        self.requested_model = model
        self.requested_device = device
        self.requested_compute_type = compute_type
        self.language = language
        self.sample_rate = sample_rate
        self.beam_size_partial = beam_size_partial
        self.beam_size_final = beam_size_final
        self.patience = float(patience)
        self.no_speech_threshold = no_speech_threshold
        self.hallucination_silence_threshold = hallucination_silence_threshold
        self.initial_prompt = initial_prompt
        self.hotwords = hotwords
        self.personal_vocab = personal_vocab
        self.adaptive_denoise = bool(adaptive_denoise)
        self.denoiser = AdaptiveSpeechDenoiser(models_dir=models_dir, sample_rate=sample_rate)
        self.cpu_threads = cpu_threads or min(12, max(2, os.cpu_count() or 4))
        self.gpu_lock = gpu_lock if gpu_lock is not None else STT_GPU_LOCK
        self.local_files_only = local_files_only

        self._model: Any = None
        self._load_lock = threading.Lock()
        self._load_gen: int = 0
        self._device_label: str = "unloaded"
        self._model_label: str = model
        self._loaded_alias: str = ""
        self._load_ms: float = 0.0
        self._warmup_ms: float = 0.0
        self._last_error: str = ""
        self._pyav_stubbed: bool = False

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    @property
    def last_error(self) -> str:
        return self._last_error

    def status(self) -> dict[str, Any]:
        return {
            "ready": self._model is not None,
            "requested_model": self.requested_model,
            "model": self._model_label,
            "device": self._device_label,
            "beam_size_final": self.beam_size_final,
            "adaptive_denoise": self.adaptive_denoise,
            "denoiser": self.denoiser.status(),
            "load_ms": round(self._load_ms, 1),
            "warmup_ms": round(self._warmup_ms, 1),
            "pyav_stubbed": self._pyav_stubbed,
            "error": self._last_error,
        }

    def unload(self) -> None:
        """Release Whisper model & CUDA VRAM immediately (used by gaming mode)."""
        old_model = None
        with self._load_lock:
            self._load_gen += 1
            with self.gpu_lock:
                if self._model is not None:
                    old_model = self._model
                    self._model = None
                    self._device_label = "unloaded"
                    self._loaded_alias = ""
        if old_model is not None:
            del old_model
            gc.collect()

    def load(self, *, model: str | None = None, warmup: bool = True) -> bool:
        target_model = (model or self.requested_model or "large-v3").strip()
        with self._load_lock:
            if self._model is not None and self._loaded_alias == target_model.lower():
                return True
            self._load_gen += 1
            my_gen = self._load_gen
            old_model = None
            if self._model is not None:
                with self.gpu_lock:
                    old_model = self._model
                    self._model = None
                    self._device_label = "unloaded"
                    self._loaded_alias = ""
            if old_model is not None:
                del old_model
                gc.collect()

            self._last_error = ""
            add_nvidia_dll_dirs()
            self._pyav_stubbed = stub_pyav_if_missing() or self._pyav_stubbed

            try:
                import ctranslate2
                from faster_whisper import WhisperModel
            except Exception as exc:
                self._device_label = "unavailable"
                self._last_error = f"faster_whisper/ctranslate2 import failed: {exc}"
                return False

            want_device = self.requested_device.lower()
            env_cpu_only = os.environ.get("PROJECT_AGY_CPU_ONLY", "").strip().lower() in ("1", "true", "yes")
            has_cuda = False
            if want_device in ("auto", "cuda") and not env_cpu_only:
                try:
                    has_cuda = ctranslate2.get_cuda_device_count() > 0
                except Exception:
                    has_cuda = False
                # Lossless guard: skip doomed CUDA Whisper attempts on legacy GPUs (<3.5 GB VRAM or CC <6.0, e.g. GTX 560 1GB)
                if has_cuda and want_device == "auto":
                    try:
                        import subprocess as _sp
                        flags = 0x08000000 if os.name == "nt" else 0
                        out = _sp.check_output(
                            ["nvidia-smi", "--query-gpu=memory.total,compute_cap", "--format=csv,noheader,nounits"],
                            text=True,
                            timeout=2.0,
                            creationflags=flags,
                            stderr=_sp.DEVNULL,
                        ).strip()
                        if out:
                            parts = [p.strip() for p in out.splitlines()[0].split(",")]
                            vram_mb = float(parts[0]) if parts[0] and parts[0] != "[N/A]" else 0.0
                            cc = float(parts[1]) if len(parts) > 1 and parts[1] and parts[1] != "[N/A]" else 0.0
                            if (vram_mb > 0 and vram_mb < 3500) or (cc > 0 and cc < 6.0):
                                has_cuda = False
                                self._last_error = f"Skipped CUDA for legacy/low-VRAM GPU (VRAM={vram_mb:.0f}MB, CC={cc})"
                    except Exception:
                        pass
            elif env_cpu_only:
                want_device = "cpu"

            attempts: list[tuple[str, str]] = []
            if want_device == "cpu":
                ct = "int8" if self.requested_compute_type == "auto" else self.requested_compute_type
                attempts.append(("cpu", ct))
            elif want_device == "cuda":
                if self.requested_compute_type == "auto":
                    # float16 benchmarked -9.3 pp WER better than int8_float16 on noisy RU+EN speech!
                    attempts.append(("cuda", "float16"))
                    attempts.append(("cuda", "int8_float16"))
                else:
                    attempts.append(("cuda", self.requested_compute_type))
                attempts.append(("cpu", "int8"))
            else:
                if has_cuda:
                    if self.requested_compute_type == "auto":
                        attempts.append(("cuda", "float16"))
                        attempts.append(("cuda", "int8_float16"))
                    else:
                        attempts.append(("cuda", self.requested_compute_type))
                attempts.append(("cpu", "int8"))

            errors: list[str] = []
            for dev, ctype in attempts:
                model_src, display_name, is_local = resolve_whisper_model(target_model, dev)
                local_only = is_local if self.local_files_only is None else self.local_files_only
                try:
                    t0 = time.perf_counter()
                    kwargs: dict[str, Any] = {
                        "device": dev,
                        "compute_type": ctype,
                        "local_files_only": local_only,
                    }
                    if dev == "cpu":
                        kwargs["cpu_threads"] = self.cpu_threads
                    # Download/construct outside gpu_lock so concurrent STT/Phone callers never freeze.
                    loaded = WhisperModel(model_src, **kwargs)
                    load_ms = (time.perf_counter() - t0) * 1000.0
                    warmup_ms = 0.0
                    if self._load_gen != my_gen:
                        del loaded
                        return False
                    with self.gpu_lock:
                        if self._load_gen != my_gen:
                            del loaded
                            return False
                        if warmup:
                            tw = time.perf_counter()
                            dummy = np.zeros(self.sample_rate, dtype=np.float32)
                            wlang = None if self.language == "auto" else self.language
                            segs, _ = loaded.transcribe(
                                dummy,
                                language=wlang or "ru",
                                beam_size=1,
                                vad_filter=False,
                                condition_on_previous_text=False,
                            )
                            list(segs)
                            warmup_ms = (time.perf_counter() - tw) * 1000.0
                        self._model = loaded
                        self._device_label = f"{dev}/{ctype}"
                        self._model_label = display_name
                        self._loaded_alias = target_model.lower()
                        self._load_ms = load_ms
                        self._warmup_ms = warmup_ms
                    return True
                except Exception as exc:
                    errors.append(f"{dev}/{ctype} ({display_name}): {exc}")

            self._device_label = "error"
            self._last_error = " | ".join(errors)
            return False

    def _run_transcribe(
        self,
        audio: np.ndarray,
        *,
        language: str | None,
        beam_size: int,
        is_final: bool,
        duration_s: float,
        unbiased: bool = False,
    ) -> tuple[str, str, float, float, float]:
        lang_arg = None if (not language or language == "auto") else language
        use_beam = max(1, int(beam_size))
        if unbiased:
            # Wake-word gate MUST be completely unbiased: zero hotwords / initial_prompt
            # so Whisper cannot hallucinate wake names ("Невада.") out of casual speech/noise.
            eff_prompt = None
            eff_hotwords = None
            eff_no_speech_thr = max(0.55, float(self.no_speech_threshold))
        else:
            eff_hotwords = self.hotwords or ""
            if self.personal_vocab is not None:
                try:
                    eff_hotwords = self.personal_vocab.merged_hotwords(eff_hotwords)  # type: ignore[attr-defined]
                except Exception:
                    pass
            eff_prompt = self.initial_prompt or None
            eff_hotwords = eff_hotwords or None
            eff_no_speech_thr = self.no_speech_threshold
        kwargs: dict[str, Any] = {
            "language": lang_arg,
            "beam_size": use_beam,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "no_speech_threshold": eff_no_speech_thr,
            "initial_prompt": eff_prompt,
            "hotwords": eff_hotwords,
        }
        if is_final:
            kwargs.update({
                "best_of": max(5, use_beam),
                "patience": self.patience,
                "temperature": (0.0, 0.2),
                "compression_ratio_threshold": 2.4,
                "log_prob_threshold": -1.0,
                "repetition_penalty": 1.0,
                "no_repeat_ngram_size": 0,
            })
            if self.hallucination_silence_threshold is not None:
                kwargs["word_timestamps"] = True
                kwargs["hallucination_silence_threshold"] = self.hallucination_silence_threshold
        else:
            # Tight cap + stronger repeat penalty on mid-word partial cuts prevents loops
            kwargs.update({
                "temperature": 0.0,
                "repetition_penalty": 1.12,
                "no_repeat_ngram_size": 3,
                "max_new_tokens": max(12, min(64, int(duration_s * 18) + 8)),
            })
        segs, info = self._model.transcribe(audio, **kwargs)
        parts: list[str] = []
        logprobs: list[float] = []
        nospeech_probs: list[float] = []
        for seg in segs:
            nsp = float(getattr(seg, "no_speech_prob", 0.0) or 0.0)
            alp = float(getattr(seg, "avg_logprob", 0.0) or 0.0)
            if unbiased:
                if nsp > 0.55 or alp < -1.15:
                    continue
            else:
                if nsp > 0.78:
                    continue
                if alp < -1.35 and nsp > 0.45:
                    continue
            txt = seg.text.strip()
            if txt:
                parts.append(txt)
                logprobs.append(alp)
                nospeech_probs.append(nsp)
        text = " ".join(parts).strip()
        detected = (getattr(info, "language", "") or "").lower()
        prob = float(getattr(info, "language_probability", 0.0) or 0.0)
        avg_lp = float(np.mean(logprobs)) if logprobs else -2.0
        avg_nsp = float(np.mean(nospeech_probs)) if nospeech_probs else 1.0
        return text, detected, prob, avg_lp, avg_nsp

    def transcribe_array(
        self,
        audio_16k: np.ndarray,
        *,
        language: str | None = None,
        beam_size: int | None = None,
        is_final: bool = True,
        lang_hint: str | None = None,
        unbiased: bool = False,
    ) -> TranscriptionResult:
        if self._model is None and not self.load(warmup=True):
            raise RuntimeError(self._last_error or "Whisper STT unavailable")

        audio = np.asarray(audio_16k, dtype=np.float32).reshape(-1)
        duration_s = audio.size / float(self.sample_rate)
        if duration_s < 0.16 or compute_rms(audio) < 0.0012:
            return TranscriptionResult(
                text="",
                language="",
                language_probability=0.0,
                duration_s=round(duration_s, 3),
                elapsed_ms=0.0,
                device=self._device_label,
                model=self._model_label,
                engine="whisper_large_v3" if "large-v3" in self._model_label.lower() and "turbo" not in self._model_label.lower() else "whisper_turbo",
                is_final=is_final,
            )

        denoised = False
        proc_in = audio
        if is_final and self.adaptive_denoise:
            proc_in, denoised = self.denoiser.process_if_noisy(audio)
        normed = normalize_audio(proc_in, sample_rate=self.sample_rate)
        use_beam = beam_size if beam_size is not None else (
            self.beam_size_final if is_final else self.beam_size_partial
        )
        req_lang = (language if language is not None else self.language).lower()
        effective_lang = req_lang
        if req_lang == "auto" and lang_hint in ALLOWED_AUTO_LANGS:
            effective_lang = lang_hint

        engine_name = (
            "whisper_large_v3"
            if ("large-v3" in self._model_label.lower() and "turbo" not in self._model_label.lower())
            else "whisper_turbo"
        )
        t0 = time.perf_counter()
        with self.gpu_lock:
            if self._model is None:
                raise RuntimeError("Whisper model was unloaded concurrently")
            text, detected, prob, avg_lp, avg_nsp = self._run_transcribe(
                normed,
                language=None if effective_lang == "auto" else effective_lang,
                beam_size=use_beam,
                is_final=is_final,
                duration_s=duration_s,
                unbiased=unbiased,
            )
            # AgyPhone {ru, uk, en} auto-detect confidence fallback:
            # skip redundant second decode when detected language is allowed and text has valid Latin/Cyrillic.
            if req_lang == "auto" and effective_lang == "auto":
                if detected not in ALLOWED_AUTO_LANGS or (prob < 0.45 and not _HAS_LATIN_OR_CYR_RE.search(text)):
                    fallback = "ru"
                    text, detected, prob, avg_lp, avg_nsp = self._run_transcribe(
                        normed,
                        language=fallback,
                        beam_size=use_beam,
                        is_final=is_final,
                        duration_s=duration_s,
                        unbiased=unbiased,
                    )
                    detected = fallback
                    prob = max(prob, 0.5)
            elif not detected:
                detected = effective_lang

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        cleaned = clean_transcript_text(text, duration_s=duration_s)
        if cleaned and self.personal_vocab is not None and is_final:
            try:
                cleaned = self.personal_vocab.apply_corrections(cleaned)  # type: ignore[attr-defined]
            except Exception:
                pass
        return TranscriptionResult(
            text=cleaned,
            language=detected,
            language_probability=prob,
            duration_s=round(duration_s, 3),
            elapsed_ms=round(elapsed_ms, 1),
            device=self._device_label,
            model=self._model_label,
            engine=engine_name,
            is_final=is_final,
            avg_logprob=round(avg_lp, 3),
            no_speech_prob=round(avg_nsp, 3),
            denoised=denoised,
        )

    def transcribe_wav(
        self,
        wav_bytes: bytes,
        *,
        language: str | None = None,
        beam_size: int | None = None,
    ) -> TranscriptionResult:
        audio = wav_bytes_to_float32(wav_bytes, target_rate=self.sample_rate)
        return self.transcribe_array(audio, language=language, beam_size=beam_size, is_final=True)


# ---------------------------------------------------------------------------
# Microphone Streamer with Bluetooth Hot-Swap & Stall Recovery Watchdog
# ---------------------------------------------------------------------------


class MicStreamer:
    """Real-time sounddevice InputStream capture with WASAPI native-rate preference,
    stereo mic-array averaging, anti-aliased resampling, and hot-swap recovery.
    """

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        frame_ms: int = 30,
        input_device: int | str | None = None,
        prefer_wasapi: bool = True,
        on_chunk: Callable[[np.ndarray], None],
        on_status: Callable[[dict[str, Any]], None] | None = None,
        watchdog_enabled: bool = True,
        watchdog_interval_s: float = 1.5,
        stall_timeout_s: float = 2.5,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self.frame_samples = max(1, int(sample_rate * frame_ms / 1000))
        self.input_device = input_device
        self.prefer_wasapi = bool(prefer_wasapi)
        self._on_chunk = on_chunk
        self._on_status = on_status
        self.watchdog_enabled = bool(watchdog_enabled)
        self.watchdog_interval_s = max(0.4, float(watchdog_interval_s))
        self.stall_timeout_s = max(1.0, float(stall_timeout_s))

        self._stop_event = threading.Event()
        self._audio_queue: queue.Queue[np.ndarray | None] = queue.Queue(maxsize=256)
        self._stream: Any = None
        self._stream_registered: bool = False
        self._stream_lock = threading.Lock()
        self._stream_samplerate: int = sample_rate
        self._stream_channels: int = 1
        self._stream_hostapi: str = ""
        self._resampler: StreamingResampler | None = None
        self._active_channel_mode: str = "both"  # "both" | "c0" | "c1"
        self._dead_ch0_streak: int = 0
        self._dead_ch1_streak: int = 0
        self._live_ch0_streak: int = 0
        self._live_ch1_streak: int = 0
        self._active_device_name: str = ""
        self._active_endpoint_id: str | None = None
        self._last_callback_monotonic: float = 0.0
        self._running: bool = False
        self._reopen_count: int = 0
        self._last_error: str = ""
        self._backoff_s: float = 0.5
        self._next_retry_at: float = 0.0
        self._consumer_thread: threading.Thread | None = None
        self._watchdog_thread: threading.Thread | None = None

    def status(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "device": self._active_device_name,
            "hostapi": self._stream_hostapi,
            "channels": self._stream_channels,
            "endpoint_id": self._active_endpoint_id or "",
            "samplerate": self._stream_samplerate,
            "reopen_count": self._reopen_count,
            "error": self._last_error,
        }

    def _emit_status(self, event: str) -> None:
        if self._on_status:
            try:
                st = self.status()
                st["event"] = event
                self._on_status(st)
            except Exception:
                pass

    def start(self) -> None:
        if self._running:
            return
        self._stop_event.clear()
        self._running = True
        self._active_endpoint_id = get_windows_default_endpoint_id(capture=True)
        self._consumer_thread = threading.Thread(
            target=self._consumer_loop, name="agy-voice-mic-consumer", daemon=True
        )
        self._consumer_thread.start()
        self._open_stream()
        if self.watchdog_enabled:
            self._watchdog_thread = threading.Thread(
                target=self._watchdog_loop, name="agy-voice-mic-watchdog", daemon=True
            )
            self._watchdog_thread.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._stop_event.set()
        self._close_stream()
        try:
            self._audio_queue.put_nowait(None)
        except queue.Full:
            pass
        if self._watchdog_thread:
            self._watchdog_thread.join(timeout=1.5)
        if self._consumer_thread:
            self._consumer_thread.join(timeout=1.0)
        self._watchdog_thread = None
        self._consumer_thread = None

    def _close_stream(self) -> None:
        with self._stream_lock:
            stream = self._stream
            self._stream = None
            was_registered = self._stream_registered
            self._stream_registered = False
        try:
            if stream is not None:
                with AUDIO_IO_LOCK:
                    try:
                        stream.stop()
                    except Exception:
                        pass
                    try:
                        stream.close()
                    except Exception:
                        pass
        finally:
            if was_registered:
                register_input_stream_active(-1)

    def _resolve_open_candidates(self, sd: Any) -> list[tuple[int | str | None, str, str]]:
        """Return ordered (device, hostapi_name, device_name) candidates favoring WASAPI default."""
        candidates: list[tuple[int | str | None, str, str]] = []
        if self.input_device is not None:
            try:
                info = sd.query_devices(self.input_device, kind="input")
                hapi = sd.query_hostapis()[info["hostapi"]]["name"]
                candidates.append((self.input_device, str(hapi), str(info.get("name", ""))))
            except Exception:
                candidates.append((self.input_device, "", ""))
            return candidates

        if self.prefer_wasapi:
            try:
                for api in sd.query_hostapis():
                    if "wasapi" in str(api.get("name", "")).lower():
                        idx = int(api.get("default_input_device", -1))
                        if idx >= 0:
                            info = sd.query_devices(idx, kind="input")
                            candidates.append((idx, str(api.get("name", "")), str(info.get("name", ""))))
                        break
            except Exception:
                pass
        try:
            info = sd.query_devices(None, kind="input")
            hapi = sd.query_hostapis()[info["hostapi"]]["name"]
            candidates.append((None, str(hapi), str(info.get("name", ""))))
        except Exception:
            candidates.append((None, "", ""))
        return candidates

    def _open_stream(self, *, reinit_pa: bool = False) -> bool:
        import sounddevice as sd

        if self._stop_event.is_set():
            return False
        self._close_stream()
        if reinit_pa:
            # Wait briefly if TTS/input stream is mid-utterance before refreshing PortAudio device table
            reinit_portaudio_if_idle(wait_s=1.2)
        if self._stop_event.is_set():
            return False

        # Probe candidates & device metadata outside AUDIO_IO_LOCK so TTS barge-in is never stalled.
        probe_plans: list[tuple[int | str | None, str, str, list[tuple[int, int]]]] = []
        last_exc: Exception | None = None
        for dev, hapi_name, cand_name in self._resolve_open_candidates(sd):
            try:
                info = sd.query_devices(dev, kind="input")
                native_sr = int(round(info["default_samplerate"]))
                max_ch = int(info.get("max_input_channels", 1))
                prefer_native = "wasapi" in hapi_name.lower() or max_ch >= 2
                open_plans: list[tuple[int, int]] = []
                if prefer_native:
                    native_ch = 2 if max_ch >= 2 else 1
                    open_plans.append((native_sr, native_ch))
                open_plans.append((self.sample_rate, 1))
                open_plans.append((native_sr, 1))
                dedup: list[tuple[int, int]] = []
                seen_plans: set[tuple[int, int]] = set()
                for try_sr, try_ch in open_plans:
                    if try_sr > 0 and (try_sr, try_ch) not in seen_plans:
                        seen_plans.add((try_sr, try_ch))
                        dedup.append((try_sr, try_ch))
                if dedup:
                    probe_plans.append((dev, hapi_name, cand_name or str(info.get("name", "")), dedup))
            except Exception as exc_dev:
                last_exc = exc_dev

        stream = None
        stream_registered = False
        chosen_sr = self.sample_rate
        chosen_ch = 1
        chosen_hapi = ""
        dev_name = ""

        for dev, hapi_name, cand_name, dedup in probe_plans:
            if self._stop_event.is_set():
                return False
            for try_sr, try_ch in dedup:
                if self._stop_event.is_set():
                    return False
                block = max(1, int(round(try_sr * self.frame_ms / 1000.0)))
                s = None
                cand_reg = False
                try:
                    # Register active input stream BEFORE creating/starting so PortAudio reinit never races it.
                    register_input_stream_active(1)
                    cand_reg = True
                    with AUDIO_IO_LOCK:
                        if self._stop_event.is_set():
                            raise RuntimeError("stopped")
                        s = sd.InputStream(
                            samplerate=try_sr,
                            channels=try_ch,
                            dtype="float32",
                            blocksize=block,
                            device=dev,
                            callback=self._audio_callback,
                        )
                    if self._stop_event.is_set():
                        raise RuntimeError("stopped")
                    new_resampler = (
                        StreamingResampler(try_sr, self.sample_rate)
                        if try_sr != self.sample_rate
                        else None
                    )
                    # Swap resampler/sample_rate atomically at queue boundary before starting callback thread.
                    with self._stream_lock:
                        while True:
                            try:
                                self._audio_queue.get_nowait()
                            except queue.Empty:
                                break
                        self._stream_samplerate = try_sr
                        self._stream_channels = try_ch
                        self._stream_hostapi = hapi_name
                        self._resampler = new_resampler
                        self._active_channel_mode = "both"
                        self._dead_ch0_streak = 0
                        self._dead_ch1_streak = 0
                        self._live_ch0_streak = 0
                        self._live_ch1_streak = 0
                    s.start()
                    if self._stop_event.is_set():
                        raise RuntimeError("stopped")
                    stream = s
                    stream_registered = cand_reg
                    cand_reg = False
                    s = None
                    chosen_sr = try_sr
                    chosen_ch = try_ch
                    chosen_hapi = hapi_name
                    dev_name = cand_name
                    break
                except Exception as exc_plan:
                    if str(exc_plan) != "stopped":
                        last_exc = exc_plan
                    if s is not None:
                        with AUDIO_IO_LOCK:
                            try:
                                s.stop()
                            except Exception:
                                pass
                            try:
                                s.close()
                            except Exception:
                                pass
                    if cand_reg:
                        register_input_stream_active(-1)
                    if self._stop_event.is_set():
                        return False
            if stream is not None:
                break

        if stream is None:
            self._last_error = str(last_exc or "No input stream available")
            self._emit_status("mic_error")
            return False

        with self._stream_lock:
            if self._stop_event.is_set():
                abort_stream = stream
                abort_reg = stream_registered
            else:
                self._stream = stream
                self._stream_registered = stream_registered
                abort_stream = None
                abort_reg = False
        if abort_stream is not None:
            try:
                with AUDIO_IO_LOCK:
                    try:
                        abort_stream.stop()
                    except Exception:
                        pass
                    try:
                        abort_stream.close()
                    except Exception:
                        pass
            finally:
                if abort_reg:
                    register_input_stream_active(-1)
            return False

        self._stream_samplerate = chosen_sr
        self._stream_channels = chosen_ch
        self._stream_hostapi = chosen_hapi
        self._active_device_name = dev_name
        self._active_endpoint_id = get_windows_default_endpoint_id(capture=True)
        self._last_callback_monotonic = time.monotonic()
        self._last_error = ""
        self._backoff_s = 0.5
        self._emit_status("mic_ready")
        return True

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        if self._stop_event.is_set():
            return
        self._last_callback_monotonic = time.monotonic()
        if indata.ndim == 2 and indata.shape[1] >= 2:
            # Smart stereo mic-array downmix with zero temp energy arrays and hysteresis against pops.
            c0 = indata[:, 0]
            c1 = indata[:, 1]
            n = c0.size
            if n > 0:
                ms0 = float(np.dot(c0, c0)) / n
                ms1 = float(np.dot(c1, c1)) / n
            else:
                ms0 = 0.0
                ms1 = 0.0
            dead_thr = 1e-12   # (1e-6)^2
            live_thr = 4e-12   # (2e-6)^2
            if ms0 < dead_thr and ms1 >= live_thr:
                self._dead_ch0_streak += 1
                self._live_ch0_streak = 0
                self._dead_ch1_streak = 0
                if self._dead_ch0_streak >= 10:
                    self._active_channel_mode = "c1"
            elif ms1 < dead_thr and ms0 >= live_thr:
                self._dead_ch1_streak += 1
                self._live_ch1_streak = 0
                self._dead_ch0_streak = 0
                if self._dead_ch1_streak >= 10:
                    self._active_channel_mode = "c0"
            else:
                self._dead_ch0_streak = 0
                self._dead_ch1_streak = 0
                if self._active_channel_mode == "c1" and ms0 >= live_thr:
                    self._live_ch0_streak += 1
                    if self._live_ch0_streak >= 5:
                        self._active_channel_mode = "both"
                        self._live_ch0_streak = 0
                elif self._active_channel_mode == "c0" and ms1 >= live_thr:
                    self._live_ch1_streak += 1
                    if self._live_ch1_streak >= 5:
                        self._active_channel_mode = "both"
                        self._live_ch1_streak = 0
            if self._active_channel_mode == "c1":
                chunk = c1.copy()
            elif self._active_channel_mode == "c0":
                chunk = c0.copy()
            else:
                chunk = np.empty(c0.shape, dtype=np.float32)
                np.add(c0, c1, out=chunk)
                chunk *= 0.5
        else:
            chunk = indata[:, 0].copy() if indata.ndim == 2 else indata.copy()
        try:
            self._audio_queue.put_nowait(chunk)
        except queue.Full:
            try:
                self._audio_queue.get_nowait()
                self._audio_queue.put_nowait(chunk)
            except Exception:
                pass

    def _consumer_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                chunk = self._audio_queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if chunk is None:
                break
            with self._stream_lock:
                resampler = self._resampler
                sr = self._stream_samplerate
            if resampler is not None:
                chunk = resampler.process(chunk)
            elif sr != self.sample_rate:
                chunk = resample_audio(chunk, sr, self.sample_rate)
            if chunk.size == 0:
                continue
            try:
                self._on_chunk(chunk)
            except Exception:
                pass

    def _watchdog_loop(self) -> None:
        while not self._stop_event.wait(self.watchdog_interval_s):
            if not self._running or self._stop_event.is_set():
                break
            now = time.monotonic()
            if now < self._next_retry_at:
                continue

            need_reopen = False
            reason = ""
            with self._stream_lock:
                stream = self._stream
            if stream is None:
                need_reopen = True
                reason = "stream_missing"
            else:
                try:
                    if not stream.active:
                        need_reopen = True
                        reason = "stream_inactive"
                except Exception:
                    need_reopen = True
                    reason = "stream_error"

            if not need_reopen and self._last_callback_monotonic > 0:
                if (now - self._last_callback_monotonic) > self.stall_timeout_s:
                    need_reopen = True
                    reason = "callback_stalled"

            if not need_reopen and self.input_device is None:
                cur_ep = get_windows_default_endpoint_id(capture=True)
                if cur_ep and self._active_endpoint_id and cur_ep != self._active_endpoint_id:
                    need_reopen = True
                    reason = "default_device_changed"

            if need_reopen:
                self._reopen_count += 1
                self._emit_status(f"mic_reconnecting:{reason}")
                try:
                    ok = self._open_stream(reinit_pa=(reason in ("default_device_changed", "callback_stalled", "stream_missing")))
                except Exception as exc:
                    ok = False
                    log.warning("Mic watchdog reopen failed (%s): %s", reason, exc)
                if ok:
                    self._emit_status("mic_reconnected")
                else:
                    self._next_retry_at = time.monotonic() + self._backoff_s
                    self._backoff_s = min(4.0, self._backoff_s * 2.0)


from .tinyasr_stt import TinyASRStt  # noqa: E402,F401
