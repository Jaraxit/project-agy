"""Shared audio DSP, Windows Media Foundation decoding, model discovery, and text utilities.

Zero heavy optional dependencies required: uses only Python stdlib, numpy,
ctypes (Windows built-in DLLs), and sounddevice when enumerating/capturing audio.
Models are ALWAYS resolved relative to the configured `models_dir` (defaulting
to `<Project AGY>/models`). No cross-project hardcoded paths exist here.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import math
import os
from pathlib import Path
import re
import sys
import threading
import types
import uuid
import wave
from typing import Any

import numpy as np

# Default models directory: <Project AGY>/models (sibling of voice/)
DEFAULT_MODELS_DIR = Path(__file__).resolve().parent.parent / "models"

# Short aliases -> HuggingFace repo IDs for cached faster-whisper models
WHISPER_MODEL_ALIASES: dict[str, str] = {
    "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
    "medium": "Systran/faster-whisper-medium",
    "turbo": "deepdml/faster-whisper-large-v3-turbo-ct2",
    "large-v3-turbo": "deepdml/faster-whisper-large-v3-turbo-ct2",
    "whisper_turbo": "deepdml/faster-whisper-large-v3-turbo-ct2",
    "large-v3": "Systran/faster-whisper-large-v3",
    "large": "Systran/faster-whisper-large-v3",
    "whisper_large_v3": "Systran/faster-whisper-large-v3",
}

AUTO_MODEL_PRIORITY_CUDA = (
    "Systran/faster-whisper-large-v3",
    "deepdml/faster-whisper-large-v3-turbo-ct2",
    "Systran/faster-whisper-small",
    "Systran/faster-whisper-base",
    "Systran/faster-whisper-tiny",
)

AUTO_MODEL_PRIORITY_CPU = (
    "Systran/faster-whisper-small",
    "Systran/faster-whisper-base",
    "Systran/faster-whisper-tiny",
    "deepdml/faster-whisper-large-v3-turbo-ct2",
    "Systran/faster-whisper-large-v3",
)

# Clean natural-language Russian prompt (ZERO comma-separated trigger words so Whisper never echoes them!)
# Benchmarked: +5.7 pp better WER than no prompt and +16.5 pp better than old turbo/prompt combo.
DEFAULT_INITIAL_PROMPT = "Команды для голосового помощника на русском и английском."

# Domain vocabulary passed via faster-whisper `hotwords` (decoder bias without prompt-echo hallucinations)
DEFAULT_HOTWORDS = (
    "Project AGY, Antigravity, Невада, AgyDive, Dive, Release, Gemini 4 Helium, "
    "Epic Games, AgyPhone, GTA 6, Chrome, Discord, YouTube, PowerShell"
)

ALLOWED_AUTO_LANGS = {"ru", "uk", "en"}

# Intentional mentions like "antigravity" / "antigravity." MUST NOT be filtered!
HALLUCINATION_PHRASES = {
    "продолжение следует",
    "продолжение следует...",
    "субтитры сделал dimatorzok",
    "субтитры создавал dimatorzok",
    "субтитры создавал",
    "субтитры предоставлены",
    "редактор субтитров а.синецкая",
    "редактор субтитров",
    "субтитры подогнал",
    "субтитры делал",
    "спасибо за просмотр",
    "спасибо за просмотр!",
    "подписывайтесь на канал",
    "подписывайтесь",
    "ставьте лайки",
    "благодарю за внимание",
    "дякую за перегляд",
    "підписуйтесь на канал",
    "команды для голосового помощника",
    "команды для голосового помощника на русском и английском",
    "you",
    "thank you",
    "thanks for watching",
    "gracias",
    "субтитры",
    "музыка",
    "музыкальная заставка",
    "аплодисменты",
    "смех",
    "amara.org",
}

_NVIDIA_DIRS_ADDED = False
_NVIDIA_LOCK = threading.Lock()
_ADDED_DLL_DIRS: list[str] = []

_MF_LOCK = threading.Lock()
_MF_STARTED = False


def add_nvidia_dll_dirs() -> list[str]:
    """Register site-packages/nvidia/*/bin directories so ctranslate2 finds CUDA DLLs."""
    global _NVIDIA_DIRS_ADDED
    with _NVIDIA_LOCK:
        if _NVIDIA_DIRS_ADDED:
            return list(_ADDED_DLL_DIRS)
        candidates: list[str] = []
        seen: set[str] = set()
        for sp in sys.path:
            if not sp:
                continue
            nv = os.path.join(sp, "nvidia")
            if not os.path.isdir(nv):
                continue
            for root, _, _ in os.walk(nv):
                for sub in ("bin", "lib"):
                    p = os.path.join(root, sub)
                    if os.path.isdir(p) and p not in seen:
                        seen.add(p)
                        candidates.append(p)
        if candidates:
            existing_path = os.environ.get("PATH", "")
            os.environ["PATH"] = os.pathsep.join(candidates) + os.pathsep + existing_path
            if hasattr(os, "add_dll_directory"):
                for d in candidates:
                    try:
                        os.add_dll_directory(d)
                    except OSError:
                        pass
        _ADDED_DLL_DIRS.extend(candidates)
        _NVIDIA_DIRS_ADDED = True
        return list(_ADDED_DLL_DIRS)


def stub_pyav_if_missing() -> bool:
    """Stub 'av' when PyAV is unavailable (e.g. Python 3.15rc2).

    faster_whisper imports 'av' at module top level, but passing 1D float32 numpy
    arrays directly to WhisperModel.transcribe() never invokes PyAV.
    Returns True if a stub was injected.
    """
    if "av" in sys.modules:
        return False
    try:
        __import__("av")
        return False
    except ModuleNotFoundError:
        stub = types.ModuleType("av")
        stub.__doc__ = "Stub module injected by Project AGY voice engine (no PyAV)."
        sys.modules["av"] = stub
        return True
    except Exception:
        stub = types.ModuleType("av")
        sys.modules["av"] = stub
        return True


def resolve_models_dir(models_dir: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the active models directory relative to Project AGY (or explicit override)."""
    if models_dir:
        return Path(models_dir).expanduser().resolve()
    for env_key in ("PROJECT_AGY_MODELS_DIR", "AGY_VOICE_MODELS_DIR"):
        env_val = os.environ.get(env_key)
        if env_val:
            return Path(env_val).expanduser().resolve()
    return DEFAULT_MODELS_DIR


def get_hf_hub_cache_dir() -> str:
    """Return the active HuggingFace Hub cache directory."""
    env_hub = os.environ.get("HUGGINGFACE_HUB_CACHE")
    if env_hub:
        return env_hub
    env_home = os.environ.get("HF_HOME")
    if env_home:
        return os.path.join(env_home, "hub")
    return os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")


def discover_cached_models() -> dict[str, dict[str, Any]]:
    """Scan local HuggingFace cache for complete faster-whisper model snapshots."""
    hub_dir = get_hf_hub_cache_dir()
    found: dict[str, dict[str, Any]] = {}
    if not os.path.isdir(hub_dir):
        return found

    for entry in sorted(os.listdir(hub_dir)):
        if not entry.startswith("models--") or "whisper" not in entry.lower():
            continue
        parts = entry.split("--")
        if len(parts) < 3:
            continue
        repo_id = f"{parts[1]}/{parts[2]}"
        snap_root = os.path.join(hub_dir, entry, "snapshots")
        if not os.path.isdir(snap_root):
            continue
        for rev in sorted(os.listdir(snap_root)):
            snap_dir = os.path.join(snap_root, rev)
            if not os.path.isdir(snap_dir):
                continue
            model_bin = os.path.join(snap_dir, "model.bin")
            config_json = os.path.join(snap_dir, "config.json")
            if os.path.isfile(model_bin) and os.path.isfile(config_json):
                size_bytes = 0
                for name in os.listdir(snap_dir):
                    fp = os.path.join(snap_dir, name)
                    if os.path.isfile(fp):
                        try:
                            size_bytes += os.path.getsize(fp)
                        except OSError:
                            pass
                found[repo_id] = {
                    "repo_id": repo_id,
                    "revision": rev,
                    "path": snap_dir,
                    "size_mb": round(size_bytes / (1024 * 1024), 1),
                }
                break
    return found


def resolve_whisper_model(requested: str = "auto", device: str = "cuda") -> tuple[str, str, bool]:
    """Resolve model name/alias to (model_path_or_repo_id, display_name, is_local)."""
    cached = discover_cached_models()
    req = (requested or "auto").strip()
    req_low = req.lower()

    if req_low in ("auto", "smart"):
        order = AUTO_MODEL_PRIORITY_CUDA if device == "cuda" else AUTO_MODEL_PRIORITY_CPU
        for repo_id in order:
            if repo_id in cached:
                return cached[repo_id]["path"], repo_id, True
        if cached:
            first_repo = next(iter(cached))
            return cached[first_repo]["path"], first_repo, True
        return "small", "Systran/faster-whisper-small", False

    if os.path.isdir(req) and os.path.isfile(os.path.join(req, "model.bin")):
        return req, os.path.basename(req), True

    canonical = WHISPER_MODEL_ALIASES.get(req_low, req)
    if canonical in cached:
        return cached[canonical]["path"], canonical, True

    return canonical, canonical, False


def discover_local_piper_assets(
    models_dir: str | os.PathLike[str] | None = None,
    voice_name: str | None = None,
) -> dict[str, str] | None:
    """Locate local espeak-ng.dll + Piper ONNX voice under ``models_dir``.

    Supports multiple installed ``vits-piper-<voice>`` folders (RU/EN, male/female).
    """
    candidates: list[Path] = []
    if models_dir:
        candidates.append(Path(models_dir).expanduser().resolve())
    for env_key in ("PROJECT_AGY_MODELS_DIR", "AGY_VOICE_MODELS_DIR"):
        env_val = os.environ.get(env_key)
        if env_val:
            candidates.append(Path(env_val).expanduser().resolve())
    candidates.append(DEFAULT_MODELS_DIR)

    preferred_voices: list[str] = []
    if voice_name:
        v_clean = str(voice_name).strip().replace("ru-RU-", "ru_RU-").replace("en-US-", "en_US-")
        for prefix in ("piper:", "local_piper:"):
            if v_clean.lower().startswith(prefix):
                v_clean = v_clean[len(prefix):]
        preferred_voices.append(v_clean)
    preferred_voices.extend([
        "ru_RU-irina-medium",
        "ru_RU-dmitri-medium",
        "en_US-amy-medium",
        "en_US-ryan-medium",
    ])

    seen: set[str] = set()
    for base in candidates:
        key = str(base).lower()
        if key in seen or not base.is_dir():
            continue
        seen.add(key)
        piper_dir = base / "piper"
        espeak_dll = piper_dir / "espeak-ng.dll"
        espeak_data = piper_dir / "espeak-ng-data"
        if not (espeak_dll.is_file() and espeak_data.is_dir()):
            continue
        # Check preferred voice folders first, then any vits-piper-* directory
        checked: set[str] = set()
        dirs_to_try: list[tuple[str, Path]] = []
        for vn in preferred_voices:
            if vn not in checked:
                checked.add(vn)
                dirs_to_try.append((vn, base / f"vits-piper-{vn}"))
        for d in sorted(base.glob("vits-piper-*")):
            if d.is_dir():
                vn = d.name.removeprefix("vits-piper-")
                if vn not in checked:
                    checked.add(vn)
                    dirs_to_try.append((vn, d))
        for vn, vdir in dirs_to_try:
            onnx_path = vdir / f"{vn}.onnx"
            tokens_path = vdir / "tokens.txt"
            if onnx_path.is_file() and tokens_path.is_file():
                return {
                    "models_dir": str(base),
                    "piper_dir": str(piper_dir),
                    "espeak_dll": str(espeak_dll),
                    "model_dir": str(vdir),
                    "onnx_path": str(onnx_path),
                    "tokens_path": str(tokens_path),
                    "voice": vn,
                }
    return None


def discover_gigaam_assets(
    models_dir: str | os.PathLike[str] | None = None,
) -> dict[str, str] | None:
    """Locate GigaAM v3 ONNX CTC model + tokens.txt under `<models_dir>/gigaam/`."""
    candidates: list[Path] = []
    if models_dir:
        candidates.append(Path(models_dir).expanduser().resolve())
    for env_key in ("PROJECT_AGY_MODELS_DIR", "AGY_VOICE_MODELS_DIR"):
        env_val = os.environ.get(env_key)
        if env_val:
            candidates.append(Path(env_val).expanduser().resolve())
    candidates.append(DEFAULT_MODELS_DIR)

    seen: set[str] = set()
    for base in candidates:
        key = str(base).lower()
        if key in seen or not base.is_dir():
            continue
        seen.add(key)
        gigaam_dir = base / "gigaam"
        if not gigaam_dir.is_dir():
            continue
        tokens_path = gigaam_dir / "tokens.txt"
        if not tokens_path.is_file():
            continue
        for model_name in ("model.int8.onnx", "model.onnx"):
            model_path = gigaam_dir / model_name
            if model_path.is_file():
                return {
                    "models_dir": str(base),
                    "gigaam_dir": str(gigaam_dir),
                    "model_path": str(model_path),
                    "tokens_path": str(tokens_path),
                    "model": "gigaam-v3-ctc",
                }
    return None


def _discover_single_model_asset(
    subdir: str,
    filenames: tuple[str, ...],
    models_dir: str | os.PathLike[str] | None = None,
) -> str | None:
    candidates: list[Path] = []
    if models_dir:
        candidates.append(Path(models_dir).expanduser().resolve())
    for env_key in ("PROJECT_AGY_MODELS_DIR", "AGY_VOICE_MODELS_DIR"):
        env_val = os.environ.get(env_key)
        if env_val:
            candidates.append(Path(env_val).expanduser().resolve())
    candidates.append(DEFAULT_MODELS_DIR)

    seen: set[str] = set()
    for base in candidates:
        key = str(base).lower()
        if key in seen or not base.is_dir():
            continue
        seen.add(key)
        target_dir = base / subdir
        if not target_dir.is_dir():
            continue
        for fname in filenames:
            fp = target_dir / fname
            if fp.is_file() and fp.stat().st_size > 1024:
                return str(fp)
    return None


def discover_silero_vad_asset(
    models_dir: str | os.PathLike[str] | None = None,
) -> str | None:
    """Locate sherpa_onnx-compatible Silero VAD ONNX model under `<models_dir>/vad/`."""
    return _discover_single_model_asset("vad", ("silero_vad.onnx",), models_dir=models_dir)


def discover_denoiser_asset(
    models_dir: str | os.PathLike[str] | None = None,
) -> str | None:
    """Locate GTCRN / speech-enhancement ONNX model under `<models_dir>/denoiser/`."""
    return _discover_single_model_asset(
        "denoiser",
        ("gtcrn_simple.onnx", "gtcrn.onnx", "dpdfnet2.onnx"),
        models_dir=models_dir,
    )


# ---------------------------------------------------------------------------
# Rate / Speed conversion helpers
# ---------------------------------------------------------------------------

_RATE_PCT_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*%\s*$")


def rate_to_speed_factor(rate: str | float | int | None, default: float = 1.0) -> float:
    """Convert Edge-style rate string ('+8%', '-10%', '+0%') or numeric multiplier to speed factor."""
    if rate is None:
        return default
    if isinstance(rate, (int, float)):
        return max(0.5, min(2.0, float(rate)))
    raw = str(rate).strip()
    if not raw:
        return default
    m = _RATE_PCT_RE.match(raw)
    if m:
        pct = float(m.group(1))
        return max(0.5, min(2.0, 1.0 + pct / 100.0))
    try:
        val = float(raw)
        return max(0.5, min(2.0, val))
    except ValueError:
        return default


def speed_factor_to_rate(speed: float) -> str:
    """Convert numeric speed multiplier (e.g. 1.08) to Edge-style rate string ('+8%')."""
    pct = int(round((max(0.5, min(2.0, float(speed))) - 1.0) * 100.0))
    return f"{pct:+d}%"


# ---------------------------------------------------------------------------
# Audio DSP & WAV helpers
# ---------------------------------------------------------------------------


def _design_lowpass_fir(cutoff_ratio: float, num_taps: int = 31) -> np.ndarray:
    """Blackman-windowed sinc low-pass FIR filter (cutoff_ratio in (0, 0.5) of sample rate)."""
    n = np.arange(num_taps, dtype=np.float64) - (num_taps - 1) / 2.0
    h = 2.0 * cutoff_ratio * np.sinc(2.0 * cutoff_ratio * n)
    h *= np.blackman(num_taps)
    s = float(np.sum(h))
    if abs(s) > 1e-12:
        h /= s
    return h.astype(np.float32)


class StreamingResampler:
    """Anti-aliased streaming resampler with stateful FIR low-pass filter (zero chunk clicks)."""

    def __init__(self, src_rate: int, dst_rate: int, num_taps: int = 31) -> None:
        self.src_rate = int(src_rate)
        self.dst_rate = int(dst_rate)
        self._ratio = float(self.src_rate) / float(self.dst_rate) if self.dst_rate > 0 else 1.0
        self._taps: np.ndarray | None = None
        if self.src_rate > self.dst_rate and self.dst_rate > 0:
            cutoff = 0.45 * float(self.dst_rate) / float(self.src_rate)
            self._taps = _design_lowpass_fir(cutoff, num_taps=num_taps)
        self._tail = np.zeros((num_taps - 1) if self._taps is not None else 0, dtype=np.float32)
        self._phase: float = 0.0

    def reset(self) -> None:
        self._tail.fill(0.0)
        self._phase = 0.0

    def process(self, chunk: np.ndarray) -> np.ndarray:
        src = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if src.size == 0:
            return src
        if self.src_rate == self.dst_rate:
            return src
        if self._taps is not None:
            padded = np.concatenate([self._tail, src])
            self._tail = padded[-(self._taps.size - 1) :].copy()
            filt = np.convolve(padded, self._taps, mode="valid").astype(np.float32, copy=False)
        else:
            filt = src
        # Exact sample-accurate fractional indexing carrying phase across chunks
        if filt.size == 0:
            return np.zeros(0, dtype=np.float32)
        positions = np.arange(self._phase, float(filt.size), self._ratio, dtype=np.float64)
        if positions.size == 0:
            self._phase -= float(filt.size)
            return np.zeros(0, dtype=np.float32)
        self._phase = float(positions[-1] + self._ratio - filt.size)
        xp = np.arange(filt.size, dtype=np.float64)
        return np.interp(positions, xp, filt).astype(np.float32)


def resample_audio(audio: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Anti-aliased 1D float32 resampling (low-pass FIR before downsampling to prevent sibilant aliasing)."""
    if src_rate == dst_rate or audio.size == 0:
        return np.asarray(audio, dtype=np.float32)
    src = np.asarray(audio, dtype=np.float32).reshape(-1)
    if src_rate > dst_rate and src.size >= 32:
        cutoff = 0.45 * float(dst_rate) / float(src_rate)
        taps = _design_lowpass_fir(cutoff, num_taps=min(47, (src.size // 2) * 2 - 1 | 1))
        pad = taps.size // 2
        padded = np.pad(src, (pad, pad), mode="reflect")
        src = np.convolve(padded, taps, mode="valid").astype(np.float32, copy=False)
    target_len = int(round(src.size * float(dst_rate) / float(src_rate)))
    if target_len <= 0:
        return np.zeros(0, dtype=np.float32)
    x_old = np.linspace(0.0, 1.0, src.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
    return np.interp(x_new, x_old, src).astype(np.float32)


def resample_linear(audio: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Backwards-compatible resampling alias (now anti-aliased when downsampling)."""
    return resample_audio(audio, src_rate, dst_rate)


def remove_dc_offset(audio: np.ndarray) -> np.ndarray:
    """Subtract signal mean to remove microphone DC bias."""
    if audio.size == 0:
        return np.asarray(audio, dtype=np.float32)
    arr = np.asarray(audio, dtype=np.float32)
    return (arr - float(np.mean(arr))).astype(np.float32, copy=False)


def highpass_80hz(audio: np.ndarray, sample_rate: int = 16000, cutoff_hz: float = 80.0) -> np.ndarray:
    """Zero-phase reflect-padded 2nd-order Butterworth high-pass filter via numpy FFT.

    Attenuates 50/60/110 Hz laptop fan rumble and plosives with no circular wraparound ringing.
    """
    if audio.size < 32 or sample_rate <= 0:
        return np.asarray(audio, dtype=np.float32)
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    pad = min(x.size - 1, int(sample_rate * 0.05))  # 50 ms reflect pad kills wraparound
    padded = np.pad(x, (pad, pad), mode="reflect") if pad > 0 else x
    freqs = np.fft.rfftfreq(padded.size, d=1.0 / float(sample_rate))
    f4 = freqs * freqs * freqs * freqs
    c4 = float(cutoff_hz) ** 4
    gain = f4 / (f4 + c4)
    out = np.fft.irfft(np.fft.rfft(padded) * gain, n=padded.size).astype(np.float32)
    return out[pad : pad + x.size] if pad > 0 else out


def normalize_audio(
    audio: np.ndarray,
    sample_rate: int = 16000,
    *,
    use_highpass: bool = True,
) -> np.ndarray:
    """Remove DC offset + 2nd-order 80 Hz HPF + percentile-based loudness AGC with soft limiter.

    Unlike single-sample peak AGC (which stalls whenever a single keyboard click hits 0.65),
    98th-percentile normalization reliably lifts quiet laptop-mic speech while leaving silence silent.
    """
    if audio.size == 0:
        return np.asarray(audio, dtype=np.float32)
    out = remove_dc_offset(audio)
    if use_highpass and out.size >= 64:
        out = highpass_80hz(out, sample_rate=sample_rate)
    p98 = float(np.percentile(np.abs(out), 98))
    if p98 > 0.002:
        gain = min(0.55 / p98, 25.0)
        if gain > 1.05 or float(np.max(np.abs(out))) > 0.98:
            out = (np.tanh(out * gain) * 0.90).astype(np.float32)
    return out


def compute_rms(audio: np.ndarray) -> float:
    """Compute RMS energy of a float32 array."""
    if audio.size == 0:
        return 0.0
    a = np.asarray(audio, dtype=np.float32)
    return float(np.sqrt(np.mean(a * a)))


def rms_to_level(rms: float, floor_db: float = -54.0, ceil_db: float = -10.0) -> float:
    """Map linear RMS amplitude to perceptual 0.0..1.0 level for HUD mic bars."""
    if rms <= 1e-7:
        return 0.0
    db = 20.0 * math.log10(rms)
    if db <= floor_db:
        return 0.0
    if db >= ceil_db:
        return 1.0
    return (db - floor_db) / (ceil_db - floor_db)


def wav_bytes_to_float32(wav_bytes: bytes, target_rate: int = 16000) -> np.ndarray:
    """Decode WAV bytes (int16/int32/uint8, mono or multichannel) via stdlib wave."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    if sampwidth == 2:
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        audio = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if framerate != target_rate and audio.size > 0:
        audio = resample_linear(audio, framerate, target_rate)
    return audio.astype(np.float32, copy=False)


def encode_wav_bytes(audio: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Encode 1D float32 [-1, 1] mono audio to 16-bit PCM WAV bytes."""
    clipped = np.clip(np.asarray(audio, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Text cleanup, mixed-script repair, and espeak marker stripping
# ---------------------------------------------------------------------------

_DEGEN_CHAR_REPEAT_RE = re.compile(r"(.)\1{6,}")
_DEGEN_CHAR_TOKEN_RE = re.compile(r"\S*(.)\1{6,}\S*")
_DEGEN_WORD_REPEAT_RE = re.compile(r"\b(\S+)(?:\s+\1){4,}\b", re.IGNORECASE)
_CYR_CHAR_RE = re.compile(r"[а-яА-ЯёЁ]")
_LAT_IN_CYR_RE = re.compile(r"(?<=[а-яА-ЯёЁ])[a-zA-Z]+(?=[а-яА-ЯёЁ])")
_CYR_IN_LAT_RE = re.compile(r"(?<=[a-zA-Z])[а-яА-ЯёЁіІ]+(?=[a-zA-Z])")
_LEADING_LAT_LOOKALIKE_RE = re.compile(r"\b([аАвВсСеЕнНкКмМоОрРтТхХуУіІ])(?=[a-zA-Z]{2})")
_TRAILING_LAT_LOOKALIKE_RE = re.compile(r"([a-zA-Z]{2,})([аАвВсСеЕнНкКмМоОрРтТхХуУіІ])\b")
_TRAILING_CYR_FF_RE = re.compile(r"(?<=[а-яА-ЯёЁ])ff+\b", re.IGNORECASE)
_TRAILING_CYR_LOOKALIKE_RE = re.compile(r"([а-яА-ЯёЁ])([aAcCeEkKmMoOpPxXyY])\b")
_LEADING_CYR_LOOKALIKE_RE = re.compile(r"\b([aAcCeEkKmMoOpPxXyY])(?=[а-яА-ЯёЁ]{3})")
_ESPEAK_MARKER_RE = re.compile(r"\([a-zA-Z0-9_-]+\)")
_AUDIO_TAG_RE = re.compile(
    r"[\[\(]\s*(?:музыка|аплодисменты|смех|тишина|шум|music|applause|laughter|silence|noise|sfx)\s*[\]\)]|♪[^♪]*♪",
    re.IGNORECASE,
)

_LAT_TO_CYR_LOOKALIKE = str.maketrans({
    "a": "а", "A": "А",
    "c": "с", "C": "С",
    "e": "е", "E": "Е",
    "f": "ф", "F": "Ф",
    "h": "н", "H": "Н",
    "k": "к", "K": "К",
    "m": "м", "M": "М",
    "o": "о", "O": "О",
    "p": "р", "P": "Р",
    "x": "х", "X": "Х",
    "y": "у", "Y": "У",
})

_CYR_TO_LAT_LOOKALIKE = str.maketrans({
    "а": "a", "А": "A",
    "в": "b", "В": "B",
    "с": "c", "С": "C",
    "е": "e", "Е": "E",
    "н": "h", "Н": "H",
    "к": "k", "К": "K",
    "м": "m", "М": "M",
    "о": "o", "О": "O",
    "р": "p", "Р": "P",
    "т": "t", "Т": "T",
    "х": "x", "Х": "X",
    "у": "y", "У": "Y",
    "і": "i", "І": "I",
})


def strip_espeak_markers(text: str) -> str:
    """Strip inline espeak language-switch tags like '(en)' or '(ru)' from IPA strings."""
    if not text:
        return ""
    return _ESPEAK_MARKER_RE.sub("", text)


def repair_mixed_cyrillic_latin(text: str) -> str:
    """Repair STT glitches where Latin/Cyrillic lookalikes leak inside a word.

    Examples:
        'шриffтом' -> 'шрифтом'
        'экpaн' -> 'экран'
        'Невадаa.' -> 'Невада.'
        'окнo' -> 'окно'
        'oткрой' -> 'открой'
        'Youтube' -> 'Youtube'
    Never alters pure Latin/English words ('Chrome', 'Times New Roman', 'Omnia videt').
    """
    if not text or not _CYR_CHAR_RE.search(text):
        return text

    def _fix_lat_in_cyr(match: re.Match[str]) -> str:
        seg = match.group(0)
        seg = re.sub(r"ff+", lambda m: "Ф" if m.group(0)[0].isupper() else "ф", seg, flags=re.IGNORECASE)
        return seg.translate(_LAT_TO_CYR_LOOKALIKE)

    def _fix_trailing_lat(match: re.Match[str]) -> str:
        prev_cyr = match.group(1)
        mapped = match.group(2).translate(_LAT_TO_CYR_LOOKALIKE)
        # Guard: only modify words whose Cyrillic prefix precedes the trailing char
        start = match.start(1)
        if start < 2 or not all("\u0400" <= ch <= "\u04ff" for ch in out_cur[start - 2 : start + 1]):
            return match.group(0)
        # Collapse duplicated trailing lookalike vowel/consonant ('Невадаa' -> 'Невада'), else replace ('окнo' -> 'окно')
        if mapped.lower() == prev_cyr.lower():
            return prev_cyr
        return prev_cyr + mapped

    out = _LAT_IN_CYR_RE.sub(_fix_lat_in_cyr, text)
    out = _CYR_IN_LAT_RE.sub(lambda m: m.group(0).translate(_CYR_TO_LAT_LOOKALIKE), out)
    # Fix leading/trailing Cyrillic lookalikes leaking into Latin words ('АgyDive' -> 'AgyDive', 'Рroject' -> 'Project')
    out = _LEADING_LAT_LOOKALIKE_RE.sub(lambda m: m.group(1).translate(_CYR_TO_LAT_LOOKALIKE), out)
    out = _TRAILING_LAT_LOOKALIKE_RE.sub(lambda m: m.group(1) + m.group(2).translate(_CYR_TO_LAT_LOOKALIKE), out)
    out = _TRAILING_CYR_FF_RE.sub("ф", out)
    out_cur = out
    out = _TRAILING_CYR_LOOKALIKE_RE.sub(_fix_trailing_lat, out)
    out = _LEADING_CYR_LOOKALIKE_RE.sub(lambda m: m.group(1).translate(_LAT_TO_CYR_LOOKALIKE), out)
    return out


def has_degenerate_repeat(text: str) -> bool:
    """Return True if text contains a Whisper hallucination repeat loop."""
    if not text:
        return False
    return bool(_DEGEN_CHAR_REPEAT_RE.search(text) or _DEGEN_WORD_REPEAT_RE.search(text))


def clean_transcript_text(text: str, duration_s: float = 1.0) -> str:
    """Drop Whisper hallucinations/repeat loops and repair mixed Latin-in-Cyrillic glitches.

    Preserves legitimate single-word utterances such as 'Antigravity' / 'Antigravity.'.
    """
    cleaned = _AUDIO_TAG_RE.sub(" ", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned.strip())
    if not cleaned:
        return ""
    if _DEGEN_CHAR_REPEAT_RE.search(cleaned):
        cleaned = _DEGEN_CHAR_TOKEN_RE.sub(" ", cleaned)
    if _DEGEN_WORD_REPEAT_RE.search(cleaned):
        cleaned = _DEGEN_WORD_REPEAT_RE.sub(r"\1", cleaned)
    cleaned = repair_mixed_cyrillic_latin(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""
    norm = cleaned.lower().strip(" .,!?-—…:;\"'«»()")
    if not norm or norm in HALLUCINATION_PHRASES:
        return ""
    if any(p in norm for p in ("субтитры создавал", "субтитры сделал", "редактор субтитров", "amara.org")):
        return ""
    if duration_s < 0.65 and len(norm) <= 1:
        return ""
    return cleaned


def normalize_for_diff(text: str) -> str:
    """Normalize partial text for deduplicating unchanged callbacks."""
    return re.sub(r"\s+", " ", (text or "").lower().strip(" .,!?-—…:;"))


def clean_text_for_speech(text: str, max_chars: int = 240) -> str:
    """Strip markdown/code/URLs/espeak tags so spoken output stays crisp and natural."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = re.sub(r"```[\s\S]*?```", " Код готов. ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", "ссылка", cleaned)
    cleaned = re.sub(r"\([a-z]{2}(?:-[a-z]{2})?\)", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[*_~#>|&<]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if max_chars > 0 and len(cleaned) > max_chars:
        cut = cleaned[:max_chars]
        m = re.search(r"^(.{20,}?[.!?])(?:\s|$)", cut)
        if m:
            cleaned = m.group(1).strip()
        else:
            cleaned = re.sub(r"\s+\S*$", "", cut).strip()
    return cleaned


# ---------------------------------------------------------------------------
# Audio device enumeration & Windows default endpoint fingerprinting
# ---------------------------------------------------------------------------


def list_audio_devices() -> dict[str, Any]:
    """Enumerate input and output audio devices via sounddevice."""
    import sounddevice as sd

    hostapis = [api["name"] for api in sd.query_hostapis()]
    raw_devices = sd.query_devices()
    default_in, default_out = sd.default.device

    inputs: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []
    for idx, dev in enumerate(raw_devices):
        info = {
            "index": idx,
            "name": dev["name"],
            "hostapi": hostapis[dev["hostapi"]] if 0 <= dev["hostapi"] < len(hostapis) else str(dev["hostapi"]),
            "default_samplerate": int(round(dev["default_samplerate"])),
            "max_input_channels": int(dev["max_input_channels"]),
            "max_output_channels": int(dev["max_output_channels"]),
        }
        if info["max_input_channels"] > 0:
            info["is_default"] = idx == default_in
            inputs.append(info)
        if info["max_output_channels"] > 0:
            info["is_default"] = idx == default_out
            outputs.append(info)

    return {
        "default_input": int(default_in) if default_in is not None and default_in >= 0 else None,
        "default_output": int(default_out) if default_out is not None and default_out >= 0 else None,
        "inputs": inputs,
        "outputs": outputs,
    }


# ---------------------------------------------------------------------------
# Pure Windows CoreAudio default-device ID probe (detects BT headset hot-swap)
# ---------------------------------------------------------------------------


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> "_GUID":
        return cls.from_buffer_copy(uuid.UUID(s).bytes_le)


def _com_vcall(ptr: ctypes.c_void_p | int, index: int, restype: Any, argtypes: list[Any], *args: Any) -> Any:
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])
    return fn(ptr, *args)


def _com_release(ptr: ctypes.c_void_p | int | None) -> None:
    if not ptr:
        return
    val = ptr.value if isinstance(ptr, ctypes.c_void_p) else ptr
    if val:
        _com_vcall(val, 2, wintypes.ULONG, [])


_CLSID_MMDeviceEnumerator = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
_CLSCTX_ALL = 0x17
_E_CAPTURE = 1
_E_RENDER = 0
_E_CONSOLE = 0


def get_windows_default_endpoint_id(capture: bool = True) -> str | None:
    """Return the live Windows CoreAudio endpoint ID for default mic/speaker.

    Unlike cached PortAudio device indices, this instantly detects Bluetooth
    headset connect/disconnect and default-device switching on Windows.
    Returns None if unavailable or on non-Windows platforms.
    """
    if sys.platform != "win32":
        return None
    ole32 = ctypes.OleDLL("ole32")
    need_uninit = False
    try:
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        hr_co = ole32.CoInitializeEx(None, 0)
        need_uninit = hr_co in (0, 1)
    except OSError:
        pass

    enumerator = ctypes.c_void_p()
    device = ctypes.c_void_p()
    id_ptr = ctypes.c_wchar_p()
    try:
        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long
        hr = ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDeviceEnumerator),
            None,
            _CLSCTX_ALL,
            ctypes.byref(_IID_IMMDeviceEnumerator),
            ctypes.byref(enumerator),
        )
        if hr != 0 or not enumerator.value:
            return None
        data_flow = _E_CAPTURE if capture else _E_RENDER
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint (vtbl index 4)
        hr = _com_vcall(
            enumerator,
            4,
            ctypes.c_long,
            [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)],
            data_flow,
            _E_CONSOLE,
            ctypes.byref(device),
        )
        if hr != 0 or not device.value:
            return None
        # IMMDevice::GetId (vtbl index 5)
        hr = _com_vcall(
            device,
            5,
            ctypes.c_long,
            [ctypes.POINTER(ctypes.c_wchar_p)],
            ctypes.byref(id_ptr),
        )
        if hr != 0 or not id_ptr.value:
            return None
        return str(id_ptr.value)
    except Exception:
        return None
    finally:
        if id_ptr.value:
            try:
                ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
                ole32.CoTaskMemFree(ctypes.cast(id_ptr, ctypes.c_void_p))
            except Exception:
                pass
        _com_release(device)
        _com_release(enumerator)
        if need_uninit:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Pure Windows Media Foundation in-memory audio decoder (MP3/AAC/WAV -> PCM)
# Avoids ffmpeg / PyAV / pydub completely on Windows Python 3.15.
# ---------------------------------------------------------------------------

_MF_VERSION = 0x00020070
_MF_SOURCE_READER_FIRST_AUDIO_STREAM = 0xFFFFFFFD
_MF_SOURCE_READERF_ENDOFSTREAM = 0x00000002

_MF_MT_MAJOR_TYPE = _GUID.from_str("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
_MF_MT_SUBTYPE = _GUID.from_str("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
_MF_MT_AUDIO_NUM_CHANNELS = _GUID.from_str("37e48bf5-645e-4c5b-89de-ada9e29b696a")
_MF_MT_AUDIO_SAMPLES_PER_SECOND = _GUID.from_str("5faeeae7-0290-4c31-9e8a-c534f68d9dba")
_MF_MT_AUDIO_BITS_PER_SAMPLE = _GUID.from_str("f2deb57f-40fa-4764-aa33-ed4f2d1ff669")
_MFMediaType_Audio = _GUID.from_str("73647561-0000-0010-8000-00aa00389b71")
_MFAudioFormat_Float = _GUID.from_str("00000003-0000-0010-8000-00aa00389b71")


def _ensure_mf_started() -> tuple[Any, Any, Any, Any]:
    """Initialize COM (tolerating existing STA) and MFStartup once per process."""
    global _MF_STARTED
    ole32 = ctypes.OleDLL("ole32")
    shlwapi = ctypes.WinDLL("shlwapi")
    mfplat = ctypes.WinDLL("mfplat")
    mfreadwrite = ctypes.WinDLL("mfreadwrite")

    try:
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoInitializeEx(None, 0)
    except OSError:
        pass

    with _MF_LOCK:
        if not _MF_STARTED:
            mfplat.MFStartup.argtypes = [wintypes.ULONG, wintypes.DWORD]
            mfplat.MFStartup.restype = ctypes.c_long
            hr = mfplat.MFStartup(_MF_VERSION, 0)
            if hr != 0:
                raise OSError(f"MFStartup failed with HRESULT 0x{hr & 0xFFFFFFFF:08X}")
            _MF_STARTED = True

    shlwapi.SHCreateMemStream.argtypes = [ctypes.c_void_p, wintypes.UINT]
    shlwapi.SHCreateMemStream.restype = ctypes.c_void_p
    mfplat.MFCreateMFByteStreamOnStream.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    mfplat.MFCreateMFByteStreamOnStream.restype = ctypes.c_long
    mfplat.MFCreateMediaType.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    mfplat.MFCreateMediaType.restype = ctypes.c_long
    mfreadwrite.MFCreateSourceReaderFromByteStream.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    mfreadwrite.MFCreateSourceReaderFromByteStream.restype = ctypes.c_long
    return ole32, shlwapi, mfplat, mfreadwrite


def decode_mp3_to_pcm_windows(mp3_bytes: bytes, target_rate: int | None = None) -> tuple[np.ndarray, int]:
    """Decode MP3 (or any MF-supported audio container) bytes to mono float32 PCM in memory."""
    if sys.platform != "win32":
        raise RuntimeError("Windows Media Foundation decoding is only available on Windows")
    if not mp3_bytes:
        return np.zeros(0, dtype=np.float32), target_rate or 24000

    _, shlwapi, mfplat, mfreadwrite = _ensure_mf_started()

    raw_buf = ctypes.create_string_buffer(mp3_bytes, len(mp3_bytes))
    istream = shlwapi.SHCreateMemStream(ctypes.cast(raw_buf, ctypes.c_void_p), len(mp3_bytes))
    if not istream:
        raise RuntimeError("SHCreateMemStream returned NULL")

    bstream = ctypes.c_void_p()
    reader = ctypes.c_void_p()
    mtype = ctypes.c_void_p()
    out_type = ctypes.c_void_p()
    try:
        hr = mfplat.MFCreateMFByteStreamOnStream(istream, ctypes.byref(bstream))
        if hr != 0:
            raise OSError(f"MFCreateMFByteStreamOnStream failed: 0x{hr & 0xFFFFFFFF:08X}")

        hr = mfreadwrite.MFCreateSourceReaderFromByteStream(bstream, None, ctypes.byref(reader))
        if hr != 0:
            raise OSError(f"MFCreateSourceReaderFromByteStream failed: 0x{hr & 0xFFFFFFFF:08X}")

        hr = mfplat.MFCreateMediaType(ctypes.byref(mtype))
        if hr != 0:
            raise OSError(f"MFCreateMediaType failed: 0x{hr & 0xFFFFFFFF:08X}")

        _com_vcall(
            mtype, 24, ctypes.c_long,
            [ctypes.POINTER(_GUID), ctypes.POINTER(_GUID)],
            ctypes.byref(_MF_MT_MAJOR_TYPE), ctypes.byref(_MFMediaType_Audio),
        )
        _com_vcall(
            mtype, 24, ctypes.c_long,
            [ctypes.POINTER(_GUID), ctypes.POINTER(_GUID)],
            ctypes.byref(_MF_MT_SUBTYPE), ctypes.byref(_MFAudioFormat_Float),
        )
        hr = _com_vcall(
            reader, 7, ctypes.c_long,
            [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p],
            _MF_SOURCE_READER_FIRST_AUDIO_STREAM, None, mtype,
        )
        if hr != 0:
            raise OSError(f"SetCurrentMediaType(Float) failed: 0x{hr & 0xFFFFFFFF:08X}")

        hr = _com_vcall(
            reader, 6, ctypes.c_long,
            [wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
            _MF_SOURCE_READER_FIRST_AUDIO_STREAM, ctypes.byref(out_type),
        )
        if hr != 0:
            raise OSError(f"GetCurrentMediaType failed: 0x{hr & 0xFFFFFFFF:08X}")

        sr = wintypes.UINT()
        ch = wintypes.UINT()
        bps = wintypes.UINT()
        _com_vcall(out_type, 7, ctypes.c_long, [ctypes.POINTER(_GUID), ctypes.POINTER(wintypes.UINT)], ctypes.byref(_MF_MT_AUDIO_SAMPLES_PER_SECOND), ctypes.byref(sr))
        _com_vcall(out_type, 7, ctypes.c_long, [ctypes.POINTER(_GUID), ctypes.POINTER(wintypes.UINT)], ctypes.byref(_MF_MT_AUDIO_NUM_CHANNELS), ctypes.byref(ch))
        _com_vcall(out_type, 7, ctypes.c_long, [ctypes.POINTER(_GUID), ctypes.POINTER(wintypes.UINT)], ctypes.byref(_MF_MT_AUDIO_BITS_PER_SAMPLE), ctypes.byref(bps))

        pcm_chunks: list[bytes] = []
        while True:
            stream_idx = wintypes.DWORD()
            flags = wintypes.DWORD()
            ts = ctypes.c_longlong()
            sample = ctypes.c_void_p()
            hr = _com_vcall(
                reader, 9, ctypes.c_long,
                [
                    wintypes.DWORD, wintypes.DWORD,
                    ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                    ctypes.POINTER(ctypes.c_longlong), ctypes.POINTER(ctypes.c_void_p),
                ],
                _MF_SOURCE_READER_FIRST_AUDIO_STREAM, 0,
                ctypes.byref(stream_idx), ctypes.byref(flags),
                ctypes.byref(ts), ctypes.byref(sample),
            )
            if hr != 0:
                raise OSError(f"ReadSample failed: 0x{hr & 0xFFFFFFFF:08X}")
            if sample.value:
                buf = ctypes.c_void_p()
                try:
                    hr = _com_vcall(sample, 41, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(buf))
                    if hr != 0:
                        raise OSError(f"ConvertToContiguousBuffer failed: 0x{hr & 0xFFFFFFFF:08X}")
                    data_ptr = ctypes.c_void_p()
                    max_len = wintypes.DWORD()
                    cur_len = wintypes.DWORD()
                    hr = _com_vcall(
                        buf, 3, ctypes.c_long,
                        [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)],
                        ctypes.byref(data_ptr), ctypes.byref(max_len), ctypes.byref(cur_len),
                    )
                    if hr == 0:
                        try:
                            if cur_len.value > 0 and data_ptr.value:
                                pcm_chunks.append(ctypes.string_at(data_ptr.value, cur_len.value))
                        finally:
                            _com_vcall(buf, 4, ctypes.c_long, [])
                finally:
                    _com_release(buf)
                    _com_release(sample)
            if flags.value & _MF_SOURCE_READERF_ENDOFSTREAM:
                break

        raw_pcm = b"".join(pcm_chunks)
        if bps.value == 32:
            pcm = np.frombuffer(raw_pcm, dtype=np.float32).copy()
        elif bps.value == 16:
            pcm = np.frombuffer(raw_pcm, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            raise ValueError(f"Unexpected MF decoded bit depth: {bps.value}")

        sample_rate = int(sr.value) if sr.value else 24000
        if ch.value > 1 and pcm.size > 0:
            pcm = pcm.reshape(-1, int(ch.value)).mean(axis=1).astype(np.float32)

        if target_rate and target_rate != sample_rate and pcm.size > 0:
            pcm = resample_linear(pcm, sample_rate, target_rate)
            sample_rate = target_rate
        return pcm, sample_rate
    finally:
        _com_release(out_type)
        _com_release(mtype)
        _com_release(reader)
        _com_release(bstream)
        _com_release(istream)
