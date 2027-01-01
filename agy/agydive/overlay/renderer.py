"""Anti-aliased Pillow + NumPy visual renderer for AgyDive overlay."""

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

try:
    from core import __version__ as _AGY_VERSION
except Exception:
    _AGY_VERSION = "2.4.7.2"

from .theme import (
    ACTION_COLORS,
    MODE_COLORS,
    RGB,
    RGBA,
    DIVE_THEME,
    STATE_COLORS,
    STATE_SECONDARY_COLORS,
    CursorState,
    OverlayMode,
    get_theme_version,
    latency_color,
    lerp_rgb,
    load_font,
    parse_hex_color,
    resolve_actor_style,
    rgba,
    s_px,
)


def _text_width(text: str, font) -> float:
    if not text:
        return 0.0
    if hasattr(font, "getlength"):
        return float(font.getlength(text))
    bbox = font.getbbox(text)
    return float(max(0, bbox[2] - bbox[0]))


def _measure_text(
    _draw: Optional[ImageDraw.ImageDraw], text: str, font
) -> Tuple[int, int]:
    if not text:
        return (0, 0)
    bbox = font.getbbox(text)
    return (max(0, int(bbox[2] - bbox[0])), max(0, int(bbox[3] - bbox[1])))


def _truncate_prefix_binary(text: str, font, max_width_px: float, suffix: str = "…") -> str:
    """O(log N) prefix truncation via binary search using font.getlength()."""
    if not text or max_width_px <= 0:
        return ""
    if _text_width(text, font) <= max_width_px:
        return text
    suffix_w = _text_width(suffix, font) if suffix else 0.0
    budget = max_width_px - suffix_w
    if budget <= 0:
        return suffix if suffix_w <= max_width_px else ""
    lo, hi = 0, len(text)
    best = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if _text_width(text[:mid], font) <= budget:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    trimmed = text[:best].rstrip()
    return (trimmed + suffix) if trimmed else (suffix if suffix_w <= max_width_px else "")


def _fit_chain_badge(
    draw: Optional[ImageDraw.ImageDraw],
    text: str,
    font,
    max_width_px: int,
) -> str:
    """Fit a breadcrumb/status string inside `max_width_px`, ALWAYS keeping the rightmost actor visible."""
    if not text or _measure_text(draw, text, font)[0] <= max_width_px:
        return text
    if " → " in text:
        parts = [p.strip() for p in text.split(" → ") if p.strip()]
        if len(parts) >= 2:
            active = parts[-1]
            compact_parents = [p.replace(" (ТИХО)", "") for p in parts[:-1]]
            candidates: list[str] = [" → ".join(compact_parents + [active])]
            for i in range(1, len(parts) - 1):
                candidates.append("… → " + " → ".join(parts[i:]))
                candidates.append("… → " + " → ".join(compact_parents[i:] + [active]))
            candidates.append("… → " + active)
            candidates.append(active)
            for cand in candidates:
                if _measure_text(draw, cand, font)[0] <= max_width_px:
                    return cand
    return _truncate_prefix_binary(text, font, max_width_px, "…")


def _fit_bubble_header_status(
    draw: Optional[ImageDraw.ImageDraw],
    actor_badge_str: str,
    short_status: str,
    font,
    max_width_px: int,
) -> str:
    """Fit `actor_badge · status` inside `max_width_px` without clipping the active actor."""
    if max_width_px <= 0:
        return ""
    full = f"{actor_badge_str} · {short_status}" if (actor_badge_str and short_status) else (actor_badge_str or short_status)
    if _measure_text(draw, full, font)[0] <= max_width_px:
        return full
    if actor_badge_str and short_status:
        fitted_actor = _fit_chain_badge(draw, actor_badge_str, font, max_width_px)
        with_status = f"{fitted_actor} · {short_status}"
        if _measure_text(draw, with_status, font)[0] <= max_width_px:
            return with_status
        return fitted_actor
    return _fit_chain_badge(draw, full, font, max_width_px)


def _draw_text_center(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[float, float],
    text: str,
    font,
    fill: RGBA,
) -> None:
    if not text:
        return
    draw.text(xy, text, font=font, fill=fill, anchor="mm")


def wrap_compact_text(
    text: str,
    font,
    max_width_px: int,
    max_lines: int = 3,
) -> List[str]:
    """Wrap Russian/English text cleanly into at most `max_lines` compact lines."""
    if max_lines <= 0 or not text.strip():
        return []
    lines: List[str] = []
    truncated = False
    paragraphs = text.replace("\r", "").split("\n")
    for p_idx, para in enumerate(paragraphs):
        words = para.split()
        if not words:
            continue
        cur = ""
        for w_idx, word in enumerate(words):
            candidate = f"{cur} {word}".strip() if cur else word
            if _text_width(candidate, font) <= max_width_px or not cur:
                if _text_width(candidate, font) > max_width_px and not cur:
                    lines.append(_truncate_prefix_binary(word, font, max_width_px, "…"))
                    truncated = True
                    cur = ""
                    if len(lines) >= max_lines:
                        break
                else:
                    cur = candidate
            else:
                lines.append(cur)
                if len(lines) >= max_lines:
                    truncated = True
                    cur = ""
                    break
                if _text_width(word, font) > max_width_px:
                    lines.append(_truncate_prefix_binary(word, font, max_width_px, "…"))
                    truncated = True
                    cur = ""
                    if len(lines) >= max_lines:
                        break
                else:
                    cur = word
        if cur and len(lines) < max_lines:
            lines.append(cur)
        elif cur and len(lines) >= max_lines:
            truncated = True
        if len(lines) >= max_lines:
            if p_idx + 1 < len(paragraphs) and any(p.strip() for p in paragraphs[p_idx + 1 :]):
                truncated = True
            if w_idx + 1 < len(words):
                truncated = True
            break

    if lines and truncated and not lines[-1].endswith("…"):
        last = lines[-1].rstrip(" .,;:")
        lines[-1] = _truncate_prefix_binary(last, font, max_width_px, "…")
        if not lines[-1].endswith("…"):
            lines[-1] = (last + "…") if last else "…"
    return lines[:max_lines]


def _rounded_rect_mask(size: Tuple[int, int], box: Tuple[float, float, float, float], radius: float) -> Image.Image:
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle(box, radius=radius, fill=255)
    return mask


def _vertical_gradient(width: int, height: int, top: RGBA, bottom: RGBA) -> Image.Image:
    h = max(1, height)
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    c0 = np.array(top, dtype=np.float32)[None, :]
    c1 = np.array(bottom, dtype=np.float32)[None, :]
    col = np.clip(c0 + (c1 - c0) * t, 0, 255).astype(np.uint8)[:, None, :]
    strip = Image.fromarray(col, mode="RGBA")
    return strip.resize((max(1, width), h), Image.Resampling.NEAREST)


def _fast_shadow_layer(
    size: Tuple[int, int],
    box: Tuple[float, float, float, float],
    radius: float,
    blur: float,
    offset_y: float,
    color: RGBA,
) -> Image.Image:
    """Fast 1/2-res Gaussian shadow (visually identical to full-res, 4-8x faster)."""
    w, h = size
    ds = 2 if (w * h > 40_000 and blur >= 3.0) else 1
    sw, sh = max(4, w // ds), max(4, h // ds)
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = box
    d.rounded_rectangle(
        (x0 / ds, (y0 + offset_y) / ds, x1 / ds, (y1 + offset_y) / ds),
        radius=max(1.0, radius / ds),
        fill=color,
    )
    layer = layer.filter(ImageFilter.GaussianBlur(radius=max(0.5, blur / ds)))
    if ds > 1:
        layer = layer.resize((w, h), Image.Resampling.BILINEAR)
    return layer


@lru_cache(maxsize=48)
def _cached_bubble_backdrop(
    w: int,
    h: int,
    shadow_pad: int,
    radius: int,
    accent: RGB,
    active: bool,
    scale_q: int,
    theme_ver: int,
) -> Image.Image:
    del theme_ver
    s = scale_q / 100.0
    x0, y0 = shadow_pad, shadow_pad
    x1, y1 = w - shadow_pad, h - shadow_pad
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(
        _fast_shadow_layer((w, h), (x0, y0, x1, y1), radius, 7.5 * s, 3.5 * s, DIVE_THEME.shadow_color)
    )
    canvas.alpha_composite(
        _fast_shadow_layer((w, h), (x0, y0, x1, y1), radius, 5.0 * s, 0.0, rgba(accent, 52 if active else 28))
    )
    mask = _rounded_rect_mask((w, h), (x0, y0, x1, y1), radius)
    fill_grad = _vertical_gradient(w, h, DIVE_THEME.glass_bg_elevated, DIVE_THEME.glass_bg)
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    card.paste(fill_grad, (0, 0), mask)

    sheen = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sheen).rounded_rectangle(
        (x0 + s_px(1, s), y0 + s_px(1, s), x1 - s_px(1, s), y0 + s_px(20, s)),
        radius=radius,
        fill=rgba(accent, 22),
    )
    sheen.putalpha(ImageChops.multiply(mask, sheen.getchannel("A")))
    card.alpha_composite(sheen)
    canvas.alpha_composite(card)

    d = ImageDraw.Draw(canvas)
    border_col = accent if active else DIVE_THEME.glass_border[:3]
    border_alpha = DIVE_THEME.chip_border_alpha if active else DIVE_THEME.glass_border[3]
    d.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=radius,
        outline=rgba(border_col, border_alpha),
        width=max(1, int(round(1.2 * s))),
    )
    d.line(
        (x0 + radius, y0 + s_px(1, s), x1 - radius, y0 + s_px(1, s)),
        fill=DIVE_THEME.glass_highlight_top,
        width=max(1, int(round(0.9 * s))),
    )
    return canvas


@lru_cache(maxsize=24)
def _cached_hud_backdrop(
    w: int,
    h: int,
    bx0: int,
    by0: int,
    bx1: int,
    by1: int,
    aura_rgb: RGB,
    aura_alpha: int,
    border_rgb: RGB,
    border_alpha: int,
    scale_q: int,
    theme_ver: int,
) -> Image.Image:
    del theme_ver
    s = scale_q / 100.0
    pill_r = (by1 - by0) * 0.5
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(
        _fast_shadow_layer((w, h), (bx0, by0, bx1, by1), pill_r, 8.5 * s, 4.0 * s, DIVE_THEME.shadow_color)
    )
    canvas.alpha_composite(
        _fast_shadow_layer((w, h), (bx0, by0, bx1, by1), pill_r, 6.0 * s, 0.0, rgba(aura_rgb, aura_alpha))
    )
    mask = _rounded_rect_mask((w, h), (bx0, by0, bx1, by1), pill_r)
    fill_grad = _vertical_gradient(w, h, DIVE_THEME.glass_bg_elevated, DIVE_THEME.glass_bg)
    bar = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bar.paste(fill_grad, (0, 0), mask)
    canvas.alpha_composite(bar)

    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        (bx0, by0, bx1, by1),
        radius=pill_r,
        outline=rgba(border_rgb, border_alpha),
        width=max(1, int(round(1.2 * s))),
    )
    d.line(
        (bx0 + pill_r, by0 + max(1, int(round(1.2 * s))), bx1 - pill_r, by0 + max(1, int(round(1.2 * s)))),
        fill=DIVE_THEME.glass_highlight_top,
        width=max(1, int(round(0.9 * s))),
    )
    return canvas


def _draw_lightning_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill: RGBA) -> None:
    pts = [
        (cx + r * 0.12, cy - r * 1.0),
        (cx - r * 0.72, cy + r * 0.08),
        (cx - r * 0.04, cy + r * 0.08),
        (cx - r * 0.22, cy + r * 1.0),
        (cx + r * 0.72, cy - r * 0.12),
        (cx + r * 0.04, cy - r * 0.12),
    ]
    draw.polygon(pts, fill=fill)


def _draw_mic_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: RGBA, stroke: int) -> None:
    cw = r * 0.48
    ch = r * 0.72
    draw.rounded_rectangle(
        (cx - cw, cy - ch * 1.05, cx + cw, cy + ch * 0.22),
        radius=cw,
        fill=color,
    )
    arc_box = (cx - r * 0.76, cy - r * 0.35, cx + r * 0.76, cy + r * 0.62)
    draw.arc(arc_box, start=0, end=180, fill=color, width=stroke)
    draw.line((cx, cy + r * 0.62, cx, cy + r * 0.98), fill=color, width=stroke)
    draw.line((cx - r * 0.44, cy + r * 0.98, cx + r * 0.44, cy + r * 0.98), fill=color, width=stroke)


def _draw_speaker_icon(
    draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: RGBA, *, muted: bool = False
) -> None:
    # Small speaker cone
    pts = [
        (cx - r * 0.78, cy - r * 0.34),
        (cx - r * 0.34, cy - r * 0.34),
        (cx + r * 0.14, cy - r * 0.76),
        (cx + r * 0.14, cy + r * 0.76),
        (cx - r * 0.34, cy + r * 0.34),
        (cx - r * 0.78, cy + r * 0.34),
    ]
    draw.polygon(pts, fill=color)
    sw = max(1, int(round(r * 0.22)))
    if muted:
        draw.line((cx + r * 0.34, cy - r * 0.36, cx + r * 0.88, cy + r * 0.36), fill=color, width=sw)
        draw.line((cx + r * 0.88, cy - r * 0.36, cx + r * 0.34, cy + r * 0.36), fill=color, width=sw)
    else:
        draw.arc((cx - r * 0.08, cy - r * 0.44, cx + r * 0.62, cy + r * 0.44), start=-55, end=55, fill=color, width=sw)
        draw.arc((cx + r * 0.02, cy - r * 0.72, cx + r * 0.92, cy + r * 0.72), start=-55, end=55, fill=color, width=sw)


def _draw_grip_dots(draw: ImageDraw.ImageDraw, x: float, cy: float, scale: float, color: RGBA) -> None:
    r = max(1.2, 1.45 * scale)
    dx = 5.0 * scale
    dy = 4.6 * scale
    for col in range(2):
        for row in (-1, 0, 1):
            px = x + col * dx
            py = cy + row * dy
            draw.ellipse((px - r, py - r, px + r, py + r), fill=color)


class CursorSpriteRenderer:
    """Renders crisp 4x-supersampled AI cursor sprites and pulsing halo frames."""

    def __init__(self, scale: float = 1.0, user_scale: float = 1.0) -> None:
        self.scale = scale * user_scale
        self.size = s_px(108, self.scale)
        if self.size % 2 == 1:
            self.size += 1
        # Hotspot (tip of arrow) relative to top-left of sprite
        self.hotspot = (self.size // 2, self.size // 2)
        self._theme_version = get_theme_version()
        self._base_arrow = self._build_arrow_sprite()
        self._glow_cache: OrderedDict[Tuple[RGB, int], Image.Image] = OrderedDict()

    def _arrow_polygon(self, ox: float, oy: float, s: float) -> List[Tuple[float, float]]:
        # Sleek modern AgyDive/Figma-inspired asymmetric arrow with crisp waist
        return [
            (ox + 0.0 * s, oy + 0.0 * s),
            (ox + 0.0 * s, oy + 26.5 * s),
            (ox + 7.2 * s, oy + 20.6 * s),
            (ox + 12.2 * s, oy + 31.0 * s),
            (ox + 16.5 * s, oy + 29.0 * s),
            (ox + 11.4 * s, oy + 18.8 * s),
            (ox + 20.6 * s, oy + 18.2 * s),
        ]

    def _build_arrow_sprite(self) -> Image.Image:
        ss = 4
        W = self.size * ss
        hx, hy = self.hotspot[0] * ss, self.hotspot[1] * ss
        s = self.scale * ss * 0.96
        pts = self._arrow_polygon(hx, hy, s)

        canvas = Image.new("RGBA", (W, W), (0, 0, 0, 0))

        # Crisp dark soft shadow offset slightly down-right
        shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        spts = [(p[0] + 1.5 * s, p[1] + 2.8 * s) for p in pts]
        sd.polygon(spts, fill=(4, 10, 24, 165))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3.2 * ss * self.scale))
        canvas.alpha_composite(shadow)

        # Outer dark stroke for contrast over bright white websites
        outline = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        od = ImageDraw.Draw(outline)
        od.polygon(pts, fill=DIVE_THEME.cursor_stroke_outer)
        od.line(pts + [pts[0]], fill=DIVE_THEME.cursor_stroke_outer, width=max(2, int(round(2.4 * s))), joint="curve")
        canvas.alpha_composite(outline)

        # Gradient core fill masked cleanly inside arrow polygon
        mask = Image.new("L", (W, W), 0)
        ImageDraw.Draw(mask).polygon(pts, fill=255)
        grad = _vertical_gradient(
            W,
            W,
            DIVE_THEME.cursor_fill_top,
            DIVE_THEME.cursor_fill_bottom,
        )
        grad.putalpha(mask)
        canvas.alpha_composite(grad)

        # Subtle luminous inner bevel edge
        bevel = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bevel)
        bd.line(
            pts[:2] + [pts[2]],
            fill=(255, 255, 255, 235),
            width=max(1, int(round(0.95 * s))),
        )
        bd.line(
            [pts[0], pts[-1]],
            fill=DIVE_THEME.cursor_stroke_inner,
            width=max(1, int(round(0.95 * s))),
        )
        canvas.alpha_composite(bevel)

        return canvas.resize((self.size, self.size), Image.Resampling.LANCZOS)

    def _get_glow(self, color: RGB, strength_bucket: int) -> Image.Image:
        key = (color, strength_bucket)
        cached = self._glow_cache.get(key)
        if cached is not None:
            self._glow_cache.move_to_end(key)
            return cached
        W = self.size
        hx, hy = self.hotspot
        strength = strength_bucket / 10.0
        glow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        d = ImageDraw.Draw(glow)
        r_tip = 13.0 * self.scale
        d.ellipse((hx - r_tip, hy - r_tip, hx + r_tip, hy + r_tip), fill=rgba(color, int(130 * strength)))
        bx, by = hx + 8.0 * self.scale, hy + 13.0 * self.scale
        rb = 16.0 * self.scale
        d.ellipse((bx - rb, by - rb, bx + rb, by + rb), fill=rgba(color, int(95 * strength)))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=9.0 * self.scale))
        self._glow_cache[key] = glow
        if len(self._glow_cache) > 32:
            self._glow_cache.popitem(last=False)
        return glow

    def render(self, state: CursorState, t: float) -> Image.Image:
        """Render one animated cursor frame for `state` at time `t` seconds."""
        tv = get_theme_version()
        if tv != self._theme_version:
            self._theme_version = tv
            self._base_arrow = self._build_arrow_sprite()
            self._glow_cache.clear()
        primary = STATE_COLORS.get(state, DIVE_THEME.sky)
        secondary = STATE_SECONDARY_COLORS.get(state, DIVE_THEME.indigo)
        if state == CursorState.THINKING:
            pulse = 0.5 + 0.5 * math.sin(t * 5.2)
            glow_col = lerp_rgb(primary, secondary, pulse)
        elif state == CursorState.LISTENING:
            pulse = 0.5 + 0.5 * math.sin(t * 4.5)
            glow_col = lerp_rgb(primary, secondary, 0.25 * pulse)
        else:
            pulse = 0.5 + 0.5 * math.sin(t * (3.0 if state == CursorState.ACTING else 2.1))
            glow_col = primary

        if state in (CursorState.IDLE, CursorState.PAUSED):
            glow_strength = 0.52 + 0.14 * pulse
        else:
            glow_strength = 0.72 + 0.26 * pulse
        # Quantize glow color & strength for fast cache hits (smooth visual steps, zero blur per frame!)
        q_col = (glow_col[0] // 8 * 8, glow_col[1] // 8 * 8, glow_col[2] // 8 * 8)
        q_str = max(4, min(10, int(round(glow_strength * 10))))

        frame = self._get_glow(q_col, q_str).copy()
        hx, hy = self.hotspot
        s = self.scale
        d = ImageDraw.Draw(frame)

        def _glow_ellipse(cx: float, cy: float, rr: float, col: RGB, alpha: int, width: float) -> None:
            if alpha <= 4:
                return
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=rgba(col, int(alpha * 0.28)), width=max(2, int(width * 2.5)))
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=rgba(col, alpha), width=max(1, int(round(width))))

        if state == CursorState.IDLE:
            rr = (10.5 + 2.0 * pulse) * s
            _glow_ellipse(hx, hy, rr, primary, int(80 + 45 * pulse), 1.4 * s)
        elif state in (CursorState.WATCHING, CursorState.LISTENING):
            phase = (t * 0.95) % 1.0
            rr1 = (9.0 + phase * 24.0) * s
            _glow_ellipse(hx, hy, rr1, primary, int((1.0 - phase) * 200), 2.0 * s)
            rr2 = (10.5 + 2.0 * pulse) * s
            _glow_ellipse(hx, hy, rr2, secondary, 180, 1.5 * s)
        elif state == CursorState.THINKING:
            angle = (t * 250.0) % 360.0
            rr = 17.5 * s
            box = (hx - rr, hy - rr, hx + rr, hy + rr)
            d.ellipse(box, outline=rgba(primary, 52), width=max(1, int(1.8 * s)))
            d.arc(box, start=angle, end=angle + 115, fill=rgba(primary, 90), width=max(3, int(4.4 * s)))
            d.arc(box, start=angle, end=angle + 115, fill=rgba(primary, 245), width=max(2, int(2.4 * s)))
            d.arc(box, start=angle + 185, end=angle + 255, fill=rgba(secondary, 215), width=max(2, int(2.1 * s)))
        elif state == CursorState.ACTING:
            phase = (t * 1.6) % 1.0
            rr1 = (11.0 + 13.0 * phase) * s
            _glow_ellipse(hx, hy, rr1, secondary, int((1.0 - phase) * 190), 1.8 * s)
            rr2 = (10.0 + 2.5 * pulse) * s
            _glow_ellipse(hx, hy, rr2, primary, 228, 2.0 * s)
        elif state == CursorState.GUIDING:
            rr = (12.0 + 3.0 * pulse) * s
            _glow_ellipse(hx, hy, rr, primary, 225, 2.0 * s)
            rr_in = 4.2 * s
            d.ellipse((hx - rr_in, hy - rr_in, hx + rr_in, hy + rr_in), fill=rgba(primary, 185))
        elif state == CursorState.PAUSED:
            rr = (13.0 + 1.5 * pulse) * s
            _glow_ellipse(hx, hy, rr, primary, 198, 2.0 * s)
            px, py = hx + 22.0 * s, hy + 22.0 * s
            pr = 7.0 * s
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(15, 23, 42, 242), outline=rgba(primary, 238), width=max(1, int(1.5 * s)))
            bw = 1.6 * s
            bh = 3.6 * s
            d.rectangle((px - bw * 1.6, py - bh, px - bw * 0.35, py + bh), fill=rgba(primary, 255))
            d.rectangle((px + bw * 0.35, py - bh, px + bw * 1.6, py + bh), fill=rgba(primary, 255))

        frame.alpha_composite(self._base_arrow)
        dr = max(1.4, 2.0 * s)
        d.ellipse((hx - dr, hy - dr, hx + dr, hy + dr), fill=rgba(primary, 245))
        return frame


def render_bubble(
    text: str,
    *,
    status: str | None = None,
    action: str | None = None,
    latency_ms: int | None = None,
    state: CursorState = CursorState.IDLE,
    streaming: bool = False,
    caret_on: bool = True,
    scale: float = 1.0,
    max_width_logical: int = 320,
    actor: str | None = None,
    silent: bool = False,
    chain_label: str | None = None,
) -> Image.Image:
    """Render a compact floating AgyDive response bubble with cached glass backdrop."""
    s = scale

    font_body = load_font("semibold", int(round(13.5 * s)))
    font_status = load_font("semibold", int(round(10.5 * s)))
    font_chip = load_font("bold", int(round(9.5 * s)))

    pad_x = s_px(13, s)
    pad_y = s_px(10, s)
    shadow_pad = s_px(14, s)
    max_w = s_px(max_width_logical, s)
    min_w = s_px(116, s)

    actor_badge_str = ""
    actor_rgb: RGB | None = None
    if actor or chain_label:
        actor_badge_str, actor_rgb = resolve_actor_style(actor, silent=silent, chain_label=chain_label)
    accent = actor_rgb if actor_rgb is not None else STATE_COLORS.get(state, DIVE_THEME.cyan)
    action_key = (action or "").strip().upper()
    action_rgb = ACTION_COLORS.get(action_key, DIVE_THEME.cyan)

    raw_status = (status or "").strip()
    if not raw_status and not latency_ms and state == CursorState.LISTENING:
        raw_status = "Слушаю"
    elif not raw_status and not latency_ms and state == CursorState.THINKING:
        raw_status = "Думаю…"
    elif not raw_status and not latency_ms and state == CursorState.PAUSED:
        raw_status = "Пауза"

    status_str = f"{actor_badge_str} · {raw_status}" if (actor_badge_str and raw_status) else (actor_badge_str or raw_status)
    latency_str = f"{int(latency_ms)} ms" if latency_ms is not None else ""

    has_header = bool(status_str or latency_str or action_key)
    dot_r = 3.2 * s
    dot_lead_w = int(round(dot_r * 2 + 5.5 * s)) if status_str else 0
    lat_icon_w = s_px(11.0, s) if latency_str else 0
    lat_tw = _measure_text(None, latency_str, font_status)[0] if latency_str else 0
    lat_gap_w = s_px(9, s) if (status_str and latency_str) else 0
    lat_total_w = (lat_gap_w + lat_icon_w + lat_tw) if latency_str else 0

    chip_w = 0
    chip_h = s_px(17, s)
    if action_key:
        tw, _ = _measure_text(None, action_key, font_chip)
        chip_w = tw + s_px(13, s)

    status_tw = _measure_text(None, status_str, font_status)[0] if status_str else 0
    status_total_w = (dot_lead_w + status_tw) if status_str else 0
    header_gap = s_px(10, s) if ((status_total_w or lat_total_w) and chip_w) else 0
    header_content_w = int(math.ceil(status_total_w + lat_total_w + header_gap + chip_w))
    header_h = s_px(18, s) if has_header else 0

    body_text = text.strip()
    lines = wrap_compact_text(body_text, font_body, max_w - pad_x * 2, max_lines=3)
    line_h = s_px(18.5, s)
    max_line_w = 0
    for idx, ln in enumerate(lines):
        lw, _ = _measure_text(None, ln, font_body)
        if streaming and idx == len(lines) - 1:
            lw += s_px(8, s)
        max_line_w = max(max_line_w, lw)

    body_h = len(lines) * line_h if lines else 0
    mid_gap = s_px(5, s) if (has_header and lines) else 0

    # Allow slight extra header width so delegation chains + WATCH status + latency + chip fit cleanly!
    header_max_w = max(max_w, s_px(480, s))
    desired_w = int(math.ceil(max(header_content_w, max_line_w))) + pad_x * 2
    card_w = int(max(min_w, min(header_max_w if header_content_w > max_line_w else max_w, desired_w)))
    # Quantize width slightly to 8px steps for high backdrop cache hit rate while streaming
    card_w = ((card_w + 7) // 8) * 8

    # Hard-fit header status text strictly inside remaining budget so it NEVER overlaps latency or chip!
    if status_str:
        avail_status_w = int((card_w - pad_x * 2) - dot_lead_w - lat_total_w - header_gap - chip_w)
        status_str = _fit_bubble_header_status(None, actor_badge_str, raw_status, font_status, max(0, avail_status_w))
        if not status_str:
            lat_gap_w = 0
            lat_total_w = (lat_icon_w + lat_tw) if latency_str else 0

    card_h = pad_y * 2 + header_h + mid_gap + body_h
    if not has_header and not lines:
        card_h = s_px(32, s)

    W = card_w + shadow_pad * 2
    H = card_h + shadow_pad * 2
    x0, y0 = shadow_pad, shadow_pad
    x1 = x0 + card_w
    radius = s_px(13, s)

    canvas = _cached_bubble_backdrop(
        W, H, shadow_pad, radius, accent, state != CursorState.IDLE, int(round(s * 100)), get_theme_version()
    ).copy()
    draw = ImageDraw.Draw(canvas)

    # Header row
    cy = y0 + pad_y
    if has_header:
        hx = x0 + pad_x
        h_mid = cy + header_h * 0.5
        if status_str:
            dot_col = (
                DIVE_THEME.amber
                if state == CursorState.PAUSED
                else DIVE_THEME.emerald
                if state == CursorState.GUIDING
                else accent
            )
            draw.ellipse(
                (hx - dot_r * 0.45, h_mid - dot_r * 1.45, hx + dot_r * 2.45, h_mid + dot_r * 1.45),
                fill=rgba(dot_col, 72),
            )
            draw.ellipse((hx, h_mid - dot_r, hx + dot_r * 2, h_mid + dot_r), fill=rgba(dot_col, 255))
            hx += dot_lead_w
            tw, _ = _measure_text(draw, status_str, font_status)
            draw.text((hx, h_mid), status_str, font=font_status, fill=DIVE_THEME.text_secondary, anchor="lm")
            hx += tw
        if latency_str:
            hx += lat_gap_w
            lat_col = latency_color(latency_ms)
            _draw_lightning_icon(draw, hx + 4 * s, h_mid, 4.2 * s, rgba(lat_col, 250))
            hx += lat_icon_w
            draw.text((hx, h_mid), latency_str, font=font_status, fill=rgba(lat_col, 240), anchor="lm")

        if action_key:
            cx0 = x1 - pad_x - chip_w
            cy0 = int(round(h_mid - chip_h * 0.5))
            cx1 = x1 - pad_x
            cy1 = cy0 + chip_h
            chip_bg = lerp_rgb((10, 16, 28), action_rgb, 0.24)
            draw.rounded_rectangle(
                (cx0, cy0, cx1, cy1),
                radius=chip_h * 0.5,
                fill=rgba(chip_bg, 236),
                outline=rgba(action_rgb, 210),
                width=max(1, int(round(1.05 * s))),
            )
            _draw_text_center(
                draw,
                ((cx0 + cx1) * 0.5, (cy0 + cy1) * 0.5 + 0.3 * s),
                action_key,
                font_chip,
                rgba(lerp_rgb(action_rgb, (255, 255, 255), 0.52), 255),
            )
        cy += header_h + mid_gap

    # Body text
    for idx, ln in enumerate(lines):
        ly = cy + idx * line_h + line_h * 0.48
        draw.text((x0 + pad_x, ly), ln, font=font_body, fill=DIVE_THEME.text_primary, anchor="lm")
        if streaming and caret_on and idx == len(lines) - 1:
            lw, _ = _measure_text(draw, ln, font_body)
            cx_bar = x0 + pad_x + lw + s_px(3, s)
            draw.rounded_rectangle(
                (cx_bar, ly - 6.5 * s, cx_bar + 2.2 * s, ly + 6.5 * s),
                radius=1.1 * s,
                fill=rgba(DIVE_THEME.cyan, 245),
            )

    return canvas


def _eval_quad_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    steps: int = 28,
) -> List[Tuple[float, float]]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


@dataclass
class AnnotationItem:
    id: str
    shape: str  # "ring" | "rect"
    rect: Tuple[int, int, int, int]  # (x0, y0, x1, y1) virtual screen coords
    label: str | None = None
    color: RGB = DIVE_THEME.emerald
    show_arrow: bool = True
    created_at: float = 0.0
    ttl_s: float = 5.0


TRAIL_MAX_POINTS = 160
TRAIL_TTL_GLIDE_S = 1.65
TRAIL_TTL_DRAG_S = 1.80


@dataclass
class TrailPoint:
    x: float
    y: float
    t: float
    dragging: bool = False


@dataclass
class ClickRipple:
    x: float
    y: float
    button: str
    created_at: float
    duration_s: float = 0.52


def render_annotations_and_effects(
    *,
    annotations: Sequence[AnnotationItem],
    trail: Sequence[TrailPoint],
    ripples: Sequence[ClickRipple],
    cursor_xy: Tuple[float, float],
    now: float,
    scale: float,
    screen_bounds: Tuple[int, int, int, int],
) -> Optional[Tuple[Image.Image, int, int]]:
    """Render tight bounding-box layer containing active annotations, arrows, trails & ripples."""
    if not annotations and not trail and not ripples:
        return None

    # Compute tight virtual-screen bounding box around all active primitives
    pad = s_px(76, scale)
    xs: List[float] = []
    ys: List[float] = []

    for ann in annotations:
        x0, y0, x1, y1 = ann.rect
        xs.extend([x0 - pad, x1 + pad])
        ys.extend([y0 - pad - s_px(38, scale), y1 + pad + s_px(38, scale)])
        if ann.show_arrow:
            xs.append(cursor_xy[0] - pad)
            ys.append(cursor_xy[1] - pad)
            xs.append(cursor_xy[0] + pad)
            ys.append(cursor_xy[1] + pad)

    for tp in trail:
        xs.extend([tp.x - s_px(24, scale), tp.x + s_px(24, scale)])
        ys.extend([tp.y - s_px(24, scale), tp.y + s_px(24, scale)])

    rip_pad = s_px(66, scale)
    for rp in ripples:
        xs.extend([rp.x - rip_pad, rp.x + rip_pad])
        ys.extend([rp.y - rip_pad, rp.y + rip_pad])

    if not xs:
        return None

    bx0 = max(screen_bounds[0], int(math.floor(min(xs))))
    by0 = max(screen_bounds[1], int(math.floor(min(ys))))
    bx1 = min(screen_bounds[2], int(math.ceil(max(xs))))
    by1 = min(screen_bounds[3], int(math.ceil(max(ys))))
    w = bx1 - bx0
    h = by1 - by0
    if w <= 2 or h <= 2:
        return None

    # Fast 1x multi-stroke luminous bloom (zero GaussianBlur per frame -> ~1-2ms!)
    s = scale
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(out, "RGBA")

    def lx(vx: float) -> float:
        return vx - bx0

    def ly(vy: float) -> float:
        return vy - by0

    def _glow_line(pts, col: RGB, alpha: int, core_w: float, joint: str = "curve", casing: bool = False) -> None:
        if alpha <= 4:
            return
        cw = max(1, int(round(core_w)))
        draw.line(pts, fill=rgba(col, int(alpha * 0.16)), width=cw + max(4, int(round(7.0 * s))), joint=joint)
        if casing:
            draw.line(pts, fill=rgba((8, 14, 28), int(alpha * 0.45)), width=cw + max(3, int(round(3.8 * s))), joint=joint)
        else:
            draw.line(pts, fill=rgba(col, int(alpha * 0.34)), width=cw + max(2, int(round(3.5 * s))), joint=joint)
        draw.line(pts, fill=rgba(lerp_rgb(col, (255, 255, 255), 0.36), alpha), width=cw, joint=joint)

    def _glow_ellipse(box, col: RGB, alpha: int, core_w: float, fill: RGBA | None = None, casing: bool = False) -> None:
        if alpha <= 4:
            return
        cw = max(1, int(round(core_w)))
        draw.ellipse(box, fill=fill, outline=rgba(col, int(alpha * 0.16)), width=cw + max(4, int(round(7.0 * s))))
        if casing:
            draw.ellipse(box, outline=rgba((8, 14, 28), int(alpha * 0.45)), width=cw + max(3, int(round(3.6 * s))))
        else:
            draw.ellipse(box, outline=rgba(col, int(alpha * 0.36)), width=cw + max(2, int(round(3.2 * s))))
        draw.ellipse(box, outline=rgba(lerp_rgb(col, (255, 255, 255), 0.36), alpha), width=cw)

    def _glow_rrect(box, radius: float, col: RGB, alpha: int, core_w: float, fill: RGBA | None = None, casing: bool = False) -> None:
        if alpha <= 4:
            return
        cw = max(1, int(round(core_w)))
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=rgba(col, int(alpha * 0.16)), width=cw + max(4, int(round(7.0 * s))))
        if casing:
            draw.rounded_rectangle(box, radius=radius, outline=rgba((8, 14, 28), int(alpha * 0.45)), width=cw + max(3, int(round(3.6 * s))))
        else:
            draw.rounded_rectangle(box, radius=radius, outline=rgba(col, int(alpha * 0.36)), width=cw + max(2, int(round(3.2 * s))))
        draw.rounded_rectangle(box, radius=radius, outline=rgba(lerp_rgb(col, (255, 255, 255), 0.36), alpha), width=cw)

    # 1. Drag / glide trail — bucketed contiguous polylines (joint="curve") avoid vertex beads & 3x overdraw.
    if len(trail) >= 2:
        runs: List[Tuple[bool, int, List[Tuple[float, float]]]] = []
        n_buckets = 6
        for i in range(1, len(trail)):
            p0, p1 = trail[i - 1], trail[i]
            max_age = TRAIL_TTL_DRAG_S if p1.dragging else TRAIL_TTL_GLIDE_S
            age = now - p1.t
            if age >= max_age:
                continue
            life = max(0.0, 1.0 - age / max_age)
            bucket = max(0, min(n_buckets - 1, int(life * n_buckets)))
            pt0 = (lx(p0.x), ly(p0.y))
            pt1 = (lx(p1.x), ly(p1.y))
            # Skip sub-pixel jitter segments to reduce polyline vertex count
            if runs and runs[-1][0] == p1.dragging and runs[-1][1] == bucket:
                prev_pt = runs[-1][2][-1]
                if (pt1[0] - prev_pt[0]) ** 2 + (pt1[1] - prev_pt[1]) ** 2 >= 2.25 or i == len(trail) - 1:
                    runs[-1][2].append(pt1)
            else:
                runs.append((p1.dragging, bucket, [pt0, pt1]))

        for is_drag, bucket, pts in runs:
            if len(pts) < 2:
                continue
            life_mid = (bucket + 0.5) / n_buckets
            col = DIVE_THEME.violet if is_drag else DIVE_THEME.cyan
            base_w = 5.2 if is_drag else 3.2
            lw = max(1.0, base_w * (0.30 + 0.70 * life_mid) * s)
            alpha = int((life_mid ** 1.15) * (210 if is_drag else 175))
            if bucket >= 2:
                _glow_line(pts, col, alpha, lw, joint="curve")
            else:
                # Faint tail uses 1 crisp pass to cut fill-rate overhead
                draw.line(pts, fill=rgba(col, alpha), width=max(1, int(round(lw))), joint="curve")

    # 2. Annotations (ring / rounded highlight + curved pointer arrow + label pill)
    font_lbl = load_font("semibold", int(round(12.0 * s)))
    for ann in annotations:
        age = max(0.0, now - ann.created_at)
        if ann.ttl_s > 0 and age >= ann.ttl_s:
            continue
        fade_in = min(1.0, age / 0.18)
        fade_out = 1.0
        if ann.ttl_s > 0:
            rem = ann.ttl_s - age
            if rem < 0.45:
                fade_out = max(0.0, rem / 0.45)
        alpha_f = fade_in * fade_out
        if alpha_f <= 0.02:
            continue

        col = ann.color
        pulse = 0.5 + 0.5 * math.sin(now * 4.4)
        rx0, ry0, rx1, ry1 = ann.rect
        cx = (rx0 + rx1) * 0.5
        cy = (ry0 + ry1) * 0.5
        rw = max(12.0, rx1 - rx0)
        rh = max(12.0, ry1 - ry0)

        if ann.shape == "ring":
            rad = max(rw, rh) * 0.5
            phase = (now * 0.85) % 1.0
            pr = rad + phase * 18.0 * scale
            pa = int((1.0 - phase) * 165 * alpha_f)
            _glow_ellipse((lx(cx) - pr, ly(cy) - pr, lx(cx) + pr, ly(cy) + pr), col, pa, 1.7 * s)

            cr = rad + 2.0 * pulse * scale
            fill_a = int((26 + 14 * pulse) * alpha_f)
            _glow_ellipse(
                (lx(cx) - cr, ly(cy) - cr, lx(cx) + cr, ly(cy) + cr),
                col,
                int(248 * alpha_f),
                2.5 * s,
                fill=rgba(col, fill_a),
                casing=True,
            )
            tick_len = 6.0 * s
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                t0 = (lx(cx) + dx * (cr - tick_len * 0.35), ly(cy) + dy * (cr - tick_len * 0.35))
                t1 = (lx(cx) + dx * (cr + tick_len * 0.65), ly(cy) + dy * (cr + tick_len * 0.65))
                draw.line((*t0, *t1), fill=rgba((255, 255, 255), int(218 * alpha_f)), width=max(1, int(round(1.8 * s))))
        else:
            pad_box = 4.0 * scale
            ex0, ey0 = lx(rx0 - pad_box), ly(ry0 - pad_box)
            ex1, ey1 = lx(rx1 + pad_box), ly(ry1 + pad_box)
            rr = min(s_px(12, s), (ex1 - ex0) * 0.28, (ey1 - ey0) * 0.28)
            expand = (2.0 + 7.0 * ((now * 0.85) % 1.0)) * s
            p_alpha = int((1.0 - ((now * 0.85) % 1.0)) * 140 * alpha_f)
            _glow_rrect((ex0 - expand, ey0 - expand, ex1 + expand, ey1 + expand), rr + expand * 0.5, col, p_alpha, 1.6 * s)
            _glow_rrect((ex0, ey0, ex1, ey1), rr, col, int(248 * alpha_f), 2.5 * s, fill=rgba(col, int((24 + 12 * pulse) * alpha_f)), casing=True)

        if ann.show_arrow:
            sx, sy = cursor_xy
            dx = cx - sx
            dy = cy - sy
            dist = math.hypot(dx, dy)
            if ann.shape == "ring":
                near_dist = dist - max(rw, rh) * 0.5
            else:
                nx_pt = max(rx0, min(rx1, sx))
                ny_pt = max(ry0, min(ry1, sy))
                near_dist = math.hypot(sx - nx_pt, sy - ny_pt)
            if near_dist > 32.0 * scale and dist > 1.0:
                ux, uy = dx / dist, dy / dist
                if ann.shape == "ring":
                    edge_dist = max(rw, rh) * 0.5 + 10.0 * scale
                else:
                    tx_d = (rw * 0.5 + 10.0 * scale) / max(0.05, abs(ux))
                    ty_d = (rh * 0.5 + 10.0 * scale) / max(0.05, abs(uy))
                    edge_dist = min(tx_d, ty_d)
                start_x = sx + ux * 20.0 * scale
                start_y = sy + uy * 20.0 * scale
                end_x = cx - ux * edge_dist
                end_y = cy - uy * edge_dist
                if math.hypot(end_x - start_x, end_y - start_y) > 22.0 * scale:
                    nx, ny = -uy, ux
                    bend = min(56.0 * scale, dist * 0.18)
                    mid_x = (start_x + end_x) * 0.5 + nx * bend
                    mid_y = (start_y + end_y) * 0.5 + ny * bend
                    curve = _eval_quad_bezier(
                        (lx(start_x), ly(start_y)),
                        (lx(mid_x), ly(mid_y)),
                        (lx(end_x), ly(end_y)),
                        steps=28,
                    )
                    _glow_line(curve, col, int(248 * alpha_f), 2.6 * s, joint="curve", casing=True)

                    bt = (now * 0.9) % 1.0
                    bidx = min(len(curve) - 1, int(bt * (len(curve) - 1)))
                    bx_pt, by_pt = curve[bidx]
                    br = 4.5 * s
                    draw.ellipse((bx_pt - br * 2.0, by_pt - br * 2.0, bx_pt + br * 2.0, by_pt + br * 2.0), fill=rgba(col, int(92 * alpha_f)))
                    draw.ellipse((bx_pt - br * 1.2, by_pt - br * 1.2, bx_pt + br * 1.2, by_pt + br * 1.2), fill=rgba((8, 14, 28), int(185 * alpha_f)))
                    draw.ellipse((bx_pt - br * 0.85, by_pt - br * 0.85, bx_pt + br * 0.85, by_pt + br * 0.85), fill=rgba((255, 255, 255), int(252 * alpha_f)))

                    p_prev = curve[-3]
                    p_end = curve[-1]
                    ang = math.atan2(p_end[1] - p_prev[1], p_end[0] - p_prev[0])
                    alen = 15.0 * s
                    spread = 0.54
                    aw1 = (p_end[0] - alen * math.cos(ang - spread), p_end[1] - alen * math.sin(ang - spread))
                    aw2 = (p_end[0] - alen * math.cos(ang + spread), p_end[1] - alen * math.sin(ang + spread))
                    arrow_pts = [p_end, aw1, (p_end[0] - alen * 0.62 * math.cos(ang), p_end[1] - alen * 0.62 * math.sin(ang)), aw2]
                    draw.polygon(arrow_pts, fill=rgba(lerp_rgb(col, (255, 255, 255), 0.25), int(252 * alpha_f)), outline=rgba((8, 14, 28), int(210 * alpha_f)))

        if ann.label:
            tw, _ = _measure_text(draw, ann.label, font_lbl)
            pw = tw + s_px(20, s)
            ph = s_px(24, s)
            place_below = (ry0 - screen_bounds[1]) < s_px(44, scale)
            py_top = ly(ry1 + 12 * scale) if place_below else ly(ry0 - 12 * scale) - ph
            px_left = max(4 * s, min(w - pw - 4 * s, lx(cx) - pw * 0.5))
            py_top = max(4 * s, min(h - ph - 4 * s, py_top))
            draw.rounded_rectangle(
                (px_left - 2 * s, py_top - 2 * s, px_left + pw + 2 * s, py_top + ph + 2 * s),
                radius=ph * 0.5 + 2 * s,
                fill=rgba(col, int(48 * alpha_f)),
            )
            draw.rounded_rectangle(
                (px_left, py_top, px_left + pw, py_top + ph),
                radius=ph * 0.5,
                fill=rgba((11, 16, 28), int(242 * alpha_f)),
                outline=rgba(col, int(205 * alpha_f)),
                width=max(1, int(round(1.3 * s))),
            )
            dot_r = 3.0 * s
            dx_dot = px_left + s_px(9, s)
            dy_mid = py_top + ph * 0.5
            draw.ellipse((dx_dot - dot_r, dy_mid - dot_r, dx_dot + dot_r, dy_mid + dot_r), fill=rgba(col, int(250 * alpha_f)))
            draw.text((px_left + s_px(16, s), dy_mid), ann.label, font=font_lbl, fill=rgba((245, 248, 255), int(255 * alpha_f)), anchor="lm")

    # 3. Click ripples
    for rp in ripples:
        p = (now - rp.created_at) / rp.duration_s
        if p < 0.0 or p >= 1.0:
            continue
        ease = 1.0 - (1.0 - p) ** 3
        col = (
            DIVE_THEME.violet
            if rp.button == "right"
            else DIVE_THEME.emerald
            if rp.button == "middle"
            else DIVE_THEME.cyan
        )
        cx, cy = lx(rp.x), ly(rp.y)
        if p < 0.55:
            fa = int((1.0 - p / 0.55) ** 1.6 * 225)
            fr = (4.0 + ease * 10.0) * s
            draw.ellipse((cx - fr * 1.4, cy - fr * 1.4, cx + fr * 1.4, cy + fr * 1.4), fill=rgba(col, int(fa * 0.35)))
            draw.ellipse((cx - fr, cy - fr, cx + fr, cy + fr), fill=rgba(lerp_rgb(col, (255, 255, 255), 0.55), fa))
        r1 = (8.0 + ease * 42.0) * s
        a1 = int((1.0 - p) ** 1.45 * 245)
        w1 = max(1.0, (3.2 - 1.9 * p) * s)
        _glow_ellipse((cx - r1, cy - r1, cx + r1, cy + r1), col, a1, w1)
        if p > 0.14:
            p2 = (p - 0.14) / 0.86
            ease2 = 1.0 - (1.0 - p2) ** 2.6
            r2 = (6.0 + ease2 * 28.0) * s
            a2 = int((1.0 - p2) ** 1.4 * 185)
            w2 = max(1.0, (2.3 - 1.3 * p2) * s)
            _glow_ellipse((cx - r2, cy - r2, cx + r2, cy + r2), DIVE_THEME.indigo, a2, w2)

    return (out, bx0, by0)


@dataclass
class HudHitRegions:
    """Logical-pixel (1x output coords) hit regions inside the HUD layered image."""

    bar: Tuple[int, int, int, int]
    actor_badge: Tuple[int, int, int, int]
    mode_pill: Tuple[int, int, int, int]
    mic_btn: Tuple[int, int, int, int]
    silent_btn: Tuple[int, int, int, int]
    input_box: Tuple[int, int, int, int]
    stop_btn: Tuple[int, int, int, int]
    drag_zone: Tuple[int, int, int, int]


@dataclass
class HudRenderResult:
    image: Image.Image
    hits: HudHitRegions
    bar_offset_y: int  # distance from top of image to top of main HUD pill (space reserved for override toast)


def render_hud_bar(
    *,
    scale: float = 1.0,
    mode: OverlayMode = OverlayMode.AUTO,
    actor: str = "agydive",
    silent: bool = False,
    chain_label: str | None = None,
    input_text: str = "",
    placeholder: str = "Спроси Project AGY…",
    input_focused: bool = False,
    caret_pos: int = 0,
    caret_on: bool = False,
    select_all: bool = False,
    mic_active: bool = False,
    mic_level: float = 0.0,
    model_label: str = "Gemini",
    latency_ms: int | None = None,
    version_label: str | None = None,
    override_toast: str | None = None,
    override_alpha: float = 1.0,
    hovered_part: str | None = None,
    now: float = 0.0,
) -> HudRenderResult:
    """Render the sleek floating unified Command HUD pill (plus optional override toast above)."""
    s = scale

    badge_text, actor_rgb = resolve_actor_style(
        actor,
        silent=silent,
        chain_label=chain_label,
    )
    font_badge = load_font("bold", int(round(9.8 * s)))
    badge_tw, _ = _measure_text(None, badge_text, font_badge)
    badge_w = max(s_px(64, s), min(s_px(252, s), badge_tw + s_px(24, s)))

    font_mode = load_font("bold", int(round(10.2 * s)))
    font_input = load_font("regular", int(round(12.2 * s)))
    font_meta = load_font("semibold", int(round(10.2 * s)))
    font_stop = load_font("semibold", int(round(10.2 * s)))

    # Pre-compute dynamic width so badge, input box, model/latency, and Stop NEVER overlap!
    mp_w = s_px(60, s)
    mic_w = s_px(38 if mic_active else 28, s)
    sil_w = s_px(28, s)
    stop_w = s_px(56, s)
    ver_text = (version_label if version_label is not None else f"v{_AGY_VERSION}").strip()
    meta_parts = [model_label]
    if latency_ms is not None:
        meta_parts.append(f"{int(latency_ms)} ms")
    if ver_text:
        meta_parts.append(ver_text)
    meta_text_pre = " • ".join(meta_parts)
    meta_tw_pre, _ = _measure_text(None, meta_text_pre, font_meta)
    min_input_w = s_px(120, s)
    left_fixed_w = s_px(28, s) + badge_w + s_px(6, s) + mp_w + s_px(6, s) + mic_w + s_px(5, s) + sil_w + s_px(7, s)
    right_fixed_w = s_px(12, s) + meta_tw_pre + s_px(9, s) + s_px(9, s) + stop_w + s_px(8, s)
    bar_w = max(s_px(650, s) + max(0, badge_w - s_px(76, s)), left_fixed_w + min_input_w + right_fixed_w)
    bar_h = s_px(42, s)
    shadow_pad = s_px(14, s)
    toast_space = s_px(32, s)  # Always reserve space so bar never jumps vertically!

    W = bar_w + shadow_pad * 2
    H = toast_space + bar_h + shadow_pad * 2

    bx0 = shadow_pad
    by0 = toast_space + s_px(6, s)
    bx1 = bx0 + bar_w
    by1 = by0 + bar_h
    cy = (by0 + by1) * 0.5

    mode_rgb = MODE_COLORS.get(mode, DIVE_THEME.cyan)
    aura_rgb = actor_rgb
    aura_alpha = 68 if (mic_active or input_focused) else 46
    border_col = actor_rgb
    border_alpha = 195 if (input_focused or mic_active) else 140

    canvas = _cached_hud_backdrop(
        W, H, bx0, by0, bx1, by1, aura_rgb, aura_alpha, border_col, border_alpha, int(round(s * 100)), get_theme_version()
    ).copy()
    d = ImageDraw.Draw(canvas)

    # Optional User Override toast floating gracefully above the pill
    if override_toast and override_alpha > 0.02:
        font_toast = load_font("semibold", int(round(11.0 * s)))
        max_toast_text_w = max(s_px(80, s), (W - 2 * shadow_pad) - s_px(30, s))
        shown_toast = _truncate_prefix_binary(override_toast, font_toast, max_toast_text_w, "…")
        ttw, _ = _measure_text(d, shown_toast, font_toast)
        tw = min(W - 2 * shadow_pad, ttw + s_px(28, s))
        th = s_px(24, s)
        tx0 = max(shadow_pad, (W - tw) * 0.5)
        ty0 = by0 - th - s_px(8, s)
        a = max(0.0, min(1.0, override_alpha))
        d.rounded_rectangle(
            (tx0 - 3 * s, ty0 - 2 * s, tx0 + tw + 3 * s, ty0 + th + 3 * s),
            radius=th * 0.5 + 3 * s,
            fill=rgba(DIVE_THEME.amber, int(44 * a)),
        )
        d.rounded_rectangle(
            (tx0, ty0, tx0 + tw, ty0 + th),
            radius=th * 0.5,
            fill=rgba((28, 20, 12), int(240 * a)),
            outline=rgba(DIVE_THEME.amber, int(205 * a)),
            width=max(1, int(round(1.2 * s))),
        )
        dot_r = 3.0 * s
        dx = tx0 + s_px(11, s)
        dmy = ty0 + th * 0.5
        d.ellipse((dx - dot_r, dmy - dot_r, dx + dot_r, dmy + dot_r), fill=rgba(DIVE_THEME.amber, int(255 * a)))
        d.text((tx0 + s_px(19, s), dmy), shown_toast, font=font_toast, fill=rgba((254, 243, 199), int(255 * a)), anchor="lm")

    # 1. Grip handle (drag zone)
    gx = bx0 + s_px(13, s)
    _draw_grip_dots(d, gx, cy, s, rgba(DIVE_THEME.slate, 195 if hovered_part == "drag" else 120))
    drag_zone_hi = (bx0, by0, bx0 + s_px(26, s), by1)

    # 1b. Active Project AGY Actor Badge / Breadcrumb (`ANTIGRAVITY` / `NEVADA` / `NEVADA ТИХО` / `AGYDIVE`)
    ab_x0 = bx0 + s_px(28, s)
    ab_h = s_px(27, s)
    ab_y0 = int(round(cy - ab_h * 0.5))
    ab_rect = (ab_x0, ab_y0, ab_x0 + badge_w, ab_y0 + ab_h)
    d.rounded_rectangle(
        ab_rect,
        radius=ab_h * 0.5,
        fill=rgba(actor_rgb, 62),
        outline=rgba(actor_rgb, 196),
        width=max(1, int(round(1.15 * s))),
    )
    ad_r = 2.9 * s
    ad_x = ab_x0 + s_px(10, s)
    d.ellipse((ad_x - ad_r, cy - ad_r, ad_x + ad_r, cy + ad_r), fill=rgba(actor_rgb, 255))
    shown_badge = _fit_chain_badge(d, badge_text, font_badge, badge_w - s_px(23, s))
    d.text(
        (ab_x0 + s_px(17, s), cy + 0.2 * s),
        shown_badge,
        font=font_badge,
        fill=rgba(lerp_rgb(actor_rgb, (255, 255, 255), 0.62), 255),
        anchor="lm",
    )

    # 2. Mode indicator pill
    mp_x0 = ab_rect[2] + s_px(6, s)
    mp_h = s_px(27, s)
    mp_y0 = int(round(cy - mp_h * 0.5))
    mp_rect = (mp_x0, mp_y0, mp_x0 + mp_w, mp_y0 + mp_h)
    mp_fill_a = 68 if hovered_part == "mode" else 40
    d.rounded_rectangle(
        mp_rect,
        radius=mp_h * 0.5,
        fill=rgba(mode_rgb, mp_fill_a),
        outline=rgba(mode_rgb, 155 if hovered_part == "mode" else 110),
        width=max(1, int(1.0 * s)),
    )
    md_r = 2.6 * s
    md_x = mp_x0 + s_px(10, s)
    d.ellipse((md_x - md_r, cy - md_r, md_x + md_r, cy + md_r), fill=rgba(mode_rgb, 255))
    d.text((mp_x0 + s_px(17, s), cy + 0.2 * s), mode.value, font=font_mode, fill=rgba(lerp_rgb(mode_rgb, (255, 255, 255), 0.45), 255), anchor="lm")

    # 3. Mic button with animated level bars when active
    mic_x0 = mp_rect[2] + s_px(6, s)
    mic_h = s_px(28, s)
    mic_y0 = int(round(cy - mic_h * 0.5))
    mic_rect = (mic_x0, mic_y0, mic_x0 + mic_w, mic_y0 + mic_h)
    if mic_active:
        d.rounded_rectangle(
            mic_rect,
            radius=mic_h * 0.5,
            fill=rgba(DIVE_THEME.cyan, 70 if hovered_part == "mic" else 52),
            outline=rgba(DIVE_THEME.cyan, 210),
            width=max(1, int(1.2 * s)),
        )
        # 5 animated equalizer bars
        lvl = max(0.08, min(1.0, mic_level))
        bar_bw = max(2.0, 2.5 * s)
        spacing = 5.2 * s
        start_bx = (mic_rect[0] + mic_rect[2]) * 0.5 - 2 * spacing
        for i in range(5):
            wave = 0.55 + 0.45 * math.sin(now * 10.5 + i * 1.15)
            shape = (0.55, 0.85, 1.0, 0.85, 0.55)[i]
            bh = max(4.0 * s, (5.0 + 13.0 * lvl * wave * shape) * s)
            bcx = start_bx + i * spacing
            d.rounded_rectangle(
                (bcx - bar_bw * 0.5, cy - bh * 0.5, bcx + bar_bw * 0.5, cy + bh * 0.5),
                radius=bar_bw * 0.5,
                fill=rgba(lerp_rgb(DIVE_THEME.cyan, (255, 255, 255), 0.35), 255),
            )
    else:
        d.rounded_rectangle(
            mic_rect,
            radius=mic_h * 0.5,
            fill=(255, 255, 255, 34 if hovered_part == "mic" else 18),
            outline=(148, 163, 184, 120 if hovered_part == "mic" else 65),
            width=max(1, int(0.95 * s)),
        )
        _draw_mic_icon(
            d,
            (mic_rect[0] + mic_rect[2]) * 0.5,
            cy - 0.8 * s,
            6.5 * s,
            DIVE_THEME.text_primary if hovered_part == "mic" else DIVE_THEME.text_secondary,
            max(1, int(1.3 * s)),
        )

    # 3b. Compact Mute / Silent toggle button
    sil_x0 = mic_rect[2] + s_px(5, s)
    sil_h = s_px(28, s)
    sil_y0 = int(round(cy - sil_h * 0.5))
    sil_rect = (sil_x0, sil_y0, sil_x0 + sil_w, sil_y0 + sil_h)
    sil_rgb = DIVE_THEME.slate if silent else DIVE_THEME.emerald
    d.rounded_rectangle(
        sil_rect,
        radius=sil_h * 0.5,
        fill=rgba(sil_rgb, 66 if hovered_part == "silent" else (48 if silent else 22)),
        outline=rgba(sil_rgb, 185 if silent or hovered_part == "silent" else 76),
        width=max(1, int(1.0 * s)),
    )
    _draw_speaker_icon(
        d,
        (sil_rect[0] + sil_rect[2]) * 0.5,
        cy,
        6.4 * s,
        rgba((226, 232, 240), 245) if silent else rgba(lerp_rgb(sil_rgb, (255, 255, 255), 0.35), 245),
        muted=silent,
    )

    # 4. Right side: Stop button + model/latency readout
    stop_h = s_px(28, s)
    stop_x1 = bx1 - s_px(8, s)
    stop_x0 = stop_x1 - stop_w
    stop_y0 = int(round(cy - stop_h * 0.5))
    stop_rect = (stop_x0, stop_y0, stop_x1, stop_y0 + stop_h)
    stop_rgb = DIVE_THEME.rose
    d.rounded_rectangle(
        stop_rect,
        radius=stop_h * 0.5,
        fill=rgba(stop_rgb, 92 if hovered_part == "stop" else 52),
        outline=rgba(stop_rgb, 210 if hovered_part == "stop" else 148),
        width=max(1, int(1.0 * s)),
    )
    sq_r = 3.2 * s
    sq_cx = stop_x0 + s_px(12, s)
    d.rounded_rectangle((sq_cx - sq_r, cy - sq_r, sq_cx + sq_r, cy + sq_r), radius=1.1 * s, fill=rgba((254, 205, 211), 255))
    d.text((stop_x0 + s_px(20, s), cy + 0.2 * s), "Стоп", font=font_stop, fill=rgba((255, 241, 242), 255), anchor="lm")

    meta_text = meta_text_pre
    meta_tw, _ = _measure_text(d, meta_text, font_meta)
    meta_x1 = stop_x0 - s_px(9, s)
    meta_x0 = meta_x1 - meta_tw - s_px(9, s)
    lat_dot_col = latency_color(latency_ms)
    lr = 2.5 * s
    d.ellipse((meta_x0 - lr, cy - lr, meta_x0 + lr, cy + lr), fill=rgba(lat_dot_col, 245))
    d.text((meta_x0 + s_px(6, s), cy + 0.2 * s), meta_text, font=font_meta, fill=DIVE_THEME.text_secondary, anchor="lm")

    # 5. Compact text input box filling middle space cleanly
    inp_x0 = sil_rect[2] + s_px(7, s)
    inp_x1 = max(inp_x0 + s_px(80, s), meta_x0 - s_px(12, s))
    inp_h = s_px(28, s)
    inp_y0 = int(round(cy - inp_h * 0.5))
    inp_rect = (inp_x0, inp_y0, inp_x1, inp_y0 + inp_h)
    d.rounded_rectangle(
        inp_rect,
        radius=s_px(14, s),
        fill=DIVE_THEME.glass_input_focus_bg if input_focused else DIVE_THEME.glass_input_bg,
        outline=rgba(actor_rgb, 175) if input_focused else rgba(DIVE_THEME.slate, 62 if hovered_part != "input" else 110),
        width=max(1, int(1.05 * s)),
    )

    text_pad_x = s_px(12, s)
    visible_w = (inp_rect[2] - inp_rect[0]) - text_pad_x * 2
    tx = inp_rect[0] + text_pad_x
    if input_text:
        cpos = max(0, min(len(input_text), caret_pos))
        # O(log N) caret-centered windowing via font.getlength() (never stalls on huge pastes).
        if _text_width(input_text, font_input) <= visible_w:
            shown = input_text
            prefix = input_text[:cpos]
        else:
            caret_budget = max(0.0, visible_w - s_px(8, s))
            if _text_width(input_text[:cpos], font_input) <= caret_budget:
                start_idx = 0
            else:
                lo, hi = 0, cpos
                start_idx = cpos
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if _text_width(input_text[mid:cpos], font_input) <= caret_budget:
                        start_idx = mid
                        hi = mid - 1
                    else:
                        lo = mid + 1
            lo, hi = cpos, len(input_text)
            end_idx = cpos
            while lo <= hi:
                mid = (lo + hi) // 2
                if _text_width(input_text[start_idx:mid], font_input) <= visible_w:
                    end_idx = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            shown = input_text[start_idx:end_idx]
            prefix = input_text[start_idx:cpos]
        if select_all and input_focused:
            sw = int(_text_width(shown, font_input))
            d.rounded_rectangle(
                (tx - s_px(2, s), cy - 8.5 * s, tx + sw + s_px(2, s), cy + 8.5 * s),
                radius=s_px(3, s),
                fill=rgba(DIVE_THEME.sky, 95),
            )
        d.text((tx, cy + 0.2 * s), shown, font=font_input, fill=DIVE_THEME.text_primary, anchor="lm")
        if input_focused and caret_on and not select_all:
            pw = _text_width(prefix, font_input)
            cx_caret = min(inp_rect[2] - text_pad_x + 2 * s, tx + pw + 1 * s)
            d.rectangle((cx_caret, cy - 8.2 * s, cx_caret + 1.8 * s, cy + 8.2 * s), fill=rgba(actor_rgb, 255))
    else:
        d.text((tx, cy + 0.2 * s), placeholder, font=font_input, fill=DIVE_THEME.text_muted, anchor="lm")
        if input_focused and caret_on:
            d.rectangle((tx, cy - 8.2 * s, tx + 1.8 * s, cy + 8.2 * s), fill=rgba(actor_rgb, 255))

    return HudRenderResult(
        image=canvas,
        hits=HudHitRegions(
            bar=(bx0, by0, bx1, by1),
            actor_badge=ab_rect,
            mode_pill=mp_rect,
            mic_btn=mic_rect,
            silent_btn=sil_rect,
            input_box=inp_rect,
            stop_btn=stop_rect,
            drag_zone=drag_zone_hi,
        ),
        bar_offset_y=by0,
    )
