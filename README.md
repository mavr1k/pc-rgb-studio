# PC-RGB Studio

Локальный движок и веб-дашборд для управления всей подсветкой ПК без конфликтов между фирменными утилитами.

## Возможности
- **Единый центр управления** через OpenRGB SDK (ОЗУ Kingston Fury DDR5, монитор MSI) + прямой нативный USB HID-драйвер для контроллера Gigabyte `IT5701/IT5702` (`D_LED1` + `D_LED2` до 60 FPS).
- **Живой веб-дашборд** на `http://127.0.0.1:18765` с WebSocket-превью всех светодиодов, пресетами и телеметрией CPU/RAM.
- **Hot-Reload эффектов:** каждый эффект — отдельный Python-файл в `effects/`. Изменения подхватываются на лету за ~1 секунду.
- **Светомузыка (`audio_beat.py`):** реагирует на громкость всех активных каналов вывода Windows (включая каналы SteelSeries Sonar) через Core Audio `IAudioMeterInformation`.
- **Фоновый автозапуск Windows** через Планировщик заданий (`install_autostart.ps1`, без окна консоли).

## Быстрый старт
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\start.ps1
```

Для автозапуска при входе в Windows:
```powershell
.\install_autostart.ps1
```
