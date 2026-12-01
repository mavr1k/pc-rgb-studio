"""Organic breathing glow with optional phase offset between RAM and fans."""
import math
from color_utils import hex_to_rgb, lerp_rgb, scale

META = {
    "id": "breathing",
    "name": "Дыхание",
    "description": "Мягкая пульсация с переходом между двумя цветами и сдвигом фазы",
    "params": [
        {"key": "color1", "label": "Основной цвет", "type": "color", "default": "#00e5ff"},
        {"key": "color2", "label": "Второй цвет", "type": "color", "default": "#6c2bd9"},
        {"key": "speed", "label": "Темп дыхания", "type": "range", "min": 0.1, "max": 2.0, "step": 0.05, "default": 0.45},
        {"key": "min_level", "label": "Мин. яркость", "type": "range", "min": 0.0, "max": 0.6, "step": 0.05, "default": 0.12},
        {"key": "phase_split", "label": "Противофаза ОЗУ / Кулеры", "type": "toggle", "default": True},
    ],
}


def render(t, ctx, p):
    c1 = hex_to_rgb(p["color1"])
    c2 = hex_to_rgb(p["color2"])
    speed = float(p["speed"])
    min_lvl = float(p["min_level"])
    split = bool(p["phase_split"])

    out = {}
    for zone in ctx.zones:
        phase = math.pi if (split and zone.role == "ram") else 0.0
        wave = 0.5 - 0.5 * math.cos(t * speed * math.pi * 2.0 + phase)
        # Smooth organic ease
        eased = wave * wave * (3.0 - 2.0 * wave)
        base_color = lerp_rgb(c1, c2, eased)
        lvl = min_lvl + (1.0 - min_lvl) * eased
        col = scale(base_color, lvl)
        out[zone.key] = [col] * zone.count
    return out
