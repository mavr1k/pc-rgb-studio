"""Smooth multi-color wave flowing across RAM and case fans."""
import math
from color_utils import hex_to_rgb, sample_gradient

META = {
    "id": "cyber_wave",
    "name": "Cyber Wave",
    "description": "Smooth 3-color palette wave flowing across RAM and fans",
    "params": [
        {"key": "color1", "label": "Color 1", "type": "color", "default": "#00f0ff"},
        {"key": "color2", "label": "Color 2", "type": "color", "default": "#9d00ff"},
        {"key": "color3", "label": "Color 3", "type": "color", "default": "#ff006e"},
        {"key": "speed", "label": "Speed", "type": "range", "min": 0.05, "max": 2.5, "step": 0.05, "default": 0.45},
        {"key": "density", "label": "Wave Density", "type": "range", "min": 0.2, "max": 3.0, "step": 0.1, "default": 1.0},
        {"key": "ram_offset", "label": "RAM Phase Offset", "type": "range", "min": 0.0, "max": 1.0, "step": 0.05, "default": 0.25},
        {"key": "reverse", "label": "Reverse Direction", "type": "toggle", "default": False},
    ],
    "i18n": {
        "ua": {
            "name": "Кібер-хвиля",
            "description": "Плавна хвиля за палітрою з 3 кольорів через ОЗП і вентилятори",
            "params": {
                "color1": "Колір 1", "color2": "Колір 2", "color3": "Колір 3",
                "speed": "Швидкість", "density": "Щільність хвилі",
                "ram_offset": "Зсув фази ОЗП", "reverse": "Зворотний напрямок",
            },
        }
    },
}


def render(t, ctx, p):
    palette = [hex_to_rgb(p["color1"]), hex_to_rgb(p["color2"]), hex_to_rgb(p["color3"])]
    speed = float(p["speed"])
    density = float(p["density"])
    ram_offset = float(p["ram_offset"])
    direction = -1.0 if p["reverse"] else 1.0

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        phase_shift = ram_offset if zone.role == "ram" else 0.0
        colors = []
        for i in range(n):
            u = (i / n) * density + phase_shift - direction * t * speed
            colors.append(sample_gradient(palette, u, wrap=True))
        out[zone.key] = colors
    return out
