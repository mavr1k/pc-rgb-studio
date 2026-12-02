"""Audio-reactive light show driven by Windows output device peak volume."""
import math
from color_utils import add_rgb, clamp, hex_to_rgb, lerp_rgb, sample_gradient, scale

META = {
    "id": "audio_beat",
    "name": "Audio Visualizer",
    "description": "Reacts to real-time Windows playback volume (music, games, video)",
    "params": [
        {
            "key": "mode",
            "label": "Fans Mode",
            "type": "select",
            "options": [
                {"value": "vinyl_spin", "label": "Rhythm Spin (Full Ring)"},
                {"value": "bass_bloom", "label": "Color Flow + Beat Pulse"},
                {"value": "dual_arc", "label": "Circular Dual Arc"},
                {"value": "ring_eq", "label": "Circular Ring + Peak Hold"},
                {"value": "center_pulse", "label": "Center Wave"},
                {"value": "beat_flash", "label": "Beat Flash + Ambient"},
            ],
            "default": "vinyl_spin",
        },
        {"key": "color_low", "label": "Low Color", "type": "color", "default": "#0051ff"},
        {"key": "color_mid", "label": "Mid Color", "type": "color", "default": "#b300ff"},
        {"key": "color_peak", "label": "Peak / Beat Color", "type": "color", "default": "#ff006a"},
        {"key": "bg_level", "label": "Ambient Level", "type": "range", "min": 0.0, "max": 0.4, "step": 0.02, "default": 0.08},
        {"key": "gain", "label": "Sensitivity", "type": "range", "min": 0.3, "max": 2.5, "step": 0.05, "default": 1.0},
        {"key": "decay", "label": "Decay Smoothness", "type": "range", "min": 1.0, "max": 10.0, "step": 0.5, "default": 2.8},
        {"key": "ram_eq", "label": "RAM Equalizer (Peak Hold)", "type": "toggle", "default": True},
        {"key": "ram_flip", "label": "Flip RAM Direction", "type": "toggle", "default": True},
        {
            "key": "monitor_mode",
            "label": "Monitor Mode (MSI)",
            "type": "select",
            "options": [
                {"value": "center_eq", "label": "Symmetric Center EQ"},
                {"value": "vu_eq", "label": "Linear VU Bar"},
                {"value": "follow_fans", "label": "Follow Fans"},
            ],
            "default": "center_eq",
        },
    ],
    "i18n": {
        "ua": {
            "name": "Світломузика (Звук ПК)",
            "description": "Реагує на реальну гучність виводу Windows (музика, ігри, відео)",
            "params": {
                "mode": "Режим (кулери)", "color_low": "Колір (тихо)", "color_mid": "Колір (середньо)",
                "color_peak": "Колір (пік / біт)", "bg_level": "Фонова підсвітка", "gain": "Чутливість",
                "decay": "Плавність спаду", "ram_eq": "Еквалайзер на ОЗП (Peak Hold)",
                "ram_flip": "Перевернути шкалу ОЗП", "monitor_mode": "Режим монітора (MSI)",
            },
            "options": {
                "vinyl_spin": "Обертання в ритм (живе кільце)",
                "bass_bloom": "Перелив + пульс на бітах",
                "dual_arc": "Круговий (дві дуги по колу)",
                "ring_eq": "Круговий (по колу + Peak Hold)",
                "center_pulse": "Хвиля з центру",
                "beat_flash": "Біт-спалах + фон",
                "center_eq": "Симетричний еквалайзер (з центру)",
                "vu_eq": "Шкала еквалайзера (від краю)",
                "follow_fans": "Як кулери",
            },
        }
    },
}


def _render_vu_bar(n, level, peak_pos, palette, bg_col, flip=False):
    filled = clamp(level) * n
    colors = []
    for i in range(n):
        idx = (n - 1 - i) if flip else i
        pos_col = sample_gradient(palette, idx / max(1, n - 1), wrap=False)
        if idx + 1 <= filled:
            colors.append(pos_col)
        elif idx < filled:
            colors.append(lerp_rgb(bg_col, pos_col, filled - idx))
        else:
            colors.append(bg_col)

    if peak_pos is not None and peak_pos > 0.05:
        pk_idx = min(n - 1, max(0, int(round(peak_pos * (n - 1)))))
        draw_idx = (n - 1 - pk_idx) if flip else pk_idx
        colors[draw_idx] = palette[-1]
    return colors


def _render_center_eq(n, level, peak_pos, palette, bg_col):
    mid = (n - 1) / 2.0
    max_dist = max(1.0, mid)
    reach = clamp(level)
    colors = []
    for i in range(n):
        dist = abs(i - mid) / max_dist
        pos_col = sample_gradient(palette, dist, wrap=False)
        if dist <= reach:
            edge = clamp((reach - dist) * max(3.0, n * 0.25))
            colors.append(lerp_rgb(bg_col, pos_col, edge))
        else:
            colors.append(bg_col)
    if peak_pos is not None and peak_pos > 0.05:
        pk_off = peak_pos * max_dist
        for side in (-1.0, 1.0):
            idx = int(round(mid + side * pk_off))
            if 0 <= idx < n:
                colors[idx] = palette[-1]
    return colors


def render(t, ctx, p):
    mode = p["mode"]
    c_low = hex_to_rgb(p["color_low"])
    c_mid = hex_to_rgb(p["color_mid"])
    c_peak = hex_to_rgb(p["color_peak"])
    palette = [c_low, c_mid, c_peak]

    gain = float(p["gain"])
    decay = float(p["decay"])
    bg_lvl = float(p["bg_level"])
    ram_eq = bool(p.get("ram_eq", True))
    ram_flip = bool(p.get("ram_flip", False))
    monitor_mode = p.get("monitor_mode", "center_eq")
    dt = max(0.001, min(0.1, ctx.dt))

    # Adaptive dynamic-range normalization (AGC) so compressed music doesn't pin at 100%
    raw_in = clamp(ctx.audio)
    if raw_in < 0.015:
        raw_lvl = 0.0
        ctx.state["agc_floor"] = max(0.0, ctx.state.get("agc_floor", 0.0) - dt * 0.5)
        ctx.state["agc_ceil"] = max(0.25, ctx.state.get("agc_ceil", 0.5) - dt * 0.3)
    else:
        floor = ctx.state.get("agc_floor", 0.05)
        ceil = ctx.state.get("agc_ceil", 0.45)
        if raw_in > ceil:
            ceil += (raw_in - ceil) * min(1.0, dt * 8.0)
        else:
            ceil = max(0.22, ceil - dt * 0.18)

        if raw_in < floor:
            floor += (raw_in - floor) * min(1.0, dt * 3.0)
        else:
            # Slowly raise floor toward the sustained body of the track to expose beat transients
            floor = min(ceil - 0.16, floor + (raw_in - floor) * min(1.0, dt * 0.45))

        ctx.state["agc_floor"] = floor
        ctx.state["agc_ceil"] = ceil
        norm = clamp((raw_in - floor) / max(0.16, ceil - floor))
        # Non-linear punch curve: normal body sits ~35-65%, beats punch to 90-100%
        raw_lvl = clamp((norm ** 1.65) * gain)

    # Smooth attack & gentle decay envelope for fans (30-60 FPS without harsh strobe)
    env = ctx.state.get("env", 0.0)
    if raw_lvl > env:
        env += (raw_lvl - env) * min(1.0, dt * 12.0)
    else:
        env = max(0.0, env - dt * decay * 0.65 * max(0.15, env))
    ctx.state["env"] = env

    # Moving average & soft beat transient detector
    avg = ctx.state.get("avg", 0.0)
    avg += (raw_lvl - avg) * min(1.0, dt * 2.5)
    ctx.state["avg"] = avg

    beat = ctx.state.get("beat", 0.0)
    if raw_lvl > avg * 1.32 + 0.07:
        target_beat = min(1.0, (raw_lvl - avg) * 1.8 + 0.25)
        beat += (target_beat - beat) * min(1.0, dt * 14.0)
    else:
        beat = max(0.0, beat - dt * decay * 0.85)
    ctx.state["beat"] = beat

    # Snappy RAM equalizer envelope (matches ~5.5 FPS SMBus pace)
    ram_env = ctx.state.get("ram_env", 0.0)
    if raw_lvl > ram_env:
        ram_env += (raw_lvl - ram_env) * min(1.0, dt * 22.0)
    else:
        ram_env = max(0.0, ram_env - dt * max(1.2, decay * 0.85) * max(0.2, ram_env))
    ctx.state["ram_env"] = ram_env

    ram_peak = ctx.state.get("ram_peak", 0.0)
    ram_peak_hold = ctx.state.get("ram_peak_hold", 0.0)
    if ram_env >= ram_peak:
        ram_peak = ram_env
        ram_peak_hold = 0.35
    else:
        if ram_peak_hold > 0.0:
            ram_peak_hold -= dt
        else:
            ram_peak = max(ram_env, ram_peak - dt * 0.9)
    ctx.state["ram_peak"] = ram_peak
    ctx.state["ram_peak_hold"] = ram_peak_hold

    # Smooth peak hold for fans (30-60 FPS)
    fan_peak = ctx.state.get("fan_peak", 0.0)
    fan_peak_hold = ctx.state.get("fan_peak_hold", 0.0)
    if env >= fan_peak:
        fan_peak = env
        fan_peak_hold = 0.25
    else:
        if fan_peak_hold > 0.0:
            fan_peak_hold -= dt
        else:
            fan_peak = max(env, fan_peak - dt * 0.8)
    ctx.state["fan_peak"] = fan_peak
    ctx.state["fan_peak_hold"] = fan_peak_hold

    # Continuous spin phase accelerated by audio energy
    spin_phase = ctx.state.get("spin_phase", 0.0)
    spin_phase = (spin_phase + dt * (0.22 + env * 1.45 + beat * 0.85)) % 1000.0
    ctx.state["spin_phase"] = spin_phase

    bg_col = scale(c_low, max(0.05, bg_lvl))
    active_col = sample_gradient(palette, env, wrap=False)

    out = {}
    for zone in ctx.zones:
        n = max(1, zone.count)

        if zone.role == "ram" and ram_eq:
            out[zone.key] = _render_vu_bar(n, ram_env, ram_peak, palette, bg_col, flip=ram_flip)
            continue

        if zone.role == "strip":
            # Smooth ambient response for single-color BLE LED strip (avoids strobe & OFF/ON flicker)
            strip_lvl = ctx.state.get("strip_lvl", env)
            strip_lvl += (env - strip_lvl) * min(1.0, dt * 5.0)
            ctx.state["strip_lvl"] = strip_lvl
            strip_col = sample_gradient(palette, clamp(strip_lvl * 0.9), wrap=False)
            strip_amp = clamp(max(0.18, bg_lvl + 0.82 * strip_lvl), 0.18, 1.0)
            out[zone.key] = [scale(strip_col, strip_amp)] * n
            continue

        if zone.role == "monitor" and monitor_mode != "follow_fans":
            if monitor_mode == "center_eq":
                out[zone.key] = _render_center_eq(n, env, fan_peak, palette, bg_col)
            else:
                out[zone.key] = _render_vu_bar(n, env, fan_peak, palette, bg_col, flip=False)
            continue

        if mode == "vinyl_spin":
            # Full-ring smooth rotating gradient whose speed & glow react to music
            amp = clamp(0.32 + env * 0.55 + beat * 0.35, 0.25, 1.0)
            colors = []
            for i in range(n):
                u = (i / n) + spin_phase
                # Highlight crest riding around the fan
                crest = 0.5 + 0.5 * math.sin(u * math.pi * 2.0)
                col = sample_gradient(palette, u + env * 0.35, wrap=True)
                col = lerp_rgb(col, c_peak, beat * crest * 0.65)
                colors.append(scale(col, amp * (0.55 + 0.45 * crest)))
            out[zone.key] = colors

        elif mode == "bass_bloom":
            # Smooth all-LED gradient that blooms with color shift on bass/beats
            amp = clamp(0.30 + env * 0.55 + beat * 0.40, 0.25, 1.0)
            colors = []
            for i in range(n):
                u = (i / n) * 0.8 + t * 0.15 + env * 0.4
                col = sample_gradient(palette, u, wrap=True)
                col = lerp_rgb(col, c_peak, beat * 0.6)
                colors.append(scale(col, amp))
            out[zone.key] = colors

        elif mode == "dual_arc":
            # Circular two-sided arc equalizer: wraps seamlessly around a round fan (0 is bottom, n/2 is top)
            reach = clamp(env)
            colors = []
            for i in range(n):
                # Circular distance from index 0: 0.0 at start, 1.0 at opposite side of the ring
                d = min(i, n - i) / max(1.0, n / 2.0)
                pos_col = sample_gradient(palette, d, wrap=False)
                if d <= reach:
                    edge = clamp((reach - d) * max(2.5, n * 0.45))
                    colors.append(lerp_rgb(bg_col, pos_col, edge))
                else:
                    colors.append(bg_col)
            if fan_peak > 0.06:
                pk_step = int(round(fan_peak * (n / 2.0)))
                for pk_i in {pk_step % n, (n - pk_step) % n}:
                    colors[pk_i] = palette[-1]
            out[zone.key] = colors

        elif mode in ("ring_eq", "vu_meter"):
            out[zone.key] = _render_vu_bar(n, env, fan_peak, palette, bg_col, flip=False)

        elif mode == "center_pulse":
            mid_idx = (n - 1) / 2.0
            max_dist = max(1.0, mid_idx)
            colors = []
            for i in range(n):
                dist = abs(i - mid_idx) / max_dist
                reach = clamp(env * 1.15)
                if dist <= reach:
                    edge = clamp((reach - dist) * 3.0)
                    col = lerp_rgb(active_col, c_peak, beat * 0.7)
                    colors.append(lerp_rgb(bg_col, col, edge))
                else:
                    colors.append(bg_col)
            out[zone.key] = colors

        else:  # beat_flash
            flash_col = lerp_rgb(active_col, c_peak, beat)
            amp = max(bg_lvl, clamp(env * 0.65 + beat * 0.85))
            colors = []
            for i in range(n):
                ripple = 0.85 + 0.15 * math.sin(t * 6.0 + (i / n) * math.pi * 2.0)
                colors.append(add_rgb(bg_col, scale(flash_col, amp * ripple)))
            out[zone.key] = colors

    return out
