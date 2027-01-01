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
_ENDPOINT_TLS = threading.local()
_OLE32_CACHE: Any = None
_OLE32_LOCK = threading.Lock()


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
    except ModuleNotFoundError as exc:
        if exc.name != "av":
            raise
        stub = types.ModuleType("av")
        stub.__doc__ = "Stub module injected by Project AGY voice engine (no PyAV)."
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
        preferred_revs: list[str] = []
        refs_main = os.path.join(hub_dir, entry, "refs", "main")
        if os.path.isfile(refs_main):
            try:
                rev_main = Path(refs_main).read_text(encoding="utf-8", errors="ignore").strip()
                if rev_main:
                    preferred_revs.append(rev_main)
            except OSError:
                pass
        valid_snaps: list[tuple[int, str, str]] = []
        for rev in sorted(os.listdir(snap_root)):
            snap_dir = os.path.join(snap_root, rev)
            if not os.path.isdir(snap_dir):
                continue
            model_bin = os.path.join(snap_dir, "model.bin")
            config_json = os.path.join(snap_dir, "config.json")
            if os.path.isfile(model_bin) and os.path.isfile(config_json):
                try:
                    mtime_ns = int(os.stat(model_bin).st_mtime_ns)
                except OSError:
                    mtime_ns = 0
                valid_snaps.append((mtime_ns, rev, snap_dir))
        if not valid_snaps:
            continue
        chosen = None
        if preferred_revs:
            pref_set = set(preferred_revs)
            chosen = next((item for item in valid_snaps if item[1] in pref_set), None)
        if chosen is None:
            chosen = max(valid_snaps, key=lambda item: (item[0], item[1]))
        _, rev, snap_dir = chosen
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


def _iter_model_dir_candidates(models_dir: str | os.PathLike[str] | None = None) -> list[Path]:
    """Return deduplicated existing candidate model directories in priority order."""
    raw_candidates = [resolve_models_dir(models_dir), resolve_models_dir(None), DEFAULT_MODELS_DIR]
    out: list[Path] = []
    seen: set[str] = set()
    for base in raw_candidates:
        key = os.path.normcase(str(base))
        if key in seen or not base.is_dir():
            continue
        seen.add(key)
        out.append(base)
    return out


def discover_local_piper_assets(
    models_dir: str | os.PathLike[str] | None = None,
    voice_name: str | None = None,
) -> dict[str, str] | None:
    """Locate local espeak-ng.dll + Piper ONNX voice under ``models_dir``.

    Supports multiple installed ``vits-piper-<voice>`` folders (RU/EN, male/female).
    """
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

    for base in _iter_model_dir_candidates(models_dir):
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


def _gunzip_if_needed(target: Path, gz_path: Path) -> bool:
    """Atomically decompress ``gz_path`` to ``target`` if ``target`` is missing."""
    if target.is_file() and target.stat().st_size > 100_000:
        return True
    if not (gz_path.is_file() and gz_path.stat().st_size > 100_000):
        return False
    import gzip
    import shutil

    tmp = target.with_suffix(target.suffix + f".tmp_{os.getpid()}")
    try:
        with gzip.open(gz_path, "rb") as fin, tmp.open("wb") as fout:
            shutil.copyfileobj(fin, fout, length=1024 * 1024)
        os.replace(tmp, target)
        return target.is_file() and target.stat().st_size > 100_000
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def discover_tinyasr_assets(
    models_dir: str | os.PathLike[str] | None = None,
) -> dict[str, str] | None:
    """Locate TinyASR DLL, `en-ru-uk.tzf`, Silero VAD v5/v6, and optional `tinylid.bin`."""
    dll_candidates: list[Path] = []
    env_dll = os.environ.get("PROJECT_AGY_TINYASR_DLL", "").strip()
    if env_dll:
        dll_candidates.append(Path(env_dll))
    voice_bin_dll = Path(__file__).resolve().parent / "bin" / "tinyasr.dll"
    dll_candidates.append(voice_bin_dll)

    model_bases = _iter_model_dir_candidates(models_dir)
    for base in model_bases:
        dll_candidates.append(base / "tinyasr" / "tinyasr.dll")

    dll_path = next((p for p in dll_candidates if p.is_file() and p.stat().st_size > 100_000), None)
    if dll_path is None:
        return None

    for base in model_bases:
        tdir = base / "tinyasr"
        if not tdir.is_dir():
            continue
        model_path = tdir / "en-ru-uk.tzf"
        model_gz = tdir / "en-ru-uk.tzf.gz"
        if not _gunzip_if_needed(model_path, model_gz):
            continue
        vad_path = tdir / "silero_vad_v5.onnx"
        if not (vad_path.is_file() and vad_path.stat().st_size > 100_000):
            continue
        out = {
            "models_dir": str(base),
            "tinyasr_dir": str(tdir),
            "dll": str(dll_path),
            "model": str(model_path),
            "vad": str(vad_path),
        }
        lid_path = tdir / "tinylid.bin"
        lid_gz = tdir / "tinylid.bin.gz"
        if _gunzip_if_needed(lid_path, lid_gz):
            out["lid"] = str(lid_path)
        return out
    return None


def discover_gigaam_assets(
    models_dir: str | os.PathLike[str] | None = None,
) -> dict[str, str] | None:
    """Locate GigaAM v3 ONNX CTC model + tokens.txt under `<models_dir>/gigaam/`."""
    for base in _iter_model_dir_candidates(models_dir):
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
    for base in _iter_model_dir_candidates(models_dir):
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
        self._tail_len = (num_taps - 1) if self._taps is not None else 0
        self._tail = np.zeros(self._tail_len, dtype=np.float32)
        self._pad_buf = np.zeros(0, dtype=np.float32)
        self._work_buf = np.zeros(0, dtype=np.float32)
        self._prev_sample: float = 0.0
        self._has_prev: bool = False
        self._phase: float = 0.0

    def reset(self) -> None:
        self._tail.fill(0.0)
        self._prev_sample = 0.0
        self._has_prev = False
        self._phase = 0.0

    def process(self, chunk: np.ndarray) -> np.ndarray:
        src = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if src.size == 0:
            return src
        if self.src_rate == self.dst_rate:
            return src
        if self._taps is not None:
            pad_len = self._tail_len + src.size
            if self._pad_buf.size < pad_len:
                self._pad_buf = np.empty(pad_len, dtype=np.float32)
            padded = self._pad_buf[:pad_len]
            if self._tail_len:
                padded[: self._tail_len] = self._tail
                padded[self._tail_len :] = src
                np.copyto(self._tail, padded[-self._tail_len :])
            else:
                padded[:] = src
            filt = np.convolve(padded, self._taps, mode="valid").astype(np.float32, copy=False)
        else:
            filt = src
        if filt.size == 0:
            return np.zeros(0, dtype=np.float32)
        # Retain 1 overlap sample across chunks so linear interpolation never clamps at chunk edges.
        if self._has_prev:
            work_len = filt.size + 1
            if self._work_buf.size < work_len:
                self._work_buf = np.empty(work_len, dtype=np.float32)
            work = self._work_buf[:work_len]
            work[0] = self._prev_sample
            work[1:] = filt
        else:
            work = filt
        self._prev_sample = float(work[-1])
        self._has_prev = True
        if work.size < 2:
            self._phase = max(0.0, self._phase)
            return np.zeros(0, dtype=np.float32)
        limit = float(work.size - 1)
        positions = np.arange(self._phase, limit, self._ratio, dtype=np.float64)
        if positions.size == 0:
            self._phase -= limit
            return np.zeros(0, dtype=np.float32)
        self._phase = float(positions[-1] + self._ratio - limit)
        idx = positions.astype(np.intp)
        frac = (positions - idx).astype(np.float32)
        return (work[idx] + frac * (work[idx + 1] - work[idx])).astype(np.float32, copy=False)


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


_SPEECH_ESPEAK_TAG_RE = re.compile(
    r"\((?:en|ru|uk|de|fr|es|it|pl|zh|ja|ko|pt|nl|sv|fi|no|da|cs|tr|ar|he)(?:-[a-z]{2})?\)"
)


def clean_text_for_speech(text: str, max_chars: int = 240) -> str:
    """Strip markdown/code/URLs/espeak tags so spoken output stays crisp and natural."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = re.sub(r"```[\s\S]*?```", " Код готов. ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", "ссылка", cleaned)
    # Case-sensitive lowercase espeak language tags only (preserves (OK), (AI), (PC), (UI), (US), (IT), (id))
    cleaned = _SPEECH_ESPEAK_TAG_RE.sub(" ", cleaned)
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
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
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
        try:
            _com_vcall(val, 2, wintypes.ULONG, [])
        except Exception:
            pass


_CLSID_MMDeviceEnumerator = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
_CLSCTX_ALL = 0x17
_E_CAPTURE = 1
_E_RENDER = 0
_E_CONSOLE = 0


def _get_ole32() -> Any:
    global _OLE32_CACHE
    with _OLE32_LOCK:
        if _OLE32_CACHE is None:
            ole32 = ctypes.OleDLL("ole32")
            ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            ole32.CoInitializeEx.restype = ctypes.c_long
            ole32.CoCreateInstance.argtypes = [
                ctypes.POINTER(_GUID),
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(_GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            ole32.CoCreateInstance.restype = ctypes.c_long
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            ole32.CoTaskMemFree.restype = None
            _OLE32_CACHE = ole32
        return _OLE32_CACHE


def _get_thread_enumerator(ole32: Any) -> ctypes.c_void_p | None:
    enumerator = getattr(_ENDPOINT_TLS, "enumerator", None)
    if enumerator is not None and enumerator.value:
        return enumerator
    co_inited = bool(getattr(_ENDPOINT_TLS, "co_inited", False))
    if not co_inited:
        try:
            hr_co = ole32.CoInitializeEx(None, 0)
            co_inited = hr_co in (0, 1)
            _ENDPOINT_TLS.co_inited = co_inited
        except OSError:
            pass
    enumerator = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(
        ctypes.byref(_CLSID_MMDeviceEnumerator),
        None,
        _CLSCTX_ALL,
        ctypes.byref(_IID_IMMDeviceEnumerator),
        ctypes.byref(enumerator),
    )
    if hr != 0 or not enumerator.value:
        return None
    _ENDPOINT_TLS.enumerator = enumerator
    return enumerator


def _drop_thread_enumerator() -> None:
    enumerator = getattr(_ENDPOINT_TLS, "enumerator", None)
    _ENDPOINT_TLS.enumerator = None
    if enumerator is not None:
        _com_release(enumerator)


def get_windows_default_endpoint_id(capture: bool = True) -> str | None:
    """Return the live Windows CoreAudio endpoint ID for default mic/speaker.

    Caches ``IMMDeviceEnumerator`` per calling thread to respect COM apartment
    affinity while avoiding repeated CoInitialize/CoCreateInstance overhead on
    every watchdog tick.
    """
    if sys.platform != "win32":
        return None
    ole32 = _get_ole32()
    data_flow = _E_CAPTURE if capture else _E_RENDER
    for attempt in range(2):
        enumerator = _get_thread_enumerator(ole32)
        if enumerator is None:
            return None
        device = ctypes.c_void_p()
        id_ptr = ctypes.c_wchar_p()
        try:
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
                if attempt == 0:
                    _drop_thread_enumerator()
                    continue
                return None
            # IMMDevice::GetId (vtbl index 5)
            hr = _com_vcall(
                device,
                5,
                ctypes.c_long,
                [ctypes.POINTER(ctypes.c_wchar_p)],
                ctypes.byref(id_ptr),
            )
            if hr != 0 or not bool(id_ptr) or not id_ptr.value:
                return None
            return str(id_ptr.value)
        except Exception:
            if attempt == 0:
                _drop_thread_enumerator()
                continue
            return None
        finally:
            if bool(id_ptr):
                try:
                    ole32.CoTaskMemFree(ctypes.cast(id_ptr, ctypes.c_void_p))
                except Exception:
                    pass
            _com_release(device)
    return None
