# Project AGY & Project AGYstorm

> **Unofficial open-source project.** Not affiliated with or endorsed by Google or OpenAI.  
> **Неофициальный open-source проект.** Не связан с Google или OpenAI.

**Jump to / Перейти:** [English](#english) · [Русский](#русский) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT License](LICENSE)

---

<a name="english"></a>
## English

**Project AGY** unifies a local Russian-first voice assistant (**Nevada**), a visual computer-use screen agent with a transparent overlay (**AgyDive**), a bidirectional Android phone bridge with real incoming voice calls (**AgyPhone**), and a **24-tool MCP server** for coding agents (**Antigravity**) inside a **single Windows background process**.

**Project AGYstorm** is the lightweight, **CPU-only / Low-spec** sibling edition built for older PCs (tested target: *Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3, Windows 10*).

### Repository Layout
| Folder | Description |
|---|---|
| `agy/` | Full **Project AGY** edition (CUDA/RTX Whisper `large-v3` + GigaAM wake, **Silero TTS v5 `baya`**, `Low → Xhigh` escalation, Black `#050507` + Signal Red `#E61C1D`). |
| `agystorm/` | Lite **Project AGYstorm** edition (CPU-only **GigaAM v3 int8** 3 threads, **Piper Irina** offline TTS, **`Low`-only / zero `xhigh`**, 20 FPS overlay, Black + Red + Purple `#7A14FF`). |
| `android/` | Unified **AgyPhone 2.1.1** (`versionCode=10`) Kotlin/Jetpack Compose client shared by **both** editions — theme switcher (`AGY` / `AGYstorm`), 3 launcher icons (`Default` / `Fancy` / `AGYstorm`), and updated voice chips (`Silero v5 Baya/Kseniya/Xenia` + `Piper Irina`). |
| `pulse-console/` | Optional Antigravity sidecar UI plugin for live activity, log, and diff monitoring. |

> **Note:** ML model weights (`models/`), runtime data (`data/`), signing keys (`*.jks`, `keystore.properties`), prebuilt APKs, and release archives are intentionally excluded from Git.

### AGY vs AGYstorm
| Feature | Project AGY | Project AGYstorm |
|---|---|---|
| Target hardware | Modern PC / RTX GPU (CUDA) | Weak PC / old GPU (i5-2500K, GTX 560 1 GB, CPU-only) |
| STT engine | `GigaAM v3 int8` wake + `Whisper large-v3` (`cuda/float16`) rescue & commands | `GigaAM v3 int8` ONNX only (`0 MB VRAM`, `3` CPU threads) |
| Denoiser / VAD | `Silero VAD` + `GTCRN` denoiser | `Silero VAD` (`0.6 MB`), denoiser off by default |
| Default TTS | **Silero TTS v5 (`baya`)**, `48 kHz` offline CPU (`~350 ms` warm) | **Piper Irina (`ru_RU-irina-medium`)**, `22 kHz` offline CPU (`~84 ms` warm) |
| Model routing | `gemini-helium-low` → fallback `gemini-helium-xhigh` | **`gemini-helium-low` only** (`xhigh` completely stripped) |
| Overlay & capture | Red `#E61C1D`, `60 FPS`, `800×450` / `1280×720` dense | Purple `#7A14FF`, `20 FPS`, `640×360` turbo / `960px` dense, no blur |
| Shared mobile app | **AgyPhone 2.1.1** (switch `AGY` / `AGYstorm` theme) | **AgyPhone 2.1.1** (same APK) |

### Key Capabilities
- **Nevada (Voice Assistant):** Always-on wake word, instant Win32 `window_control` (restore/maximize/minimize/close + tray fallback), quiet simple commands (only reversed-wake `done` chime), triple-`Невада` full restart (`1.3×` dial-up cue), Screen Commentator, Personal STT Vocabulary, smart timers.
- **AgyDive (Computer Use):** Visual desktop automation inspired by OpenAI Skydive, hidden HUD at idle, persistent `WATCH` mode for multi-stage games/quests, session MP4/GIF timelapses.
- **AgyPhone 2.1.1 (Mobile Bridge):** QR pairing (`projectagy://pair`), real incoming/outgoing AI voice calls, remote chat & PC control, live actor chain display (`NEVADA (ТИХО) → AGYDIVE`).
- **24 MCP Tools (`mcp/project_agy_mcp.py`):**
  - Calls & messaging: `phone_status`, `phone_message`, `phone_ask`, `phone_call`, `phone_schedule_call`, `phone_background_task`, `phone_history`
  - PC control: `pc_play_youtube`, `pc_media_control`, `pc_window_control`, `pc_screenshot`, `pc_mouse`, `pc_keyboard`, `pc_clipboard`, `pc_app`, `pc_shell`, **`pc_run_admin`** (official Windows UAC elevation)
  - Orchestration: `agy_status`, `agy_switch_mode`, `nevada_command`, `agydive_task`, `agy_timer`, **`tester`** (silent live-UI AgyDive QA), **`check-limit`** (`5h` pacing: `quality >=10%`, `economy 5–9.9%`, `minimal <5%` with per-action watch at `<=15%` and stop in `minimal`).

### Quick Start (Prerequisites)
1. Windows 10/11 (64-bit), Python `3.11–3.15`, Git.
2. Install the official Antigravity CLI (`agy.exe`) and sign in:
   ```powershell
   powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
   agy login
   ```
3. Install Python dependencies:
   - Full edition: `cd agy && pip install -r requirements.txt` (includes `torch`, `omegaconf`, `scipy` for Silero TTS v5)
   - Lite edition: `cd agystorm && pip install -r requirements-storm.txt` (CPU-only, no `torch`, no CUDA, no `edge-tts`)
4. Place local speech models inside `models/` (`gigaam/`, `vad/`, `piper/`, `vits-piper-ru_RU-irina-medium/` for AGYstorm; `silero` caches `v5_ru.pt` automatically via PyTorch Hub).
5. Launch via `Start Project AGY.vbs` (or `Start Project AGYstorm.vbs`) — Control Center opens at `http://127.0.0.1:8765`.
6. Register `mcp/project_agy_mcp.py` in `%USERPROFILE%\.gemini\config\mcp_config.json` and restart Antigravity so all 24 MCP tools load.

### Building `AgyPhone` (Android)
Create `android/local.properties` (`sdk.dir=...`) and optionally `android/keystore.properties` (unsigned/debug fallback works if omitted), then build with JDK 17/21 and Gradle 9.2+:
```powershell
cd android
gradle assembleRelease --no-daemon
```

---

<a name="русский"></a>
## Русский

**Project AGY** объединяет в **одном локальном процессе Windows**:
- **Nevada** — голосовой ассистент с wake-word, быстрыми командами и озвучкой;
- **AgyDive** — визуальный Computer Use агент (аналог OpenAI Skydive) со скрытым в простое оверлеем;
- **AgyPhone 2.1.1** — Android-приложение с QR-привязкой, чатом и **настоящими входящими голосовыми звонками** от агента;
- **MCP-сервер на 24 инструмента** для Antigravity (`tester`, `check-limit`, `pc_run_admin` и др.).

**Project AGYstorm** — облегчённая **CPU-only** версия для слабых ПК (ориентир: *Intel Core i5-2500K, GTX 560 1 ГБ, 12 ГБ DDR3, Windows 10*).

### Структура репозитория
- `agy/` — основная версия **Project AGY** (CUDA/RTX `Whisper large-v3` + `GigaAM`, **`Silero TTS v5 baya`**, `Low → Xhigh`, чёрный + красный `#E61C1D`).
- `agystorm/` — лёгкая версия **Project AGYstorm** (только CPU `GigaAM v3 int8` в 3 потока, **`Piper Irina`** оффлайн, **только `Low` без `xhigh`**, оверлей 20 FPS, чёрный + красный + фиолетовый `#7A14FF`).
- `android/` — единый клиент **AgyPhone 2.1.1** (`code 10`): переключатель темы `AGY` / `AGYstorm`, 3 иконки (`Обычная` / `Fancy` / `AGYstorm`), выбор голосов (`Silero v5 Baya/Kseniya/Xenia`, `Piper Irina`).
- `pulse-console/` — опциональная боковая панель мониторинга активности, логов и diff-ов Antigravity.

> **Важно:** веса моделей (`models/`), пользовательские данные (`data/`), ключи подписи (`*.jks`, `keystore.properties`), готовые APK и zip-архивы в Git не хранятся.

### Основные возможности
- **Nevada:** wake-word с Whisper rescue (в `AGY`), мгновенный Win32 `window_control` (включая разворачивание из трея), тихие простые команды (только звук `done` = реверс `wake`), тройное «Невада» для полного перезапуска (`dial-up 1.3×`), Комментатор экрана, личный словарь STT, таймеры со звонком.
- **AgyDive:** автоматизация и подсказки на экране, режим `WATCH` для поэтапных игр/квестов, таймлапсы сессий (MP4/GIF), цвет оверлея `#E61C1D` (`AGY`) / `#7A14FF` (`AGYstorm`).
- **AgyPhone 2.1.1:** общий APK для обеих редакций, автоподхват текущего голоса с ПК, прозрачная цепочка активного исполнителя (`NEVADA (ТИХО) → AGYDIVE`).
- **24 MCP-инструмента:** звонки и сообщения (`phone_*`), управление ПК (`pc_*`), **`pc_run_admin`** (через штатный UAC Windows), **`tester`** (тихий AgyDive для проверки UI во время разработки), **`check-limit`** (`5h` контроль: `quality >=10%`, `economy 5–9.9%`, `minimal <5%`, проверка после каждого действия на `5–15%` и остановка проверок в `minimal`), `nevada_command`, `agydive_task`, `agy_status`, `agy_switch_mode`, `agy_timer`.

### Быстрый старт и обновление
1. Требуются **Windows 10/11 (x64)**, **Python 3.11–3.15**, **Git**.
2. Установите официальный `agy.exe` и выполните вход:
   ```powershell
   powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
   agy login
   ```
3. Поставьте зависимости:
   - Для **AGY**: `cd agy && pip install -r requirements.txt` (включает `torch`, `omegaconf`, `scipy` для `Silero v5`).
   - Для **AGYstorm**: `cd agystorm && pip install -r requirements-storm.txt` (только CPU, без `torch`, CUDA и `edge-tts`).
4. При обновлении сохраните `data/config.json`, `data/personal_vocab.json`, `data/history.json`, `data/tasks.json`.
5. Запуск: `Start Project AGY.vbs` или `Start Project AGYstorm.vbs` (панель управления: `http://127.0.0.1:8765`).
6. Подключите `mcp/project_agy_mcp.py` в `%USERPROFILE%\.gemini\config\mcp_config.json` и перезапустите Antigravity.

### Лицензия
Распространяется по лицензии [MIT](LICENSE) (при необходимости легко меняется).
