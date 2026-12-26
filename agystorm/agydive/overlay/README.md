# AgyDive Overlay (`overlay/`)

Silky-smooth 60 fps always-on-top, per-pixel-alpha click-through Windows overlay inspired by OpenAI Skydive.

## Architecture

Pure Python 3.15 + Win32 `UpdateLayeredWindow` (`ctypes`, 64-bit safe prototypes) + 2×/4× supersampled Pillow & vectorized NumPy premultiplied-BGRA uploads — zero external subprocesses, zero compile step, microsecond command latency from `agent`/`voice`.

Five bounded layered HWNDs eliminate full-screen 2560×1440 (14.7 MB) buffer uploads:

| Layer Key | Styles | Click-Through | Behavior |
|---|---|---|---|
| `cursor` | `WS_EX_LAYERED \| WS_EX_TOPMOST \| WS_EX_TOOLWINDOW \| WS_EX_NOACTIVATE \| WS_EX_TRANSPARENT` | Yes | 4× supersampled sleek vector pointer + animated state halo |
| `bubble` | same | Yes | Compact floating response card; re-rendered only when text/state changes, zero-copy move |
| `annotation` / `effects` | same | Yes | Tightly bounded box for guidance rings, highlight rects, Bézier pointer arrows, drag trails, click ripples; hidden (`0 ms`) when empty |
| `hud` | `WS_EX_LAYERED \| WS_EX_TOPMOST \| WS_EX_TOOLWINDOW \| WS_EX_NOACTIVATE` | **No** (only interactive window) | Draggable pill; returns `MA_NOACTIVATE` on buttons/drag, activates keyboard focus only on clicking the input box |

All windows are HiDPI DPI-aware (`DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2`) and default to `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` (`0x11`) so desktop capture never sees the overlay blocking UI targets.

## Quick Run & Tests

```powershell
python -m agydive.overlay.test_overlay
python -m agydive.overlay.demo
python -m agydive.overlay.demo --fps-bench
python -m agydive.overlay.demo --scene a --allow-capture --capture-dir <dir>
python -m agydive.overlay.demo --scene b --allow-capture --capture-dir <dir>
```

## Public API

### `OverlayConfig`

```python
@dataclass
class OverlayConfig:
    target_fps: int = 60
    exclude_from_capture: bool = True
    show_hud: bool = True
    hud_position: str = "bottom"          # "bottom" | "top"
    hud_margin_px: int = 12
    enable_trails: bool = True
    enable_cursor: bool = True
    enable_bubble: bool = True
    follow_real_cursor: bool = False
    cursor_scale: float = 1.0
    bubble_max_width_px: int = 320        # logical px (scaled by DPI)
    bubble_fade_after_s: float = 4.5
    spring_stiffness: float = 280.0
    spring_damping: float = 30.0
    model_label: str = "Gemini"
    hud_placeholder: str = "Спроси AgyDive…"
    on_submit: Optional[Callable[[str], None]] = None
    on_mic_toggle: Optional[Callable[[bool], None]] = None
    on_mode_change: Optional[Callable[[OverlayMode], None]] = None
    on_stop: Optional[Callable[[], None]] = None
    on_pause_toggle: Optional[Callable[[bool], None]] = None
    on_hud_drag: Optional[Callable[[int, int], None]] = None
```

### Enums

- `CursorState`: `IDLE`, `WATCHING`, `LISTENING`, `THINKING`, `ACTING`, `GUIDING`, `PAUSED`
- `OverlayMode`: `AUTO`, `GUIDE`, `ACTION`, `PAUSE`

### `OverlayController` (all methods thread-safe)

Coordinates are **physical virtual-screen pixels** (matching DPI-aware Win32 capture and `SendInput`).

#### Lifecycle & Telemetry
- `start(wait_ready: bool = True, timeout: float = 5.0) -> None`
- `stop() -> None`
- `__enter__() -> OverlayController` / `__exit__(...) -> None`
- `is_running: bool`
- `hwnds: dict[str, int]` (`cursor`, `bubble`, `annotation`, `effects`, `hud`)
- `set_visible(visible: bool) -> None`
- `set_exclude_from_capture(exclude: bool) -> None`
- `get_stats() -> dict[str, float]` (`fps`, `avg_frame_ms`, `last_frame_ms`, `cpu_percent_est`, `frames_rendered`, `active_layers`)

#### AI Software Cursor & Effects
- `move_cursor(x: float, y: float, instant: bool = False, trail: bool = True) -> None`
- `get_cursor_pos() -> tuple[float, float]`
- `set_state(state: CursorState | str, status_text: str | None = None) -> None`
- `set_cursor_visible(visible: bool) -> None`
- `set_dragging(dragging: bool) -> None`
- `add_trail_point(x: float, y: float, dragging: bool = False) -> None`
- `trigger_click(x: float | None = None, y: float | None = None, button: str = "left", label: str | None = None) -> None`

#### Floating Response Bubble
- `show_bubble(text: str, *, status: str | None = None, action: str | None = None, latency_ms: int | None = None, ttl_s: float | None = None, streaming: bool = False, anchor: tuple[float, float] | None = None, avoid_rect: tuple[int, int, int, int] | None = None) -> None`
- `stream_text(delta_or_full: str, *, replace: bool = False, done: bool = False, status: str | None = None, action: str | None = None, latency_ms: int | None = None, ttl_s: float | None = None) -> None`
- `set_status(status: str | None = None, *, action: str | None = None, latency_ms: int | None = None) -> None`
- `hide_bubble(immediate: bool = False) -> None`

#### Guidance Annotations
- `show_ring(x: float, y: float, radius: float = 34.0, *, label: str | None = None, ttl_s: float = 5.0, color: str | None = None, show_arrow: bool = True, annotation_id: str | None = None) -> str`
- `show_highlight(rect: tuple[int, int, int, int], *, label: str | None = None, ttl_s: float = 5.0, color: str | None = None, show_arrow: bool = True, shape: str = "rect", annotation_id: str | None = None) -> str`
- `clear_annotations(annotation_id: str | None = None) -> None`

#### Command HUD Bar
- `set_hud_visible(visible: bool) -> None`
- `set_mode(mode: OverlayMode | str, *, notify: bool = False) -> None`
- `set_model_info(model: str | None = None, latency_ms: int | None = None) -> None`
- `set_mic_active(active: bool, *, notify: bool = False) -> None`
- `set_mic_level(level: float) -> None` (clamped `0.0..1.0`)
- `show_override_toast(text: str = "User override — пауза", ttl_s: float = 3.0) -> None`
- `set_hud_position(x: int | None = None, y: int | None = None, dock: str | None = None) -> None`
- `set_hud_input_text(text: str) -> None`
- `get_hud_rect() -> tuple[int, int, int, int] | None`
- `set_hud_click_through(enabled: bool) -> bool` (instant `WS_EX_TRANSPARENT` toggle on `hud` HWND, `<0.1 ms`; also restores previous focus when enabled)
- `set_hud_passthrough_dim(active: bool, *, dim_alpha: float = 0.25) -> bool` (click-through + dim opacity during agent actions)
- `dodge_hud_for_point(x: float, y: float, margin: int = 48) -> str` (flips `bottom ↔ top` if near HUD; returns active dock)
- `dodge_hud_for_rect(x1: int, y1: int, x2: int, y2: int, margin: int = 24) -> str`
- `restore_hud_focus() -> bool` (blurs HUD input and restores previous external foreground app via `AttachThreadInput` fallback)

### Helpers
- `place_bubble_rect(anchor_xy, bubble_size, work_rect, *, scale=1.0, avoid_rects=()) -> tuple[int, int]`
- `enable_dpi_awareness() -> None`
- `set_window_exclude_from_capture(hwnd: int, exclude: bool) -> bool`
- `get_window_exclude_from_capture(hwnd: int) -> bool`
- `set_window_click_through(hwnd: int, enabled: bool) -> bool`
- `get_window_click_through(hwnd: int) -> bool`
- `WDA_EXCLUDEFROMCAPTURE = 0x11`, `WDA_NONE = 0x00`

## Measured Performance (2560×1440 @ 150% DPI / 24 logical cores)

- **Component render cost:** cursor `0.18 ms`, HUD `1.84 ms`, bubble `2.35 ms`, effects `2.07 ms` (pure-C Pillow `RGBa -> BGRa` packing).
- **Active 4-layer benchmark (`--fps-bench`, glide + bubble + ring + arrow + ripples + mic bars):** `58.2 fps`, `avg_frame_ms = 10.44 ms`, `45.5%` of 1 core (`~1.9%` total machine CPU).
- **Scene A (cursor + streaming bubble + click ripple + animated HUD):** `avg_frame_ms = 4.42 ms` (`last = 1.02 ms`), `40.4%` of 1 core (`~1.7%` total CPU).
- **Scene B (dual annotations + 1123×762 curved arrow):** `51.3 fps`, `avg_frame_ms = 12.59 ms`, `83.3%` of 1 core (`~3.5%` total CPU).
- **Idle (cursor breathing + HUD docked):** `last_frame_ms = 0.71 ms`, `3.05%` of 1 core (`0.13%` total machine CPU).
- **Tests:** `python -m agydive.overlay.test_overlay` — 13/13 passed in `3.15 s` (incl. live `WDA_EXCLUDEFROMCAPTURE` screenshot invisibility check, `set_hud_click_through`, `set_hud_passthrough_dim`, `dodge_hud_for_point`, and `_prev_fg_hwnd` pre-activation capture).
