"""Live CPU & RAM load reactive visualization."""
import math
from color_utils import clamp, hex_to_rgb, lerp_rgb, scale

META = {
    "id": "system_pulse",
    "name": "System Pulse (CPU/RAM)",
    "description": "Reacts to live CPU and RAM usage in real time",
    "params": [
        {"key": "idle_color", "label": "Idle Color", "type": "color", "default": "#00e6a8"},
        {"key": "mid_color", "label": "Medium Load", "type": "color", "default": "#ffae00"},
        {"key": "hot_color", "label": "High Load", "type": "color", "default": "#ff1e42"},
        {"key": "ram_meter", "label": "RAM Usage Bar on DIMMs", "type": "toggle", "default": True},
        {"key": "pulse", "label": "CPU Load Pulse", "type": "toggle", "default": True},
    ],
    "i18n": {
        "ua": {
            "name": "Пульс системи (CPU/RAM)",
            "description": "Реагує на реальне навантаження процесора та пам'яті",
            "params": {
                "idle_color": "Колір у простої", "mid_color": "Середнє навантаження", "hot_color": "Високе навантаження",
                "ram_meter": "Шкала ОЗП на планках", "pulse": "Пульсація від CPU",
            },
        }
    },
}


def _load_color(load_01, c_idle, c_mid, c_hot):
    u = clamp(load_01)
    if u < 0.5:
        return lerp_rgb(c_idle, c_mid, u * 2.0)
    return lerp_rgb(c_mid, c_hot, (u - 0.5) * 2.0)


def render(t, ctx, p):
    c_idle = hex_to_rgb(p["idle_color"])
    c_mid = hex_to_rgb(p["mid_color"])
    c_hot = hex_to_rgb(p["hot_color"])
    ram_meter = bool(p["ram_meter"])
    pulse = bool(p["pulse"])

    # Smooth CPU load so spikes don't flicker harshly
    smooth_cpu = ctx.state.get("smooth_cpu", ctx.cpu)
    smooth_cpu += (ctx.cpu - smooth_cpu) * min(1.0, ctx.dt * 4.0)
    ctx.state["smooth_cpu"] = smooth_cpu

    cpu_01 = clamp(smooth_cpu / 100.0)
    ram_01 = clamp(ctx.ram / 100.0)

    cpu_col = _load_color(cpu_01, c_idle, c_mid, c_hot)
    ram_col = _load_color(ram_01, c_idle, c_mid, c_hot)

    # Pulse rate increases with CPU load
    phase = ctx.state.get("phase", 0.0)
    phase += ctx.dt * (0.4 + cpu_01 * 2.4)
    ctx.state["phase"] = phase
    beat = 0.72 + 0.28 * math.sin(phase * math.pi * 2.0) if pulse else 1.0

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        if zone.role == "ram" and ram_meter:
            filled = ram_01 * n
            colors = []
            for i in range(n):
                if i + 1 <= filled:
                    colors.append(scale(ram_col, 0.85 + 0.15 * beat))
                elif i < filled:
                    frac = filled - i
                    colors.append(scale(ram_col, max(0.08, frac)))
                else:
                    colors.append(scale(c_idle, 0.08))
            out[zone.key] = colors
        else:
            colors = []
            for i in range(n):
                wave = 0.8 + 0.2 * math.sin(phase * math.pi * 2.0 - (i / n) * math.pi * 2.0) if pulse else 1.0
                colors.append(scale(cpu_col, beat * wave))
            out[zone.key] = colors
    return out
