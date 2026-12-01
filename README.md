# PC-RGB Studio

Local RGB lighting engine and web dashboard for unified PC lighting control without vendor software conflicts.

## Features
- **Unified Control:** Combines OpenRGB SDK (Kingston Fury DDR5 RAM, MSI Monitor) with a native Windows USB HID driver for Gigabyte `IT5701/IT5702` (`D_LED1` + `D_LED2` at 60 FPS).
- **Live Web Dashboard:** Runs on `http://127.0.0.1:18765` with real-time WebSocket LED preview, presets, CPU/RAM telemetry, and **EN / UA** localization.
- **Hot-Reload Effects:** One Python file per effect inside `effects/`. Edits are picked up automatically within ~1 second.
- **Audio Visualizer (`audio_beat.py`):** Captures peak playback volume across all active Windows audio channels (including SteelSeries Sonar virtual channels) via Core Audio `IAudioMeterInformation`.
- **Background Auto-Start:** Registers a silent Windows Scheduled Task (`install_autostart.ps1`) with no console window.

## Quick Start
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\start.ps1
```

To enable background auto-start on Windows logon:
```powershell
.\install_autostart.ps1
```
