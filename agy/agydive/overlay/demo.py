"""Interactive demo & screenshot verifier for the AgyDive overlay.

Usage:
    python -m overlay.demo
    python -m overlay.demo --scene a --allow-capture --capture-dir <dir>
    python -m overlay.demo --scene b --allow-capture --capture-dir <dir>
    python -m overlay.demo --scene all --allow-capture --capture-dir <dir>
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Optional

from PIL import ImageGrab

from .controller import OverlayConfig, OverlayController
from .theme import CursorState, OverlayMode
from .win32_layered import enable_dpi_awareness, get_monitor_work_rect, get_real_cursor_pos


def _grab_desktop(save_path: Path) -> None:
    save_path.parent.mkdir(parents=True, exist_ok=True)
    img = ImageGrab.grab(all_screens=False)
    img.save(str(save_path), "PNG")
    print(f"[capture] Saved {save_path} ({img.size[0]}x{img.size[1]})")


def _stream_russian(ctrl: OverlayController, text: str, *, status: str, action: str | None, latency_ms: int, char_delay: float = 0.025, stop_partial: bool = False) -> None:
    ctrl.stream_text("", replace=True, done=False, status=status, action=action, latency_ms=latency_ms, ttl_s=8.0)
    words = text.split(" ")
    acc = ""
    for i, w in enumerate(words):
        chunk = ("" if i == 0 else " ") + w
        acc += chunk
        done = (i == len(words) - 1) and not stop_partial
        ctrl.stream_text(acc, replace=True, done=done, status=status, action=action, latency_ms=latency_ms, ttl_s=8.0)
        time.sleep(char_delay * max(1, len(w) // 2))


def run_scene_a(ctrl: OverlayController, capture_dir: Optional[Path] = None, pause_s: float = 2.0) -> None:
    """Scene A: AI cursor glide + streaming Russian bubble + click ripple + Command HUD."""
    rx, ry = get_real_cursor_pos()
    wl, wt, wr, wb = get_monitor_work_rect(rx, ry)
    cx = wl + (wr - wl) * 0.50
    cy = wt + (wb - wt) * 0.44
    start_x = wl + (wr - wl) * 0.24
    start_y = wt + (wb - wt) * 0.30

    ctrl.clear_annotations()
    ctrl.set_mode(OverlayMode.ACTION)
    ctrl.set_model_info("Gemini", 280)
    ctrl.set_mic_active(True)
    ctrl.set_mic_level(0.72)
    ctrl.move_cursor(start_x, start_y, instant=True, trail=False)
    ctrl.set_state(CursorState.ACTING)

    # Smooth glide with visible trail + streaming answer
    ctrl.move_cursor(cx, cy, trail=True)
    ctrl.stream_text(
        "Открываю настройки темы и включаю",
        replace=True,
        done=False,
        status="Кликаю…",
        action="CLICK",
        latency_ms=280,
        ttl_s=10.0,
    )
    time.sleep(0.42)
    # Trigger ripple right as cursor lands
    ctrl.trigger_click(cx, cy, button="left", label="CLICK")
    ctrl.set_mic_level(0.86)
    time.sleep(0.10)  # Mid-expansion ripple looks super crisp in captures!
    if capture_dir is not None:
        _grab_desktop(capture_dir / "scene_a_cursor_bubble_hud.png")
    else:
        time.sleep(max(0.2, pause_s))

    # Finish streaming and show stats
    ctrl.stream_text(
        "Открываю настройки темы и включаю тёмный режим.",
        replace=True,
        done=True,
        status="Готово",
        action="CLICK",
        latency_ms=280,
        ttl_s=4.5,
    )
    print(f"[scene A] stats={ctrl.get_stats()}")


def run_scene_b(ctrl: OverlayController, capture_dir: Optional[Path] = None, pause_s: float = 2.0) -> None:
    """Scene B: AgyDive guidance highlight ring + rounded box + curved pointer arrow + Russian label."""
    rx, ry = get_real_cursor_pos()
    wl, wt, wr, wb = get_monitor_work_rect(rx, ry)

    cursor_x = wl + (wr - wl) * 0.36
    cursor_y = wt + (wb - wt) * 0.42
    target_x = wl + (wr - wl) * 0.64
    target_y = wt + (wb - wt) * 0.36
    box_x0 = int(wl + (wr - wl) * 0.60)
    box_y0 = int(wt + (wb - wt) * 0.56)
    box_rect = (box_x0, box_y0, box_x0 + 280, box_y0 + 78)

    ctrl.set_mode(OverlayMode.GUIDE)
    ctrl.set_model_info("Gemini", 310)
    ctrl.set_mic_active(False)
    ctrl.move_cursor(cursor_x, cursor_y, instant=True, trail=False)
    ctrl.set_state(CursorState.GUIDING)
    ctrl.show_ring(
        target_x,
        target_y,
        radius=54,
        label="Тёмная тема",
        ttl_s=8.0,
        color="#34D399",
        show_arrow=True,
        annotation_id="guide-ring",
    )
    ctrl.show_highlight(
        box_rect,
        label="Переключатель",
        ttl_s=8.0,
        color="#22D3EE",
        show_arrow=False,
        shape="rect",
        annotation_id="guide-box",
    )
    ctrl.show_bubble(
        "Вот здесь включается тёмная тема — нажми на переключатель справа.",
        status="Подсказка",
        action="POINT",
        latency_ms=310,
        ttl_s=8.0,
        streaming=False,
        avoid_rect=(int(target_x - 68), int(target_y - 68), int(target_x + 68), int(target_y + 68)),
    )
    time.sleep(0.35)
    if capture_dir is not None:
        _grab_desktop(capture_dir / "scene_b_guidance_annotation.png")
    else:
        time.sleep(max(0.2, pause_s))
    print(f"[scene B] stats={ctrl.get_stats()}")


def run_scene_full_showcase(ctrl: OverlayController, duration_s: float = 10.0) -> None:
    """Full interactive desktop showcase cycling all states smoothly."""
    rx, ry = get_real_cursor_pos()
    wl, wt, wr, wb = get_monitor_work_rect(rx, ry)
    cx = wl + (wr - wl) * 0.5
    cy = wt + (wb - wt) * 0.45

    # 1. Listening
    ctrl.set_mode(OverlayMode.AUTO)
    ctrl.set_state(CursorState.LISTENING)
    ctrl.set_mic_active(True)
    ctrl.move_cursor(cx - 260, cy - 80)
    ctrl.show_bubble("Слушаю команду…", status="Слушаю", latency_ms=None, streaming=True, ttl_s=6.0)
    for i in range(18):
        ctrl.set_mic_level(0.35 + 0.55 * abs((i % 6) - 2.5) / 2.5)
        time.sleep(0.06)

    # 2. Thinking
    ctrl.set_mic_active(False)
    ctrl.set_state(CursorState.THINKING)
    ctrl.show_bubble("Ищу переключатель тёмной темы…", status="Думаю…", latency_ms=190, streaming=True, ttl_s=6.0)
    time.sleep(0.9)

    # 3. Guidance highlight + arrow
    run_scene_b(ctrl, capture_dir=None, pause_s=2.0)

    # 4. Acting + glide + click ripple
    run_scene_a(ctrl, capture_dir=None, pause_s=2.0)

    # 5. User override pause + toast
    ctrl.clear_annotations()
    ctrl.set_state(CursorState.PAUSED)
    ctrl.set_mode(OverlayMode.PAUSE)
    ctrl.show_override_toast("User override — ты перехватил мышь", ttl_s=2.5)
    ctrl.show_bubble(
        "Пауза — ты перехватил управление.",
        status="Пауза",
        action="PAUSE",
        latency_ms=280,
        ttl_s=2.5,
    )
    time.sleep(max(1.0, min(2.8, duration_s * 0.25)))


def main(argv: list[str] | None = None) -> int:
    enable_dpi_awareness()
    parser = argparse.ArgumentParser(description="AgyDive 60fps overlay demo")
    parser.add_argument("--scene", choices=("a", "b", "all"), default="all")
    parser.add_argument("--allow-capture", action="store_true", help="Disable WDA_EXCLUDEFROMCAPTURE during demo")
    parser.add_argument("--capture-dir", type=str, default=None, help="Save PNG desktop screenshots here")
    parser.add_argument("--no-hud", action="store_true")
    parser.add_argument("--duration", type=float, default=9.0)
    parser.add_argument("--fps-bench", action="store_true", help="Run a 3s 60fps active glide benchmark")
    args = parser.parse_args(argv)

    cap_dir = Path(args.capture_dir) if args.capture_dir else None

    cfg = OverlayConfig(
        target_fps=60,
        exclude_from_capture=not (args.allow_capture or cap_dir is not None),
        show_hud=not args.no_hud,
        hud_position="bottom",
        on_submit=lambda txt: print(f"[HUD submit] {txt}"),
        on_mic_toggle=lambda on: print(f"[HUD mic] {on}"),
        on_mode_change=lambda m: print(f"[HUD mode] {m.value}"),
        on_stop=lambda: print("[HUD stop] emergency stop pressed"),
    )

    with OverlayController(cfg) as ctrl:
        print(f"[overlay] started, hwnds={ctrl.hwnds}, exclude_from_capture={cfg.exclude_from_capture}")
        if args.fps_bench:
            rx, ry = get_real_cursor_pos()
            wl, wt, wr, wb = get_monitor_work_rect(rx, ry)
            cx, cy = (wl + wr) * 0.5, (wt + wb) * 0.45
            ctrl.set_state(CursorState.ACTING)
            ctrl.set_mic_active(True)
            ctrl.show_bubble("Тест плавности 60 fps…", status="Бенчмарк", action="CLICK", latency_ms=245, streaming=False, ttl_s=10.0)
            ctrl.show_ring(cx + 220, cy - 40, 44, label="Цель", ttl_s=6.0, show_arrow=True)
            t0 = time.perf_counter()
            step = 0
            while time.perf_counter() - t0 < 3.0:
                import math
                ang = (time.perf_counter() - t0) * 3.0
                ctrl.move_cursor(cx + math.cos(ang) * 180, cy + math.sin(ang) * 110, trail=True)
                ctrl.set_mic_level(0.3 + 0.65 * abs(math.sin(ang * 2.1)))
                if step % 28 == 0:
                    ctrl.trigger_click(button="left")
                step += 1
                time.sleep(0.016)
            stats = ctrl.get_stats()
            print(f"[fps-bench] {stats}")
        elif args.scene == "a":
            run_scene_a(ctrl, capture_dir=cap_dir)
        elif args.scene == "b":
            run_scene_b(ctrl, capture_dir=cap_dir)
        else:
            if cap_dir is not None:
                run_scene_a(ctrl, capture_dir=cap_dir)
                run_scene_b(ctrl, capture_dir=cap_dir)
            else:
                run_scene_full_showcase(ctrl, duration_s=args.duration)

        # Always restore capture exclusion on exit if it had been toggled off
        if cap_dir is not None:
            ctrl.set_exclude_from_capture(True)
            time.sleep(0.05)

    print("[overlay] stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
