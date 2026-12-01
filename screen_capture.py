"""On-demand lightweight screen color sampler for Ambilight effects."""
from __future__ import annotations

import threading
from typing import List, Optional, Tuple

RGB = Tuple[int, int, int]


class ScreenSampler:
    """Captures the primary monitor into a 24-segment perimeter ring + dominant color when active."""

    def __init__(self, segments: int = 24, smooth: float = 0.35) -> None:
        self.segments = segments
        self.smooth = smooth
        self._stop = threading.Event()
        self._active_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._ring: List[RGB] = [(0, 0, 0)] * segments
        self._dominant: RGB = (0, 0, 0)
        self.available: bool = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="rgb-screen")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._active_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)

    def set_active(self, active: bool) -> None:
        if active:
            self._active_event.set()
        else:
            self._active_event.clear()

    def get_colors(self) -> Tuple[List[RGB], RGB]:
        with self._lock:
            return list(self._ring), self._dominant

    @staticmethod
    def _sample_frame(sct, monitor, segments: int) -> Tuple[List[RGB], RGB]:
        shot = sct.grab(monitor)
        w, h = shot.size
        raw = shot.bgra  # bytes: B, G, R, A

        # Sample a perimeter ring of 24 segments around the screen edges
        ring: List[RGB] = []
        margin_x = max(1, int(w * 0.08))
        margin_y = max(1, int(h * 0.08))

        def avg_box(x0: int, y0: int, x1: int, y1: int) -> RGB:
            sx0 = max(0, min(w - 1, x0))
            sx1 = max(sx0 + 1, min(w, x1))
            sy0 = max(0, min(h - 1, y0))
            sy1 = max(sy0 + 1, min(h, y1))
            step_x = max(1, (sx1 - sx0) // 6)
            step_y = max(1, (sy1 - sy0) // 6)
            tr = tg = tb = cnt = 0
            for yy in range(sy0, sy1, step_y):
                row_off = yy * w * 4
                for xx in range(sx0, sx1, step_x):
                    idx = row_off + xx * 4
                    tb += raw[idx]
                    tg += raw[idx + 1]
                    tr += raw[idx + 2]
                    cnt += 1
            if cnt == 0:
                return (0, 0, 0)
            return (tr // cnt, tg // cnt, tb // cnt)

        # Distribute 24 segments clockwise: 6 top, 6 right, 6 bottom, 6 left
        per_side = max(1, segments // 4)
        # Top edge (left -> right)
        for i in range(per_side):
            x0 = int(w * i / per_side)
            x1 = int(w * (i + 1) / per_side)
            ring.append(avg_box(x0, 0, x1, margin_y))
        # Right edge (top -> bottom)
        for i in range(per_side):
            y0 = int(h * i / per_side)
            y1 = int(h * (i + 1) / per_side)
            ring.append(avg_box(w - margin_x, y0, w, y1))
        # Bottom edge (right -> left)
        for i in range(per_side):
            x1 = int(w * (per_side - i) / per_side)
            x0 = int(w * (per_side - i - 1) / per_side)
            ring.append(avg_box(x0, h - margin_y, x1, h))
        # Left edge (bottom -> top)
        for i in range(per_side):
            y1 = int(h * (per_side - i) / per_side)
            y0 = int(h * (per_side - i - 1) / per_side)
            ring.append(avg_box(0, y0, margin_x, y1))

        # Ensure exact segment count
        ring = ring[:segments]
        while len(ring) < segments:
            ring.append(ring[-1] if ring else (0, 0, 0))

        # Dominant center-weighted color for case/RAM
        dom = avg_box(int(w * 0.15), int(h * 0.15), int(w * 0.85), int(h * 0.85))
        return ring, dom

    def _loop(self) -> None:
        try:
            import mss
        except ImportError:
            self.available = False
            return

        self.available = True
        with mss.MSS() as sct:
            while not self._stop.is_set():
                if not self._active_event.wait(0.25):
                    continue
                if self._stop.is_set():
                    break
                try:
                    mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                    new_ring, new_dom = self._sample_frame(sct, mon, self.segments)
                    a = self.smooth
                    with self._lock:
                        self._ring = [
                            (
                                int(old[0] + (nw[0] - old[0]) * a),
                                int(old[1] + (nw[1] - old[1]) * a),
                                int(old[2] + (nw[2] - old[2]) * a),
                            )
                            for old, nw in zip(self._ring, new_ring)
                        ]
                        self._dominant = (
                            int(self._dominant[0] + (new_dom[0] - self._dominant[0]) * a),
                            int(self._dominant[1] + (new_dom[1] - self._dominant[1]) * a),
                            int(self._dominant[2] + (new_dom[2] - self._dominant[2]) * a),
                        )
                except Exception:
                    pass
                self._stop.wait(0.05)  # ~20 Hz capture when active
