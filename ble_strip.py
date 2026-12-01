"""Async BLE driver for LotusLamp X / ELK-BLEDOM RGB LED strips via bleak."""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Optional, Tuple

RGB = Tuple[int, int, int]

CHAR_WRITE_UUID = "00000002-0000-1000-8000-00805f9b34fb"


class BLEStripController:
    """Manages a persistent BLE connection in a dedicated background asyncio thread."""

    def __init__(
        self,
        address: str = "74:4D:BD:FA:0D:A5",
        name: str = "LotusLamp X (R33-0454)",
        channel_order: str = "GBR",
        min_interval: float = 0.08,
    ) -> None:
        self.address = address
        self.name = name
        self.channel_order = channel_order.upper()
        self.min_interval = min_interval

        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._target_color: Optional[RGB] = None
        self._sent_color: Optional[RGB] = None
        self._is_powered_on: bool = True
        self._last_push: float = 0.0
        self.connected: bool = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_thread, daemon=True, name="rgb-ble")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def set_color(self, rgb: RGB) -> None:
        with self._lock:
            self._target_color = (rgb[0] & 0xFF, rgb[1] & 0xFF, rgb[2] & 0xFF)

    def _encode_packet(self, rgb: RGB) -> bytes:
        r, g, b = rgb
        mapping = {"R": r, "G": g, "B": b}
        c0 = mapping[self.channel_order[0]]
        c1 = mapping[self.channel_order[1]]
        c2 = mapping[self.channel_order[2]]
        return bytes([0x7E, 0x00, 0x05, 0x03, c0, c1, c2, 0x00, 0xEF])

    def _run_thread(self) -> None:
        asyncio.run(self._async_loop())

    async def _async_loop(self) -> None:
        try:
            from bleak import BleakClient, BleakScanner
        except ImportError:
            return

        while not self._stop.is_set():
            try:
                device = await BleakScanner.find_device_by_address(self.address, timeout=6.0)
                if device is None:
                    self.connected = False
                    for _ in range(15):
                        if self._stop.is_set():
                            break
                        await asyncio.sleep(0.2)
                    continue

                async with BleakClient(device, timeout=10.0) as client:
                    self.connected = client.is_connected
                    self._sent_color = None
                    # Ensure strip is powered ON
                    try:
                        await client.write_gatt_char(
                            CHAR_WRITE_UUID, bytes.fromhex("7e0004f00001ff00ef"), response=True
                        )
                    except Exception:
                        pass

                    while not self._stop.is_set() and client.is_connected:
                        now = time.monotonic()
                        with self._lock:
                            target = self._target_color
                        if target is not None and target != self._sent_color:
                            if (now - self._last_push) >= self.min_interval:
                                if target == (0, 0, 0):
                                    if self._is_powered_on:
                                        await client.write_gatt_char(
                                            CHAR_WRITE_UUID, bytes.fromhex("7e0004000000ff00ef"), response=True
                                        )
                                        self._is_powered_on = False
                                else:
                                    if not self._is_powered_on:
                                        await client.write_gatt_char(
                                            CHAR_WRITE_UUID, bytes.fromhex("7e0004f00001ff00ef"), response=True
                                        )
                                        self._is_powered_on = True
                                    pkt = self._encode_packet(target)
                                    await client.write_gatt_char(CHAR_W := CHAR_WRITE_UUID, pkt, response=True)
                                self._sent_color = target
                                self._last_push = now
                        await asyncio.sleep(0.03)
            except Exception:
                self.connected = False
                # Back off before reconnecting if strip is unplugged or out of range
                for _ in range(30):
                    if self._stop.is_set():
                        break
                    await asyncio.sleep(0.2)
        self.connected = False
