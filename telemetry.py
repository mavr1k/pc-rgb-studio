"""System telemetry sampler: CPU %, RAM %, and NVIDIA GPU temperature/utilization."""
from __future__ import annotations

import subprocess
import threading
from typing import Optional

import psutil

CREATE_NO_WINDOW = 0x08000000


class TelemetryMonitor:
    """Polls CPU/RAM via psutil and NVIDIA GPU temperature via nvidia-smi."""

    def __init__(self, interval: float = 0.8) -> None:
        self.interval = interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.cpu_percent: float = 0.0
        self.ram_percent: float = 0.0
        self.gpu_temp: Optional[float] = None
        self.gpu_load: Optional[float] = None
        self._has_nvidia: bool = True

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="rgb-telemetry")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)

    def _poll_nvidia(self) -> None:
        if not self._has_nvidia:
            return
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=temperature.gpu,utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=1.5,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode != 0:
                return
            line = res.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 2:
                self.gpu_temp = float(parts[0])
                self.gpu_load = float(parts[1])
        except FileNotFoundError:
            self._has_nvidia = False
        except Exception:
            pass

    def _loop(self) -> None:
        psutil.cpu_percent(interval=None)
        tick = 0
        while not self._stop.is_set():
            try:
                self.cpu_percent = float(psutil.cpu_percent(interval=None))
                self.ram_percent = float(psutil.virtual_memory().percent)
            except Exception:
                pass
            if tick % 2 == 0:
                self._poll_nvidia()
            tick += 1
            self._stop.wait(self.interval)
