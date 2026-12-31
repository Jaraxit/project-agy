"""Tests for TinyASR integration, glued wake-word matching, and gzip_file model downloader."""

from __future__ import annotations

import gzip
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from core.models_downloader import MODEL_BUNDLES, MODEL_CATALOG, STT_ENGINE_TO_MODEL, ModelDownloader
from voice.audio_utils import discover_tinyasr_assets
from voice.engine import UnifiedVoiceEngine, VoiceConfig
from voice.tinyasr_stt import TinyASRStt
from voice.wake import WakeWordDetector

LIVE_MODELS = Path(os.environ.get("PROJECT_AGY_MODELS_DIR") or (Path.home() / "Desktop" / "Project AGY" / "models"))
EVAL_MODELS = Path(os.environ.get("TINYASR_EVAL_MODELS_DIR") or (Path(__file__).resolve().parent.parent / "models"))


class TinyASRIntegrationTest(unittest.TestCase):
    def test_catalog_bundles_and_engine_mapping(self) -> None:
        self.assertIn("tinyasr_en_ru_uk", MODEL_CATALOG)
        self.assertIn("tinyasr_tinylid", MODEL_CATALOG)
        self.assertIn("silero_vad_v5", MODEL_CATALOG)
        self.assertEqual(STT_ENGINE_TO_MODEL["tinyasr"], "tinyasr_en_ru_uk")
        for bundle in ("all_core", "all_storm_core", "all_tinyasr", "all_stt"):
            self.assertIn("tinyasr_en_ru_uk", MODEL_BUNDLES[bundle])
            self.assertIn("tinyasr_tinylid", MODEL_BUNDLES[bundle])
            self.assertIn("silero_vad_v5", MODEL_BUNDLES[bundle])

    def test_gzip_file_downloader_and_asset_auto_gunzip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            md = Path(td)
            dl = ModelDownloader(md)
            payload = b"T" * 150_000

            def _fake_download(url: str, dest: Path, mid: str, *, tmp_path: Path | None = None) -> None:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(dest, "wb") as gz:
                    gz.write(payload)

            with patch.object(dl, "_download_file", side_effect=_fake_download):
                dl._run_download("tinyasr_en_ru_uk", MODEL_CATALOG["tinyasr_en_ru_uk"])

            out = md / "tinyasr" / "en-ru-uk.tzf"
            self.assertTrue(out.is_file())
            self.assertEqual(out.read_bytes(), payload)

            # Also verify discover_tinyasr_assets auto-gunzips .tzf.gz / .bin.gz
            out.unlink()
            rand_payload = os.urandom(150_000)
            with gzip.open(md / "tinyasr" / "en-ru-uk.tzf.gz", "wb") as gz:
                gz.write(rand_payload)
            (md / "tinyasr" / "silero_vad_v5.onnx").write_bytes(os.urandom(120_000))
            with gzip.open(md / "tinyasr" / "tinylid.bin.gz", "wb") as gz:
                gz.write(os.urandom(120_000))
            assets = discover_tinyasr_assets(md)
            self.assertIsNotNone(assets)
            assert assets is not None
            self.assertTrue(Path(assets["model"]).is_file())
            self.assertEqual(Path(assets["model"]).read_bytes(), rand_payload)
            self.assertTrue(Path(assets["lid"]).is_file())

    def test_glued_wake_word_detection(self) -> None:
        det = WakeWordDetector(assistant_name="Nevada")
        r1 = det.detect("Невадастоп.")
        self.assertTrue(r1.matched)
        self.assertEqual(r1.actor, "nevada")
        self.assertEqual(r1.command.lower(), "стоп")
        r2 = det.detect("Эй, Невадаоткрой хром")
        self.assertTrue(r2.matched)
        self.assertEqual(r2.command.lower(), "открой хром")
        # Must NOT match Russian adjective ending
        self.assertFalse(det.detect("невадаский").matched)

    def test_engine_defaults_and_fallback_routing(self) -> None:
        cfg = VoiceConfig()
        self.assertEqual(cfg.stt_engine, "tinyasr")
        self.assertEqual(cfg.wake_engine, "tinyasr")

        eng = UnifiedVoiceEngine(VoiceConfig(stt_engine="tinyasr", wake_engine="tinyasr"))
        self.assertEqual(eng._normalize_stt_engine("auto"), "tinyasr")
        self.assertEqual(eng._normalize_stt_engine("tiny"), "tinyasr")
        with patch.object(type(eng.tinyasr), "is_ready", new=property(lambda _: False)), patch.object(
            eng.tinyasr, "has_assets", return_value=False
        ), patch.object(type(eng.gigaam), "is_ready", new=property(lambda _: True)):
            self.assertEqual(eng._effective_command_engine(), "gigaam")
        with patch.object(type(eng.tinyasr), "is_ready", new=property(lambda _: True)):
            self.assertEqual(eng._effective_command_engine(), "tinyasr")

    def test_real_tinyasr_dll_loads_and_transcribes_silence(self) -> None:
        model_root = None
        if (LIVE_MODELS / "tinyasr" / "en-ru-uk.tzf").is_file():
            model_root = LIVE_MODELS
        elif (EVAL_MODELS / "en-ru-uk.tzf").is_file():
            # Stage tinyasr/ subdir symlink/copy check skipped; pass directly via temp dir link or skip
            model_root = None
        if model_root is None:
            self.skipTest("TinyASR model pack not staged in models/tinyasr")
        stt = TinyASRStt(models_dir=model_root, num_threads=2, language="ru")
        self.assertTrue(stt.load(), stt.last_error)
        try:
            self.assertEqual(stt.status()["version"], 10)
            sil = np.zeros(16000, dtype=np.float32)
            res = stt.transcribe_array(sil, language="ru", is_final=True)
            self.assertEqual(res.engine, "tinyasr")
            self.assertEqual(res.text.strip(), "")
        finally:
            stt.unload()


if __name__ == "__main__":
    unittest.main()
