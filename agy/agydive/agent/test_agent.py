"""Unit and mock-backend E2E tests for AgyDive `agent/`."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agydive.agent.acp_client import AgyAcpClient, BackendTurnResult, _extract_chunk_text, sanitize_log_text
from agydive.agent.config import AppConfig, load_config
from agydive.agent.dsl import (
    StreamingDSLParser,
    parse_dsl_line,
    resolve_action_coords,
    validate_screen_coords,
)
from agydive.agent.events import (
    DslAction,
    EventBus,
    HudSubmitEvent,
    event_to_dict,
)
from agydive.agent.fast_path import is_stop_command, try_fast_path
from agydive.agent.gemini_direct import GeminiDirectClient
from agydive.agent.orchestrator import AgyDiveApp, _InputBridge, _split_launch_command
from agydive.agent.safety import SafetyGate


@dataclass
class FakeFrame:
    jpeg_bytes: bytes = b"\xff\xd8\xff\xd9"
    orig_left: int = 0
    orig_top: int = 0
    orig_width: int = 2560
    orig_height: int = 1440
    width: int = 960
    height: int = 540
    scale_x: float = 2560 / 960
    scale_y: float = 1440 / 540
    cursor_norm_x: int = 500
    cursor_norm_y: int = 500
    foreground_title: str = "Chrome"
    foreground_hwnd: int = 7
    changed: bool = True
    diff_score: float = 12.5
    total_ms: float = 11.4

    @property
    def size_bytes(self) -> int:
        return len(self.jpeg_bytes)

    def norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        return (
            int(round(self.orig_left + (nx / 1000.0) * self.orig_width)),
            int(round(self.orig_top + (ny / 1000.0) * self.orig_height)),
        )

    def image_to_screen(self, ix: float, iy: float) -> tuple[int, int]:
        return (
            int(round(self.orig_left + ix * self.scale_x)),
            int(round(self.orig_top + iy * self.scale_y)),
        )


class FakeCapture:
    def __init__(self) -> None:
        self.full_calls: list[tuple[int, int]] = []
        self.region_calls: list[tuple[int, int, int, int]] = []

    def capture_full(self, *, max_edge: int = 960, jpeg_quality: int = 58, **kwargs) -> FakeFrame:
        self.full_calls.append((max_edge, jpeg_quality))
        return FakeFrame(width=max_edge, height=int(round(max_edge * 9 / 16)))

    def capture_region(self, left: int, top: int, width: int, height: int, **kwargs) -> FakeFrame:
        self.region_calls.append((left, top, width, height))
        return FakeFrame(
            orig_left=max(0, left),
            orig_top=max(0, top),
            orig_width=width,
            orig_height=height,
            width=width,
            height=height,
            scale_x=1.0,
            scale_y=1.0,
        )

    def close(self) -> None:
        pass


class FakeGuard:
    def __init__(self) -> None:
        self.armed = False
        self.started = False

    def start(self) -> bool:
        self.started = True
        return True

    def stop(self) -> None:
        self.started = False

    def arm(self) -> None:
        self.armed = True

    def disarm(self) -> None:
        self.armed = False


class FakeAudio:
    def __init__(self) -> None:
        self.volume = 50
        self.muted = False

    def status(self):
        return type("AudioSt", (), {"volume": self.volume, "muted": self.muted})()

    def set_volume(self, p: int) -> None:
        self.volume = max(0, min(100, p))

    def adjust_volume(self, d: int) -> None:
        self.set_volume(self.volume + d)

    def set_mute(self, m: bool) -> None:
        self.muted = bool(m)


class FakeEngine:
    def __init__(self) -> None:
        self.capture = FakeCapture()
        self.guard = FakeGuard()
        self.audio = FakeAudio()

    def close(self) -> None:
        self.guard.stop()
        self.capture.close()


class FakeOverlay:
    def __init__(self) -> None:
        self.started = False
        self.states: list[tuple[str, str | None]] = []
        self.modes: list[str] = []
        self.streamed: list[tuple[str, bool, int | None]] = []
        self.bubbles: list[tuple[str, str | None]] = []
        self.rings: list[tuple[float, float, str | None]] = []
        self.highlights: list[tuple[tuple[int, int, int, int], str | None]] = []
        self.clicks: list[tuple[float, float, str, str | None]] = []
        self.toasts: list[str] = []
        self.moves: list[tuple[float, float]] = []
        self.model_infos: list[tuple[str | None, int | None]] = []
        self.mic_levels: list[float] = []
        self.statuses: list[tuple[str | None, str | None]] = []
        self.dragging = False
        self.hud_passthrough: list[bool] = []
        self.hud_dodged_points: list[tuple[float, float]] = []
        self.hud_focus_restores: int = 0

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def set_mode(self, mode: str) -> None:
        self.modes.append(str(mode))

    def set_state(self, state: str, status_text: str | None = None) -> None:
        self.states.append((str(state), status_text))

    def set_mic_active(self, active: bool) -> None:
        pass

    def set_mic_level(self, level: float) -> None:
        self.mic_levels.append(level)

    def clear_annotations(self) -> None:
        pass

    def show_bubble(self, text: str, *, status: str | None = None, **kwargs) -> None:
        self.bubbles.append((text, status))

    def stream_text(self, text: str, *, replace: bool = False, done: bool = False, status: str | None = None, latency_ms: int | None = None, **kwargs) -> None:
        self.streamed.append((text, done, latency_ms))

    def set_status(self, status: str | None = None, *, action: str | None = None, latency_ms: int | None = None) -> None:
        self.statuses.append((status, action))

    def move_cursor(self, x: float, y: float, instant: bool = False, trail: bool = True) -> None:
        self.moves.append((x, y))

    def show_ring(self, x: float, y: float, radius: float = 34.0, *, label: str | None = None, **kwargs) -> str:
        self.rings.append((x, y, label))
        return "ring-1"

    def show_highlight(self, rect: tuple[int, int, int, int], *, label: str | None = None, **kwargs) -> str:
        self.highlights.append((rect, label))
        return "box-1"

    def trigger_click(self, x: float, y: float, button: str = "left", label: str | None = None) -> None:
        self.clicks.append((x, y, button, label))

    def set_dragging(self, dragging: bool) -> None:
        self.dragging = dragging

    def show_override_toast(self, text: str, ttl_s: float = 3.0) -> None:
        self.toasts.append(text)

    def set_model_info(self, model: str | None = None, latency_ms: int | None = None) -> None:
        self.model_infos.append((model, latency_ms))

    def set_hud_passthrough_dim(self, active: bool, *, dim_alpha: float = 0.25) -> bool:
        self.hud_passthrough.append(bool(active))
        return True

    def dodge_hud_for_point(self, x: float, y: float, margin: int = 48) -> str:
        self.hud_dodged_points.append((x, y))
        return "top"

    def dodge_hud_for_rect(self, x1: int, y1: int, x2: int, y2: int, margin: int = 24) -> str:
        self.hud_dodged_points.append(((x1 + x2) * 0.5, (y1 + y2) * 0.5))
        return "top"

    def restore_hud_focus(self) -> bool:
        self.hud_focus_restores += 1
        return True


class ScriptedBackend:
    name = "acp"

    def __init__(self, scripts: list[list[str]], *, delay_per_chunk_s: float = 0.0) -> None:
        self.scripts = list(scripts)
        self.delay_per_chunk_s = delay_per_chunk_s
        self.needs_system_prompt = True
        self.cancelled = False
        self.cancel_event = threading.Event()
        self.calls = 0

    def start(self) -> None:
        pass

    def set_model(self, model_id: str) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled = True
        self.cancel_event.set()

    def close(self) -> None:
        pass

    def prompt_stream(self, prompt_text: str, *, jpeg_bytes=None, mime_type="image/jpeg", model=None, on_chunk=None, abort_event=None, timeout_s=20.0) -> BackendTurnResult:
        idx = min(self.calls, len(self.scripts) - 1)
        self.calls += 1
        chunks = self.scripts[idx]
        t0 = time.perf_counter()
        self.cancel_event.clear()
        out: list[str] = []
        first_ts: float | None = None
        was_cancelled = False
        for ch in chunks:
            if (abort_event is not None and abort_event.is_set()) or self.cancel_event.is_set():
                was_cancelled = True
                break
            if self.delay_per_chunk_s > 0:
                time.sleep(self.delay_per_chunk_s)
            if (abort_event is not None and abort_event.is_set()) or self.cancel_event.is_set():
                was_cancelled = True
                break
            if first_ts is None:
                first_ts = time.perf_counter()
            out.append(ch)
            if on_chunk:
                on_chunk(ch)
        t_end = time.perf_counter()
        self.needs_system_prompt = False
        return BackendTurnResult(
            raw_text="".join(out),
            ttft_ms=(first_ts - t0) * 1000.0 if first_ts else 0.0,
            total_ms=(t_end - t0) * 1000.0,
            model=model or "gemini-helium-low",
            backend="acp",
            cancelled=was_cancelled,
        )


class TestDSLParser(unittest.TestCase):
    def test_streaming_chunks_and_live_say_russian(self) -> None:
        actions: list[DslAction] = []
        say_partials: list[tuple[str, str]] = []
        parser = StreamingDSLParser(
            turn_id=7,
            on_action=actions.append,
            on_say_delta=lambda d, f: say_partials.append((d, f)),
        )
        stream = "```dsl\nSAY Открываю тёмную тему\r\nCLICK 812 215\nDCLICK 500 500\nRCLICK 100 200\nDONE Готово!\n```"
        # Feed 2 chars at a time to stress-test split lines & Russian Unicode
        for i in range(0, len(stream), 2):
            parser.feed(stream[i : i + 2])
        parser.flush()

        self.assertTrue(len(say_partials) >= 4)
        self.assertEqual(say_partials[-1][1], "Открываю тёмную тему")
        self.assertEqual([a.verb for a in actions], ["SAY", "CLICK", "DCLICK", "RCLICK", "DONE"])
        self.assertEqual(actions[1].x, 812)
        self.assertEqual(actions[1].y, 215)
        self.assertEqual(actions[2].button, "double")
        self.assertEqual(actions[3].button, "right")
        self.assertEqual(actions[4].text, "Готово!")

    def test_all_verbs_and_coord_clamping(self) -> None:
        cases = [
            ("MOVE 1500 -20", "MOVE", (1000, 0)),
            ("POINT 500 980 Панель задач", "POINT", (500, 980)),
            ("BOX 400 300 100 200 Окно", "BOX", (100, 200)),
            ("DRAG 10 20 300 400", "DRAG", (10, 20)),
            ("SCROLL 500 500 -4", "SCROLL", (500, 500)),
            ("TYPE Привет, мир! 🚀", "TYPE", (None, None)),
            ("KEY ctrl+shift+Escape", "KEY", (None, None)),
            ("ZOOM 640 480", "ZOOM", (640, 480)),
            ("WAIT 99999", "WAIT", (None, None)),
            ("VOL mute", "VOL", (None, None)),
            ("LAUNCH notepad.exe", "LAUNCH", (None, None)),
            ("FOCUS Chrome", "FOCUS", (None, None)),
            ("ASK Удалить файл?", "ASK", (None, None)),
            ("Correction: CLICK 844 215", "CLICK", (844, 215)),
        ]
        for line, expected_verb, (ex, ey) in cases:
            act = parse_dsl_line(line)
            self.assertIsNotNone(act, line)
            assert act is not None
            self.assertEqual(act.verb, expected_verb, line)
            self.assertEqual((act.x, act.y), (ex, ey), line)

        wait_act = parse_dsl_line("WAIT 99999")
        assert wait_act is not None
        self.assertEqual(wait_act.delta, 2000)

        key_act = parse_dsl_line("KEY cmd+Return")
        assert key_act is not None
        self.assertEqual(key_act.text, "win+enter")

        box_act = parse_dsl_line("BOX 400 300 100 200 Окно")
        assert box_act is not None
        self.assertEqual((box_act.x, box_act.y, box_act.x2, box_act.y2), (100, 200, 400, 300))

    def test_coord_conversion_norm_and_pixel(self) -> None:
        frame = FakeFrame()
        norm_act = parse_dsl_line("POINT 500 500 Центр")
        assert norm_act is not None
        p1, _ = resolve_action_coords(norm_act, frame)
        self.assertEqual(p1, (1280, 720))
        self.assertTrue(validate_screen_coords(1280, 720, frame))
        self.assertFalse(validate_screen_coords(2560, 1440, frame))

        px_act = parse_dsl_line("CLICK 480 270", coord_mode="pixel")
        assert px_act is not None
        p_px, _ = resolve_action_coords(px_act, frame)
        self.assertEqual(p_px, (1280, 720))


class TestSafetyGate(unittest.TestCase):
    def test_guide_mode_blocks_mutations_allows_guidance(self) -> None:
        gate = SafetyGate(mode="guide")
        for line in ("SAY Вот", "MOVE 100 100", "POINT 500 500 Меню", "BOX 10 10 90 90 Зона", "ZOOM 500 500", "DONE"):
            act = parse_dsl_line(line)
            assert act is not None
            self.assertTrue(gate.evaluate(act).allowed, line)
        for line in ("CLICK 500 500", "DCLICK 500 500", "RCLICK 500 500", "TYPE abc", "KEY enter", "SCROLL 500 500 -3", "DRAG 1 1 9 9", "VOL mute", "LAUNCH calc"):
            act = parse_dsl_line(line)
            assert act is not None
            dec = gate.evaluate(act)
            self.assertFalse(dec.allowed, line)
            self.assertFalse(dec.needs_confirm, line)

    def test_action_mode_flags_destructive_actions(self) -> None:
        gate = SafetyGate(mode="action")
        safe_click = parse_dsl_line("CLICK 500 500")
        assert safe_click is not None
        self.assertTrue(gate.evaluate(safe_click, frame=FakeFrame(), screen_point=(1280, 720)).allowed)

        risky = [
            "KEY alt+f4",
            "KEY f4+alt",
            "KEY shift+delete",
            "KEY delete+shift",
            "KEY del+shift",
            "KEY alt+ctrl+delete",
            "KEY win+r",
            "KEY r+win",
            "TYPE rm -rf /tmp/data",
            "TYPE format C: /q",
            "TYPE del /s /q C:\\temp",
            "TYPE Remove-Item foo -Recurse",
            "LAUNCH powershell.exe",
        ]
        for line in risky:
            act = parse_dsl_line(line)
            assert act is not None
            dec = gate.evaluate(act)
            self.assertFalse(dec.allowed, line)
            self.assertTrue(dec.needs_confirm, line)

        # Context-aware check (payments / permanent delete / unsaved)
        self.assertTrue(
            gate.evaluate(safe_click, active_window_title="Оплата заказа", last_say="Нажимаю оплатить").needs_confirm
        )
        # Confirmed bypasses prompt
        self.assertTrue(gate.evaluate(parse_dsl_line("KEY alt+f4"), confirmed=True).allowed)  # type: ignore[arg-type]

        # Emergency stop overrides everything except SAY/DONE
        gate.trigger_emergency_stop()
        self.assertFalse(gate.evaluate(safe_click).allowed)
        self.assertTrue(gate.evaluate(parse_dsl_line("SAY Стоп")).allowed)  # type: ignore[arg-type]


class TestConfigAndEvents(unittest.TestCase):
    def test_controller_and_agent_use_same_scout_profile(self):
        from agydive.facade import DiveConfig
        cfg = DiveConfig().to_app_config()
        self.assertEqual((cfg.scout_profile(), cfg.session_max_images), ((960, 52), 5))
        custom = DiveConfig(scout_max_edge=800, session_max_images=9,
                            quick_finish=False, transition_settle_ms=0).to_app_config()
        self.assertEqual((custom.scout_profile(), custom.session_max_images), ((800, 52), 9))
        self.assertFalse(custom.quick_finish)
        self.assertEqual(custom.transition_settle_ms, 0)
        self.assertEqual(DiveConfig(turbo=True).to_app_config().scout_profile()[0], 640)

    def test_numbered_workflows_in_both_languages(self):
        from agydive.agent.orchestrator import is_continuous_goal
        self.assertTrue(is_continuous_goal("Выполни все 7 заданий по этой инструкции"))
        self.assertTrue(is_continuous_goal("Заверши все 3 этапа"))
        self.assertTrue(is_continuous_goal("Finish all 12 tasks."))
        self.assertFalse(is_continuous_goal("Open page 12"))
        self.assertFalse(is_continuous_goal("Выдели все 14 строк"))

    def test_config_defaults_json_env_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "cfg.json"
            cfg_path.write_text(json.dumps({"model": "gemini-helium-xhigh", "tts_enabled": True}), encoding="utf-8")
            with patch.dict(os.environ, {"AGY_DIVE_MAX_STEPS": "5", "GEMINI_API_KEY": "AIzaDUMMYSECRET123456789012345"}, clear=False):
                cfg = load_config(cfg_path, {"mode": "guide"})
        self.assertEqual(cfg.model, "gemini-helium-xhigh")
        self.assertTrue(cfg.tts_enabled)
        self.assertEqual(cfg.max_steps, 5)
        self.assertEqual(cfg.mode, "guide")
        default_cfg = AppConfig(gemini_api_key=None)
        self.assertEqual(default_cfg.model, "gemini-helium-low")
        self.assertEqual(default_cfg.fallback_model, "gemini-helium-xhigh")
        self.assertEqual(default_cfg.scout_profile(), (960, 52))
        self.assertEqual(default_cfg.escalation_model, "gemini-helium-xhigh")
        self.assertEqual(default_cfg.escalate_after_unchanged, 3)
        self.assertEqual(default_cfg.escalate_after_errors, 2)
        self.assertGreaterEqual(default_cfg.escalation_timeout_s, 60.0)
        self.assertEqual(default_cfg.max_steps, 16)
        self.assertEqual(default_cfg.session_rotate_turns, 24)
        self.assertEqual(default_cfg.session_max_images, 5)
        self.assertEqual(default_cfg.language, "ru")
        clamped_cfg = AppConfig(turbo_max_edge=100, turbo_quality=5, language="en")
        self.assertEqual(clamped_cfg.turbo_max_edge, 320)
        self.assertEqual(clamped_cfg.turbo_quality, 25)
        self.assertEqual(clamped_cfg.language, "en")
        self.assertEqual(cfg.dense_profile(), (1280, 68))
        sd = cfg.safe_dict()
        self.assertEqual(sd["gemini_api_key"], "***")
        self.assertNotIn("DUMMYSECRET", repr(cfg))

    def test_event_bus_and_redaction_and_gemini_direct_unconfigured(self) -> None:
        bus = EventBus()
        seen: list[str] = []

        def boom(e):
            raise RuntimeError("subscriber fail")

        unsub = bus.subscribe("hud.submit", lambda e: seen.append(e.text))
        bus.subscribe("hud.submit", boom)
        evt = HudSubmitEvent(text="привет")
        bus.emit(evt)
        self.assertEqual(seen, ["привет"])
        self.assertEqual(event_to_dict(evt)["event"], "hud.submit")
        unsub()
        bus.emit(HudSubmitEvent(text="после"))
        self.assertEqual(seen, ["привет"])

        # ACP chunk parsing variants
        self.assertEqual(
            _extract_chunk_text({"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Привет"}}}),
            "Привет",
        )
        self.assertEqual(
            _extract_chunk_text({"session_update": "agent_message_chunk", "content": [{"type": "text", "text": "Да"}]}),
            "Да",
        )
        self.assertNotIn("SECRET", sanitize_log_text("Authorization: Bearer SECRET123456789"))
        self.assertNotIn("1234567890", sanitize_log_text("key=AIza1234567890abcdefghijklmnop"))

        with patch.dict(os.environ, {}, clear=True):
            gd = GeminiDirectClient()
            self.assertFalse(gd.is_configured)
            res = gd.prompt_stream("hi")
            self.assertIsNotNone(res.error)


class TestOrchestratorMockE2E(unittest.TestCase):
    def test_warm_session_refreshes_gui_instructions_and_restores_default(self):
        from agydive.agent.orchestrator import _GUI_BATCH_POLICY, SYSTEM_PROMPT_P12
        app, _, _, backend, _, _ = self._make_app([["CLICK 100 200\n"], ["DONE\n"], ["DONE\n"]])
        try:
            backend.needs_system_prompt = False
            app._stable_finish = lambda _: True
            with patch.object(backend, "prompt_stream", wraps=backend.prompt_stream) as stream:
                app.run_turn("Complete all 4 tasks")
                app.run_turn("Show me the toolbar", continuous=False)
                requests = [item.args[0] for item in stream.call_args_list]
                self.assertIn(_GUI_BATCH_POLICY, requests[0])
                self.assertNotIn(_GUI_BATCH_POLICY, requests[1])
                self.assertIn(SYSTEM_PROMPT_P12, requests[2])
                self.assertNotIn(_GUI_BATCH_POLICY, requests[2])
        finally:
            app.stop()

    def test_tree_dsl_labels_and_limits(self):
        node = parse_dsl_line('TREE 140 230 "Data files > Photos/img.png"')
        self.assertEqual((node.x, node.y, node.text), (140, 230, "Data files/Photos/img.png"))
        for bad in ('TREE 1 2 "a//b"', "TREE 3 4 ../tmp", "TREE 1005 5 foo", "TREE dir",
                    'TREE 20 30 "1/2/3/4/5/6/7/8/9"'):
            self.assertIsNone(parse_dsl_line(bad))

    def test_tree_local_hit_bounds_and_foreground(self):
        from agydive.agent.uia_context import UiaContextReader
        reader = UiaContextReader()
        with patch.object(reader, "_send_cmd") as send:
            for x, y, ok in [(530, 530, True), (499, 480, False), (1700, 545, False), (530, 1200, False)]:
                send.return_value = dict(ok=True, found=True, px=x, py=y)
                self.assertEqual(bool(reader.find_tree_row("docs", (500, 500), FakeFrame())), ok)
                self.assertEqual(send.call_args.args[0]["hwnd"], 7)
            self.assertIsNone(reader.find_tree_row("docs", (500, 500), FakeFrame(foreground_hwnd=0)))

    def test_tree_follows_fresh_hits_and_stops_on_miss(self):
        from unittest.mock import Mock
        from agydive.agent.uia_context import UiaContextReader
        for ok in [True, False]:
            app, _, _, _, clicks, keys = self._make_app([['TREE 200 200 "red/ball"\nKEY tab\n'], ["DONE\n"]])
            try:
                app.uia = Mock(spec=UiaContextReader)
                app.uia.enabled = True
                app.uia.snapshot.return_value = None
                hits = [dict(px=520, py=320), dict(px=540, py=360)] if ok else [None, None]
                app.uia.find_tree_row.side_effect = hits
                app._stable_finish = lambda frame: True
                app.run_turn("Complete the task", continuous=True)
                self.assertEqual(len(clicks), 3 if ok else 1)
                self.assertEqual(keys, ["tab"] if ok else [])
                if ok:
                    self.assertEqual(app.uia.find_tree_row.call_args.args[1], (520, 320))
                app.uia.find_text_target.assert_not_called()
            finally:
                app.stop()

    def test_quick_finish_only_after_action_for_finite_auto(self):
        for goal, calls in [("Complete the upload", 2), ("Monitor and finish new jobs", 3)]:
            app, _, _, be, _, _ = self._make_app([["CLICK 100 120\n"], ["DONE\n"], ["DONE\n"]])
            try:
                app._stable_finish = lambda frame: True
                app._watch_for_screen_change = lambda *a, **kw: False
                app.run_turn(goal, continuous=True)
                self.assertEqual(be.calls, calls)
            finally:
                app.stop()

    def test_local_confirmation_requires_real_stable_frames(self):
        app, eng, _, _, _, _ = self._make_app([["DONE\n"]])
        try:
            self.assertFalse(app._stable_finish(FakeFrame()))
            with patch.object(app._abort_event, "wait", return_value=False):
                app._jpeg_thumb_luma = lambda jpeg: bytes([1]) * 128
                self.assertTrue(app._stable_finish(FakeFrame()))
                self.assertFalse(app._stable_finish(FakeFrame(foreground_title="another")))
                self.assertFalse(app._stable_finish(FakeFrame(foreground_hwnd=99)))
                with patch.object(app, "_jpeg_thumb_luma", side_effect=[bytes(128), bytes(128), bytes([6])*128]):
                    self.assertFalse(app._stable_finish(FakeFrame()))
                with patch.object(app, "_jpeg_thumb_luma", side_effect=[b"\xff"*3+bytes(125), bytes(128), bytes(128)]):
                    self.assertTrue(app._stable_finish(FakeFrame()))
                with patch.object(app, "_jpeg_thumb_luma", side_effect=[bytes(128), bytes([15])*128]):
                    self.assertFalse(app._stable_finish(FakeFrame()))
                app._steer_event.set()
                self.assertFalse(app._stable_finish(FakeFrame()))
        finally:
            app.stop()

    def test_automated_pointer_transition_budget(self):
        app, _, _, _, _, _ = self._make_app([["CLICK 100 120\n"], ["DONE\n"], ["DONE\n"]])
        try:
            app.config.settle_delay_ms = 35
            app.config.transition_settle_ms = 480
            app._watch_for_screen_change = lambda *a, **kw: False
            with patch.object(app._abort_event, "wait", return_value=False) as wait:
                app.run_turn("Complete the form", continuous=True)
                self.assertTrue(any(0.3 < c.args[0] <= 0.48 for c in wait.call_args_list if c.args))
            self.assertFalse(app._gui_workflow)
        finally:
            app.stop()

    def _make_app(self, scripts: list[list[str]], *, mode: str = "auto", delay_s: float = 0.0):
        cfg = AppConfig(
            mode=mode,  # type: ignore[arg-type]
            voice_enabled=False,
            overlay_enabled=False,
            tts_enabled=False,
            settle_delay_ms=0,
            cursor_glide_ms=0,
            max_steps=6,
            trace_logs=False,
            fast_path_enabled=True,
            gemini_api_key=None,
        )
        eng = FakeEngine()
        ov = FakeOverlay()
        be = ScriptedBackend(scripts, delay_per_chunk_s=delay_s)
        clicks_called: list[tuple[int, int, str]] = []
        keys_called: list[str] = []
        bridge = _InputBridge(
            click=lambda x, y, button="left", **kw: clicks_called.append((x, y, button)),
            double_click=lambda x, y, **kw: clicks_called.append((x, y, "double")),
            triple_click=lambda x, y, **kw: clicks_called.append((x, y, "triple")),
            right_click=lambda x, y, **kw: clicks_called.append((x, y, "right")),
            hotkey=lambda combo, **kw: keys_called.append(combo),
            launch=lambda target, args="", **kw: {"ok": True, "target": target, "args": args},
            focus_window=lambda title, **kw: {"ok": True, "title": title},
            window_action=lambda *a, **kw: {"ok": True},
            type_text=lambda text, **kw: None,
            move=lambda x, y, **kw: None,
            drag=lambda *a, **kw: None,
            scroll=lambda *a, **kw: None,
        )
        app = AgyDiveApp(cfg, engine=eng, overlay=ov, backend=be, input_bridge=bridge)
        app.start(start_worker=False, register_hotkey=False)
        return app, eng, ov, be, clicks_called, keys_called

    def test_guidance_streams_bubble_and_ring_without_click(self) -> None:
        app, eng, ov, _, clicks, _ = self._make_app(
            [["SAY Панель ", "задач внизу\n", "POINT 500 980 Панель задач\n", "DONE\n"]],
            mode="guide",
        )
        try:
            metrics = app.run_turn("Покажи где панель задач")
            self.assertIsNotNone(metrics)
            self.assertEqual(clicks, [])
            self.assertTrue(len(ov.rings) == 1)
            self.assertEqual(ov.rings[0][0], 1280)
            self.assertEqual(ov.rings[0][1], int(round(0.98 * 1440)))
            self.assertIn("Панель задач внизу", ov.streamed[-1][0])
            self.assertEqual(eng.capture.full_calls[0], (960, 52))
        finally:
            app.stop()

    def test_multistep_zoom_then_click_and_ripple(self) -> None:
        app, eng, ov, be, clicks, _ = self._make_app(
            [
                ["SAY Приближаю кнопку\n", "ZOOM 500 500\n"],
                ["SAY Нажимаю\n", "CLICK 500 500\n", "DONE Готово\n"],
            ],
            mode="action",
        )
        try:
            metrics = app.run_turn("Нажми мелкую кнопку")
            self.assertIsNotNone(metrics)
            self.assertEqual(be.calls, 2)
            self.assertEqual(len(eng.capture.region_calls), 1)
            self.assertEqual(eng.capture.region_calls[0][2:], (640, 640))
            self.assertEqual(len(clicks), 1)
            self.assertEqual(clicks[0], (1280, 720, "left"))
            self.assertEqual(len(ov.clicks), 1)
            self.assertEqual(ov.clicks[0][3], "CLICK")
        finally:
            app.stop()

    def test_user_override_cancels_and_pauses(self) -> None:
        app, _, ov, be, clicks, _ = self._make_app(
            [["SAY Открываю", " настройки\n", "CLICK 500 500\n"]],
            mode="action",
            delay_s=0.04,
        )
        # Disable fast-path so this test exercises LLM streaming cancellation, never launching OS apps.
        app.config.fast_path_enabled = False
        try:
            t = threading.Thread(target=app.run_turn, args=("Открой настройки",))
            t.start()
            time.sleep(0.02)
            app._handle_user_override("mouse_move", {"x": 300, "y": 400})
            t.join(timeout=2.0)
            self.assertFalse(t.is_alive())
            self.assertTrue(be.cancelled)
            self.assertEqual(app.safety.mode, "pause")
            self.assertIn("Пауза — ты перехватил", ov.toasts)
            self.assertEqual(clicks, [])
        finally:
            app.stop()

    def test_risky_hotkey_requires_confirmation(self) -> None:
        app, _, ov, _, _, keys = self._make_app(
            [["SAY Закрываю окно\n", "KEY alt+f4\n"]],
            mode="action",
        )
        try:
            app.run_turn("Закрой окно")
            self.assertEqual(keys, [])
            self.assertTrue(any("Подтверди" in (b[1] or "") for b in ov.bubbles))
            # Cancelling must drop pending confirmation so later "да" never runs it.
            app.cancel_active("manual_stop")
            app.run_turn("да")
            self.assertEqual(keys, [])
            # Fresh risky prompt confirmed directly should execute once.
            app.run_turn("Закрой окно")
            self.assertEqual(keys, [])
            app.run_turn("да")
            self.assertEqual(keys, ["alt+f4"])
        finally:
            app.stop()

    def test_voice_partial_preview_and_final(self) -> None:
        app, _, ov, _, _, _ = self._make_app(
            [["SAY Вот часы\n", "POINT 950 980 Часы\n", "DONE\n"]],
            mode="guide",
        )
        try:
            # Raw recognized STT text must NEVER appear in overlay bubbles (idle or steering).
            app._on_voice_partial("где ча")
            self.assertEqual(ov.bubbles[-1], ("", "Слушаю…"))
            app._on_voice_final("где часы")
            queued = app._turn_queue.get_nowait()
            self.assertEqual(queued[0], "где часы")
            app.run_turn("где часы")
            self.assertEqual(len(ov.rings), 1)
            for b_text, _ in ov.bubbles:
                self.assertNotIn("где ча", b_text)
        finally:
            app.stop()

    def test_split_launch_command_variants(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spaced = Path(td) / "Новая папка"
            spaced.mkdir()
            self.assertEqual(_split_launch_command(str(spaced)), (str(spaced), ""))
        self.assertEqual(
            _split_launch_command(r'explorer C:\Users\testuser\Desktop'),
            ("explorer.exe", r"C:\Users\testuser\Desktop"),
        )
        self.assertEqual(
            _split_launch_command("explorer shell:Desktop"),
            ("explorer.exe", "shell:Desktop"),
        )
        self.assertEqual(
            _split_launch_command(r'"C:\Program Files\App\app.exe" --flag 1'),
            (r"C:\Program Files\App\app.exe", "--flag 1"),
        )
        self.assertEqual(
            _split_launch_command(r"C:\Users\testuser\Desktop\My Folder"),
            (r"C:\Users\testuser\Desktop\My Folder", ""),
        )
        self.assertEqual(_split_launch_command("notepad.exe | foo.txt"), ("notepad.exe", "foo.txt"))
        self.assertEqual(_split_launch_command("ms-settings:"), ("ms-settings:", ""))

    def test_multistep_win_d_ignores_premature_done_then_dclicks(self) -> None:
        app, _, _, be, clicks, keys = self._make_app(
            [
                ["SAY Сворачиваю окна\n", "KEY win+d\n", "DONE\n"],
                ["SAY Открываю папку\n", "DCLICK 200 300\n", "DONE Открыто\n"],
            ],
            mode="action",
        )
        try:
            seen_prompts: list[str] = []
            orig = be.prompt_stream

            def _capture_prompt(prompt_text: str, **kw):
                seen_prompts.append(prompt_text)
                return orig(prompt_text, **kw)

            be.prompt_stream = _capture_prompt
            app.run_turn("Открой папку на рабочем столе")
            self.assertEqual(keys, ["win+d"])
            self.assertEqual(clicks, [(512, 432, "double")])
            self.assertEqual(be.calls, 2)
            self.assertIn("KEY win+d", seen_prompts[1])
        finally:
            app.stop()

    def test_failed_launch_triggers_retry_with_error_feedback(self) -> None:
        app, _, _, be, clicks, _ = self._make_app(
            [
                ["SAY Открываю папку\n", r"LAUNCH explorer C:\Users\x\Desktop\Test" + "\n", "DONE\n"],
                ["SAY Открываю двойным кликом\n", "DCLICK 100 100\n", "DONE\n"],
            ],
            mode="action",
        )
        launch_calls: list[tuple[str, str]] = []
        seen_prompts: list[str] = []
        orig_ps = be.prompt_stream

        def _cap_ps(prompt_text: str, **kw):
            seen_prompts.append(prompt_text)
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _cap_ps

        def _fake_launch(target: str, args: str = ""):
            launch_calls.append((target, args))
            return {"ok": False, "code": 2, "target": target, "args": args}

        app.input.launch = _fake_launch
        try:
            app.run_turn("Открой папку Тест на рабочем столе")
            self.assertEqual(launch_calls, [("explorer.exe", r"C:\Users\x\Desktop\Test")])
            self.assertEqual(be.calls, 2)
            self.assertIn("LAUNCH failed", seen_prompts[1])
            self.assertEqual(clicks, [(256, 144, "double")])
        finally:
            app.stop()

    def test_guard_not_armed_during_thinking_but_arms_on_physical_input(self) -> None:
        app, eng, _, be, clicks, _ = self._make_app(
            [["SAY Нажимаю\n", "CLICK 500 500\n", "DONE\n"]],
            mode="action",
        )
        armed_during_first_chunk: list[bool] = []
        orig_ps = be.prompt_stream

        def _spy_ps(prompt_text: str, **kw):
            armed_during_first_chunk.append(eng.guard.armed)
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _spy_ps
        armed_during_click: list[bool] = []
        app.input.click = lambda x, y, **kw: (armed_during_click.append(eng.guard.armed), clicks.append((x, y, "left")))
        try:
            app.run_turn("Нажми кнопку")
            self.assertEqual(armed_during_first_chunk, [False])
            self.assertEqual(armed_during_click, [True])
            self.assertFalse(eng.guard.armed)  # disarmed cleanly after turn
        finally:
            app.stop()

    def test_acp_rotation_prepends_system_prompt_and_respects_allow_rotate(self) -> None:
        client = AgyAcpClient(model="gemini-helium-low", max_images_per_session=2, rotate_every_turns=5)
        client._session_id = "s1"
        client._current_model = "gemini-helium-low"
        client._images_in_session = 2
        client.needs_system_prompt = False

        sent_prompts: list[tuple[str, bool]] = []
        rotations: list[int] = []

        def _fake_rotate(*, select_model=None):
            rotations.append(1)
            client._session_id = "s2"
            client._images_in_session = 0
            client.needs_system_prompt = True

        def _fake_run(prompt_text, **kw):
            sent_prompts.append((prompt_text, bool(kw.get("included_system_prompt"))))
            if kw.get("included_system_prompt"):
                client.needs_system_prompt = False
            return BackendTurnResult(raw_text="DONE", ttft_ms=10, total_ms=20, model="gemini-helium-low", backend="acp")

        with patch.object(AgyAcpClient, "is_alive", property(lambda self: True)):
            client.rotate_session = _fake_rotate  # type: ignore[method-assign]
            client._run_single_prompt = _fake_run  # type: ignore[method-assign]

            client.prompt_stream(
                "step 2", jpeg_bytes=b"img", allow_rotate=False,
                system_prompt_provider=lambda: "SYS_PROMPT_V9",
            )
            self.assertEqual(len(rotations), 0)
            self.assertEqual(sent_prompts[-1], ("step 2", False))

            client.prompt_stream(
                "new task", jpeg_bytes=b"img", allow_rotate=True,
                system_prompt_provider=lambda: "SYS_PROMPT_V9",
            )
            self.assertEqual(len(rotations), 1)
            self.assertTrue(sent_prompts[-1][1])
            self.assertTrue(sent_prompts[-1][0].startswith("SYS_PROMPT_V9\nnew task"))

    def test_failed_text_focus_cancels_keyboard_tail(self) -> None:
        from types import SimpleNamespace
        app, _, _, backend, _, keys = self._make_app(
            [['CLICK_TEXT "Editor"\nTYPE example\nKEY enter\nWATCH 1\n'], ["DONE\n"]])
        app.uia = SimpleNamespace(enabled=True, snapshot_text=lambda *a, **kw: "",
                                  find_text_target=lambda *a, **kw: None, stop=lambda: None)
        typed = []
        app.input.type_text = typed.append
        try:
            app.run_turn("Fill the editor")
            self.assertEqual(backend.calls, 2)
            self.assertEqual((typed, keys), ([], []))
        finally:
            app.stop()

    def test_fast_path_commands_safety_and_fallbacks(self) -> None:
        eng = FakeEngine()
        gate = SafetyGate(mode="auto")
        fake_item = type("Item", (), {"name": "Архив", "stem": "Архив", "path": r"C:\Users\x\Desktop\Архив"})()
        opened: list[tuple[str, str]] = []
        hks: list[str] = []

        self.assertTrue(is_stop_command("Стоп-стоп-сторон!"))
        self.assertTrue(is_stop_command("Хватит"))
        self.assertFalse(is_stop_command("подожди, правее"))

        r = try_fast_path("Сделай потише на 20%", engine=eng, safety=gate)
        self.assertTrue(r.handled and r.kind == "vol")
        self.assertEqual(eng.audio.volume, 30)

        r2 = try_fast_path(
            "Открой папку архив на рабочем столе",
            engine=eng,
            safety=gate,
            resolve_desktop_fn=lambda q, prefer_dirs=False: fake_item if "архив" in q.lower() else None,
            open_path_fn=lambda p, a="", prefer_desktop=False: (opened.append((p, a)), {"ok": True})[1],
        )
        self.assertTrue(r2.handled and r2.kind == "launch")
        self.assertEqual(opened[0][0], r"C:\Users\x\Desktop\Архив")

        r3 = try_fast_path(
            "Открой пейнт",
            engine=eng,
            safety=gate,
            open_path_fn=lambda p, a="", prefer_desktop=False: (opened.append((p, a)), {"ok": True})[1],
        )
        self.assertTrue(r3.handled and opened[-1][0] == "mspaint.exe")

        r4 = try_fast_path("Закрой окно", engine=eng, safety=gate)
        self.assertTrue(r4.handled and r4.needs_confirm)

        self.assertFalse(try_fast_path("Закрой эту вкладку", engine=eng, safety=gate).handled)
        self.assertFalse(try_fast_path("Открой проводник и перейди в загрузки", engine=eng, safety=gate).handled)
        self.assertFalse(try_fast_path("Подожди, правее", engine=eng, safety=gate).handled)

        guide_gate = SafetyGate(mode="guide")
        r5 = try_fast_path("Выключи звук", engine=eng, safety=guide_gate)
        self.assertTrue(r5.handled and bool(r5.blocked_reason))
        self.assertFalse(eng.audio.muted)
        r6 = try_fast_path("Стоп", engine=eng, safety=guide_gate)
        self.assertTrue(r6.handled and r6.is_stop)
        self.assertTrue(try_fast_path("Рабочий стол", engine=eng, safety=gate, hotkey_fn=hks.append).handled)
        self.assertEqual(hks, ["win+m"])
        for phrase in ("Скрой всё", "Вскрой все окна.", "Скорей все.", "Спрячь всё", "Убери всё", "Сверни все окна", "Хорошо, теперь скрой все."):
            hks.clear()
            r_hide = try_fast_path(phrase, engine=eng, safety=gate, hotkey_fn=hks.append)
            self.assertTrue(r_hide.handled and hks == ["win+m"], phrase)
        # "скорее всего" must NOT trigger win+d!
        self.assertFalse(try_fast_path("скорее всего", engine=eng, safety=gate, hotkey_fn=hks.append).handled)

        # App alias must pass prefer_desktop=False so "calc" never fuzzy-matches Desktop\CapCut.lnk (#56)
        pd_flags: list[bool] = []
        r_pd = try_fast_path(
            "Открой paint",
            engine=eng,
            safety=gate,
            open_path_fn=lambda p, a="", prefer_desktop=False: (pd_flags.append(prefer_desktop), {"ok": True})[1],
        )
        self.assertTrue(r_pd.handled)
        self.assertEqual(pd_flags, [False])

        # Maximize/minimize must pass foreground hwnd and never lie on ok=False / missing fg window
        win_calls: list[tuple[str, int]] = []
        fake_fg = type("Win", (), {"hwnd": 4242})()
        rmax = try_fast_path(
            "Разверни окно",
            engine=eng,
            safety=gate,
            foreground_window_fn=lambda: fake_fg,
            window_action_fn=lambda act, tgt="": (win_calls.append((act, tgt)), {"ok": True, "matched": 1})[1],
        )
        self.assertTrue(rmax.handled and rmax.say == "Развернул окно.")
        self.assertEqual(win_calls, [("maximize", 4242)])
        rmin_fail = try_fast_path(
            "Сверни окно",
            engine=eng,
            safety=gate,
            foreground_window_fn=lambda: fake_fg,
            window_action_fn=lambda act, tgt="": {"ok": False, "matched": 0},
        )
        self.assertFalse(rmin_fail.handled)
        rmax_none = try_fast_path(
            "Разверни окно",
            engine=eng,
            safety=gate,
            foreground_window_fn=lambda: None,
            window_action_fn=lambda act, tgt="": {"ok": True},
        )
        self.assertFalse(rmax_none.handled)

    def test_key_repeat_bounds(self) -> None:
        for command, expected in (("KEY shift+right", 1), ("KEY shift+right*4", 4),
                                  ("KEY shift+right*0", 1), ("KEY shift+right*80", 60)):
            with self.subTest(command=command):
                action = parse_dsl_line(command)
                self.assertEqual(action.text, "shift+right")
                self.assertEqual(action.delta, expected)

    def test_inline_pipe_dsl_split_and_preserve_type_launch(self) -> None:
        actions: list[DslAction] = []
        partials: list[str] = []
        parser = StreamingDSLParser(
            on_action=actions.append,
            on_say_delta=lambda d, f: partials.append(f),
        )
        parser.feed("SAY Вот часы | DONE\n")
        parser.feed("CLICK 100 200 | KEY enter\n")
        parser.feed("TYPE a | b | c\n")
        parser.feed("LAUNCH app.exe | --flag 1\n")
        parser.feed("KEY ctrl+b; DCLICK 330 407; KEY ctrl+b\n")
        parser.feed("TYPE a; CLICK 100 200\n")
        parser.flush()
        self.assertEqual([a.verb for a in actions], ["SAY", "DONE", "CLICK", "KEY", "TYPE", "LAUNCH", "KEY", "DCLICK", "KEY", "TYPE"])
        self.assertEqual(actions[6].text, "ctrl+b")
        self.assertEqual(actions[7].x, 330)
        self.assertEqual(actions[9].text, "a; CLICK 100 200")
        a_ct = parse_dsl_line('CLICK_TEXT "Confirm Read"')
        a_st = parse_dsl_line('SCROLL_TO 500 700 "Confirm Read"')
        a_st2 = parse_dsl_line('SCROLL_TO Confirm Read')
        a_ws = parse_dsl_line('WEB_SEARCH "wordle answer; today"')
        assert a_ct and a_st and a_st2 and a_ws
        self.assertEqual((a_ct.verb, a_ct.text), ("CLICK_TEXT", "Confirm Read"))
        self.assertEqual((a_st.verb, a_st.x, a_st.y, a_st.text), ("SCROLL_TO", 500, 700, "Confirm Read"))
        self.assertEqual((a_st2.verb, a_st2.x, a_st2.y, a_st2.text), ("SCROLL_TO", None, None, "Confirm Read"))
        self.assertEqual((a_ws.verb, a_ws.text), ("WEB_SEARCH", "wordle answer; today"))
        self.assertEqual(actions[0].text, "Вот часы")
        self.assertEqual(actions[4].text, "a | b | c")
        self.assertEqual(actions[5].text, "app.exe | --flag 1")
        # Streaming partial hides `| DONE`
        p2 = StreamingDSLParser(on_say_delta=lambda d, f: partials.append(f))
        partials.clear()
        p2.feed("SAY Готово | DO")
        self.assertTrue(all("|" not in s for s in partials))

    def test_batched_fast_animation_timings_and_stop_mid_batch(self) -> None:
        app, _, _, _, _, _ = self._make_app(
            [["SAY Рисую\n", "CLICK 100 100\n", "DRAG 100 100 300 300\n", "SCROLL 200 200 -3\n", "DONE\n"]],
            mode="action",
        )
        app.config.cursor_glide_ms = 85
        timings: list[tuple[str, int, int]] = []
        app.input.click = lambda x, y, button="left", duration_ms=0, **kw: timings.append(("click", duration_ms, 0))
        app.input.drag = lambda x1, y1, x2, y2, move_duration_ms=0, drag_duration_ms=0, **kw: timings.append(("drag", move_duration_ms, drag_duration_ms))
        app.input.scroll = lambda amt, x=None, y=None, duration_ms=0, **kw: timings.append(("scroll", duration_ms, 0))
        try:
            app.run_turn("Нарисуй")
            self.assertEqual(timings[0], ("click", 85, 0))
            self.assertEqual(timings[1], ("drag", 22, 45))
            self.assertEqual(timings[2], ("scroll", 25, 0))
        finally:
            app.stop()

        # Stop mid-batch cancels remaining actions
        app2, _, _, _, _, _ = self._make_app(
            [["SAY Батч\n", "CLICK 100 100\n", "CLICK 200 200\n", "CLICK 300 300\n"]],
            mode="action",
        )
        seen_c: list[int] = []

        def _first_cancels(x, y, **kw):
            seen_c.append(x)
            app2.cancel_active("mid_batch_stop")

        app2.input.click = _first_cancels
        try:
            app2.run_turn("Серия кликов")
            self.assertEqual(len(seen_c), 1)
        finally:
            app2.stop()

    def test_p12_prompt_dynamic_paint_and_compact_turn(self) -> None:
        from types import SimpleNamespace
        from agydive.agent.orchestrator import PAINT_RULES_EN, SYSTEM_PROMPT_P12, SYSTEM_PROMPT_RU

        self.assertEqual(SYSTEM_PROMPT_RU, SYSTEM_PROMPT_P12)
        self.assertIn("NEVER append ';'", SYSTEM_PROMPT_P12)
        self.assertIn("match the user's request language", SYSTEM_PROMPT_P12)
        self.assertNotIn("PAINT: Drag a wide box", SYSTEM_PROMPT_P12)

        app, *_ = self._make_app([["DONE\n"]], mode="auto")
        try:
            frame_chrome = SimpleNamespace(orig_width=2560, orig_height=1440, foreground_title="Google Chrome")
            p_chrome = app._compose_prompt(
                "Click Start",
                mode="auto",
                step_idx=0,
                frame=frame_chrome,  # type: ignore[arg-type]
                frame_kind="full",
                include_system=True,
            )
            self.assertNotIn(PAINT_RULES_EN, p_chrome)
            self.assertIn("AUTO 2560x1440 | Google Chrome", p_chrome)

            frame_paint = SimpleNamespace(orig_width=2560, orig_height=1440, foreground_title="Untitled - Paint")
            p_paint = app._compose_prompt(
                "Draw a circle",
                mode="auto",
                step_idx=1,
                frame=frame_paint,  # type: ignore[arg-type]
                frame_kind="full",
                include_system=True,
                recent_history=["#1 CLICK 100 100", "#2 CIRCLE 500 500 100"],
            )
            self.assertIn(PAINT_RULES_EN, p_paint)
            self.assertIn("S2 | Log(read-only): #1 CLICK 100 100 | #2 CIRCLE 500 500 100", p_paint)
        finally:
            app.stop()

    def test_frame_label_and_full_verb_executed_history(self) -> None:
        app, _, _, be, _, _ = self._make_app(
            [
                ["SAY Тяну и пишу\n", "DRAG 100 200 500 260\n", "TYPE Hello\n", "SCROLL 300 300 -2\n", "VOL 40\n", "WAIT 5\n", "FOCUS Paint\n"],
                ["SAY Готово\n", "DONE\n"],
            ],
            mode="action",
        )
        seen_prompts: list[str] = []
        orig_ps = be.prompt_stream

        def _spy(prompt_text, **kw):
            seen_prompts.append(prompt_text)
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _spy
        app.input.drag = lambda *a, **kw: True
        app.input.type_text = lambda *a, **kw: True
        app.input.scroll = lambda *a, **kw: True
        app.input.focus_window = lambda *a, **kw: True
        try:
            app.run_turn("Напиши текст в Paint")
            self.assertIn("ACTION 2560x1440", seen_prompts[0])
            self.assertIn("DRAG", seen_prompts[1])
            self.assertIn("TYPE", seen_prompts[1])
            self.assertIn("SCROLL", seen_prompts[1])
            self.assertIn("VOL", seen_prompts[1])
            self.assertIn("WAIT", seen_prompts[1])
            self.assertIn("FOCUS", seen_prompts[1])
        finally:
            app.stop()

    def test_hud_dodge_passthrough_focus_and_full_type_summary(self) -> None:
        long_latin = "Omnia videt oculus veritatis qui in tenebris lucet et arcana servat custodit"
        app, _, ov, be, _, _ = self._make_app(
            [
                ["SAY Кликаю и пишу\n", "CLICK 400 912\n", f"TYPE {long_latin}\n"],
                ["SAY Готово\n", "DONE\n"],
            ],
            mode="action",
        )
        seen_prompts: list[str] = []
        orig_ps = be.prompt_stream

        def _spy(prompt_text, **kw):
            seen_prompts.append(prompt_text)
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _spy
        app.input.type_text = lambda *a, **kw: True
        try:
            app.run_turn("Напиши фразу в Discord")
            # HUD dodged Discord box, went click-through+dim during click, restored after, and restored focus before TYPE
            self.assertEqual(len(ov.hud_dodged_points), 1)
            self.assertIn(True, ov.hud_passthrough)
            self.assertEqual(ov.hud_passthrough[-1], False)
            self.assertGreaterEqual(ov.hud_focus_restores, 1)
            # TYPE summary keeps char count + head & tail instead of silently truncating at 20 chars!
            self.assertIn(f"{len(long_latin)} симв", seen_prompts[1])
            self.assertIn("custodit", seen_prompts[1])
        finally:
            app.stop()

    def test_move_infinity_curve_paced_real_and_guide_and_abort(self) -> None:
        pts = [(500, 500), (570, 440), (620, 500), (570, 560), (500, 500), (430, 440), (380, 500), (430, 560), (500, 500)]
        script = ["SAY Рисую бесконечность\n"] + [f"MOVE {x} {y}\n" for x, y in pts] + ["DONE\n"]

        # AUTO mode: calls input.move for every single waypoint with duration_ms >= 135
        app, _, ov, _, _, _ = self._make_app([script], mode="auto")
        app.config.cursor_glide_ms = 85
        real_moves: list[tuple[int, int, int]] = []
        app.input.move = lambda x, y, duration_ms=0, **kw: real_moves.append((x, y, duration_ms))
        try:
            app.run_turn("Поводи мышкой бесконечностью")
            self.assertEqual(len(real_moves), 9)
            self.assertEqual(len(ov.moves), 9)
            self.assertTrue(all(d >= 135 for _, _, d in real_moves))
            self.assertEqual((real_moves[1][0], real_moves[1][1]), (int(round(0.57 * 2560)), int(round(0.44 * 1440))))
        finally:
            app.stop()

        # GUIDE mode: never calls input.move, paces overlay only
        app_g, _, ov_g, _, _, _ = self._make_app([script], mode="guide")
        app_g.config.cursor_glide_ms = 0
        guide_moves: list[tuple[int, int]] = []
        app_g.input.move = lambda x, y, **kw: guide_moves.append((x, y))
        try:
            app_g.run_turn("Покажи бесконечность")
            self.assertEqual(guide_moves, [])
            self.assertEqual(len(ov_g.moves), 9)
        finally:
            app_g.stop()

        # Abort mid-figure-8 stops cleanly
        app_a, _, _, _, _, _ = self._make_app([script], mode="action")
        aborted_moves: list[int] = []

        def _abort_on_3rd(x, y, **kw):
            aborted_moves.append(x)
            if len(aborted_moves) == 3:
                app_a.cancel_active("override")

        app_a.input.move = _abort_on_3rd
        try:
            app_a.run_turn("Поводи мышкой")
            self.assertEqual(len(aborted_moves), 3)
        finally:
            app_a.stop()

    def test_natural_confirm_verbs_and_pure_win_d_honors_done(self) -> None:
        # "Закрывай!" immediately confirms pending alt+f4 prompt
        app, _, _, _, _, keys = self._make_app(
            [["SAY Закрываю окно\n", "KEY alt+f4\n"]],
            mode="action",
        )
        try:
            app.run_turn("Закрой это окно сейчас")
            self.assertEqual(keys, [])
            app.run_turn("Закрывай!")
            self.assertEqual(keys, ["alt+f4"])
        finally:
            app.stop()

        # Pure win+d prompt (bypassing fast_path) honors DONE on Step 1 (no wasted Step 2!)
        app2, _, _, be2, _, keys2 = self._make_app(
            [["SAY Окна скрыты\n", "KEY win+d\n", "DONE\n"]],
            mode="action",
        )
        app2.config.fast_path_enabled = False
        try:
            app2.run_turn("Пожалуйста сдвинь все окна с глаз, скрой рабочий стол")
            self.assertEqual(keys2, ["win+d"])
            self.assertEqual(be2.calls, 1)
        finally:
            app2.stop()

    def test_round5_multiword_confirm_click_debounce_and_auto_dense(self) -> None:
        # Multi-word yes ("Подтверждаю, да.", "Да, закрывай") & no ("Нет, не надо", "Ок, стоп")
        for yes_phrase in ("Подтверждаю, да.", "Да, закрывай", "Ок, делай"):
            app, _, _, _, _, keys = self._make_app([["SAY Закрываю\n", "KEY alt+f4\n"]], mode="action")
            try:
                app.run_turn("Закрой окно")
                self.assertEqual(keys, [])
                app.run_turn(yes_phrase)
                self.assertEqual(keys, ["alt+f4"], yes_phrase)
            finally:
                app.stop()
        for no_phrase in ("Нет, не надо", "Ок, стоп", "Нет, отмена"):
            app, _, _, _, _, keys = self._make_app([["SAY Закрываю\n", "KEY alt+f4\n"]], mode="action")
            try:
                app.run_turn("Закрой окно")
                app.run_turn(no_phrase)
                self.assertEqual(keys, [], no_phrase)
            finally:
                app.stop()

        # Repeated same-coord CLICK debounced >= 100 ms; different-coord stays fast!
        app_c, _, _, _, _, _ = self._make_app(
            [["SAY Клики\n", "CLICK 599 570\n", "CLICK 599 570\n", "CLICK 200 200\n", "DONE\n"]],
            mode="action",
        )
        click_times: list[float] = []
        app_c.input.click = lambda x, y, **kw: click_times.append(time.perf_counter())
        try:
            app_c.run_turn("Серия кликов")
            self.assertEqual(len(click_times), 3)
            self.assertGreaterEqual((click_times[1] - click_times[0]) * 1000.0, 100.0)
            self.assertLess((click_times[2] - click_times[1]) * 1000.0, 60.0)
        finally:
            app_c.stop()

        # Auto-dense (1280x720@q68) on correction cue "Нет, не собрано."
        app_d, eng_d, _, _, _, _ = self._make_app([["SAY Проверяю\n", "DONE\n"]], mode="guide")
        try:
            app_d.run_turn("Нет, не собрано.")
            self.assertEqual(eng_d.capture.full_calls[-1], (1280, 68))
        finally:
            app_d.stop()

    def test_round7_circle_infinity_path_scroll_leak_and_fallback_restore(self) -> None:
        # 1. SCROLL -40 stays -40 (not clamped to -30!)
        sc = parse_dsl_line("SCROLL 900 500 -40")
        assert sc is not None
        self.assertEqual(sc.delta, -40)
        self.assertEqual(parse_dsl_line("SCROLL 900 500 -999").delta, -120)  # type: ignore[union-attr]

        # 2. Leaked meta-prose dropped from SAY (both standalone & trailing after action)
        self.assertIsNone(parse_dsl_line("USER action interrupted the request."))
        self.assertIsNone(parse_dsl_line("User's final request: draw circle"))
        leaked: list[DslAction] = []
        p = StreamingDSLParser(on_action=leaked.append)
        p.feed("CLICK 500 500\nRandom trailing prose line\nUSER action interrupted the request.\nDONE\n")
        p.flush()
        self.assertEqual([a.verb for a in leaked], ["CLICK", "DONE"])

        # 3. CIRCLE / INFINITY / PATH parsing + GUIDE safety + pixel radius on 2560x1440
        c_drag = parse_dsl_line("CIRCLE 500 518 200")
        c_move = parse_dsl_line("CIRCLE 500 500 150 move")
        inf_act = parse_dsl_line("INFINITY 500 500 160")
        path_act = parse_dsl_line("PATH 100 100 200 150 300 100 400 200")
        assert c_drag and c_move and inf_act and path_act
        self.assertTrue(c_drag.hold)
        self.assertFalse(c_move.hold)
        self.assertFalse(inf_act.hold)
        self.assertEqual(len(path_act.points), 4)

        guide_gate = SafetyGate(mode="guide")
        self.assertFalse(guide_gate.evaluate(c_drag).allowed)
        self.assertTrue(guide_gate.evaluate(c_move).allowed)
        self.assertTrue(guide_gate.evaluate(inf_act).allowed)

        app, _, _, _, _, _ = self._make_app(
            [["SAY Рисую круг\n", "CIRCLE 500 518 200\n", "INFINITY 500 500 160\n", "PATH 100 100 200 150 300 100 400 200\n", "DONE\n"]],
            mode="action",
        )
        circle_calls: list[tuple[int, int, int, bool]] = []
        inf_calls: list[tuple[int, int, int, bool]] = []
        path_calls: list[tuple[int, bool]] = []
        app.input.drag_circle = lambda cx, cy, r, hold=True, **kw: circle_calls.append((cx, cy, r, hold))
        app.input.drag_infinity = lambda cx, cy, r, hold=False, **kw: inf_calls.append((cx, cy, r, hold))
        app.input.drag_path = lambda pts, hold=True, **kw: path_calls.append((len(pts), hold))
        try:
            app.run_turn("Нарисуй идеальный круг")
            self.assertEqual(circle_calls, [(1280, int(round(0.518 * 1440)), 288, True)])
            self.assertEqual(inf_calls, [(1280, 720, int(round(0.16 * 1440)), False)])
            self.assertEqual(path_calls, [(4, True)])
        finally:
            app.stop()

        # 4. fallback_model must NOT stick after a single failed primary call!
        client = AgyAcpClient(model="gemini-helium-low", fallback_model="gemini-helium-xhigh")
        client._session_id = "s1"
        client._current_model = "gemini-helium-low"
        switched: list[str] = []
        calls = {"n": 0}

        def _fake_set(mid: str) -> None:
            switched.append(mid)
            client._current_model = mid

        def _fake_run(prompt_text: str, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient primary error")
            return BackendTurnResult(raw_text="DONE", ttft_ms=10, total_ms=20, model=kw["use_model"], backend="acp")

        with patch.object(AgyAcpClient, "is_alive", property(lambda self: True)):
            client.set_model = _fake_set  # type: ignore[method-assign]
            client._run_single_prompt = _fake_run  # type: ignore[method-assign]
            client.start = lambda: None  # type: ignore[method-assign]
            res = client.prompt_stream("test", model="gemini-helium-low")
            self.assertEqual(res.model, "gemini-helium-xhigh")
            self.assertEqual(client.current_model, "gemini-helium-low")

    def test_empty_response_retries_once(self) -> None:
        app, _, _, be, clicks, _ = self._make_app(
            [
                [],
                ["SAY Нажимаю\n", "CLICK 500 500\n", "DONE\n"],
            ],
            mode="action",
        )
        try:
            app.run_turn("Нажми кнопку")
            self.assertEqual(be.calls, 2)
            self.assertEqual(clicks, [(1280, 720, "left")])
        finally:
            app.stop()

    def test_escalation_uses_helium_xhigh_and_dense_on_failure_and_correction(self) -> None:
        # 1. Two unchanged observations arm dense on the next capture, never recapture a step;
        #    ONLY persistent unchanged_streak >= 3 escalates to gemini-helium-xhigh (60s timeout)!
        #    With causal evaluation (#223), step N's outcome is read from step N+1's captured frame.
        app, eng, ov, be, _, _ = self._make_app(
            [
                ["SAY Шаг 1\n", "CLICK 100 100\n"],
                ["SAY Шаг 2\n", "CLICK 200 200\n"],
                ["SAY Шаг 3\n", "CLICK 300 300\n"],
                ["SAY Шаг 4\n", "CLICK 400 400\n", "DONE\n"],
                ["SAY Новый ход\n", "DONE\n"],
            ],
            mode="action",
        )
        eng.capture.capture_full = lambda max_edge=800, jpeg_quality=52, **kw: (
            eng.capture.full_calls.append((max_edge, jpeg_quality)),
            FakeFrame(width=max_edge, height=int(round(max_edge * 9 / 16)), changed=False),
        )[1]
        seen_calls: list[tuple[str, float]] = []
        orig_ps = be.prompt_stream

        def _spy(prompt_text, **kw):
            seen_calls.append((kw.get("model") or "", float(kw.get("timeout_s") or 0)))
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _spy
        try:
            eng.capture.full_calls.clear()
            app.run_turn("Найди и нажми элемент")
            self.assertEqual(
                [m for m, _ in seen_calls],
                ["gemini-helium-low", "gemini-helium-low", "gemini-helium-low", "gemini-helium-xhigh"],
            )
            self.assertGreaterEqual(seen_calls[3][1], 60.0)
            self.assertEqual(eng.capture.full_calls, [(960, 52)] * 3 + [(1280, 68)])
            self.assertIn(("gemini-helium-xhigh", None), ov.model_infos)
            # Next fresh turn snaps back to fast gemini-helium-low!
            seen_calls.clear()
            app.run_turn("Следующая задача")
            self.assertEqual([m for m, _ in seen_calls], ["gemini-helium-low"])
        finally:
            app.stop()

        # Normal multi-step work with visible progress stays on the scout profile.
        app_ok, eng_ok, _, be_ok, _, _ = self._make_app(
            [
                ["SAY 1\n", "CLICK 100 100\n"],
                ["SAY 2\n", "CLICK 200 200\n"],
                ["SAY 3\n", "CLICK 300 300\n"],
                ["SAY 4\n", "CLICK 400 400\n", "DONE\n"],
            ],
            mode="action",
        )
        ok_models: list[str] = []
        orig_ok = be_ok.prompt_stream
        be_ok.prompt_stream = lambda pt, **kw: (ok_models.append(kw.get("model") or ""), orig_ok(pt, **kw))[1]
        try:
            eng_ok.capture.full_calls.clear()
            app_ok.run_turn("Выполни цепочку кликов")
            self.assertEqual(ok_models, ["gemini-helium-low"] * 4)
            self.assertEqual(eng_ok.capture.full_calls, [(960, 52)] * 4)
        finally:
            app_ok.stop()

        # 3. Correction cue tries dense 1280x720 + no-reset guard on fast helium-low FIRST (no premature xhigh)!
        app_cor, eng_cor, _, be_cor, _, _ = self._make_app([["SAY Исправляю\n", "DONE\n"]], mode="action")
        cor_prompts: list[str] = []
        cor_models: list[str] = []
        orig_cor = be_cor.prompt_stream
        be_cor.prompt_stream = lambda pt, **kw: (cor_prompts.append(pt), cor_models.append(kw.get("model") or ""), orig_cor(pt, **kw))[2]
        try:
            eng_cor.capture.full_calls.clear()
            app_cor.run_turn("Нет, не всё собрано.")
            self.assertEqual(cor_models, ["gemini-helium-low"])
            self.assertEqual(eng_cor.capture.full_calls, [(1280, 68)])
            self.assertIn("do NOT reset/refresh", cor_prompts[0])
        finally:
            app_cor.stop()

        # 4. Recovery back to gemini-helium-low once visual progress resumes after xhigh!
        #    Causal sequence: frame_0 (initial)=True, frame_1 (post-step0)=False, frame_2 (post-step1)=False,
        #    frame_3 (post-step2)=False (triggers xhigh on step 3), frame_4 (post-step3)=True (recovers to low on step 4).
        app_rec, eng_rec, _, be_rec, _, _ = self._make_app(
            [
                ["SAY 1\n", "CLICK 100 100\n"],
                ["SAY 2\n", "CLICK 200 200\n"],
                ["SAY 3\n", "CLICK 300 300\n"],
                ["SAY 4\n", "CLICK 400 400\n"],
                ["SAY 5\n", "CLICK 500 500\n", "DONE\n"],
            ],
            mode="action",
        )
        changed_seq = [True, False, False, False, True]
        idx_box = {"i": 0}

        def _cap_rec(max_edge=800, jpeg_quality=52, **kw):
            ch = changed_seq[min(idx_box["i"], len(changed_seq) - 1)]
            idx_box["i"] += 1
            return FakeFrame(width=max_edge, height=int(round(max_edge * 9 / 16)), changed=ch)

        eng_rec.capture.capture_full = _cap_rec
        rec_models: list[str] = []
        orig_rec = be_rec.prompt_stream
        be_rec.prompt_stream = lambda pt, **kw: (rec_models.append(kw.get("model") or ""), orig_rec(pt, **kw))[1]
        try:
            app_rec.run_turn("Сделай и восстановись")
            self.assertEqual(
                rec_models,
                ["gemini-helium-low", "gemini-helium-low", "gemini-helium-low", "gemini-helium-xhigh", "gemini-helium-low"],
            )
        finally:
            app_rec.stop()

        # 5. Empty response retries once on helium-low + dense before escalating on 2nd empty!
        app_emp, eng_emp, _, be_emp, _, _ = self._make_app(
            [
                [],
                [],
                ["SAY Наконец\n", "DONE\n"],
            ],
            mode="action",
        )
        emp_models: list[str] = []
        orig_emp = be_emp.prompt_stream
        be_emp.prompt_stream = lambda pt, **kw: (emp_models.append(kw.get("model") or ""), orig_emp(pt, **kw))[1]
        try:
            eng_emp.capture.full_calls.clear()
            app_emp.run_turn("Пустой ответ дважды")
            self.assertEqual(emp_models, ["gemini-helium-low", "gemini-helium-low", "gemini-helium-xhigh"])
            self.assertEqual(eng_emp.capture.full_calls, [(960, 52), (1280, 68), (1280, 68)])
        finally:
            app_emp.stop()

        # 6. ACP client restarts and retries gemini-helium-low FIRST on TimeoutError (no jump to xhigh!).
        client_t = AgyAcpClient(model="gemini-helium-low", fallback_model="gemini-helium-xhigh")
        client_t._session_id = "s1"
        client_t._current_model = "gemini-helium-low"
        used_models: list[str] = []

        def _fake_run_t(prompt_text: str, **kw):
            used_models.append(kw["use_model"])
            if len(used_models) == 1:
                raise TimeoutError("transient timeout")
            return BackendTurnResult(raw_text="DONE", ttft_ms=5, total_ms=10, model=kw["use_model"], backend="acp")

        with patch.object(AgyAcpClient, "is_alive", property(lambda self: True)):
            client_t.set_model = lambda mid: setattr(client_t, "_current_model", mid)  # type: ignore[method-assign]
            client_t.close = lambda: None  # type: ignore[method-assign]
            client_t.start = lambda: None  # type: ignore[method-assign]
            client_t._run_single_prompt = _fake_run_t  # type: ignore[method-assign]
            res_t = client_t.prompt_stream("test", model="gemini-helium-low")
            self.assertEqual(used_models, ["gemini-helium-low", "gemini-helium-low"])
            self.assertEqual(res_t.model, "gemini-helium-low")

    def test_live_mid_flight_steering_and_stop(self) -> None:
        app, _, ov, be, clicks, _ = self._make_app(
            [
                ["SAY Ищу ", "кнопку ", "медленно ", "очень\n", "CLICK 100 100\n"],
                ["SAY Сдвигаю правее\n", "CLICK 600 500\n", "DONE\n"],
            ],
            mode="action",
            delay_s=0.04,
        )
        seen_prompts: list[str] = []
        orig_ps = be.prompt_stream

        def _spy(prompt_text, **kw):
            seen_prompts.append(prompt_text)
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _spy
        try:
            t = threading.Thread(target=app.run_turn, args=("Нажми кнопку",))
            t.start()
            time.sleep(0.03)
            app.submit("не туда, правее")
            t.join(timeout=3.0)
            self.assertFalse(t.is_alive())
            self.assertTrue(be.cancelled)
            self.assertGreaterEqual(be.calls, 2)
            self.assertTrue(any("Update:" in p and "правее" in p for p in seen_prompts))
            self.assertEqual(clicks, [(1536, 720, "left")])
            # Steering bubble must NOT echo raw input text!
            for b_text, _ in ov.bubbles:
                self.assertNotIn("не туда, правее", b_text)
            # Active voice partial must also keep bubble body empty!
            with app._lock:
                app._turn_active = True
            app._on_voice_partial("левее чуть")
            self.assertEqual(ov.bubbles[-1], ("", "Слушаю уточнение…"))
            with app._lock:
                app._turn_active = False
        finally:
            app.stop()

        app2, _, _, _, clicks2, _ = self._make_app(
            [["SAY Работаю ", "шаг ", "долгий\n", "CLICK 500 500\n"]],
            mode="action",
            delay_s=0.04,
        )
        try:
            t2 = threading.Thread(target=app2.run_turn, args=("Открой что-нибудь",))
            t2.start()
            time.sleep(0.03)
            app2.submit("стоп-стоп-сторон")
            t2.join(timeout=2.0)
            self.assertFalse(t2.is_alive())
            self.assertEqual(app2.safety.mode, "pause")
            self.assertEqual(clicks2, [])
        finally:
            app2.stop()


class TestUiaContext(unittest.TestCase):
    """Tests for compact UIA formatting, run collapsing, privacy masking, and prompt injection."""

    def test_format_mixed_runs_selection_and_toggles(self) -> None:
        from agydive.agent.uia_context import format_uia_snapshot

        snap = {
            "ok": True,
            "controlType": "Group",
            "name": "Editor",
            "isPassword": False,
            "text": "abcde",
            "textLen": 5,
            "docFont": "Georgia",
            "docSize": 15,
            "runs": [
                {"t": "a", "b": False, "i": False},
                {"t": "bc", "b": True, "i": False},
                {"t": "d", "b": False, "i": True},
                {"t": "e", "b": True, "i": True},
            ],
            "selection": {
                "start": 1,
                "end": 2,
                "text": "b",
                "bold": True,
                "italic": False,
                "font": "Georgia",
                "size": 15,
                "color": "#161616",
            },
            "toggles": [{"name": "Bold", "state": "On", "x": 312, "y": 290}],
        }
        out = format_uia_snapshot(snap)
        self.assertIn('[UIA] Фокус: Group "Editor"', out)
        self.assertIn("a[B]«b»c[/B][I]d[/I][BI]e[/BI]", out)
        self.assertIn("15pt", out)
        self.assertIn('Выделение[1..2]: "b" B=ON I=OFF font=Georgia size=15 color=#161616', out)
        self.assertIn("Bold=ON(312,290)", out)

    def test_uia_unicode_counts_boundaries_and_incomplete_runs(self) -> None:
        from agydive.agent.uia_context import format_uia_snapshot
        snap = {"ok": True, "controlType": "Edit", "text": "Q🌍xyz", "textLen": 6,
                "selection": {"start": 1, "end": 3}, "visible": ["Q🌍xyz", "Next field"],
                "runs": [{"t": "Q🌍", "b": True, "i": True}, {"t": "xyz", "b": False, "i": True}]}
        out = format_uia_snapshot(snap)
        self.assertIn("B=2 I=5 plain=0 BI=2", out)
        self.assertIn("[BI]Q«🌍»[/BI][I]xyz[/I]", out)
        self.assertEqual(out.count("»"), 1)
        self.assertIn("Visible: Next field", out)
        out = format_uia_snapshot(dict(snap, runs=snap["runs"][:1]))
        self.assertIn("Q«🌍»xyz", out)
        self.assertNotIn("B=2 I=", out)
        self.assertNotIn("B=2 I=", format_uia_snapshot(dict(snap, textTruncated=True)))
        self.assertNotIn("Next field", format_uia_snapshot(dict(snap, isPassword=True)))
        self.assertIn("B=0 I=5", format_uia_snapshot(dict(snap, runs=[], docBold=False, docItalic=True)))

    def test_password_masked_and_noise_skipped(self) -> None:
        from agydive.agent.uia_context import format_uia_snapshot

        pwd_out = format_uia_snapshot(
            {"ok": True, "controlType": "Edit", "name": "Password", "isPassword": True, "text": "secret123"}
        )
        self.assertIn("<password>", pwd_out)
        self.assertNotIn("secret123", pwd_out)
        self.assertEqual(format_uia_snapshot({"ok": True, "controlType": "Pane", "name": ""}), "")
        self.assertEqual(format_uia_snapshot({"ok": False}), "")
        self.assertEqual(format_uia_snapshot(None), "")

    def test_orchestrator_injects_uia_context_into_prompt(self) -> None:
        app, _, _, be, _, _ = TestOrchestratorMockE2E()._make_app([["SAY Готово\nDONE\n"]])
        seen: list[str] = []
        orig_ps = be.prompt_stream

        def _spy(prompt_text: str, **kw: object):
            seen.append(prompt_text)
            return orig_ps(prompt_text, **kw)

        be.prompt_stream = _spy

        class _FakeUia:
            enabled = True

            def snapshot_text(self, w: int, h: int) -> str:
                return '[UIA] Выделение[0..1]: "a" B=ON'

            def stop(self) -> None:
                pass

        app.uia = _FakeUia()  # type: ignore[assignment]
        try:
            app.run_turn("Проверь текст")
            self.assertTrue(any('[UIA] Выделение[0..1]: "a" B=ON' in p for p in seen))
        finally:
            app.stop()

    def test_uia_timeout_cooldown_and_stale_id_filter(self) -> None:
        from agydive.agent.uia_context import UiaContextReader
        import io

        class _FakeProc:
            def __init__(self) -> None:
                self.stdin = io.StringIO()
                self.killed = False

            def poll(self):
                return 1 if self.killed else None

            def kill(self) -> None:
                self.killed = True

            def wait(self, timeout: float | None = None) -> int:
                return 0

        r = UiaContextReader(enabled=True, query_timeout_s=0.08, first_query_timeout_s=0.08, cooldown_s=5.0)
        proc = _FakeProc()
        r._proc = proc  # type: ignore[assignment]
        r._ready = True
        r._first_query_done = True

        # 1st timeout enters cooldown WITHOUT killing the worker immediately.
        self.assertIsNone(r.snapshot(1920, 1080))
        self.assertFalse(proc.killed)
        self.assertEqual(r._timeout_streak, 1)
        # During cooldown, snapshot returns None immediately without writing stdin.
        pos_before = proc.stdin.tell()
        self.assertIsNone(r.snapshot(1920, 1080))
        self.assertEqual(proc.stdin.tell(), pos_before)

        # After cooldown, stale reply (id=1) arriving before matching reply (id=2) is skipped & resets streak.
        r._cooldown_until = 0.0
        orig_write = proc.stdin.write

        def _write_then_reply(s: str) -> int:
            n = orig_write(s)
            r._out_q.put(json.dumps({"id": 1, "ok": True, "controlType": "Edit", "name": "stale"}))
            r._out_q.put(json.dumps({"id": 2, "ok": True, "controlType": "Edit", "name": "fresh"}))
            return n

        proc.stdin.write = _write_then_reply  # type: ignore[method-assign]
        snap = r.snapshot(1920, 1080)
        proc.stdin.write = orig_write  # type: ignore[method-assign]
        self.assertIsNotNone(snap)
        self.assertEqual(snap["name"], "fresh")  # type: ignore[index]
        self.assertEqual(r._timeout_streak, 0)

        # Two consecutive timeouts kill the worker for respawn.
        self.assertIsNone(r.snapshot(1920, 1080))
        self.assertFalse(proc.killed)
        r._cooldown_until = 0.0
        self.assertIsNone(r.snapshot(1920, 1080))
        self.assertTrue(proc.killed)

    def test_web_search_parser_captcha_and_macro_safety(self) -> None:
        from agydive.agent.web_search import _parse_bing_rss, _parse_wiki_json, format_search_results
        from agydive.agent.uia_context import format_uia_snapshot

        sample_rss = (
            "<rss><channel><item><title>Example &amp; Title</title>"
            "<link>https://example.com/a</link>"
            "<description>&lt;b&gt;Hello&lt;/b&gt;   world snippet.</description></item></channel></rss>"
        )
        items = _parse_bing_rss(sample_rss, max_results=3)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Example & Title")
        self.assertEqual(items[0]["url"], "https://example.com/a")
        self.assertIn("Hello world snippet.", format_search_results({"ok": True, "source": "bing_rss", "query": "q", "results": items}))
        wiki_items = _parse_wiki_json('{"query":{"search":[{"title":"Test Page","snippet":"<span>Hi</span> there"}]}}')
        self.assertEqual(wiki_items[0]["snippet"], "Hi there")
        self.assertIn("err", format_search_results({"ok": False, "error": "bing_http_429"}))

        gate = SafetyGate(mode="guide")
        self.assertTrue(gate.evaluate(parse_dsl_line("WEB_SEARCH test")).allowed)  # type: ignore[arg-type]
        self.assertFalse(gate.evaluate(parse_dsl_line('READ_PAGE "answer"')).allowed)  # type: ignore[arg-type]
        self.assertTrue(SafetyGate(mode="auto").evaluate(parse_dsl_line('READ_PAGE "answer"')).allowed)  # type: ignore[arg-type]
        self.assertFalse(gate.evaluate(parse_dsl_line('CLICK_TEXT "OK"')).allowed)  # type: ignore[arg-type]
        self.assertFalse(gate.evaluate(parse_dsl_line('SCROLL_TO "End"')).allowed)  # type: ignore[arg-type]
        rp_act = parse_dsl_line('READ_PAGE "release date"')
        self.assertIsNotNone(rp_act)
        self.assertEqual(rp_act.verb, "READ_PAGE")  # type: ignore[union-attr]
        self.assertEqual(rp_act.text, "release date")  # type: ignore[union-attr]
        excerpt = AgyDiveApp._extract_page_windows(
            "Intro words " * 30 + "The release date is October 7, 2024 in production. " + "Footer text " * 30,
            "release date",
        )
        self.assertIn("October 7, 2024", excerpt)

        ui_txt = format_uia_snapshot({
            "ok": True,
            "controlType": "Window",
            "name": "App",
            "controls": [{"type": "Button", "name": "OK", "x": 500, "y": 600}],
        })
        self.assertIn('[UIA] Элементы: Button "OK"(500,600)', ui_txt)

    def test_read_page_uia_preserves_focus_and_clipboard(self) -> None:
        from types import SimpleNamespace
        app, _, _, _, clicks, keys = TestOrchestratorMockE2E()._make_app([["DONE"]])
        page = {"ok": True, "text": "heading " * 25 + "release date in May"}
        app.uia = SimpleNamespace(enabled=True, page_text=lambda: page, stop=lambda: None)
        try:
            with patch("agydive.agent.orchestrator.engine_clipboard_begin") as clipboard:
                self.assertIn("release date in May", app._read_active_page_excerpt("date", FakeFrame()))
                page["isPassword"] = True
                self.assertIn("password field", app._read_active_page_excerpt("date", FakeFrame()))
                page.clear()
                page["lostFocus"] = True
                self.assertIn("aborted", app._read_active_page_excerpt("date", FakeFrame()))
                clipboard.assert_not_called()
            self.assertEqual((clicks, keys), ([], []))
        finally:
            app.stop()

    def test_read_page_skips_non_text_or_unavailable_clipboard(self) -> None:
        app, _, _, _, clicks, keys = TestOrchestratorMockE2E()._make_app([["DONE"]])
        app.uia = None
        try:
            with patch("agydive.agent.orchestrator.engine_clipboard_begin", side_effect=ValueError("unsupported format")), \
                    patch("agydive.agent.orchestrator.engine_clipboard_set") as write, \
                    patch("agydive.agent.orchestrator.engine_clipboard_clear") as clear:
                self.assertIn("clipboard preserved", app._read_active_page_excerpt("date", FakeFrame()))
                write.assert_not_called()
                clear.assert_not_called()
                self.assertEqual((clicks, keys), ([], []))
        finally:
            app.stop()

    def test_clipboard_begin_refuses_image_and_rich_text(self) -> None:
        from agydive.engine import input_ctl
        from unittest.mock import Mock
        import win32con
        for formats in ([win32con.CF_BITMAP], [win32con.CF_UNICODETEXT, 0xC001]):
            with self.subTest(formats=formats):
                api = Mock()
                api.EnumClipboardFormats.side_effect = [*formats, 0]
                with patch.object(input_ctl, "win32clipboard", api):
                    with self.assertRaisesRegex(ValueError, "cannot safely restore"):
                        input_ctl.clipboard_begin_plain_text_read("sentinel")
                api.EmptyClipboard.assert_not_called()
                api.SetClipboardData.assert_not_called()
                api.CloseClipboard.assert_called_once()

    def test_read_page_excerpt_uses_duration_ms_and_restores_clipboard(self) -> None:
        from unittest import mock

        app, _, _, _, _, _ = TestOrchestratorMockE2E()._make_app([["DONE\n"]])
        app.uia = None
        clip_box = {"val": "original-user-clip"}
        click_kwargs: list[dict[str, object]] = []
        keys_sent: list[str] = []
        page_text = "Header " * 15 + "The release date is October 7, 2024 globally. " + "Footer " * 20

        def _fake_click(x: int, y: int, button: str = "left", **kw: object) -> None:
            self.assertNotIn("glide_ms", kw)
            click_kwargs.append(dict(kw))

        def _fake_hotkey(combo: str, **kw: object) -> None:
            keys_sent.append(combo)
            if combo == "ctrl+c":
                clip_box["val"] = page_text

        app.input.click = _fake_click  # type: ignore[method-assign]
        app.input.hotkey = _fake_hotkey  # type: ignore[method-assign]
        try:
            def begin(sentinel):
                previous = clip_box["val"]
                clip_box["val"] = sentinel
                return previous
            with (
                mock.patch("agydive.agent.orchestrator.engine_clipboard_begin", side_effect=begin),
                mock.patch("agydive.agent.orchestrator.engine_clipboard_get", side_effect=lambda: clip_box["val"]),
                mock.patch("agydive.agent.orchestrator.engine_clipboard_set", side_effect=lambda v: clip_box.__setitem__("val", v)),
                mock.patch("agydive.agent.orchestrator.engine_clipboard_clear", side_effect=lambda: clip_box.__setitem__("val", "")),
            ):
                out = app._read_active_page_excerpt("release date", FakeFrame(width=1280, height=720))
            self.assertTrue(out.startswith(f"[PAGE len={len(page_text)}]"), out)
            self.assertIn("October 7, 2024", out)
            self.assertEqual(clip_box["val"], "original-user-clip")
            self.assertEqual(click_kwargs[0].get("duration_ms"), 10)
            self.assertEqual(click_kwargs[-1].get("duration_ms"), 0)
            self.assertIn("ctrl+a", keys_sent)
            self.assertIn("ctrl+c", keys_sent)
            # Also verify batched WATCH + READ_PAGE executes _watch_for_screen_change with guard kwarg without TypeError.
            watch_calls: list[dict[str, object]] = []
            app._watch_for_screen_change = lambda base, **kw: (watch_calls.append(dict(kw)), True)[1]  # type: ignore[method-assign]
            app._read_active_page_excerpt = lambda q, fr: f"[PAGE len=200] «{q}»:\nAnswer is OK"  # type: ignore[method-assign]
            st: dict[str, object] = {"saw_watch": True, "watch_ms": 2000, "executed_list": [], "last_action": ""}
            ok_rp = app._execute_action(
                parse_dsl_line('READ_PAGE "answer"'),  # type: ignore[arg-type]
                FakeFrame(width=1280, height=720),
                confirmed=False,
                step_state=st,
            )
            self.assertTrue(ok_rp)
            self.assertFalse(st["saw_watch"])
            self.assertEqual(len(watch_calls), 1)
            self.assertIn("guard", watch_calls[0])
            self.assertIn("Answer is OK", str(st.get("info_result")))
        finally:
            app.stop()

    def test_extract_page_windows_includes_second_half_match(self) -> None:
        first_half = (
            "Answer heading repeated early. Answer is coming soon. "
            + ("filler intro words here " * 35)
            + "Another answer hint preview. Answer is revealed below. "
            + ("more filler paragraphs here " * 45)
        )
        second_half = (
            ("trailing context sentence " * 45)
            + "The final answer is COBALT-77 confirmed. "
            + ("footer text " * 30)
        )
        out = AgyDiveApp._extract_page_windows(first_half + second_half, "answer")
        self.assertLessEqual(len(out), 1350)
        self.assertIn("COBALT-77", out)


class TestAuditRegressions(unittest.TestCase):
    """Targeted regression tests for CRITICAL #1-#4 and high-value security/concurrency/perf fixes."""

    def test_critical_1_steering_race_drains_into_turn_queue(self) -> None:
        app, _, _, _, _, _ = TestOrchestratorMockE2E()._make_app([["DONE\n"]])
        try:
            # Simulate submit() racing right before run_turn() finally: drains _steer_queue.
            with app._lock:
                app._turn_active = True
                app._accepting_steer = True
            app.submit("следующая команда")
            with app._lock:
                self.assertEqual(list(app._steer_queue), ["следующая команда"])
                # Replicate the atomic finally: handoff.
                app._accepting_steer = False
                app._turn_active = False
                leftover = list(app._steer_queue)
                app._steer_queue.clear()
                for cmd in leftover:
                    app._turn_queue.put((cmd, None))
            # After turn exit, new submit() goes directly to _turn_queue too.
            app.submit("ещё одна команда")
            items = [app._turn_queue.get_nowait()[0], app._turn_queue.get_nowait()[0]]  # type: ignore[index]
            self.assertEqual(items, ["следующая команда", "ещё одна команда"])
        finally:
            app.stop()

    def test_critical_2_slow_action_never_blocks_on_chunk_thread(self) -> None:
        app, _, _, be, clicks, _ = TestOrchestratorMockE2E()._make_app([[]], mode="action")
        chunk_durations: list[float] = []
        action_order: list[str] = []
        gate = threading.Event()

        def _slow_click(x, y, button="left", **kw):
            action_order.append(f"click_{x}")
            gate.wait(timeout=0.5)
            clicks.append((x, y, button))

        def _second_key(combo, **kw):
            action_order.append(f"key_{combo}")

        app.input.click = _slow_click
        app.input.hotkey = _second_key

        def _streaming_backend(prompt_text, *, on_chunk=None, **kw):
            assert on_chunk is not None
            t0 = time.perf_counter()
            on_chunk("CLICK 100 100\n")
            on_chunk("KEY enter\n")
            on_chunk("DONE\n")
            chunk_durations.append((time.perf_counter() - t0) * 1000.0)
            # Release blocked action AFTER reader thread already finished streaming!
            gate.set()
            return BackendTurnResult(
                raw_text="CLICK 100 100\nKEY enter\nDONE\n",
                ttft_ms=1.0,
                total_ms=2.0,
                model="gemini-helium-low",
                backend="acp",
            )

        be.prompt_stream = _streaming_backend  # type: ignore[method-assign]
        try:
            app.run_turn("Проверь неблокирующий поток")
            self.assertLess(chunk_durations[0], 150.0, "on_chunk must not block on slow actions")
            self.assertEqual(action_order, ["click_256", "key_enter"])
            self.assertEqual(len(clicks), 1)
        finally:
            app.stop()

    def test_critical_3_truncated_dsl_not_flushed_on_error_or_cancel(self) -> None:
        for res_kwargs in (
            {"error": "EOF mid-stream", "cancelled": False},
            {"error": None, "cancelled": True},
        ):
            with self.subTest(res_kwargs=res_kwargs):
                app, _, _, be, clicks, _ = TestOrchestratorMockE2E()._make_app([[]], mode="action")
                typed: list[str] = []
                app.input.type_text = typed.append

                def _truncated_stream(prompt_text, *, on_chunk=None, **kw):
                    if on_chunk is not None:
                        # No trailing newline -> would only execute if parser.flush() ran!
                        on_chunk("TYPE rm -rf /")
                    return BackendTurnResult(
                        raw_text="TYPE rm -rf /",
                        ttft_ms=1.0,
                        total_ms=2.0,
                        model="gemini-helium-low",
                        backend="acp",
                        **res_kwargs,
                    )

                be.prompt_stream = _truncated_stream  # type: ignore[method-assign]
                try:
                    app.run_turn("Тест обрыва потока")
                    self.assertEqual(typed, [])
                    self.assertEqual(clicks, [])
                finally:
                    app.stop()

    def test_critical_4_click_text_and_scroll_to_risky_context_checks(self) -> None:
        gate = SafetyGate(mode="action")
        ct_del = parse_dsl_line('CLICK_TEXT "Удалить навсегда"')
        ct_pay = parse_dsl_line('CLICK_TEXT "Pay now"')
        ct_ok = parse_dsl_line('CLICK_TEXT "Открыть файл"')
        st_safe = parse_dsl_line('SCROLL_TO "Настройки"')
        assert ct_del and ct_pay and ct_ok and st_safe

        self.assertTrue(gate.evaluate(ct_del).needs_confirm)
        self.assertTrue(gate.evaluate(ct_pay).needs_confirm)
        self.assertTrue(gate.evaluate(ct_ok, active_window_title="Оплата заказа").needs_confirm)
        self.assertTrue(gate.evaluate(st_safe, last_say="Сейчас нажму оплатить").needs_confirm)
        self.assertTrue(gate.evaluate(ct_ok, active_window_title="Chrome").allowed)
        # Unclamped out-of-bounds coord is rejected before GUIDE early return!
        guide = SafetyGate(mode="guide")
        bad_pt = parse_dsl_line("CIRCLE 500 500 100 move")
        assert bad_pt is not None
        self.assertFalse(guide.evaluate(bad_pt, frame=FakeFrame(), screen_point=(9999, 9999)).allowed)
        # Emergency stop blocks ASK too.
        gate.trigger_emergency_stop()
        ask_act = parse_dsl_line("ASK Продолжить?")
        assert ask_act is not None
        self.assertFalse(gate.evaluate(ask_act).needs_confirm)
        self.assertFalse(gate.evaluate(ask_act).allowed)
        # False positive fix for `sc` in path and transfer money typo fix.
        gate.clear_emergency_stop()
        self.assertTrue(gate.evaluate(parse_dsl_line(r"LAUNCH C:\Users\sc\Desktop\foo.txt")).allowed)  # type: ignore[arg-type]
        self.assertTrue(gate.evaluate(parse_dsl_line("LAUNCH certutil.exe")).needs_confirm)  # type: ignore[arg-type]
        self.assertTrue(gate.evaluate(parse_dsl_line("CLICK 500 500"), last_say="перевести деньги").needs_confirm)

    def test_security_and_parser_fixes(self) -> None:
        from agydive.agent.web_search import _extract_relevant_excerpt, _validate_public_url

        for bad_url in (
            "http://127.0.0.1:8765/health",
            "http://localhost/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal",
            "http://192.168.1.1/",
            "file:///C:/Windows/win.ini",
        ):
            with self.assertRaises(ValueError, msg=bad_url):
                _validate_public_url(bad_url)

        excerpt = _extract_relevant_excerpt("<html><body>" + ("x " * 100) + "targetword found here</body></html>", "missingfirst targetword")
        self.assertIn("targetword", excerpt)

        # Password redaction
        self.assertNotIn("hunter2", sanitize_log_text("password=hunter2secret"))
        self.assertNotIn("secret", sanitize_log_text("passwd: secretvalue"))

        # Chained TYPE preserves trailing `;` and punctuation/plus hotkeys work
        actions: list[DslAction] = []
        p = StreamingDSLParser(on_action=actions.append)
        p.feed("KEY ctrl+a; TYPE foo; wait a sec; bar\n")
        p.flush()
        self.assertEqual([a.verb for a in actions], ["KEY", "TYPE"])
        self.assertEqual(actions[1].text, "foo; wait a sec; bar")

        self.assertEqual(parse_dsl_line("KEY ctrl++").text, "ctrl+plus")  # type: ignore[union-attr]
        self.assertEqual(parse_dsl_line("KEY +").text, "plus")  # type: ignore[union-attr]
        self.assertEqual(parse_dsl_line("KEY ctrl+,").text, "ctrl+,")  # type: ignore[union-attr]
        self.assertEqual(parse_dsl_line("KEY ctrl+;").text, "ctrl+;")  # type: ignore[union-attr]
        self.assertEqual(parse_dsl_line("KEY ctrl+'").text, "ctrl+'")  # type: ignore[union-attr]
        self.assertEqual(parse_dsl_line('TYPE "a" "b"').text, '"a" "b"')  # type: ignore[union-attr]
        self.assertEqual(parse_dsl_line("BOX 10 20 30 40 Label (x=1, y=2)").text, "Label (x=1, y=2)")  # type: ignore[union-attr]
        st_f = parse_dsl_line("SCROLL_TO x = 500.4, y = 700.6 'Read more'")
        assert st_f is not None
        self.assertEqual((st_f.x, st_f.y, st_f.text), (500, 701, "Read more"))

        # Fast-path close window when allowed runs alt+f4 instead of falling through
        hks: list[str] = []
        gate_allow = SafetyGate(mode="action")
        with patch.object(SafetyGate, "evaluate", return_value=type("Dec", (), {"allowed": True, "needs_confirm": False, "reason": ""})()):
            rf = try_fast_path("Закрой окно", engine=FakeEngine(), safety=gate_allow, hotkey_fn=hks.append)
        self.assertTrue(rf.handled and hks == ["alt+f4"])

    def test_acp_pending_id_pruning_and_override_retry_restore(self) -> None:
        client = AgyAcpClient(model="gemini-helium-low", fallback_model="gemini-helium-xhigh")
        client._session_id = "s1"
        client._current_model = "gemini-helium-low"
        # Fill 70 stale responses while ID 1 is actively pending -> ID 1 must survive pruning!
        client._pending_ids.add(1)
        client._handle_message({"jsonrpc": "2.0", "id": 1, "result": {"keep": True}})
        for rid in range(2, 75):
            client._handle_message({"jsonrpc": "2.0", "id": rid, "result": {"stale": rid}})
        self.assertIn(1, client._responses)

        # Recovery retry for non-default override model (escalation_model) retries use_model and restores primary.
        calls: list[str] = []

        def _fake_run(prompt_text, **kw):
            calls.append(kw["use_model"])
            if len(calls) == 1:
                raise TimeoutError("timeout on override")
            return BackendTurnResult(raw_text="DONE", ttft_ms=5, total_ms=10, model=kw["use_model"], backend="acp")

        with patch.object(AgyAcpClient, "is_alive", property(lambda self: True)):
            client.set_model = lambda mid: setattr(client, "_current_model", mid)  # type: ignore[method-assign]
            client.rotate_session = lambda *, select_model=None: None  # type: ignore[method-assign]
            client._run_single_prompt = _fake_run  # type: ignore[method-assign]
            res = client.prompt_stream("test", model="gemini-helium-xhigh")
            self.assertEqual(calls, ["gemini-helium-xhigh", "gemini-helium-xhigh"])
            self.assertEqual(res.model, "gemini-helium-xhigh")
            self.assertEqual(client.current_model, "gemini-helium-low")

    def test_high_risk_ask_event_and_timelapse_helpers(self) -> None:
        from agydive.timelapse import extract_action_badge, extract_target_norm

        app, _, _, _, _, _ = TestOrchestratorMockE2E()._make_app(
            [["KEY alt+f4\n"]], mode="action"
        )
        prompts = []
        app.bus.subscribe("safety.confirm_needed", prompts.append)
        try:
            app.run_turn("Закрой окно")
            self.assertEqual(len(prompts), 1)
            self.assertEqual(prompts[0].risk, "high")
        finally:
            app.stop()

        self.assertEqual(extract_action_badge("CLICK_TEXT 'OK' ok"), "CLICK_TEXT")
        self.assertEqual(extract_action_badge("SCROLL_TO 500 500 'End'"), "SCROLL_TO")
        self.assertEqual(extract_target_norm("DRAG 100 200->700 800 ok"), (700.0, 800.0))
        self.assertEqual(extract_target_norm("DRAG 100 200 700 800"), (700.0, 800.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
