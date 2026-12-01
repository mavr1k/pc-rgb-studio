"""Diagnostic tool to count and map LEDs on D_LED (fans / CPU cooler) and RAM."""
from color_utils import hsv

META = {
    "id": "calibrator",
    "name": "LED Calibrator (D_LED)",
    "description": "Helps count exact LEDs on fans and verify wiring order",
    "params": [
        {
            "key": "mode",
            "label": "Test Mode",
            "type": "select",
            "options": [
                {"value": "blocks", "label": "Color Blocks (per N LEDs)"},
                {"value": "single", "label": "Single LED by Index"},
                {"value": "runner", "label": "Running Dot (1 LED)"},
            ],
            "default": "blocks",
        },
        {"key": "block_size", "label": "Block Size (LEDs)", "type": "range", "min": 4, "max": 24, "step": 1, "default": 8},
        {"key": "led_index", "label": "LED Index (Single mode)", "type": "range", "min": 0, "max": 120, "step": 1, "default": 0},
        {"key": "only_fans", "label": "Highlight D_LED / Fans Only", "type": "toggle", "default": True},
    ],
    "i18n": {
        "ua": {
            "name": "Калібрування діодів (D_LED)",
            "description": "Допомагає порахувати діоди на кулерах і перевірити порядок підключення",
            "params": {
                "mode": "Режим тесту", "block_size": "Розмір блоку (діодів)",
                "led_index": "Номер діода (режим 'Один')", "only_fans": "Підсвічувати лише D_LED / кулери",
            },
            "options": {
                "blocks": "Кольорові блоки (по N діодів)",
                "single": "Один світлодіод за номером",
                "runner": "Точка, що біжить (1 діод)",
            },
        }
    },
}

BLOCK_PALETTE = [
    (255, 30, 30),    # Red
    (30, 255, 60),    # Green
    (30, 120, 255),   # Blue
    (255, 220, 0),    # Yellow
    (255, 0, 220),    # Magenta
    (0, 255, 240),    # Cyan
    (255, 110, 0),    # Orange
    (255, 255, 255),  # White
]


def render(t, ctx, p):
    mode = p["mode"]
    block_size = max(1, int(p["block_size"]))
    led_index = int(p["led_index"])
    only_fans = bool(p["only_fans"])

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)
        if only_fans and zone.role == "ram":
            out[zone.key] = [(0, 0, 0)] * n
            continue

        if mode == "single":
            colors = [(255, 255, 255) if i == led_index else (6, 6, 12) for i in range(n)]
        elif mode == "runner":
            active = int(t * 6.0) % n
            colors = [hsv(active / max(1, n), 1.0, 1.0) if i == active else (5, 5, 10) for i in range(n)]
        else:
            colors = [BLOCK_PALETTE[(i // block_size) % len(BLOCK_PALETTE)] for i in range(n)]
        out[zone.key] = colors
    return out
