"""Self-test and benchmark CLI for AgyDive native engine.

Usage:
    python -m engine
    python -m engine --iters 15 --move-test
"""

from __future__ import annotations

import argparse
import ctypes
import io
import statistics
import time

import numpy as np
from PIL import Image

from . import (
    DIVE_MAGIC,
    CoreAudioController,
    ScreenCapture,
    UserOverrideGuard,
    clipboard_get,
    compute_frame_signature,
    ensure_dpi_aware,
    frame_mse,
    get_cursor_pos,
    get_foreground_window,
    get_primary_screen_size,
    get_virtual_screen_rect,
    hamming_distance,
    list_processes,
    list_windows,
    move,
    resolve_vk,
)
from ._win32 import INPUT
from .input_ctl import _LLMHF_INJECTED, _WM_LBUTTONDOWN, _WM_MOUSEMOVE, _to_virtual_abs


def _avg(xs: list[float]) -> float:
    return statistics.fmean(xs) if xs else 0.0


def _p95(xs: list[float]) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return s[idx]


def run_selftest(iters: int = 12, move_test: bool = False) -> int:
    ensure_dpi_aware()
    sw, sh = get_primary_screen_size()
    vrect = get_virtual_screen_rect()
    cx, cy = get_cursor_pos()

    print("=== AgyDive Engine Self-Test & Benchmark ===")
    print(f"Primary screen : {sw}x{sh}  | Virtual desktop: {vrect}  | Cursor: ({cx}, {cy})")
    print(f"sizeof(INPUT)  : {ctypes.sizeof(INPUT)} bytes (expected 40 on x64)")
    assert ctypes.sizeof(INPUT) == 40, f"Bad INPUT size: {ctypes.sizeof(INPUT)}"

    # 1. Key resolution sanity check
    for tok, expected in [("ctrl", 0x11), ("Enter", 0x0D), ("a", 0x41), ("f12", 0x7B), ("win", 0x5B), ("volume_up", 0xAF)]:
        got = resolve_vk(tok)
        assert got == expected, f"resolve_vk({tok!r}) = {hex(got)}, expected {hex(expected)}"
    print("KeyMap check   : OK")

    # 2. UserOverrideGuard pure logic + hook lifecycle check
    guard = UserOverrideGuard(move_threshold_px=14, esc_stops=True)
    guard.arm()
    guard.reset_anchor((500, 500))
    # Agent's own event (DIVE_MAGIC) -> MUST be ignored even on click or huge move!
    assert guard.evaluate_mouse_event(_WM_MOUSEMOVE, 900, 900, 0, DIVE_MAGIC) is None
    assert guard.evaluate_mouse_event(_WM_LBUTTONDOWN, 500, 500, 0, DIVE_MAGIC) is None
    # Foreign injected event -> ignored when ignore_all_injected=True
    assert guard.evaluate_mouse_event(_WM_LBUTTONDOWN, 500, 500, _LLMHF_INJECTED, 0) is None
    # Physical tiny jitter (< 14px) -> ignored
    assert guard.evaluate_mouse_event(_WM_MOUSEMOVE, 508, 505, 0, 0) is None
    # Physical displacement >= 14px -> triggers mouse_move override!
    assert guard.evaluate_mouse_event(_WM_MOUSEMOVE, 520, 500, 0, 0) == "mouse_move"
    # Physical click -> triggers mouse_click override!
    assert guard.evaluate_mouse_event(_WM_LBUTTONDOWN, 500, 500, 0, 0) == "mouse_click"
    # Keyboard emergency stops
    assert guard.evaluate_key_event(0x0100, 0x13, 0, 0, ctrl_down=False, shift_down=False) == "pause"
    assert guard.evaluate_key_event(0x0100, 0x1B, 0, 0, ctrl_down=True, shift_down=True) == "ctrl+shift+esc"
    assert guard.evaluate_key_event(0x0100, 0x1B, 0, 0, ctrl_down=False, shift_down=False) == "esc"
    assert guard.evaluate_key_event(0x0100, 0x1B, 0, DIVE_MAGIC, ctrl_down=True, shift_down=True) is None
    guard.disarm()
    assert guard.evaluate_mouse_event(_WM_LBUTTONDOWN, 500, 500, 0, 0) is None
    t0 = time.perf_counter()
    started = guard.start()
    guard.stop()
    hook_ms = (time.perf_counter() - t0) * 1000.0
    print(f"OverrideGuard  : OK (magic=0x{DIVE_MAGIC:08X} filter verified, hook start+stop={hook_ms:.2f} ms, installed={started})")

    # 3. ScreenCapture benchmarks: DXGI (auto) and GDI BitBlt
    with ScreenCapture(backend="auto", max_edge=1280, jpeg_quality=75) as cap:
        print(f"Capture backend: {cap.active_backend} (auto)")
        warm = cap.capture_full()
        assert len(warm.jpeg_bytes) > 1024, "Captured JPEG unexpectedly tiny"
        with Image.open(io.BytesIO(warm.jpeg_bytes)) as img_check:
            assert img_check.size == (warm.width, warm.height)
            arr_mean = float(np.asarray(img_check).mean())
        print(
            f"Warm frame     : {warm.orig_width}x{warm.orig_height} -> {warm.width}x{warm.height} "
            f"JPEG={warm.size_bytes/1024:.1f}KB mean_luma={arr_mean:.1f} backend={warm.backend}"
        )

        # Coordinate round-trip verification
        for sx, sy in [(0, 0), (sw // 2, sh // 2), (sw - 1, sh - 1), (cx, cy)]:
            ix, iy = warm.screen_to_image(sx, sy)
            rsx, rsy = warm.image_to_screen(ix, iy)
            assert abs(rsx - sx) <= warm.scale_x + 1 and abs(rsy - sy) <= warm.scale_y + 1
            nx, ny = warm.screen_to_norm(sx, sy)
            nsx, nsy = warm.norm_to_screen(nx, ny)
            assert abs(nsx - sx) <= warm.orig_width / 1000.0 + 2 and abs(nsy - sy) <= warm.orig_height / 1000.0 + 2
        print("Coord mapping  : OK (screen <-> JPEG px <-> 0..1000 norm)")

        # Benchmark auto (DXGI) capture including unchanged-frame fast path
        dx_cap, dx_diff, dx_rsz, dx_enc, dx_tot = [], [], [], [], []
        dx_backends: dict[str, int] = {}
        for _ in range(iters):
            f = cap.capture_full(skip_encode_if_unchanged=True)
            dx_cap.append(f.capture_ms)
            dx_diff.append(f.diff_ms)
            dx_rsz.append(f.resize_ms)
            dx_enc.append(f.encode_ms)
            dx_tot.append(f.total_ms)
            dx_backends[f.backend] = dx_backends.get(f.backend, 0) + 1
        print(
            f"Auto skip-enc  : cap={_avg(dx_cap):.2f}ms diff={_avg(dx_diff):.2f}ms "
            f"rsz={_avg(dx_rsz):.2f}ms enc={_avg(dx_enc):.2f}ms total={_avg(dx_tot):.2f}ms "
            f"(p95={_p95(dx_tot):.2f}ms) backends={dx_backends}"
        )

        # Force fresh encode benchmark on DXGI/auto
        fresh_tot, fresh_cap, fresh_rsz, fresh_enc = [], [], [], []
        fresh_backends: dict[str, int] = {}
        for _ in range(iters):
            f = cap.capture_full(skip_encode_if_unchanged=False)
            fresh_cap.append(f.capture_ms)
            fresh_rsz.append(f.resize_ms)
            fresh_enc.append(f.encode_ms)
            fresh_tot.append(f.total_ms)
            fresh_backends[f.backend] = fresh_backends.get(f.backend, 0) + 1
        print(
            f"Auto full-enc  : cap={_avg(fresh_cap):.2f}ms rsz={_avg(fresh_rsz):.2f}ms "
            f"enc={_avg(fresh_enc):.2f}ms total={_avg(fresh_tot):.2f}ms "
            f"(p95={_p95(fresh_tot):.2f}ms) backends={fresh_backends}"
        )

        # Force GDI BitBlt DIBSection benchmark
        gdi_cap, gdi_diff, gdi_rsz, gdi_enc, gdi_tot = [], [], [], [], []
        for _ in range(iters):
            f = cap.capture_full(force_gdi=True, skip_encode_if_unchanged=False)
            gdi_cap.append(f.capture_ms)
            gdi_diff.append(f.diff_ms)
            gdi_rsz.append(f.resize_ms)
            gdi_enc.append(f.encode_ms)
            gdi_tot.append(f.total_ms)
        print(
            f"GDI BitBlt     : cap={_avg(gdi_cap):.2f}ms diff={_avg(gdi_diff):.2f}ms "
            f"rsz={_avg(gdi_rsz):.2f}ms enc={_avg(gdi_enc):.2f}ms total={_avg(gdi_tot):.2f}ms "
            f"(p95={_p95(gdi_tot):.2f}ms)"
        )

        # Cursor zoom crop benchmark (640x640 native)
        cur_tot = []
        for _ in range(iters):
            fc = cap.capture_around_cursor(radius=320)
            cur_tot.append(fc.total_ms)
        print(
            f"Cursor crop    : {fc.width}x{fc.height} JPEG={fc.size_bytes/1024:.1f}KB "
            f"avg={_avg(cur_tot):.2f}ms (p95={_p95(cur_tot):.2f}ms) backend={fc.backend}"
        )

    # Synthetic diff check verification
    a = np.zeros((720, 1280, 4), dtype=np.uint8)
    b = a.copy()
    b[200:400, 300:600, :] = 220
    t0 = time.perf_counter()
    sig_a, ha = compute_frame_signature(a)
    sig_b, hb = compute_frame_signature(b)
    mse_same = frame_mse(sig_a, sig_a)
    mse_diff = frame_mse(sig_a, sig_b)
    hd_diff = hamming_distance(ha, hb)
    diff_bench_ms = (time.perf_counter() - t0) * 1000.0
    assert mse_same == 0.0 and mse_diff > 100.0 and hd_diff > 0
    print(f"Diff check     : OK (mse_same={mse_same:.1f}, mse_diff={mse_diff:.1f}, hd={hd_diff}, 2x sig={diff_bench_ms:.2f}ms)")

    # 4. Windows enumeration benchmark
    t_win = []
    wins = []
    for _ in range(10):
        t0 = time.perf_counter()
        wins = list_windows()
        t_win.append((time.perf_counter() - t0) * 1000.0)
    fg = get_foreground_window()
    print(f"list_windows   : {len(wins)} windows, avg={_avg(t_win):.2f}ms | fg={fg.process if fg else 'None'} ({fg.title[:40] if fg else ''})")

    t0 = time.perf_counter()
    procs = list_processes(limit=10)
    proc_ms = (time.perf_counter() - t0) * 1000.0
    print(f"list_processes : top={len(procs)} (max={procs[0]['name'] if procs else ''} {procs[0]['mem_mb'] if procs else 0}MB) in {proc_ms:.2f}ms")

    # 5. CoreAudio benchmark (read-only)
    audio = CoreAudioController()
    t0 = time.perf_counter()
    st_first = audio.status()
    audio_first_ms = (time.perf_counter() - t0) * 1000.0
    t_aud = []
    for _ in range(50):
        t0 = time.perf_counter()
        audio.status()
        t_aud.append((time.perf_counter() - t0) * 1000.0)
    t0 = time.perf_counter()
    sessions = audio.list_sessions()
    sess_ms = (time.perf_counter() - t0) * 1000.0
    print(
        f"CoreAudio      : vol={st_first.volume_percent}% muted={st_first.muted} "
        f"(cold={audio_first_ms:.2f}ms, warm={_avg(t_aud):.3f}ms) | "
        f"sessions={len(sessions)} in {sess_ms:.2f}ms"
    )
    for s in sessions[:5]:
        print(f"   - pid={s.pid} {s.process or '(system)'} state={s.state} vol={s.volume_percent}% muted={s.muted}")

    # 6. Clipboard read-only check
    t0 = time.perf_counter()
    try:
        cb = clipboard_get()
        cb_ms = (time.perf_counter() - t0) * 1000.0
        print(f"Clipboard get  : OK (len={len(cb)} chars) in {cb_ms:.2f}ms")
    except Exception as exc:
        print(f"Clipboard get  : WARN ({exc})")

    # 7. Input SendInput latency / coord test (optional tiny non-destructive nudge + restore)
    ax, ay = _to_virtual_abs(cx, cy)
    print(f"Input abs map  : ({cx}, {cy}) -> ({ax}, {ay}) / 65535")
    if move_test:
        orig = get_cursor_pos()
        t0 = time.perf_counter()
        landed = move(orig[0] + 6, orig[1] + 4, duration_ms=0)
        instant_ms = (time.perf_counter() - t0) * 1000.0
        t1 = time.perf_counter()
        restored = move(orig[0], orig[1], duration_ms=80)
        glide_ms = (time.perf_counter() - t1) * 1000.0
        print(
            f"Input move     : target=({orig[0]+6},{orig[1]+4}) landed={landed} ({instant_ms:.2f}ms) | "
            f"glide restore={restored} ({glide_ms:.2f}ms)"
        )
        assert abs(landed[0] - (orig[0] + 6)) <= 1 and abs(landed[1] - (orig[1] + 4)) <= 1
        assert abs(restored[0] - orig[0]) <= 1 and abs(restored[1] - orig[1]) <= 1

    print("=== ALL CHECKS PASSED ===")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="AgyDive engine self-test and benchmark CLI")
    ap.add_argument("--iters", type=int, default=12, help="Benchmark iterations per capture mode")
    ap.add_argument("--move-test", action="store_true", help="Nudge cursor +6,+4 px and glide back (no clicks)")
    args = ap.parse_args()
    return run_selftest(iters=max(3, args.iters), move_test=args.move_test)


if __name__ == "__main__":
    raise SystemExit(main())
