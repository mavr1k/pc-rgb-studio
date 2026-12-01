"""Color math helpers for vibe-coding RGB animations."""
from __future__ import annotations

import colorsys
import math
from typing import List, Sequence, Tuple

RGB = Tuple[int, int, int]


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def hex_to_rgb(hex_str: str) -> RGB:
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (255, 255, 255)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def rgb_to_hex(c: RGB) -> str:
    return f"#{c[0]:02x}{c[1]:02x}{c[2]:02x}"


def hsv(h: float, s: float = 1.0, v: float = 1.0) -> RGB:
    """h in [0, 1) (wraps automatically), s and v in [0, 1]."""
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, clamp(s), clamp(v))
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def scale(c: RGB, factor: float) -> RGB:
    f = clamp(factor, 0.0, 2.0)
    return (
        min(255, max(0, int(round(c[0] * f)))),
        min(255, max(0, int(round(c[1] * f)))),
        min(255, max(0, int(round(c[2] * f)))),
    )


def lerp_rgb(a: RGB, b: RGB, t: float) -> RGB:
    u = clamp(t)
    return (
        int(round(a[0] + (b[0] - a[0]) * u)),
        int(round(a[1] + (b[1] - a[1]) * u)),
        int(round(a[2] + (b[2] - a[2]) * u)),
    )


def add_rgb(a: RGB, b: RGB) -> RGB:
    return (
        min(255, a[0] + b[0]),
        min(255, a[1] + b[1]),
        min(255, a[2] + b[2]),
    )


def sample_gradient(palette: Sequence[RGB], t: float, wrap: bool = True) -> RGB:
    """Smoothly sample a multi-stop color palette at t in [0, 1]."""
    n = len(palette)
    if n == 0:
        return (0, 0, 0)
    if n == 1:
        return palette[0]
    if wrap:
        pos = (t % 1.0) * n
        i0 = int(math.floor(pos)) % n
        i1 = (i0 + 1) % n
        frac = pos - math.floor(pos)
        return lerp_rgb(palette[i0], palette[i1], frac)
    pos = clamp(t) * (n - 1)
    i0 = int(math.floor(pos))
    i1 = min(n - 1, i0 + 1)
    frac = pos - i0
    return lerp_rgb(palette[i0], palette[i1], frac)


def apply_brightness(colors: List[RGB], brightness: float, gamma: float = 1.6) -> List[RGB]:
    """Perceptually smooth global brightness scaling."""
    b = clamp(brightness)
    if b <= 0.001:
        return [(0, 0, 0)] * len(colors)
    if b >= 0.999:
        return colors
    factor = b ** gamma
    return [(int(r * factor), int(g * factor), int(bl * factor)) for (r, g, bl) in colors]
