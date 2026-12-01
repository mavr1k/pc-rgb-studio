"""Smooth multi-color wave flowing across RAM and case fans."""
import math
from color_utils import hex_to_rgb, sample_gradient

META = {
    "id": "cyber_wave",
    "name": "Кибер-волна",
    "description": "Плавная волна по палитре из 3 цветов через ОЗУ и вентиляторы",
    "params": [
        {"key": "color1", "label": "Цвет 1", "type": "color", "default": "#00f0ff"},
        {"key": "color2", "label": "Цвет 2", "type": "color", "default": "#9d00ff"},
        {"key": "color3", "label": "Цвет 3", "type": "color", "default": "#ff006e"},
        {"key": "speed", "label": "Скорость", "type": "range", "min": 0.05, "max": 2.5, "step": 0.05, "default": 0.45},
        {"key": "density", "label": "Плотность волны", "type": "range", "min": 0.2, "max": 3.0, "step": 0.1, "default": 1.0},
        {"key": "ram_offset", "label": "Сдвиг фазы ОЗУ", "type": "range", "min": 0.0, "max": 1.0, "step": 0.05, "default": 0.25},
        {"key": "reverse", "label": "Обратное направление", "type": "toggle", "default": False},
    ],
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
