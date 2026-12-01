"""Native zero-dependency OpenRGB SDK TCP client (Protocol v4+ compatible)."""
from __future__ import annotations

import socket
import struct
import threading
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

RGB = Tuple[int, int, int]

# OpenRGB SDK Packet IDs
PKT_REQUEST_CONTROLLER_COUNT = 0
PKT_REQUEST_CONTROLLER_DATA = 1
PKT_REQUEST_PROTOCOL_VERSION = 40
PKT_SET_CLIENT_NAME = 50
PKT_DEVICE_LIST_UPDATED = 100
PKT_RESIZE_ZONE = 1000
PKT_UPDATE_LEDS = 1050
PKT_UPDATE_ZONE_LEDS = 1051
PKT_UPDATE_SINGLE_LED = 1052
PKT_SET_CUSTOM_MODE = 1100
PKT_UPDATE_MODE = 1101

DEVICE_TYPE_NAMES = {
    0: "Motherboard",
    1: "DRAM",
    2: "GPU",
    3: "Cooler",
    4: "LED Strip",
    5: "Keyboard",
    6: "Mouse",
    7: "Mouse Mat",
    8: "Headset",
    9: "Headset Stand",
    10: "Gamepad",
    11: "Light",
    12: "Speaker",
    13: "Virtual",
    14: "Storage",
    15: "Case",
    16: "Microphone",
    17: "Accessory",
    18: "Keypad",
    19: "Laptop",
    20: "Monitor",
}


@dataclass
class ZoneInfo:
    index: int
    name: str
    zone_type: int
    leds_min: int
    leds_max: int
    leds_count: int
    led_offset: int = 0

    @property
    def resizable(self) -> bool:
        return self.leds_max > self.leds_min


@dataclass
class ModeInfo:
    index: int
    name: str
    value: int
    flags: int
    speed_min: int
    speed_max: int
    brightness_min: int
    brightness_max: int
    colors_min: int
    colors_max: int
    speed: int
    brightness: int
    direction: int
    color_mode: int
    colors: List[RGB] = field(default_factory=list)


@dataclass
class DeviceInfo:
    index: int
    device_type: int
    type_name: str
    name: str
    vendor: str
    description: str
    version: str
    serial: str
    location: str
    active_mode: int
    modes: List[ModeInfo]
    zones: List[ZoneInfo]
    led_count: int

    @property
    def is_smbus(self) -> bool:
        return self.location.startswith("I2C:")

    def direct_mode_index(self) -> Optional[int]:
        for m in self.modes:
            if m.name.lower() == "direct":
                return m.index
        return None


def _read_str(buf: bytes, off: int) -> Tuple[str, int]:
    length = struct.unpack_from("<H", buf, off)[0]
    off += 2
    s = buf[off : off + length].rstrip(b"\x00").decode("utf-8", errors="replace")
    return s, off + length


class OpenRGBClient:
    """Thread-safe OpenRGB SDK TCP client."""

    def __init__(self, host: str = "127.0.0.1", port: int = 6742, name: str = "PC-RGB Studio"):
        self.host = host
        self.port = port
        self.client_name = name
        self._sock: Optional[socket.socket] = None
        self._lock = threading.RLock()
        self.protocol_version: int = 4
        self.devices: List[DeviceInfo] = []
        self.list_dirty: bool = False

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def connect(self, timeout: float = 3.0) -> None:
        with self._lock:
            self.disconnect()
            sock = socket.create_connection((self.host, self.port), timeout=timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(timeout)
            self._sock = sock
            try:
                # Negotiate protocol v4 (supported cleanly by OpenRGB 0.9, 1.0, 1.1+)
                self._send_raw(0, PKT_REQUEST_PROTOCOL_VERSION, struct.pack("<I", 4))
                _, _, payload = self._recv_expected(PKT_REQUEST_PROTOCOL_VERSION)
                server_ver = struct.unpack("<I", payload)[0]
                self.protocol_version = min(4, server_ver)
                self._send_raw(0, PKT_SET_CLIENT_NAME, self.client_name.encode("utf-8") + b"\x00")
                self.refresh_devices()
            except Exception:
                self.disconnect()
                raise

    def disconnect(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None

    def _send_raw(self, dev_idx: int, pkt_id: int, data: bytes = b"") -> None:
        if self._sock is None:
            raise ConnectionError("Not connected to OpenRGB SDK server")
        header = struct.pack("<4sIII", b"ORGB", dev_idx, pkt_id, len(data))
        self._sock.sendall(header + data)

    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        chunks = bytearray()
        while len(chunks) < n:
            chunk = self._sock.recv(n - len(chunks))
            if not chunk:
                raise ConnectionError("OpenRGB SDK server closed connection")
            chunks.extend(chunk)
        return bytes(chunks)

    def _recv_packet(self) -> Tuple[int, int, bytes]:
        hdr = self._recv_exact(16)
        magic, dev_idx, pkt_id, size = struct.unpack("<4sIII", hdr)
        if magic != b"ORGB":
            raise ValueError(f"Invalid OpenRGB packet magic: {magic!r}")
        payload = self._recv_exact(size) if size > 0 else b""
        return dev_idx, pkt_id, payload

    def _recv_expected(self, expected_pkt_id: int) -> Tuple[int, int, bytes]:
        while True:
            dev_idx, pkt_id, payload = self._recv_packet()
            if pkt_id == PKT_DEVICE_LIST_UPDATED:
                self.list_dirty = True
                continue
            if pkt_id == expected_pkt_id:
                return dev_idx, pkt_id, payload

    def _drain_notifications(self) -> None:
        """Non-blocking drain of any unsolicited server notifications (e.g., list updated)."""
        if self._sock is None:
            return
        prev_timeout = self._sock.gettimeout()
        try:
            self._sock.settimeout(0.0)
            while True:
                try:
                    hdr = self._sock.recv(16, socket.MSG_PEEK)
                    if len(hdr) < 16:
                        break
                    _, pkt_id, size = struct.unpack("<4xIII", hdr)
                    if pkt_id != PKT_DEVICE_LIST_UPDATED:
                        break
                    self._recv_exact(16 + size)
                    self.list_dirty = True
                except BlockingIOError:
                    break
        finally:
            if self._sock is not None:
                self._sock.settimeout(prev_timeout)

    def refresh_devices(self) -> List[DeviceInfo]:
        with self._lock:
            self._drain_notifications()
            self._send_raw(0, PKT_REQUEST_CONTROLLER_COUNT)
            _, _, cnt_bytes = self._recv_expected(PKT_REQUEST_CONTROLLER_COUNT)
            count = struct.unpack("<I", cnt_bytes)[0]
            devices: List[DeviceInfo] = []
            for i in range(count):
                self._send_raw(i, PKT_REQUEST_CONTROLLER_DATA, struct.pack("<I", self.protocol_version))
                _, _, data = self._recv_expected(PKT_REQUEST_CONTROLLER_DATA)
                devices.append(self._parse_controller(i, data))
            self.devices = devices
            self.list_dirty = False
            return devices

    def _parse_controller(self, idx: int, data: bytes) -> DeviceInfo:
        off = 4  # skip data_size
        dev_type = struct.unpack_from("<i", data, off)[0]
        off += 4
        name, off = _read_str(data, off)
        vendor, off = _read_str(data, off)
        desc, off = _read_str(data, off)
        version, off = _read_str(data, off)
        serial, off = _read_str(data, off)
        location, off = _read_str(data, off)

        num_modes = struct.unpack_from("<H", data, off)[0]
        off += 2
        active_mode = struct.unpack_from("<i", data, off)[0]
        off += 4

        modes: List[ModeInfo] = []
        for m_idx in range(num_modes):
            m_name, off = _read_str(data, off)
            (
                m_val,
                m_flags,
                spd_min,
                spd_max,
                bri_min,
                bri_max,
                col_min,
                col_max,
                spd,
                bri,
                direction,
                col_mode,
            ) = struct.unpack_from("<iIIIIIIIIIII", data, off)
            off += 48
            num_mc = struct.unpack_from("<H", data, off)[0]
            off += 2
            m_colors: List[RGB] = []
            for _ in range(num_mc):
                r, g, b, _ = struct.unpack_from("<BBBB", data, off)
                off += 4
                m_colors.append((r, g, b))
            modes.append(
                ModeInfo(
                    index=m_idx,
                    name=m_name,
                    value=m_val,
                    flags=m_flags,
                    speed_min=spd_min,
                    speed_max=spd_max,
                    brightness_min=bri_min,
                    brightness_max=bri_max,
                    colors_min=col_min,
                    colors_max=col_max,
                    speed=spd,
                    brightness=bri,
                    direction=direction,
                    color_mode=col_mode,
                    colors=m_colors,
                )
            )

        num_zones = struct.unpack_from("<H", data, off)[0]
        off += 2
        zones: List[ZoneInfo] = []
        running_offset = 0
        for z_idx in range(num_zones):
            z_name, off = _read_str(data, off)
            z_type, z_min, z_max, z_cnt = struct.unpack_from("<iIII", data, off)
            off += 16
            matrix_len = struct.unpack_from("<H", data, off)[0]
            off += 2 + matrix_len
            if self.protocol_version >= 4:
                num_seg = struct.unpack_from("<H", data, off)[0]
                off += 2
                for _ in range(num_seg):
                    _, off = _read_str(data, off)
                    off += 12  # type, start_idx, leds_count
            zones.append(
                ZoneInfo(
                    index=z_idx,
                    name=z_name,
                    zone_type=z_type,
                    leds_min=z_min,
                    leds_max=z_max,
                    leds_count=z_cnt,
                    led_offset=running_offset,
                )
            )
            running_offset += z_cnt

        num_leds = struct.unpack_from("<H", data, off)[0]
        return DeviceInfo(
            index=idx,
            device_type=dev_type,
            type_name=DEVICE_TYPE_NAMES.get(dev_type, f"Type {dev_type}"),
            name=name,
            vendor=vendor,
            description=desc,
            version=version,
            serial=serial,
            location=location,
            active_mode=active_mode,
            modes=modes,
            zones=zones,
            led_count=num_leds,
        )

    def ensure_direct_mode(self, dev_idx: int, force: bool = False) -> None:
        with self._lock:
            if dev_idx < 0 or dev_idx >= len(self.devices):
                return
            dev = self.devices[dev_idx]
            direct_idx = dev.direct_mode_index()
            if direct_idx is None:
                self._send_raw(dev_idx, PKT_SET_CUSTOM_MODE)
                return
            if not force and dev.active_mode == direct_idx:
                return
            mode = dev.modes[direct_idx]
            if mode.brightness_max > 0:
                mode.brightness = mode.brightness_max
            self.set_mode(dev_idx, mode)
            dev.active_mode = direct_idx

    def set_mode(self, dev_idx: int, mode: ModeInfo) -> None:
        with self._lock:
            name_bytes = mode.name.encode("utf-8") + b"\x00"
            body = bytearray()
            body += struct.pack("<i", mode.index)
            body += struct.pack("<H", len(name_bytes)) + name_bytes
            body += struct.pack(
                "<iIIIIIIIIIII",
                mode.value,
                mode.flags,
                mode.speed_min,
                mode.speed_max,
                mode.brightness_min,
                mode.brightness_max,
                mode.colors_min,
                mode.colors_max,
                mode.speed,
                mode.brightness,
                mode.direction,
                mode.color_mode,
            )
            body += struct.pack("<H", len(mode.colors))
            for r, g, b in mode.colors:
                body += struct.pack("<BBBB", r & 0xFF, g & 0xFF, b & 0xFF, 0)
            payload = struct.pack("<I", 4 + len(body)) + bytes(body)
            self._send_raw(dev_idx, PKT_UPDATE_MODE, payload)

    def resize_zone(self, dev_idx: int, zone_idx: int, new_size: int) -> None:
        with self._lock:
            payload = struct.pack("<ii", zone_idx, new_size)
            self._send_raw(dev_idx, PKT_RESIZE_ZONE, payload)

    def update_leds(self, dev_idx: int, colors: List[RGB]) -> None:
        with self._lock:
            self._drain_notifications()
            n = len(colors)
            data_size = 4 + 2 + (n * 4)
            buf = bytearray(data_size)
            struct.pack_into("<IH", buf, 0, data_size, n)
            off = 6
            for r, g, b in colors:
                buf[off] = r & 0xFF
                buf[off + 1] = g & 0xFF
                buf[off + 2] = b & 0xFF
                buf[off + 3] = 0
                off += 4
            self._send_raw(dev_idx, PKT_UPDATE_LEDS, bytes(buf))

    def update_zone_leds(self, dev_idx: int, zone_idx: int, colors: List[RGB]) -> None:
        with self._lock:
            self._drain_notifications()
            n = len(colors)
            data_size = 4 + 4 + 2 + (n * 4)
            buf = bytearray(data_size)
            struct.pack_into("<IIH", buf, 0, data_size, zone_idx, n)
            off = 10
            for r, g, b in colors:
                buf[off] = r & 0xFF
                buf[off + 1] = g & 0xFF
                buf[off + 2] = b & 0xFF
                buf[off + 3] = 0
                off += 4
            self._send_raw(dev_idx, PKT_UPDATE_ZONE_LEDS, bytes(buf))
