"""Thread-safe 60fps OverlayController driving all AgyDive visual layers."""

from __future__ import annotations

import logging
import math
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .hud_window import HudBarWindow
from .renderer import (
    TRAIL_MAX_POINTS,
    TRAIL_TTL_DRAG_S,
    TRAIL_TTL_GLIDE_S,
    AnnotationItem,
    ClickRipple,
    CursorSpriteRenderer,
    TrailPoint,
    render_annotations_and_effects,
    render_bubble,
)
from .theme import (
    DIVE_THEME,
    CursorState,
    OverlayMode,
    parse_hex_color,
    s_px,
)
from .win32_layered import (
    MSG,
    PM_REMOVE,
    QS_ALLINPUT,
    WM_DISPLAYCHANGE,
    WM_DPICHANGED,
    LayeredSurface,
    enable_dpi_awareness,
    get_dpi_scale,
    get_monitor_work_rect,
    get_real_cursor_pos,
    get_virtual_screen_bounds,
    high_res_timer,
    user32,
)

_INFINITE_WAIT_MS = 0xFFFFFFFF

Rect = Tuple[int, int, int, int]


@dataclass
class OverlayConfig:
    """Configuration options for OverlayController."""

    target_fps: int = 60
    exclude_from_capture: bool = True
    start_visible: bool = False
    show_hud: bool = True
    hud_position: str = "bottom"  # "bottom" | "top"
    hud_margin_px: int = 12
    enable_trails: bool = True
    enable_cursor: bool = True
    enable_bubble: bool = True
    follow_real_cursor: bool = False
    cursor_scale: float = 1.0
    bubble_max_width_px: int = 320
    bubble_fade_after_s: float = 4.5
    spring_stiffness: float = 280.0
    spring_damping: float = 30.0
    model_label: str = "Gemini"
    hud_placeholder: str = "Спроси Project AGY…"
    initial_actor: str = "agydive"
    on_submit: Optional[Callable[[str], None]] = None
    on_mic_toggle: Optional[Callable[[bool], None]] = None
    on_silent_toggle: Optional[Callable[[bool], None]] = None
    on_mode_change: Optional[Callable[[OverlayMode], None]] = None
    on_stop: Optional[Callable[[], None]] = None
    on_pause_toggle: Optional[Callable[[bool], None]] = None
    on_hud_drag: Optional[Callable[[int, int], None]] = None


def _rect_intersection_area(a: Rect, b: Rect) -> int:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0
    return (ix1 - ix0) * (iy1 - iy0)


def place_bubble_rect(
    anchor_xy: Tuple[float, float],
    bubble_size: Tuple[int, int],
    work_rect: Rect,
    *,
    scale: float = 1.0,
    avoid_rects: Tuple[Rect, ...] = (),
) -> Tuple[int, int]:
    """Smart edge-clamping quadrant solver keeping bubble on-screen & clear of targets."""
    bw, bh = bubble_size
    wl, wt, wr, wb = work_rect
    pad = s_px(10, scale)
    ax, ay = anchor_xy
    ox = s_px(26, scale)
    oy = s_px(22, scale)

    # Candidate top-left corners ordered by AgyDive preference: BR, TR, BL, TL, far flanks
    candidates = [
        (ax + ox, ay + oy),
        (ax + ox, ay - oy - bh),
        (ax - ox - bw, ay + oy),
        (ax - ox - bw, ay - oy - bh),
        (ax + ox + s_px(40, scale), ay - bh * 0.5),
        (ax - ox - bw - s_px(40, scale), ay - bh * 0.5),
    ]

    # Small guard zone around the cursor hotspot itself
    cursor_guard: Rect = (
        int(ax - s_px(10, scale)),
        int(ay - s_px(10, scale)),
        int(ax + s_px(24, scale)),
        int(ay + s_px(28, scale)),
    )
    obstacles = (cursor_guard,) + avoid_rects

    best_pos = (int(wl + pad), int(wt + pad))
    best_score = float("inf")

    for idx, (cx, cy) in enumerate(candidates):
        # Clamp strictly inside monitor work area
        x = int(round(max(wl + pad, min(wr - pad - bw, cx))))
        y = int(round(max(wt + pad, min(wb - pad - bh, cy))))
        cand: Rect = (x, y, x + bw, y + bh)

        # Penalize obstacle overlap heavily, plus gentle preference for original order & low shift
        overlap = sum(_rect_intersection_area(cand, ob) for ob in obstacles)
        clamp_shift = abs(x - cx) + abs(y - cy)
        score = overlap * 100.0 + clamp_shift * 0.6 + idx * 18.0
        if score < best_score:
            best_score = score
            best_pos = (x, y)
    return best_pos


def _parse_state(state: CursorState | str) -> CursorState:
    if isinstance(state, CursorState):
        return state
    try:
        return CursorState(str(state).strip().lower())
    except ValueError:
        return CursorState.IDLE


def _parse_mode(mode: OverlayMode | str) -> OverlayMode:
    if isinstance(mode, OverlayMode):
        return mode
    s = str(mode).strip().lower()
    for m in OverlayMode:
        if m.value.lower() == s:
            return m
    return OverlayMode.AUTO


@dataclass
class _SharedState:
    visible: bool = True
    cursor_visible: bool = True
    exclude_from_capture: bool = True
    cursor_state: CursorState = CursorState.IDLE

    # Cursor spring kinematics (virtual screen px)
    target_x: float = 0.0
    target_y: float = 0.0
    cur_x: float = 0.0
    cur_y: float = 0.0
    vel_x: float = 0.0
    vel_y: float = 0.0
    cursor_pos_dirty: bool = False
    dragging: bool = False

    # Bubble state
    bubble_visible: bool = False
    bubble_text: str = ""
    bubble_status: Optional[str] = None
    bubble_action: Optional[str] = None
    bubble_latency_ms: Optional[int] = None
    bubble_streaming: bool = False
    bubble_anchor: Optional[Tuple[float, float]] = None
    bubble_avoid_rect: Optional[Rect] = None
    bubble_created_at: float = 0.0
    bubble_updated_at: float = 0.0
    bubble_ttl_s: float = 4.5
    bubble_fade_start: Optional[float] = None
    bubble_actor: Optional[str] = None
    bubble_silent: bool = False
    bubble_chain_label: Optional[str] = None
    bubble_dirty: bool = False

    # Effects & annotations
    annotations: List[AnnotationItem] = field(default_factory=list)
    trail: List[TrailPoint] = field(default_factory=list)
    ripples: List[ClickRipple] = field(default_factory=list)

    # HUD synced values
    hud_visible: bool = True
    hud_position: str = "bottom"
    hud_click_through: bool = False
    hud_passthrough_dim_active: bool = False
    hud_alpha: int = 255
    hud_pending_restore_focus: bool = False
    mode: OverlayMode = OverlayMode.AUTO
    actor: str = "agydive"
    silent: bool = False
    chain_label: Optional[str] = None
    model_label: str = "Gemini"
    latency_ms: Optional[int] = None
    mic_active: bool = False
    mic_level: float = 0.0
    override_toast: Optional[str] = None
    override_created_at: float = 0.0
    override_ttl_s: float = 3.0
    hud_pending_pos: Optional[Tuple[int, int]] = None
    hud_pending_reset_dock: bool = False
    hud_pending_input_text: Optional[str] = None
    hud_rect: Optional[Rect] = None
    hud_dirty: bool = True

    # Control
    exclude_dirty: bool = False


class OverlayController:
    """Thread-safe controller managing the always-on-top AgyDive overlay."""

    def __init__(self, config: Optional[OverlayConfig] = None) -> None:
        self.config = config or OverlayConfig()
        self._lock = threading.RLock()
        self._lifecycle_lock = threading.Lock()
        self._state = _SharedState(
            visible=bool(self.config.start_visible),
            exclude_from_capture=self.config.exclude_from_capture,
            hud_visible=self.config.show_hud,
            hud_position=self.config.hud_position,
            model_label=self.config.model_label,
            actor=self.config.initial_actor,
            bubble_ttl_s=self.config.bubble_fade_after_s,
        )
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._cb_queue: "queue.SimpleQueue[Optional[Tuple[Callable, tuple]]]" = queue.SimpleQueue()
        self._cb_thread: Optional[threading.Thread] = None
        self._cb_drag_lock = threading.Lock()
        self._cb_pending_drag: Optional[Tuple[int, int]] = None
        self._cb_drag_queued = False
        self._start_error: Optional[Exception] = None
        self._hwnds: Dict[str, int] = {}
        self._hud_surface_ref: Optional[LayeredSurface] = None
        self._style_queue: "queue.SimpleQueue[Tuple[bool, threading.Event, list[bool]]]" = queue.SimpleQueue()
        self._display_dirty = True

        # Performance stats
        self._frames_rendered = 0
        self._avg_frame_ms = 0.0
        self._last_frame_ms = 0.0
        self._measured_fps = 0.0
        self._cpu_percent_est = 0.0
        self._active_layers = 0
        self._last_stat_ts = time.perf_counter()
        self._stat_frame_count = 0
        self._stat_cpu_start = time.process_time()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self, wait_ready: bool = True, timeout: float = 5.0) -> None:
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._ready_event.clear()
            self._wake_event.set()
            self._start_error = None
            self._cb_queue = queue.SimpleQueue()
            with self._cb_drag_lock:
                self._cb_pending_drag = None
                self._cb_drag_queued = False
            self._cb_thread = threading.Thread(target=self._cb_loop, name="AgyDiveCallbacks", daemon=True)
            self._cb_thread.start()
            self._thread = threading.Thread(target=self._run_loop, name="AgyDiveOverlay", daemon=True)
            self._thread.start()
            if wait_ready:
                if not self._ready_event.wait(timeout=timeout):
                    self._stop_locked(timeout=1.0)
                    raise TimeoutError("Overlay thread failed to initialize in time.")
                if self._start_error is not None:
                    err = self._start_error
                    self._stop_locked(timeout=1.0)
                    raise err

    def _stop_locked(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        tid = self._thread_id
        if tid:
            try:
                user32.PostThreadMessageW(tid, 0, 0, 0)
            except Exception:
                pass
        t = self._thread
        if t is not None and t.is_alive() and threading.current_thread() is not t:
            t.join(timeout=timeout)
        self._thread = None
        cbt = self._cb_thread
        if cbt is not None and cbt.is_alive():
            self._cb_queue.put(None)
            if threading.current_thread() is not cbt:
                cbt.join(timeout=min(1.5, timeout))
        self._cb_thread = None

    def stop(self) -> None:
        with self._lifecycle_lock:
            self._stop_locked(timeout=3.0)

    def __enter__(self) -> "OverlayController":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()

    @property
    def hwnds(self) -> Dict[str, int]:
        with self._lock:
            return dict(self._hwnds)

    def set_visible(self, visible: bool) -> None:
        with self._lock:
            self._state.visible = bool(visible)
            self._state.hud_dirty = True
            self._state.bubble_dirty = True
        self._wake()

    def set_exclude_from_capture(self, exclude: bool) -> None:
        with self._lock:
            self._state.exclude_from_capture = bool(exclude)
            self._state.exclude_dirty = True
        self._wake()

    def get_stats(self) -> Dict[str, float]:
        with self._lock:
            return {
                "fps": round(self._measured_fps, 1),
                "avg_frame_ms": round(self._avg_frame_ms, 2),
                "last_frame_ms": round(self._last_frame_ms, 2),
                "cpu_percent_est": round(self._cpu_percent_est, 2),
                "frames_rendered": float(self._frames_rendered),
                "active_layers": float(self._active_layers),
            }

    # ── Cursor & effects ──────────────────────────────────────────────────────

    def move_cursor(self, x: float, y: float, instant: bool = False, trail: bool = True) -> None:
        now = time.perf_counter()
        with self._lock:
            st = self._state
            fx, fy = float(x), float(y)
            if instant or (st.cur_x == 0.0 and st.cur_y == 0.0 and st.target_x == 0.0 and st.target_y == 0.0):
                if trail and self.config.enable_trails and (st.cur_x != 0.0 or st.cur_y != 0.0):
                    if not st.trail or math.hypot(st.cur_x - st.trail[-1].x, st.cur_y - st.trail[-1].y) > 1.0:
                        st.trail.append(TrailPoint(st.cur_x, st.cur_y, now, st.dragging))
                    if math.hypot(fx - st.cur_x, fy - st.cur_y) > 0.5:
                        st.trail.append(TrailPoint(fx, fy, now, st.dragging))
                    if len(st.trail) > TRAIL_MAX_POINTS:
                        st.trail = st.trail[-TRAIL_MAX_POINTS:]
                st.cur_x = fx
                st.cur_y = fy
                st.vel_x = 0.0
                st.vel_y = 0.0
                st.cursor_pos_dirty = True
            st.target_x = fx
            st.target_y = fy
        self._wake()

    def get_cursor_pos(self) -> Tuple[float, float]:
        with self._lock:
            return (self._state.cur_x, self._state.cur_y)

    def set_state(self, state: CursorState | str, status_text: Optional[str] = None) -> None:
        with self._lock:
            self._state.cursor_state = _parse_state(state)
            if status_text is not None:
                self._state.bubble_status = status_text
                self._state.bubble_dirty = True
            self._state.hud_dirty = True
        self._wake()

    def set_cursor_visible(self, visible: bool) -> None:
        with self._lock:
            self._state.cursor_visible = bool(visible)
        self._wake()

    def set_dragging(self, dragging: bool) -> None:
        with self._lock:
            self._state.dragging = bool(dragging)
        self._wake()

    def add_trail_point(self, x: float, y: float, dragging: bool = False) -> None:
        if not self.config.enable_trails:
            return
        now = time.perf_counter()
        with self._lock:
            self._state.trail.append(TrailPoint(float(x), float(y), now, dragging))
            if len(self._state.trail) > TRAIL_MAX_POINTS:
                self._state.trail = self._state.trail[-TRAIL_MAX_POINTS:]
        self._wake()

    def trigger_click(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        button: str = "left",
        label: Optional[str] = None,
    ) -> None:
        now = time.perf_counter()
        with self._lock:
            st = self._state
            rx = float(st.cur_x if x is None else x)
            ry = float(st.cur_y if y is None else y)
            if x is not None and y is not None and math.hypot(rx - st.cur_x, ry - st.cur_y) > 4.0:
                st.target_x = rx
                st.target_y = ry
            st.ripples.append(ClickRipple(rx, ry, button=button.lower(), created_at=now))
            if len(st.ripples) > 6:
                st.ripples = st.ripples[-6:]
            if label:
                st.bubble_action = label.upper()
                st.bubble_dirty = True
        self._wake()

    # ── Floating response bubble ──────────────────────────────────────────────

    def show_bubble(
        self,
        text: str,
        *,
        status: Optional[str] = None,
        action: Optional[str] = None,
        latency_ms: Optional[int] = None,
        ttl_s: Optional[float] = None,
        duration_s: Optional[float] = None,
        actor: Optional[str] = None,
        silent: Optional[bool] = None,
        chain_label: Optional[str] = None,
        streaming: bool = False,
        anchor: Optional[Tuple[float, float]] = None,
        avoid_rect: Optional[Rect] = None,
    ) -> None:
        now = time.perf_counter()
        eff_ttl = duration_s if duration_s is not None else ttl_s
        with self._lock:
            st = self._state
            was_visible = st.bubble_visible
            st.bubble_visible = True
            st.bubble_text = str(text)
            if status is not None:
                st.bubble_status = status
            elif not was_visible:
                st.bubble_status = None
            if action is not None:
                st.bubble_action = action
            elif not was_visible:
                st.bubble_action = None
            if latency_ms is not None:
                st.bubble_latency_ms = int(latency_ms)
                st.latency_ms = int(latency_ms)
                st.hud_dirty = True
            st.bubble_actor = actor if actor is not None else st.actor
            st.bubble_silent = bool(st.silent if silent is None else silent)
            st.bubble_chain_label = chain_label if chain_label is not None else (None if actor is not None else st.chain_label)
            st.bubble_streaming = bool(streaming)
            st.bubble_anchor = anchor
            st.bubble_avoid_rect = avoid_rect
            if not was_visible or st.bubble_fade_start is not None:
                st.bubble_created_at = now
            st.bubble_updated_at = now
            st.bubble_fade_start = None
            st.bubble_ttl_s = self.config.bubble_fade_after_s if eff_ttl is None else float(eff_ttl)
            st.bubble_dirty = True
        self._wake()

    def stream_text(
        self,
        delta_or_full: str,
        *,
        replace: bool = False,
        done: bool = False,
        status: Optional[str] = None,
        action: Optional[str] = None,
        latency_ms: Optional[int] = None,
        ttl_s: Optional[float] = None,
    ) -> None:
        now = time.perf_counter()
        with self._lock:
            st = self._state
            if not st.bubble_visible or st.bubble_fade_start is not None:
                st.bubble_created_at = now
                st.bubble_text = "" if not replace else st.bubble_text
            st.bubble_visible = True
            st.bubble_fade_start = None
            st.bubble_text = delta_or_full if replace else (st.bubble_text + delta_or_full)
            if status is not None:
                st.bubble_status = status
            if action is not None:
                st.bubble_action = action
            if latency_ms is not None:
                st.bubble_latency_ms = int(latency_ms)
                st.latency_ms = int(latency_ms)
                st.hud_dirty = True
            st.bubble_streaming = not done
            st.bubble_updated_at = now
            if ttl_s is not None:
                st.bubble_ttl_s = float(ttl_s)
            st.bubble_dirty = True
        self._wake()

    def set_status(
        self,
        status: Optional[str] = None,
        *,
        action: Optional[str] = None,
        latency_ms: Optional[int] = None,
    ) -> None:
        with self._lock:
            st = self._state
            if status is not None:
                st.bubble_status = status
            if action is not None:
                st.bubble_action = action
            if latency_ms is not None:
                st.bubble_latency_ms = int(latency_ms)
                st.latency_ms = int(latency_ms)
                st.hud_dirty = True
            st.bubble_dirty = True
        self._wake()

    def hide_bubble(self, immediate: bool = False) -> None:
        now = time.perf_counter()
        with self._lock:
            st = self._state
            if not st.bubble_visible:
                return
            if immediate:
                st.bubble_visible = False
                st.bubble_fade_start = None
            else:
                st.bubble_streaming = False
                if st.bubble_fade_start is None:
                    st.bubble_fade_start = now
            st.bubble_dirty = True
        self._wake()

    # ── Guidance annotations ──────────────────────────────────────────────────

    def show_ring(
        self,
        x: float,
        y: float,
        radius: float = 34.0,
        *,
        label: Optional[str] = None,
        ttl_s: float = 5.0,
        color: Optional[str] = None,
        show_arrow: bool = True,
        annotation_id: Optional[str] = None,
    ) -> str:
        r = max(10.0, float(radius))
        rect = (int(round(x - r)), int(round(y - r)), int(round(x + r)), int(round(y + r)))
        return self.show_highlight(
            rect,
            label=label,
            ttl_s=ttl_s,
            color=color,
            show_arrow=show_arrow,
            shape="ring",
            annotation_id=annotation_id,
        )

    def show_highlight(
        self,
        rect: Rect,
        *,
        label: Optional[str] = None,
        ttl_s: float = 5.0,
        color: Optional[str] = None,
        show_arrow: bool = True,
        shape: str = "rect",
        annotation_id: Optional[str] = None,
    ) -> str:
        now = time.perf_counter()
        aid = annotation_id or f"ann-{uuid.uuid4().hex[:8]}"
        rgb = parse_hex_color(color, DIVE_THEME.emerald)
        item = AnnotationItem(
            id=aid,
            shape="ring" if shape == "ring" else "rect",
            rect=(int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])),
            label=label,
            color=rgb,
            show_arrow=bool(show_arrow),
            created_at=now,
            ttl_s=float(ttl_s),
        )
        with self._lock:
            self._state.annotations = [a for a in self._state.annotations if a.id != aid]
            self._state.annotations.append(item)
        self._wake()
        return aid

    def clear_annotations(self, annotation_id: Optional[str] = None) -> None:
        with self._lock:
            if annotation_id is None:
                self._state.annotations.clear()
            else:
                self._state.annotations = [a for a in self._state.annotations if a.id != annotation_id]
        self._wake()

    # ── HUD controls ──────────────────────────────────────────────────────────

    def set_hud_visible(self, visible: bool) -> None:
        with self._lock:
            self._state.hud_visible = bool(visible)
            self._state.hud_dirty = True
        self._wake()

    def set_mode(self, mode: OverlayMode | str, *, notify: bool = False) -> None:
        parsed = _parse_mode(mode)
        with self._lock:
            self._state.mode = parsed
            self._state.hud_dirty = True
        self._wake()
        if notify and self.config.on_mode_change:
            self._safe_call(self.config.on_mode_change, parsed)

    def set_actor(
        self,
        actor: str,
        *,
        silent: Optional[bool] = None,
        chain_label: Optional[str] = None,
    ) -> None:
        """Update the color-coded Project AGY actor badge/aura on the unified HUD."""
        with self._lock:
            self._state.actor = str(actor or "agydive").strip().lower()
            if silent is not None:
                self._state.silent = bool(silent)
            self._state.chain_label = chain_label
            self._state.hud_dirty = True
            self._state.bubble_dirty = True
        self._wake()

    def set_silent(self, silent: bool, *, notify: bool = False) -> None:
        flag = bool(silent)
        with self._lock:
            self._state.silent = flag
            self._state.hud_dirty = True
        self._wake()
        if notify and self.config.on_silent_toggle:
            self._safe_call(self.config.on_silent_toggle, flag)

    def set_callbacks(
        self,
        *,
        on_submit: Optional[Callable[[str], None]] = None,
        on_silent_toggle: Optional[Callable[[bool], None]] = None,
        on_stop: Optional[Callable[[], None]] = None,
        on_mode_change: Optional[Callable[[OverlayMode], None]] = None,
    ) -> None:
        if on_submit is not None:
            self.config.on_submit = on_submit
        if on_silent_toggle is not None:
            self.config.on_silent_toggle = on_silent_toggle
        if on_stop is not None:
            self.config.on_stop = on_stop
        if on_mode_change is not None:
            self.config.on_mode_change = on_mode_change

    def set_model_info(self, model: Optional[str] = None, latency_ms: Optional[int] = None) -> None:
        with self._lock:
            if model is not None:
                self._state.model_label = str(model)
            if latency_ms is not None:
                self._state.latency_ms = int(latency_ms)
            self._state.hud_dirty = True
        self._wake()

    def set_mic_active(self, active: bool, *, notify: bool = False) -> None:
        with self._lock:
            self._state.mic_active = bool(active)
            self._state.hud_dirty = True
        self._wake()
        if notify and self.config.on_mic_toggle:
            self._safe_call(self.config.on_mic_toggle, bool(active))

    def set_mic_level(self, level: float) -> None:
        lv = max(0.0, min(1.0, float(level)))
        with self._lock:
            self._state.mic_level = lv
            self._state.hud_dirty = True
        self._wake()

    def show_override_toast(self, text: str = "User override — пауза", ttl_s: float = 3.0) -> None:
        now = time.perf_counter()
        with self._lock:
            self._state.override_toast = text
            self._state.override_created_at = now
            self._state.override_ttl_s = float(ttl_s)
            self._state.hud_dirty = True
        self._wake()

    def set_hud_position(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        dock: Optional[str] = None,
    ) -> None:
        with self._lock:
            if dock in ("top", "bottom"):
                self._state.hud_position = dock
                self._state.hud_pending_reset_dock = True
                self._state.hud_pending_pos = None
            elif x is not None and y is not None:
                self._state.hud_pending_pos = (int(x), int(y))
                self._state.hud_pending_reset_dock = False
            self._state.hud_dirty = True
        self._wake()

    def set_hud_input_text(self, text: str) -> None:
        with self._lock:
            self._state.hud_pending_input_text = str(text)
            self._state.hud_dirty = True
        self._wake()

    def get_hud_rect(self) -> Optional[Rect]:
        with self._lock:
            return self._state.hud_rect

    def _apply_hud_click_through_sync(self, flag: bool, timeout: float = 0.5) -> bool:
        """Marshal WS_EX_TRANSPARENT mutation onto the owning overlay thread (race & deadlock-free)."""
        if self._thread is None or not self._thread.is_alive():
            return True
        if threading.current_thread() is self._thread:
            surf = self._hud_surface_ref
            return surf.set_click_through(flag) if surf is not None else True
        done = threading.Event()
        result: list[bool] = [True]
        self._style_queue.put((flag, done, result))
        self._wake()
        if not done.wait(timeout=timeout):
            return False
        return result[0]

    def _drain_style_queue(self, hud_win: HudBarWindow) -> None:
        while True:
            try:
                flag, done, result = self._style_queue.get_nowait()
            except queue.Empty:
                break
            try:
                result[0] = hud_win.surface.set_click_through(flag)
            except Exception:
                result[0] = False
            finally:
                done.set()

    def set_hud_click_through(self, enabled: bool) -> bool:
        """Toggle WS_EX_TRANSPARENT on the HUD on the owning thread so clicks pass through."""
        flag = bool(enabled)
        with self._lock:
            self._state.hud_click_through = flag
            if flag:
                self._state.hud_pending_restore_focus = True
            elif self._state.hud_passthrough_dim_active:
                self._state.hud_passthrough_dim_active = False
                self._state.hud_alpha = 255
            self._state.hud_dirty = True
            has_hud = bool(self._hwnds.get("hud", 0))
        if has_hud:
            return self._apply_hud_click_through_sync(flag)
        self._wake()
        return True

    def set_hud_passthrough_dim(self, active: bool, *, dim_alpha: float = 0.25) -> bool:
        """Enable click-through + dim HUD opacity while the agent executes desktop actions."""
        flag = bool(active)
        alpha = int(round(max(0.05, min(1.0, float(dim_alpha))) * 255)) if flag else 255
        with self._lock:
            self._state.hud_click_through = flag
            self._state.hud_passthrough_dim_active = flag
            self._state.hud_alpha = alpha
            if flag:
                self._state.hud_pending_restore_focus = True
            self._state.hud_dirty = True
            has_hud = bool(self._hwnds.get("hud", 0))
        if has_hud:
            return self._apply_hud_click_through_sync(flag)
        self._wake()
        return True

    def restore_hud_focus(self) -> bool:
        """If the HUD input holds focus, blur it and restore the previous external app."""
        with self._lock:
            self._state.hud_pending_restore_focus = True
            self._state.hud_dirty = True
        self._wake()
        return True

    def dodge_hud_for_point(self, x: float, y: float, margin: int = 48) -> str:
        """Flip HUD dock (bottom <-> top) if (x, y) comes near it; returns active dock."""
        m = max(0, int(margin))
        ix, iy = int(round(x)), int(round(y))
        return self.dodge_hud_for_rect(ix - m, iy - m, ix + m, iy + m, margin=0)

    def dodge_hud_for_rect(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        margin: int = 24,
    ) -> str:
        """Flip HUD dock (bottom <-> top) if target rect intersects the HUD footprint."""
        m = max(0, int(margin))
        rx0, ry0 = min(int(x1), int(x2)) - m, min(int(y1), int(y2)) - m
        rx1, ry1 = max(int(x1), int(x2)) + m, max(int(y1), int(y2)) + m
        target: Rect = (rx0, ry0, rx1, ry1)
        cx, cy = (rx0 + rx1) * 0.5, (ry0 + ry1) * 0.5
        work = get_monitor_work_rect(cx, cy)
        scale = get_dpi_scale(cx, cy)

        with self._lock:
            st = self._state
            cur_dock = st.hud_position if st.hud_position in ("top", "bottom") else "bottom"
            hud_r = st.hud_rect
            if hud_r is None:
                # Predict docked pill footprint before first paint
                bw = int(round(678 * scale))
                bh = int(round(88 * scale))
                hx0 = work[0] + (work[2] - work[0] - bw) // 2
                pad = int(round(self.config.hud_margin_px * scale))
                hy0 = work[1] + pad if cur_dock == "top" else work[3] - pad - bh
                hud_r = (hx0, hy0, hx0 + bw, hy0 + bh)
            if _rect_intersection_area(target, hud_r) > 0:
                new_dock = "top" if cur_dock == "bottom" else "bottom"
                st.hud_position = new_dock
                st.hud_pending_reset_dock = True
                st.hud_pending_pos = None
                st.hud_dirty = True
                changed = True
            else:
                new_dock = cur_dock
                changed = False
        if changed:
            self._wake()
        return new_dock

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _wake(self) -> None:
        self._wake_event.set()
        tid = self._thread_id
        if tid:
            try:
                user32.PostThreadMessageW(tid, 0, 0, 0)  # WM_NULL instant wake
            except Exception:
                pass

    def _cb_loop(self) -> None:
        while True:
            item = self._cb_queue.get()
            if item is None:
                break
            fn, args = item
            try:
                fn(*args)
            except Exception:
                pass

    def _safe_call(self, cb, *args) -> None:
        if self._cb_thread is not None and self._cb_thread.is_alive():
            self._cb_queue.put((cb, args))
        else:
            try:
                cb(*args)
            except Exception:
                pass

    def _flush_drag_cb(self) -> None:
        cb = self.config.on_hud_drag
        if not cb:
            return
        with self._cb_drag_lock:
            pos = self._cb_pending_drag
            self._cb_pending_drag = None
            self._cb_drag_queued = False
        if pos is not None:
            cb(pos[0], pos[1])

    def _handle_hud_mode(self, mode: OverlayMode) -> None:
        with self._lock:
            self._state.mode = mode
            if mode == OverlayMode.PAUSE:
                self._state.cursor_state = CursorState.PAUSED
            elif self._state.cursor_state == CursorState.PAUSED:
                self._state.cursor_state = CursorState.IDLE
            self._state.hud_dirty = True
        if self.config.on_mode_change:
            self._safe_call(self.config.on_mode_change, mode)
        elif self.config.on_pause_toggle:
            self._safe_call(self.config.on_pause_toggle, mode == OverlayMode.PAUSE)

    def _handle_hud_mic(self, active: bool) -> None:
        with self._lock:
            self._state.mic_active = active
            self._state.hud_dirty = True
        if self.config.on_mic_toggle:
            self._safe_call(self.config.on_mic_toggle, active)

    def _handle_hud_silent(self, silent: bool) -> None:
        with self._lock:
            self._state.silent = bool(silent)
            self._state.hud_dirty = True
        if self.config.on_silent_toggle:
            self._safe_call(self.config.on_silent_toggle, bool(silent))

    def _handle_hud_stop(self) -> None:
        with self._lock:
            self._state.cursor_state = CursorState.PAUSED
            self._state.mode = OverlayMode.PAUSE
            self._state.hud_dirty = True
            self._state.bubble_dirty = True
        if self.config.on_stop:
            self._safe_call(self.config.on_stop)

    def _handle_hud_submit(self, text: str) -> None:
        if self.config.on_submit:
            self._safe_call(self.config.on_submit, text)

    def _handle_hud_drag(self, x: int, y: int) -> None:
        if not self.config.on_hud_drag:
            return
        with self._cb_drag_lock:
            self._cb_pending_drag = (int(x), int(y))
            if self._cb_drag_queued:
                return
            self._cb_drag_queued = True
        self._safe_call(self._flush_drag_cb)

    def _pump_messages(self) -> None:
        msg = MSG()
        while user32.PeekMessageW(msg, None, 0, 0, PM_REMOVE):
            if msg.message in (WM_DISPLAYCHANGE, WM_DPICHANGED):
                self._display_dirty = True
            user32.TranslateMessage(msg)
            user32.DispatchMessageW(msg)

    def _step_spring(self, dt: float, now: float) -> bool:
        """Advance damped spring kinematics; returns True if cursor moved."""
        st = self._state
        dx = st.target_x - st.cur_x
        dy = st.target_y - st.cur_y
        if abs(dx) < 0.35 and abs(dy) < 0.35 and abs(st.vel_x) < 4.0 and abs(st.vel_y) < 4.0:
            if dx != 0.0 or dy != 0.0:
                st.cur_x = st.target_x
                st.cur_y = st.target_y
                st.vel_x = 0.0
                st.vel_y = 0.0
                return True
            return False

        k = self.config.spring_stiffness
        c = self.config.spring_damping
        steps = 2 if dt > 0.012 else 1
        sdt = dt / steps
        old_x, old_y = st.cur_x, st.cur_y
        for _ in range(steps):
            ax = (st.target_x - st.cur_x) * k - st.vel_x * c
            ay = (st.target_y - st.cur_y) * k - st.vel_y * c
            st.vel_x += ax * sdt
            st.vel_y += ay * sdt
            st.cur_x += st.vel_x * sdt
            st.cur_y += st.vel_y * sdt

        if self.config.enable_trails and math.hypot(st.cur_x - old_x, st.cur_y - old_y) > 1.2:
            st.trail.append(TrailPoint(st.cur_x, st.cur_y, now, st.dragging))
            if len(st.trail) > TRAIL_MAX_POINTS:
                st.trail = st.trail[-TRAIL_MAX_POINTS:]
        return True

    def _run_loop(self) -> None:
        cursor_surf: Optional[LayeredSurface] = None
        bubble_surf: Optional[LayeredSurface] = None
        effects_surf: Optional[LayeredSurface] = None
        hud_win: Optional[HudBarWindow] = None
        try:
            enable_dpi_awareness()
            self._thread_id = threading.get_native_id()
            rx, ry = get_real_cursor_pos()
            work = get_monitor_work_rect(rx, ry)
            scale = get_dpi_scale(rx, ry)

            # Initialize cursor at primary monitor center (subtle landing)
            with self._lock:
                if self._state.cur_x == 0.0 and self._state.cur_y == 0.0:
                    cx = (work[0] + work[2]) * 0.5
                    cy = (work[1] + work[3]) * 0.45
                    self._state.cur_x = self._state.target_x = cx
                    self._state.cur_y = self._state.target_y = cy
                excl = self._state.exclude_from_capture

            cursor_renderer = CursorSpriteRenderer(scale=scale, user_scale=self.config.cursor_scale)
            cursor_surf = LayeredSurface(
                "AgyDiveCursor",
                "AgyDive AI Cursor",
                click_through=True,
                no_activate=True,
                exclude_from_capture=excl,
            )
            bubble_surf = LayeredSurface(
                "AgyDiveBubble",
                "AgyDive Bubble",
                click_through=True,
                no_activate=True,
                exclude_from_capture=excl,
            )
            effects_surf = LayeredSurface(
                "AgyDiveEffects",
                "AgyDive Annotations",
                click_through=True,
                no_activate=True,
                exclude_from_capture=excl,
            )
            hud_win = HudBarWindow(
                scale=scale,
                placeholder=self.config.hud_placeholder,
                model_label=self.config.model_label,
                exclude_from_capture=excl,
                on_submit=self._handle_hud_submit,
                on_mic_toggle=self._handle_hud_mic,
                on_silent_toggle=self._handle_hud_silent,
                on_mode_change=self._handle_hud_mode,
                on_stop=self._handle_hud_stop,
                on_drag=self._handle_hud_drag,
                on_dirty=self._wake,
            )

            with self._lock:
                self._hwnds = {
                    "cursor": cursor_surf.hwnd,
                    "bubble": bubble_surf.hwnd,
                    "annotation": effects_surf.hwnd,
                    "effects": effects_surf.hwnd,
                    "hud": hud_win.hwnd,
                }
                self._hud_surface_ref = hud_win.surface
            self._ready_event.set()

            target_dt = 1.0 / max(15, int(self.config.target_fps))
            last_frame = time.perf_counter()
            last_cursor_render_ts = 0.0
            last_cursor_state: Optional[CursorState] = None
            last_bubble_key: Optional[tuple] = None
            last_bubble_img = None
            last_effects_present = False
            last_topmost_ts = 0.0
            last_visible = False
            cached_vbounds = get_virtual_screen_bounds()
            cached_vbounds_ts = last_frame
            cached_mon_work: dict[tuple[int, int], tuple[float, Rect]] = {}
            timer_cm = None

            def _get_vbounds_cached(ts: float) -> Rect:
                nonlocal cached_vbounds, cached_vbounds_ts
                if self._display_dirty or (ts - cached_vbounds_ts) >= 0.5:
                    cached_vbounds = get_virtual_screen_bounds()
                    cached_vbounds_ts = ts
                return cached_vbounds

            def _get_mon_work_cached(px: float, py: float, ts: float) -> Rect:
                if self._display_dirty:
                    cached_mon_work.clear()
                key = (int(px) // 64, int(py) // 64)
                entry = cached_mon_work.get(key)
                if entry is not None and (ts - entry[0]) < 0.5:
                    return entry[1]
                r = get_monitor_work_rect(px, py)
                if len(cached_mon_work) > 16:
                    cached_mon_work.clear()
                cached_mon_work[key] = (ts, r)
                return r

            while not self._stop_event.is_set():
                # Clear wake event BEFORE reading state so wakes arriving mid-frame are never dropped.
                self._wake_event.clear()
                self._pump_messages()
                self._drain_style_queue(hud_win)
                frame_start = time.perf_counter()
                dt = min(0.05, max(0.001, frame_start - last_frame))
                last_frame = frame_start
                now = frame_start

                # Optional sync to real physical cursor
                if self.config.follow_real_cursor:
                    px, py = get_real_cursor_pos()
                    with self._lock:
                        self._state.target_x = float(px)
                        self._state.target_y = float(py)

                with self._lock:
                    st = self._state
                    if st.exclude_dirty:
                        ex = st.exclude_from_capture
                        cursor_surf.set_exclude_from_capture(ex)
                        bubble_surf.set_exclude_from_capture(ex)
                        effects_surf.set_exclude_from_capture(ex)
                        hud_win.surface.set_exclude_from_capture(ex)
                        st.exclude_dirty = False

                    visible = st.visible
                    if last_visible and not visible:
                        st.trail.clear()
                        st.ripples.clear()
                        st.override_toast = None
                    last_visible = visible
                    cursor_moved = self._step_spring(dt, now) if visible else False
                    cursor_pos_dirty = st.cursor_pos_dirty
                    st.cursor_pos_dirty = False

                    # Prune expired trails, ripples, annotations
                    if st.trail:
                        st.trail = [
                            tp
                            for tp in st.trail
                            if (now - tp.t) < (TRAIL_TTL_DRAG_S if tp.dragging else TRAIL_TTL_GLIDE_S)
                        ]
                    if st.ripples:
                        st.ripples = [rp for rp in st.ripples if (now - rp.created_at) < rp.duration_s]
                    if st.annotations:
                        st.annotations = [
                            a for a in st.annotations if a.ttl_s <= 0 or (now - a.created_at) < a.ttl_s
                        ]

                    # Expire bubble TTL based on wall time even when overlay is hidden.
                    if st.bubble_visible:
                        if (
                            not st.bubble_streaming
                            and st.bubble_ttl_s > 0
                            and st.bubble_fade_start is None
                            and (now - st.bubble_updated_at) >= st.bubble_ttl_s
                        ):
                            st.bubble_fade_start = now
                        if st.bubble_fade_start is not None:
                            fade_out = 1.0 - (now - st.bubble_fade_start) / 0.24
                            if fade_out <= 0.0:
                                st.bubble_visible = False
                                st.bubble_fade_start = None
                    if st.override_toast and (now - st.override_created_at) >= st.override_ttl_s:
                        st.override_toast = None

                    # Snapshot values needed outside lock
                    cur_x, cur_y = st.cur_x, st.cur_y
                    c_state = st.cursor_state
                    c_vis = visible and self.config.enable_cursor and st.cursor_visible
                    anns = list(st.annotations)
                    trail = list(st.trail)
                    ripples = list(st.ripples)

                    # Bubble display & fade calculation
                    b_vis = visible and self.config.enable_bubble and st.bubble_visible
                    b_alpha = 255
                    b_text = st.bubble_text
                    b_status = st.bubble_status
                    b_action = st.bubble_action
                    b_lat = st.bubble_latency_ms
                    b_stream = st.bubble_streaming
                    b_anchor = st.bubble_anchor
                    b_avoid = st.bubble_avoid_rect
                    b_actor = st.bubble_actor
                    b_silent = st.bubble_silent
                    b_chain = st.bubble_chain_label
                    if b_vis:
                        age_in = now - st.bubble_created_at
                        fade_in = min(1.0, age_in / 0.16)
                        fade_out = 1.0
                        if st.bubble_fade_start is not None:
                            fade_out = max(0.0, 1.0 - (now - st.bubble_fade_start) / 0.24)
                        b_alpha = int(max(0.0, min(1.0, fade_in * fade_out)) * 255)
                    b_dirty = st.bubble_dirty
                    st.bubble_dirty = False

                    # Sync HUD values
                    hud_vis = visible and st.hud_visible
                    hud_pos_mode = st.hud_position
                    hud_ct = st.hud_click_through
                    hud_alpha = st.hud_alpha
                    hud_restore_fg = st.hud_pending_restore_focus
                    st.hud_pending_restore_focus = False
                    hud_win.mode = st.mode
                    hud_win.actor = st.actor
                    hud_win.silent = st.silent
                    hud_win.chain_label = st.chain_label
                    hud_win.model_label = st.model_label
                    hud_win.latency_ms = st.latency_ms
                    hud_win.mic_active = st.mic_active
                    hud_win.mic_level = st.mic_level
                    if st.override_toast:
                        ov_age = now - st.override_created_at
                        hud_win.override_toast = st.override_toast
                        fi = min(1.0, ov_age / 0.15)
                        fo = min(1.0, (st.override_ttl_s - ov_age) / 0.35)
                        hud_win.override_alpha = fi * fo
                    else:
                        hud_win.override_toast = None

                    if st.hud_pending_reset_dock:
                        hud_win.set_custom_pos(None)
                        st.hud_pending_reset_dock = False
                    if st.hud_pending_pos is not None:
                        hud_win.set_custom_pos(st.hud_pending_pos)
                        st.hud_pending_pos = None
                    if st.hud_pending_input_text is not None:
                        hud_win.input_text = st.hud_pending_input_text
                        hud_win.caret_pos = len(hud_win.input_text)
                        hud_win.select_all = False
                        st.hud_pending_input_text = None
                    if st.hud_dirty:
                        hud_win._dirty = True
                        st.hud_dirty = False

                # Recompute active monitor work area and DPI scale dynamically on monitor/display change.
                if visible:
                    mon_work_cur = _get_mon_work_cached(cur_x, cur_y, now)
                    if self._display_dirty or mon_work_cur != work:
                        work = mon_work_cur
                        new_scale = get_dpi_scale(cur_x, cur_y)
                        if abs(new_scale - scale) > 0.01:
                            scale = new_scale
                            cursor_renderer = CursorSpriteRenderer(scale=scale, user_scale=self.config.cursor_scale)
                            hud_win.scale = scale
                            hud_win._dirty = True
                            last_bubble_key = None
                            last_cursor_render_ts = 0.0
                        self._display_dirty = False

                active_layers = 0
                did_work = False

                # Keep z-order cleanly above newly popped apps occasionally
                if visible and (now - last_topmost_ts > 1.5):
                    last_topmost_ts = now
                    effects_surf.ensure_topmost()
                    bubble_surf.ensure_topmost()
                    cursor_surf.ensure_topmost()
                    hud_win.surface.ensure_topmost()

                # 1. Effects & Guidance Annotations (lowest overlay z-layer)
                if visible and (anns or trail or ripples):
                    res = render_annotations_and_effects(
                        annotations=anns,
                        trail=trail,
                        ripples=ripples,
                        cursor_xy=(cur_x, cur_y),
                        now=now,
                        scale=scale,
                        screen_bounds=_get_vbounds_cached(now),
                    )
                    if res is not None:
                        eff_img, ex, ey = res
                        effects_surf.present(eff_img, ex, ey, alpha=255)
                        last_effects_present = True
                        active_layers += 1
                        did_work = True
                    elif last_effects_present:
                        effects_surf.hide()
                        last_effects_present = False
                elif last_effects_present:
                    effects_surf.hide()
                    last_effects_present = False

                # 2. Interactive Command HUD (render before bubble so bubble avoids current-frame HUD rect)
                if hud_win.surface.click_through != hud_ct:
                    hud_win.surface.set_click_through(hud_ct)
                if hud_restore_fg and hud_win.input_focused:
                    hud_win.restore_prev_focus()
                mon_work_hud = _get_mon_work_cached(cur_x, cur_y, now) if not hud_win.custom_pos else work
                hud_rendered = hud_win.render_and_present(
                    visible=hud_vis,
                    dock_position=hud_pos_mode,
                    dock_margin_px=self.config.hud_margin_px,
                    work_rect=mon_work_hud,
                    now=now,
                    alpha=hud_alpha,
                )
                if hud_vis:
                    active_layers += 1
                if hud_rendered:
                    did_work = True
                with self._lock:
                    self._state.hud_rect = hud_win.surface.rect if hud_win.surface.visible else None

                # 3. Floating Response Bubble (middle layer, zero re-render on pure move)
                if b_vis:
                    caret_on = b_stream and (int(now * 2.4) % 2 == 0)
                    b_key = (
                        b_text,
                        b_status,
                        b_action,
                        b_lat,
                        c_state,
                        b_stream,
                        caret_on,
                        scale,
                        self.config.bubble_max_width_px,
                        b_actor,
                        b_silent,
                        b_chain,
                    )
                    b_rerendered = b_dirty or b_key != last_bubble_key or last_bubble_img is None
                    if b_rerendered:
                        last_bubble_img = render_bubble(
                            b_text,
                            status=b_status,
                            action=b_action,
                            latency_ms=b_lat,
                            state=c_state,
                            streaming=b_stream,
                            caret_on=caret_on,
                            scale=scale,
                            max_width_logical=self.config.bubble_max_width_px,
                            actor=b_actor,
                            silent=b_silent,
                            chain_label=b_chain,
                        )
                        last_bubble_key = b_key
                        did_work = True
                    anchor = b_anchor if b_anchor is not None else (cur_x, cur_y)
                    mon_work = _get_mon_work_cached(anchor[0], anchor[1], now)
                    avoids: List[Rect] = []
                    if b_avoid is not None:
                        avoids.append(b_avoid)
                    for a in anns:
                        avoids.append(a.rect)
                    if hud_win.surface.visible:
                        avoids.append(hud_win.surface.rect)
                    bx, by = place_bubble_rect(
                        anchor,
                        last_bubble_img.size,
                        mon_work,
                        scale=scale,
                        avoid_rects=tuple(avoids),
                    )
                    if b_rerendered or not bubble_surf.visible:
                        bubble_surf.present(last_bubble_img, bx, by, alpha=b_alpha)
                    else:
                        alpha_arg = b_alpha if (b_alpha < 255 or bubble_surf.constant_alpha != 255) else None
                        bubble_surf.move(bx, by, alpha=alpha_arg)
                    if b_alpha < 255:
                        did_work = True
                    active_layers += 1
                else:
                    bubble_surf.hide()

                # 4. AI Software Cursor (above bubble/annotations for crisp visibility)
                if c_vis:
                    # Animate smoothly at 60fps for active states, ~20fps breathing when idle/watching
                    min_anim_dt = 0.05 if c_state in (CursorState.IDLE, CursorState.WATCHING) else target_dt * 0.9
                    re_render_cur = (
                        c_state != last_cursor_state
                        or not cursor_surf.visible
                        or (now - last_cursor_render_ts) >= min_anim_dt
                    )
                    hx, hy = cursor_renderer.hotspot
                    dst_x = int(round(cur_x - hx))
                    dst_y = int(round(cur_y - hy))
                    if re_render_cur:
                        cur_img = cursor_renderer.render(c_state, now)
                        cursor_surf.present(cur_img, dst_x, dst_y, alpha=255)
                        last_cursor_render_ts = now
                        last_cursor_state = c_state
                        did_work = True
                    elif cursor_moved or cursor_pos_dirty:
                        cursor_surf.move(dst_x, dst_y)
                        did_work = True
                    active_layers += 1
                else:
                    cursor_surf.hide()

                # Performance accounting (under _lock so get_stats() always sees a consistent snapshot)
                frame_ms = (time.perf_counter() - frame_start) * 1000.0
                stat_elapsed = time.perf_counter() - self._last_stat_ts
                with self._lock:
                    if did_work or cursor_moved or cursor_pos_dirty:
                        self._frames_rendered += 1
                        self._stat_frame_count += 1
                        self._last_frame_ms = frame_ms
                        self._avg_frame_ms = (
                            frame_ms
                            if self._avg_frame_ms == 0.0
                            else self._avg_frame_ms * 0.9 + frame_ms * 0.1
                        )
                    self._active_layers = active_layers
                    if stat_elapsed >= 0.5:
                        cpu_now = time.process_time()
                        self._measured_fps = self._stat_frame_count / stat_elapsed
                        self._cpu_percent_est = ((cpu_now - self._stat_cpu_start) / stat_elapsed) * 100.0
                        self._stat_frame_count = 0
                        self._last_stat_ts = time.perf_counter()
                        self._stat_cpu_start = cpu_now

                # Adaptive pacing:
                # - Hidden: release 1ms timer and block INFINITE until woken by state/OS message.
                # - Active animation: hold ref-counted 1ms timer and wait via MsgWaitForMultipleObjects.
                # - Quiet/WATCHING: release 1ms timer and wake gently at ~20fps (50ms).
                is_busy = bool(
                    visible
                    and (
                        anns
                        or trail
                        or ripples
                        or cursor_moved
                        or cursor_pos_dirty
                        or b_stream
                        or (b_vis and b_alpha < 255)
                        or hud_win.needs_animation()
                        or self.config.follow_real_cursor
                        or c_state in (CursorState.LISTENING, CursorState.THINKING, CursorState.ACTING)
                    )
                )
                if is_busy and timer_cm is None:
                    timer_cm = high_res_timer(1)
                    timer_cm.__enter__()
                elif not is_busy and timer_cm is not None:
                    timer_cm.__exit__(None, None, None)
                    timer_cm = None

                if not visible:
                    if not self._wake_event.is_set() and not self._stop_event.is_set():
                        user32.MsgWaitForMultipleObjects(0, None, False, _INFINITE_WAIT_MS, QS_ALLINPUT)
                else:
                    cadence_s = target_dt if is_busy else 0.05
                    sleep_s = cadence_s - (time.perf_counter() - frame_start)
                    wait_ms = max(0, int(sleep_s * 1000.0))
                    if wait_ms > 0 and not self._wake_event.is_set() and not self._stop_event.is_set():
                        user32.MsgWaitForMultipleObjects(0, None, False, wait_ms, QS_ALLINPUT)
        except Exception as exc:
            logging.getLogger("agydive.overlay").exception("Overlay loop exited with error: %s", exc)
            if not self._ready_event.is_set():
                self._start_error = exc
            self._ready_event.set()
        finally:
            while True:
                try:
                    _flag, done, result = self._style_queue.get_nowait()
                except queue.Empty:
                    break
                result[0] = False
                done.set()
            if timer_cm is not None:
                timer_cm.__exit__(None, None, None)
            if hud_win is not None:
                hud_win.destroy()
            if cursor_surf is not None:
                cursor_surf.destroy()
            if bubble_surf is not None:
                bubble_surf.destroy()
            if effects_surf is not None:
                effects_surf.destroy()
            with self._lock:
                self._hud_surface_ref = None
                self._hwnds.clear()
                self._thread_id = 0
