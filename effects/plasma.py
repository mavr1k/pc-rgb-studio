"""Organic aurora / plasma flow built from layered sine waves."""
import math
from color_utils import hex_to_rgb, sample_gradient

META = {
    "id": "plasma",
    "name": "Aurora Plasma",
    "description": "Organic aurora flow built from layered sine waves",
    "params": [
        {"key": "color1", "label": "Color 1", "type": "color", "default": "#00ff9d"},
        {"key": "color2", "label": "Color 2", "type": "color", "default": "#0088ff"},
        {"key": "color3", "label": "Color 3", "type": "color", "default": "#8b1dff"},
        {"key": "color4", "label": "Color 4", "type": "color", "default": "#0a1633"},
        {"key": "speed", "label": "Speed", "type": "range", "min": 0.1, "max": 2.5, "step": 0.05, "default": 0.65},
        {"key": "scale", "label": "Scale", "type": "range", "min": 0.5, "max": 4.0, "step": 0.1, "default": 1.6},
    ],
    "i18n": {
        "ua": {
            "name": "Північне сяйво",
            "description": "Живі переливи плазми з накладених синусоїд",
            "params": {
                "color1": "Колір 1", "color2": "Колір 2", "color3": "Колір 3", "color4": "Колір 4",
                "speed": "Швидкість", "scale": "Масштаб",
            },
        }
    },
}


def render(t, ctx, p):
    palette = [
        hex_to_rgb(p["color1"]),
        hex_to_rgb(p["color2"]),
        hex_to_rgb(p["color3"]),
        hex_to_rgb(p["color4"]),
    ]
    spd = float(p["speed"])
    sc = float(p["scale"])

    out = {}
    for z_i, zone in enumerate(ctx.zones):
        n = max(1, zone.count)
        phase_z = 0 if zone.role == "ram" else z_i
        colors = []
        for i in range(n):
            x = (i / n) * sc * math.pi * 2.0
            v1 = math.sin(x + t * spd * 1.3 + phase_z * 0.7)
            v2 = math.sin(x * 0.6 - t * spd * 0.9 + math.cos(t * spd * 0.4))
            v3 = math.cos((x + phase_z) * 1.1 + t * spd * 0.5)
            u = ((v1 + v2 + v3) / 6.0) + 0.5
            colors.append(sample_gradient(palette, u, wrap=True))
        out[zone.key] = colors
    return out
