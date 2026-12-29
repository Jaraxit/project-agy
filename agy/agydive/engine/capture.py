"""Ultra-fast DPI-aware Windows screen capture engine for AgyDive.

Supports:
- Pure-ctypes DXGI Desktop Duplication (zero IPC, GPU framebuffer capture,
  sub-millisecond WAIT_TIMEOUT unchanged-frame detection).
- Persistent GDI DIBSection + BitBlt fallback (zero GetDIBits copy, handles
  arbitrary regions, RDP/headless, DXGI access loss, and black-frame fallback).
- Full screen, active window, arbitrary region, and high-precision cursor zoom crops.
- Fast resize + fast JPEG encode + perceptual dHash / MSE frame-diff checks.
- Coordinate round-trip mapping helpers between screen px, JPEG px, and 0..1000 norm space.
- `set_window_exclude_from_capture` re-exported for overlay self-exclusion.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
import logging
import threading
import time
from typing import Literal

import numpy as np
from PIL import Image

from ._win32 import (
    BITMAPINFO,
    BITMAPINFOHEADER,
    GUID,
    com_qi,
    com_release,
    com_vcall,
    ensure_dpi_aware,
    gdi32,
    get_cursor_pos,
    get_extended_window_rect,
    get_primary_screen_size,
    get_virtual_screen_rect,
    get_window_exclude_from_capture,
    get_window_text,
    set_window_exclude_from_capture,
    user32,
)

_log = logging.getLogger("project_agy.agydive.capture")
_last_dxgi_log_ts = 0.0

__all__ = [
    "CaptureFrame",
    "ScreenCapture",
    "compute_dhash",
    "compute_frame_signature",
    "frame_mse",
    "hamming_distance",
    "set_window_exclude_from_capture",
    "get_window_exclude_from_capture",
]

# GDI prototypes (64-bit safe)
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.BitBlt.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
]
gdi32.BitBlt.restype = wintypes.BOOL

_SRCCOPY = 0x00CC0020
_DIB_RGB_COLORS = 0

# D3D11 / DXGI constants & structs
_d3d11 = ctypes.windll.d3d11
_d3d11.D3D11CreateDevice.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.UINT,
    ctypes.c_void_p,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.UINT),
    ctypes.POINTER(ctypes.c_void_p),
]
_d3d11.D3D11CreateDevice.restype = ctypes.c_long

_D3D_DRIVER_TYPE_HARDWARE = 1
_D3D11_CREATE_DEVICE_BGRA_SUPPORT = 0x20
_D3D11_SDK_VERSION = 7
_D3D11_USAGE_STAGING = 3
_D3D11_CPU_ACCESS_READ = 0x20000
_D3D11_MAP_READ = 1

_DXGI_ERROR_WAIT_TIMEOUT = 0x887A0027
_DXGI_ERROR_ACCESS_LOST = 0x887A0026
_DXGI_ERROR_NOT_FOUND = 0x887A0002
_DXGI_MODE_ROTATION_IDENTITY = 1
_MONITOR_DEFAULTTONEAREST = 2


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL


def _get_monitor_rect_at(x: int, y: int) -> tuple[int, int, int, int]:
    pt = wintypes.POINT(int(x), int(y))
    mon = user32.MonitorFromPoint(pt, _MONITOR_DEFAULTTONEAREST)
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        r = info.rcMonitor
        w = int(r.right - r.left)
        h = int(r.bottom - r.top)
        if w > 0 and h > 0:
            return int(r.left), int(r.top), w, h
    sw, sh = get_primary_screen_size()
    return 0, 0, sw, sh

_IID_IDXGIDevice = GUID.from_str("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
_IID_IDXGIOutput1 = GUID.from_str("00cddea8-939b-4b83-a340-a685226666cc")
_IID_ID3D11Texture2D = GUID.from_str("6f15aaf2-d208-4e89-9ab4-489535d34f9c")


class _DXGI_SAMPLE_DESC(ctypes.Structure):
    _fields_ = [("Count", wintypes.UINT), ("Quality", wintypes.UINT)]


class _D3D11_TEXTURE2D_DESC(ctypes.Structure):
    _fields_ = [
        ("Width", wintypes.UINT),
        ("Height", wintypes.UINT),
        ("MipLevels", wintypes.UINT),
        ("ArraySize", wintypes.UINT),
        ("Format", wintypes.UINT),
        ("SampleDesc", _DXGI_SAMPLE_DESC),
        ("Usage", wintypes.UINT),
        ("BindFlags", wintypes.UINT),
        ("CPUAccessFlags", wintypes.UINT),
        ("MiscFlags", wintypes.UINT),
    ]


class _DXGI_OUTDUPL_POINTER_POSITION(ctypes.Structure):
    _fields_ = [("Position", wintypes.POINT), ("Visible", wintypes.BOOL)]


class _DXGI_OUTDUPL_FRAME_INFO(ctypes.Structure):
    _fields_ = [
        ("LastPresentTime", ctypes.c_int64),
        ("LastMouseUpdateTime", ctypes.c_int64),
        ("AccumulatedFrames", wintypes.UINT),
        ("RectsCoalesced", wintypes.BOOL),
        ("ProtectedContentMaskedOut", wintypes.BOOL),
        ("PointerPosition", _DXGI_OUTDUPL_POINTER_POSITION),
        ("TotalMetadataBufferSize", wintypes.UINT),
        ("PointerShapeBufferSize", wintypes.UINT),
    ]


class _D3D11_MAPPED_SUBRESOURCE(ctypes.Structure):
    _fields_ = [
        ("pData", ctypes.c_void_p),
        ("RowPitch", wintypes.UINT),
        ("DepthPitch", wintypes.UINT),
    ]


class _DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [
        ("DeviceName", ctypes.c_wchar * 32),
        ("DesktopCoordinates", wintypes.RECT),
        ("AttachedToDesktop", wintypes.BOOL),
        ("Rotation", ctypes.c_int),
        ("Monitor", wintypes.HMONITOR),
    ]


@dataclass(slots=True)
class CaptureFrame:
    """Result of a screen capture with image bytes, geometry, diff metrics, and timings."""

    jpeg_bytes: bytes
    orig_left: int
    orig_top: int
    orig_width: int
    orig_height: int
    width: int
    height: int
    scale_x: float
    scale_y: float
    cursor_x: int
    cursor_y: int
    cursor_img_x: int
    cursor_img_y: int
    cursor_norm_x: int
    cursor_norm_y: int
    foreground_hwnd: int
    foreground_title: str
    backend: str
    changed: bool
    diff_score: float
    dhash: int
    capture_ms: float
    resize_ms: float
    encode_ms: float
    diff_ms: float
    total_ms: float
    timestamp: float

    @property
    def size_bytes(self) -> int:
        return len(self.jpeg_bytes)

    def image_to_screen(self, ix: float, iy: float) -> tuple[int, int]:
        """Map JPEG pixel coordinates (ix, iy) back to global screen pixels."""
        sx = self.orig_left + ix * self.scale_x
        sy = self.orig_top + iy * self.scale_y
        return int(round(sx)), int(round(sy))

    def norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        """Map 0..1000 normalized coordinates inside this capture to global screen pixels."""
        sx = self.orig_left + (nx / 1000.0) * self.orig_width
        sy = self.orig_top + (ny / 1000.0) * self.orig_height
        return int(round(sx)), int(round(sy))

    def screen_to_image(self, sx: float, sy: float) -> tuple[int, int]:
        """Map global screen pixels (sx, sy) into JPEG pixel coordinates."""
        ix = (sx - self.orig_left) / self.scale_x if self.scale_x else 0.0
        iy = (sy - self.orig_top) / self.scale_y if self.scale_y else 0.0
        return int(round(ix)), int(round(iy))

    def screen_to_norm(self, sx: float, sy: float) -> tuple[int, int]:
        """Map global screen pixels (sx, sy) into 0..1000 normalized coordinates."""
        nx = ((sx - self.orig_left) / self.orig_width * 1000.0) if self.orig_width else 0.0
        ny = ((sy - self.orig_top) / self.orig_height * 1000.0) if self.orig_height else 0.0
        return max(0, min(1000, int(round(nx)))), max(0, min(1000, int(round(ny))))


def _pack_dhash_64(diff_bool: np.ndarray) -> int:
    return int.from_bytes(np.packbits(diff_bool.astype(np.uint8, copy=False)).tobytes(), "big")


def compute_frame_signature(
    bgra: np.ndarray, thumb_w: int = 64, thumb_h: int = 36
) -> tuple[np.ndarray, int]:
    """Compute a tiny grayscale thumbnail array and 64-bit dHash directly from BGRA pixels.

    Uses full-extent linspace sampling so edges are never cropped on odd resolutions.
    """
    h, w = bgra.shape[:2]
    ys = np.linspace(0, max(0, h - 1), thumb_h, dtype=np.intp)
    xs = np.linspace(0, max(0, w - 1), thumb_w, dtype=np.intp)
    sub = bgra[ys][:, xs, :3]
    # Single uint16 accumulator for luma: (B + 2*G + R) >> 2
    gray = sub[:, :, 1].astype(np.uint16)
    gray <<= 1
    gray += sub[:, :, 0]
    gray += sub[:, :, 2]
    gray >>= 2
    gray_u8 = gray.astype(np.uint8)

    # 9x8 grid spanning the full thumbnail for 64-bit horizontal difference hash
    gys = np.linspace(0, max(0, gray_u8.shape[0] - 1), 8, dtype=np.intp)
    gxs = np.linspace(0, max(0, gray_u8.shape[1] - 1), 9, dtype=np.intp)
    small = gray_u8[gys][:, gxs]
    diff = (small[:, 1:] > small[:, :-1]).ravel()
    return gray_u8, _pack_dhash_64(diff)


def compute_dhash(image_or_bgra: np.ndarray | Image.Image) -> int:
    """Compute a 64-bit perceptual difference hash for a numpy BGRA/RGB array or PIL Image."""
    if isinstance(image_or_bgra, Image.Image):
        arr = np.asarray(image_or_bgra.convert("L").resize((9, 8), Image.Resampling.BILINEAR))
        diff = (arr[:, 1:] > arr[:, :-1]).ravel()
        return _pack_dhash_64(diff)
    _, dhash = compute_frame_signature(image_or_bgra)
    return dhash


def hamming_distance(h1: int, h2: int) -> int:
    """Bitwise Hamming distance between two 64-bit dHashes."""
    return (h1 ^ h2).bit_count()


def frame_mse(sig_a: np.ndarray, sig_b: np.ndarray) -> float:
    """Mean Squared Error between two grayscale signature thumbnails."""
    if sig_a.shape != sig_b.shape:
        return float("inf")
    d = sig_a.astype(np.float32) - sig_b.astype(np.float32)
    return float(np.mean(d * d))


def _is_likely_black(bgra: np.ndarray) -> bool:
    """Fast 32x32 sampled check to detect completely zeroed DXGI or protected frames."""
    h, w = bgra.shape[:2]
    ys = np.linspace(0, max(0, h - 1), min(32, max(1, h)), dtype=np.intp)
    xs = np.linspace(0, max(0, w - 1), min(32, max(1, w)), dtype=np.intp)
    sample = bgra[ys][:, xs, :3]
    return int(sample.max()) == 0


def _target_size(src_w: int, src_h: int, max_edge: int | None) -> tuple[int, int]:
    if not max_edge or max(src_w, src_h) <= max_edge:
        return src_w, src_h
    scale = max_edge / float(max(src_w, src_h))
    return max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale)))


def _fast_downscale_to_pil(bgra: np.ndarray, dst_w: int, dst_h: int, *, copy: bool = True) -> Image.Image:
    """Convert BGRA buffer to RGB PIL image resized to (dst_w, dst_h) without text aliasing."""
    src_h, src_w = bgra.shape[:2]
    if not bgra.flags.c_contiguous:
        bgra = np.ascontiguousarray(bgra)
    if dst_w == src_w and dst_h == src_h:
        img = Image.frombuffer("RGB", (src_w, src_h), bgra, "raw", "BGRX", 0, 1)
        return img.copy() if copy else img

    img = Image.frombuffer("RGB", (src_w, src_h), bgra, "raw", "BGRX", 0, 1)
    rx = src_w / float(dst_w)
    ry = src_h / float(dst_h)
    # BOX filter preserves thin 1px UI text/borders cleanly on >=1.8x downscales in fast C code.
    resample = Image.Resampling.BOX if (rx >= 1.8 and ry >= 1.8) else Image.Resampling.BILINEAR
    return img.resize((dst_w, dst_h), resample)


class _DxgiDuplicator:
    """Pure-ctypes DXGI Desktop Duplication capturer for the primary desktop output."""

    def __init__(self) -> None:
        self._dev = ctypes.c_void_p()
        self._ctx = ctypes.c_void_p()
        self._dup = ctypes.c_void_p()
        self._staging = ctypes.c_void_p()
        self._width = 0
        self._height = 0
        self._fmt = 0
        self._left = 0
        self._top = 0
        self._last_buf: np.ndarray | None = None
        self._initialized = False

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        return (self._left, self._top, self._left + self._width, self._top + self._height)

    def init(self) -> bool:
        self.close()
        dxgi_dev = ctypes.c_void_p()
        adapter = ctypes.c_void_p()
        output = ctypes.c_void_p()
        fallback_output = ctypes.c_void_p()
        fallback_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        chosen_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        out1 = ctypes.c_void_p()
        try:
            fl = wintypes.UINT(0)
            hr = _d3d11.D3D11CreateDevice(
                None,
                _D3D_DRIVER_TYPE_HARDWARE,
                None,
                _D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                None,
                0,
                _D3D11_SDK_VERSION,
                ctypes.byref(self._dev),
                ctypes.byref(fl),
                ctypes.byref(self._ctx),
            )
            if hr != 0:
                self.close()
                return False

            hr, dxgi_dev = com_qi(self._dev, _IID_IDXGIDevice)
            if hr != 0:
                self.close()
                return False

            hr = com_vcall(dxgi_dev, 7, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(adapter))
            if hr != 0:
                self.close()
                return False

            # Enumerate outputs to select an attached, unrotated primary monitor (covering 0,0).
            idx = 0
            while idx < 16:
                cand = ctypes.c_void_p()
                hr = com_vcall(
                    adapter,
                    7,
                    ctypes.c_long,
                    [wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)],
                    idx,
                    ctypes.byref(cand),
                )
                idx += 1
                if (hr & 0xFFFFFFFF) == _DXGI_ERROR_NOT_FOUND or hr != 0 or not cand.value:
                    com_release(cand)
                    break
                desc = _DXGI_OUTPUT_DESC()
                d_hr = com_vcall(cand, 7, ctypes.c_long, [ctypes.POINTER(_DXGI_OUTPUT_DESC)], ctypes.byref(desc))
                if d_hr != 0 or not desc.AttachedToDesktop:
                    com_release(cand)
                    continue
                if int(desc.Rotation) != _DXGI_MODE_ROTATION_IDENTITY:
                    _log.debug("Skipping rotated DXGI output %d (rotation=%s)", idx - 1, desc.Rotation)
                    com_release(cand)
                    continue
                l = int(desc.DesktopCoordinates.left)
                t = int(desc.DesktopCoordinates.top)
                r = int(desc.DesktopCoordinates.right)
                b = int(desc.DesktopCoordinates.bottom)
                w, h = r - l, b - t
                if w <= 0 or h <= 0:
                    com_release(cand)
                    continue
                if l <= 0 < r and t <= 0 < b:
                    output = cand
                    chosen_rect = (l, t, w, h)
                    break
                if not fallback_output.value:
                    fallback_output = cand
                    fallback_rect = (l, t, w, h)
                else:
                    com_release(cand)

            if not output.value and fallback_output.value:
                output = fallback_output
                fallback_output = ctypes.c_void_p()
                chosen_rect = fallback_rect

            if not output.value:
                self.close()
                return False

            self._left, self._top, self._width, self._height = chosen_rect

            hr, out1 = com_qi(output, _IID_IDXGIOutput1)
            if hr != 0:
                self.close()
                return False

            hr = com_vcall(
                out1,
                22,
                ctypes.c_long,
                [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                self._dev,
                ctypes.byref(self._dup),
            )
            if hr != 0 or not self._dup.value:
                self.close()
                return False

            self._initialized = True
            return True
        except Exception as exc:
            _log.debug("DXGI init failed: %s", exc)
            self.close()
            return False
        finally:
            com_release(out1)
            com_release(fallback_output)
            com_release(output)
            com_release(adapter)
            com_release(dxgi_dev)

    def _ensure_staging(self, width: int, height: int, fmt: int) -> bool:
        if self._staging.value and self._width == width and self._height == height and self._fmt == fmt:
            return True
        com_release(self._staging)
        self._width = width
        self._height = height
        self._fmt = fmt
        desc = _D3D11_TEXTURE2D_DESC()
        desc.Width = width
        desc.Height = height
        desc.MipLevels = 1
        desc.ArraySize = 1
        desc.Format = fmt
        desc.SampleDesc.Count = 1
        desc.SampleDesc.Quality = 0
        desc.Usage = _D3D11_USAGE_STAGING
        desc.BindFlags = 0
        desc.CPUAccessFlags = _D3D11_CPU_ACCESS_READ
        desc.MiscFlags = 0
        # ID3D11Device::CreateTexture2D = slot 5
        hr = com_vcall(
            self._dev,
            5,
            ctypes.c_long,
            [ctypes.POINTER(_D3D11_TEXTURE2D_DESC), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
            ctypes.byref(desc),
            None,
            ctypes.byref(self._staging),
        )
        return hr == 0 and bool(self._staging.value)

    def grab(self, timeout_ms: int = 8) -> tuple[str, np.ndarray | None, int, int]:
        """Grab full primary output.

        Returns (status, bgra_array_or_None, origin_left, origin_top):
        - status == "ok": fresh GPU frame in numpy array (H, W, 4) uint8 BGRA.
        - status == "unchanged": WAIT_TIMEOUT, returns cached _last_buf (if any).
        - status == "lost": ACCESS_LOST, caller should re-init or fall back to GDI.
        - status == "error": other DXGI error.
        """
        if not self._initialized:
            return "error", None, 0, 0

        frame_info = _DXGI_OUTDUPL_FRAME_INFO()
        desktop_res = ctypes.c_void_p()
        tex = ctypes.c_void_p()
        frame_acquired = False
        mapped = False
        try:
            # IDXGIOutputDuplication::AcquireNextFrame = slot 8
            hr = com_vcall(
                self._dup,
                8,
                ctypes.c_long,
                [wintypes.UINT, ctypes.POINTER(_DXGI_OUTDUPL_FRAME_INFO), ctypes.POINTER(ctypes.c_void_p)],
                timeout_ms,
                ctypes.byref(frame_info),
                ctypes.byref(desktop_res),
            )
            hr_u = hr & 0xFFFFFFFF
            if hr_u == _DXGI_ERROR_WAIT_TIMEOUT:
                if self._last_buf is not None:
                    return "unchanged", self._last_buf, self._left, self._top
                return "error", None, self._left, self._top
            if hr_u == _DXGI_ERROR_ACCESS_LOST:
                return "lost", None, self._left, self._top
            if hr != 0:
                return "error", None, self._left, self._top
            frame_acquired = True

            # Some DXGI events update only the mouse pointer without presenting a desktop frame.
            if frame_info.LastPresentTime == 0 and self._last_buf is not None:
                return "unchanged", self._last_buf, self._left, self._top

            hr, tex = com_qi(desktop_res, _IID_ID3D11Texture2D)
            if hr != 0:
                return "error", None, self._left, self._top

            tdesc = _D3D11_TEXTURE2D_DESC()
            # ID3D11Texture2D::GetDesc = slot 10
            com_vcall(tex, 10, None, [ctypes.POINTER(_D3D11_TEXTURE2D_DESC)], ctypes.byref(tdesc))
            # Only 32-bit BGRA formats (87=B8G8R8A8_UNORM, 88=B8G8R8X8_UNORM, 91=B8G8R8A8_UNORM_SRGB).
            if int(tdesc.Format) not in (87, 88, 91):
                return "error", None, self._left, self._top
            w, h = int(tdesc.Width), int(tdesc.Height)
            if not self._ensure_staging(w, h, int(tdesc.Format)):
                return "error", None, self._left, self._top

            # ID3D11DeviceContext::CopyResource = slot 47
            com_vcall(
                self._ctx,
                47,
                None,
                [ctypes.c_void_p, ctypes.c_void_p],
                self._staging,
                tex,
            )

            sub = _D3D11_MAPPED_SUBRESOURCE()
            # ID3D11DeviceContext::Map = slot 14
            hr = com_vcall(
                self._ctx,
                14,
                ctypes.c_long,
                [
                    ctypes.c_void_p,
                    wintypes.UINT,
                    ctypes.c_int,
                    wintypes.UINT,
                    ctypes.POINTER(_D3D11_MAPPED_SUBRESOURCE),
                ],
                self._staging,
                0,
                _D3D11_MAP_READ,
                0,
                ctypes.byref(sub),
            )
            if hr != 0 or not sub.pData:
                return "error", None, self._left, self._top
            mapped = True

            pitch = int(sub.RowPitch)
            if self._last_buf is None or self._last_buf.shape != (h, w, 4):
                self._last_buf = np.empty((h, w, 4), dtype=np.uint8)

            raw_bytes = (ctypes.c_ubyte * (pitch * h)).from_address(sub.pData)
            src = np.frombuffer(raw_bytes, dtype=np.uint8).reshape((h, pitch))
            # Fast C memcpy per-row strip if padded, or single copy when tightly packed.
            if pitch == w * 4:
                np.copyto(self._last_buf.reshape((h, pitch)), src)
            else:
                np.copyto(self._last_buf, src[:, : w * 4].reshape((h, w, 4)))

            return "ok", self._last_buf, self._left, self._top
        except Exception as exc:
            global _last_dxgi_log_ts
            now_m = time.monotonic()
            if now_m - _last_dxgi_log_ts >= 5.0:
                _last_dxgi_log_ts = now_m
                _log.debug("DXGI grab failed: %s", exc)
            return "error", None, self._left, self._top
        finally:
            if mapped:
                # ID3D11DeviceContext::Unmap = slot 15
                com_vcall(self._ctx, 15, None, [ctypes.c_void_p, wintypes.UINT], self._staging, 0)
            com_release(tex)
            com_release(desktop_res)
            if frame_acquired and self._dup.value:
                # IDXGIOutputDuplication::ReleaseFrame = slot 14
                com_vcall(self._dup, 14, ctypes.c_long, [])

    def close(self) -> None:
        self._initialized = False
        self._last_buf = None
        self._fmt = 0
        com_release(self._staging)
        com_release(self._dup)
        com_release(self._ctx)
        com_release(self._dev)


class _GdiCapturer:
    """Persistent GDI DIBSection + BitBlt capturer (zero GetDIBits copy)."""

    def __init__(self) -> None:
        self._hdc_screen: int = 0
        self._hdc_mem: int = 0
        self._hdib: int = 0
        self._old_obj: int = 0
        self._buf: np.ndarray | None = None
        self._w = 0
        self._h = 0

    def _ensure(self, width: int, height: int) -> np.ndarray:
        if not self._hdc_screen:
            self._hdc_screen = user32.GetDC(0)
            if not self._hdc_screen:
                raise RuntimeError("GetDC(0) failed")
        if not self._hdc_mem:
            self._hdc_mem = gdi32.CreateCompatibleDC(self._hdc_screen)
            if not self._hdc_mem:
                raise RuntimeError("CreateCompatibleDC failed")
        if self._hdib and self._w == width and self._h == height and self._buf is not None:
            return self._buf
        if self._hdib:
            gdi32.SelectObject(self._hdc_mem, self._old_obj)
            gdi32.DeleteObject(self._hdib)
            self._hdib = 0
            self._old_obj = 0
            self._buf = None
            self._w = 0
            self._h = 0

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        ppv = ctypes.c_void_p()
        hdib = gdi32.CreateDIBSection(
            self._hdc_mem, ctypes.byref(bmi), _DIB_RGB_COLORS, ctypes.byref(ppv), None, 0
        )
        if not hdib or not ppv.value:
            raise RuntimeError(f"CreateDIBSection failed for {width}x{height}")
        self._old_obj = gdi32.SelectObject(self._hdc_mem, hdib)
        self._hdib = hdib
        self._w = width
        self._h = height
        arr_type = ctypes.c_uint8 * (width * height * 4)
        self._buf = np.frombuffer(arr_type.from_address(ppv.value), dtype=np.uint8).reshape(
            (height, width, 4)
        )
        return self._buf

    def grab(self, left: int, top: int, width: int, height: int) -> np.ndarray:
        buf = self._ensure(width, height)
        ok = gdi32.BitBlt(
            self._hdc_mem, 0, 0, width, height, self._hdc_screen, left, top, _SRCCOPY
        )
        if not ok:
            # Refresh screen/mem DC once (recovers from display mode switch / monitor reconnect).
            self.close()
            buf = self._ensure(width, height)
            ok = gdi32.BitBlt(
                self._hdc_mem, 0, 0, width, height, self._hdc_screen, left, top, _SRCCOPY
            )
            if not ok:
                raise RuntimeError(f"BitBlt failed for ({left}, {top}, {width}x{height})")
        return buf

    def close(self) -> None:
        if self._hdib and self._hdc_mem:
            gdi32.SelectObject(self._hdc_mem, self._old_obj)
            gdi32.DeleteObject(self._hdib)
        self._hdib = 0
        self._old_obj = 0
        self._buf = None
        self._w = 0
        self._h = 0
        if self._hdc_mem:
            gdi32.DeleteDC(self._hdc_mem)
            self._hdc_mem = 0
        if self._hdc_screen:
            user32.ReleaseDC(0, self._hdc_screen)
            self._hdc_screen = 0


class ScreenCapture:
    """Thread-safe ultra-fast desktop capturer with DXGI + GDI BitBlt fallback.

    Typical usage:
        with ScreenCapture(max_edge=1280, jpeg_quality=75) as cap:
            frame = cap.capture_full()
            if frame.changed:
                send_to_llm(frame.jpeg_bytes)
            sx, sy = frame.norm_to_screen(500, 300)
    """

    def __init__(
        self,
        backend: Literal["auto", "dxgi", "gdi"] = "auto",
        max_edge: int | None = 1280,
        jpeg_quality: int = 75,
        mse_threshold: float = 2.0,
        dhash_threshold: int = 1,
        dxgi_timeout_ms: int = 8,
    ) -> None:
        ensure_dpi_aware()
        self.backend_pref = backend
        self.max_edge = max_edge
        self.jpeg_quality = int(jpeg_quality)
        self.mse_threshold = float(mse_threshold)
        self.dhash_threshold = int(dhash_threshold)
        self.dxgi_timeout_ms = int(dxgi_timeout_ms)

        self._lock = threading.RLock()
        self._gdi = _GdiCapturer()
        self._dxgi: _DxgiDuplicator | None = None
        self._dxgi_ready = False
        self._dxgi_failures = 0
        self._dxgi_black_frames = 0
        self._dxgi_retry_after = 0.0
        self._jpeg_buf = io.BytesIO()

        self._last_sig: np.ndarray | None = None
        self._last_dhash: int | None = None
        self._last_geom: tuple[int, int, int, int] | None = None
        self._last_jpeg: bytes | None = None
        self._last_jpeg_params: tuple[int, int, int | None, int] | None = None

        if backend in ("auto", "dxgi"):
            if not self._try_init_dxgi():
                self._dxgi_retry_after = time.monotonic() + 30.0

    def _try_init_dxgi(self) -> bool:
        if self._dxgi is None:
            self._dxgi = _DxgiDuplicator()
        self._dxgi_ready = self._dxgi.init()
        if self._dxgi_ready:
            self._dxgi_black_frames = 0
        return self._dxgi_ready

    @property
    def active_backend(self) -> str:
        if self.backend_pref == "gdi":
            return "gdi"
        return "dxgi" if self._dxgi_ready else "gdi"

    def capture(
        self,
        mode: Literal["full", "active_window", "cursor_region", "region"] = "full",
        *,
        region: tuple[int, int, int, int] | None = None,
        cursor_radius: int = 320,
        max_edge: int | None = -1,  # type: ignore[assignment]
        jpeg_quality: int | None = None,
        skip_encode_if_unchanged: bool = False,
        force_gdi: bool = False,
        monitor: Literal["primary", "cursor"] = "primary",
    ) -> CaptureFrame:
        """Capture the screen according to `mode` and return a `CaptureFrame`.

        Args:
            mode: "full", "active_window", "cursor_region", or "region".
            region: (left, top, width, height) required when mode == "region".
            cursor_radius: half-size in px for mode == "cursor_region".
            max_edge: override default max edge (`None` keeps native resolution).
            jpeg_quality: override default JPEG quality (1..95).
            skip_encode_if_unchanged: if True and frame matches previous frame geometry
                and content, reuse previous JPEG bytes (or empty bytes if none).
            force_gdi: bypass DXGI for this call.
            monitor: for mode=="full", "primary" (default) or "cursor" monitor.
        """
        eff_max_edge = self.max_edge if max_edge == -1 else max_edge
        eff_quality = self.jpeg_quality if jpeg_quality is None else int(jpeg_quality)

        sw, sh = get_primary_screen_size()
        vleft, vtop, vw, vh = get_virtual_screen_rect()
        vright = vleft + vw
        vbottom = vtop + vh
        cx, cy = get_cursor_pos()
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        fg_title = get_window_text(fg_hwnd) if fg_hwnd else ""

        if mode == "full":
            if monitor == "cursor":
                left, top, width, height = _get_monitor_rect_at(cx, cy)
            else:
                left, top, width, height = 0, 0, sw, sh
        elif mode == "active_window":
            if fg_hwnd:
                l, t, r, b = get_extended_window_rect(fg_hwnd)
                l = max(vleft, l)
                t = max(vtop, t)
                r = min(vright, r)
                b = min(vbottom, b)
                if r - l >= 16 and b - t >= 16:
                    left, top, width, height = l, t, r - l, b - t
                else:
                    left, top, width, height = 0, 0, sw, sh
            else:
                left, top, width, height = 0, 0, sw, sh
        elif mode == "cursor_region":
            r = max(32, int(cursor_radius))
            if vw > 2 * r:
                left = max(vleft, min(vright - 2 * r, cx - r))
            else:
                left = vleft
            if vh > 2 * r:
                top = max(vtop, min(vbottom - 2 * r, cy - r))
            else:
                top = vtop
            width = max(1, min(vright - left, 2 * r))
            height = max(1, min(vbottom - top, 2 * r))
        elif mode == "region":
            if region is None:
                raise ValueError("region=(left, top, width, height) is required for mode='region'")
            rl, rt, rw, rh = region
            left = max(vleft, min(vright - 1, int(rl)))
            top = max(vtop, min(vbottom - 1, int(rt)))
            width = max(1, min(vright - left, int(rw)))
            height = max(1, min(vbottom - top, int(rh)))
        else:
            raise ValueError(f"Unknown capture mode: {mode!r}")

        with self._lock:
            return self._capture_rect(
                left=left,
                top=top,
                width=width,
                height=height,
                max_edge=eff_max_edge,
                quality=eff_quality,
                cursor_x=cx,
                cursor_y=cy,
                fg_hwnd=fg_hwnd,
                fg_title=fg_title,
                skip_encode_if_unchanged=skip_encode_if_unchanged,
                force_gdi=force_gdi,
            )

    def capture_full(
        self,
        *,
        max_edge: int | None = -1,  # type: ignore[assignment]
        jpeg_quality: int | None = None,
        skip_encode_if_unchanged: bool = False,
        force_gdi: bool = False,
    ) -> CaptureFrame:
        return self.capture(
            "full",
            max_edge=max_edge,
            jpeg_quality=jpeg_quality,
            skip_encode_if_unchanged=skip_encode_if_unchanged,
            force_gdi=force_gdi,
        )

    def capture_active_window(
        self,
        *,
        max_edge: int | None = -1,  # type: ignore[assignment]
        jpeg_quality: int | None = None,
    ) -> CaptureFrame:
        return self.capture("active_window", max_edge=max_edge, jpeg_quality=jpeg_quality)

    def capture_around_cursor(
        self,
        radius: int = 320,
        *,
        max_edge: int | None = None,
        jpeg_quality: int | None = 85,
    ) -> CaptureFrame:
        """High-precision zoom crop centered on the current cursor position (native res by default)."""
        return self.capture(
            "cursor_region",
            cursor_radius=radius,
            max_edge=max_edge,
            jpeg_quality=jpeg_quality,
        )

    def capture_region(
        self,
        left: int,
        top: int,
        width: int,
        height: int,
        *,
        max_edge: int | None = None,
        jpeg_quality: int | None = 85,
    ) -> CaptureFrame:
        return self.capture(
            "region",
            region=(left, top, width, height),
            max_edge=max_edge,
            jpeg_quality=jpeg_quality,
        )

    def _capture_rect(
        self,
        *,
        left: int,
        top: int,
        width: int,
        height: int,
        max_edge: int | None,
        quality: int,
        cursor_x: int,
        cursor_y: int,
        fg_hwnd: int,
        fg_title: str,
        skip_encode_if_unchanged: bool,
        force_gdi: bool,
    ) -> CaptureFrame:
        t0 = time.perf_counter()
        backend_used = "gdi"
        bgra: np.ndarray | None = None
        dxgi_unchanged = False

        if (
            not force_gdi
            and self.backend_pref in ("auto", "dxgi")
            and not self._dxgi_ready
            and self._dxgi_retry_after > 0.0
            and time.monotonic() >= self._dxgi_retry_after
        ):
            self._dxgi_retry_after = 0.0
            self._dxgi_failures = 0
            if not self._try_init_dxgi():
                self._dxgi_retry_after = time.monotonic() + 30.0

        use_dxgi = (
            not force_gdi
            and self.backend_pref in ("auto", "dxgi")
            and self._dxgi_ready
            and self._dxgi is not None
        )
        # Skip DXGI GPU copy+memcpy entirely when requested rect falls outside cached DXGI bounds.
        if use_dxgi and self._dxgi is not None:
            dl, dt, dr, db = self._dxgi.bounds
            if dr > dl and db > dt and not (
                left >= dl and top >= dt and left + width <= dr and top + height <= db
            ):
                use_dxgi = False

        if use_dxgi and self._dxgi is not None:
            eff_timeout = self.dxgi_timeout_ms if self._dxgi._last_buf is not None else max(self.dxgi_timeout_ms, 50)
            status, full_buf, dx_left, dx_top = self._dxgi.grab(timeout_ms=eff_timeout)
            if status in ("ok", "unchanged") and full_buf is not None:
                fh, fw = full_buf.shape[:2]
                # Slice region out of DXGI full frame if coordinates lie within captured output.
                if (
                    left >= dx_left
                    and top >= dx_top
                    and left + width <= dx_left + fw
                    and top + height <= dx_top + fh
                ):
                    rl = left - dx_left
                    rt = top - dx_top
                    if rl == 0 and rt == 0 and width == fw and height == fh:
                        candidate = full_buf
                    else:
                        candidate = np.ascontiguousarray(full_buf[rt : rt + height, rl : rl + width])
                    # Guard against black frames (DRM/mode-switch) and back off after consecutive hits.
                    if status == "unchanged" or not _is_likely_black(candidate):
                        bgra = candidate
                        backend_used = "dxgi-cached" if status == "unchanged" else "dxgi"
                        dxgi_unchanged = status == "unchanged"
                        self._dxgi_failures = 0
                        self._dxgi_black_frames = 0
                    else:
                        self._dxgi_black_frames += 1
                        if self._dxgi_black_frames >= 3:
                            self._dxgi_ready = False
                            self._dxgi_retry_after = time.monotonic() + 30.0
                            self._dxgi_black_frames = 0
            elif status == "lost":
                self._dxgi_ready = False
                self._dxgi_failures += 1
                if self._dxgi_failures <= 3:
                    if not self._try_init_dxgi():
                        self._dxgi_retry_after = time.monotonic() + 30.0
                else:
                    self._dxgi_retry_after = time.monotonic() + 30.0
            else:
                self._dxgi_failures += 1
                if self.backend_pref == "dxgi" and self._dxgi_failures <= 3:
                    if not self._try_init_dxgi():
                        self._dxgi_retry_after = time.monotonic() + 30.0
                elif self._dxgi_failures >= 5:
                    # Avoid paying 50ms DXGI timeout on every frame when locked/unavailable.
                    self._dxgi_ready = False
                    self._dxgi_retry_after = time.monotonic() + 30.0

        if bgra is None:
            bgra = self._gdi.grab(left, top, width, height)
            backend_used = "gdi"

        t1 = time.perf_counter()

        geom = (left, top, width, height)
        if dxgi_unchanged and self._last_geom == geom and self._last_sig is not None and self._last_dhash is not None:
            changed = False
            diff_score = 0.0
            dhash = self._last_dhash
        else:
            sig, dhash = compute_frame_signature(bgra)
            if self._last_geom == geom and self._last_sig is not None and self._last_dhash is not None:
                diff_score = frame_mse(sig, self._last_sig)
                hd = hamming_distance(dhash, self._last_dhash)
                changed = (diff_score > self.mse_threshold) or (hd > self.dhash_threshold)
            else:
                diff_score = float("inf")
                changed = True
            self._last_sig = sig
            self._last_dhash = dhash
            self._last_geom = geom

        t2 = time.perf_counter()

        dst_w, dst_h = _target_size(width, height, max_edge)
        jpeg_params = (width, height, max_edge, quality)
        if (
            skip_encode_if_unchanged
            and not changed
            and self._last_jpeg is not None
            and self._last_jpeg_params == jpeg_params
        ):
            jpeg_bytes = self._last_jpeg
            t3 = t2
            t4 = t2
        else:
            img = _fast_downscale_to_pil(bgra, dst_w, dst_h, copy=False)
            t3 = time.perf_counter()
            bio = self._jpeg_buf
            bio.seek(0)
            bio.truncate(0)
            img.save(bio, format="JPEG", quality=quality, subsampling="4:2:0")
            jpeg_bytes = bio.getvalue()
            t4 = time.perf_counter()
            self._last_jpeg = jpeg_bytes
            self._last_jpeg_params = jpeg_params

        scale_x = width / float(dst_w)
        scale_y = height / float(dst_h)
        c_ix = max(0, min(max(0, dst_w - 1), int(round((cursor_x - left) / scale_x))))
        c_iy = max(0, min(max(0, dst_h - 1), int(round((cursor_y - top) / scale_y))))
        c_nx = max(0, min(1000, int(round((cursor_x - left) / width * 1000.0))))
        c_ny = max(0, min(1000, int(round((cursor_y - top) / height * 1000.0))))

        return CaptureFrame(
            jpeg_bytes=jpeg_bytes,
            orig_left=left,
            orig_top=top,
            orig_width=width,
            orig_height=height,
            width=dst_w,
            height=dst_h,
            scale_x=scale_x,
            scale_y=scale_y,
            cursor_x=cursor_x,
            cursor_y=cursor_y,
            cursor_img_x=c_ix,
            cursor_img_y=c_iy,
            cursor_norm_x=c_nx,
            cursor_norm_y=c_ny,
            foreground_hwnd=fg_hwnd,
            foreground_title=fg_title,
            backend=backend_used,
            changed=changed,
            diff_score=0.0 if diff_score == float("inf") else round(diff_score, 3),
            dhash=dhash,
            capture_ms=(t1 - t0) * 1000.0,
            diff_ms=(t2 - t1) * 1000.0,
            resize_ms=(t3 - t2) * 1000.0,
            encode_ms=(t4 - t3) * 1000.0,
            total_ms=(t4 - t0) * 1000.0,
            timestamp=time.time(),
        )

    def reset_diff(self) -> None:
        """Clear previous frame hash/signature so the next capture reports changed=True."""
        with self._lock:
            self._last_sig = None
            self._last_dhash = None
            self._last_geom = None
            self._last_jpeg = None
            self._last_jpeg_params = None

    def close(self) -> None:
        with self._lock:
            if self._dxgi is not None:
                self._dxgi.close()
                self._dxgi = None
            self._dxgi_ready = False
            self._gdi.close()

    def __enter__(self) -> "ScreenCapture":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
