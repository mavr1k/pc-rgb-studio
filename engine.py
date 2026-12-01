"""Core RGB animation engine: OpenRGB (RAM/peripherals) + Direct Gigabyte IT5702 HID (D_LED1 & D_LED2)."""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import psutil

from audio_meter import AudioPeakMeter
from color_utils import RGB, apply_brightness
from gigabyte_it5702 import GigabyteIT5702
from openrgb_client import DeviceInfo, OpenRGBClient

BASE_DIR = Path(__file__).resolve().parent
EFFECTS_DIR = BASE_DIR / "effects"
CONFIG_PATH = BASE_DIR / "config.json"
PRESETS_PATH = BASE_DIR / "presets.json"

GB_DIRECT_DEV_IDX = 1000
GB_DIRECT_NAME = "B650M GAMING X AX (Direct HID)"
TARGET_ENGINE_FPS = 60       # 60 FPS for Gigabyte D_LED1/D_LED2 (USB HID)
MONITOR_MIN_INTERVAL = 0.033 # 30 FPS for MSI Monitor (USB HID)
SMBUS_MIN_INTERVAL = 0.18    # ~5.5 FPS sparse / ~2.6 FPS full-frame for Kingston Fury DDR5 (SMBus)


@dataclass
class ActiveZone:
    key: str          # "{dev_idx}:{zone_idx}"
    dev_idx: int
    zone_idx: int
    device_name: str
    device_type: str
    name: str
    role: str         # "ram" | "fans" | "cooler" | "board" | "other"
    count: int
    led_offset: int


@dataclass
class RenderContext:
    zones: List[ActiveZone]
    total_leds: int
    cpu: float
    ram: float
    dt: float
    audio: float = 0.0
    state: Dict[str, Any] = field(default_factory=dict)


@dataclass
class LoadedEffect:
    id: str
    name: str
    description: str
    params: List[Dict[str, Any]]
    render_fn: Callable[..., Dict[str, List[RGB]]]
    path: Path
    mtime: float
    error: Optional[str] = None


DEFAULT_PRESETS = [
    {
        "id": "cyberpunk",
        "name": "Киберпанк",
        "effect": "cyber_wave",
        "brightness": 0.85,
        "params": {
            "color1": "#00f0ff",
            "color2": "#9d00ff",
            "color3": "#ff006e",
            "speed": 0.45,
            "density": 1.0,
            "ram_offset": 0.25,
            "reverse": False,
        },
    },
    {
        "id": "aurora",
        "name": "Северное сияние",
        "effect": "plasma",
        "brightness": 0.8,
        "params": {
            "color1": "#00ff9d",
            "color2": "#0088ff",
            "color3": "#8b1dff",
            "color4": "#0a1633",
            "speed": 0.55,
            "scale": 1.6,
        },
    },
    {
        "id": "warm_amber",
        "name": "Тёплый уют",
        "effect": "breathing",
        "brightness": 0.65,
        "params": {
            "color1": "#ff7b00",
            "color2": "#ff2e00",
            "speed": 0.25,
            "min_level": 0.25,
            "phase_split": True,
        },
    },
    {
        "id": "ice_comet",
        "name": "Ледяная комета",
        "effect": "comet",
        "brightness": 0.85,
        "params": {
            "head_color": "#66f7ff",
            "bg_color": "#061129",
            "speed": 0.65,
            "tail": 0.4,
            "count": 2,
            "bounce": False,
        },
    },
    {
        "id": "telemetry",
        "name": "Нагрузка CPU/RAM",
        "effect": "system_pulse",
        "brightness": 0.8,
        "params": {
            "idle_color": "#00e6a8",
            "mid_color": "#ffae00",
            "hot_color": "#ff1e42",
            "ram_meter": True,
            "pulse": True,
        },
    },
    {
        "id": "night_stars",
        "name": "Ночной космос",
        "effect": "sparkle",
        "brightness": 0.45,
        "params": {
            "base_color": "#090f24",
            "spark_color": "#a8e6ff",
            "density": 0.9,
            "decay": 1.8,
        },
    },
]


def _classify_role(dev: DeviceInfo, zone_name: str) -> str:
    if dev.device_type == 1 or "dram" in dev.name.lower() or "fury" in zone_name.lower():
        return "ram"
    if dev.device_type == 20 or "monitor" in dev.name.lower():
        return "monitor"
    zn = zone_name.lower()
    if "d_led2" in zn:
        return "cooler"
    if "d_led" in zn or "argb" in zn or "fan" in zn or "led_c" in zn:
        return "fans"
    if dev.device_type == 0:
        return "board"
    return "other"


class RGBEngine:
    def __init__(self, host: str = "127.0.0.1", port: int = 6742):
        self.client = OpenRGBClient(host=host, port=port, name="PC-RGB Studio")
        self.gb = GigabyteIT5702()
        self.audio = AudioPeakMeter()
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._render_thread: Optional[threading.Thread] = None
        self._telemetry_thread: Optional[threading.Thread] = None

        self.effects: Dict[str, LoadedEffect] = {}
        self.effect_states: Dict[str, Dict[str, Any]] = {}
        self.effect_error: Optional[str] = None
        self.connection_error: Optional[str] = None

        # Runtime state persisted in config.json
        self.power: bool = True
        self.brightness: float = 0.85
        self.fps: int = TARGET_ENGINE_FPS
        self.active_effect: str = "cyber_wave"
        self.effect_params: Dict[str, Dict[str, Any]] = {}
        self.enabled_devices: Dict[str, bool] = {}   # keyed by device name
        self.device_modes: Dict[str, str] = {}       # keyed by device name ("Direct" or hardware mode name)
        self.device_colors: Dict[str, str] = {}      # keyed by device name (hex color for hardware modes)
        self.ram_balance: Dict[str, List[float]] = {} # keyed by zone name ("Fury Slot 1" -> [r, g, b])
        self.zone_sizes: Dict[str, int] = {}         # keyed by "{dev_name}::{zone_name}"

        # Live frame & telemetry cache
        self.cpu_percent: float = 0.0
        self.ram_percent: float = 0.0
        self.actual_fps: float = 0.0
        self.latest_preview: Dict[str, Any] = {"zones": [], "cpu": 0.0, "ram": 0.0}
        self._last_sent_frames: Dict[int, List[RGB]] = {}
        self._last_smbus_push: Dict[int, float] = {}
        self._last_gb_frames: Dict[int, List[RGB]] = {}
        self._last_reload_check: float = 0.0
        self.presets: List[Dict[str, Any]] = []

        self._load_config()
        self._load_presets()
        self.reload_effects()

    # ---------- Persistence ----------

    def _load_config(self) -> None:
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            self.power = bool(data.get("power", True))
            self.brightness = float(data.get("brightness", 0.85))
            self.fps = TARGET_ENGINE_FPS
            self.active_effect = str(data.get("active_effect", "cyber_wave"))
            self.effect_params = dict(data.get("effect_params", {}))
            self.enabled_devices = dict(data.get("enabled_devices", {}))
            self.device_modes = dict(data.get("device_modes", {}))
            self.device_colors = dict(data.get("device_colors", {}))
            self.ram_balance = dict(data.get("ram_balance", {}))
            self.zone_sizes = dict(data.get("zone_sizes", {}))
        except Exception:
            pass

    def save_config(self) -> None:
        with self._lock:
            payload = {
                "power": self.power,
                "brightness": round(self.brightness, 3),
                "fps": self.fps,
                "active_effect": self.active_effect,
                "effect_params": self.effect_params,
                "enabled_devices": self.enabled_devices,
                "device_modes": self.device_modes,
                "device_colors": self.device_colors,
                "ram_balance": self.ram_balance,
                "zone_sizes": self.zone_sizes,
            }
            CONFIG_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def _load_presets(self) -> None:
        if PRESETS_PATH.exists():
            try:
                self.presets = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
                return
            except Exception:
                pass
        self.presets = list(DEFAULT_PRESETS)
        self.save_presets()

    def save_presets(self) -> None:
        PRESETS_PATH.write_text(json.dumps(self.presets, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---------- Gigabyte Direct HID Helpers ----------

    def _gb_dled_sizes(self) -> tuple[int, int]:
        s1 = int(self.zone_sizes.get(f"{GB_DIRECT_NAME}::D_LED1", 32))
        s2 = int(self.zone_sizes.get(f"{GB_DIRECT_NAME}::D_LED2", 24))
        return max(1, min(256, s1)), max(1, min(256, s2))

    def _is_shadowed_by_gb_direct(self, dev: DeviceInfo) -> bool:
        return self.gb.connected and dev.device_type == 0 and "048D" in dev.location.upper() and "5702" in dev.location.upper()

    # ---------- Effect Loading & Hot Reload ----------

    def reload_effects(self, force: bool = True) -> bool:
        EFFECTS_DIR.mkdir(parents=True, exist_ok=True)
        changed = False
        found_paths = sorted(EFFECTS_DIR.glob("*.py"))
        found_ids = set()

        with self._lock:
            for path in found_paths:
                if path.name.startswith("_"):
                    continue
                mtime = path.stat().st_mtime
                existing = next((e for e in self.effects.values() if e.path == path), None)
                if not force and existing is not None and existing.mtime == mtime:
                    found_ids.add(existing.id)
                    continue

                changed = True
                mod_name = f"pcrgb_effect_{path.stem}"
                try:
                    spec = importlib.util.spec_from_file_location(mod_name, path)
                    if spec is None or spec.loader is None:
                        continue
                    module = importlib.util.module_from_spec(spec)
                    sys.modules[mod_name] = module
                    spec.loader.exec_module(module)

                    meta = getattr(module, "META", {})
                    eff_id = str(meta.get("id", path.stem))
                    render_fn = getattr(module, "render", None)
                    if not callable(render_fn):
                        raise ValueError(f"{path.name} must define a render(t, ctx, params) function")

                    params_schema = list(meta.get("params", []))
                    eff = LoadedEffect(
                        id=eff_id,
                        name=str(meta.get("name", eff_id)),
                        description=str(meta.get("description", "")),
                        params=params_schema,
                        render_fn=render_fn,
                        path=path,
                        mtime=mtime,
                    )
                    self.effects[eff_id] = eff
                    found_ids.add(eff_id)

                    cur_p = self.effect_params.setdefault(eff_id, {})
                    for spec_p in params_schema:
                        k = spec_p["key"]
                        if k not in cur_p:
                            cur_p[k] = spec_p.get("default")
                except Exception as exc:
                    err_id = path.stem
                    found_ids.add(err_id)
                    self.effects[err_id] = LoadedEffect(
                        id=err_id,
                        name=f"{err_id} (Ошибка)",
                        description=str(exc),
                        params=[],
                        render_fn=lambda t, ctx, p: {},
                        path=path,
                        mtime=mtime,
                        error=traceback.format_exc(),
                    )

            for eff_id in list(self.effects.keys()):
                if eff_id not in found_ids:
                    del self.effects[eff_id]
                    changed = True

            if self.active_effect not in self.effects and self.effects:
                self.active_effect = next(iter(self.effects.keys()))

        return changed

    # ---------- Connection & Device Management ----------

    def _connect_and_prepare(self) -> bool:
        # 1. Connect native Gigabyte IT5702 HID (gives us BOTH D_LED1 and D_LED2!)
        if not self.gb.connected:
            try:
                if self.gb.connect():
                    s1, s2 = self._gb_dled_sizes()
                    self.gb.configure_strips(s1, s2)
                    self._last_gb_frames.clear()
                    if GB_DIRECT_NAME not in self.enabled_devices:
                        self.enabled_devices[GB_DIRECT_NAME] = True
                        self.save_config()
            except Exception:
                pass

        # 2. Connect OpenRGB SDK (for Kingston Fury DDR5 RAM + any other devices)
        try:
            self.client.connect(timeout=3.0)
            self.connection_error = None
            self._last_sent_frames.clear()
            self._last_smbus_push.clear()
            self._apply_device_defaults_and_resizes()
            return True
        except Exception as exc:
            self.connection_error = str(exc)
            return False

    def _apply_device_defaults_and_resizes(self) -> None:
        resized_any = False
        config_dirty = False
        for dev in self.client.devices:
            if self._is_shadowed_by_gb_direct(dev):
                continue

            if dev.name not in self.enabled_devices:
                self.enabled_devices[dev.name] = dev.device_type in (0, 1, 3, 4, 15)
                config_dirty = True

            for z in dev.zones:
                if not z.resizable:
                    continue
                zkey = f"{dev.name}::{z.name}"
                desired = self.zone_sizes.get(zkey)
                if desired is None:
                    desired = 40 if (z.leds_count == 0 and dev.device_type == 0) else z.leds_count
                    self.zone_sizes[zkey] = desired
                    config_dirty = True

                if desired != z.leds_count and z.leds_min <= desired <= z.leds_max:
                    self.client.resize_zone(dev.index, z.index, desired)
                    resized_any = True

        if resized_any:
            time.sleep(0.25)
            self.client.refresh_devices()

        for dev in self.client.devices:
            if self._is_shadowed_by_gb_direct(dev):
                continue
            if self.enabled_devices.get(dev.name, False):
                mode_name = self.device_modes.get(dev.name, "Direct")
                if mode_name != "Direct" and self.power:
                    self._apply_hw_mode(dev, mode_name)
                else:
                    self.client.ensure_direct_mode(dev.index, force=True)

        if config_dirty:
            self.save_config()

    def resize_zone(self, dev_idx: int, zone_idx: int, new_size: int) -> None:
        with self._lock:
            if dev_idx == GB_DIRECT_DEV_IDX:
                clamped = max(1, min(256, int(new_size)))
                zname = "D_LED1" if zone_idx == 0 else "D_LED2"
                self.zone_sizes[f"{GB_DIRECT_NAME}::{zname}"] = clamped
                s1, s2 = self._gb_dled_sizes()
                # Clear trailing LEDs cleanly if shrinking
                if self.gb.connected:
                    self.gb.configure_strips(s1, s2)
                    self.gb.set_strip(zone_idx, [(0, 0, 0)] * max(clamped, 64))
                self._last_gb_frames.pop(zone_idx, None)
                self.save_config()
                return

            if not self.client.connected:
                raise ConnectionError("OpenRGB не подключён")
            if dev_idx < 0 or dev_idx >= len(self.client.devices):
                raise ValueError("Неверный индекс устройства")
            dev = self.client.devices[dev_idx]
            if zone_idx < 0 or zone_idx >= len(dev.zones):
                raise ValueError("Неверный индекс зоны")
            z = dev.zones[zone_idx]
            clamped = max(z.leds_min, min(z.leds_max, int(new_size)))
            self.client.resize_zone(dev_idx, zone_idx, clamped)
            self.zone_sizes[f"{dev.name}::{z.name}"] = clamped
            time.sleep(0.2)
            self.client.refresh_devices()
            self.client.ensure_direct_mode(dev_idx, force=True)
            self._last_sent_frames.pop(dev_idx, None)
            self.save_config()

    def set_device_enabled(self, dev_name: str, enabled: bool) -> None:
        with self._lock:
            self.enabled_devices[dev_name] = bool(enabled)
            if dev_name == GB_DIRECT_NAME and self.gb.connected:
                s1, s2 = self._gb_dled_sizes()
                if enabled:
                    self.gb.configure_strips(s1, s2)
                else:
                    self.gb.set_strip(0, [(0, 0, 0)] * s1)
                    self.gb.set_strip(1, [(0, 0, 0)] * s2)
                self._last_gb_frames.clear()
                self.save_config()
                return

            for dev in self.client.devices:
                if dev.name == dev_name:
                    if enabled:
                        self.client.ensure_direct_mode(dev.index, force=True)
                        self._last_sent_frames.pop(dev.index, None)
                    elif dev.led_count > 0:
                        try:
                            self.client.update_leds(dev.index, [(0, 0, 0)] * dev.led_count)
                        except Exception:
                            pass
                        self._last_sent_frames.pop(dev.index, None)
            self.save_config()

    def _apply_hw_mode(self, dev: DeviceInfo, mode_name: str, double_send: bool = False) -> None:
        from dataclasses import replace
        from color_utils import hex_to_rgb
        target = next((m for m in dev.modes if m.name == mode_name), None)
        if target is None:
            self.client.ensure_direct_mode(dev.index, force=True)
            return
        m = replace(target)
        if m.brightness_max > m.brightness_min:
            m.brightness = int(round(m.brightness_min + self.brightness * (m.brightness_max - m.brightness_min)))

        hex_col = self.device_colors.get(dev.name, "#00e5ff")
        rgb = hex_to_rgb(hex_col)
        if m.colors_max > 0:
            cnt = max(m.colors_min, min(len(m.colors) if m.colors else m.colors_min, m.colors_max))
            if m.colors_max == 11 and cnt >= 2:
                # Last color slot in Kingston Fury 11-color modes is background
                m.colors = [rgb] * (cnt - 1) + [(0, 0, 0)]
            else:
                m.colors = [rgb] * max(1, cnt)

        if dev.is_smbus and double_send:
            # Bounce through Direct so OpenRGB forces SendPreamble() and clears FURY_REG_MODE cache
            direct_idx = dev.direct_mode_index()
            if direct_idx is not None and m.index != direct_idx:
                self.client.set_mode(dev.index, dev.modes[direct_idx])
                time.sleep(0.22)
        self.client.set_mode(dev.index, m)
        dev.active_mode = m.index

    def set_device_mode(self, dev_name: str, mode_name: str, color: Optional[str] = None) -> None:
        with self._lock:
            self.device_modes[dev_name] = mode_name
            if color is not None:
                self.device_colors[dev_name] = color
            for dev in self.client.devices:
                if dev.name == dev_name and self.enabled_devices.get(dev.name, False):
                    if mode_name == "Direct" or not self.power:
                        self.client.ensure_direct_mode(dev.index, force=True)
                        self._last_sent_frames.pop(dev.index, None)
                    else:
                        self._apply_hw_mode(dev, mode_name, double_send=True)
                        self._last_sent_frames.pop(dev.index, None)
            self.save_config()

    def set_ram_balance(self, zone_name: str, rgb: List[float]) -> None:
        with self._lock:
            self.ram_balance[zone_name] = [max(0.1, min(1.0, float(v))) for v in rgb[:3]]
            self._last_sent_frames.clear()
            self.save_config()

    def reconnect(self) -> bool:
        with self._lock:
            self.gb.disconnect()
            return self._connect_and_prepare()

    # ---------- Control API ----------

    def set_effect(self, effect_id: str) -> None:
        with self._lock:
            if effect_id not in self.effects:
                raise ValueError(f"Unknown effect: {effect_id}")
            self.active_effect = effect_id
            self.effect_error = None
            self.save_config()

    def update_params(self, effect_id: str, patch: Dict[str, Any]) -> None:
        with self._lock:
            if effect_id not in self.effects:
                raise ValueError(f"Unknown effect: {effect_id}")
            cur = self.effect_params.setdefault(effect_id, {})
            cur.update(patch)
            self.save_config()

    def set_master(self, power: Optional[bool] = None, brightness: Optional[float] = None, fps: Optional[int] = None) -> None:
        with self._lock:
            if power is not None:
                self.power = bool(power)
                self._last_sent_frames.clear()
                self._last_gb_frames.clear()
                self._last_smbus_push.clear()
                for dev in self.client.devices:
                    if self._is_shadowed_by_gb_direct(dev) or not self.enabled_devices.get(dev.name, False):
                        continue
                    mode_name = self.device_modes.get(dev.name, "Direct")
                    if mode_name != "Direct":
                        if self.power:
                            self._apply_hw_mode(dev, mode_name)
                        else:
                            self.client.ensure_direct_mode(dev.index, force=True)
            if brightness is not None:
                self.brightness = max(0.0, min(1.0, float(brightness)))
                if self.power:
                    for dev in self.client.devices:
                        if self._is_shadowed_by_gb_direct(dev) or not self.enabled_devices.get(dev.name, False):
                            continue
                        mode_name = self.device_modes.get(dev.name, "Direct")
                        if mode_name != "Direct":
                            self._apply_hw_mode(dev, mode_name)
            if fps is not None:
                self.fps = max(5, min(60, int(fps)))
            self.save_config()

    def apply_preset(self, preset_id: str) -> Dict[str, Any]:
        with self._lock:
            preset = next((p for p in self.presets if p["id"] == preset_id), None)
            if preset is None:
                raise ValueError("Пресет не найден")
            eff_id = preset["effect"]
            if eff_id not in self.effects:
                raise ValueError(f"Эффект {eff_id} не найден")
            self.active_effect = eff_id
            self.brightness = float(preset.get("brightness", self.brightness))
            self.power = True
            cur = self.effect_params.setdefault(eff_id, {})
            cur.update(preset.get("params", {}))
            self._last_sent_frames.clear()
            self._last_gb_frames.clear()
            self.save_config()
            return preset

    def save_current_as_preset(self, name: str) -> Dict[str, Any]:
        with self._lock:
            slug = f"custom_{int(time.time() * 1000)}"
            preset = {
                "id": slug,
                "name": name.strip() or "Мой пресет",
                "effect": self.active_effect,
                "brightness": round(self.brightness, 2),
                "params": dict(self.effect_params.get(self.active_effect, {})),
            }
            self.presets.append(preset)
            self.save_presets()
            return preset

    def delete_preset(self, preset_id: str) -> None:
        with self._lock:
            self.presets = [p for p in self.presets if p["id"] != preset_id]
            self.save_presets()

    # ---------- State Serialization ----------

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            devices_json = []

            if self.gb.connected:
                s1, s2 = self._gb_dled_sizes()
                devices_json.append({
                    "index": GB_DIRECT_DEV_IDX,
                    "name": GB_DIRECT_NAME,
                    "vendor": "Gigabyte",
                    "type": "Motherboard (D_LED1 + D_LED2)",
                    "is_smbus": False,
                    "enabled": self.enabled_devices.get(GB_DIRECT_NAME, True),
                    "led_count": s1 + s2,
                    "zones": [
                        {
                            "index": 0,
                            "key": f"{GB_DIRECT_DEV_IDX}:0",
                            "name": "D_LED1 (Корпус / кулеры)",
                            "role": "fans",
                            "leds_count": s1,
                            "leds_min": 1,
                            "leds_max": 256,
                            "resizable": True,
                        },
                        {
                            "index": 1,
                            "key": f"{GB_DIRECT_DEV_IDX}:1",
                            "name": "D_LED2 (Кулер проца)",
                            "role": "cooler",
                            "leds_count": s2,
                            "leds_min": 1,
                            "leds_max": 256,
                            "resizable": True,
                        },
                    ],
                })

            for dev in self.client.devices:
                if self._is_shadowed_by_gb_direct(dev):
                    continue
                devices_json.append({
                    "index": dev.index,
                    "name": dev.name,
                    "vendor": dev.vendor,
                    "type": dev.type_name,
                    "is_smbus": dev.is_smbus,
                    "enabled": self.enabled_devices.get(dev.name, False),
                    "active_hw_mode": self.device_modes.get(dev.name, "Direct"),
                    "hw_color": self.device_colors.get(dev.name, "#00e5ff"),
                    "modes": [m.name for m in dev.modes],
                    "color_modes": [m.name for m in dev.modes if m.colors_max > 0],
                    "led_count": dev.led_count,
                    "zones": [
                        {
                            "index": z.index,
                            "key": f"{dev.index}:{z.index}",
                            "name": z.name,
                            "role": _classify_role(dev, z.name),
                            "leds_count": z.leds_count,
                            "leds_min": z.leds_min,
                            "leds_max": z.leds_max,
                            "resizable": z.resizable,
                            "balance": self.ram_balance.get(z.name, [1.0, 1.0, 1.0]) if _classify_role(dev, z.name) == "ram" else None,
                        }
                        for z in dev.zones
                    ],
                })

            effects_json = [
                {
                    "id": e.id,
                    "name": e.name,
                    "description": e.description,
                    "params": e.params,
                    "values": self.effect_params.get(e.id, {}),
                    "file": e.path.name,
                    "error": e.error,
                }
                for e in self.effects.values()
            ]

            return {
                "connected": self.client.connected or self.gb.connected,
                "connection_error": self.connection_error,
                "power": self.power,
                "brightness": self.brightness,
                "fps": self.fps,
                "actual_fps": round(self.actual_fps, 1),
                "active_effect": self.active_effect,
                "effect_error": self.effect_error,
                "cpu": round(self.cpu_percent, 1),
                "ram": round(self.ram_percent, 1),
                "devices": devices_json,
                "effects": effects_json,
                "presets": self.presets,
            }

    # ---------- Background Loops ----------

    def start(self) -> None:
        self._stop_event.clear()
        self.audio.start()
        self._telemetry_thread = threading.Thread(target=self._telemetry_loop, daemon=True, name="rgb-telemetry")
        self._render_thread = threading.Thread(target=self._render_loop, daemon=True, name="rgb-render")
        self._telemetry_thread.start()
        self._render_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._render_thread:
            self._render_thread.join(timeout=2.0)
        self.audio.stop()
        self.gb.disconnect()
        self.client.disconnect()

    def _telemetry_loop(self) -> None:
        psutil.cpu_percent(interval=None)
        while not self._stop_event.is_set():
            try:
                self.cpu_percent = psutil.cpu_percent(interval=None)
                self.ram_percent = psutil.virtual_memory().percent
            except Exception:
                pass
            self._stop_event.wait(0.5)

    def _build_active_zones(self) -> List[ActiveZone]:
        zones: List[ActiveZone] = []

        if self.gb.connected and self.enabled_devices.get(GB_DIRECT_NAME, True):
            s1, s2 = self._gb_dled_sizes()
            zones.append(
                ActiveZone(
                    key=f"{GB_DIRECT_DEV_IDX}:0",
                    dev_idx=GB_DIRECT_DEV_IDX,
                    zone_idx=0,
                    device_name=GB_DIRECT_NAME,
                    device_type="Motherboard",
                    name="D_LED1 (Корпус)",
                    role="fans",
                    count=s1,
                    led_offset=0,
                )
            )
            zones.append(
                ActiveZone(
                    key=f"{GB_DIRECT_DEV_IDX}:1",
                    dev_idx=GB_DIRECT_DEV_IDX,
                    zone_idx=1,
                    device_name=GB_DIRECT_NAME,
                    device_type="Motherboard",
                    name="D_LED2 (Кулер CPU)",
                    role="cooler",
                    count=s2,
                    led_offset=s1,
                )
            )

        if self.client.connected:
            for dev in self.client.devices:
                if self._is_shadowed_by_gb_direct(dev):
                    continue
                if not self.enabled_devices.get(dev.name, False):
                    continue
                for z in dev.zones:
                    if z.leds_count <= 0:
                        continue
                    zones.append(
                        ActiveZone(
                            key=f"{dev.index}:{z.index}",
                            dev_idx=dev.index,
                            zone_idx=z.index,
                            device_name=dev.name,
                            device_type=dev.type_name,
                            name=z.name,
                            role=_classify_role(dev, z.name),
                            count=z.leds_count,
                            led_offset=z.led_offset,
                        )
                    )
        return zones

    def _render_loop(self) -> None:
        t0 = time.perf_counter()
        last_tick = t0
        fps_counter = 0
        fps_window_start = t0
        next_reconnect = 0.0

        while not self._stop_event.is_set():
            now = time.perf_counter()
            dt = max(0.001, min(0.25, now - last_tick))
            last_tick = now

            if now - self._last_reload_check >= 1.0:
                self._last_reload_check = now
                try:
                    self.reload_effects(force=False)
                except Exception:
                    pass

            with self._lock:
                if not self.client.connected or not self.gb.connected:
                    if now >= next_reconnect:
                        if not self._connect_and_prepare():
                            next_reconnect = now + 3.0
                elif self.client.list_dirty:
                    try:
                        self.client.refresh_devices()
                        self._last_sent_frames.clear()
                    except Exception as exc:
                        self.connection_error = str(exc)
                        self.client.disconnect()
                        next_reconnect = now + 2.0

                target_fps = self.fps
                active_zones = self._build_active_zones()

                if active_zones:
                    eff_id = self.active_effect
                    eff = self.effects.get(eff_id)
                    zone_colors: Dict[str, List[RGB]] = {}

                    if not self.power or eff is None or eff.error:
                        for z in active_zones:
                            zone_colors[z.key] = [(0, 0, 0)] * z.count
                    else:
                        ctx = RenderContext(
                            zones=active_zones,
                            total_leds=sum(z.count for z in active_zones),
                            cpu=self.cpu_percent,
                            ram=self.ram_percent,
                            dt=dt,
                            audio=self.audio.peak,
                            state=self.effect_states.setdefault(eff_id, {}),
                        )
                        params = self.effect_params.get(eff_id, {})
                        try:
                            raw = eff.render_fn(now - t0, ctx, params) or {}
                            self.effect_error = None
                            for z in active_zones:
                                cols = raw.get(z.key)
                                if not cols:
                                    cols = [(0, 0, 0)] * z.count
                                elif len(cols) < z.count:
                                    cols = list(cols) + [(0, 0, 0)] * (z.count - len(cols))
                                elif len(cols) > z.count:
                                    cols = list(cols[: z.count])
                                zone_colors[z.key] = apply_brightness(cols, self.brightness)
                        except Exception as exc:
                            self.effect_error = f"{type(exc).__name__}: {exc}"
                            for z in active_zones:
                                zone_colors[z.key] = [(0, 0, 0)] * z.count

                    # Build live preview + hardware buffers
                    dev_buffers: Dict[int, List[RGB]] = {}
                    if self.client.connected:
                        for dev in self.client.devices:
                            if self._is_shadowed_by_gb_direct(dev):
                                continue
                            if not self.enabled_devices.get(dev.name, False) or dev.led_count <= 0:
                                continue
                            # Skip Direct frame streaming if device is running an autonomous hardware mode
                            if self.power and self.device_modes.get(dev.name, "Direct") != "Direct":
                                continue
                            dev_buffers[dev.index] = [(0, 0, 0)] * dev.led_count

                    preview_zones = []
                    for z in active_zones:
                        cols = zone_colors[z.key]
                        if z.dev_idx == GB_DIRECT_DEV_IDX:
                            if self._last_gb_frames.get(z.zone_idx) != cols:
                                ok = self.gb.set_strip(z.zone_idx, cols)
                                if ok:
                                    self._last_gb_frames[z.zone_idx] = list(cols)
                                else:
                                    self.gb.disconnect()
                        else:
                            buf = dev_buffers.get(z.dev_idx)
                            if buf is not None:
                                hw_cols = cols
                                if z.role == "ram":
                                    bal = self.ram_balance.get(z.name)
                                    if bal and len(bal) == 3 and (bal[0] < 0.999 or bal[1] < 0.999 or bal[2] < 0.999):
                                        kr, kg, kb = bal
                                        hw_cols = [(int(r * kr), int(g * kg), int(b * kb)) for (r, g, b) in cols]
                                end = min(len(buf), z.led_offset + z.count)
                                buf[z.led_offset : end] = hw_cols[: end - z.led_offset]

                        preview_zones.append({
                            "key": z.key,
                            "device": z.device_name,
                            "name": z.name,
                            "role": z.role,
                            "colors": [[r, g, b] for (r, g, b) in cols],
                        })

                    self.latest_preview = {
                        "zones": preview_zones,
                        "cpu": round(self.cpu_percent, 1),
                        "ram": round(self.ram_percent, 1),
                        "fps": round(self.actual_fps, 1),
                        "power": self.power,
                    }

                    # Push OpenRGB devices with optimal per-device pacing
                    for dev_idx, buf in dev_buffers.items():
                        dev = self.client.devices[dev_idx]
                        prev = self._last_sent_frames.get(dev_idx)
                        if dev.is_smbus:
                            if prev is not None and len(prev) == len(buf):
                                filtered = []
                                changed_leds = 0
                                for (nr, ng, nb), (pr, pg, pb) in zip(buf, prev):
                                    if (nr, ng, nb) != (0, 0, 0) and abs(nr - pr) <= 2 and abs(ng - pg) <= 2 and abs(nb - pb) <= 2:
                                        filtered.append((pr, pg, pb))
                                    else:
                                        filtered.append((nr, ng, nb))
                                        if (nr, ng, nb) != (pr, pg, pb):
                                            changed_leds += 1
                                buf = filtered
                                min_gap = SMBUS_MIN_INTERVAL if changed_leds <= 6 else 0.38
                            else:
                                min_gap = SMBUS_MIN_INTERVAL
                            if now - self._last_smbus_push.get(dev_idx, 0.0) < min_gap:
                                continue
                        elif dev.device_type == 20:  # Monitor (20 FPS)
                            if now - self._last_smbus_push.get(dev_idx, 0.0) < MONITOR_MIN_INTERVAL:
                                continue
                        if prev == buf:
                            continue
                        try:
                            self.client.update_leds(dev_idx, buf)
                            self._last_sent_frames[dev_idx] = list(buf)
                            if dev.is_smbus or dev.device_type == 20:
                                self._last_smbus_push[dev_idx] = now
                        except Exception as exc:
                            self.connection_error = str(exc)
                            self.client.disconnect()
                            next_reconnect = now + 2.0
                            break

            fps_counter += 1
            if now - fps_window_start >= 1.0:
                self.actual_fps = fps_counter / (now - fps_window_start)
                fps_counter = 0
                fps_window_start = now

            elapsed = time.perf_counter() - now
            sleep_time = max(0.002, (1.0 / max(5, target_fps)) - elapsed)
            self._stop_event.wait(sleep_time)
