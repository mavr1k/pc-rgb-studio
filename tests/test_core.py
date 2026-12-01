"""Unit and smoke tests for PC-RGB Studio core modules, effects, and API."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from color_utils import apply_brightness, clamp, hex_to_rgb, lerp_rgb, sample_gradient
from effects_loader import EffectsLoader
from engine import ActiveZone, RenderContext
from openrgb_client import OpenRGBClient
from ble_strip import BLEStripController


def test_ble_strip_packet_encoding():
    ble = BLEStripController(channel_order="GBR")
    # Input (R=10, G=20, B=30) -> encoded as G=20, B=30, R=10
    pkt = ble._encode_packet((10, 20, 30))
    assert pkt == bytes([0x7E, 0x00, 0x05, 0x03, 20, 30, 10, 0x00, 0xEF])


def test_color_utils_basics():
    assert clamp(-0.5) == 0.0
    assert clamp(1.5) == 1.0
    assert hex_to_rgb("#00ff80") == (0, 255, 128)
    assert hex_to_rgb("#f0a") == (255, 0, 170)
    assert lerp_rgb((0, 0, 0), (100, 200, 50), 0.5) == (50, 100, 25)
    assert sample_gradient([(0, 0, 0), (200, 100, 50)], 0.5, wrap=False) == (100, 50, 25)
    assert apply_brightness([(200, 100, 50)], 0.0) == [(0, 0, 0)]
    assert apply_brightness([(200, 100, 50)], 1.0) == [(200, 100, 50)]


def test_all_effects_load_and_render():
    loader = EffectsLoader(ROOT / "effects")
    params = {}
    loader.reload(params, force=True)
    assert len(loader.effects) >= 11

    mock_zones = [
        ActiveZone("1000:0", 1000, 0, "Board", "Motherboard", "D_LED1 (Case Fans)", "fans", 6, 0),
        ActiveZone("1000:1", 1000, 1, "Board", "Motherboard", "D_LED2 (CPU Cooler)", "cooler", 11, 6),
        ActiveZone("0:0", 0, 0, "RAM", "DRAM", "Fury Slot 1", "ram", 12, 0),
        ActiveZone("2:0", 2, 0, "Monitor", "Monitor", "Rear", "monitor", 24, 0),
    ]
    ctx = RenderContext(
        zones=mock_zones,
        total_leds=53,
        cpu=35.0,
        ram=50.0,
        dt=0.033,
        audio=0.4,
        gpu_temp=58.0,
        gpu_load=40.0,
        screen_ring=[(10, 120, 240)] * 24,
        screen_dominant=(30, 100, 200),
    )

    for eff_id, eff in loader.effects.items():
        assert eff.error is None, f"{eff_id} failed to load: {eff.error}"
        assert "ua" in eff.i18n, f"{eff_id} missing UA i18n metadata"
        rendered = eff.render_fn(1.25, ctx, params[eff_id])
        for z in mock_zones:
            assert z.key in rendered, f"{eff_id} missing output for zone {z.key}"
            assert len(rendered[z.key]) == z.count


def test_openrgb_controller_binary_parser():
    def pstr(s: str) -> bytes:
        b = s.encode("utf-8") + b"\x00"
        return struct.pack("<H", len(b)) + b

    body = bytearray()
    body += struct.pack("<i", 1)  # DEVICE_TYPE_DRAM
    body += pstr("Test RAM")
    body += pstr("Kingston")
    body += pstr("Desc")
    body += pstr("1.0")
    body += pstr("SN123")
    body += pstr("I2C: Test")
    body += struct.pack("<Hi", 1, 0)  # 1 mode, active=0
    body += pstr("Direct")
    body += struct.pack("<iIIIIIIIIIII", 16, 48, 0, 0, 0, 100, 0, 0, 0, 100, 0, 1)
    body += struct.pack("<H", 0)  # 0 mode colors
    body += struct.pack("<H", 1)  # 1 zone
    body += pstr("Slot 1")
    body += struct.pack("<iIII", 1, 12, 12, 12)
    body += struct.pack("<HH", 0, 0)  # matrix_len=0, num_segments=0 (proto v4)
    body += struct.pack("<H", 12)     # num_leds

    payload = struct.pack("<I", len(body) + 4) + bytes(body)
    client = OpenRGBClient()
    client.protocol_version = 4
    dev = client._parse_controller(0, payload)
    assert dev.name == "Test RAM"
    assert dev.is_smbus is True
    assert dev.led_count == 12
    assert dev.direct_mode_index() == 0
    assert len(dev.zones) == 1 and dev.zones[0].leds_count == 12


def test_fastapi_endpoints():
    from fastapi.testclient import TestClient
    import server

    with TestClient(server.app) as client:
        r = client.get("/api/state")
        assert r.status_code == 200
        data = r.json()
        assert "effects" in data
        assert "presets" in data
        assert any(e["id"] == "ambilight" for e in data["effects"])
        assert any(e["id"] == "thermal" for e in data["effects"])
