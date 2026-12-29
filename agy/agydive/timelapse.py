"""AgyDive Director Mode ("Режим Режиссёра") — crisp 10s MP4/GIF task timelapse generator.

Stitches lightweight step screenshots into a sped-up H.264 MP4 (via ``imageio_ffmpeg``,
with Pillow animated-GIF fallback) showing smooth interpolated cursor motion, click ripple
rings, and a clean dark step/action pill (e.g. ``1/4 · DCLICK``).

Never embeds raw recognized speech (STT) text or typed secret/user text into frames.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import logging
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Any, Sequence

from PIL import Image, ImageDraw, ImageFont

_log = logging.getLogger("project_agy.agydive.timelapse")
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_SAFE_VERBS: frozenset[str] = frozenset(
    {
        "START",
        "SAY",
        "CLICK",
        "DCLICK",
        "TCLICK",
        "RCLICK",
        "CLICK_TEXT",
        "DOUBLE",
        "TRIPLE",
        "DRAG",
        "CIRCLE",
        "INFINITY",
        "PATH",
        "MOVE",
        "POINT",
        "BOX",
        "SCROLL",
        "SCROLL_TO",
        "WEB_SEARCH",
        "TYPE",
        "KEY",
        "HOTKEY",
        "ZOOM",
        "WAIT",
        "WATCH",
        "VOL",
        "LAUNCH",
        "FOCUS",
        "ASK",
        "DONE",
        "FAST",
        "STEP",
    }
)
_CLICK_VERBS: frozenset[str] = frozenset({"CLICK", "DCLICK", "TCLICK", "RCLICK", "CLICK_TEXT", "DOUBLE", "TRIPLE", "DRAG"})
_VERB_TOKEN_RE = re.compile(r"\b([A-Z_]{2,14})\b")
_COORD_PAIR_RE = re.compile(r"\b([A-Z_]{2,14})\s+(\d{1,4})\s+(\d{1,4})(?:\s*(?:->|\s)\s*(\d{1,4})\s+(\d{1,4}))?\b")
_TIMELAPSE_FILE_RE = re.compile(r"^dive_.*\.(?:mp4|gif)$", re.IGNORECASE)
_FONT_CACHE: dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_FONT_LOCK = threading.Lock()


def default_timelapses_dir() -> Path:
    """Return ``<Project AGY>/data/timelapses``."""
    return Path(__file__).resolve().parent.parent / "data" / "timelapses"


def extract_action_badge(action_str: str) -> str:
    """Return a clean uppercase action verb badge (never raw STT or typed text)."""
    raw = str(action_str or "").strip()
    if not raw:
        return "STEP"
    # Prefer the last verb token in a semicolon-joined batch summary.
    for seg in reversed([s.strip() for s in raw.split(";") if s.strip()]):
        m = _VERB_TOKEN_RE.match(seg.upper())
        if m:
            tok = m.group(1)
            if tok in _SAFE_VERBS:
                return tok
    return "STEP"


def extract_target_norm(action_str: str) -> tuple[float, float] | None:
    """Extract normalized 0..1000 coordinates from an action summary string (destination on DRAG)."""
    raw = str(action_str or "")
    for seg in reversed([s.strip() for s in raw.split(";") if s.strip()]):
        m = _COORD_PAIR_RE.match(seg.upper())
        if m and m.group(1) in _SAFE_VERBS:
            if m.group(1) == "DRAG" and m.group(4) is not None and m.group(5) is not None:
                x = max(0.0, min(1000.0, float(m.group(4))))
                y = max(0.0, min(1000.0, float(m.group(5))))
            else:
                x = max(0.0, min(1000.0, float(m.group(2))))
                y = max(0.0, min(1000.0, float(m.group(3))))
            return (x, y)
    return None


def is_click_action_badge(badge: str) -> bool:
    return str(badge or "").strip().upper() in _CLICK_VERBS


@dataclass(slots=True)
class TimelapseFrame:
    """Lightweight captured step frame for Director Mode rendering."""

    jpeg_bytes: bytes
    step: int
    total_steps: int
    action_badge: str = "STEP"
    target_norm: tuple[float, float] | None = None
    is_click: bool = False
    ts: float = field(default_factory=time.time)


class TimelapseRecorder:
    """Thread-safe bounded frame buffer for a single AgyDive task run."""

    def __init__(self, max_frames: int = 36) -> None:
        self.max_frames = max(2, int(max_frames))
        self._lock = threading.Lock()
        self._frames: list[TimelapseFrame] = []

    def clear(self) -> None:
        with self._lock:
            self._frames.clear()

    def record(
        self,
        jpeg_bytes: bytes,
        *,
        step: int,
        total_steps: int,
        action_badge: str = "STEP",
        target_norm: tuple[float, float] | None = None,
        is_click: bool = False,
    ) -> None:
        if not jpeg_bytes:
            return
        badge = extract_action_badge(action_badge)
        frame = TimelapseFrame(
            jpeg_bytes=bytes(jpeg_bytes),
            step=max(1, int(step)),
            total_steps=max(1, int(total_steps)),
            action_badge=badge,
            target_norm=target_norm,
            is_click=bool(is_click or is_click_action_badge(badge)),
        )
        with self._lock:
            self._frames.append(frame)
            if len(self._frames) > self.max_frames:
                # Keep first frame, last frame, and evenly spaced middle frames.
                n = self.max_frames
                # Prefer removing a sample in the densest part of the timeline.
                samples = self._frames
                drop = min(range(1, n), key=lambda i: (
                    samples[i + 1].step - samples[i - 1].step, i))
                del samples[drop]

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._frames)

    def snapshot(self) -> list[TimelapseFrame]:
        with self._lock:
            return list(self._frames)


def _load_badge_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    with _FONT_LOCK:
        cached = _FONT_CACHE.get(size)
        if cached is not None:
            return cached
        candidates = (
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "DejaVuSans-Bold.ttf",
        )
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.load_default()
        for path in candidates:
            try:
                font = ImageFont.truetype(path, size=size)
                break
            except Exception:
                continue
        _FONT_CACHE[size] = font
        return font


def _ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 3


def _even_size(w: int, h: int, max_edge: int) -> tuple[int, int]:
    if max(w, h) > max_edge:
        scale = max_edge / float(max(w, h))
        w = max(2, int(round(w * scale)))
        h = max(2, int(round(h * scale)))
    # H.264 yuv420p requires even width and height.
    ew = max(2, (w // 2) * 2)
    eh = max(2, (h // 2) * 2)
    return ew, eh


def _draw_cursor(draw: ImageDraw.ImageDraw, x: float, y: float, scale: float) -> None:
    pts = [
        (x, y),
        (x, y + 19 * scale),
        (x + 5 * scale, y + 14.5 * scale),
        (x + 9 * scale, y + 22 * scale),
        (x + 12.2 * scale, y + 20.6 * scale),
        (x + 8.3 * scale, y + 13.2 * scale),
        (x + 14.5 * scale, y + 13.0 * scale),
    ]
    draw.polygon(pts, fill=(255, 255, 255, 245), outline=(14, 18, 28, 245))


def _draw_ripple(draw: ImageDraw.ImageDraw, x: float, y: float, progress: float, scale: float) -> None:
    p = max(0.0, min(1.0, progress))
    alpha = int(round(230 * (1.0 - p)))
    if alpha <= 8:
        return
    r_outer = (10.0 + 38.0 * _ease_out_cubic(p)) * scale
    r_inner = (5.0 + 20.0 * _ease_out_cubic(p)) * scale
    w_outer = max(2, int(round(3.2 * scale)))
    w_inner = max(1, int(round(2.0 * scale)))
    draw.ellipse((x - r_outer, y - r_outer, x + r_outer, y + r_outer), outline=(56, 214, 255, alpha), width=w_outer)
    draw.ellipse((x - r_inner, y - r_inner, x + r_inner, y + r_inner), outline=(255, 255, 255, alpha), width=w_inner)


def _draw_badge(img: Image.Image, text: str, scale: float) -> Image.Image:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_size = max(13, int(round(16 * scale)))
    font = _load_badge_font(font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x = int(round(12 * scale))
    pad_y = int(round(7 * scale))
    dot_r = max(3, int(round(4 * scale)))
    gap = int(round(8 * scale))
    x0 = int(round(14 * scale))
    y0 = int(round(14 * scale))
    pw = pad_x * 2 + dot_r * 2 + gap + tw
    ph = pad_y * 2 + th
    rad = ph // 2
    draw.rounded_rectangle((x0, y0, x0 + pw, y0 + ph), radius=rad, fill=(14, 18, 28, 210), outline=(56, 214, 255, 190), width=max(1, int(round(1.4 * scale))))
    cy = y0 + ph / 2.0
    cx = x0 + pad_x + dot_r
    draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=(56, 214, 255, 255))
    tx = cx + dot_r + gap
    ty = y0 + pad_y - bbox[1]
    draw.text((tx, ty), text, font=font, fill=(244, 247, 255, 255))
    return Image.alpha_composite(img.convert("RGBA"), overlay)


def _decode_timelapse_frames(
    frames: Sequence[TimelapseFrame],
    *,
    max_edge: int,
) -> tuple[list[tuple[TimelapseFrame, Image.Image]], int, int]:
    decoded: list[tuple[TimelapseFrame, Image.Image]] = []
    target_w, target_h = 0, 0
    for tf in frames:
        try:
            with Image.open(io.BytesIO(tf.jpeg_bytes)) as raw_im:
                rgb = raw_im.convert("RGB")
                if target_w == 0:
                    target_w, target_h = _even_size(rgb.width, rgb.height, max_edge)
                if rgb.size != (target_w, target_h):
                    rgb = rgb.resize((target_w, target_h), Image.Resampling.BILINEAR)
                decoded.append((tf, rgb))
        except Exception as exc:
            _log.debug("Skipping unreadable timelapse frame: %s", exc)
    return decoded, target_w, target_h


def _compute_timing(n_steps: int, fps: int, target_duration_s: float) -> tuple[int, float]:
    clamped_target = max(10.0, min(30.0, float(target_duration_s)))
    total_out_frames = int(round(clamped_target * fps))
    per_step = max(1, total_out_frames // n_steps)
    if per_step * n_steps < total_out_frames:
        per_step = (total_out_frames + n_steps - 1) // n_steps
    actual_dur = (per_step * n_steps) / float(fps)
    return per_step, actual_dur


def _iter_composed_rgb_frames(
    decoded: Sequence[tuple[TimelapseFrame, Image.Image]],
    target_w: int,
    target_h: int,
    *,
    per_step: int,
    sample_step: int = 1,
):
    """Yield composed RGB `PIL.Image` frames lazily (reusing static hold frame object)."""
    n_steps = len(decoded)
    scale = max(0.75, min(1.35, target_w / 960.0))
    prev_xy: tuple[float, float] | None = None
    out_idx = 0
    step_mod = max(1, int(sample_step))

    for idx, (tf, base_rgb) in enumerate(decoded):
        label = f"{idx + 1}/{n_steps} · {tf.action_badge}"
        base_rgba = _draw_badge(base_rgb, label, scale)
        cur_xy: tuple[float, float] | None = None
        if tf.target_norm is not None:
            cur_xy = (
                max(0.0, min(float(target_w - 1), tf.target_norm[0] / 1000.0 * target_w)),
                max(0.0, min(float(target_h - 1), tf.target_norm[1] / 1000.0 * target_h)),
            )
        start_xy = prev_xy if prev_xy is not None else cur_xy
        cached_hold_img: Image.Image | None = None

        for sub_i in range(per_step):
            emit_now = (out_idx % step_mod) == 0
            out_idx += 1
            if not emit_now:
                continue
            u = (sub_i / float(max(1, per_step - 1))) if per_step > 1 else 1.0
            is_holding = (u >= 0.45) and ((not tf.is_click) or ((u - 0.30) / 0.65) >= 1.0)
            if is_holding and cached_hold_img is not None:
                yield cached_hold_img
                continue

            canvas = base_rgba.copy()
            draw = ImageDraw.Draw(canvas, "RGBA")
            draw_xy: tuple[float, float] | None = None
            if cur_xy is not None and start_xy is not None:
                glide_u = _ease_out_cubic(min(1.0, u / 0.45))
                draw_xy = (
                    start_xy[0] + (cur_xy[0] - start_xy[0]) * glide_u,
                    start_xy[1] + (cur_xy[1] - start_xy[1]) * glide_u,
                )
            if draw_xy is not None:
                if tf.is_click and u >= 0.30:
                    rip_u = (u - 0.30) / 0.65
                    if rip_u < 1.0:
                        _draw_ripple(draw, draw_xy[0], draw_xy[1], rip_u, scale)
                _draw_cursor(draw, draw_xy[0], draw_xy[1], scale)
            rgb_img = canvas.convert("RGB")
            if is_holding:
                cached_hold_img = rgb_img
            yield rgb_img

        if cur_xy is not None:
            prev_xy = cur_xy


def _encode_mp4_stream(
    decoded: Sequence[tuple[TimelapseFrame, Image.Image]],
    width: int,
    height: int,
    fps: int,
    per_step: int,
    out_path: Path,
) -> bool:
    try:
        import imageio_ffmpeg

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return False

    tmp_path = out_path.with_suffix(".tmp.mp4")
    cmd = [
        ffmpeg_exe,
        "-y",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}",
        "-r", str(int(fps)),
        "-i", "-",
        "-an",
        "-c:v", "libx264",
        "-profile:v", "baseline",
        "-level", "3.1",
        "-preset", "ultrafast",
        "-crf", "26",
        "-g", str(int(fps)),
        "-keyint_min", str(int(fps)),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(tmp_path),
    ]
    proc: subprocess.Popen[bytes] | None = None
    stderr_chunks: list[bytes] = []
    err_thread: threading.Thread | None = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=_CREATE_NO_WINDOW,
        )

        def _drain_stderr() -> None:
            assert proc is not None and proc.stderr is not None
            try:
                while True:
                    chunk = proc.stderr.read(4096)
                    if not chunk:
                        break
                    if sum(len(c) for c in stderr_chunks) < 16384:
                        stderr_chunks.append(chunk)
            except Exception:
                pass

        err_thread = threading.Thread(target=_drain_stderr, name="agydive-ffmpeg-stderr", daemon=True)
        err_thread.start()

        assert proc.stdin is not None
        last_im: Image.Image | None = None
        last_bytes = b""
        for im in _iter_composed_rgb_frames(decoded, width, height, per_step=per_step, sample_step=1):
            if im is not last_im:
                last_im = im
                last_bytes = im.tobytes()
            proc.stdin.write(last_bytes)
        proc.stdin.close()
        rc = proc.wait(timeout=20.0)
        if err_thread is not None:
            err_thread.join(timeout=1.0)
        stderr = b"".join(stderr_chunks)
        if rc != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            _log.warning("ffmpeg timelapse failed (rc=%s): %s", rc, stderr.decode("utf-8", "replace")[:200])
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            return False
        os.replace(tmp_path, out_path)
        return True
    except Exception as exc:
        _log.warning("ffmpeg timelapse exception: %s", exc)
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    finally:
        if proc is not None:
            for stream in (proc.stdin, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass


def _build_shared_palette(rgb_frames: Sequence[Image.Image], colors: int = 128) -> Image.Image:
    """Build one shared adaptive palette across sample frames to eliminate GIF flicker."""
    n = len(rgb_frames)
    if n == 1:
        return rgb_frames[0].quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    picks = sorted({0, n // 3, (2 * n) // 3, n - 1})
    tw = min(320, rgb_frames[0].width)
    th = min(180, rgb_frames[0].height)
    collage = Image.new("RGB", (tw * len(picks), th))
    for i, idx in enumerate(picks):
        thumb = rgb_frames[idx].resize((tw, th), Image.Resampling.BILINEAR)
        collage.paste(thumb, (i * tw, 0))
    return collage.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)


def _encode_gif_stream(
    decoded: Sequence[tuple[TimelapseFrame, Image.Image]],
    width: int,
    height: int,
    fps: int,
    per_step: int,
    out_path: Path,
) -> bool:
    # Subsample GIF to ~8 fps so files remain small and fast to send to phone.
    step = max(1, int(round(fps / 8.0)))
    sampled = list(_iter_composed_rgb_frames(decoded, width, height, per_step=per_step, sample_step=step))
    if not sampled:
        return False
    shared_pal = _build_shared_palette(sampled, colors=128)
    gif_frames = [im.quantize(palette=shared_pal, dither=Image.Dither.NONE) for im in sampled]
    dur_ms = max(40, int(round(1000.0 * step / float(fps))))
    tmp_path = out_path.with_suffix(".tmp.gif")
    try:
        gif_frames[0].save(
            tmp_path,
            format="GIF",
            save_all=True,
            append_images=gif_frames[1:],
            duration=dur_ms,
            loop=0,
            optimize=True,
        )
        os.replace(tmp_path, out_path)
        return True
    except Exception as exc:
        _log.warning("GIF timelapse fallback failed: %s", exc)
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def prune_timelapses(output_dir: Path, keep_latest: int = 15) -> int:
    """Keep only the newest ``keep_latest`` ``dive_*.mp4`` / ``dive_*.gif`` files."""
    if not output_dir.is_dir():
        return 0
    keep = max(1, int(keep_latest))
    files: list[tuple[float, Path]] = []
    for entry in output_dir.iterdir():
        if entry.is_file() and _TIMELAPSE_FILE_RE.match(entry.name):
            try:
                files.append((entry.stat().st_mtime, entry))
            except OSError:
                continue
    files.sort(key=lambda item: (item[0], item[1].name), reverse=True)
    removed = 0
    for _, old_path in files[keep:]:
        try:
            old_path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def render_timelapse(
    frames: Sequence[TimelapseFrame],
    *,
    output_dir: str | Path | None = None,
    max_edge: int = 960,
    fps: int = 24,
    target_duration_s: float = 10.0,
    keep_latest: int = 15,
    force_gif: bool = False,
) -> dict[str, Any] | None:
    """Render ``frames`` into a 10-30s MP4 (or GIF fallback) and prune old files."""
    if not frames:
        return None
    out_dir = Path(output_dir) if output_dir is not None else default_timelapses_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    fps = max(8, min(30, int(fps)))
    decoded, width, height = _decode_timelapse_frames(frames, max_edge=max(320, int(max_edge)))
    if not decoded:
        return None
    per_step, duration_s = _compute_timing(len(decoded), fps, target_duration_s)

    ts_tag = time.strftime("%Y%m%d_%H%M%S") + f"_{int((time.time() % 1.0) * 1000):03d}"
    mp4_path = out_dir / f"dive_{ts_tag}.mp4"
    out_path: Path | None = None
    media_type = "video/mp4"

    if not force_gif and _encode_mp4_stream(decoded, width, height, fps, per_step, mp4_path):
        out_path = mp4_path
        media_type = "video/mp4"
    else:
        gif_path = out_dir / f"dive_{ts_tag}.gif"
        if _encode_gif_stream(decoded, width, height, fps, per_step, gif_path):
            out_path = gif_path
            media_type = "image/gif"

    if out_path is None:
        return None

    prune_timelapses(out_dir, keep_latest=keep_latest)
    return {
        "path": str(out_path),
        "filename": out_path.name,
        "url": f"/api/timelapses/{out_path.name}",
        "mediaType": media_type,
        "duration_s": round(duration_s, 2),
        "steps": len(decoded),
    }


__all__ = [
    "TimelapseFrame",
    "TimelapseRecorder",
    "default_timelapses_dir",
    "extract_action_badge",
    "extract_target_norm",
    "is_click_action_badge",
    "prune_timelapses",
    "render_timelapse",
]
