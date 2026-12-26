# Project AGYstorm (Lite / Low-Spec Edition)

Облегчённая и максимально быстрая сборка **Project AGY** для слабых ПК (например, **Intel Core i5-2500K**, **GTX 560 1 ГБ**, **Windows 10**):

- **0 МБ VRAM, только CPU:** основной STT — **GigaAM v3 int8 ONNX** (~200–400 мс вместо десятков секунд на `Whisper large-v3`).
- **Только `gemini-helium-low`:** весь `xhigh` полностью вырезан.
- **Забота о 4 ядрах:** `gigaamThreads=3` (1 ядро свободно), `enableDenoiser=false`, `dual_pass_verify=false`, `refine_wake_with_whisper=false`, `enableSileroGate=true` (0.6 МБ).
- **Лёгкий интерфейс (`#06050A` + `#E61C1D` + `#7A14FF`):** `reducedEffects=true` (без blur и лишних анимаций), `target_fps=20`, уменьшенные кадры `turbo` (`640×360@q48`, `dense 960@q58`).
- **Общий `AgyPhone.apk`:** один и тот же APK подходит и для **Project AGY**, и для **Project AGYstorm** — с выбором темы **AGY / AGYstorm** и иконкой **AGYstorm**.
- **Все свежие фичи:** `window_control`, тихие простые команды (`done` = обратный `wake`), `tripleN` диалап `1.3×`, `Piper Irina` оффлайн TTS, `AgyQuickTask`, смена имени ассистента, `RU / EN`, `WATCH`-режим, Комментатор (25 с), личный словарь STT, `tester`, `check-limit` (правило `15%`), `pc_run_admin`.

> **Совет для Sandy Bridge (без AVX2):** используйте `pip install -r requirements-storm.txt` (без `nvidia-*` и `faster-whisper`/`ctranslate2`).
