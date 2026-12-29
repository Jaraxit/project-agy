"""Interactive draggable floating Command HUD bar window."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from typing import Callable, Optional, Tuple

from .renderer import HudHitRegions, render_hud_bar
from .theme import MODE_CYCLE, OverlayMode
from .win32_layered import (
    IDC_ARROW,
    IDC_HAND,
    IDC_IBEAM,
    IDC_SIZEALL,
    MA_ACTIVATE,
    MA_NOACTIVATE,
    POINT,
    TME_LEAVE,
    TRACKMOUSEEVENT,
    WM_CHAR,
    WM_KEYDOWN,
    WM_KILLFOCUS,
    WM_LBUTTONDOWN,
    WM_LBUTTONUP,
    WM_MOUSEACTIVATE,
    WM_MOUSELEAVE,
    WM_MOUSEMOVE,
    WM_SETCURSOR,
    WM_SETFOCUS,
    LayeredSurface,
    force_foreground_window,
    get_clipboard_text,
    get_real_cursor_pos,
    get_virtual_screen_bounds,
    set_clipboard_text,
    user32,
)

_log = logging.getLogger("project_agy.agydive.overlay.hud")
MAX_INPUT_CHARS = 1024

VK_BACK = 0x08
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_DELETE = 0x2E
VK_CONTROL = 0x11
VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
VK_X = 0x58
HTCLIENT = 1


def _pt_in_rect(x: int, y: int, r: Tuple[int, int, int, int]) -> bool:
    return r[0] <= x <= r[2] and r[1] <= y <= r[3]


def _unpack_lparam_xy(lp: int) -> Tuple[int, int]:
    x = ctypes.c_short(lp & 0xFFFF).value
    y = ctypes.c_short((lp >> 16) & 0xFFFF).value
    return (int(x), int(y))


class HudBarWindow:
    """Only interactive window in the overlay: draggable pill with input, mic, mode, stop."""

    def __init__(
        self,
        *,
        scale: float,
        placeholder: str,
        model_label: str,
        exclude_from_capture: bool,
        on_submit: Callable[[str], None],
        on_mic_toggle: Callable[[bool], None],
        on_silent_toggle: Callable[[bool], None] | None = None,
        on_mode_change: Callable[[OverlayMode], None],
        on_stop: Callable[[], None],
        on_drag: Callable[[int, int], None],
        on_dirty: Callable[[], None],
    ) -> None:
        self.scale = scale
        self.placeholder = placeholder
        self.model_label = model_label
        self.mode = OverlayMode.AUTO
        self.actor = "agydive"
        self.silent = False
        self.chain_label: Optional[str] = None
        self.latency_ms: Optional[int] = None
        self.mic_active = False
        self.mic_level = 0.0
        self.input_text = ""
        self.caret_pos = 0
        self.select_all = False
        self.input_focused = False
        self.hovered_part: Optional[str] = None
        self.override_toast: Optional[str] = None
        self.override_alpha = 1.0

        self._on_submit = on_submit
        self._on_mic_toggle = on_mic_toggle
        self._on_silent_toggle = on_silent_toggle or (lambda _s: None)
        self._on_mode_change = on_mode_change
        self._on_stop = on_stop
        self._on_drag = on_drag
        self._on_dirty = on_dirty

        self._dragging = False
        self._drag_origin_cursor = (0, 0)
        self._drag_origin_win = (0, 0)
        self._custom_pos: Optional[Tuple[int, int]] = None
        self._prev_fg_hwnd: Optional[int] = None
        self._tracking_leave = False
        self._pending_high_surrogate: Optional[int] = None
        self._hits: Optional[HudHitRegions] = None
        self._win_w = 0
        self._win_h = 0
        self._bar_offset_y = 0
        self._dirty = True
        self._last_render_key: Optional[tuple] = None
        self._last_err_ts = 0.0

        self.surface = LayeredSurface(
            "AgyDiveHudWindow",
            "AgyDive Command HUD",
            click_through=False,
            no_activate=True,
            exclude_from_capture=exclude_from_capture,
            wndproc=self._proc,
        )

    @property
    def hwnd(self) -> int:
        return self.surface.hwnd

    @property
    def custom_pos(self) -> Optional[Tuple[int, int]]:
        return self._custom_pos

    def set_custom_pos(self, pos: Optional[Tuple[int, int]]) -> None:
        self._custom_pos = pos
        self._dirty = True

    def mark_dirty(self) -> None:
        self._dirty = True
        self._on_dirty()

    def hit_test_part(self, lx: int, ly: int) -> Optional[str]:
        if not self._hits:
            return None
        h = self._hits
        if _pt_in_rect(lx, ly, h.stop_btn):
            return "stop"
        if _pt_in_rect(lx, ly, h.silent_btn):
            return "silent"
        if _pt_in_rect(lx, ly, h.mic_btn):
            return "mic"
        if _pt_in_rect(lx, ly, h.mode_pill):
            return "mode"
        if _pt_in_rect(lx, ly, h.input_box):
            return "input"
        if _pt_in_rect(lx, ly, h.drag_zone) or _pt_in_rect(lx, ly, h.bar):
            return "drag"
        return None

    def restore_prev_focus(self) -> bool:
        """Blur HUD input and reliably restore focus to the previous external app."""
        self.input_focused = False
        self.select_all = False
        self.surface.set_no_activate(True)
        prev = self._prev_fg_hwnd
        self._prev_fg_hwnd = None
        restored = False
        if prev and prev != self.hwnd and user32.IsWindow(wintypes.HWND(prev)):
            restored = force_foreground_window(prev)
        self.mark_dirty()
        return restored

    def _restore_prev_focus(self) -> None:
        self.restore_prev_focus()

    def _remember_external_fg(self) -> None:
        fg = user32.GetForegroundWindow()
        if fg and int(fg) != self.hwnd:
            self._prev_fg_hwnd = int(fg)

    def _activate_input_focus(self) -> None:
        self._remember_external_fg()
        self.surface.set_no_activate(False)
        user32.SetForegroundWindow(wintypes.HWND(self.hwnd))
        user32.SetFocus(wintypes.HWND(self.hwnd))
        self.input_focused = True
        self.caret_pos = len(self.input_text)
        self.mark_dirty()

    def _ctrl_down(self) -> bool:
        return bool(user32.GetKeyState(VK_CONTROL) & 0x8000)

    def _handle_keydown(self, vk: int) -> None:
        if not self.input_focused:
            if vk == VK_ESCAPE:
                self._on_stop()
            return
        ctrl = self._ctrl_down()
        if vk == VK_RETURN:
            text = self.input_text.strip()
            self.input_text = ""
            self.caret_pos = 0
            self.select_all = False
            self._restore_prev_focus()
            if text:
                self._on_submit(text)
        elif vk == VK_ESCAPE:
            had_text = bool(self.input_text)
            self.select_all = False
            self._restore_prev_focus()
            if not had_text:
                self._on_stop()
        elif vk == VK_BACK:
            if self.select_all:
                self.input_text = ""
                self.caret_pos = 0
                self.select_all = False
            elif self.caret_pos > 0:
                self.input_text = self.input_text[: self.caret_pos - 1] + self.input_text[self.caret_pos :]
                self.caret_pos -= 1
            self.mark_dirty()
        elif vk == VK_DELETE:
            if self.select_all:
                self.input_text = ""
                self.caret_pos = 0
                self.select_all = False
            elif self.caret_pos < len(self.input_text):
                self.input_text = self.input_text[: self.caret_pos] + self.input_text[self.caret_pos + 1 :]
            self.mark_dirty()
        elif vk == VK_LEFT:
            self.select_all = False
            self.caret_pos = max(0, self.caret_pos - 1)
            self.mark_dirty()
        elif vk == VK_RIGHT:
            self.select_all = False
            self.caret_pos = min(len(self.input_text), self.caret_pos + 1)
            self.mark_dirty()
        elif vk == VK_HOME:
            self.select_all = False
            self.caret_pos = 0
            self.mark_dirty()
        elif vk == VK_END:
            self.select_all = False
            self.caret_pos = len(self.input_text)
            self.mark_dirty()
        elif ctrl and vk == VK_A:
            self.select_all = bool(self.input_text)
            self.caret_pos = len(self.input_text)
            self.mark_dirty()
        elif ctrl and vk == VK_C:
            if self.select_all and self.input_text:
                set_clipboard_text(self.input_text, self.hwnd)
        elif ctrl and vk == VK_X:
            if self.select_all and self.input_text:
                set_clipboard_text(self.input_text, self.hwnd)
                self.input_text = ""
                self.caret_pos = 0
                self.select_all = False
                self.mark_dirty()
        elif ctrl and vk == VK_V:
            clip = get_clipboard_text(self.hwnd).replace("\r", " ").replace("\n", " ")
            if clip:
                if self.select_all:
                    new_text = clip[:MAX_INPUT_CHARS]
                    self.input_text = new_text
                    self.caret_pos = len(new_text)
                    self.select_all = False
                else:
                    room = max(0, MAX_INPUT_CHARS - len(self.input_text))
                    if room > 0:
                        ins = clip[:room]
                        self.input_text = (
                            self.input_text[: self.caret_pos] + ins + self.input_text[self.caret_pos :]
                        )
                        self.caret_pos += len(ins)
                self.mark_dirty()

    def _handle_char(self, ch_code: int) -> None:
        if not self.input_focused:
            return
        # Combine valid UTF-16 surrogate pairs (e.g. typed emoji) and ignore lone surrogates.
        if 0xD800 <= ch_code <= 0xDBFF:
            self._pending_high_surrogate = ch_code
            return
        if 0xDC00 <= ch_code <= 0xDFFF:
            hi = self._pending_high_surrogate
            self._pending_high_surrogate = None
            if hi is None:
                return
            ch_code = 0x10000 + ((hi - 0xD800) << 10) + (ch_code - 0xDC00)
        else:
            self._pending_high_surrogate = None
        if ch_code < 32 or ch_code == 127:
            return
        ch = chr(ch_code)
        if self.select_all:
            self.input_text = ch
            self.caret_pos = 1
            self.select_all = False
        elif len(self.input_text) < MAX_INPUT_CHARS:
            self.input_text = self.input_text[: self.caret_pos] + ch + self.input_text[self.caret_pos :]
            self.caret_pos += 1
        self.mark_dirty()

    def _clamp_custom_pos(self, nx: int, ny: int) -> Tuple[int, int]:
        vb = get_virtual_screen_bounds()
        cx = max(vb[0], min(vb[2] - max(1, self._win_w), int(nx)))
        cy = max(vb[1] - self._bar_offset_y, min(vb[3] - max(1, self._win_h), int(ny)))
        return (cx, cy)

    def _proc(self, hwnd: int, msg: int, wp: int, lp: int) -> int:
        try:
            if msg == WM_MOUSEACTIVATE:
                if self.surface.click_through:
                    return MA_NOACTIVATE
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                lx = pt.x - self.surface.rect[0]
                ly = pt.y - self.surface.rect[1]
                if self.hit_test_part(lx, ly) == "input":
                    # MUST capture previous foreground HWND before Windows activates us!
                    self._remember_external_fg()
                    return MA_ACTIVATE
                return MA_NOACTIVATE

            if msg == WM_SETCURSOR:
                if (lp & 0xFFFF) == HTCLIENT:
                    pt = POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    part = self.hit_test_part(pt.x - self.surface.rect[0], pt.y - self.surface.rect[1])
                    cur_id = (
                        IDC_IBEAM
                        if part == "input"
                        else IDC_HAND
                        if part in ("mode", "mic", "silent", "stop")
                        else IDC_SIZEALL
                        if part == "drag"
                        else IDC_ARROW
                    )
                    user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(cur_id)))
                    return 1

            if msg == WM_MOUSEMOVE:
                if self._dragging:
                    cx, cy = get_real_cursor_pos()
                    nx = self._drag_origin_win[0] + (cx - self._drag_origin_cursor[0])
                    ny = self._drag_origin_win[1] + (cy - self._drag_origin_cursor[1])
                    nx, ny = self._clamp_custom_pos(nx, ny)
                    self._custom_pos = (nx, ny)
                    self.surface.move(nx, ny)
                    self._on_drag(nx, ny)
                    return 0

                if not self._tracking_leave:
                    tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, wintypes.HWND(hwnd), 0)
                    user32.TrackMouseEvent(ctypes.byref(tme))
                    self._tracking_leave = True
                lx, ly = _unpack_lparam_xy(lp)
                part = self.hit_test_part(lx, ly)
                if part != self.hovered_part:
                    self.hovered_part = part
                    self.mark_dirty()
                return 0

            if msg == WM_MOUSELEAVE:
                self._tracking_leave = False
                if self.hovered_part is not None:
                    self.hovered_part = None
                    self.mark_dirty()
                return 0

            if msg == WM_LBUTTONDOWN:
                if self.surface.click_through:
                    return 0
                lx, ly = _unpack_lparam_xy(lp)
                part = self.hit_test_part(lx, ly)
                if part == "input":
                    self._activate_input_focus()
                    return 0
                if self.input_focused:
                    self._restore_prev_focus()
                if part == "mode":
                    idx = MODE_CYCLE.index(self.mode) if self.mode in MODE_CYCLE else 0
                    self.mode = MODE_CYCLE[(idx + 1) % len(MODE_CYCLE)]
                    self._on_mode_change(self.mode)
                    self.mark_dirty()
                    return 0
                if part == "mic":
                    self.mic_active = not self.mic_active
                    self._on_mic_toggle(self.mic_active)
                    self.mark_dirty()
                    return 0
                if part == "silent":
                    self.silent = not self.silent
                    self._on_silent_toggle(self.silent)
                    self.mark_dirty()
                    return 0
                if part == "stop":
                    self._on_stop()
                    self.mark_dirty()
                    return 0
                if part == "drag":
                    self._dragging = True
                    self._drag_origin_cursor = get_real_cursor_pos()
                    self._drag_origin_win = (self.surface.rect[0], self.surface.rect[1])
                    user32.SetCapture(wintypes.HWND(hwnd))
                    return 0
                return 0

            if msg == WM_LBUTTONUP:
                if self._dragging:
                    self._dragging = False
                    user32.ReleaseCapture()
                return 0

            if msg == 0x0215:  # WM_CAPTURECHANGED — clear stuck drag on Alt+Tab / UAC / Win+D
                self._dragging = False
                return 0

            if msg == WM_SETFOCUS:
                self.input_focused = True
                self.mark_dirty()
                return 0

            if msg == WM_KILLFOCUS:
                self._prev_fg_hwnd = None
                self._pending_high_surrogate = None
                if self.input_focused:
                    self.input_focused = False
                    self.select_all = False
                    self.surface.set_no_activate(True)
                    self.mark_dirty()
                return 0

            if msg == WM_KEYDOWN:
                self._handle_keydown(int(wp))
                return 0

            if msg == WM_CHAR:
                self._handle_char(int(wp))
                return 0
        except Exception as exc:
            import time as _t

            now_m = _t.monotonic()
            if now_m - self._last_err_ts >= 5.0:
                self._last_err_ts = now_m
                _log.warning("HUD _proc error (msg=0x%X): %s", msg, exc)
        return user32.DefWindowProcW(wintypes.HWND(hwnd), msg, wp, lp)

    def render_and_present(
        self,
        *,
        visible: bool,
        dock_position: str,
        dock_margin_px: int,
        work_rect: Tuple[int, int, int, int],
        now: float,
        alpha: int = 255,
    ) -> bool:
        """Render HUD if dirty or animating (mic bars, caret blink, override toast)."""
        if not visible:
            if self._dragging:
                self._dragging = False
                user32.ReleaseCapture()
            if self.input_focused:
                self.restore_prev_focus()
            self.surface.hide()
            return False

        clamped_alpha = max(0, min(255, int(alpha)))
        caret_on = self.input_focused and (int(now * 2.0) % 2 == 0)
        mic_busy = self.mic_active and self.mic_level >= 0.03
        anim_bucket = int(now * 30.0) if mic_busy else 0
        toast_key = (self.override_toast, round(self.override_alpha, 2))
        key = (
            self.scale,
            self.mode,
            self.actor,
            self.silent,
            self.chain_label,
            self.input_text,
            self.placeholder,
            self.input_focused,
            self.caret_pos,
            caret_on,
            self.select_all,
            self.mic_active,
            round(self.mic_level, 2) if self.mic_active else 0.0,
            anim_bucket,
            self.model_label,
            self.latency_ms,
            toast_key,
            self.hovered_part,
            dock_position,
            self._custom_pos,
            work_rect,
        )

        need_redraw = self._dirty or key != self._last_render_key or not self.surface.visible
        if need_redraw:
            res = render_hud_bar(
                scale=self.scale,
                mode=self.mode,
                actor=self.actor,
                silent=self.silent,
                chain_label=self.chain_label,
                input_text=self.input_text,
                placeholder=self.placeholder,
                input_focused=self.input_focused,
                caret_pos=self.caret_pos,
                caret_on=caret_on,
                select_all=self.select_all,
                mic_active=self.mic_active,
                mic_level=self.mic_level,
                model_label=self.model_label,
                latency_ms=self.latency_ms,
                override_toast=self.override_toast,
                override_alpha=self.override_alpha,
                hovered_part=self.hovered_part,
                now=now,
            )
            self._hits = res.hits
            self._win_w, self._win_h = res.image.size
            self._bar_offset_y = res.bar_offset_y
            x, y = self._compute_position(dock_position, dock_margin_px, work_rect)
            self.surface.present(res.image, x, y, alpha=clamped_alpha)
            self._last_render_key = key
            self._dirty = False
            return True
        if self.surface.constant_alpha != clamped_alpha:
            self.surface.move(self.surface.rect[0], self.surface.rect[1], alpha=clamped_alpha)
        return False

    def _compute_position(
        self,
        dock_position: str,
        dock_margin_px: int,
        work_rect: Tuple[int, int, int, int],
    ) -> Tuple[int, int]:
        if self._custom_pos is not None:
            clamped = self._clamp_custom_pos(self._custom_pos[0], self._custom_pos[1])
            if clamped != self._custom_pos:
                self._custom_pos = clamped
            return self._custom_pos
        wl, wt, wr, wb = work_rect
        x = wl + (wr - wl - self._win_w) // 2
        margin = int(round(dock_margin_px * self.scale))
        if dock_position.lower() == "top":
            y = wt + margin - self._bar_offset_y
        else:
            bar_h = self._hits.bar[3] - self._hits.bar[1] if self._hits else int(48 * self.scale)
            y = wb - margin - self._bar_offset_y - bar_h
        return (int(x), int(y))

    def needs_animation(self) -> bool:
        return bool((self.mic_active and self.mic_level >= 0.03) or self.input_focused or self.override_toast)

    def destroy(self) -> None:
        self.surface.destroy()
