"""Lightweight Windows Core Audio output peak meter via pycaw (supports virtual audio channels)."""
from __future__ import annotations

import threading
import time
import warnings
from typing import Iterable, List, Optional, Tuple


class AudioPeakMeter:
    """Polls active Windows playback devices for peak [0.0..1.0]."""

    def __init__(self, exclude_when_sonar: Optional[Iterable[str]] = None) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.peak: float = 0.0
        self.device_name: str = ""
        self.available: bool = False
        self.exclude_when_sonar: List[str] = [
            k.lower() for k in (exclude_when_sonar if exclude_when_sonar is not None else ["arctis"])
        ]

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="rgb-audio")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)

    def _acquire_meters(self) -> List[Tuple[str, object]]:
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioDeviceState, AudioUtilities, IAudioMeterInformation

        meters: List[Tuple[str, object]] = []
        sonar_meters: List[Tuple[str, object]] = []

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            all_devs = AudioUtilities.GetAllDevices()

        for dev in all_devs:
            try:
                if not str(dev.id).startswith("{0.0.0"):
                    continue
                if dev.state != AudioDeviceState.Active:
                    continue
                name = str(getattr(dev, "FriendlyName", "") or "")
                low = name.lower()
                if "microphone" in low or "steam streaming" in low:
                    continue
                raw = getattr(dev, "_dev", dev)
                if raw is None:
                    continue
                iface = raw.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
                meter = iface.QueryInterface(IAudioMeterInformation)
                if "steelseries sonar" in low:
                    sonar_meters.append((name, meter))
                else:
                    meters.append((name, meter))
            except Exception:
                continue

        if sonar_meters:
            filtered_other = [
                (n, m)
                for (n, m) in meters
                if not any(kw in n.lower() for kw in self.exclude_when_sonar)
            ]
            combined = sonar_meters + filtered_other
            self.device_name = f"All Playback Channels ({len(combined)})"
            return combined

        if meters:
            self.device_name = f"All Playback Channels ({len(meters)})"
            return meters

        dev = AudioUtilities.GetSpeakers()
        raw_dev = getattr(dev, "_dev", dev)
        iface = raw_dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        meter = iface.QueryInterface(IAudioMeterInformation)
        name = str(getattr(dev, "FriendlyName", "") or str(dev))
        self.device_name = name
        return [(name, meter)]

    def _loop(self) -> None:
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            return

        meters: List[Tuple[str, object]] = []
        last_refresh = 0.0
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if not meters or (now - last_refresh) >= 4.0:
                    try:
                        meters = self._acquire_meters()
                        self.available = bool(meters)
                        last_refresh = now
                    except Exception:
                        meters = []
                        self.available = False
                        self.peak = 0.0
                        self._stop.wait(1.5)
                        continue

                max_peak = 0.0
                failed = False
                for _, meter in meters:
                    try:
                        val = float(meter.GetPeakValue())
                        if val > max_peak:
                            max_peak = val
                    except Exception:
                        failed = True
                if failed:
                    meters = []

                self.peak = max(0.0, min(1.0, max_peak))
                self._stop.wait(0.016)
        finally:
            try:
                import comtypes
                comtypes.CoUninitialize()
            except Exception:
                pass
