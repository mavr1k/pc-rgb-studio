"""Screen Ambilight: maps monitor edges to rear LEDs and dominant color to case & RAM."""
import colorsys
from color_utils import clamp, lerp_rgb, scale

META = {
    "id": "ambilight",
    "name": "Screen Ambilight",
    "description": "Syncs monitor rear LEDs to screen edges and blends case/RAM with ambient colors",
    "needs_screen": True,
    "params": [
        {"key": "saturation", "label": "Color Boost", "type": "range", "min": 0.8, "max": 2.0, "step": 0.05, "default": 1.25},
        {"key": "min_level", "label": "Min Ambient", "type": "range", "min": 0.0, "max": 0.35, "step": 0.02, "default": 0.06},
        {"key": "case_follow", "label": "Sync Case Fans & RAM", "type": "toggle", "default": True},
        {"key": "mirror_x", "label": "Reverse Monitor Ring", "type": "toggle", "default": False},
    ],
    "i18n": {
        "ua": {
            "name": "Амбілайт екрану",
            "description": "Синхронізує задню підсвітку монітора з краями екрану, а корпус/ОЗП — із загальним тоном",
            "params": {
                "saturation": "Насиченість кольорів",
                "min_level": "Мін. підсвітка",
                "case_follow": "Синхронізувати корпус і ОЗП",
                "mirror_x": "Розвернути кільце монітора",
            },
        }
    },
}


def _boost_sat(rgb, sat_mult: float, min_lvl: float):
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    s = clamp(s * sat_mult)
    v = max(min_lvl, v)
    rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
    return (int(round(rr * 255)), int(round(gg * 255)), int(round(bb * 255)))


def render(t, ctx, p):
    sat = float(p.get("saturation", 1.25))
    min_lvl = float(p.get("min_level", 0.06))
    case_follow = bool(p.get("case_follow", True))
    mirror = bool(p.get("mirror_x", False))

    ring = ctx.screen_ring or [(20, 40, 80)] * 24
    dom = _boost_sat(ctx.screen_dominant, sat, min_lvl)

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        if zone.role == "monitor":
            m = len(ring)
            colors = []
            for i in range(n):
                idx = (n - 1 - i) if mirror else i
                # Sample proportional position along the 24-segment screen perimeter ring
                pos = (idx / max(1, n)) * m
                i0 = int(pos) % m
                i1 = (i0 + 1) % m
                c = lerp_rgb(ring[i0], ring[i1], pos - int(pos))
                colors.append(_boost_sat(c, sat, min_lvl))
            out[zone.key] = colors
        elif case_follow:
            out[zone.key] = [dom] * n
        else:
            out[zone.key] = [scale(dom, 0.25)] * n
    return out
