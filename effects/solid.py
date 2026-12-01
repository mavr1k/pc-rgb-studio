"""Clean static lighting with independent colors for RAM and fans."""
from color_utils import hex_to_rgb, lerp_rgb

META = {
    "id": "solid",
    "name": "Solid / Two-Tone",
    "description": "Clean static lighting with independent colors for RAM and fans",
    "params": [
        {"key": "ram_color", "label": "RAM Color", "type": "color", "default": "#00d4ff"},
        {"key": "fans_color", "label": "Fans Color", "type": "color", "default": "#ff2a85"},
        {"key": "gradient_ram", "label": "RAM Gradient", "type": "toggle", "default": False},
    ],
    "i18n": {
        "ua": {
            "name": "Статика / Два тони",
            "description": "Рівне світло — окремі кольори для ОЗП та кулерів",
            "params": {"ram_color": "Колір ОЗП", "fans_color": "Колір кулерів", "gradient_ram": "Градієнт на планках ОЗП"},
        }
    },
}


def render(t, ctx, p):
    c_ram = hex_to_rgb(p["ram_color"])
    c_fans = hex_to_rgb(p["fans_color"])
    grad_ram = bool(p["gradient_ram"])

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        if zone.role == "ram":
            if grad_ram and n > 1:
                out[zone.key] = [lerp_rgb(c_ram, c_fans, i / (n - 1)) for i in range(n)]
            else:
                out[zone.key] = [c_ram] * n
        else:
            out[zone.key] = [c_fans] * n
    return out
