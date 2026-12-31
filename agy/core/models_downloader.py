"""On-demand speech model & voice pack downloader for Project AGY / AGYstorm.

Downloads official open speech packages into ``models/`` (plus HuggingFace Whisper
and Silero Hub caches), separated cleanly into STT (recognition) and TTS (synthesis)
categories with explicit module dependencies, certifi SSL, and HTTP Range resume.
"""

from __future__ import annotations

import gzip
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from core.ssl_utils import apply_certifi_env, find_silero_v5_pt, get_ssl_context, safe_torch_hub_dir

log = logging.getLogger("project_agy.models_downloader")

_SILERO_HUB_LOCK = threading.Lock()

# Official k2-fsa/sherpa-onnx, snakers4/silero-models & HuggingFace releases
MODEL_CATALOG: dict[str, dict[str, Any]] = {
    # ── Speech Recognition (STT) ──────────────────────────────────────────────
    "tinyasr_en_ru_uk": {
        "id": "tinyasr_en_ru_uk",
        "label": "TinyASR EN/RU/UK INT4 (~31.9 MB, default CPU, Apache-2.0)",
        "category": "stt",
        "group": "core",
        "usedBy": ["agyQuickTask"],
        "kind": "gzip_file",
        "url": "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/en-ru-uk.tzf.gz",
        "dest_rel": "tinyasr/en-ru-uk.tzf",
        "size_mb": 31.9,
    },
    "tinyasr_tinylid": {
        "id": "tinyasr_tinylid",
        "label": "TinyLID language detector (~3.7 MB, Apache-2.0)",
        "category": "stt",
        "group": "core",
        "usedBy": ["agyQuickTask"],
        "kind": "gzip_file",
        "url": "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/tinylid.bin.gz",
        "dest_rel": "tinyasr/tinylid.bin",
        "size_mb": 3.7,
    },
    "silero_vad_v5": {
        "id": "silero_vad_v5",
        "label": "Silero VAD v5/v6 for TinyASR (~2.1 MB, MIT)",
        "category": "stt",
        "group": "core",
        "usedBy": ["agyQuickTask"],
        "kind": "file",
        "url": "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        "dest_rel": "tinyasr/silero_vad_v5.onnx",
        "size_mb": 2.1,
    },
    "silero_vad": {
        "id": "silero_vad",
        "label": "Silero VAD (0.6 MB)",
        "category": "stt",
        "group": "core",
        "usedBy": ["agyQuickTask"],
        "kind": "file",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
        "dest_rel": "vad/silero_vad.onnx",
        "size_mb": 0.6,
    },
    "gigaam": {
        "id": "gigaam",
        "label": "GigaAM v3 int8 RU (~230 MB)",
        "category": "stt",
        "group": "core",
        "usedBy": ["agyQuickTask"],
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-ctc-giga-am-v3-russian-2025-12-16.tar.bz2",
        "dest_rel": "gigaam",
        "check_rel": "gigaam/model.int8.onnx",
        "size_mb": 230.0,
    },
    "whisper_large_v3": {
        "id": "whisper_large_v3",
        "label": "Whisper large-v3 (~3.1 GB, CUDA / high accuracy)",
        "category": "stt",
        "group": "core",
        "usedBy": ["agyQuickTask"],
        "kind": "hf_whisper",
        "repo_id": "Systran/faster-whisper-large-v3",
        "url": "https://huggingface.co/Systran/faster-whisper-large-v3",
        "size_mb": 3090.0,
    },
    "whisper_turbo": {
        "id": "whisper_turbo",
        "label": "Whisper large-v3-turbo (~1.6 GB, fast CUDA)",
        "category": "stt",
        "group": "voice",
        "usedBy": ["agyQuickTask"],
        "kind": "hf_whisper",
        "repo_id": "deepdml/faster-whisper-large-v3-turbo-ct2",
        "url": "https://huggingface.co/deepdml/faster-whisper-large-v3-turbo-ct2",
        "size_mb": 1620.0,
    },
    # ── Speech Synthesis (TTS) ────────────────────────────────────────────────
    "silero_v5_ru": {
        "id": "silero_v5_ru",
        "label": "Silero TTS v5 RU (baya/kseniya/xenia/aidar/eugene, ~139 MB)",
        "category": "tts",
        "group": "core",
        "usedBy": ["agyQuickTask", "agyPhone"],
        "kind": "silero_hub",
        "url": "https://github.com/snakers4/silero-models",
        "size_mb": 139.0,
    },
    "ru_RU-irina-medium": {
        "id": "ru_RU-irina-medium",
        "label": "Piper Irina RU (female, ~63 MB)",
        "category": "tts",
        "group": "core",
        "usedBy": ["agyQuickTask", "agyPhone"],
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-irina-medium.tar.bz2",
        "dest_rel": "vits-piper-ru_RU-irina-medium",
        "check_rel": "vits-piper-ru_RU-irina-medium/ru_RU-irina-medium.onnx",
        "size_mb": 63.0,
    },
    "ru_RU-dmitri-medium": {
        "id": "ru_RU-dmitri-medium",
        "label": "Piper Dmitri RU (male, ~63 MB)",
        "category": "tts",
        "group": "voice",
        "usedBy": ["agyQuickTask", "agyPhone"],
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-dmitri-medium.tar.bz2",
        "dest_rel": "vits-piper-ru_RU-dmitri-medium",
        "check_rel": "vits-piper-ru_RU-dmitri-medium/ru_RU-dmitri-medium.onnx",
        "size_mb": 63.0,
    },
    "en_US-amy-medium": {
        "id": "en_US-amy-medium",
        "label": "Piper Amy EN (female, ~63 MB)",
        "category": "tts",
        "group": "voice",
        "usedBy": ["agyQuickTask", "agyPhone"],
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-en_US-amy-medium.tar.bz2",
        "dest_rel": "vits-piper-en_US-amy-medium",
        "check_rel": "vits-piper-en_US-amy-medium/en_US-amy-medium.onnx",
        "size_mb": 63.0,
    },
    "en_US-ryan-medium": {
        "id": "en_US-ryan-medium",
        "label": "Piper Ryan EN (male, ~63 MB)",
        "category": "tts",
        "group": "voice",
        "usedBy": ["agyQuickTask", "agyPhone"],
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-en_US-ryan-medium.tar.bz2",
        "dest_rel": "vits-piper-en_US-ryan-medium",
        "check_rel": "vits-piper-en_US-ryan-medium/en_US-ryan-medium.onnx",
        "size_mb": 63.0,
    },
}

MODEL_BUNDLES: dict[str, list[str]] = {
    "all_core": ["tinyasr_en_ru_uk", "tinyasr_tinylid", "silero_vad_v5", "silero_vad", "silero_v5_ru", "ru_RU-irina-medium"],
    "all_storm_core": ["tinyasr_en_ru_uk", "tinyasr_tinylid", "silero_vad_v5", "silero_vad", "ru_RU-irina-medium"],
    "all_tinyasr": ["tinyasr_en_ru_uk", "tinyasr_tinylid", "silero_vad_v5"],
    "all_stt": ["tinyasr_en_ru_uk", "tinyasr_tinylid", "silero_vad_v5", "silero_vad", "gigaam", "whisper_large_v3"],
    "all_tts": [
        "silero_v5_ru",
        "ru_RU-irina-medium",
        "ru_RU-dmitri-medium",
        "en_US-amy-medium",
        "en_US-ryan-medium",
    ],
    "all_en": ["en_US-amy-medium", "en_US-ryan-medium"],
}

# Explicit mapping from STT engine identifiers in AgyHub -> required model id.
STT_ENGINE_TO_MODEL: dict[str, str] = {
    "tinyasr": "tinyasr_en_ru_uk",
    "gigaam": "gigaam",
    "whisper_turbo": "whisper_turbo",
    "whisper_large_v3": "whisper_large_v3",
    "smart": "whisper_large_v3",
}

# Explicit mapping from TTS voice identifiers in AgyHub / AgyPhone -> required model id.
VOICE_TO_MODEL: dict[str, str] = {
    "baya": "silero_v5_ru",
    "kseniya": "silero_v5_ru",
    "xenia": "silero_v5_ru",
    "aidar": "silero_v5_ru",
    "eugene": "silero_v5_ru",
    "ru_RU-irina-medium": "ru_RU-irina-medium",
    "ru_RU-dmitri-medium": "ru_RU-dmitri-medium",
    "en_US-amy-medium": "en_US-amy-medium",
    "en_US-ryan-medium": "en_US-ryan-medium",
}


def _hf_whisper_installed(repo_id: str) -> bool:
    """Return True if a complete faster-whisper snapshot exists in the local HF cache."""
    hub_dir = Path(
        os.environ.get("HUGGINGFACE_HUB_CACHE")
        or (Path.home() / ".cache" / "huggingface" / "hub")
    )
    folder = hub_dir / ("models--" + repo_id.replace("/", "--")) / "snapshots"
    if not folder.is_dir():
        return False
    for snap in folder.iterdir():
        if not snap.is_dir():
            continue
        model_bin = snap / "model.bin"
        cfg_json = snap / "config.json"
        has_tok = (snap / "tokenizer.json").is_file() and (snap / "tokenizer.json").stat().st_size > 0
        has_vocab = any(
            v.is_file() and v.stat().st_size > 0 for v in snap.glob("vocabulary.*")
        )
        if (
            model_bin.is_file()
            and model_bin.stat().st_size > 1_000_000
            and cfg_json.is_file()
            and cfg_json.stat().st_size > 0
            and (has_tok or has_vocab)
        ):
            return True
    return False


class ModelDownloader:
    """Thread-safe background model fetcher with certifi SSL, Range resume & progress."""

    def __init__(self, models_dir: str | Path) -> None:
        self.models_dir = Path(models_dir)
        self._lock = threading.RLock()
        self._active: dict[str, dict[str, Any]] = {}

    def _is_installed(self, item: dict[str, Any]) -> bool:
        kind = item["kind"]
        if kind == "silero_hub":
            return find_silero_v5_pt(self.models_dir) is not None
        if kind == "hf_whisper":
            return _hf_whisper_installed(str(item["repo_id"]))
        check = item.get("check_rel") or item.get("dest_rel")
        if not check:
            return False
        target = self.models_dir / check
        return target.is_file() and target.stat().st_size > 100_000

    def _part_path_for(self, mid: str, meta: dict[str, Any]) -> Path | None:
        kind = meta["kind"]
        if kind == "file":
            dest = self.models_dir / meta["dest_rel"]
            return dest.with_suffix(dest.suffix + ".part")
        if kind == "gzip_file":
            return self.models_dir / ".downloads" / f"{mid}.gz.part"
        if kind == "tar_bz2":
            return self.models_dir / ".downloads" / f"{mid}.tar.bz2.part"
        return None

    def status(self) -> dict[str, Any]:
        with self._lock:
            active_snap = {k: dict(v) for k, v in self._active.items()}
        items: list[dict[str, Any]] = []
        for mid, meta in MODEL_CATALOG.items():
            job = active_snap.get(mid) or {}
            part_p = self._part_path_for(mid, meta)
            try:
                partial_bytes = int(part_p.stat().st_size) if (part_p and part_p.is_file()) else 0
            except OSError:
                partial_bytes = 0
            items.append(
                {
                    "id": mid,
                    "label": meta["label"],
                    "category": meta["category"],
                    "group": meta["group"],
                    "usedBy": list(meta.get("usedBy") or []),
                    "sizeMb": meta["size_mb"],
                    "installed": self._is_installed(meta),
                    "state": job.get("state", "idle"),
                    "progress": job.get("progress", 0.0),
                    "error": job.get("error", ""),
                    "partialMb": round(partial_bytes / (1024 * 1024), 1) if partial_bytes > 0 else 0.0,
                }
            )
        return {
            "modelsDir": str(self.models_dir),
            "bundles": MODEL_BUNDLES,
            "voiceToModel": VOICE_TO_MODEL,
            "sttEngineToModel": STT_ENGINE_TO_MODEL,
            "items": items,
        }

    def start_download(self, model_id: str) -> dict[str, Any]:
        mid = str(model_id or "").strip()
        if mid in MODEL_BUNDLES:
            ids = list(MODEL_BUNDLES[mid])
        elif mid in MODEL_CATALOG:
            ids = [mid]
        else:
            return {"ok": False, "error": f"Unknown model id: {mid}"}

        started: list[str] = []
        for target_id in ids:
            meta = MODEL_CATALOG[target_id]
            if self._is_installed(meta):
                continue
            with self._lock:
                cur = self._active.get(target_id)
                if cur and cur.get("state") in ("downloading", "extracting"):
                    continue
                self._active[target_id] = {"state": "downloading", "progress": 0.0, "error": ""}
            t = threading.Thread(
                target=self._run_download,
                args=(target_id, meta),
                name=f"model-dl-{target_id}",
                daemon=True,
            )
            t.start()
            started.append(target_id)
        return {"ok": True, "started": started, "status": self.status()}

    def _set_job(self, mid: str, state: str, progress: float = 0.0, error: str = "") -> None:
        with self._lock:
            self._active[mid] = {"state": state, "progress": round(progress, 3), "error": error}

    def _download_file(self, url: str, dest: Path, mid: str, *, tmp_path: Path | None = None) -> None:
        """Download ``url`` to ``dest`` with certifi SSL and HTTP Range resume support."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = tmp_path if tmp_path is not None else dest.with_suffix(dest.suffix + ".part")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        existing = int(tmp.stat().st_size) if tmp.is_file() else 0
        headers = {"User-Agent": "ProjectAGY/2.3"}
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"
        req = urllib.request.Request(url, headers=headers)
        ctx = get_ssl_context()
        try:
            resp = urllib.request.urlopen(req, timeout=180, context=ctx)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and existing > 0:
                # Server rejected Range — discard partial file and retry cleanly once without Range.
                tmp.unlink(missing_ok=True)
                existing = 0
                headers.pop("Range", None)
                req = urllib.request.Request(url, headers=headers)
                resp = urllib.request.urlopen(req, timeout=180, context=ctx)
            else:
                raise

        with resp:
            status_code = int(getattr(resp, "status", 200) or 200)
            append = False
            if existing > 0 and status_code == 206:
                cr = str(resp.headers.get("Content-Range") or "").strip()
                m_cr = re.match(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", cr, re.I)
                if m_cr and int(m_cr.group(1)) == existing:
                    append = True
                elif not cr:
                    # Allow minimal mocked 206 responses only if caller omitted Content-Range? No — restart safely!
                    log.warning("HTTP 206 without valid Content-Range (%r) for %s; restarting from byte 0", cr, mid)
                    existing = 0
                else:
                    log.warning("HTTP 206 Content-Range mismatch (%r != start %d) for %s; restarting from byte 0", cr, existing, mid)
                    existing = 0
            elif not append:
                existing = 0
            cl_raw = resp.headers.get("Content-Length") or "0"
            try:
                content_len = int(cl_raw)
            except ValueError:
                content_len = 0
            total = (existing + content_len) if content_len > 0 else 0
            read = existing
            last_report = 0.0
            mode = "ab" if append else "wb"
            with open(tmp, mode) as out:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    read += len(chunk)
                    now = time.monotonic()
                    if now - last_report >= 0.25:
                        last_report = now
                        prog = (read / total) if total > 0 else 0.5
                        self._set_job(mid, "downloading", min(0.95, prog))
        if total > 0 and read < total:
            raise IOError(f"Incomplete download ({read}/{total} bytes) for {mid}")
        os.replace(tmp, dest)

    def _run_download(self, mid: str, meta: dict[str, Any]) -> None:
        try:
            self.models_dir.mkdir(parents=True, exist_ok=True)
            kind = meta["kind"]
            if kind == "silero_hub":
                ca = apply_certifi_env()
                hub_dir = safe_torch_hub_dir(self.models_dir)
                torch_home = str(hub_dir.parent) if hub_dir.name == "hub" else str(hub_dir)
                child_env = {**os.environ, "TORCH_HOME": torch_home}
                if ca:
                    child_env["SSL_CERT_FILE"] = ca
                    child_env["REQUESTS_CA_BUNDLE"] = ca
                script = (
                    "import os, ssl, torch\n"
                    "ca = os.environ.get('SSL_CERT_FILE')\n"
                    "if ca:\n"
                    "    ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=ca)\n"
                    f"torch.hub.set_dir({str(hub_dir)!r})\n"
                    "torch.hub.load(repo_or_dir='snakers4/silero-models', model='silero_tts', language='ru', speaker='v5_ru', trust_repo=True)\n"
                )
                with _SILERO_HUB_LOCK:
                    proc = subprocess.run(
                        [sys.executable, "-c", script],
                        env=child_env,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=300,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                if proc.returncode != 0:
                    err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:240]
                    raise RuntimeError(f"Silero download failed: {err}")
                if find_silero_v5_pt(self.models_dir) is None:
                    raise RuntimeError("Silero v5_ru.pt weight file missing after download (check antivirus/disk/non-ASCII path).")
            elif kind == "hf_whisper":
                apply_certifi_env()
                self._set_job(mid, "downloading", 0.05)
                from huggingface_hub import snapshot_download

                snapshot_download(
                    repo_id=str(meta["repo_id"]),
                    allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"],
                )
            elif kind == "file":
                dest = self.models_dir / meta["dest_rel"]
                self._download_file(meta["url"], dest, mid, tmp_path=self._part_path_for(mid, meta))
            elif kind == "gzip_file":
                part_gz = self._part_path_for(mid, meta)
                assert part_gz is not None
                dl_dir = self.models_dir / ".downloads"
                dl_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix="agy_gz_", dir=str(dl_dir)) as td:
                    gz_arc = Path(td) / f"{mid}.gz"
                    self._download_file(meta["url"], gz_arc, mid, tmp_path=part_gz)
                    self._set_job(mid, "extracting", 0.96)
                    dest = self.models_dir / meta["dest_rel"]
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    stage = dest.with_suffix(dest.suffix + f".tmp_{os.getpid()}")
                    try:
                        with gzip.open(gz_arc, "rb") as fin, stage.open("wb") as fout:
                            shutil.copyfileobj(fin, fout, length=1024 * 1024)
                        os.replace(stage, dest)
                    except Exception:
                        stage.unlink(missing_ok=True)
                        raise
            elif kind == "tar_bz2":
                part_arc = self._part_path_for(mid, meta)
                assert part_arc is not None
                dl_dir = self.models_dir / ".downloads"
                dl_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix="agy_mdl_", dir=str(dl_dir)) as td:
                    arc = Path(td) / "model.tar.bz2"
                    self._download_file(meta["url"], arc, mid, tmp_path=part_arc)
                    self._set_job(mid, "extracting", 0.96)
                    ext_dir = Path(td) / "ext"
                    ext_dir.mkdir()
                    with tarfile.open(arc, "r:bz2") as tf:
                        ext_root = ext_dir.resolve()
                        safe_members = []
                        for member in tf.getmembers():
                            if member.issym() or member.islnk() or member.isdev():
                                raise RuntimeError(f"Unsafe archive link/device entry: {member.name}")
                            mp = (ext_dir / member.name).resolve()
                            if not mp.is_relative_to(ext_root):
                                raise RuntimeError(f"Unsafe archive entry: {member.name}")
                            safe_members.append(member)
                        try:
                            tf.extractall(ext_dir, members=safe_members, filter="data")
                        except TypeError:
                            tf.extractall(ext_dir, members=safe_members)
                    top_dirs = [p for p in ext_dir.iterdir() if p.is_dir()]
                    src_root = top_dirs[0] if len(top_dirs) == 1 else ext_dir
                    dest = self.models_dir / meta["dest_rel"]
                    stage_dest = self.models_dir / f".staging_{mid}_{os.getpid()}"
                    if stage_dest.exists():
                        shutil.rmtree(stage_dest, ignore_errors=True)
                    shutil.copytree(src_root, stage_dest)
                    if mid == "gigaam" and not (stage_dest / "model.int8.onnx").exists():
                        target_onnx = (stage_dest / "model.int8.onnx").resolve()
                        for cand in stage_dest.rglob("*.int8.onnx"):
                            if cand.resolve() != target_onnx:
                                shutil.copy2(cand, target_onnx)
                            break
                        target_tok = (stage_dest / "tokens.txt").resolve()
                        for cand in stage_dest.rglob("tokens.txt"):
                            if cand.resolve() != target_tok:
                                shutil.copy2(cand, target_tok)
                            break
                    old_bak = self.models_dir / f".bak_{mid}_{os.getpid()}"
                    if old_bak.exists():
                        shutil.rmtree(old_bak, ignore_errors=True)
                    try:
                        if dest.exists():
                            os.replace(dest, old_bak)
                        os.replace(stage_dest, dest)
                        if old_bak.exists():
                            shutil.rmtree(old_bak, ignore_errors=True)
                    except Exception:
                        if not dest.exists() and old_bak.exists():
                            os.replace(old_bak, dest)
                        if stage_dest.exists():
                            shutil.rmtree(stage_dest, ignore_errors=True)
                        raise
            if not self._is_installed(meta):
                raise RuntimeError(f"Model verification failed after download: {mid}")
            self._set_job(mid, "done", 1.0)
            log.info("Model downloaded cleanly: %s", mid)
        except Exception as exc:
            log.warning("Model download failed (%s): %s", mid, exc)
            self._set_job(mid, "error", 0.0, str(exc)[:240])
