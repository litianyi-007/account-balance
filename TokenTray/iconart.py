"""Draw the Token mark: an indigo rounded tile with a white T. Pure Python, no image libraries."""

from __future__ import annotations

import math
import struct
from pathlib import Path

INDIGO = (88, 86, 214)
WHITE = (255, 255, 255)


def _sd_round_box(px: float, py: float, half: float, radius: float) -> float:
    qx = abs(px) - half + radius
    qy = abs(py) - half + radius
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius


def render_rgba(size: int) -> bytes:
    """Return tightly packed RGBA bytes, row-major, top to bottom."""
    if size < 8:
        raise ValueError("size")
    buf = bytearray(size * size * 4)
    radius = size * 0.22
    half = size / 2.0 - 0.5
    bar_x0, bar_x1 = size * 0.26, size * 0.74
    bar_y0, bar_y1 = size * 0.22, size * 0.40
    stem_x0, stem_x1 = size * 0.40, size * 0.60
    stem_y0, stem_y1 = size * 0.22, size * 0.76
    for y in range(size):
        for x in range(size):
            dist = _sd_round_box(x + 0.5 - size / 2.0, y + 0.5 - size / 2.0, half, radius)
            alpha = max(0.0, min(1.0, 0.5 - dist))
            if alpha <= 0:
                continue
            in_t = (bar_x0 <= x < bar_x1 and bar_y0 <= y < bar_y1) or (
                stem_x0 <= x < stem_x1 and stem_y0 <= y < stem_y1
            )
            r, g, b = WHITE if in_t else INDIGO
            i = (y * size + x) * 4
            buf[i] = r
            buf[i + 1] = g
            buf[i + 2] = b
            buf[i + 3] = int(alpha * 255)
    return bytes(buf)


def write_ico(path: str | Path, sizes: tuple[int, ...] = (16, 32, 48, 64, 256)) -> None:
    """Write a multi-resolution .ico for the Windows executable."""
    images = [_ico_image(size, render_rgba(size)) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = []
    for size, blob in zip(sizes, images):
        entries.append(struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,
            size if size < 256 else 0,
            0, 0, 1, 32, len(blob), offset,
        ))
        offset += len(blob)
    Path(path).write_bytes(header + b"".join(entries) + b"".join(images))


def _ico_image(size: int, rgba: bytes) -> bytes:
    """BITMAPINFOHEADER + bottom-up BGRA XOR bitmap + 1-bit AND mask."""
    and_row = ((size + 31) // 32) * 4
    and_size = and_row * size
    xor_size = size * size * 4
    header = struct.pack(
        "<IiiHHIIiiII",
        40, size, size * 2, 1, 32, 0,
        xor_size + and_size, 0, 0, 0, 0,
    )
    xor = bytearray()
    mask = bytearray()
    for y in range(size - 1, -1, -1):
        row_mask = bytearray(and_row)
        for x in range(size):
            i = (y * size + x) * 4
            r, g, b, a = rgba[i:i + 4]
            xor.extend((b, g, r, a))
            if a < 16:
                row_mask[x // 8] |= 0x80 >> (x % 8)
        mask.extend(row_mask)
    return header + bytes(xor) + bytes(mask)


def rgba_to_premultiplied_bgra(rgba: bytes) -> bytes:
    """Windows icons expect premultiplied BGRA."""
    out = bytearray(len(rgba))
    for i in range(0, len(rgba), 4):
        r, g, b, a = rgba[i:i + 4]
        out[i] = b * a // 255
        out[i + 1] = g * a // 255
        out[i + 2] = r * a // 255
        out[i + 3] = a
    return bytes(out)
