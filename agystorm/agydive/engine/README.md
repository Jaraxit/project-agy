# AgyDive Native Engine (`engine/`)

Zero-spawn-overhead Windows desktop capture, DPI-aware `SendInput` injection, physical user-override detection, window management, and CoreAudio COM control. Replaces AgyPhone's per-call PowerShell `Add-Type` spawning with pure in-process Python 3.15 `ctypes` + `pywin32` + `PIL` + `numpy`.

## Runtime & Stack

- **Python 3.15.0rc2** (x64, `PIL 13.0.0`, `numpy 2.5.4`, `pywin32`).
- Zero external binaries, zero compilation, zero per-call subprocess spawns.
- Per-Monitor v2 DPI awareness enabled automatically (`ensure_dpi_aware()`).

## Benchmarks (2560×1440, live DXGI desktop)

Measured via `python -m agydive.engine --iters 10` and `test_engine_v2.py`:

| Operation | Latency | Notes |
| --- | --- | --- |
| **DXGI `auto` skip-enc** (`1280×720@q75`) | **3.86 ms avg** (p95 4.79 ms) | cap 3.73 ms + diff 0.14 ms (skips rsz/enc) |
| **DXGI `auto` full-enc** (`1280×720@q75`) | **11.11 ms avg** (p95 12.60 ms) | cap 3.25 ms + rsz 5.66 ms + enc 2.06 ms |
| **Scout `1280×720@q68`** | **14.30 ms** (`46.0 KB`) | cap 4.60 + rsz 6.48 + enc 3.05 ms |
| **Scout `960×540@q58`** | **20.12 ms** (`22.5 KB`) | cap 4.28 + rsz 14.46 + enc 1.24 ms (`MAE 3.36`) |
| **Scout `800×450@q55`** | **17.77 ms** (`16.0 KB`) | cap 3.49 + rsz 13.23 + enc 0.92 ms (`MAE 3.01`) |
| **Scout `768×432@q50`** | **22.92 ms** (`14.4 KB`) | cap 4.40 + rsz 17.05 + enc 1.31 ms (`MAE 2.90`) |
| **Scout `640×360@q52`** | **17.31 ms** (`10.6 KB`) | cap 4.38 + rsz 12.16 + enc 0.63 ms (`MAE 2.83`) |
| **Scout `640×360@q45`** | **17.58 ms** (`10.0 KB`) | Fixed `step=2`+`BILINEAR` (old `step=4`: `MAE 9.05`) |
| **GDI `BitBlt` + `DIBSection`** fallback | **31.09 ms avg** (p95 39.21 ms) | Virtual-screen / secondary monitor fallback |
| **Cursor zoom crop** (`640×640` native JPEG) | **5.36 ms avg** (p95 7.28 ms) | DXGI sliced native crop |
| **Perceptual diff** (`dHash` + MSE, 2× sig) | **0.14–0.23 ms** | 64×36 luma thumbnail + 64-bit dHash |
| **`list_windows()`** (13 visible windows) | **0.90 ms avg** | `EnumWindows` + `QueryFullProcessImageNameW` |
| **`list_desktop_items()`** (63 real items) | **9.66 ms** | User + Public Desktop (`SHGetKnownFolderPath`) |
| **`resolve_desktop_item()`** (fuzzy RU/EN) | **0.253 ms/lookup** | Exact -> prefix -> substring -> `SequenceMatcher` |
| **`is_desktop_foreground()`** | **0.068 ms** | `Progman`/`WorkerW` class check |
| **`list_processes()`** (Toolhelp32 + RAM) | **16.62 ms** | Top 10/40 by working set |
| **CoreAudio `status()`** | **6.63 ms cold / 0.135 ms warm** | Raw COM vtable (thread-local + retry) |
| **CoreAudio `list_sessions()`** (4 sessions) | **5.10 ms** | Per-app PID, state, vol, mute |
| **`clipboard_get()`** | **0.51 ms** | `win32clipboard` with contention retry |
| **`move(..., duration_ms=0)`** | **0.48 ms** | Exact pixel landing via `SendInput` virtual coords |
| **`UserOverrideGuard` start + stop** | **1.78 ms** | `WH_MOUSE_LL` + `WH_KEYBOARD_LL` + async dispatcher |

*WebP rejected:* PIL `WEBP (method=0)` encoded in **155.3 ms** (`1280×720`), **22.1 ms** (`960×540`), and **8.3 ms** (`640×360`) — **10–55× slower** than JPEG encode (`0.6–3.0 ms`).
*Downscaler clarity:* Fixed 2× stride + PIL `BILINEAR` avoids `>2×` point-skip aliasing on thin Russian UI text (at `640×360@q52`: `MAE 2.83` & `22 KB` vs old `step=4` `MAE 9.05` & `32 KB` on the same frame).
DXGI vs GDI parity check: `MAE = 4.93/255`.

## Files

- [`_win32.py`](./_win32.py) — Shared 64-bit safe Win32/COM ctypes prototypes, structs (`INPUT` = 40 bytes on x64), `DIVE_MAGIC`, `WDA_EXCLUDEFROMCAPTURE`, DPI init, `com_vcall`/`com_qi`/`com_release`.
- [`capture.py`](./capture.py) — `ScreenCapture` (DXGI Desktop Duplication + GDI `DIBSection` fallback + black-frame guard), `CaptureFrame` coordinate mappers, `compute_frame_signature`, `compute_dhash`, `frame_mse`, `hamming_distance`.
- [`input_ctl.py`](./input_ctl.py) — `SendInput` mouse/keyboard injection stamped with `DIVE_MAGIC`, smooth ease-out cursor glide with `abort_event`, Unicode `KEYEVENTF_UNICODE` typing (Cyrillic/Ukrainian/English/emoji UTF-16LE surrogate pairs), clipboard helpers, `UserOverrideGuard`.
- [`windows_audio.py`](./windows_audio.py) — Window enumeration/focus (`AttachThreadInput`), pure-ctypes CoreAudio COM controller (`CoreAudioController`), `ShellExecuteW` `launch()`, Toolhelp32 `list_processes()`.
- [`__init__.py`](./__init__.py) — Clean public re-exports + `DesktopEngine` facade.
- [`__main__.py`](./__main__.py) — Non-destructive self-test & benchmark CLI (`python -m agydive.engine --iters 15 --move-test`).

## Overlay Integration Helpers

### 1. Hide Overlay from Screen Capture (`WDA_EXCLUDEFROMCAPTURE`)

Call once after creating the transparent overlay canvas HWND (Windows 10 2004+ / Windows 11):

```python
from engine import set_window_exclude_from_capture, get_window_exclude_from_capture

ok = set_window_exclude_from_capture(overlay_hwnd, exclude=True)   # sets WDA_EXCLUDEFROMCAPTURE (0x11)
excluded = get_window_exclude_from_capture(overlay_hwnd)
```

Both GDI `BitBlt` and DXGI Desktop Duplication respect `WDA_EXCLUDEFROMCAPTURE`, so the vision model never sees its own speech bubble covering UI targets. Temporarily pass `exclude=False` only when taking screenshots for visual QA.

### 2. Distinguish Agent Input from Physical User Input (`DIVE_MAGIC`)

Every mouse and keyboard event emitted by `engine.input_ctl` sets `dwExtraInfo = DIVE_MAGIC = 0x44495645` (`'DIVE'`).

- In any low-level hook (`WH_MOUSE_LL` / `WH_KEYBOARD_LL`), ignore events where `(dwExtraInfo & 0xFFFFFFFFFFFFFFFF) == DIVE_MAGIC`.
- `UserOverrideGuard` handles this automatically (verified live even with `ignore_all_injected=False`).

## Public API Summary

### Constants & Helpers
- `DIVE_MAGIC: int = 0x44495645`
- `WDA_NONE = 0x0`, `WDA_MONITOR = 0x1`, `WDA_EXCLUDEFROMCAPTURE = 0x11`
- `ensure_dpi_aware() -> None`
- `get_primary_screen_size() -> tuple[int, int]`
- `get_virtual_screen_rect() -> tuple[int, int, int, int]`
- `get_cursor_pos() -> tuple[int, int]`
- `set_window_exclude_from_capture(hwnd: int, exclude: bool = True) -> bool`
- `get_window_exclude_from_capture(hwnd: int) -> bool`

### Capture (`engine.capture`)
- `ScreenCapture(backend="auto", max_edge=1280, jpeg_quality=75, mse_threshold=2.0, dhash_threshold=1, dxgi_timeout_ms=8)`
  - `.active_backend -> str` (`"dxgi"` or `"gdi"`)
  - `.capture(mode="full"|"active_window"|"cursor_region"|"region", *, region=None, cursor_radius=320, max_edge=-1, jpeg_quality=None, skip_encode_if_unchanged=False, force_gdi=False) -> CaptureFrame`
  - `.capture_full(*, max_edge=-1, jpeg_quality=None, skip_encode_if_unchanged=False, force_gdi=False) -> CaptureFrame`
  - `.capture_active_window(*, max_edge=-1, jpeg_quality=None) -> CaptureFrame`
  - `.capture_around_cursor(radius=320, *, max_edge=None, jpeg_quality=85) -> CaptureFrame`
  - `.capture_region(left, top, width, height, *, max_edge=None, jpeg_quality=85) -> CaptureFrame`
  - `.reset_diff() -> None`, `.close() -> None` (context manager supported)
- `CaptureFrame` (dataclass): `jpeg_bytes`, `orig_left/top/width/height`, `width/height`, `scale_x/y`, `cursor_x/y`, `cursor_img_x/y`, `cursor_norm_x/y`, `foreground_hwnd`, `foreground_title`, `backend`, `changed`, `diff_score`, `dhash`, `capture_ms`, `diff_ms`, `resize_ms`, `encode_ms`, `total_ms`, `timestamp`, `.size_bytes`, `.image_to_screen(ix, iy)`, `.norm_to_screen(nx, ny)`, `.screen_to_image(sx, sy)`, `.screen_to_norm(sx, sy)`.
- `compute_frame_signature(bgra, thumb_w=64, thumb_h=36) -> tuple[np.ndarray, int]`
- `compute_dhash(image_or_bgra) -> int`, `hamming_distance(h1, h2) -> int`, `frame_mse(sig_a, sig_b) -> float`

### Input (`engine.input_ctl`)
- Mouse: `position()`, `move(x, y, *, duration_ms=110, fps=120, abort_event=None)`, `click(x=None, y=None, button="left", *, duration_ms=110, hold_ms=18, abort_event=None)`, `double_click(x=None, y=None, button="left", *, duration_ms=110, hold_ms=25, interval_ms=60, abort_event=None)` (clamped inside `GetDoubleClickTime()`), `right_click(...)`, `middle_click(...)`, `mouse_down(...)`, `mouse_up(...)`, `drag(x1, y1, x2, y2, *, button="left", move_duration_ms=90, drag_duration_ms=200, abort_event=None)`, `drag_path(points, *, button="left", hold=True, duration_ms=700, move_duration_ms=70, abort_event=None, on_point=None)`, `drag_circle(cx, cy, radius_px, *, steps=144, duration_ms=850, start_angle_deg=0.0, button="left", hold=True, close_overshoot_deg=4.0, abort_event=None, on_point=None)`, `drag_infinity(cx, cy, radius_px, *, steps=144, duration_ms=950, button="left", hold=False, abort_event=None, on_point=None)`, `scroll(amount, x=None, y=None, *, duration_ms=80, abort_event=None)`, `hscroll(amount, x=None, y=None, *, duration_ms=80, abort_event=None)`.
- Keyboard: `KEY_MAP`, `EXTENDED_KEYS`, `resolve_vk(token) -> int`, `press(keys, *, repeat=1, hold_ms=15, delay_ms=25)`, `hotkey(keys, ...)`, `key_down(keys)`, `key_up(keys)`, `type_text(text, *, delay_ms=0)`.
- Clipboard: `clipboard_get() -> str`, `clipboard_set(text: str) -> None`, `clipboard_clear() -> None`.
- `UserOverrideGuard(on_override=None, on_emergency_stop=None, *, move_threshold_px=14, ignore_all_injected=True, magic=DIVE_MAGIC, esc_stops=True, enable_keyboard_hook=True, cooldown_ms=250)`:
  - Dispatches callbacks asynchronously on a dedicated `queue.SimpleQueue` worker thread (never blocks `WH_MOUSE_LL`/`WH_KEYBOARD_LL`).
  - `.start(timeout=2.0) -> bool`, `.stop(timeout=1.5) -> None` (context manager supported)
  - `.arm() -> None`, `.disarm() -> None`, `.reset_anchor(pos=None) -> None`
  - `.evaluate_mouse_event(msg, x, y, flags, extra_info) -> str | None`
  - `.evaluate_key_event(msg, vk, flags, extra_info, *, ctrl_down, shift_down) -> str | None`
  - Properties: `.is_running`, `.is_armed`, `.is_overridden`, `.last_override`

### Windows, Desktop & CoreAudio (`engine.windows_audio`)
- Windows: `list_windows(*, include_untitled=False, include_invisible=False, skip_cloaked=True) -> list[WindowInfo]`, `get_foreground_window() -> WindowInfo | None`, `is_desktop_foreground() -> bool`, `find_windows(target: str | int) -> list[WindowInfo]`, `focus_window(target) -> bool`, `minimize_window(target) -> int`, `maximize_window(target) -> int`, `restore_window(target) -> int`, `close_window(target) -> int`, `move_window(target, x, y, width, height) -> int`, `window_action(action, target="", bounds=None) -> dict`.
- Desktop & Explorer: `DesktopItem(name, stem, path, is_dir, is_shortcut, ext, source)`, `get_desktop_dirs() -> list[tuple[str, str]]`, `list_desktop_items(*, include_hidden=False) -> list[DesktopItem]`, `resolve_desktop_item(query: str, *, include_hidden=False, prefer_dirs=False, items=None) -> DesktopItem | None`, `open_path_verified(path_or_query: str, args: str = "", *, prefer_desktop=True, cwd=None, show=True, wait_window_ms=0) -> dict` (resolves `shutil.which` + Windows `App Paths` registry regardless of `prefer_desktop`).
- `CoreAudioController()`: `.status() -> AudioStatus`, `.set_volume(percent) -> AudioStatus`, `.adjust_volume(delta) -> AudioStatus`, `.set_mute(mute, *, also_unmute_sessions=True) -> AudioStatus`, `.media_key(name) -> AudioStatus`, `.list_sessions() -> list[AudioSessionInfo]`, `.set_app_volume(app_name, percent) -> dict`, `.unmute_apps(app_filter="") -> dict`, `.close() -> None` (with device-switch `_with_retry` & `_ThreadAudioState` auto-release).
- Apps/Processes: `launch(target, args="", *, cwd=None, show=True) -> dict`, `list_processes(query="", limit=40) -> list[dict]`.

### Facade
- `DesktopEngine(*, capture_backend="auto", max_edge=1280, jpeg_quality=75, on_override=None, on_emergency_stop=None, move_threshold_px=14)` exposes `.capture`, `.audio`, `.guard`, and `.close()`.

## Self-Test

```powershell
Set-Location C:\Users\<USER>\.gemini\antigravity\scratch\agydive
python -m agydive.engine --iters 15 --move-test
```
