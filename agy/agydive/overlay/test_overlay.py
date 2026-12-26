"""Smoke & unit tests for the AgyDive overlay subsystem."""

from __future__ import annotations

import math
import time
import unittest

import numpy as np
from PIL import ImageGrab

from agydive.overlay import (
    CursorState,
    OverlayConfig,
    OverlayController,
    OverlayMode,
    get_window_click_through,
    get_window_exclude_from_capture,
    place_bubble_rect,
)
from agydive.overlay.hud_window import HudBarWindow
from agydive.overlay.renderer import (
    TRAIL_MAX_POINTS,
    TRAIL_TTL_GLIDE_S,
    AnnotationItem,
    ClickRipple,
    CursorSpriteRenderer,
    TrailPoint,
    render_annotations_and_effects,
    render_bubble,
    render_hud_bar,
    wrap_compact_text,
)
from agydive.overlay.theme import DIVE_THEME, latency_color, load_font
from agydive.overlay.win32_layered import WM_LBUTTONDOWN, _hwnd_handlers, user32


class OverlayGeometryTests(unittest.TestCase):
    def test_bubble_clamps_inside_all_screen_edges(self) -> None:
        work = (0, 0, 1920, 1080)
        bsize = (320, 110)
        for ax, ay in [(0, 0), (1919, 0), (0, 1079), (1919, 1079), (960, 540)]:
            x, y = place_bubble_rect((ax, ay), bsize, work, scale=1.0)
            self.assertGreaterEqual(x, work[0])
            self.assertGreaterEqual(y, work[1])
            self.assertLessEqual(x + bsize[0], work[2])
            self.assertLessEqual(y + bsize[1], work[3])

    def test_bubble_avoids_target_rect(self) -> None:
        work = (0, 0, 1920, 1080)
        bsize = (300, 100)
        anchor = (600, 500)
        avoid = (615, 515, 960, 680)  # blocks default bottom-right quadrant
        x, y = place_bubble_rect(anchor, bsize, work, scale=1.0, avoid_rects=(avoid,))
        cand = (x, y, x + bsize[0], y + bsize[1])
        ix = max(0, min(cand[2], avoid[2]) - max(cand[0], avoid[0]))
        iy = max(0, min(cand[3], avoid[3]) - max(cand[1], avoid[1]))
        self.assertEqual(ix * iy, 0, "Bubble should pick another quadrant rather than overlap target")

    def test_russian_text_wrapping_max_3_lines(self) -> None:
        font = load_font("semibold", 20)
        text = "Открываю настройки системы, перехожу в раздел оформления и аккуратно включаю тёмную тему для всего окна прямо сейчас."
        lines = wrap_compact_text(text, font, max_width_px=260, max_lines=3)
        self.assertGreaterEqual(len(lines), 1)
        self.assertLessEqual(len(lines), 3)
        self.assertTrue(lines[-1].endswith("…"))


class OverlayRenderTests(unittest.TestCase):
    def test_cursor_all_states_render(self) -> None:
        renderer = CursorSpriteRenderer(scale=1.5)
        for st in CursorState:
            img = renderer.render(st, t=0.42)
            self.assertEqual(img.mode, "RGBA")
            self.assertEqual(img.size[0], renderer.size)
            self.assertGreater(img.getbbox()[2], img.getbbox()[0])

    def test_bubble_and_hud_render(self) -> None:
        b = render_bubble(
            "Готово — открыл тёмную тему!",
            status="Кликаю…",
            action="CLICK",
            latency_ms=280,
            state=CursorState.ACTING,
            streaming=True,
            scale=1.5,
        )
        self.assertEqual(b.mode, "RGBA")
        self.assertIsNotNone(b.getbbox())

        hud = render_hud_bar(
            scale=1.5,
            mode=OverlayMode.GUIDE,
            input_text="Где тёмная тема?",
            input_focused=True,
            caret_pos=16,
            caret_on=True,
            mic_active=True,
            mic_level=0.75,
            model_label="Gemini",
            latency_ms=280,
            override_toast="User override — пауза",
            override_alpha=1.0,
            now=1.2,
        )
        self.assertEqual(hud.image.mode, "RGBA")
        self.assertGreater(hud.hits.input_box[2], hud.hits.input_box[0])

    def test_chain_badge_keeps_rightmost_actor_and_bubble_no_overlap(self) -> None:
        from agydive.overlay.renderer import _fit_chain_badge, _fit_bubble_header_status
        from PIL import Image, ImageDraw

        draw = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        font = load_font("bold", 15)
        chain = "PHONE → NEVADA (ТИХО) → AGYDIVE"
        # Even in a tight budget, rightmost active actor AGYDIVE MUST stay intact!
        tight = _fit_chain_badge(draw, chain, font, 160)
        self.assertTrue(tight.endswith("AGYDIVE"), f"Lost rightmost actor in {tight!r}")
        # Bubble header with long chain + status + latency + POINT chip renders wider cleanly
        b = render_bubble(
            "Нашла кнопку настроек звука — подсвечиваю её оранжевой рамкой.",
            status="Подсказка",
            action="POINT",
            latency_ms=310,
            actor="agydive",
            silent=True,
            chain_label="NEVADA (ТИХО) → AGYDIVE",
            scale=1.5,
        )
        self.assertEqual(b.mode, "RGBA")
        self.assertIsNotNone(b.getbbox())
        # Verify narrow header drops secondary status before clipping active actor
        hdr = _fit_bubble_header_status(draw, "NEVADA (ТИХО) → AGYDIVE", "Подсказка", font, 210)
        self.assertTrue(hdr.endswith("AGYDIVE"), f"Header clipped active actor: {hdr!r}")

    def test_annotations_arrow_ripple_trail_render(self) -> None:
        now = 2.0
        res = render_annotations_and_effects(
            annotations=[
                AnnotationItem("r1", "ring", (900, 420, 1000, 520), label="Тёмная тема", created_at=1.6, ttl_s=5.0),
                AnnotationItem("b1", "rect", (1050, 560, 1260, 620), label="Кнопка", created_at=1.6, ttl_s=5.0, show_arrow=False),
            ],
            trail=[TrailPoint(620, 460, now - 0.12), TrailPoint(700, 470, now - 0.04, dragging=True)],
            ripples=[ClickRipple(700, 470, "left", created_at=now - 0.15)],
            cursor_xy=(700, 470),
            now=now,
            scale=1.5,
            screen_bounds=(0, 0, 2560, 1440),
        )
        self.assertIsNotNone(res)
        img, x, y = res
        self.assertEqual(img.mode, "RGBA")
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)

    def test_trail_capacity_and_figure8_retention(self) -> None:
        self.assertGreaterEqual(TRAIL_MAX_POINTS, 120)
        self.assertGreaterEqual(TRAIL_TTL_GLIDE_S, 1.5)
        ctrl = OverlayController(OverlayConfig(enable_trails=True, show_hud=False))
        # Simulate 90 instant waypoints tracing a figure-8 over 1.2 s
        ctrl.move_cursor(1280, 720, instant=True, trail=False)
        for i in range(1, 91):
            ang = (i / 90.0) * math.tau
            px = 1280 + math.sin(ang) * 220
            py = 720 + math.sin(2.0 * ang) * 110
            ctrl.move_cursor(px, py, instant=True, trail=True)
        with ctrl._lock:
            pts = list(ctrl._state.trail)
        self.assertGreaterEqual(len(pts), 90)
        self.assertLessEqual(len(pts), TRAIL_MAX_POINTS)
        # Verify the oldest segment is still rendered 1.2 s later
        now = pts[-1].t + 1.2
        res = render_annotations_and_effects(
            annotations=[],
            trail=pts,
            ripples=[],
            cursor_xy=(pts[-1].x, pts[-1].y),
            now=now,
            scale=1.5,
            screen_bounds=(0, 0, 2560, 1440),
        )
        self.assertIsNotNone(res)


class OverlayControllerLiveTests(unittest.TestCase):
    def test_lifecycle_capture_exclusion_and_fps(self) -> None:
        cfg = OverlayConfig(target_fps=60, exclude_from_capture=True, show_hud=True, start_visible=True)
        with OverlayController(cfg) as ctrl:
            self.assertTrue(ctrl.is_running)
            hwnds = ctrl.hwnds
            self.assertIn("cursor", hwnds)
            self.assertIn("bubble", hwnds)
            self.assertIn("annotation", hwnds)
            self.assertIn("hud", hwnds)
            self.assertTrue(get_window_exclude_from_capture(hwnds["cursor"]))
            self.assertTrue(get_window_exclude_from_capture(hwnds["hud"]))

            # Toggle exclusion off and back on
            ctrl.set_exclude_from_capture(False)
            time.sleep(0.08)
            self.assertFalse(get_window_exclude_from_capture(hwnds["cursor"]))
            ctrl.set_exclude_from_capture(True)
            time.sleep(0.08)
            self.assertTrue(get_window_exclude_from_capture(hwnds["cursor"]))

            # Drive spring motion + bubble + ring + click
            ctrl.move_cursor(600, 500, instant=True, trail=False)
            ctrl.set_state(CursorState.ACTING)
            ctrl.show_bubble("Проверяю 60fps оверлей…", status="Тест", action="CLICK", latency_ms=260, streaming=False)
            aid = ctrl.show_ring(980, 480, 40, label="Цель", ttl_s=3.0)
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < 0.7:
                ang = (time.perf_counter() - t0) * 5.0
                ctrl.move_cursor(640 + math.cos(ang) * 90, 500 + math.sin(ang) * 60)
                time.sleep(0.016)
            ctrl.trigger_click(button="left")
            ctrl.clear_annotations(aid)
            time.sleep(0.1)
            stats = ctrl.get_stats()
            self.assertGreater(stats["frames_rendered"], 15)
            self.assertGreater(ctrl.get_cursor_pos()[0], 500)

    def test_latency_color_thresholds(self) -> None:
        self.assertEqual(latency_color(1400), DIVE_THEME.emerald)
        self.assertEqual(latency_color(1600), DIVE_THEME.emerald)
        self.assertEqual(latency_color(2000), DIVE_THEME.amber)
        self.assertEqual(latency_color(3200), DIVE_THEME.rose)

    def test_sequential_controllers_dispatch_hud_independently(self) -> None:
        hits1: list[OverlayMode] = []
        hits2: list[OverlayMode] = []

        # Controller #1
        with OverlayController(OverlayConfig(show_hud=True, start_visible=True, on_mode_change=hits1.append)) as c1:
            time.sleep(0.08)
            hud1 = c1.hwnds["hud"]
            self.assertIn(hud1, _hwnd_handlers)
        self.assertNotIn(hud1, _hwnd_handlers)

        # Controller #2 must receive HUD messages cleanly (not routed to dead c1!)
        with OverlayController(OverlayConfig(show_hud=True, start_visible=True, on_mode_change=hits2.append)) as c2:
            time.sleep(0.10)
            hud2 = c2.hwnds["hud"]
            self.assertIn(hud2, _hwnd_handlers)
            # Click inside the mode pill area using exact HudHitRegions coordinates!
            self.assertIsNotNone(c2.get_hud_rect())
            from agydive.overlay.renderer import render_hud_bar as _rhb
            from agydive.overlay.win32_layered import get_dpi_scale as _gds
            hr = c2.get_hud_rect()
            sc = _gds((hr[0] + hr[2]) * 0.5, (hr[1] + hr[3]) * 0.5)
            hits = _rhb(scale=sc, actor="agydive").hits
            lx = (hits.mode_pill[0] + hits.mode_pill[2]) // 2
            ly = (hits.mode_pill[1] + hits.mode_pill[3]) // 2
            lp = ((ly & 0xFFFF) << 16) | (lx & 0xFFFF)
            user32.PostMessageW(hud2, WM_LBUTTONDOWN, 1, lp)
            time.sleep(0.15)
        self.assertNotIn(hud2, _hwnd_handlers)
        self.assertEqual(hits1, [])
        self.assertEqual(hits2, [OverlayMode.GUIDE])

    def test_ordered_callback_queue_and_drag_coalescing(self) -> None:
        events: list[str] = []
        drags: list[tuple[int, int]] = []
        with OverlayController(
            OverlayConfig(
                show_hud=False,
                on_mode_change=lambda m: events.append(m.value),
                on_hud_drag=lambda x, y: drags.append((x, y)),
            )
        ) as ctrl:
            for i in range(40):
                ctrl._handle_hud_drag(i, i * 2)
            ctrl._handle_hud_mode(OverlayMode.GUIDE)
            ctrl._handle_hud_mode(OverlayMode.ACTION)
            time.sleep(0.15)
        self.assertEqual(events, ["Guide", "Action"])
        self.assertGreaterEqual(len(drags), 1)
        self.assertEqual(drags[-1], (39, 78))
        self.assertLessEqual(len(drags), 40)

    def test_hud_click_through_dim_and_dodge(self) -> None:
        with OverlayController(OverlayConfig(show_hud=True, start_visible=True, hud_position="bottom", exclude_from_capture=True)) as ctrl:
            time.sleep(0.12)
            hwnds = ctrl.hwnds
            for name in ("cursor", "bubble", "annotation", "effects", "hud"):
                self.assertTrue(get_window_exclude_from_capture(hwnds[name]), f"{name} missing WDA_EXCLUDEFROMCAPTURE")
            hud = hwnds["hud"]
            self.assertFalse(get_window_click_through(hud))

            t0 = time.perf_counter()
            self.assertTrue(ctrl.set_hud_click_through(True))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertTrue(get_window_click_through(hud))
            self.assertLess(elapsed_ms, 25.0)
            self.assertTrue(ctrl.set_hud_click_through(False))
            self.assertFalse(get_window_click_through(hud))

            self.assertTrue(ctrl.set_hud_passthrough_dim(True, dim_alpha=0.25))
            self.assertTrue(get_window_click_through(hud))
            self.assertTrue(ctrl.set_hud_passthrough_dim(False))
            self.assertFalse(get_window_click_through(hud))

            hr = ctrl.get_hud_rect()
            self.assertIsNotNone(hr)
            cx = (hr[0] + hr[2]) * 0.5
            cy = (hr[1] + hr[3]) * 0.5
            new_dock = ctrl.dodge_hud_for_point(cx, cy, margin=48)
            self.assertEqual(new_dock, "top")
            time.sleep(0.12)
            hr2 = ctrl.get_hud_rect()
            self.assertIsNotNone(hr2)
            self.assertLess(hr2[1], hr[1])
            # Dodge back down when targeting top bar
            cx2 = (hr2[0] + hr2[2]) * 0.5
            cy2 = (hr2[1] + hr2[3]) * 0.5
            self.assertEqual(ctrl.dodge_hud_for_point(cx2, cy2, margin=48), "bottom")

    def test_wda_exclude_from_capture_live_screenshot(self) -> None:
        with OverlayController(OverlayConfig(show_hud=True, start_visible=True, exclude_from_capture=True)) as ctrl:
            time.sleep(0.18)
            hr = ctrl.get_hud_rect()
            self.assertIsNotNone(hr)
            # Measure ONLY the solid pill region (avoiding transparent toast pad)
            box = (hr[0] + 30, hr[3] - 75, hr[2] - 30, hr[3] - 25)
            ctrl.set_visible(False)
            time.sleep(0.12)
            bg = np.asarray(ImageGrab.grab(bbox=box), dtype=np.int16)

            ctrl.set_visible(True)
            ctrl.set_exclude_from_capture(True)
            time.sleep(0.15)
            hidden = np.asarray(ImageGrab.grab(bbox=box), dtype=np.int16)

            ctrl.set_exclude_from_capture(False)
            time.sleep(0.18)
            shown = np.asarray(ImageGrab.grab(bbox=box), dtype=np.int16)
            ctrl.set_exclude_from_capture(True)

            mae_hidden = float(np.abs(hidden - bg).mean())
            mae_shown = float(np.abs(shown - bg).mean())
            self.assertLess(mae_hidden, 3.0, f"HUD leaked into capture when excluded: MAE={mae_hidden:.2f}")
            self.assertGreater(mae_shown, 8.0, f"HUD was unexpectedly invisible when capture enabled: MAE={mae_shown:.2f}")

    def test_hud_prev_fg_hwnd_captured_before_activation(self) -> None:
        # Mock GetForegroundWindow so WM_MOUSEACTIVATE records external HWND before activation
        from unittest.mock import patch
        from agydive.overlay.win32_layered import MA_ACTIVATE, WM_MOUSEACTIVATE, user32 as win_u

        with OverlayController(OverlayConfig(show_hud=True)) as ctrl:
            time.sleep(0.12)
            self.assertTrue(ctrl.restore_hud_focus())
            # Also unit-check HudBarWindow._remember_external_fg logic directly
            win = HudBarWindow(
                scale=1.0,
                placeholder="Test",
                model_label="Gemini",
                exclude_from_capture=True,
                on_submit=lambda _: None,
                on_mic_toggle=lambda _: None,
                on_mode_change=lambda _: None,
                on_stop=lambda: None,
                on_drag=lambda *_: None,
                on_dirty=lambda: None,
            )
            try:
                fake_app = 0x123456
                with patch.object(win_u, "GetForegroundWindow", return_value=fake_app):
                    win._remember_external_fg()
                self.assertEqual(win._prev_fg_hwnd, fake_app)
                with patch.object(win_u, "GetForegroundWindow", return_value=win.hwnd):
                    win._remember_external_fg()
                # Must NOT overwrite with self.hwnd!
                self.assertEqual(win._prev_fg_hwnd, fake_app)
            finally:
                win.destroy()

    def test_hud_stays_hidden_at_idle_and_does_not_spin(self) -> None:
        with OverlayController(OverlayConfig(show_hud=True, start_visible=False)) as ctrl:
            ctrl.set_state(CursorState.ACTING)
            ctrl.set_mic_active(True)
            time.sleep(0.2)
            # While hidden, HUD rect stays None and active loop should barely render anything
            self.assertIsNone(ctrl.get_hud_rect())
            self.assertEqual(ctrl.get_stats()["frames_rendered"], 0.0)
            self.assertEqual(ctrl.get_stats()["active_layers"], 0.0)

            # Auto-show on task -> rect appears; hide -> clears stale trail/ripples cleanly
            ctrl.set_visible(True)
            ctrl.add_trail_point(500, 500, dragging=True)
            ctrl.trigger_click(500, 500)
            time.sleep(0.15)
            self.assertIsNotNone(ctrl.get_hud_rect())
            ctrl.set_visible(False)
            time.sleep(0.15)
            self.assertIsNone(ctrl.get_hud_rect())
            with ctrl._lock:
                self.assertEqual(ctrl._state.trail, [])
                self.assertEqual(ctrl._state.ripples, [])

    def test_hud_wide_badge_and_model_never_overlap_input(self) -> None:
        res = render_hud_bar(
            scale=1.5,
            mode=OverlayMode.GUIDE,
            actor="agydive",
            silent=True,
            chain_label="PHONE → NEVADA (ТИХО) → AGYDIVE",
            input_text="Привет мир тест",
            input_focused=True,
            caret_pos=15,
            caret_on=True,
            mic_active=True,
            mic_level=0.8,
            model_label="gemini-helium-xhigh",
            latency_ms=12850,
            now=1.0,
        )
        h = res.hits
        self.assertLessEqual(h.drag_zone[2], h.actor_badge[0])
        self.assertLessEqual(h.actor_badge[2], h.mode_pill[0])
        self.assertLessEqual(h.mode_pill[2], h.mic_btn[0])
        self.assertLessEqual(h.mic_btn[2], h.silent_btn[0])
        self.assertLessEqual(h.silent_btn[2], h.input_box[0])
        self.assertLess(h.input_box[2] - h.input_box[0], res.image.width)
        self.assertLess(h.input_box[2], h.stop_btn[0])
        # Verify minimum input width remained usable even with max-width badge + long model label
        self.assertGreaterEqual(h.input_box[2] - h.input_box[0], 120)

    def test_hud_custom_pos_clamped_and_lone_surrogate_safe(self) -> None:
        win = HudBarWindow(
            scale=1.0,
            placeholder="Test",
            model_label="Gemini",
            exclude_from_capture=True,
            on_submit=lambda _: None,
            on_mic_toggle=lambda _: None,
            on_mode_change=lambda _: None,
            on_stop=lambda: None,
            on_drag=lambda *_: None,
            on_dirty=lambda: None,
        )
        try:
            win._win_w, win._win_h, win._bar_offset_y = 650, 100, 38
            win.set_custom_pos((99999, 99999))
            cx, cy = win._compute_position("bottom", 12, (0, 0, 1920, 1080))
            self.assertLess(cx, 99999)
            self.assertLess(cy, 99999)
            win.input_focused = True
            win._handle_char(0xD83D)  # lone high surrogate must be ignored
            self.assertEqual(win.input_text, "")
            win._handle_char(ord("Я"))
            self.assertEqual(win.input_text, "Я")
        finally:
            win.destroy()

    def test_no_gdi_handle_leak_across_restarts(self) -> None:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32")
        u32 = ctypes.WinDLL("user32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        u32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        u32.GetGuiResources.restype = wintypes.DWORD
        proc = k32.GetCurrentProcess()
        GR_GDIOBJECTS = 0

        # Warm up once
        with OverlayController(OverlayConfig(show_hud=True, start_visible=True)):
            time.sleep(0.08)
        baseline = int(u32.GetGuiResources(proc, GR_GDIOBJECTS))
        for _ in range(3):
            with OverlayController(OverlayConfig(show_hud=True, start_visible=True)) as c:
                c.show_bubble("GDI check", action="CLICK", latency_ms=100)
                c.show_ring(500, 400, 30, label="test", ttl_s=1.0)
                time.sleep(0.1)
        after = int(u32.GetGuiResources(proc, GR_GDIOBJECTS))
        self.assertLessEqual(after - baseline, 4, f"GDI handle leak detected: {baseline} -> {after}")

    def test_watch_mode_bubble_and_hud_no_overlap(self) -> None:
        from agydive.overlay.theme import ACTION_COLORS

        self.assertIn("WATCH", ACTION_COLORS)
        b = render_bubble(
            "Наблюдаю за экраном и жду загрузки следующего задания.",
            status="Жду следующее задание…",
            action="WATCH",
            latency_ms=420,
            state=CursorState.WATCHING,
            actor="agydive",
            chain_label="NEVADA → AGYDIVE",
            scale=1.5,
        )
        self.assertEqual(b.mode, "RGBA")
        self.assertIsNotNone(b.getbbox())

        hud = render_hud_bar(
            scale=1.5,
            mode=OverlayMode.AUTO,
            actor="agydive",
            chain_label="NEVADA → AGYDIVE",
            model_label="Жду следующее задание…",
            latency_ms=None,
            now=1.0,
        )
        h = hud.hits
        self.assertLessEqual(h.actor_badge[2], h.mode_pill[0])
        self.assertLessEqual(h.silent_btn[2], h.input_box[0])
        self.assertLess(h.input_box[2], h.stop_btn[0])
        self.assertGreaterEqual(h.input_box[2] - h.input_box[0], 120)


if __name__ == "__main__":
    unittest.main(verbosity=2)
