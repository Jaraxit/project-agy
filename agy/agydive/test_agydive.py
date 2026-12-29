"""Integration & regression tests for Project AGY's unified `agydive` package.

Covers:
- All bugfixes from the AgySkydive -> AgyDive audit:
  1. `Esc` aborts during LLM thinking (`UserOverrideGuard.set_turn_active(True)`),
     while mouse movement still only triggers when `guard.arm()` is active.
  2. False voice partials (>=2 chars) without final STT do NOT burn `max_steps`.
  3. Zero hardcoded `agy-phone\\server\\models` or leftover `skydive`/`SKYD_MAGIC` refs.
  4. `agydive` imports cleanly without legacy `voice` module coupling.
  5. `unmute_apps` logic never jumps 5% volume to 100% (only lifts exact 0.0 -> 0.35).
  6. `resolve_desktop_item` tightened fuzzy threshold (0.72) rejects weak matches.
  7. `SafetyGate` checks `RISKY_PROMPT_KEYWORDS` on `DRAG`, `LAUNCH`, `CIRCLE(hold)`, `PATH(hold)`.
  8. `try_fast_path` receives `foreground_window_fn` from `_InputBridge`.
  9. `dsl.py` strips/drops backtick self-correction prose leaks (`v4 S2 [07]`).
- `AgyDiveController` programmatic API + `core.identity.IdentityTracker` + `core.events.EventBus`.
- Unified actor identity HUD rendering (`ANTIGRAVITY`, `NEVADA`, `NEVADA ТИХО`, `AGYDIVE`, chain breadcrumb, `silent_btn` hit region, external `show_bubble(actor=...)`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
import time
import unittest

from agydive import AgyDiveController, DesktopEngine, DiveConfig
from agydive.agent.acp_client import BackendTurnResult
from agydive.agent.config import AppConfig
from agydive.agent.dsl import StreamingDSLParser, parse_dsl_line
from agydive.agent.orchestrator import AgyDiveApp, _InputBridge
from agydive.agent.safety import SafetyGate
from agydive.engine import DIVE_MAGIC, UserOverrideGuard
from agydive.engine.windows_audio import DesktopItem, resolve_desktop_item
from agydive.overlay import ACTOR_COLORS, OverlayConfig, OverlayController, resolve_actor_style
from agydive.overlay.renderer import render_bubble, render_hud_bar


@dataclass
class _MockFrame:
    jpeg_bytes: bytes = b"\xff\xd8\xff\xd9"
    orig_left: int = 0
    orig_top: int = 0
    orig_width: int = 1920
    orig_height: int = 1080
    width: int = 800
    height: int = 450
    scale_x: float = 1920 / 800
    scale_y: float = 1080 / 450
    cursor_norm_x: int = 500
    cursor_norm_y: int = 500
    foreground_title: str = "Desktop"
    changed: bool = True
    diff_score: float = 10.0
    total_ms: float = 5.0

    @property
    def size_bytes(self) -> int:
        return len(self.jpeg_bytes)

    def norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        return (int(round(nx * 1.92)), int(round(ny * 1.08)))

    def image_to_screen(self, ix: float, iy: float) -> tuple[int, int]:
        return (int(round(ix * self.scale_x)), int(round(iy * self.scale_y)))


class _MockCapture:
    def capture_full(self, **kwargs) -> _MockFrame:
        return _MockFrame()

    def capture_region(self, left, top, width, height, **kwargs) -> _MockFrame:
        return _MockFrame(orig_left=left, orig_top=top, orig_width=width, orig_height=height)

    def close(self) -> None:
        pass


class _MockEngine:
    def __init__(self) -> None:
        self.capture = _MockCapture()
        self.audio = None
        self.guard = UserOverrideGuard()

    def close(self) -> None:
        self.guard.stop()


class _ScriptedBackend:
    name = "acp"
    needs_system_prompt = False
    supports_system_prompt_provider = False

    def __init__(self, responses: list[str], *, pause_on_first: threading.Event | None = None) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.pause_on_first = pause_on_first
        self.cancelled = False

    def start(self) -> None:
        pass

    def set_model(self, model_id: str) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled = True

    def close(self) -> None:
        pass

    def prompt_stream(self, prompt_text, *, jpeg_bytes=None, model=None, on_chunk=None, abort_event=None, timeout_s=20.0):
        idx = self.calls
        self.calls += 1
        if idx == 0 and self.pause_on_first is not None:
            self.pause_on_first.set()
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if abort_event is not None and abort_event.is_set():
                    return BackendTurnResult("", 5.0, 10.0, model or "mock", "acp", cancelled=True)
                time.sleep(0.01)
        text = self.responses[min(idx, len(self.responses) - 1)]
        if on_chunk:
            on_chunk(text)
        return BackendTurnResult(text, 12.0, 25.0, model or "mock", "acp", cancelled=False)


class _SpyOverlay:
    def __init__(self) -> None:
        self.is_running = True
        self.visible: bool | None = None
        self.hud_visible: bool | None = None
        self.cursor_visible: bool | None = None
        self.visible_history: list[bool] = []
        self.actors: list[tuple[str, bool, str | None]] = []
        self.bubbles: list[tuple[str, dict]] = []
        self.callbacks: dict = {}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def set_mode(self, mode, **kw) -> None:
        pass

    def set_state(self, state, status_text=None) -> None:
        pass

    def set_mic_active(self, active) -> None:
        pass

    def set_mic_level(self, level) -> None:
        pass

    def set_model_info(self, model, latency_ms) -> None:
        pass

    def clear_annotations(self) -> None:
        pass

    def set_status(self, status=None, **kw) -> None:
        pass

    def stream_text(self, text, **kw) -> None:
        pass

    def show_bubble(self, text, **kw) -> None:
        self.bubbles.append((text, kw))

    def show_override_toast(self, text, **kw) -> None:
        pass

    def set_actor(self, actor, *, silent=None, chain_label=None) -> None:
        self.actors.append((actor, bool(silent), chain_label))

    def set_silent(self, silent, *, notify=False) -> None:
        pass

    def set_visible(self, visible) -> None:
        self.visible = bool(visible)
        self.visible_history.append(bool(visible))

    def set_hud_visible(self, visible) -> None:
        self.hud_visible = bool(visible)

    def set_cursor_visible(self, visible) -> None:
        self.cursor_visible = bool(visible)

    def set_callbacks(self, **kw) -> None:
        self.callbacks.update(kw)

    def move_cursor(self, x, y, **kw) -> None:
        pass

    def show_ring(self, x, y, radius=34.0, **kw) -> str:
        return "r1"

    def show_highlight(self, rect, **kw) -> str:
        return "h1"

    def trigger_click(self, *a, **kw) -> None:
        pass

    def set_dragging(self, dragging: bool) -> None:
        pass

    def dodge_hud_for_point(self, x, y, **kw) -> str:
        return "bottom"

    def dodge_hud_for_rect(self, x1, y1, x2, y2, **kw) -> str:
        return "bottom"

    def set_hud_passthrough_dim(self, active: bool, **kw) -> bool:
        return True

    def restore_hud_focus(self) -> bool:
        return True


class _FakeVoice:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.muted = False

    def speak(self, text: str) -> None:
        self.spoken.append(text)

    def stop_speaking(self) -> None:
        pass

    def mute(self, muted: bool) -> None:
        self.muted = bool(muted)


class AgyDiveBugfixTests(unittest.TestCase):
    def test_rename_and_magic_constant_clean(self) -> None:
        self.assertEqual(DIVE_MAGIC, 0x44495645)
        root = Path(__file__).resolve().parent
        bad_hits: list[str] = []
        for p in root.rglob("*.py"):
            if "__pycache__" in p.parts or p.name == "test_agydive.py":
                continue
            txt = p.read_text(encoding="utf-8")
            for line_no, line in enumerate(txt.splitlines(), 1):
                if "OpenAI Skydive" in line:
                    continue
                for needle in ("SKYD_MAGIC", "0x534B5944", "AgySkydive", "AGY_SKYDIVE_", "agy-phone\\server\\models"):
                    if needle in line:
                        bad_hits.append(f"{p.name}:{line_no}: {needle}")
        self.assertEqual(bad_hits, [], f"Leftover old references: {bad_hits}")

    def test_esc_stops_during_thinking_but_mouse_move_waits_for_arm(self) -> None:
        guard = UserOverrideGuard(esc_stops=True)
        # Idle: neither Esc nor mouse triggers
        self.assertIsNone(guard.evaluate_key_event(0x0100, 0x1B, 0, 0, ctrl_down=False, shift_down=False))
        self.assertIsNone(guard.evaluate_mouse_event(0x0200, 900, 900, 0, 0))
        # Thinking (turn_active=True, armed=False): Esc triggers, mouse move does NOT!
        guard.set_turn_active(True)
        self.assertEqual(
            guard.evaluate_key_event(0x0100, 0x1B, 0, 0, ctrl_down=False, shift_down=False),
            "esc",
        )
        self.assertIsNone(guard.evaluate_mouse_event(0x0200, 900, 900, 0, 0))
        # Acting (armed=True): both Esc and mouse move trigger
        guard.arm()
        guard.reset_anchor((100, 100))
        self.assertEqual(guard.evaluate_mouse_event(0x0200, 300, 300, 0, 0), "mouse_move")
        self.assertEqual(
            guard.evaluate_key_event(0x0100, 0x1B, 0, 0, ctrl_down=False, shift_down=False),
            "esc",
        )
        # Stop clears both
        guard.stop()
        self.assertFalse(guard.is_armed)
        self.assertFalse(guard.is_turn_active)

    def test_false_voice_partial_does_not_burn_max_steps(self) -> None:
        hit_first = threading.Event()
        be = _ScriptedBackend(
            ["SAY Пауза\nDONE\n", "SAY Готово после шума\nDONE\n"],
            pause_on_first=hit_first,
        )
        eng = _MockEngine()
        ov = _SpyOverlay()
        cfg = AppConfig(mode="guide", max_steps=1, voice_enabled=False, overlay_enabled=False, fast_path_enabled=False)
        app = AgyDiveApp(cfg, engine=eng, overlay=ov, backend=be)

        # Trigger false >=2-char partial once the first call starts, with NO final text arriving
        def _inject_noise() -> None:
            if hit_first.wait(1.0):
                app._on_voice_partial("э?")

        t = threading.Thread(target=_inject_noise, daemon=True)
        t.start()
        metrics = app.run_turn("Покажи панель задач", mode="guide")
        t.join(timeout=1.0)
        self.assertIsNotNone(metrics)
        self.assertEqual(be.calls, 2, "Should retry step 0 without burning max_steps=1!")
        self.assertIn("Готово", app.last_say)

    def test_desktop_fuzzy_threshold_tightened(self) -> None:
        items = [
            DesktopItem("Telegram.lnk", "Telegram", r"C:\Desktop\Telegram.lnk", False, True, ".lnk", "user"),
            DesktopItem("Blender.lnk", "Blender", r"C:\Desktop\Blender.lnk", False, True, ".lnk", "user"),
        ]
        # Exact/prefix still works
        self.assertIsNotNone(resolve_desktop_item("telegram", items=items))
        self.assertIsNotNone(resolve_desktop_item("telegr", items=items))
        # Weak ~0.60 similarity must NOT launch random shortcut!
        self.assertIsNone(resolve_desktop_item("okno", items=items))
        self.assertIsNone(resolve_desktop_item("taler", items=items))
        self.assertIsNone(resolve_desktop_item("banger", items=items))

    def test_safety_gate_risky_keywords_cover_drag_launch_and_hold_shapes(self) -> None:
        gate = SafetyGate(mode="auto")
        for line in (
            "DRAG 100 100 300 300",
            "LAUNCH notepad.exe",
            "CIRCLE 500 500 80",
            "PATH 100 100 200 200 300 300",
        ):
            act = parse_dsl_line(line)
            self.assertIsNotNone(act)
            dec = gate.evaluate(act, active_window_title="Checkout", last_say="Оплатить заказ")
            self.assertFalse(dec.allowed, f"{line} should require confirm on Checkout/Оплатить")
            self.assertTrue(dec.needs_confirm)
        # Non-holding CIRCLE move remains allowed in auto/guide
        act_move = parse_dsl_line("CIRCLE 500 500 80 move")
        self.assertTrue(gate.evaluate(act_move, active_window_title="Checkout", last_say="Оплатить").allowed)

    def test_dsl_strips_backtick_self_correction_leaks(self) -> None:
        parsed = []
        p = StreamingDSLParser(on_action=parsed.append)
        p.feed("SAY Убираю букву\n")
        p.feed("ставлю? No, just `KEY BackSpace`. Let's output only DSL.\n")
        p.feed("`KEY BackSpace`\n")
        p.feed("DONE\n")
        p.flush()
        verbs = [a.verb for a in parsed]
        self.assertEqual(verbs, ["SAY", "KEY", "DONE"])
        self.assertEqual(parsed[1].text, "backspace")

    def test_fast_path_receives_foreground_window_fn(self) -> None:
        seen = {"fg_called": 0, "max_called": 0}

        @dataclass
        class _Win:
            hwnd: int = 42

        bridge = _InputBridge(
            get_foreground_window=lambda: (seen.__setitem__("fg_called", seen["fg_called"] + 1) or _Win()),
            window_action=lambda action, hwnd: (seen.__setitem__("max_called", seen["max_called"] + 1) or {"ok": True}),
        )
        cfg = AppConfig(mode="auto", voice_enabled=False, overlay_enabled=False, fast_path_enabled=True)
        app = AgyDiveApp(cfg, engine=_MockEngine(), backend=_ScriptedBackend([]), input_bridge=bridge)
        m = app.run_turn("разверни окно", mode="auto")
        self.assertIsNotNone(m)
        self.assertEqual(m.model, "fast-path")
        self.assertEqual(seen["fg_called"], 1)
        self.assertEqual(seen["max_called"], 1)


class AgyDiveControllerAndOverlayTests(unittest.TestCase):
    def test_controller_run_task_identity_and_events(self) -> None:
        from core.events import EventBus as CoreEventBus
        from core.identity import IdentityTracker

        bus = CoreEventBus()
        identity = IdentityTracker(event_bus=bus, initial_actor="nevada", silent=True)
        seen_events: list[tuple[str, dict]] = []
        bus.subscribe(lambda topic, payload: seen_events.append((topic, payload)))

        ov = _SpyOverlay()
        voice = _FakeVoice()
        be = _ScriptedBackend(["SAY Панель внизу экрана\nPOINT 500 980 Панель\nDONE\n"])
        ctrl = AgyDiveController(
            DiveConfig(model="gemini-helium-low", tts_enabled=True, silent=False, fast_path_enabled=False),
            event_bus=bus,
            identity=identity,
            voice=voice,
            overlay_enabled=True,
            backend=be,
            engine=_MockEngine(),
            overlay=ov,
        )
        ctrl.start()
        try:
            res = ctrl.run_task(
                "Покажи панель задач",
                mode="guide",
                silent=True,
                source="phone",
                parent="nevada",
                wait=True,
            )
            self.assertIsInstance(res, dict)
            self.assertTrue(res["ok"])
            self.assertEqual(res["actor"], "agydive")
            self.assertEqual(res["parent"], "nevada")
            self.assertTrue(res["silent"])
            self.assertEqual(res["steps"], 1)
            self.assertIn("Панель", res["summary"])
            self.assertIsNotNone(res["screenshot_b64"])
            # Silent mode guarantees ZERO TTS playback!
            self.assertEqual(voice.spoken, [])
            # Identity must be restored back to NEVADA after task ends!
            self.assertEqual(identity.snapshot()["actor"], "nevada")
            # Events emitted onto core EventBus
            topics = {t for t, _ in seen_events}
            self.assertIn("identity.changed", topics)
            self.assertIn("agydive.step", topics)
            self.assertIn("agydive.say", topics)
            self.assertIn("agydive.screenshot", topics)
            # External bubble API works even while idle
            ctrl.show_bubble("Готово, без звука.", actor="nevada", duration_s=3.5)
            self.assertEqual(ov.bubbles[-1][0], "Готово, без звука.")
            self.assertEqual(ov.bubbles[-1][1]["actor"], "nevada")
            # HUD callbacks wired cleanly
            submitted: list[str] = []
            ctrl.set_hud_callbacks(on_submit=submitted.append)
            ctrl.app._on_hud_submit("привет из HUD")
            self.assertEqual(submitted, ["привет из HUD"])
        finally:
            ctrl.stop()

    def test_unified_actor_overlay_renders_all_identities_and_silent_btn(self) -> None:
        self.assertEqual(resolve_actor_style("antigravity")[1], ACTOR_COLORS["antigravity"])
        self.assertEqual(resolve_actor_style("nevada", silent=False)[1], ACTOR_COLORS["nevada"])
        self.assertEqual(resolve_actor_style("nevada", silent=True)[1], ACTOR_COLORS["nevada_silent"])
        self.assertEqual(resolve_actor_style("agydive")[1], ACTOR_COLORS["agydive"])
        lbl, col = resolve_actor_style("agydive", chain_label="AGYQUICKTASK → AGYDIVE")
        self.assertEqual(lbl, "AGYQUICKTASK → AGYDIVE")
        self.assertEqual(col, ACTOR_COLORS["agydive"])

        for actor, silent, chain in (
            ("antigravity", False, None),
            ("nevada", False, None),
            ("nevada", True, "AGYQUICKTASK"),
            ("agydive", True, "AGYQUICKTASK → AGYDIVE"),
        ):
            hud = render_hud_bar(
                scale=1.5,
                actor=actor,
                silent=silent,
                chain_label=chain,
                model_label="helium-low",
                latency_ms=1450,
            )
            self.assertEqual(hud.image.mode, "RGBA")
            # Verify silent_btn and actor_badge do not overlap mode_pill / input_box
            self.assertLessEqual(hud.hits.actor_badge[2], hud.hits.mode_pill[0])
            self.assertLessEqual(hud.hits.mic_btn[2], hud.hits.silent_btn[0])
            self.assertLessEqual(hud.hits.silent_btn[2], hud.hits.input_box[0])
            self.assertLessEqual(hud.hits.input_box[2], hud.hits.stop_btn[0])

            bubble = render_bubble(
                "Тест сообщения",
                actor=actor,
                silent=silent,
                chain_label=chain,
                scale=1.5,
            )
            self.assertEqual(bubble.mode, "RGBA")
            self.assertIsNotNone(bubble.getbbox())

    def test_desktop_engine_export(self) -> None:
        self.assertIsNotNone(DesktopEngine)

    def test_overlay_hidden_at_idle_and_autoshows_only_during_run_task(self) -> None:
        from core.events import EventBus as CoreEventBus
        from core.identity import IdentityTracker

        bus = CoreEventBus()
        identity = IdentityTracker(event_bus=bus, initial_actor="nevada", silent=False)
        ov = _SpyOverlay()
        be = _ScriptedBackend(["SAY Готово\nDONE\n"])
        ctrl = AgyDiveController(
            DiveConfig(fast_path_enabled=False),
            event_bus=bus,
            identity=identity,
            overlay_enabled=True,
            backend=be,
            engine=_MockEngine(),
            overlay=ov,
        )
        ctrl._hide_delay_s = 0.08
        ctrl.start()
        try:
            # 1. Hidden on startup!
            self.assertFalse(ov.visible)
            # 2. Switching identity to antigravity / nevada NEVER reveals HUD!
            ctrl.update_identity({"actor": "antigravity", "silent": False})
            ctrl.update_identity({"actor": "nevada", "silent": True})
            self.assertFalse(ov.visible)
            # 3. Running a task reveals HUD+cursor+overlay, then auto-hides shortly after finish!
            ov.visible_history.clear()
            res = ctrl.run_task("Тест скрытия", mode="guide", silent=True, parent="nevada", wait=True)
            self.assertTrue(res["ok"])
            self.assertIn(True, ov.visible_history)
            self.assertTrue(ov.hud_visible)
            time.sleep(0.20)
            self.assertFalse(ov.visible)
            # 4. Pinned visible stays visible after task ends, until unpinned
            ctrl.set_overlay_visible(True)
            self.assertTrue(ov.visible)
            ctrl.run_task("Ещё тест", mode="guide", silent=True, parent="nevada", wait=True)
            time.sleep(0.18)
            self.assertTrue(ov.visible)
            ctrl.set_overlay_visible(False)
            self.assertFalse(ov.visible)
        finally:
            ctrl.stop()

    def test_overlay_controller_defaults_hidden_on_start(self) -> None:
        with OverlayController(OverlayConfig(show_hud=True)) as ov:
            time.sleep(0.12)
            self.assertIsNone(ov.get_hud_rect(), "HUD must stay SW_HIDE at default startup!")


class AgyDiveInputAndDslRegressionTests(unittest.TestCase):
    def test_sendinput_struct_sizes_x64(self) -> None:
        import ctypes
        from agydive.engine import _win32

        self.assertEqual(ctypes.sizeof(_win32.INPUT), 40)
        self.assertEqual(ctypes.sizeof(_win32.MOUSEINPUT), 32)
        self.assertEqual(ctypes.sizeof(_win32.KEYBDINPUT), 24)
        self.assertEqual(ctypes.sizeof(_win32.HARDWAREINPUT), 8)
        self.assertEqual(_win32.INPUT.u.offset, 8)

    def test_dsl_double_click_and_tool_aliases(self) -> None:
        cases = [
            ("DOUBLE_CLICK 500 400", "DCLICK", 500, 400, "double"),
            ("DOUBLE-CLICK (500, 400)", "DCLICK", 500, 400, "double"),
            ("DBLCLICK 500,400", "DCLICK", 500, 400, "double"),
            ("CLICK 500 400 2x", "DCLICK", 500, 400, "double"),
            ("CLICK 500 400 dbl", "DCLICK", 500, 400, "double"),
            ("CLICK 500 400 double_click", "DCLICK", 500, 400, "double"),
            ("CLICK x=500 y=400 2", "DCLICK", 500, 400, "double"),
            ("TCLICK 300 200", "TCLICK", 300, 200, "triple"),
            ("TRIPLE_CLICK 300 200", "TCLICK", 300, 200, "triple"),
            ("CLICK 300 200 3x", "TCLICK", 300, 200, "triple"),
            ("RIGHT_CLICK 120 340", "RCLICK", 120, 340, "right"),
            ("MIDDLE_CLICK 120 340", "CLICK", 120, 340, "middle"),
            ("MCLICK 120 340", "CLICK", 120, 340, "middle"),
        ]
        for line, exp_verb, exp_x, exp_y, exp_btn in cases:
            act = parse_dsl_line(line)
            self.assertIsNotNone(act, f"Failed to parse {line!r}")
            self.assertEqual((act.verb, act.x, act.y, act.button), (exp_verb, exp_x, exp_y, exp_btn), line)

        self.assertEqual(parse_dsl_line("HOTKEY ctrl+c").verb, "KEY")
        self.assertEqual(parse_dsl_line("KEY_PRESS arrowdown").text, "down")
        self.assertEqual(parse_dsl_line("TYPE_TEXT Привет мир").text, "Привет мир")
        self.assertEqual(parse_dsl_line("WAIT 0.5s").delta, 500)
        self.assertEqual(parse_dsl_line("WAIT 250ms").delta, 250)
        self.assertEqual(parse_dsl_line("SCROLL down 5").delta, -5)
        self.assertEqual(parse_dsl_line("SCROLL up").delta, 3)
        s_xy = parse_dsl_line("SCROLL 500 400 down 7")
        self.assertEqual((s_xy.verb, s_xy.x, s_xy.y, s_xy.delta), ("SCROLL", 500, 400, -7))
        self.assertEqual(parse_dsl_line("DONE.").verb, "DONE")
        self.assertEqual(parse_dsl_line("SAY: Открываю папку").text, "Открываю папку")

        parsed = []
        p = StreamingDSLParser(on_action=parsed.append)
        p.feed("SAY Открываю | DOUBLE_CLICK 500 400 | DONE\n")
        p.flush()
        self.assertEqual([a.verb for a in parsed], ["SAY", "DCLICK", "DONE"])

    def test_orchestrator_catches_input_exceptions_and_uipi_errors(self) -> None:
        from agydive.engine import input_ctl

        seen_prompts: list[str] = []

        class _CapturePromptBackend:
            name = "acp"
            needs_system_prompt = False
            supports_system_prompt_provider = False

            def __init__(self) -> None:
                self.calls = 0

            def start(self) -> None:
                pass

            def set_model(self, model_id: str) -> None:
                pass

            def cancel(self) -> None:
                pass

            def close(self) -> None:
                pass

            def prompt_stream(self, prompt_text, **kw):
                seen_prompts.append(prompt_text)
                self.calls += 1
                if self.calls == 1:
                    txt = "SAY Пробую\nKEY ctrl+badkey\n"
                elif self.calls == 2:
                    txt = "SAY Тройной клик\nTCLICK 500 500\nDONE\n"
                else:
                    txt = "DONE\n"
                cb = kw.get("on_chunk")
                if cb:
                    cb(txt)
                return BackendTurnResult(txt, 5.0, 10.0, "mock", "acp", cancelled=False)

        tclicks: list[tuple[int, int]] = []
        bridge = _InputBridge(
            hotkey=lambda combo: (_ for _ in ()).throw(ValueError(f"Unknown key token: {combo}")),
            triple_click=lambda x, y, **kw: tclicks.append((x, y)),
        )
        cfg = AppConfig(mode="auto", max_steps=3, voice_enabled=False, overlay_enabled=False, fast_path_enabled=False, cursor_glide_ms=0, settle_delay_ms=0)
        app = AgyDiveApp(cfg, engine=_MockEngine(), backend=_CapturePromptBackend(), input_bridge=bridge)
        m = app.run_turn("Проверь ошибки ввода", mode="auto")
        self.assertIsNotNone(m)
        self.assertEqual(len(tclicks), 1)
        self.assertGreaterEqual(len(seen_prompts), 2)
        self.assertIn("Unknown key token", seen_prompts[1])

        # UIPI SendInput error must NOT be treated as successful DCLICK!
        def _fake_uipi_dclick(x, y, **kw):
            input_ctl._record_input_error(0, 1, 5)
            return (x, y)

        be2 = _ScriptedBackend(["SAY Открываю\nDCLICK 500 500\nDONE\n"])
        bridge2 = _InputBridge(double_click=_fake_uipi_dclick)
        app2 = AgyDiveApp(cfg, engine=_MockEngine(), backend=be2, input_bridge=bridge2)
        m2 = app2.run_turn("Открой окно", mode="auto")
        input_ctl.clear_last_input_error()
        self.assertIsNotNone(m2)
        self.assertEqual(m2.actions_executed, 0)

    def test_fast_path_handles_audio_oserror_and_desktop_guard(self) -> None:
        from agydive.agent.fast_path import try_fast_path

        class _BrokenAudio:
            def set_mute(self, mute: bool) -> None:
                raise OSError("No audio endpoint")

        class _BrokenEng:
            audio = _BrokenAudio()

        res = try_fast_path("выключи звук", engine=_BrokenEng(), safety=SafetyGate(mode="auto"))
        self.assertTrue(res.handled)
        self.assertIn("Аудиоустройство", res.blocked_reason)

        @dataclass
        class _DesktopWin:
            hwnd: int = 999
            title: str = "Program Manager"

        res2 = try_fast_path(
            "разверни окно",
            engine=_MockEngine(),
            safety=SafetyGate(mode="auto"),
            foreground_window_fn=lambda: _DesktopWin(),
        )
        self.assertFalse(res2.handled)

    def test_non_contiguous_downscale_and_url_shortcut(self) -> None:
        import numpy as np
        from agydive.engine.capture import _fast_downscale_to_pil

        full = np.full((200, 300, 4), 120, dtype=np.uint8)
        non_contig = full[10:110, 20:170, :]
        self.assertFalse(non_contig.flags.c_contiguous)
        img = _fast_downscale_to_pil(non_contig, 150, 100)
        self.assertEqual(img.size, (150, 100))

    def test_facade_confirmation_handled_returns_ok(self) -> None:
        be = _ScriptedBackend(["ASK Удалить файл?\n"])
        ctrl = AgyDiveController(
            DiveConfig(fast_path_enabled=False, cursor_glide_ms=0, settle_delay_ms=0),
            backend=be,
            engine=_MockEngine(),
            overlay=_SpyOverlay(),
        )
        ctrl.start()
        try:
            r1 = ctrl.run_task("Удали", mode="auto", wait=True)
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["stopped_reason"], "needs_confirmation")
            r2 = ctrl.run_task("нет", mode="auto", wait=True)
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["stopped_reason"], "confirmation_handled")
            self.assertIn("Отменено", r2["summary"])
        finally:
            ctrl.stop()

    def test_facade_hides_raw_voice_stt_in_identity_task(self) -> None:
        from core.events import EventBus as CoreEventBus
        from core.identity import IdentityTracker

        bus = CoreEventBus()
        identity = IdentityTracker(event_bus=bus, initial_actor="nevada", silent=False)
        seen_tasks: list[str] = []
        bus.subscribe(lambda topic, payload: seen_tasks.append(str(payload.get("task", ""))) if topic == "identity.changed" else None)

        ov = _SpyOverlay()
        be = _ScriptedBackend(["SAY Готово\nDONE\n"])
        ctrl = AgyDiveController(
            DiveConfig(fast_path_enabled=False, cursor_glide_ms=0, settle_delay_ms=0),
            event_bus=bus,
            identity=identity,
            backend=be,
            engine=_MockEngine(),
            overlay=ov,
        )
        ctrl.start()
        try:
            ctrl.run_task("опечатка с микрофона", mode="guide", source="voice", parent="nevada", wait=True)
            ctrl.enter_session(mode="guide", initial_goal="ещё опечатка", source="voice", parent="nevada")
            self.assertIn("Голосовая команда", seen_tasks)
            for t in seen_tasks:
                self.assertNotIn("опечатка с микрофона", t)
                self.assertNotIn("ещё опечатка", t)
            # Phone source remains untouched!
            ctrl.exit_session("test")
            ctrl.run_task("задача с телефона", mode="guide", source="phone", parent="phone", wait=True)
            self.assertIn("задача с телефона", seen_tasks)
        finally:
            ctrl.stop()

    def test_real_win32_window_input_end_to_end(self) -> None:
        import ctypes
        from ctypes import wintypes
        from agydive.engine import _win32, input_ctl

        _win32.ensure_dpi_aware()
        orig_pos = input_ctl.position()
        old_cb: str | None = None
        try:
            old_cb = input_ctl.clipboard_get()
        except Exception:
            old_cb = None

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class _WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.DefWindowProcW.restype = LRESULT
        u32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
        u32.RegisterClassExW.restype = wintypes.ATOM
        u32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        u32.CreateWindowExW.restype = wintypes.HWND
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.UpdateWindow.argtypes = [wintypes.HWND]
        u32.DestroyWindow.argtypes = [wintypes.HWND]
        u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.SendMessageW.restype = LRESULT
        u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u32.GetMessageW.restype = ctypes.c_int
        u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.PostQuitMessage.argtypes = [ctypes.c_int]
        u32.SetForegroundWindow.argtypes = [wintypes.HWND]
        u32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k32.GetModuleHandleW.restype = wintypes.HMODULE

        events: list[tuple] = []
        WM_DESTROY = 0x0002
        WM_MOUSEMOVE = 0x0200
        WM_LBUTTONDOWN = 0x0201
        WM_LBUTTONUP = 0x0202
        WM_LBUTTONDBLCLK = 0x0203
        WM_RBUTTONDOWN = 0x0204
        WM_RBUTTONUP = 0x0205
        WM_MOUSEWHEEL = 0x020A
        WM_USER_DONE = 0x0401

        @WNDPROC
        def _wndproc(hwnd, msg, wp, lp):
            if msg in (WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONDOWN, WM_RBUTTONUP, WM_MOUSEMOVE):
                x = ctypes.c_short(lp & 0xFFFF).value
                y = ctypes.c_short((lp >> 16) & 0xFFFF).value
                names = {
                    WM_LBUTTONDOWN: "LDOWN",
                    WM_LBUTTONUP: "LUP",
                    WM_LBUTTONDBLCLK: "LDBLCLK",
                    WM_RBUTTONDOWN: "RDOWN",
                    WM_RBUTTONUP: "RUP",
                    WM_MOUSEMOVE: "MOVE",
                }
                events.append((names[msg], x, y))
            elif msg == WM_MOUSEWHEEL:
                events.append(("WHEEL", ctypes.c_short((wp >> 16) & 0xFFFF).value))
            elif msg == WM_USER_DONE:
                u32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                u32.PostQuitMessage(0)
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)

        hinst = k32.GetModuleHandleW(None)
        cls_name = f"AgyDiveTestCls_{int(time.time() * 1000)}_{threading.get_ident()}"
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.style = 0x0008  # CS_DBLCLKS
        wc.lpfnWndProc = _wndproc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        self.assertNotEqual(u32.RegisterClassExW(ctypes.byref(wc)), 0)

        hwnd = u32.CreateWindowExW(
            0x00000008,  # WS_EX_TOPMOST
            cls_name,
            "AgyDiveInputIntegrationTest",
            0x00CF0000,  # WS_OVERLAPPEDWINDOW
            360,
            260,
            460,
            260,
            None,
            None,
            hinst,
            None,
        )
        edit = u32.CreateWindowExW(
            0,
            "EDIT",
            "",
            0x40000000 | 0x10000000 | 0x00800000 | 0x0080,
            20,
            150,
            400,
            30,
            hwnd,
            None,
            hinst,
            None,
        )
        u32.ShowWindow(hwnd, 5)
        u32.UpdateWindow(hwnd)
        u32.SetForegroundWindow(hwnd)

        results: dict[str, object] = {}

        def _drive() -> None:
            try:
                time.sleep(0.15)
                input_ctl.clear_last_input_error()
                pt = wintypes.POINT(120, 60)
                u32.ClientToScreen(hwnd, ctypes.byref(pt))

                # 1. Double click
                input_ctl.double_click(pt.x, pt.y, duration_ms=25)
                time.sleep(0.08)
                results["dbl_count_after_dclick"] = sum(1 for e in events if e[0] == "LDBLCLK")

                # 2. click(..., button="double") alias
                input_ctl.click(pt.x + 40, pt.y, button="double", duration_ms=15)
                time.sleep(0.08)
                results["dbl_count_after_btn_double"] = sum(1 for e in events if e[0] == "LDBLCLK")

                # 3. Single right click
                input_ctl.right_click(pt.x + 80, pt.y, duration_ms=15)
                time.sleep(0.06)

                # 4. Drag across client area
                input_ctl.drag(pt.x, pt.y + 40, pt.x + 140, pt.y + 40, move_duration_ms=15, drag_duration_ms=50)
                time.sleep(0.06)

                # 5. Wheel scroll
                input_ctl.scroll(-3, pt.x, pt.y, duration_ms=10)
                time.sleep(0.06)

                # 6. Focus EDIT + Unicode RU/EN/emoji typing + Ctrl+A + Ctrl+C + Ctrl+V
                ep = wintypes.POINT(100, 165)
                u32.ClientToScreen(hwnd, ctypes.byref(ep))
                input_ctl.click(ep.x, ep.y, duration_ms=15)
                time.sleep(0.06)
                input_ctl.clipboard_set("")
                sample = "Привет мир! Hello 123 🚀"
                input_ctl.type_text(sample)
                time.sleep(0.08)
                buf = ctypes.create_unicode_buffer(512)
                u32.SendMessageW(edit, 0x000D, 512, ctypes.addressof(buf))
                results["edit_typed"] = buf.value

                input_ctl.hotkey("ctrl+a")
                time.sleep(0.05)
                s0 = wintypes.DWORD(0)
                s1 = wintypes.DWORD(0)
                u32.SendMessageW(edit, 0x00B0, ctypes.addressof(s0), ctypes.addressof(s1))
                results["sel_after_ctrl_a"] = (int(s0.value), int(s1.value))

                input_ctl.hotkey("ctrl+c")
                time.sleep(0.08)
                results["clipboard_after_copy"] = input_ctl.clipboard_get()

                input_ctl.hotkey("end")
                time.sleep(0.04)
                input_ctl.hotkey("ctrl+v")
                time.sleep(0.08)
                u32.SendMessageW(edit, 0x000D, 512, ctypes.addressof(buf))
                results["edit_after_paste"] = buf.value
                results["last_input_error"] = input_ctl.last_input_error()
            except Exception as exc:
                results["exc"] = repr(exc)
            finally:
                if old_cb is not None:
                    try:
                        input_ctl.clipboard_set(old_cb)
                    except Exception:
                        pass
                input_ctl.move(orig_pos[0], orig_pos[1], duration_ms=0)
                u32.PostMessageW(hwnd, WM_USER_DONE, 0, 0)

        t = threading.Thread(target=_drive, daemon=True)
        t.start()
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        t.join(timeout=2.0)

        self.assertNotIn("exc", results, results.get("exc"))
        self.assertIsNone(results.get("last_input_error"), results.get("last_input_error"))
        self.assertEqual(results["dbl_count_after_dclick"], 1, f"events={events}")
        self.assertEqual(results["dbl_count_after_btn_double"], 2, f"events={events}")
        self.assertTrue(any(e[0] == "RDOWN" and abs(e[1] - 200) <= 2 for e in events), events)
        self.assertTrue(any(e[0] == "LUP" and abs(e[1] - 260) <= 2 and abs(e[2] - 100) <= 2 for e in events), events)
        self.assertTrue(any(e[0] == "WHEEL" and e[1] == -360 for e in events), events)
        self.assertEqual(results["edit_typed"], "Привет мир! Hello 123 🚀")
        self.assertEqual(results["sel_after_ctrl_a"][0], 0)
        self.assertGreaterEqual(results["sel_after_ctrl_a"][1], 20)
        self.assertEqual(results["clipboard_after_copy"], "Привет мир! Hello 123 🚀")
        self.assertEqual(results["edit_after_paste"], "Привет мир! Hello 123 🚀" * 2)


class AgyDiveTimelapseAndWatchTests(unittest.TestCase):
    @staticmethod
    def _make_jpeg(color: tuple[int, int, int], size: tuple[int, int] = (640, 360)) -> bytes:
        import io
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", size, color).save(buf, format="JPEG", quality=75)
        return buf.getvalue()

    def test_timelapse_badge_sanitization_mp4_gif_and_prune(self) -> None:
        import tempfile
        from agydive.timelapse import (
            TimelapseFrame,
            extract_action_badge,
            extract_target_norm,
            prune_timelapses,
            render_timelapse,
        )

        # Never leak typed text or raw STT words into badge pills.
        self.assertEqual(extract_action_badge("TYPE (24 симв: 'секретный пароль') ok"), "TYPE")
        self.assertEqual(extract_action_badge("CLICK 100 200 ok; DCLICK 450 550 ok"), "DCLICK")
        self.assertEqual(extract_action_badge("опечатка с микрофона"), "STEP")
        self.assertEqual(extract_target_norm("CLICK 100 200 ok; DCLICK 450 550 ok"), (450.0, 550.0))

        frames = [
            TimelapseFrame(self._make_jpeg((30, 50, 90)), step=1, total_steps=3, action_badge="CLICK", target_norm=(250, 300), is_click=True),
            TimelapseFrame(self._make_jpeg((50, 90, 60)), step=2, total_steps=3, action_badge="DCLICK", target_norm=(650, 500), is_click=True),
            TimelapseFrame(self._make_jpeg((80, 60, 40)), step=3, total_steps=3, action_badge="DONE", target_norm=(500, 500), is_click=False),
        ]

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            res_mp4 = render_timelapse(frames, output_dir=out_dir, max_edge=640, fps=24, target_duration_s=3.2, keep_latest=15)
            self.assertIsNotNone(res_mp4)
            assert res_mp4 is not None
            mp4_p = Path(res_mp4["path"])
            self.assertTrue(mp4_p.is_file())
            self.assertGreater(mp4_p.stat().st_size, 1024)
            self.assertEqual(res_mp4["mediaType"], "video/mp4")
            self.assertTrue(res_mp4["url"].startswith("/api/timelapses/dive_"))
            self.assertGreaterEqual(res_mp4["duration_s"], 10.0)
            self.assertLessEqual(res_mp4["duration_s"], 11.5)

            res_gif = render_timelapse(frames[:2], output_dir=out_dir, max_edge=320, fps=12, target_duration_s=3.0, force_gif=True)
            self.assertIsNotNone(res_gif)
            assert res_gif is not None
            self.assertEqual(res_gif["mediaType"], "image/gif")
            self.assertTrue(Path(res_gif["path"]).is_file())

            # Create 18 dummy dive_*.mp4 files and verify pruning keeps newest 15.
            for i in range(18):
                fp = out_dir / f"dive_test_{i:02d}.mp4"
                fp.write_bytes(b"x")
                os_utime = time.time() - (20 - i)
                import os
                os.utime(fp, (os_utime, os_utime))
            removed = prune_timelapses(out_dir, keep_latest=15)
            remaining = [p for p in out_dir.iterdir() if p.name.startswith("dive_") and p.suffix in (".mp4", ".gif")]
            self.assertGreaterEqual(removed, 5)
            self.assertEqual(len(remaining), 15)

    def test_controller_emits_timelapse_event_and_status_fields(self) -> None:
        import tempfile
        from unittest.mock import patch
        from core.events import EventBus as CoreEventBus
        from agydive import timelapse as tl_mod

        real_jpg = self._make_jpeg((40, 80, 120), (640, 360))

        class _RealJpegCap(_MockCapture):
            def capture_full(self, **kwargs):
                return _MockFrame(jpeg_bytes=real_jpg, orig_width=1920, orig_height=1080, width=640, height=360)

        eng = _MockEngine()
        eng.capture = _RealJpegCap()
        bus = CoreEventBus()
        seen_tl: list[dict] = []
        bus.subscribe(lambda topic, payload: seen_tl.append(payload) if topic == "agydive.timelapse" else None)

        be = _ScriptedBackend(["SAY Кликаю\nCLICK 500 500\nDONE\n"])
        ctrl = AgyDiveController(
            DiveConfig(fast_path_enabled=False, cursor_glide_ms=0, settle_delay_ms=0),
            event_bus=bus,
            backend=be,
            engine=eng,
            overlay=_SpyOverlay(),
        )
        ctrl.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                with patch.object(tl_mod, "default_timelapses_dir", return_value=Path(td)):
                    res = ctrl.run_task("Нажми кнопку", mode="auto", wait=True)
                    self.assertTrue(res["ok"])
                    self.assertIsNotNone(res["timelapse_path"])
                    self.assertTrue(Path(res["timelapse_path"]).is_file())
                    self.assertEqual(len(seen_tl), 1)
                    ev = seen_tl[0]
                    for k in ("path", "filename", "url", "mediaType", "duration_s", "steps", "ok", "summary", "actor", "parent", "silent"):
                        self.assertIn(k, ev)
                    self.assertEqual(ev["actor"], "agydive")
                    st = ctrl.status()
                    self.assertIn("watching", st)
                    self.assertFalse(st["watching"])
                    self.assertEqual(st["timelapse_path"], res["timelapse_path"])
        finally:
            ctrl.stop()

    def test_watch_dsl_continuous_survives_done_and_aborts_instantly(self) -> None:
        from agydive.agent.orchestrator import is_continuous_goal

        self.assertEqual(parse_dsl_line("WATCH").verb, "WATCH")
        self.assertEqual(parse_dsl_line("WATCH").delta, 5000)
        self.assertEqual(parse_dsl_line("WATCH 12").delta, 12000)
        self.assertEqual(parse_dsl_line("WATCH 1500ms").delta, 1500)
        self.assertEqual(parse_dsl_line("WATCH 8s").delta, 8000)
        self.assertTrue(SafetyGate(mode="guide").evaluate(parse_dsl_line("WATCH 5")).allowed)

        self.assertTrue(is_continuous_goal("пройти всю игру и ждать новых заданий"))
        self.assertTrue(is_continuous_goal("выполняй все задания по очереди"))
        self.assertTrue(is_continuous_goal("keep going until all quests are done"))
        self.assertFalse(is_continuous_goal("открой Paint"))

        # Sub-task DONE must NOT exit in continuous mode; wakes automatically once screen changes!
        eng = _MockEngine()
        cap_calls = {"n": 0}
        saw_watching: list[bool] = []

        def _cap_full(**kwargs):
            cap_calls["n"] += 1
            # Return unchanged on first watch poll, changed on second poll.
            if cap_calls["n"] <= 2:
                return _MockFrame(changed=False, diff_score=0.0)
            return _MockFrame(changed=True, diff_score=25.0)

        eng.capture.capture_full = _cap_full
        be = _ScriptedBackend([
            "SAY Этап 1 готов\nDONE\n",
            "SAY Вижу новое задание\nCLICK 500 500\nDONE\n",
        ])
        ov = _SpyOverlay()
        orig_set_state = ov.set_state

        def _spy_state(state, status_text=None):
            if state == "watching" and status_text == "Жду следующее задание…":
                saw_watching.append(app.is_watching())
            orig_set_state(state, status_text)

        ov.set_state = _spy_state
        cfg = AppConfig(
            mode="auto",
            max_steps=2,
            continuous_max_steps=2,
            watch_poll_interval_s=0.05,
            watch_timeout_s=2.0,
            watch_settle_s=0.0,
            voice_enabled=False,
            overlay_enabled=False,
            fast_path_enabled=False,
            cursor_glide_ms=0,
            settle_delay_ms=0,
        )
        app = AgyDiveApp(cfg, engine=eng, overlay=ov, backend=be)
        try:
            app.run_turn("пройти всю игру и ждать новых заданий", mode="auto")
            self.assertEqual(be.calls, 2, "Must continue after sub-task DONE when screen changes!")
            self.assertTrue(any(saw_watching), "Should enter watching state with 'Жду следующее задание…'")
            self.assertFalse(app.is_watching())
        finally:
            app.stop()

        # Instant abort during WATCH!
        eng2 = _MockEngine()
        eng2.capture.capture_full = lambda **kw: _MockFrame(changed=False, diff_score=0.0)
        cfg2 = AppConfig(
            mode="auto",
            watch_poll_interval_s=0.5,
            watch_timeout_s=30.0,
            watch_settle_s=0.0,
            voice_enabled=False,
            overlay_enabled=False,
            fast_path_enabled=False,
            cursor_glide_ms=0,
            settle_delay_ms=0,
        )
        be2 = _ScriptedBackend(["SAY Жду\nWATCH 30\n"])
        app2 = AgyDiveApp(cfg2, engine=eng2, overlay=_SpyOverlay(), backend=be2)
        t0 = time.monotonic()
        t = threading.Thread(target=app2.run_turn, args=("жди новых заданий",), kwargs={"mode": "auto"})
        t.start()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not app2.is_watching():
            time.sleep(0.01)
        self.assertTrue(app2.is_watching())
        self.assertEqual(be2.calls, 1, "WATCH must enter watch loop directly without empty-retry or xhigh escalation!")
        app2.cancel_active("test_abort", pause_ui=False)
        t.join(timeout=1.0)
        elapsed = time.monotonic() - t0
        app2.stop()
        self.assertFalse(t.is_alive())
        self.assertLess(elapsed, 0.8)
        self.assertFalse(app2.is_watching())


class AgyDiveAuditRegressionTests(unittest.TestCase):
    def test_critical_5_com_init_once_per_thread_and_balanced_uninit(self) -> None:
        from unittest.mock import patch
        from agydive.engine import _win32

        # Run in fresh thread so TLS starts clean without affecting main thread COM state.
        results: dict[str, object] = {}

        def _worker(fake_hr: int, key: str) -> None:
            init_calls = 0
            uninit_calls = 0
            cleanup_calls = 0

            def _fake_init(_pv, _flags):
                nonlocal init_calls
                init_calls += 1
                return fake_hr

            def _fake_uninit():
                nonlocal uninit_calls
                uninit_calls += 1

            def _cleanup():
                nonlocal cleanup_calls
                cleanup_calls += 1

            with (
                patch.object(_win32.ole32, "CoInitializeEx", side_effect=_fake_init),
                patch.object(_win32.ole32, "CoUninitialize", side_effect=_fake_uninit),
            ):
                ok1 = _win32.ensure_com_initialized()
                _win32.register_com_thread_cleanup(_cleanup)
                ok2 = _win32.ensure_com_initialized()
                ok3 = _win32.ensure_com_initialized()
                _win32.uninitialize_com_thread()
                _win32.uninitialize_com_thread()  # idempotent
            results[key] = (ok1, ok2, ok3, init_calls, uninit_calls, cleanup_calls)

        t1 = threading.Thread(target=_worker, args=(0, "s_ok"))
        t2 = threading.Thread(target=_worker, args=(0x80010106, "sta"))
        t1.start()
        t2.start()
        t1.join(timeout=2.0)
        t2.join(timeout=2.0)

        # S_OK: CoInitializeEx once, cleanup called once, CoUninitialize called once.
        self.assertEqual(results["s_ok"], (True, True, True, 1, 1, 1))
        # RPC_E_CHANGED_MODE (STA): CoInitializeEx once, cleanup called once, NO CoUninitialize.
        self.assertEqual(results["sta"], (True, True, True, 1, 0, 1))

    def test_vtable_cache_and_release_eviction(self) -> None:
        import ctypes
        from agydive.engine import _win32

        calls = {"m3": 0, "rel": 0}
        m3_proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
        rel_proto = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)

        @m3_proto
        def _m3(_self):
            calls["m3"] += 1
            return 42

        @rel_proto
        def _rel(_self):
            calls["rel"] += 1
            return 0

        vtbl = (ctypes.c_void_p * 4)(0, 0, ctypes.cast(_rel, ctypes.c_void_p), ctypes.cast(_m3, ctypes.c_void_p))
        vtbl_ptr = ctypes.c_void_p(ctypes.addressof(vtbl))
        obj = ctypes.c_void_p(ctypes.addressof(vtbl_ptr))
        ptr_key = int(obj.value)

        self.assertEqual(_win32.com_vcall(obj, 3, ctypes.c_long, []), 42)
        fn1 = _win32._vtable_cache[ptr_key][(3, ctypes.c_long, ())]
        self.assertEqual(_win32.com_vcall(obj, 3, ctypes.c_long, []), 42)
        fn2 = _win32._vtable_cache[ptr_key][(3, ctypes.c_long, ())]
        self.assertIs(fn1, fn2)
        self.assertEqual(calls["m3"], 2)

        _win32.com_release(obj)
        self.assertEqual(calls["rel"], 1)
        self.assertNotIn(ptr_key, _win32._vtable_cache)

    def test_critical_6_override_guard_stop_race_and_self_join(self) -> None:
        from unittest.mock import patch
        from agydive.engine import input_ctl

        guard = UserOverrideGuard(enable_keyboard_hook=True)
        install_attempts = {"n": 0}
        unhook_attempts = {"n": 0}
        getmsg_calls = {"n": 0}
        entered_thread = threading.Event()
        release_thread = threading.Event()

        def _fake_get_tid():
            entered_thread.set()
            release_thread.wait(timeout=1.0)
            return 12345

        def _fake_set_hook(*_args):
            install_attempts["n"] += 1
            return 999

        def _fake_unhook(_h):
            unhook_attempts["n"] += 1
            return 1

        def _fake_get_msg(*_args):
            getmsg_calls["n"] += 1
            return 0

        with (
            patch.object(input_ctl.kernel32, "GetCurrentThreadId", side_effect=_fake_get_tid),
            patch.object(input_ctl._user32_err, "SetWindowsHookExW", side_effect=_fake_set_hook),
            patch.object(input_ctl.user32, "UnhookWindowsHookEx", side_effect=_fake_unhook),
            patch.object(input_ctl.user32, "GetMessageW", side_effect=_fake_get_msg),
            patch.object(input_ctl.user32, "PostThreadMessageW", return_value=1),
        ):
            # Simulate stop() arriving before _thread_main reaches hook installation.
            guard._stop_event.clear()
            t = threading.Thread(target=guard._thread_main, daemon=True)
            t.start()
            self.assertTrue(entered_thread.wait(timeout=1.0))
            guard.stop(timeout=0.2)
            release_thread.set()
            t.join(timeout=1.0)
            self.assertFalse(t.is_alive())
            self.assertFalse(guard.is_running)
            self.assertEqual(install_attempts["n"], 0, "Must NOT install hooks after stop()")
            self.assertEqual(getmsg_calls["n"], 0, "Must NOT enter GetMessageW after stop()")

        # Self-join guard: calling guard.stop() from inside callback thread must not raise RuntimeError.
        err_box: list[BaseException] = []
        done = threading.Event()

        def _self_stopping_cb(_reason, _info):
            try:
                guard2.stop(timeout=0.3)
            except BaseException as exc:
                err_box.append(exc)
            finally:
                done.set()

        guard2 = UserOverrideGuard(on_override=_self_stopping_cb, enable_keyboard_hook=False)
        with (
            patch.object(input_ctl.kernel32, "GetCurrentThreadId", return_value=54321),
            patch.object(input_ctl._user32_err, "SetWindowsHookExW", return_value=777),
            patch.object(input_ctl.user32, "UnhookWindowsHookEx", return_value=1),
            patch.object(input_ctl.user32, "GetMessageW", side_effect=lambda *_: (time.sleep(0.02), 1)[1] if guard2.is_running else 0),
            patch.object(input_ctl.user32, "PostThreadMessageW", return_value=1),
        ):
            self.assertTrue(guard2.start())
            guard2._enqueue_callback(_self_stopping_cb, "mouse_click", {})
            self.assertTrue(done.wait(timeout=1.5))
            self.assertEqual(err_box, [])
            self.assertFalse(guard2.is_running)

    def test_input_combo_plus_drag_validation_and_surrogates(self) -> None:
        from unittest.mock import patch
        from agydive.engine import input_ctl

        self.assertEqual(input_ctl._parse_combo("+"), [0xBB])
        self.assertEqual(input_ctl._parse_combo("ctrl++"), [0x11, 0xBB])
        self.assertEqual(input_ctl._parse_combo("ctrl + shift + +"), [0x11, 0x10, 0xBB])
        with self.assertRaises(ValueError):
            input_ctl._parse_combo("ctrl+")
        with self.assertRaises(ValueError):
            input_ctl._parse_combo("ctrl++c")

        # drag_path must validate button BEFORE moving cursor
        with patch.object(input_ctl, "move") as mock_move:
            with self.assertRaises(ValueError):
                input_ctl.drag_path([(10, 10), (20, 20)], button="bogus")  # type: ignore[arg-type]
            mock_move.assert_not_called()

        # type_text must skip lone UTF-16 surrogates and abort immediately on UIPI err=5
        sent_batches: list[int] = []

        def _fake_send(items):
            sent_batches.append(len(items))
            return (len(items), 0)

        with patch.object(input_ctl, "_send_inputs_ex", side_effect=_fake_send):
            input_ctl.type_text("A\ud83dB")
        self.assertTrue(sent_batches)

        uipi_batches: list[int] = []

        def _fake_uipi(items):
            uipi_batches.append(len(items))
            return (0, 5)

        with (
            patch.object(input_ctl, "_send_inputs_ex", side_effect=_fake_uipi),
            patch.object(input_ctl.time, "sleep") as mock_sleep,
        ):
            input_ctl.type_text("ABCD", delay_ms=10)
        self.assertEqual(len(uipi_batches), 1, "Should stop sending batches immediately on UIPI err=5")
        mock_sleep.assert_not_called()

        # last_override returns a copy
        g = UserOverrideGuard()
        with g._lock:
            g._last_override = {"reason": "mouse_click", "x": 10, "y": 20}
        snap = g.last_override
        assert snap is not None
        snap["x"] = 999
        self.assertEqual(g.last_override["x"], 10)  # type: ignore[index]

    def test_capture_dxgi_skip_bounds_retry_timer_and_black_backoff(self) -> None:
        from unittest.mock import patch
        import numpy as np
        from agydive.engine.capture import ScreenCapture, compute_frame_signature

        cap = ScreenCapture(backend="gdi", max_edge=640)
        try:
            # Signature should span edges on odd dimensions (e.g. 1366x768)
            odd = np.zeros((768, 1366, 4), dtype=np.uint8)
            odd[:, -1, :] = 255  # rightmost edge
            sig, h = compute_frame_signature(odd)
            self.assertEqual(sig.shape, (36, 64))
            self.assertGreater(int(sig[:, -1].max()), 0)
            self.assertIsInstance(h, int)

            # DXGI secondary-monitor skip & black-frame backoff
            class _FakeDxgi:
                def __init__(self):
                    self._last_buf = np.zeros((100, 100, 4), dtype=np.uint8)
                    self.grabs = 0
                    self.bounds = (0, 0, 100, 100)

                def init(self):
                    return False

                def grab(self, timeout_ms=8):
                    self.grabs += 1
                    return "ok", np.zeros((100, 100, 4), dtype=np.uint8), 0, 0

                def close(self):
                    pass

            fake_dx = _FakeDxgi()
            cap.backend_pref = "auto"
            cap._dxgi = fake_dx  # type: ignore[assignment]
            cap._dxgi_ready = True
            cap._gdi.grab = lambda l, t, w, h: np.full((h, w, 4), 80, dtype=np.uint8)  # type: ignore[method-assign]

            # Request outside (0,0,100,100) must skip DXGI grab entirely
            cap._capture_rect(
                left=200, top=0, width=100, height=100, max_edge=None, quality=75,
                cursor_x=250, cursor_y=50, fg_hwnd=0, fg_title="", skip_encode_if_unchanged=False, force_gdi=False,
            )
            self.assertEqual(fake_dx.grabs, 0)

            # 3 consecutive black frames inside bounds must back off DXGI with retry_after > 0
            for _ in range(3):
                cap._capture_rect(
                    left=0, top=0, width=100, height=100, max_edge=None, quality=75,
                    cursor_x=50, cursor_y=50, fg_hwnd=0, fg_title="", skip_encode_if_unchanged=False, force_gdi=False,
                )
            self.assertFalse(cap._dxgi_ready)
            self.assertGreater(cap._dxgi_retry_after, 0.0)

            # reset_diff clears _last_jpeg_params
            cap.reset_diff()
            self.assertIsNone(cap._last_jpeg_params)

            # Transient lost failure when _try_init_dxgi returns False must schedule retry_after
            cap._dxgi_ready = True
            cap._dxgi_failures = 0
            cap._dxgi_retry_after = 0.0
            fake_dx.grab = lambda timeout_ms=8: ("lost", None, 0, 0)  # type: ignore[method-assign]
            with patch.object(cap, "_try_init_dxgi", return_value=False):
                cap._capture_rect(
                    left=0, top=0, width=100, height=100, max_edge=None, quality=75,
                    cursor_x=50, cursor_y=50, fg_hwnd=0, fg_title="", skip_encode_if_unchanged=False, force_gdi=False,
                )
            self.assertGreater(cap._dxgi_retry_after, 0.0)
        finally:
            cap.close()

    def test_open_path_uri_allowlist_explorer_regex_and_cwd_shadow(self) -> None:
        import os
        import tempfile
        from unittest.mock import patch
        from agydive.engine import windows_audio as wa

        # Unbalanced quote must NOT match _EXPLORER_CMD_RE
        self.assertIsNone(wa._EXPLORER_CMD_RE.match('explorer" C:\\foo'))
        self.assertIsNotNone(wa._EXPLORER_CMD_RE.match('"explorer.exe" C:\\foo'))

        # Dangerous URI schemes and explorer switch injection must be blocked
        for bad in (
            "file:///C:/Windows/System32/cmd.exe",
            "ms-msdt:/id PCWDiagnostic",
            "javascript:alert(1)",
            "shell:Downloads /root,C:\\",
        ):
            res = wa.open_path_verified(bad)
            self.assertFalse(res["ok"], f"{bad!r} must be blocked")
            self.assertEqual(res["kind"], "blocked_uri")

        res_launch = wa.launch("ms-msdt:/id PCWDiagnostic")
        self.assertFalse(res_launch["ok"])

        # Bare CWD filename must NOT shadow PATH/App Paths lookup
        with tempfile.TemporaryDirectory() as td:
            shadow = Path(td) / "chrome"
            shadow.write_text("fake", encoding="utf-8")
            old_cwd = os.getcwd()
            try:
                os.chdir(td)
                with (
                    patch.object(wa, "resolve_desktop_item", return_value=None),
                    patch.object(wa.shutil, "which", return_value=r"C:\Program Files\Chrome\chrome.exe"),
                    patch.object(wa.shell32, "ShellExecuteW", return_value=42),
                ):
                    r = wa.open_path_verified("chrome")
                self.assertTrue(r["ok"])
                self.assertEqual(r["kind"], "exe")
                self.assertEqual(r["target"], r"C:\Program Files\Chrome\chrome.exe")
            finally:
                os.chdir(old_cwd)

    def test_renderer_wrap_truncation_toast_and_theme_switch(self) -> None:
        from agydive.overlay.renderer import CursorSpriteRenderer, render_hud_bar, wrap_compact_text
        from agydive.overlay.theme import ACTION_COLORS, DIVE_THEME, MODE_COLORS, STATE_SECONDARY_COLORS, load_font, set_overlay_theme

        font = load_font("semibold", 16)
        # Exact overflow across 3 lines must ellipsize
        lines = wrap_compact_text("ab\ncd\nef\ng", font, max_width_px=200, max_lines=3)
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[-1].endswith("…"))

        # Huge single word truncated to max_lines=1 must not emit extra lines
        lines2 = wrap_compact_text("X" * 200 + " trailing word", font, max_width_px=120, max_lines=1)
        self.assertEqual(len(lines2), 1)
        self.assertTrue(lines2[0].endswith("…"))

        # Huge paste + long toast must render fast without clipping or freezing
        t0 = time.perf_counter()
        hud = render_hud_bar(
            scale=1.0,
            input_text="Привет мир " * 200,
            input_focused=True,
            caret_pos=500,
            caret_on=True,
            override_toast="Очень длинное уведомление о перехвате управления " * 5,
            override_alpha=1.0,
        )
        self.assertLess(time.perf_counter() - t0, 1.0)
        self.assertIsNotNone(hud.image.getbbox())

        # Theme switch must update secondary maps and rebuild cursor sprite cache
        orig = set_overlay_theme("agy")
        try:
            r = CursorSpriteRenderer(scale=1.0)
            old_arrow = r._base_arrow
            old_ver = r._theme_version
            self.assertEqual(set_overlay_theme("agystorm"), "agystorm")
            self.assertEqual(DIVE_THEME.cursor_stroke_inner, (122, 20, 255, 235))
            self.assertEqual(STATE_SECONDARY_COLORS[next(iter(STATE_SECONDARY_COLORS))], DIVE_THEME.indigo)
            self.assertEqual(MODE_COLORS[next(iter(MODE_COLORS))], DIVE_THEME.cyan)
            self.assertEqual(ACTION_COLORS["CLICK"], DIVE_THEME.cyan)
            r.render(next(iter(STATE_SECONDARY_COLORS)), 0.1)
            self.assertNotEqual(r._theme_version, old_ver)
            self.assertIsNot(r._base_arrow, old_arrow)
        finally:
            set_overlay_theme(orig)

    def test_layered_dib_bucketing_helper(self) -> None:
        from agydive.overlay.win32_layered import _round_dib_dim

        self.assertEqual(_round_dib_dim(1), 64)
        self.assertEqual(_round_dib_dim(65), 128)
        self.assertEqual(_round_dib_dim(511), 512)
        self.assertEqual(_round_dib_dim(513), 640)


if __name__ == "__main__":
    unittest.main(verbosity=2)
