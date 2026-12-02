"""Direct Windows WinRT BLE driver for ELK-BLEDOB (LotusLamp X) — bypasses Realtek BLE scan filters."""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Optional, Tuple
from uuid import UUID

RGB = Tuple[int, int, int]

LAMP_MAC = "be:32:03:8d:d5:48"
SVC_FFF0 = UUID("0000fff0-0000-1000-8000-00805f9b34fb")
CHAR_FFF3 = UUID("0000fff3-0000-1000-8000-00805f9b34fb")

CMD_POWER_ON = bytes.fromhex("7e0704ff00010201ef")
CMD_POWER_OFF = bytes.fromhex("7e07040000000201ef")
CMD_BRI_100 = bytes.fromhex("7e00016400000000ef")


class BLEStripController:
    """Persistent direct WinRT BLE connection in a dedicated background asyncio thread."""

    def __init__(
        self,
        address: str = LAMP_MAC,
        name: str = "ELK-BLEDOB (LotusLamp X)",
        min_interval: float = 0.11,
    ) -> None:
        self.address = address.lower()
        self.name = name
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
            self._thread.join(timeout=3.0)

    def set_color(self, rgb: RGB) -> None:
        with self._lock:
            self._target_color = (rgb[0] & 0xFF, rgb[1] & 0xFF, rgb[2] & 0xFF)

    @staticmethod
    def encode_color(rgb: RGB) -> bytes:
        r, g, b = rgb
        return bytes([0x7E, 0x07, 0x05, 0x03, r & 0xFF, g & 0xFF, b & 0xFF, 0x10, 0xEF])

    @staticmethod
    def encode_brightness(pct: int) -> bytes:
        val = max(0, min(100, int(pct)))
        return bytes([0x7E, 0x00, 0x01, val, 0x00, 0x00, 0x00, 0x00, 0xEF])

    def _run_thread(self) -> None:
        asyncio.run(self._async_loop())

    async def _wake_link(self, dev_id: str) -> None:
        from winrt.windows.devices.enumeration import (
            DeviceInformation,
            DevicePairingKinds,
            DevicePairingProtectionLevel,
        )

        di = await DeviceInformation.create_from_id_async(dev_id)
        custom = di.pairing.custom
        tok = custom.add_pairing_requested(lambda s, a: a.accept())
        try:
            await custom.pair_async(
                DevicePairingKinds.CONFIRM_ONLY | DevicePairingKinds.PROVIDE_PIN | DevicePairingKinds.DISPLAY_PIN,
                DevicePairingProtectionLevel.NONE,
            )
        finally:
            custom.remove_pairing_requested(tok)

    async def _write_bytes(self, ch, data: bytes) -> None:
        from winrt.windows.devices.bluetooth.genericattributeprofile import (
            GattCommunicationStatus,
            GattWriteOption,
        )
        from winrt.windows.storage.streams import DataWriter

        writer = DataWriter()
        writer.write_bytes(data)
        buf = writer.detach_buffer()
        status = await ch.write_value_async(buf, GattWriteOption.WRITE_WITHOUT_RESPONSE)
        if status != GattCommunicationStatus.SUCCESS:
            raise RuntimeError(f"BLE write failed: {status}")

    async def _async_loop(self) -> None:
        try:
            from winrt.windows.devices.bluetooth import (
                BluetoothAdapter,
                BluetoothCacheMode,
                BluetoothConnectionStatus,
                BluetoothLEDevice,
            )
            from winrt.windows.devices.bluetooth.genericattributeprofile import (
                GattCommunicationStatus,
                GattSession,
                GattSharingMode,
            )
        except ImportError as exc:
            print(f"[BLE] WinRT import error: {exc}", flush=True)
            return

        attempt = 0
        while not self._stop.is_set():
            dev = None
            session = None
            svc = None
            try:
                adapter = await BluetoothAdapter.get_default_async()
                if adapter is None:
                    await asyncio.sleep(3.0)
                    continue
                adapter_mac = ":".join(f"{b:02x}" for b in adapter.bluetooth_address.to_bytes(6, "big"))
                dev_id = f"BluetoothLE#BluetoothLE{adapter_mac}-{self.address}"

                dev = await BluetoothLEDevice.from_id_async(dev_id)
                if dev is None or attempt > 0:
                    if dev is not None:
                        dev.close()
                    await self._wake_link(dev_id)
                    dev = await BluetoothLEDevice.from_id_async(dev_id)
                if dev is None:
                    attempt += 1
                    await asyncio.sleep(2.0)
                    continue

                session = await GattSession.from_device_id_async(dev.bluetooth_device_id)
                session.maintain_connection = True

                sres = await dev.get_gatt_services_async(BluetoothCacheMode.CACHED)
                if sres.status != GattCommunicationStatus.SUCCESS or not sres.services:
                    sres = await dev.get_gatt_services_async(BluetoothCacheMode.UNCACHED)
                if sres.status != GattCommunicationStatus.SUCCESS:
                    raise RuntimeError(f"get_gatt_services failed: {sres.status}")

                svc = next((s for s in sres.services if s.uuid == SVC_FFF0), None)
                if svc is None:
                    raise RuntimeError("Service FFF0 not found")

                await svc.open_async(GattSharingMode.SHARED_READ_AND_WRITE)

                cres = await svc.get_characteristics_async(BluetoothCacheMode.CACHED)
                if cres.status != GattCommunicationStatus.SUCCESS or not cres.characteristics:
                    cres = await svc.get_characteristics_async(BluetoothCacheMode.UNCACHED)
                ch = next((c for c in cres.characteristics if c.uuid == CHAR_FFF3), None)
                if ch is None:
                    raise RuntimeError("Characteristic FFF3 not found")

                # Initialize ON + 100% hardware brightness (engine scales RGB directly)
                await self._write_bytes(ch, CMD_POWER_ON)
                await asyncio.sleep(0.05)
                await self._write_bytes(ch, CMD_BRI_100)

                self.connected = True
                self._sent_color = None
                self._is_powered_on = True
                attempt = 0
                print(f"[BLE] Connected to {self.name} ({self.address})", flush=True)

                while not self._stop.is_set():
                    if dev.connection_status != BluetoothConnectionStatus.CONNECTED and self._sent_color is not None:
                        # Still try writing if maintain_connection keeps link alive, only break on write error
                        pass
                    now = time.monotonic()
                    with self._lock:
                        target = self._target_color
                    if target is not None and target != self._sent_color:
                        if (now - self._last_push) >= self.min_interval:
                            if target == (0, 0, 0):
                                if self._is_powered_on:
                                    await self._write_bytes(ch, CMD_POWER_OFF)
                                    self._is_powered_on = False
                            else:
                                if not self._is_powered_on:
                                    await self._write_bytes(ch, CMD_POWER_ON)
                                    await asyncio.sleep(0.04)
                                    self._is_powered_on = True
                                await self._write_bytes(ch, self.encode_color(target))
                            self._sent_color = target
                            self._last_push = now
                    await asyncio.sleep(0.025)
            except Exception as exc:
                attempt += 1
                self.connected = False
                print(f"[BLE] Error (attempt {attempt}): {exc}", flush=True)
            finally:
                self.connected = False
                if svc is not None:
                    try:
                        svc.close()
                    except Exception:
                        pass
                if session is not None:
                    try:
                        session.close()
                    except Exception:
                        pass
                if dev is not None:
                    try:
                        dev.close()
                    except Exception:
                        pass

            for _ in range(15):
                if self._stop.is_set():
                    break
                await asyncio.sleep(0.2)
