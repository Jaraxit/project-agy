"""Offline wake fallback tests: recognition is mocked, no microphone or models."""
import unittest
from unittest.mock import patch

import numpy as np

from voice.engine import UnifiedVoiceEngine, VoiceConfig
from voice.stt_unified import TranscriptionResult


def result(text, engine="gigaam", nsp=0.05, alp=-0.25):
    return TranscriptionResult(text=text, language="ru", language_probability=0.95,
                               duration_s=0.8, elapsed_ms=10.0, device="cpu",
                               model=engine, engine=engine, is_final=True,
                               avg_logprob=alp, no_speech_prob=nsp)


class WakeFallbackTests(unittest.TestCase):
    def make_engine(self):
        wakes = []
        engine = UnifiedVoiceEngine(VoiceConfig(wake_engine="tinyasr", use_silero_gate=False,
                                               wake_cooldown_s=0), on_wake=wakes.append)
        return engine, wakes

    def test_tinyasr_failure_uses_gigaam_but_no_match_does_not(self):
        engine, wakes = self.make_engine()
        audio = np.zeros(12800, dtype=np.float32)
        with patch.object(type(engine.tinyasr), "is_ready", new=property(lambda _: True)), \
                patch.object(type(engine.gigaam), "is_ready", new=property(lambda _: True)), \
                patch.object(engine.tinyasr, "transcribe_array", side_effect=[RuntimeError("broken model"), result("обычная речь", "tinyasr")]), \
                patch.object(engine.gigaam, "transcribe_array", return_value=result("Невада")) as fallback:
            engine._process_final_utterance(audio, None, False)
            self.assertEqual(len(wakes), 1)
            engine._active_listen_until = 0
            engine._process_final_utterance(audio, None, False)
            self.assertEqual(len(wakes), 1)
            fallback.assert_called_once()

    def test_whisper_confirmation_rejects_unrelated_prefixes(self):
        wakes = []
        engine = UnifiedVoiceEngine(VoiceConfig(wake_engine="whisper", use_silero_gate=False,
                                               wake_cooldown_s=0), on_wake=wakes.append)
        audio = np.zeros(12800, dtype=np.float32)
        with patch.object(type(engine.whisper), "is_ready", new=property(lambda _: True)), \
                patch.object(type(engine.gigaam), "is_ready", new=property(lambda _: True)), \
                patch.object(engine.whisper, "transcribe_array", return_value=result("Невада.", "whisper")), \
                patch.object(engine.gigaam, "transcribe_array", side_effect=[
                    result("Это неважно"), result("Я в Неваде"), result("Он сказал: «Невада»"),
                    result("Нева"), result("Невада"),
                ]):
            for _ in range(3):
                engine._process_final_utterance(audio, None, False)
                self.assertFalse(wakes)
            engine._process_final_utterance(audio, None, False)
            self.assertEqual(len(wakes), 1)
            engine._active_listen_until = 0
            engine._process_final_utterance(audio, None, False)
            self.assertEqual(len(wakes), 2)

    def test_both_cpu_engines_fail_then_unbiased_whisper(self):
        engine, wakes = self.make_engine()
        audio = np.zeros(12800, dtype=np.float32)
        with patch.object(type(engine.tinyasr), "is_ready", new=property(lambda _: True)), \
                patch.object(type(engine.gigaam), "is_ready", new=property(lambda _: False)), \
                patch.object(engine.gigaam, "has_assets", return_value=True), \
                patch.object(type(engine.whisper), "is_ready", new=property(lambda _: True)), \
                patch.object(engine.tinyasr, "transcribe_array", side_effect=RuntimeError("broken")), \
                patch.object(engine.gigaam, "transcribe_array", side_effect=RuntimeError("broken")), \
                patch.object(engine.whisper, "transcribe_array", side_effect=[
                    result("Невада.", "whisper", nsp=0.9),
                    result("Невада.", "whisper"),
                ]) as fallback:
            engine._process_final_utterance(audio, None, False)
            self.assertFalse(wakes)
            engine._process_final_utterance(audio, None, False)
            self.assertEqual(len(wakes), 1)
            self.assertTrue(all(call.kwargs["unbiased"] for call in fallback.call_args_list))


if __name__ == "__main__":
    unittest.main()
