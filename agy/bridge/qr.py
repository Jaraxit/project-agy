"""Zero-dependency pure-Python QR Code generator (ISO/IEC 18004, Byte mode, ECC-M).

Supports Versions 1-10 (up to 213 bytes at ECC-M) so pairing
URIs (``agyphone://pair?...`` / ``projectagy://pair?...``) and nonce APK download
URLs render offline with no ``qrcode`` or ``segno`` package installed.
"""

from __future__ import annotations

import base64
from functools import lru_cache
import io
from typing import List, Tuple

# Galois field GF(256) with primitive polynomial 0x11d
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256


def _init_gf() -> None:
    x = 1
    for i in range(255):
        _GF_EXP[i] = x
        _GF_LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _GF_EXP[i] = _GF_EXP[i - 255]


_init_gf()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


@lru_cache(maxsize=16)
def _rs_generator(degree: int) -> Tuple[int, ...]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            next_poly[j] ^= coef
            next_poly[j + 1] ^= _gf_mul(coef, root)
        poly = next_poly
    return tuple(poly)


def _rs_encode(data: List[int], ec_len: int) -> List[int]:
    gen = _rs_generator(ec_len)
    buf = list(data) + [0] * ec_len
    for i in range(len(data)):
        factor = buf[i]
        if factor != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], factor)
    return buf[len(data) :]


# Version -> (total_codewords, ec_per_block, blocks_group1, data_g1, blocks_group2, data_g2)
# ECC Level M (15% recovery)
_VERSION_SPECS_M: dict[int, Tuple[int, int, int, int, int, int]] = {
    1: (26, 10, 1, 16, 0, 0),
    2: (44, 16, 1, 28, 0, 0),
    3: (70, 26, 1, 44, 0, 0),
    4: (100, 18, 2, 32, 0, 0),
    5: (134, 24, 2, 43, 0, 0),
    6: (172, 16, 4, 27, 0, 0),
    7: (196, 18, 4, 31, 0, 0),
    8: (242, 22, 2, 38, 2, 39),
    9: (292, 22, 3, 36, 2, 37),
    10: (346, 26, 4, 43, 1, 44),
}

# Alignment pattern center coordinates (ISO/IEC 18004 Table E.1)
_ALIGNMENT_LOCATIONS: dict[int, List[int]] = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}

# Version info bits (Versions 7-10)
_VERSION_INFO_POLY = 0x1F25
_FORMAT_INFO_POLY = 0x537
_FORMAT_INFO_MASK = 0x5412


def _bch_format_bits(ecc_level_bits: int, mask_pattern: int) -> int:
    data = (ecc_level_bits << 3) | mask_pattern
    rem = data << 10
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= _FORMAT_INFO_POLY << i
    return ((data << 10) | rem) ^ _FORMAT_INFO_MASK


def _bch_version_bits(version: int) -> int:
    rem = version << 12
    for i in range(5, -1, -1):
        if rem & (1 << (i + 12)):
            rem ^= _VERSION_INFO_POLY << i
    return (version << 12) | rem


def _select_version_m(byte_len: int) -> int:
    for v in range(1, 11):
        _, _, b1, d1, b2, d2 = _VERSION_SPECS_M[v]
        total_data_bytes = b1 * d1 + b2 * d2
        # 4-bit mode + (8 or 16)-bit length + payload + 4-bit terminator
        len_bits = 8 if v <= 9 else 16
        capacity_bits = total_data_bytes * 8
        needed_bits = 4 + len_bits + byte_len * 8
        if needed_bits <= capacity_bits:
            return v
    raise ValueError(f"QR payload too long for Version 10 ECC-M ({byte_len} bytes)")


def _build_codewords(payload: bytes, version: int) -> List[int]:
    _, ec_len, b1, d1, b2, d2 = _VERSION_SPECS_M[version]
    total_data = b1 * d1 + b2 * d2

    bits: List[int] = []

    def push_bits(val: int, count: int) -> None:
        for i in range(count - 1, -1, -1):
            bits.append((val >> i) & 1)

    push_bits(0b0100, 4)  # Byte mode
    push_bits(len(payload), 8 if version <= 9 else 16)
    for b in payload:
        push_bits(b, 8)

    remaining = total_data * 8 - len(bits)
    push_bits(0, min(4, max(0, remaining)))
    while len(bits) % 8 != 0:
        bits.append(0)

    data_bytes: List[int] = []
    for i in range(0, len(bits), 8):
        val = 0
        for k in range(8):
            val = (val << 1) | bits[i + k]
        data_bytes.append(val)

    pad_cycle = (0xEC, 0x11)
    idx = 0
    while len(data_bytes) < total_data:
        data_bytes.append(pad_cycle[idx & 1])
        idx += 1

    # Split into blocks and compute Reed-Solomon ECC
    blocks: List[List[int]] = []
    ec_blocks: List[List[int]] = []
    offset = 0
    for _ in range(b1):
        blk = data_bytes[offset : offset + d1]
        offset += d1
        blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))
    for _ in range(b2):
        blk = data_bytes[offset : offset + d2]
        offset += d2
        blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))

    # Interleave data codewords, then ECC codewords
    interleaved: List[int] = []
    max_data = max(d1, d2)
    for i in range(max_data):
        for blk in blocks:
            if i < len(blk):
                interleaved.append(blk[i])
    for i in range(ec_len):
        for ec in ec_blocks:
            interleaved.append(ec[i])
    return interleaved


def _place_finder(grid: List[List[int]], is_func: List[List[bool]], r0: int, c0: int) -> None:
    size = len(grid)
    for dr in range(-1, 8):
        for dc in range(-1, 8):
            r, c = r0 + dr, c0 + dc
            if not (0 <= r < size and 0 <= c < size):
                continue
            in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
            dark = False
            if in_outer:
                if dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                    dark = True
            grid[r][c] = 1 if dark else 0
            is_func[r][c] = True


def _place_alignment(grid: List[List[int]], is_func: List[List[bool]], r_center: int, c_center: int) -> None:
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            r, c = r_center + dr, c_center + dc
            if is_func[r][c]:
                continue
            dark = max(abs(dr), abs(dc)) in (0, 2)
            grid[r][c] = 1 if dark else 0
            is_func[r][c] = True


def _write_format_bits(grid: List[List[int]], mask: int) -> None:
    size = len(grid)
    bits = _bch_format_bits(0b00, mask)  # ECC M = 00

    # Around top-left finder (ISO/IEC 18004: bit 0 LSB at (0,8) .. bit 14 MSB at (8,0))
    for i in range(6):
        grid[i][8] = (bits >> i) & 1
    grid[7][8] = (bits >> 6) & 1
    grid[8][8] = (bits >> 7) & 1
    grid[8][7] = (bits >> 8) & 1
    for i in range(9, 15):
        grid[8][14 - i] = (bits >> i) & 1

    # Bottom-left & top-right strips
    for i in range(8):
        grid[8][size - 1 - i] = (bits >> i) & 1
    for i in range(8, 15):
        grid[size - 15 + i][8] = (bits >> i) & 1
    grid[size - 8][8] = 1  # dark module


def _mask_cond(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty(grid: List[List[int]]) -> int:
    n = len(grid)
    score = 0
    # Horizontal & vertical runs
    for is_row in (True, False):
        for i in range(n):
            run_val = -1
            run_len = 0
            for j in range(n):
                v = grid[i][j] if is_row else grid[j][i]
                if v == run_val:
                    run_len += 1
                else:
                    if run_len >= 5:
                        score += 3 + (run_len - 5)
                    run_val = v
                    run_len = 1
            if run_len >= 5:
                score += 3 + (run_len - 5)
    # 2x2 blocks
    for r in range(n - 1):
        for c in range(n - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    # Finder-like patterns
    pat1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    pat2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for i in range(n):
        row = grid[i]
        for j in range(n - 10):
            seg = row[j : j + 11]
            if seg == pat1 or seg == pat2:
                score += 40
            if (
                (grid[j][i] == 1 and all(grid[j + k][i] == pat1[k] for k in range(1, 11)))
                or (grid[j][i] == 0 and all(grid[j + k][i] == pat2[k] for k in range(1, 11)))
            ):
                score += 40
    # Dark ratio
    dark = sum(sum(r) for r in grid)
    pct = abs(dark * 100.0 / (n * n) - 50.0)
    score += int(pct // 5) * 10
    return score


def encode_qr_matrix(text: str) -> List[List[bool]]:
    """Encode UTF-8 text into a boolean QR matrix (True = dark module)."""
    payload = text.encode("utf-8")
    version = _select_version_m(len(payload))
    size = 17 + 4 * version
    codewords = _build_codewords(payload, version)

    grid = [[0] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    # Finder patterns
    _place_finder(grid, is_func, 0, 0)
    _place_finder(grid, is_func, 0, size - 7)
    _place_finder(grid, is_func, size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if not is_func[6][i]:
            grid[6][i] = val
            is_func[6][i] = True
        if not is_func[i][6]:
            grid[i][6] = val
            is_func[i][6] = True

    # Alignment patterns
    locs = _ALIGNMENT_LOCATIONS[version]
    for r in locs:
        for c in locs:
            if (r == 6 and c == 6) or (r == 6 and c == size - 7) or (r == size - 7 and c == 6):
                continue
            _place_alignment(grid, is_func, r, c)

    # Reserve format info areas
    for i in range(9):
        is_func[8][i] = True
        is_func[i][8] = True
    for i in range(8):
        is_func[8][size - 1 - i] = True
    for i in range(7):
        is_func[size - 1 - i][8] = True
    grid[size - 8][8] = 1
    is_func[size - 8][8] = True

    # Version info for v >= 7
    if version >= 7:
        vbits = _bch_version_bits(version)
        for i in range(18):
            bit = (vbits >> i) & 1
            a = size - 11 + (i % 3)
            b = i // 3
            grid[a][b] = bit
            is_func[a][b] = True
            grid[b][a] = bit
            is_func[b][a] = True

    # Place data bits in zig-zag columns
    bit_stream: List[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bit_stream.append((cw >> shift) & 1)

    bit_idx = 0
    upward = True
    right = size - 1
    while right >= 1:
        if right == 6:
            right -= 1
            continue
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, 1):
                c = right - dc
                if not is_func[r][c]:
                    grid[r][c] = bit_stream[bit_idx] if bit_idx < len(bit_stream) else 0
                    bit_idx += 1
        upward = not upward
        right -= 2

    # Choose optimal mask pattern (0..7)
    best_score = 10**9
    best_grid: List[List[int]] = grid
    for mask in range(8):
        cand = [row[:] for row in grid]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_cond(mask, r, c):
                    cand[r][c] ^= 1
        _write_format_bits(cand, mask)
        sc = _penalty(cand)
        if sc < best_score:
            best_score = sc
            best_grid = cand

    return [[bool(v) for v in row] for row in best_grid]


def _matrix_to_svg(matrix: List[List[bool]], border: int = 3, box_size: int = 6) -> str:
    n = len(matrix)
    dim = (n + border * 2) * box_size
    rects: List[str] = []
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                x = (c + border) * box_size
                y = (r + border) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{box_size}" height="{box_size}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" shape-rendering="crispEdges" role="img" aria-label="QR code">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#0b0f17">{"".join(rects)}</g></svg>'
    )


def qr_to_svg(text: str, border: int = 3, box_size: int = 6) -> str:
    return _matrix_to_svg(encode_qr_matrix(text), border=border, box_size=box_size)


def qr_to_data_url(text: str, border: int = 3, width: int = 260) -> str:
    """Return a PNG data URL (using Pillow if available) or SVG data URL fallback."""
    matrix = encode_qr_matrix(text)
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        svg = _matrix_to_svg(matrix, border=border, box_size=6)
        b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return f"data:image/svg+xml;base64,{b64}"
    try:
        n = len(matrix)
        modules = n + border * 2
        scale = max(2, width // modules)
        img_size = modules * scale
        img = Image.new("RGB", (img_size, img_size), "#FFFFFF")
        draw = ImageDraw.Draw(img)
        for r, row in enumerate(matrix):
            for c, dark in enumerate(row):
                if dark:
                    x0 = (c + border) * scale
                    y0 = (r + border) * scale
                    draw.rectangle((x0, y0, x0 + scale - 1, y0 + scale - 1), fill="#0B0F17")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        svg = _matrix_to_svg(matrix, border=border, box_size=6)
        b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return f"data:image/svg+xml;base64,{b64}"
