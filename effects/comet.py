"""Glowing comet / meteor racing through every zone with a smooth tail."""
import math
from color_utils import add_rgb, hex_to_rgb, scale

META = {
    "id": "comet",
    "name": "Comet",
    "description": "Racing light pulse with a smooth fading tail across all LEDs",
    "params": [
        {"key": "head_color", "label": "Comet Color", "type": "color", "default": "#00f7ff"},
        {"key": "bg_color", "label": "Background", "type": "color", "default": "#0d0424"},
        {"key": "speed", "label": "Speed", "type": "range", "min": 0.1, "max": 3.0, "step": 0.05, "default": 0.7},
        {"key": "tail", "label": "Tail Length", "type": "range", "min": 0.08, "max": 0.85, "step": 0.02, "default": 0.35},
        {"key": "count", "label": "Comet Count", "type": "range", "min": 1, "max": 4, "step": 1, "default": 2},
        {"key": "bounce", "label": "Bounce (Back & Forth)", "type": "toggle", "default": False},
    ],
    "i18n": {
        "ua": {
            "name": "Комета",
            "description": "Імпульс, що біжить з плавним згасаючим хвостом по всіх діодах",
            "params": {
                "head_color": "Колір комети", "bg_color": "Фон", "speed": "Швидкість",
                "tail": "Довжина хвоста", "count": "К-сть комет", "bounce": "Відскік (туди-назад)",
            },
        }
    },
}


def render(t, ctx, p):
    head = hex_to_rgb(p["head_color"])
    bg = hex_to_rgb(p["bg_color"])
    speed = float(p["speed"])
    tail = float(p["tail"])
    num_comets = max(1, int(p["count"]))
    bounce = bool(p["bounce"])

    out = {}
    for z_i, zone in enumerate(ctx.zones):
        n = max(1, zone.count)
        if zone.role == "strip":
            # Smooth ambient pulse in comet colors for 1-zone LED strip
            lvl = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(t * speed * math.pi * 2.0))
            out[zone.key] = [add_rgb(bg, scale(head, lvl))] * n
            continue
        phase_z = 0 if zone.role == "ram" else z_i
        colors = []
        for i in range(n):
            u = i / n
            intensity = 0.0
            for c_idx in range(num_comets):
                raw_pos = (t * speed + c_idx / num_comets + phase_z * 0.15)
                if bounce:
                    cycle = raw_pos % 2.0
                    pos = cycle if cycle <= 1.0 else (2.0 - cycle)
                    dist = abs(u - pos)
                else:
                    pos = raw_pos % 1.0
                    dist = (pos - u) % 1.0
                if dist < tail:
                    falloff = (1.0 - dist / tail) ** 2.2
                    if falloff > intensity:
                        intensity = falloff
            colors.append(add_rgb(bg, scale(head, intensity)))
        out[zone.key] = colors
    return out
