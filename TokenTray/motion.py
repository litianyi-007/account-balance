"""Easing and geometry for the floating panel. Kept free of tk so it can be unit tested."""

from __future__ import annotations


def clamp01(t: float) -> float:
    if t < 0:
        return 0.0
    if t > 1:
        return 1.0
    return float(t)


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1 - (1 - t) ** 3


def ease_out_fluent(t: float) -> float:
    """Windows 11 control curve: most of the travel happens early, then it settles."""
    t = clamp01(t)
    if t >= 1:
        return 1.0
    return 1 - 2 ** (-10 * t)


def lerp(start: float, end: float, t: float) -> float:
    return start + (end - start) * t


def lerp_rect(start: tuple[int, int, int, int], end: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    return tuple(int(round(lerp(a, b, t))) for a, b in zip(start, end))  # type: ignore[return-value]


def mix_hex(start: str, end: str, t: float) -> str:
    t = clamp01(t)

    def channel(index: int) -> int:
        left = int(start[index:index + 2], 16)
        right = int(end[index:index + 2], 16)
        return int(round(left + (right - left) * t))

    red, green, blue = channel(1), channel(3), channel(5)
    return f"#{red:02x}{green:02x}{blue:02x}"


def dragged_origin(origin: tuple[int, int], start_pointer: tuple[int, int], pointer: tuple[int, int]) -> tuple[int, int]:
    return (
        int(origin[0] + pointer[0] - start_pointer[0]),
        int(origin[1] + pointer[1] - start_pointer[1]),
    )


def snap_point(
    x: int,
    y: int,
    width: int,
    height: int,
    area: tuple[int, int, int, int],
    threshold: int = 22,
    margin: int = 8,
) -> tuple[int, int]:
    """Pull a window against the work-area edges when it is already close."""
    left, top, right, bottom = area
    x = int(x)
    y = int(y)
    if x - left <= threshold:
        x = left + margin
    elif right - (x + width) <= threshold:
        x = right - width - margin
    if y - top <= threshold:
        y = top + margin
    elif bottom - (y + height) <= threshold:
        y = bottom - height - margin
    return x, y


def anchored_capsule(rect: tuple[int, int, int, int], capsule_w: int, capsule_h: int) -> tuple[int, int, int, int]:
    """Capsule sharing the panel's top edge and horizontal center."""
    x, y, width, _height = rect
    return (int(x + width // 2 - capsule_w // 2), int(y), int(capsule_w), int(capsule_h))


def corner_radius(height: int, *, pill: bool, card: int = 18) -> int:
    """Corner radius in pixels. A collapsed bar stays a rounded rect, not a semicircle."""
    height = max(int(height), 1)
    limit = max(1, height // 2)
    chosen = max(1, int(card))
    if pill:
        chosen = min(chosen, max(1, height // 5))
    return min(chosen, limit)
