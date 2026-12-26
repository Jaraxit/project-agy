"""On-demand speech model & voice pack downloader for Project AGY / AGYstorm.

Downloads official open speech packages into ``models/`` (and warms Silero Hub cache)
only when requested or missing, keeping release zip archives tiny (~15 MB instead of ~250 MB).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import threading
import time
from typing import Any
import urllib.request

log = logging.getLogger("project_agy.models_downloader")

# Official k2-fsa/sherpa-onnx & HuggingFace releases (verified formats)
MODEL_CATALOG: dict[str, dict[str, Any]] = {
    "silero_vad": {
        "id": "silero_vad",
        "label": "Silero VAD (0.6 MB)",
        "group": "core",
        "kind": "file",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
        "dest_rel": "vad/silero_vad.onnx",
        "size_mb": 0.6,
    },
    "gigaam": {
        "id": "gigaam",
        "label": "GigaAM v3 int8 RU (~230 MB)",
        "group": "core",
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-ctc-giga-am-v3-russian-2025-12-16.tar.bz2",
        "dest_rel": "gigaam",
        "check_rel": "gigaam/model.int8.onnx",
        "size_mb": 230.0,
    },
    "ru_RU-irina-medium": {
        "id": "ru_RU-irina-medium",
        "label": "Piper Irina RU (female, ~63 MB)",
        "group": "voice",
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-irina-medium.tar.bz2",
        "dest_rel": "vits-piper-ru_RU-irina-medium",
        "check_rel": "vits-piper-ru_RU-irina-medium/ru_RU-irina-medium.onnx",
        "size_mb": 63.0,
    },
    "ru_RU-dmitri-medium": {
        "id": "ru_RU-dmitri-medium",
        "label": "Piper Dmitri RU (male, ~63 MB)",
        "group": "voice",
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-ru_RU-dmitri-medium.tar.bz2",
        "dest_rel": "vits-piper-ru_RU-dmitri-medium",
        "check_rel": "vits-piper-ru_RU-dmitri-medium/ru_RU-dmitri-medium.onnx",
        "size_mb": 63.0,
    },
    "en_US-amy-medium": {
        "id": "en_US-amy-medium",
        "label": "Piper Amy EN (female, ~63 MB)",
        "group": "voice",
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-en_US-amy-medium.tar.bz2",
        "dest_rel": "vits-piper-en_US-amy-medium",
        "check_rel": "vits-piper-en_US-amy-medium/en_US-amy-medium.onnx",
        "size_mb": 63.0,
    },
    "en_US-ryan-medium": {
        "id": "en_US-ryan-medium",
        "label": "Piper Ryan EN (male, ~63 MB)",
        "group": "voice",
        "kind": "tar_bz2",
        "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-en_US-ryan-medium.tar.bz2",
        "dest_rel": "vits-piper-en_US-ryan-medium",
        "check_rel": "vits-piper-en_US-ryan-medium/en_US-ryan-medium.onnx",
        "size_mb": 63.0,
    },
    "silero_v5_ru": {
        "id": "silero_v5_ru",
        "label": "Silero TTS v5 RU (baya/kseniya/xenia/aidar/eugene, ~139 MB)",
        "group": "voice",
        "kind": "silero_hub",
        "url": "https://github.com/snakers4/silero-models",
        "size_mb": 139.0,
    },
}


class ModelDownloader:
    """Thread-safe background model fetcher with live progress status."""

    def __init__(self, models_dir: str | Path) -> None:
        self.models_dir = Path(models_dir)
        self._lock = threading.RLock()
        self._active: dict[str, dict[str, Any]] = {}

    def _is_installed(self, item: dict[str, Any]) -> bool:
        kind = item["kind"]
        if kind == "silero_hub":
            hub_dir = Path.home() / ".cache" / "torch" / "hub" / "snakers4_silero-models_master"
            return hub_dir.exists() or any(
                (Path.home() / ".cache" / "torch" / "hub").rglob("v5_ru.pt")
            ) if (Path.home() / ".cache" / "torch" / "hub").exists() else False
        check = item.get("check_rel") or item.get("dest_rel")
        if not check:
            return False
        target = self.models_dir / check
        return target.is_file() and target.stat().st_size > 100_000

    def status(self) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        with self._lock:
            for mid, meta in MODEL_CATALOG.items():
                job = dict(self._active.get(mid) or {})
                items.append(
                    {
                        "id": mid,
                        "label": meta["label"],
                        "group": meta["group"],
                        "sizeMb": meta["size_mb"],
                        "installed": self._is_installed(meta),
                        "state": job.get("state", "idle"),
                        "progress": job.get("progress", 0.0),
                        "error": job.get("error", ""),
                    }
                )
        return {"modelsDir": str(self.models_dir), "items": items}

    def start_download(self, model_id: str) -> dict[str, Any]:
        mid = str(model_id or "").strip()
        if mid == "all_core":
            ids = ["silero_vad", "gigaam", "ru_RU-irina-medium"]
        elif mid == "all_en":
            ids = ["en_US-amy-medium", "en_US-ryan-medium"]
        elif mid in MODEL_CATALOG:
            ids = [mid]
        else:
            return {"ok": False, "error": f"Unknown model id: {mid}"}

        started: list[str] = []
        for target_id in ids:
            meta = MODEL_CATALOG[target_id]
            with self._lock:
                if self._is_installed(meta):
                    continue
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

    def _download_file(self, url: str, dest: Path, mid: str) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "ProjectAGY/2.2"})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                read = 0
                last_report = 0.0
                with open(tmp, "wb") as out:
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
            os.replace(tmp, dest)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def _run_download(self, mid: str, meta: dict[str, Any]) -> None:
        try:
            self.models_dir.mkdir(parents=True, exist_ok=True)
            kind = meta["kind"]
            if kind == "silero_hub":
                import torch
                torch.hub.load(
                    repo_or_dir="snakers4/silero-models",
                    model="silero_tts",
                    language="ru",
                    speaker="v5_ru",
                    trust_repo=True,
                )
            elif kind == "file":
                dest = self.models_dir / meta["dest_rel"]
                self._download_file(meta["url"], dest, mid)
            elif kind == "tar_bz2":
                with tempfile.TemporaryDirectory(prefix="agy_mdl_") as td:
                    arc = Path(td) / "model.tar.bz2"
                    self._download_file(meta["url"], arc, mid)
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
                    # Rename GigaAM model if upstream uses model.int8.onnx under any subfolder
                    if mid == "gigaam" and not (dest / "model.int8.onnx").exists():
                        target_onnx = (dest / "model.int8.onnx").resolve()
                        for cand in dest.rglob("*.int8.onnx"):
                            if cand.resolve() != target_onnx:
                                shutil.copy2(cand, target_onnx)
                            break
                        target_tok = (dest / "tokens.txt").resolve()
                        for cand in dest.rglob("tokens.txt"):
                            if cand.resolve() != target_tok:
                                shutil.copy2(cand, target_tok)
                            break
            self._set_job(mid, "done", 1.0)
            log.info("Model downloaded cleanly: %s", mid)
        except Exception as exc:
            log.warning("Model download failed (%s): %s", mid, exc)
            self._set_job(mid, "error", 0.0, str(exc)[:240])
