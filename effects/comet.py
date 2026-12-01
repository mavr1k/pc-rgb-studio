"""Glowing comet / meteor racing through every zone with a smooth tail."""
from color_utils import add_rgb, hex_to_rgb, scale

META = {
    "id": "comet",
    "name": "Комета",
    "description": "Бегущий импульс с плавным затухающим хвостом по всем светодиодам",
    "params": [
        {"key": "head_color", "label": "Цвет кометы", "type": "color", "default": "#00f7ff"},
        {"key": "bg_color", "label": "Фон", "type": "color", "default": "#0d0424"},
        {"key": "speed", "label": "Скорость", "type": "range", "min": 0.1, "max": 3.0, "step": 0.05, "default": 0.7},
        {"key": "tail", "label": "Длина хвоста", "type": "range", "min": 0.08, "max": 0.85, "step": 0.02, "default": 0.35},
        {"key": "count", "label": "Кол-во комет", "type": "range", "min": 1, "max": 4, "step": 1, "default": 2},
        {"key": "bounce", "label": "Отскок (туда-обратно)", "type": "toggle", "default": False},
    ],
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
