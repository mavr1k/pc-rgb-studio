"""Thermal & load monitor: Monitor=GPU °C, Fans/Cooler=CPU load %, RAM=RAM usage bar."""
import math
from color_utils import clamp, hex_to_rgb, lerp_rgb, scale

META = {
    "id": "thermal",
    "name": "GPU / CPU Thermal",
    "description": "Monitor shows GPU °C, Case/CPU fans show CPU load %, RAM shows memory usage bar",
    "params": [
        {
            "key": "source",
            "label": "Sensor Mapping",
            "type": "select",
            "options": [
                {"value": "split", "label": "Split (Monitor=GPU °C, Fans=CPU %, RAM=RAM %)"},
                {"value": "dual", "label": "Dual (CPU Cooler=CPU %, Fans/Monitor=GPU °C)"},
                {"value": "gpu", "label": "GPU Temp (°C) Everywhere"},
                {"value": "cpu", "label": "CPU Load (%) Everywhere"},
            ],
            "default": "split",
        },
        {"key": "cool_temp", "label": "Cool Temp (°C)", "type": "range", "min": 25, "max": 55, "step": 1, "default": 38},
        {"key": "hot_temp", "label": "Hot Temp (°C)", "type": "range", "min": 60, "max": 95, "step": 1, "default": 78},
        {"key": "cool_color", "label": "Cool Color", "type": "color", "default": "#00e5ff"},
        {"key": "warm_color", "label": "Warm Color", "type": "color", "default": "#ffae00"},
        {"key": "hot_color", "label": "Hot Color", "type": "color", "default": "#ff1e42"},
        {"key": "pulse_on_hot", "label": "Pulse When Hot", "type": "toggle", "default": True},
        {"key": "ram_bar", "label": "Usage / Thermal Bar on RAM", "type": "toggle", "default": True},
        {"key": "ram_fill_color", "label": "RAM Filled Color", "type": "color", "default": "#00e5ff"},
        {"key": "ram_empty_color", "label": "RAM Empty Color", "type": "color", "default": "#0a1020"},
    ],
    "i18n": {
        "ua": {
            "name": "Температура GPU / CPU",
            "description": "Монітор показує GPU °C, кулери — навантаження CPU %, ОЗП — шкалу пам'яті",
            "params": {
                "source": "Прив'язка датчиків",
                "cool_temp": "Холодно (°C)",
                "hot_temp": "Гаряче (°C)",
                "cool_color": "Колір (холодно)",
                "warm_color": "Колір (тепло)",
                "hot_color": "Колір (гаряче)",
                "pulse_on_hot": "Пульсація при нагріві",
                "ram_bar": "Шкала заповнення на ОЗП",
                "ram_fill_color": "Колір ОЗП (заповнено)",
                "ram_empty_color": "Колір ОЗП (порожньо / фон)",
            },
            "options": {
                "split": "Роздільно (Монітор=GPU °C, Кулери=CPU %, ОЗП=RAM %)",
                "dual": "Гібрид (Кулер CPU=CPU %, Корпус/Монітор=GPU °C)",
                "gpu": "Температура GPU (°C) скрізь",
                "cpu": "Навантаження CPU (%) скрізь",
            },
        }
    },
}


def _thermal_color(norm: float, c_cool, c_warm, c_hot):
    u = clamp(norm)
    if u < 0.5:
        return lerp_rgb(c_cool, c_warm, u * 2.0)
    return lerp_rgb(c_warm, c_hot, (u - 0.5) * 2.0)


def render(t, ctx, p):
    source = p.get("source", "split")
    t_cool = float(p.get("cool_temp", 38))
    t_hot = max(t_cool + 5.0, float(p.get("hot_temp", 78)))
    c_cool = hex_to_rgb(p["cool_color"])
    c_warm = hex_to_rgb(p["warm_color"])
    c_hot = hex_to_rgb(p["hot_color"])
    pulse_hot = bool(p.get("pulse_on_hot", True))
    ram_bar = bool(p.get("ram_bar", True))
    ram_fill = hex_to_rgb(p.get("ram_fill_color", "#00e5ff"))
    ram_empty = hex_to_rgb(p.get("ram_empty_color", "#0a1020"))

    gpu_c = ctx.gpu_temp if ctx.gpu_temp is not None else 45.0
    raw_gpu = clamp((gpu_c - t_cool) / (t_hot - t_cool))
    raw_cpu = clamp(ctx.cpu / 100.0)
    raw_ram = clamp(ctx.ram / 100.0)

    smooth_gpu = ctx.state.get("sgpu", raw_gpu)
    smooth_gpu += (raw_gpu - smooth_gpu) * min(1.0, ctx.dt * 2.5)
    ctx.state["sgpu"] = smooth_gpu

    smooth_cpu = ctx.state.get("scpu", raw_cpu)
    smooth_cpu += (raw_cpu - smooth_cpu) * min(1.0, ctx.dt * 3.0)
    ctx.state["scpu"] = smooth_cpu

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        if source == "gpu":
            lvl = smooth_gpu
        elif source == "cpu":
            lvl = smooth_cpu
        elif source == "dual":
            lvl = smooth_cpu if zone.role == "cooler" else smooth_gpu
        else:  # split: Monitor=GPU °C, RAM=RAM %, Fans/Cooler=CPU %
            if zone.role == "monitor":
                lvl = smooth_gpu
            elif zone.role == "ram":
                lvl = raw_ram
            else:
                lvl = smooth_cpu

        col = _thermal_color(lvl, c_cool, c_warm, c_hot)
        amp = 1.0
        if pulse_hot and lvl > 0.65:
            amp = 0.72 + 0.28 * math.sin(t * (2.5 + lvl * 4.0) * math.pi)

        if zone.role == "ram" and ram_bar:
            filled = clamp(lvl) * n
            colors = []
            for i in range(n):
                idx = n - 1 - i
                if idx + 1 <= filled:
                    colors.append(ram_fill)
                elif idx < filled:
                    colors.append(lerp_rgb(ram_empty, ram_fill, filled - idx))
                else:
                    colors.append(ram_empty)
            out[zone.key] = colors
        else:
            out[zone.key] = [scale(col, amp)] * n
    return out
