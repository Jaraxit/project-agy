"""TinyASR (Apache-2.0) on-device CPU STT backend via ctypes C API (`tinyasr.dll`).

Features:
- Tiny ~32 MiB quantized INT4 Zipformer pack (`en-ru-uk.tzf`) + optional `tinylid.bin` (~4 MiB).
- Requires Silero VAD v5/v6 (`silero_vad_v5.onnx`, separate from sherpa_onnx's v4 VAD).
- Fast CPU inference (~60 ms/utterance, ~59 MB RAM, 0 MB VRAM, ~270 ms cold load).
- Uses fixed configured language (`ru` / `en` / `uk`) by default to avoid short-clip RU/UK
  misclassification in `tinylid`; when `language="auto"`, restricts `tinylid` to `en,ru`
  (or configured candidates) unless Ukrainian is explicitly requested.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from .audio_utils import (
    clean_transcript_text,
    discover_tinyasr_assets,
    resample_audio,
    wav_bytes_to_float32,
)

log = logging.getLogger("project_agy.voice.tinyasr")


def _norm_lang(lang: str | None) -> str:
    raw = str(lang or "").strip().lower().replace("_", "-")
    if not raw or raw == "auto":
        return "auto"
    base = raw.split("-", 1)[0]
    if base in ("ru", "en", "uk"):
        return base
    return raw


class TinyASRStt:
    """Thread-safe wrapper around `tinyasr.dll` (`dkaraush/tinyasr`, Apache-2.0)."""

    def __init__(
        self,
        *,
        models_dir: str | os.PathLike[str] | None = None,
        num_threads: int = 4,
        sample_rate: int = 16000,
        language: str = "ru",
        hotwords: str = "",
        personal_vocab: Any = None,
        default_auto_candidates: str = "en,ru",
    ) -> None:
        self.models_dir = models_dir
        self.num_threads = max(1, int(num_threads or 4))
        self.sample_rate = int(sample_rate or 16000)
        self.language = _norm_lang(language)
        self.hotwords = (hotwords or "").strip()
        self.personal_vocab = personal_vocab
        self.default_auto_candidates = (default_auto_candidates or "en,ru").strip() or "en,ru"

        self._lock = threading.Lock()
        self._lib: ctypes.CDLL | None = None
        self._models: int | None = None
        self._lid: int | None = None
        self._langs: list[str] = []
        self._assets: dict[str, str] | None = None
        self._version: int = 0
        self._load_ms: float = 0.0
        self._last_error: str = ""
        self._call_count: int = 0
        self._last_ms: float = 0.0

    def has_assets(self) -> bool:
        return discover_tinyasr_assets(self.models_dir) is not None

    @property
    def is_ready(self) -> bool:
        return bool(self._lib is not None and self._models)

    @property
    def last_error(self) -> str:
        return self._last_error

    @staticmethod
    def _bind_api(lib: ctypes.CDLL) -> None:
        lib.tinyasr_version.restype = ctypes.c_uint32
        lib.tinyasr_load_file.argtypes = [
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        lib.tinyasr_load_file.restype = ctypes.c_void_p
        lib.tinyasr_free.argtypes = [ctypes.c_void_p]
        lib.tinyasr_set_threads.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.tinyasr_lang_count.argtypes = [ctypes.c_void_p]
        lib.tinyasr_lang_count.restype = ctypes.c_uint32
        lib.tinyasr_lang.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.tinyasr_lang.restype = ctypes.c_char_p
        lib.tinyasr_file_new.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        lib.tinyasr_file_new.restype = ctypes.c_void_p
        lib.tinyasr_file_set_context.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_float,
        ]
        lib.tinyasr_file_push.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_size_t,
        ]
        lib.tinyasr_file_finish.argtypes = [ctypes.c_void_p]
        lib.tinyasr_file_next.argtypes = [ctypes.c_void_p]
        lib.tinyasr_file_next.restype = ctypes.c_char_p
        lib.tinyasr_file_free.argtypes = [ctypes.c_void_p]

        lib.tinylid_load.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        lib.tinylid_load.restype = ctypes.c_void_p
        lib.tinylid_free.argtypes = [ctypes.c_void_p]
        lib.tinylid_set_threads.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.tinylid_set_vad.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
        lib.tinylid_set_vad.restype = ctypes.c_int32
        lib.tinylid_detect.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_float),
        ]
        lib.tinylid_detect.restype = ctypes.c_int32

    def load(self) -> bool:
        with self._lock:
            if self.is_ready:
                return True
            t0 = time.perf_counter()
            assets = discover_tinyasr_assets(self.models_dir)
            if not assets:
                self._last_error = "TinyASR assets not found (need tinyasr.dll, en-ru-uk.tzf, silero_vad_v5.onnx)"
                return False
            try:
                lib = ctypes.CDLL(assets["dll"])
                self._bind_api(lib)
                ver = int(lib.tinyasr_version())
                err = ctypes.create_string_buffer(512)
                models = lib.tinyasr_load_file(
                    assets["model"].encode("utf-8"),
                    assets["vad"].encode("utf-8"),
                    err,
                    len(err),
                )
                if not models:
                    msg = err.value.decode("utf-8", "replace") or "unknown load error"
                    self._last_error = f"tinyasr_load_file failed: {msg}"
                    return False
                lib.tinyasr_set_threads(models, self.num_threads)
                lang_count = int(lib.tinyasr_lang_count(models))
                langs = [
                    lib.tinyasr_lang(models, i).decode("utf-8", "ignore").lower()
                    for i in range(lang_count)
                ]
                lid = None
                lid_path = assets.get("lid")
                if lid_path and Path(lid_path).is_file():
                    lid_bytes = Path(lid_path).read_bytes()
                    lid_ptr = lib.tinylid_load(lid_bytes, len(lid_bytes))
                    if lid_ptr:
                        lib.tinylid_set_threads(lid_ptr, self.num_threads)
                        vad_bytes = Path(assets["vad"]).read_bytes()
                        lib.tinylid_set_vad(lid_ptr, vad_bytes, len(vad_bytes))
                        lid = lid_ptr
                self._lib = lib
                self._models = models
                self._lid = lid
                self._langs = langs
                self._assets = assets
                self._version = ver
                self._load_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                self._last_error = ""
                log.info(
                    "TinyASR loaded (v%d, langs=%s, lid=%s, threads=%d, %.0f ms)",
                    ver,
                    langs,
                    bool(lid),
                    self.num_threads,
                    self._load_ms,
                )
                return True
            except Exception as exc:
                self._last_error = str(exc)
                log.warning("TinyASR load failed: %s", exc)
                return False

    def unload(self) -> None:
        with self._lock:
            lib = self._lib
            if lib is not None:
                if self._lid:
                    try:
                        lib.tinylid_free(self._lid)
                    except Exception:
                        pass
                if self._models:
                    try:
                        lib.tinyasr_free(self._models)
                    except Exception:
                        pass
            self._lid = None
            self._models = None
            self._langs = []

    def __del__(self) -> None:
        try:
            self.unload()
        except Exception:
            pass

    def status(self) -> dict[str, Any]:
        assets = discover_tinyasr_assets(self.models_dir)
        return {
            "ready": self.is_ready,
            "assets_found": assets is not None,
            "model": "tinyasr-en-ru-uk",
            "version": self._version,
            "langs": list(self._langs),
            "lid_ready": bool(self._lid),
            "threads": self.num_threads,
            "load_ms": self._load_ms,
            "last_ms": self._last_ms,
            "calls": self._call_count,
            "last_error": self._last_error,
        }

    def _build_context_bias(self) -> str:
        parts: list[str] = []
        if self.hotwords:
            parts.append(self.hotwords)
        if self.personal_vocab is not None:
            try:
                vocab_terms = self.personal_vocab.list_vocab().get("terms") or []
                if vocab_terms:
                    parts.append(", ".join(str(t) for t in vocab_terms[:40] if t))
            except Exception:
                pass
        return ", ".join(p for p in parts if p).strip()

    def _resolve_lang_locked(
        self,
        arr: np.ndarray,
        requested_lang: str | None,
    ) -> tuple[str, float, bool]:
        """Return `(lang, prob, has_speech)` while holding `self._lock`."""
        req = _norm_lang(self.language if requested_lang is None else requested_lang)
        if req != "auto" and req in self._langs:
            return req, 1.0, True

        # Auto-detect via tinylid restricted to default_auto_candidates (default: "en,ru")
        if self._lid and self._lib is not None:
            candidates = self.default_auto_candidates
            if req == "uk" and "uk" not in candidates:
                candidates = f"{candidates},uk"
            # Intersect with languages actually supported by the loaded model pack
            cand_list = [c.strip() for c in candidates.split(",") if c.strip() in self._langs]
            if not cand_list:
                cand_list = list(self._langs)
            cand_bytes = ",".join(cand_list).encode("utf-8")
            ptr = arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
            out_buf = ctypes.create_string_buffer(32)
            prob = ctypes.c_float(0.0)
            rc = int(
                self._lib.tinylid_detect(
                    self._lid,
                    ptr,
                    arr.size,
                    cand_bytes,
                    out_buf,
                    len(out_buf),
                    ctypes.byref(prob),
                )
            )
            if rc == 0:
                return "", 0.0, False
            if rc == 1:
                det = out_buf.value.decode("utf-8", "ignore").lower()
                p = float(prob.value)
                if det in self._langs and p >= 0.55:
                    return det, p, True

        fallback = "ru" if "ru" in self._langs else (self._langs[0] if self._langs else "en")
        return fallback, 0.5, True

    def transcribe_array(
        self,
        audio_16k: np.ndarray,
        *,
        language: str | None = None,
        is_final: bool = True,
        unbiased: bool = False,
        beam_size: int | None = None,
    ) -> Any:
        from .stt_unified import TranscriptionResult

        arr = np.ascontiguousarray(np.asarray(audio_16k, dtype=np.float32).reshape(-1))
        dur_s = float(arr.size) / float(self.sample_rate) if self.sample_rate > 0 else 0.0
        if arr.size == 0:
            return TranscriptionResult(
                text="",
                language=_norm_lang(language or self.language),
                language_probability=0.0,
                duration_s=0.0,
                elapsed_ms=0.0,
                device="cpu",
                model="tinyasr-en-ru-uk",
                engine="tinyasr",
                is_final=is_final,
            )

        if not self.is_ready and not self.load():
            raise RuntimeError(self._last_error or "TinyASR unavailable")

        t0 = time.perf_counter()
        beam = int(beam_size) if beam_size is not None else (4 if is_final else 1)
        beam = max(1, min(8, beam))

        with self._lock:
            lib = self._lib
            models = self._models
            if lib is None or not models:
                raise RuntimeError("TinyASR unloaded")
            chosen_lang, lang_prob, has_speech = self._resolve_lang_locked(arr, language)
            if not has_speech:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                self._last_ms = elapsed_ms
                self._call_count += 1
                return TranscriptionResult(
                    text="",
                    language="none",
                    language_probability=0.0,
                    duration_s=round(dur_s, 3),
                    elapsed_ms=elapsed_ms,
                    device="cpu",
                    model="tinyasr-en-ru-uk",
                    engine="tinyasr",
                    is_final=is_final,
                )

            err = ctypes.create_string_buffer(512)
            f = lib.tinyasr_file_new(models, chosen_lang.encode("utf-8"), beam, err, len(err))
            if not f:
                msg = err.value.decode("utf-8", "replace") or "tinyasr_file_new failed"
                raise RuntimeError(f"tinyasr_file_new({chosen_lang!r}) failed: {msg}")
            try:
                if not unbiased:
                    ctx_str = self._build_context_bias()
                    if ctx_str:
                        lib.tinyasr_file_set_context(f, ctx_str.encode("utf-8"), None, None, 1.5)
                ptr = arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                lib.tinyasr_file_push(f, ptr, arr.size)
                lib.tinyasr_file_finish(f)
                words: list[str] = []
                while True:
                    raw = lib.tinyasr_file_next(f)
                    if not raw:
                        break
                    items = json.loads(raw.decode("utf-8", "replace"))
                    if isinstance(items, list):
                        for it in items:
                            if isinstance(it, dict):
                                w = str(it.get("text") or "").strip()
                                if w:
                                    words.append(w)
                text = " ".join(words)
            finally:
                lib.tinyasr_file_free(f)

        text = clean_transcript_text(text)
        if text and self.personal_vocab is not None:
            try:
                text = str(self.personal_vocab.apply(text) or text)
            except Exception:
                pass

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        self._last_ms = elapsed_ms
        self._call_count += 1
        return TranscriptionResult(
            text=text,
            language=chosen_lang,
            language_probability=round(lang_prob, 3),
            duration_s=round(dur_s, 3),
            elapsed_ms=elapsed_ms,
            device="cpu",
            model="tinyasr-en-ru-uk",
            engine="tinyasr",
            is_final=is_final,
        )

    def transcribe_wav(self, wav_bytes: bytes, *, language: str | None = None) -> Any:
        audio = wav_bytes_to_float32(wav_bytes, target_rate=self.sample_rate)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if audio.size > 0 and self.sample_rate != 16000:
            audio = resample_audio(audio, self.sample_rate, 16000)
        return self.transcribe_array(audio, language=language, is_final=True)
