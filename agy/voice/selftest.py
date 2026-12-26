"""Comprehensive unit & integration self-test for Project AGY unified voice engine.

Run from C:\\Users\\<USER>\\Desktop\\Project AGY:
    python -m voice.selftest
    python -m voice.selftest --no-network --json
    python -m voice.selftest --skip-whisper
"""

from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np

# Allow running both as `python -m voice.selftest` and `python voice/selftest.py`
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import (
    AdaptiveSpeechDenoiser,
    EnergyVAD,
    GigaAMStt,
    MicStreamer,
    SileroSpeechGate,
    StreamingResampler,
    TranscriptionResult,
    UnifiedTTS,
    UnifiedVoiceEngine,
    VADConfig,
    VoiceConfig,
    WakeWordDetector,
    WhisperTurboStt,
    count_nevada_repetitions,
    discover_cached_models,
    discover_denoiser_asset,
    discover_gigaam_assets,
    discover_local_piper_assets,
    discover_silero_vad_asset,
    get_personal_vocab,
    list_audio_devices,
    match_nevada_interrupt,
)
from voice.personal_vocab import PersonalVocab
from voice.audio_utils import (
    DEFAULT_HOTWORDS,
    DEFAULT_INITIAL_PROMPT,
    DEFAULT_MODELS_DIR,
    add_nvidia_dll_dirs,
    clean_transcript_text,
    encode_wav_bytes,
    get_windows_default_endpoint_id,
    has_degenerate_repeat,
    highpass_80hz,
    normalize_audio,
    rate_to_speed_factor,
    repair_mixed_cyrillic_latin,
    resample_audio,
    resample_linear,
    speed_factor_to_rate,
    strip_espeak_markers,
    stub_pyav_if_missing,
    wav_bytes_to_float32,
)
from voice.tts_unified import TTSConfig

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TEST_PHRASE = "Открываю настройки и включаю тёмную тему."
SHORT_CONFIRM = "Готово."
WAKE_PHRASE = "Невада, открой YouTube."


def _test_imports_and_discovery() -> dict[str, Any]:
    add_nvidia_dll_dirs()
    stubbed = stub_pyav_if_missing()
    mods: dict[str, Any] = {}
    for name in ("numpy", "sounddevice", "ctranslate2", "faster_whisper", "sherpa_onnx", "edge_tts", "win32com"):
        try:
            m = __import__(name)
            mods[name] = {"ok": True, "version": str(getattr(m, "__version__", "?"))}
        except Exception as exc:
            mods[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    dlls: dict[str, bool] = {}
    for dll in ("mfplat.dll", "mfreadwrite.dll", "shlwapi.dll"):
        try:
            ctypes.WinDLL(dll)
            dlls[dll] = True
        except Exception:
            dlls[dll] = False

    cuda_count = 0
    try:
        import ctranslate2
        cuda_count = int(ctranslate2.get_cuda_device_count())
    except Exception:
        pass

    gigaam_assets = discover_gigaam_assets()
    piper_assets = discover_local_piper_assets()
    silero_asset = discover_silero_vad_asset()
    denoiser_asset = discover_denoiser_asset()
    whisper_cache = discover_cached_models()
    ep_in = get_windows_default_endpoint_id(capture=True)
    ep_out = get_windows_default_endpoint_id(capture=False)

    # Ensure zero hardcoded cross-project references leak into discovery
    no_agyphone_leak = True
    for assets in (gigaam_assets, piper_assets):
        if assets and "agy-phone" in str(assets.get("models_dir", "")).lower():
            no_agyphone_leak = False

    return {
        "ok": (
            all(mods[k]["ok"] for k in ("numpy", "sounddevice", "sherpa_onnx"))
            and all(dlls.values())
            and no_agyphone_leak
        ),
        "python": sys.version.split()[0],
        "pyav_stub_injected": stubbed,
        "cuda_devices": cuda_count,
        "models_dir": str(DEFAULT_MODELS_DIR),
        "gigaam_assets": bool(gigaam_assets),
        "piper_assets": bool(piper_assets),
        "silero_vad_asset": bool(silero_asset),
        "denoiser_asset": bool(denoiser_asset),
        "no_agyphone_hardcode_leak": no_agyphone_leak,
        "whisper_cache": list(whisper_cache.keys()),
        "endpoint_probe_ok": bool(ep_in and ep_out),
        "modules": mods,
        "dlls": dlls,
    }


def _test_text_dsp_and_wav() -> dict[str, Any]:
    # 1) Hallucination filter MUST preserve single-word "antigravity" / "antigravity."
    keep_ag1 = clean_transcript_text("antigravity", duration_s=1.0)
    keep_ag2 = clean_transcript_text("Antigravity.", duration_s=1.0)
    keep_ag3 = clean_transcript_text("antigravity.", duration_s=0.8)
    drop_sub = clean_transcript_text("Субтитры сделал DimaTorzok", duration_s=2.0)
    drop_ty = clean_transcript_text("Thank you.", duration_s=1.0)
    drop_prompt = clean_transcript_text(DEFAULT_INITIAL_PROMPT, duration_s=2.0)
    drop_tag = clean_transcript_text("[музыка] Привет ♪ля-ля♪", duration_s=2.0)
    drop_loop = clean_transcript_text("да да да да да да да да", duration_s=2.0)

    # 2) Mixed Cyrillic/Latin repair (incl. real nevada.log 'Невадаa.', 'окнo', 'Youтube', 'АgyDive')
    mix1 = repair_mixed_cyrillic_latin("Этим шриffтом экpaн")
    mix2 = repair_mixed_cyrillic_latin("Невадаa.")
    mix3 = repair_mixed_cyrillic_latin("oткрой хром")
    mix4 = repair_mixed_cyrillic_latin("открой Youтube")
    mix5 = repair_mixed_cyrillic_latin("окнo")
    mix6 = repair_mixed_cyrillic_latin("ключи АgyDive.")
    mix7 = repair_mixed_cyrillic_latin("Рroject АGY")
    lat_keep = repair_mixed_cyrillic_latin("Omnia videt oculus veritatis Times New Roman Chrome")

    # 3) espeak inline marker stripping
    espeak_clean = strip_espeak_markers("(en)kɹˈoʊm(ru) и (en)dˈɪskɔːɹd(ru)")

    # 4) Rate <-> speed conversion
    spd_pos = rate_to_speed_factor("+8%")
    spd_neg = rate_to_speed_factor("-10%")
    rate_rt = speed_factor_to_rate(1.08)

    # 5) DC offset + 2nd-order 80 Hz HPF + 98th-pct AGC (click-immune!) + WAV roundtrip
    sr = 16000
    t = np.arange(sr, dtype=np.float32) / sr
    rumble = 0.05 + 0.10 * np.sin(2 * np.pi * 25.0 * t)
    voice = 0.08 * np.sin(2 * np.pi * 440.0 * t)
    sig = (rumble + voice).astype(np.float32)
    hpf_out = highpass_80hz(sig - np.mean(sig), sample_rate=sr)
    # Single loud click must NOT block lifting quiet 0.02 speech!
    quiet_with_click = (0.02 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    quiet_with_click[500] = 0.72
    norm_click = normalize_audio(quiet_with_click, sample_rate=sr)
    wav = encode_wav_bytes(voice, sample_rate=sr)
    decoded = wav_bytes_to_float32(wav, target_rate=sr)
    wav_err = float(np.max(np.abs(decoded - voice)))

    # 6) Anti-aliased StreamingResampler (48k -> 16k): 12 kHz alias tone must be strongly attenuated!
    t48 = np.arange(4800, dtype=np.float32) / 48000.0
    hi_tone = np.sin(2 * np.pi * 12000.0 * t48).astype(np.float32)
    lo_tone = np.sin(2 * np.pi * 1000.0 * t48).astype(np.float32)
    rs_hi = StreamingResampler(48000, 16000)
    out_hi = np.concatenate([rs_hi.process(hi_tone[i : i + 1440]) for i in range(0, hi_tone.size, 1440)])
    rs_lo = StreamingResampler(48000, 16000)
    out_lo = np.concatenate([rs_lo.process(lo_tone[i : i + 1440]) for i in range(0, lo_tone.size, 1440)])
    hi_rms = float(np.sqrt(np.mean(out_hi[200:] ** 2)))
    lo_rms = float(np.sqrt(np.mean(out_lo[200:] ** 2)))
    antialias_db = 20.0 * float(np.log10(max(lo_rms, 1e-6) / max(hi_rms, 1e-6)))

    checks = {
        "preserves_antigravity": keep_ag1 == "antigravity" and keep_ag2 == "Antigravity." and keep_ag3 == "antigravity.",
        "drops_real_hallucinations": drop_sub == "" and drop_ty == "" and drop_prompt == "" and drop_tag == "Привет",
        "collapses_repeat_loop": has_degenerate_repeat("да да да да да да да") and drop_loop == "да",
        "repairs_mixed_script": (
            mix1 == "Этим шрифтом экран"
            and mix2 == "Невада."
            and mix3 == "открой хром"
            and mix4 == "открой Youtube"
            and mix5 == "окно"
            and mix6 == "ключи AgyDive."
            and mix7 == "Project AGY"
        ),
        "preserves_pure_latin": lat_keep == "Omnia videt oculus veritatis Times New Roman Chrome",
        "strips_espeak_markers": "(en)" not in espeak_clean and "(ru)" not in espeak_clean,
        "rate_conversion_ok": abs(spd_pos - 1.08) < 1e-6 and abs(spd_neg - 0.90) < 1e-6 and rate_rt == "+8%",
        "hpf_attenuates_dc_and_rumble": abs(float(np.mean(hpf_out))) < 0.005 and float(np.std(norm_click)) > 0.15,
        "antialias_resampler_ok": antialias_db > 25.0 and abs(out_lo.size - 1600) <= 2,
        "wav_roundtrip_ok": wav[:4] == b"RIFF" and decoded.size == voice.size and wav_err < 1e-3,
    }
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "antialias_db": round(antialias_db, 1),
        "wav_bytes": len(wav),
        "wav_max_err": round(wav_err, 6),
    }


def _test_wake_detector() -> dict[str, Any]:
    det = WakeWordDetector()

    # Real true positives (incl. nevada.log & explicit prefixes & trailing commands & Antigravity/AgyDive)
    true_cases = [
        ("Невада.", "nevada", ""),
        ("Невада", "nevada", ""),
        ("Невадо.", "nevada", ""),
        ("Невара.", "nevada", ""),
        ("Невана!", "nevada", ""),
        ("Небада!", "nevada", ""),
        ("Нивата.", "nevada", ""),
        ("Небадо.", "nevada", ""),
        ("Евада!", "nevada", ""),
        ("Невадаa.", "nevada", ""),
        ("Невада, открой YouTube", "nevada", "открой YouTube"),
        ("Эй, Невада, скрой Discord", "nevada", "скрой Discord"),
        ("Слушай Невада сколько времени?", "nevada", "сколько времени"),
        ("Окей Невада, какая погода", "nevada", "какая погода"),
        ("Открой YouTube, Невада.", "nevada", "Открой YouTube"),
        ("Сделай тише звук и закрой хром, Невада!", "nevada", "Сделай тише звук и закрой хром"),
        ("Ладно. Невада, выключи звук", "nevada", "выключи звук"),
        ("Antigravity, call me now", "antigravity", "call me now"),
        ("Эй антигравити проверь почту", "antigravity", "проверь почту"),
        ("AgyDive, нарисуй треугольник", "agydive", "нарисуй треугольник"),
        ("АgyDive, открой Chrome", "agydive", "открой Chrome"),
        ("Эйджи дайв, скрой окна", "agydive", "скрой окна"),
        ("rgdive, открой блокнот", "agydive", "открой блокнот"),
        ("Эр Джидаев, выключись", "agydive", "выключись"),
        # Regression against old `idx < 15` bug (long prefix > 15 chars before trailing wake!)
        ("Открой калькулятор и блокнот, Невада!", "nevada", "Открой калькулятор и блокнот"),
    ]

    # Real false positives from nevada.log & casual speech — MUST ALL BE REJECTED!
    false_cases = [
        "Не, 500 МБ не вадо весит.",
        "тоже смотрю сделать мод но это неважно вообще не воды тоже",
        "не вода",
        "ни вода",
        "там не вода а масло",
        "ливана",
        "помощники из ливана приехали",
        "левада красивая",
        "не надо так делать",
        "И ты, короче, говоришь: «Невада».",
        "И ты, короче, говоришь: Невада.",
        "Вчера я ездил в штате Невада отдыхать",
        "Мы читали статью про Неваду вчера",
        "а еще невада это американский штат",
        "это слово невада пишется через а",
        "неважно вообще",
        "невода забросили в море",
        "пока ничего не слышно",
        "и дай мне секунду подумать",
        "дай посмотреть что там",
        "не давай ему нажимать",
        "недавай так делать",
    ]

    # match_nevada_interrupt checks
    mi1 = match_nevada_interrupt("Невада!")
    mi2 = match_nevada_interrupt("Невада, открой YouTube")
    mi3 = match_nevada_interrupt("не вода")
    mi4 = match_nevada_interrupt("не давай")
    mi5 = match_nevada_interrupt("AgyDive, открой Paint")
    mi6 = match_nevada_interrupt("Джарвис, который час", extra_aliases=["джарвис"])
    mi_ok = (
        mi1 == (True, "")
        and mi2 == (True, "открой YouTube")
        and mi3 == (False, "")
        and mi4 == (False, "")
        and mi5 == (False, "")
        and mi6 == (True, "который час")
    )

    failures: list[str] = []
    for text, exp_actor, exp_cmd in true_cases:
        res = det.detect(text)
        if not res.matched or res.actor != exp_actor or res.command != exp_cmd:
            failures.append(
                f"TP FAIL: {text!r} -> matched={res.matched} actor={res.actor!r} cmd={res.command!r} reason={res.reason!r} (expected {exp_actor!r}, {exp_cmd!r})"
            )

    for text in false_cases:
        res = det.detect(text)
        if res.matched:
            failures.append(
                f"FP FAIL: {text!r} -> FALSELY matched actor={res.actor!r} word={res.wake_word!r} cmd={res.command!r} reason={res.reason!r}"
            )

    rep_checks = {
        "bare_1": count_nevada_repetitions("Невада") == 1,
        "fuzzy_1": count_nevada_repetitions("невадо.") == 1,
        "pair_2": count_nevada_repetitions("Невада, Невада") == 2,
        "triple_ru": count_nevada_repetitions("Невада, Невада, Невада!") == 3,
        "triple_en": count_nevada_repetitions("Nevada Nevada Nevada") == 3,
        "triple_mixed_fuzzy": count_nevada_repetitions("невадо невана невада") == 3,
        "triple_with_filler": count_nevada_repetitions("Эй, Невада, Невада, ну Невада!") == 3,
        "cmd_zero": count_nevada_repetitions("Невада, открой Paint") == 0,
        "homophone_zero": count_nevada_repetitions("не вода, не вода, не вода") == 0,
        "empty_or_filler_zero": count_nevada_repetitions("") == 0 and count_nevada_repetitions("эй ну") == 0,
        "alias_triple": count_nevada_repetitions("Нова, Нова, Нова", extra_aliases=["нова"]) == 3,
    }
    rep_ok = all(rep_checks.values())

    return {
        "ok": len(failures) == 0 and mi_ok and rep_ok,
        "true_cases": len(true_cases),
        "false_cases": len(false_cases),
        "match_nevada_interrupt_ok": mi_ok,
        "count_nevada_repetitions_ok": rep_ok,
        "rep_checks": rep_checks,
        "failures": failures,
    }


def _test_personal_vocab_and_window() -> dict[str, Any]:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        vpath = Path(td) / "vocab.json"
        v = PersonalVocab(vpath)
        assert v.list_vocab()["counts"] == {"hotwords": 0, "corrections": 0, "wake_aliases": 0}

        r_add = v.add_word("Ахигаву")
        r_dup = v.add_word("ахигаву")
        r_corr = v.learn_correction("острый снег", "острый снек")
        r_wake = v.add_wake_alias("Нова")
        # Persistence check via fresh instance
        v2 = PersonalVocab(vpath)
        applied = v2.apply_corrections("Расскажи про острый снег латяо, пожалуйста.")
        # Test max_extra & max_chars cap
        for i in range(40):
            v2.add_word(f"СуперТерминНомер{i:02d}")
        merged = v2.merged_hotwords("Project AGY, Невада", max_extra=10, max_chars=200)
        # Dynamic wake_aliases picked up cleanly
        det = WakeWordDetector(personal_vocab=v2)
        w_alias = det.detect("Нова, который час")
        # Removal checks
        v2.remove_word("Ахигаву")
        v2.remove_wake_alias("Нова")
        w_after_rm = det.detect("Нова, который час")

        # 4s active listen window API test
        eng = UnifiedVoiceEngine(
            VoiceConfig(stt_engine="gigaam", silent=True, mic_watchdog_enabled=False, personal_vocab_path=str(vpath))
        )
        eng.open_active_window(0.25)
        win_open = eng._is_active_listening()
        eng.close_active_window()
        win_closed = not eng._is_active_listening()
        eng.open_active_window(0.22)
        time.sleep(0.30)
        win_expired = not eng._is_active_listening()

        checks = {
            "add_and_dedupe": r_add["ok"] and r_add["changed"] and r_dup["ok"] and not r_dup["changed"],
            "learn_and_apply_correction": r_corr["ok"] and applied == "Расскажи про острый снек латяо, пожалуйста.",
            "merged_hotwords_capped": len(merged) <= 200 and len(merged.split(", ")) <= 12,
            "dynamic_wake_alias": r_wake["ok"] and w_alias.matched and w_alias.actor == "nevada" and w_alias.command == "который час",
            "remove_wake_alias": not w_after_rm.matched,
            "active_window_api": win_open and win_closed and win_expired,
        }
        return {"ok": all(checks.values()), "checks": checks, "merged_len": len(merged)}


def _test_vad() -> dict[str, Any]:
    sr = 16000
    cfg = VADConfig(sample_rate=sr, frame_ms=30)
    vad = EnergyVAD(cfg)
    fs = vad.frame_samples
    t = np.arange(fs, dtype=np.float32) / sr
    rng = np.random.default_rng(42)
    started = 0
    ended = 0
    ended_dur = 0.0

    for _ in range(15):
        for ev in vad.process_frame(rng.normal(0.0, 0.002, size=fs).astype(np.float32)):
            started += ev.kind == "speech_start"
            ended += ev.kind == "speech_end"

    # Single click rejected
    click = np.full(fs, 0.08, dtype=np.float32)
    click_started = any(e.kind == "speech_start" for e in vad.process_frame(click))
    vad.process_frame(np.zeros(fs, dtype=np.float32))

    # Speech + 780ms pause (must survive < 950ms end_silence_ms!) + speech + 1050ms silence
    onset_frames = None
    split_on_pause = False
    for i in range(12):
        tone = (0.12 * np.sin(2 * np.pi * 210.0 * (t + i * 0.03))).astype(np.float32)
        for ev in vad.process_frame(tone):
            if ev.kind == "speech_start":
                started += 1
                if onset_frames is None:
                    onset_frames = i + 1
            elif ev.kind == "speech_end":
                ended += 1
    for _ in range(26):
        for ev in vad.process_frame(rng.normal(0.0, 0.001, size=fs).astype(np.float32)):
            if ev.kind == "speech_end":
                split_on_pause = True
                ended += 1
    for i in range(12):
        tone = (0.12 * np.sin(2 * np.pi * 210.0 * (t + (i + 12) * 0.03))).astype(np.float32)
        for ev in vad.process_frame(tone):
            if ev.kind == "speech_end":
                ended += 1
    for _ in range(35):
        for ev in vad.process_frame(rng.normal(0.0, 0.001, size=fs).astype(np.float32)):
            if ev.kind == "speech_end":
                ended += 1
                ended_dur = ev.duration_s

    base_th = vad.current_threshold
    vad.set_threshold_multiplier(cfg.barge_in_multiplier)
    guarded_th = vad.current_threshold

    ok = (
        not click_started
        and started == 1
        and ended == 1
        and not split_on_pause
        and onset_frames == 2
        and abs(guarded_th - base_th * cfg.barge_in_multiplier) < 1e-6
    )
    return {
        "ok": ok,
        "onset_ms": (onset_frames * cfg.frame_ms) if onset_frames else -1,
        "pre_roll_ms": cfg.pre_roll_ms,
        "end_silence_ms": cfg.end_silence_ms,
        "click_rejected": not click_started,
        "pause_780ms_survived": not split_on_pause,
        "ended_duration_s": round(ended_dur, 3),
        "barge_in_ratio": round(guarded_th / base_th, 2),
    }


def _test_silero_and_denoiser(clip_samples: np.ndarray | None, clip_sr: int) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True}
    rng = np.random.default_rng(7)
    t_n = np.arange(32000, dtype=np.float32) / 16000.0
    sil = np.zeros(32000, dtype=np.float32)
    fan = (0.015 * np.sin(2 * np.pi * 60.0 * t_n) + 0.008 * rng.normal(0.0, 1.0, 32000)).astype(np.float32)
    click = np.pad(np.array([0.4, -0.35, 0.2, -0.1], dtype=np.float32), (8000, 23996))

    if discover_silero_vad_asset():
        gate = SileroSpeechGate()
        gate_ok = gate.load()
        sil_rej = not gate.contains_speech(sil)
        fan_rej = not gate.contains_speech(fan)
        click_rej = not gate.contains_speech(click)
        speech_pass = True
        if clip_samples is not None and clip_samples.size > 0:
            a16 = resample_audio(clip_samples, clip_sr, 16000)
            speech_pass = gate.contains_speech(a16)
        out["silero"] = {
            "ok": gate_ok and sil_rej and fan_rej and click_rej and speech_pass,
            "load_ms": gate.status()["load_ms"],
            "silence_rejected": sil_rej,
            "fan_rejected": fan_rej,
            "click_rejected": click_rej,
            "speech_passed": speech_pass,
        }
        out["ok"] = out["ok"] and out["silero"]["ok"]
    else:
        out["silero"] = {"skipped": True, "reason": "asset_missing"}

    if discover_denoiser_asset() and clip_samples is not None and clip_samples.size > 0:
        den = AdaptiveSpeechDenoiser()
        a16 = np.pad(resample_audio(clip_samples, clip_sr, 16000), (6400, 6400))
        _, den_clean = den.process_if_noisy(a16)
        t_s = np.arange(a16.size, dtype=np.float32) / 16000.0
        noisy = np.clip(
            a16 * 0.15 + 0.008 * np.sin(2 * np.pi * 62.0 * t_s) + rng.normal(0.0, 0.015, a16.size),
            -1.0,
            1.0,
        ).astype(np.float32)
        cleaned, den_noisy = den.process_if_noisy(noisy)
        out["denoiser"] = {
            "ok": (not den_clean) and den_noisy and cleaned.size > 0,
            "clean_skipped": not den_clean,
            "noisy_denoised": den_noisy,
            "load_ms": den.status()["load_ms"],
        }
        out["ok"] = out["ok"] and out["denoiser"]["ok"]
    else:
        out["denoiser"] = {"skipped": True, "reason": "asset_or_clip_missing"}
    return out


def _bench_tts(no_network: bool) -> tuple[dict[str, Any], np.ndarray | None, int]:
    tts = UnifiedTTS(TTSConfig(silent=True, provider="auto", voice="ru-RU-DmitryNeural", rate="+8%"))
    silent_gate_ok = tts.speak("Должно быть тихо.") is False

    # Check voice routing logic without network
    sv_resolved = tts._resolve_edge_voice("Привет, я Невада.", "ru-RU-SvetlanaNeural")
    dm_resolved = tts._resolve_edge_voice("Привет, я Антигравити.", "ru-RU-DmitryNeural")
    en_resolved = tts._resolve_edge_voice("Hello world.", "ru-RU-SvetlanaNeural")
    en_explicit = tts._resolve_edge_voice("Hello world.", "en-US-AndrewNeural")
    voice_routing_ok = (
        sv_resolved == "ru-RU-SvetlanaNeural"
        and dm_resolved == "ru-RU-DmitryNeural"
        and en_resolved == "en-US-AndrewNeural"
        and en_explicit == "en-US-AndrewNeural"
    )

    out: dict[str, Any] = {
        "silent_gate_ok": silent_gate_ok,
        "voice_routing_ok": voice_routing_ok,
        "providers": {},
    }
    clip_samples: np.ndarray | None = None
    clip_sr = 22050

    # 1) Local Piper (honoring rate -> speed!)
    if discover_local_piper_assets():
        try:
            t0 = time.perf_counter()
            ok_load = tts._ensure_piper_loaded()
            load_ms = (time.perf_counter() - t0) * 1000.0
            if not ok_load:
                raise RuntimeError(tts._piper_error)
            s_slow = tts.synthesize(TEST_PHRASE, rate="-15%", provider="local_piper")
            s_fast = tts.synthesize(TEST_PHRASE, rate="+25%", provider="local_piper")
            s_short = tts.synthesize(SHORT_CONFIRM, rate="+8%", provider="local_piper")
            wav_bytes, used = tts.synthesize_wav_bytes(TEST_PHRASE, rate="+8%", provider="local_piper")
            rate_affected_len = s_fast.samples.size < s_slow.samples.size
            out["providers"]["local_piper"] = {
                "ok": s_short.samples.size > 0 and len(wav_bytes) > 44 and used == "local_piper" and rate_affected_len,
                "load_ms": round(load_ms, 1),
                "phrase_ms": round(s_fast.elapsed_ms, 1),
                "short_ms": round(s_short.elapsed_ms, 1),
                "slow_samples": int(s_slow.samples.size),
                "fast_samples": int(s_fast.samples.size),
                "rate_affected_duration": rate_affected_len,
                "wav_bytes": len(wav_bytes),
                "sample_rate": s_fast.sample_rate,
            }
            clip_samples, clip_sr = s_fast.samples, s_fast.sample_rate
        except Exception as exc:
            out["providers"]["local_piper"] = {"ok": False, "error": str(exc)}
    else:
        out["providers"]["local_piper"] = {"skipped": True, "reason": "assets_missing"}

    # 2) Windows SAPI5
    try:
        sp = tts.synthesize(TEST_PHRASE, voice="ru-RU-SvetlanaNeural", rate="+10%", provider="sapi")
        sp_wav, sp_used = tts.synthesize_wav_bytes(SHORT_CONFIRM, provider="sapi")
        out["providers"]["sapi"] = {
            "ok": sp.samples.size > 0 and sp_used == "sapi" and len(sp_wav) > 44,
            "phrase_ms": round(sp.elapsed_ms, 1),
            "voice_used": sp.voice,
            "sample_rate": sp.sample_rate,
        }
        if clip_samples is None and sp.samples.size > 0:
            clip_samples, clip_sr = sp.samples, sp.sample_rate
    except Exception as exc:
        out["providers"]["sapi"] = {"ok": False, "error": str(exc)}

    # 3) Edge TTS + Media Foundation decode
    if no_network:
        out["providers"]["edge"] = {"skipped": True}
    else:
        try:
            e_sv = tts.synthesize(SHORT_CONFIRM, voice="ru-RU-SvetlanaNeural", rate="+8%", provider="edge")
            out["providers"]["edge"] = {
                "ok": e_sv.samples.size > 0 and e_sv.provider in ("edge", "sapi", "local_piper") and (
                    e_sv.voice == "ru-RU-SvetlanaNeural" if e_sv.provider == "edge" else True
                ),
                "provider_used": e_sv.provider,
                "total_ms": round(e_sv.elapsed_ms, 1),
                "mf_decode_ms": round(e_sv.decode_ms, 1),
                "voice_used": e_sv.voice,
                "rate_used": e_sv.rate,
                "sample_rate": e_sv.sample_rate,
            }
        except Exception as exc:
            out["providers"]["edge"] = {"ok": False, "error": str(exc)}

    # 4) Edge circuit breaker + wall-clock budget + cancel-doesn't-trip-CB (NO 22s hang!)
    cb_tts = UnifiedTTS(TTSConfig(
        silent=True, provider="edge", voice="ru-RU-SvetlanaNeural", rate="+8%",
        edge_timeout_s=0.8, edge_retries=2, edge_total_budget_s=1.2,
        edge_fail_threshold=2, edge_cooldown_s=30.0,
    ))
    call_count = {"edge": 0}
    def _fail_edge(*args: Any, **kwargs: Any) -> Any:
        call_count["edge"] += 1
        raise RuntimeError("simulated ConnectionClosedBeforeAudio 1006")
    cb_tts._synthesize_edge = _fail_edge  # type: ignore[method-assign]
    # Pre-cancelled call must NOT invoke Edge or trip circuit breaker!
    stale_gen = cb_tts._current_gen()
    cb_tts.stop()
    cb_tts.synthesize("Отменённая фраза.", provider="edge", cancel_gen=stale_gen)
    cancel_clean = call_count["edge"] == 0 and cb_tts.status()["edge_fail_streak"] == 0

    t_fb1 = time.perf_counter()
    fb1 = cb_tts.synthesize("Проверка отката один.", provider="edge")
    fb1_ms = (time.perf_counter() - t_fb1) * 1000.0
    fb2 = cb_tts.synthesize("Проверка отката два.", provider="edge")
    # 3rd call must skip Edge immediately (circuit open!)
    t_fb3 = time.perf_counter()
    fb3 = cb_tts.synthesize("Проверка быстрого отката.", provider="edge")
    fb3_ms = (time.perf_counter() - t_fb3) * 1000.0
    cb_ok = (
        cancel_clean
        and fb1.provider == "sapi" and fb2.provider == "sapi" and fb3.provider == "sapi"
        and call_count["edge"] == 2  # skipped on 3rd call!
        and cb_tts.status()["edge_circuit_open"] is True
        and fb1_ms < 2500.0 and fb3_ms < 1000.0
    )
    out["edge_circuit_breaker"] = {
        "ok": cb_ok,
        "cancel_clean": cancel_clean,
        "edge_calls": call_count["edge"],
        "fb1_ms": round(fb1_ms, 1),
        "fb3_fast_ms": round(fb3_ms, 1),
        "fallback_provider": fb3.provider,
    }
    cb_tts.close()

    out["stop_ms"] = round(tts.stop(), 3)
    out["ok"] = (
        silent_gate_ok
        and voice_routing_ok
        and cb_ok
        and out["stop_ms"] < 5.0
        and all(v.get("ok", v.get("skipped", False)) for v in out["providers"].values())
    )
    return out, clip_samples, clip_sr


def _bench_gigaam(clip_samples: np.ndarray | None, clip_sr: int) -> dict[str, Any]:
    if not discover_gigaam_assets():
        return {"skipped": True, "reason": "gigaam_assets_missing"}
    g = GigaAMStt()
    if not g.load():
        return {"ok": False, "error": g.last_error}
    st = g.status()
    out: dict[str, Any] = {"ok": True, "load_ms": st["load_ms"], "device": st["device"]}
    if clip_samples is not None and clip_samples.size > 0:
        a16 = resample_linear(clip_samples, clip_sr, 16000)
        res = g.transcribe_array(a16)
        wav = encode_wav_bytes(a16, 16000)
        res_w = g.transcribe_wav(wav)
        out["transcribe_ms"] = res.elapsed_ms
        out["text"] = res.text
        out["wav_ms"] = res_w.elapsed_ms
        out["ok"] = bool(res.text)
    return out


def _bench_whisper(clip_samples: np.ndarray | None, clip_sr: int) -> dict[str, Any]:
    w = WhisperTurboStt(model="large-v3", device="auto", language="ru")
    if not w.load(warmup=True):
        return {"ok": False, "error": w.last_error, "status": w.status()}
    st = w.status()
    out: dict[str, Any] = {
        "ok": True,
        "model": st["model"],
        "device": st["device"],
        "beam_size_final": st["beam_size_final"],
        "load_ms": st["load_ms"],
        "warmup_ms": st["warmup_ms"],
    }
    sil = w.transcribe_array(np.zeros(16000, dtype=np.float32))
    rng = np.random.default_rng(9)
    t_n = np.arange(32000, dtype=np.float32) / 16000.0
    fan = (0.015 * np.sin(2 * np.pi * 60.0 * t_n) + 0.008 * rng.normal(0.0, 1.0, 32000)).astype(np.float32)
    fan_res = w.transcribe_array(fan, language="ru", is_final=True)
    out["silence_text"] = sil.text
    out["fan_hallucination_text"] = fan_res.text
    if clip_samples is not None and clip_samples.size > 0:
        a16 = resample_audio(clip_samples, clip_sr, 16000)
        partial = w.transcribe_array(a16[: min(a16.size, 19200)], is_final=False)
        final = w.transcribe_array(a16, language="ru", is_final=True)
        auto_res = w.transcribe_array(a16, language="auto", is_final=True)
        out["partial_ms"] = partial.elapsed_ms
        out["partial_text"] = partial.text
        out["final_ms"] = final.elapsed_ms
        out["final_text"] = final.text
        out["final_avg_logprob"] = final.avg_logprob
        out["auto_ms"] = auto_res.elapsed_ms
        out["auto_lang"] = auto_res.language
        out["ok"] = (
            bool(final.text)
            and sil.text == ""
            and fan_res.text == ""
            and not has_degenerate_repeat(partial.text)
        )
    w.unload()
    return out


def _test_engine_api(clip_samples: np.ndarray | None, clip_sr: int) -> dict[str, Any]:
    bus_events: list[tuple[str, dict[str, Any]]] = []

    class _FakeBus:
        def emit(self, topic: str, payload: dict[str, Any]) -> None:
            bus_events.append((topic, payload))

    eng = UnifiedVoiceEngine(
        VoiceConfig(stt_engine="smart", tts_provider="edge", silent=True, wake_enabled=True, mic_watchdog_enabled=False),
        event_bus=_FakeBus(),
    )
    smart_eff = eng._effective_command_engine()
    pref_ok = (
        eng.tts.provider == "edge"
        and eng.tts.voice == "ru-RU-SvetlanaNeural"
        and eng.tts.rate == "+8%"
        and eng.tts.config.edge_retries >= 2
        and eng.tts.config.edge_total_budget_s <= 6.0
        and eng.is_speaking is False
        and eng.is_tts_busy is False
    )
    # Verify TTS self-echo filter rejects live-log regression 'rg dive готов. Какую задачу выполнить'
    eng.tts._record_spoken_text("Я же нейросеть, острое мне не попробовать!")
    echo_self_ok = (
        eng._is_tts_echo("rg dive готов. Какую задачу выполнить") is True
        and eng._is_tts_echo("Я же нейросеть, острое мне не попробовать") is True
        and eng._is_tts_echo("AgyDive, открой Paint") is False
        and eng._is_tts_echo("Невада, который час") is False
    )

    # Test control setters & callback registration
    seen: dict[str, list[Any]] = {"wake": [], "start": [], "partial": [], "final": [], "level": [], "interrupt": []}
    eng.on_wake(lambda r: seen["wake"].append(r))
    eng.on_speech_start(lambda: seen["start"].append(1))
    eng.on_partial(lambda t: seen["partial"].append(t))
    eng.on_final(lambda t: seen["final"].append(t))
    eng.on_level(lambda lv: seen["level"].append(lv))
    eng.on_interrupt(lambda ms: seen["interrupt"].append(ms))

    eng.set_voice("ru-RU-SvetlanaNeural")
    eng.set_rate("+8%")
    eng.set_tts_provider("local_piper")
    eng.set_stt_engine("gigaam")
    eng.pause_wake(True)
    eng.pause_wake(False)
    eng.set_gaming_mode(True)
    gaming_eff = eng._effective_command_engine()
    eng.set_gaming_mode(False)

    silent_blocked = eng.speak("Тихо", force=False) is False

    # Simulate suppress_echo raising threshold WITHOUT discarding audio
    eng.suppress_echo(0.5)
    echo_guard_ok = eng.vad._threshold_mult >= 2.0
    eng._echo_suppress_until = 0.0
    eng._apply_echo_threshold()

    # Simulate barge-in interrupt & post-TTS echo guard tail
    eng.tts._set_speaking(True)
    eng._handle_speech_start()
    interrupted_ok = not eng.tts.is_speaking and len(seen["interrupt"]) == 1
    post_tts_guard_ok = eng._echo_suppress_until > time.monotonic()
    eng._echo_suppress_until = 0.0
    eng._apply_echo_threshold()

    # End-to-end streaming wake test using GigaAM CPU + Silero gate (0 MB VRAM!)
    wake_e2e_ok = True
    wake_text_seen = ""
    if discover_gigaam_assets() and discover_local_piper_assets():
        wake_synth = eng.tts.synthesize(WAKE_PHRASE, rate="+5%", provider="local_piper")
        a16 = resample_audio(wake_synth.samples, wake_synth.sample_rate, 16000)
        # Test direct transcribe_wav_bytes API contract
        wav_bytes = encode_wav_bytes(a16, 16000)
        tr_dict = eng.transcribe_wav_bytes(wav_bytes, engine="gigaam", language="ru")
        wake_text_seen = tr_dict["text"]

        # Test streaming wake -> final extraction (1.1s tail > 950ms end_silence_ms)
        eng.start(warmup=False, open_mic=False)
        lead = np.zeros(int(16000 * 0.20), dtype=np.float32)
        tail = np.zeros(int(16000 * 1.15), dtype=np.float32)
        stream = np.concatenate([lead, a16, tail])
        for pos in range(0, stream.size, 480):
            eng.feed_audio(stream[pos : pos + 480])
        eng.flush_pending(timeout_s=10.0)
        eng.stop()
        wake_e2e_ok = (
            tr_dict["ok"] is True
            and tr_dict["engine"] == "gigaam"
            and len(seen["wake"]) >= 1
            and seen["wake"][0].actor == "nevada"
            and len(seen["final"]) >= 1
            and len(seen["level"]) > 0
        )

    h = eng.health()
    return {
        "ok": (
            smart_eff == "whisper_large_v3"
            and pref_ok
            and echo_self_ok
            and gaming_eff == "gigaam"
            and silent_blocked
            and echo_guard_ok
            and post_tts_guard_ok
            and interrupted_ok
            and wake_e2e_ok
            and h["ok"] is True
            and any(t == "voice.interrupt" for t, _ in bus_events)
        ),
        "smart_routes_large_v3": smart_eff == "whisper_large_v3",
        "tts_user_pref_ok": pref_ok,
        "tts_self_echo_filter_ok": echo_self_ok,
        "gaming_mode_routes_gigaam": gaming_eff == "gigaam",
        "silent_gate_ok": silent_blocked,
        "echo_guard_ok": echo_guard_ok,
        "post_tts_guard_ok": post_tts_guard_ok,
        "barge_in_interrupt_ok": interrupted_ok,
        "wake_e2e_ok": wake_e2e_ok,
        "wake_heard": wake_text_seen,
        "wake_events": [w.command for w in seen["wake"]],
        "final_events": seen["final"],
        "bus_topics": sorted({t for t, _ in bus_events}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Project AGY unified voice engine self-test")
    parser.add_argument("--no-network", action="store_true", help="Skip online edge_tts check")
    parser.add_argument("--skip-whisper", action="store_true", help="Skip Whisper CUDA benchmark")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args(argv)

    report: dict[str, Any] = {}
    report["imports"] = _test_imports_and_discovery()
    report["dsp_text_wav"] = _test_text_dsp_and_wav()
    report["wake"] = _test_wake_detector()
    report["personal_vocab_window"] = _test_personal_vocab_and_window()
    report["vad"] = _test_vad()
    try:
        devs = list_audio_devices()
        report["devices"] = {
            "ok": len(devs["inputs"]) > 0 and len(devs["outputs"]) > 0,
            "inputs": len(devs["inputs"]),
            "outputs": len(devs["outputs"]),
            "default_input": devs["default_input"],
            "default_output": devs["default_output"],
        }
    except Exception as exc:
        report["devices"] = {"ok": False, "error": str(exc)}

    tts_res, clip, clip_sr = _bench_tts(no_network=args.no_network)
    report["tts"] = tts_res
    report["silero_denoiser"] = _test_silero_and_denoiser(clip, clip_sr)
    report["gigaam"] = _bench_gigaam(clip, clip_sr)
    if args.skip_whisper:
        report["whisper"] = {"skipped": True}
    else:
        report["whisper"] = _bench_whisper(clip, clip_sr)
    report["engine"] = _test_engine_api(clip, clip_sr)

    overall_ok = all(
        section.get("ok", section.get("skipped", False))
        for section in report.values()
        if isinstance(section, dict)
    )
    report["ok"] = overall_ok

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"=== Project AGY Unified Voice Self-Test ({'PASS' if overall_ok else 'FAIL'}) ===")
        for key in ("imports", "dsp_text_wav", "wake", "personal_vocab_window", "vad", "devices", "tts", "silero_denoiser", "gigaam", "whisper", "engine"):
            print(f"[{key}] {json.dumps(report[key], ensure_ascii=False)}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
