"""Ambient glow with gentle randomly twinkling starlight sparks."""
import math
import random
from color_utils import add_rgb, hex_to_rgb, scale

META = {
    "id": "sparkle",
    "name": "Stardust",
    "description": "Calm ambient glow with gently twinkling sparks",
    "params": [
        {"key": "base_color", "label": "Base Color", "type": "color", "default": "#101838"},
        {"key": "spark_color", "label": "Spark Color", "type": "color", "default": "#b8f3ff"},
        {"key": "density", "label": "Spark Density", "type": "range", "min": 0.1, "max": 3.0, "step": 0.1, "default": 1.0},
        {"key": "decay", "label": "Fade Smoothness", "type": "range", "min": 0.5, "max": 5.0, "step": 0.1, "default": 2.0},
    ],
    "i18n": {
        "ua": {
            "name": "Зоряний пил",
            "description": "Спокійний фон із м'яко спалахуючими іскрами",
            "params": {"base_color": "Фоновий колір", "spark_color": "Колір іскор", "density": "Частота іскор", "decay": "Плавність згасання"},
        }
    },
}


def render(t, ctx, p):
    base = hex_to_rgb(p["base_color"])
    spark = hex_to_rgb(p["spark_color"])
    density = float(p["density"])
    decay = float(p["decay"])
    dt = max(0.005, min(0.1, ctx.dt))

    sparks = ctx.state.setdefault("sparks", {})

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        if zone.role == "strip":
            glow = 0.2 + 0.4 * (0.5 + 0.5 * math.sin(t * 0.9))
            out[zone.key] = [add_rgb(base, scale(spark, glow))] * n
            continue
        arr = sparks.get(zone.key)
        if arr is None or len(arr) != n:
            arr = [0.0] * n
            sparks[zone.key] = arr

        spawn_prob = min(0.5, density * dt * 1.4)
        for i in range(n):
            if arr[i] > 0.0:
                arr[i] = max(0.0, arr[i] - dt * decay)
            if arr[i] < 0.15 and random.random() < spawn_prob:
                arr[i] = random.uniform(0.65, 1.0)

        out[zone.key] = [add_rgb(base, scale(spark, arr[i] ** 1.6)) for i in range(n)]
    return out
