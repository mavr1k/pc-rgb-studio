"""FastAPI web server & WebSocket broadcaster for PC-RGB Studio."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine import RGBEngine

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

engine = RGBEngine(host="127.0.0.1", port=6742)


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine.start()
    yield
    engine.stop()


app = FastAPI(title="PC-RGB Studio", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class MasterUpdate(BaseModel):
    power: Optional[bool] = None
    brightness: Optional[float] = None
    fps: Optional[int] = None


class EffectSelect(BaseModel):
    effect_id: str


class ParamsUpdate(BaseModel):
    params: Dict[str, Any]


class DeviceToggle(BaseModel):
    name: str
    enabled: bool


class DeviceModeSet(BaseModel):
    name: str
    mode: str
    color: Optional[str] = None


class RamBalanceSet(BaseModel):
    zone_name: str
    rgb: list[float]


class DeviceBrightnessSet(BaseModel):
    name: str
    brightness: Optional[float] = None


class ZoneResize(BaseModel):
    dev_idx: int
    zone_idx: int
    size: int


class PresetCreate(BaseModel):
    name: str


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/state")
def get_state():
    return engine.get_state()


@app.post("/api/master")
def update_master(body: MasterUpdate):
    engine.set_master(power=body.power, brightness=body.brightness, fps=body.fps)
    return engine.get_state()


@app.post("/api/effect")
def select_effect(body: EffectSelect):
    try:
        engine.set_effect(body.effect_id)
        return engine.get_state()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/effect/{effect_id}/params")
def update_effect_params(effect_id: str, body: ParamsUpdate):
    try:
        engine.update_params(effect_id, body.params)
        return {"ok": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/effects/reload")
def reload_effects():
    engine.reload_effects(force=True)
    return engine.get_state()


@app.post("/api/device/toggle")
def toggle_device(body: DeviceToggle):
    engine.set_device_enabled(body.name, body.enabled)
    return engine.get_state()


@app.post("/api/device/mode")
def set_device_mode(body: DeviceModeSet):
    engine.set_device_mode(body.name, body.mode, color=body.color)
    return engine.get_state()


@app.post("/api/ram/balance")
def set_ram_balance(body: RamBalanceSet):
    engine.set_ram_balance(body.zone_name, body.rgb)
    return {"ok": True}


@app.post("/api/device/brightness")
def set_device_brightness(body: DeviceBrightnessSet):
    engine.set_device_brightness(body.name, body.brightness)
    return {"ok": True}


@app.post("/api/zone/resize")
def resize_zone(body: ZoneResize):
    try:
        engine.resize_zone(body.dev_idx, body.zone_idx, body.size)
        return engine.get_state()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/reconnect")
def reconnect():
    ok = engine.reconnect()
    return {"ok": ok, "state": engine.get_state()}


@app.post("/api/presets")
def create_preset(body: PresetCreate):
    preset = engine.save_current_as_preset(body.name)
    return {"preset": preset, "state": engine.get_state()}


@app.post("/api/presets/{preset_id}/apply")
def apply_preset(preset_id: str):
    try:
        engine.apply_preset(preset_id)
        return engine.get_state()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/presets/{preset_id}")
def delete_preset(preset_id: str):
    engine.delete_preset(preset_id)
    return engine.get_state()


@app.websocket("/ws/preview")
async def ws_preview(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(engine.latest_preview)
            await asyncio.sleep(0.05)  # 20 FPS smooth browser preview
    except (WebSocketDisconnect, Exception):
        pass


if __name__ == "__main__":
    import os
    import sys
    import uvicorn

    if sys.stdout is None or sys.stderr is None:
        log_file = open(BASE_DIR / "pc-rgb.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file

    port = int(os.environ.get("PCRGB_PORT", "18765"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", use_colors=False)
