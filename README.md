# Project AGY & Project AGYstorm

> **Unofficial open-source project.** Not affiliated with or endorsed by Google, OpenAI, or Microsoft.  
> **Неофициальный open-source проект.** Не связан с Google, OpenAI или Microsoft.

**Jump to / Перейти:** [English](#english) · [Русский](#русский) · [Screenshots](#screenshots) · [Third-Party Licenses](#third-party-licenses--commercial-use) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT License](LICENSE)

---

<a name="screenshots"></a>
<p align="center">
  <img src="docs/assets/control-center-en.png" alt="Project AGY Control Center (EN)" width="49%" />
  <img src="docs/assets/control-center-ru.png" alt="Project AGY Control Center (RU)" width="49%" />
</p>
<p align="center">
  <img src="docs/assets/icon-default.png" alt="Default Icon" width="72" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-fancy.png" alt="Fancy Icon" width="72" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-storm.png" alt="AGYstorm Icon" width="72" />
</p>

---

<a name="english"></a>
## English

**Project AGY** unifies a customizable local voice assistant (default name **`Nevada`**), a quiet PC task mode (**`AgyQuickTask`**), a visual computer-use agent with a transparent overlay (**`AgyDive`**), a bidirectional Android phone bridge with real incoming voice calls (**`AgyPhone 2.1.3`**), and a **24-tool MCP server** for **`Antigravity`** inside a **single Windows background process**.

**Project AGYstorm** is the lightweight, **CPU-only / Low-spec** sibling edition built for older PCs (target profile: *Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3, Windows 10*).

### Repository Layout
| Folder | Description |
|---|---|
| `agy/` | Full **Project AGY** edition (CUDA/RTX Whisper `large-v3` + GigaAM wake, **Silero TTS v5 `baya`**, `Low → Xhigh` escalation, Black `#050507` + Signal Red `#E61C1D`). |
| `agystorm/` | Lite **Project AGYstorm** edition (CPU-only **GigaAM v3 int8** 3 threads, **Piper Irina** offline TTS, **`Low`-only / zero `xhigh`**, 20 FPS overlay, Black + Red + Purple `#7A14FF`). |
| `android/` | Unified **AgyPhone 2.1.3** (`versionCode=12`) Kotlin/Jetpack Compose client shared by **both** editions — 3 modes (**`Antigravity` / `AgyQuickTask` / `AgyDive`**), **RU / EN** language switch, **`AGY` / `AGYstorm`** theme switcher, 3 launcher icons (`Default` / `Fancy` / `AGYstorm`), and custom assistant name sync. |
| `pulse-console/` | Optional Antigravity sidecar UI plugin for live activity, log, and diff monitoring. |
| `docs/assets/` | Clean Control Center screenshots (EN / RU) and launcher icon previews. |

> **Note:** ML model weights (`models/`), runtime data (`data/`), signing keys (`*.jks`, `keystore.properties`), prebuilt APKs, and release archives are intentionally excluded from Git. Prebuilt signed `AgyPhone.apk` binaries are attached to [GitHub Releases](../../releases).

### AGY vs AGYstorm
| Feature | Project AGY | Project AGYstorm |
|---|---|---|
| Target hardware | Modern PC / RTX GPU (CUDA) | Weak PC / old GPU (i5-2500K, GTX 560 1 GB, CPU-only) |
| STT engine | `GigaAM v3 int8` wake + `Whisper large-v3` (`cuda/float16`) rescue & commands | `GigaAM v3 int8` ONNX only (`0 MB VRAM`, `3` CPU threads) |
| Denoiser / VAD | `Silero VAD` + `GTCRN` denoiser | `Silero VAD` (`0.6 MB`), denoiser off by default |
| Default TTS | **Silero TTS v5 (`baya`)**, `48 kHz` offline CPU (`~350 ms` warm) | **Piper Irina (`ru_RU-irina-medium`)**, `22 kHz` offline CPU (`~84 ms` warm) |
| Model routing | `gemini-helium-low` → fallback `gemini-helium-xhigh` | **`gemini-helium-low` only** (`xhigh` completely stripped) |
| Overlay & capture | Red `#E61C1D`, `60 FPS`, `800×450` / `1280×720` dense | Purple `#7A14FF`, `20 FPS`, `640×360` turbo / `960px` dense, no blur |
| Shared mobile app | **AgyPhone 2.1.3** (`RU / EN`, `AGY` / `AGYstorm` theme) | **AgyPhone 2.1.3** (same APK) |

### Key Capabilities
- **Customizable Voice Assistant (default: `Nevada`):** Hot-rename to any name from the Control Center or `AgyPhone` (Russian declensions + fuzzy wake match, automatic ACP session reset so the LLM adopts the new name immediately, default `Невада` disabled while renamed).
- **`AgyQuickTask` (formerly `Nevada Silent`):** Quiet PC execution mode with zero speaker/chime output on the desktop; can delegate visual steps to `AgyDive` (`PHONE → AGYQUICKTASK → AGYDIVE`).
- **Clean Control Center (`http://127.0.0.1:8765/`):** Minimalist black/red (or `#7A14FF` purple) dashboard with instant **`RU | EN`** language switch, 3 mode cards (**`Antigravity` / `AgyQuickTask` / `AgyDive`**), unified chat, settings, QR pairing, AgyDive preview, timers, health, and logs.
- **AgyDive (Computer Use):** Visual desktop automation inspired by OpenAI Skydive, hidden HUD at idle, persistent `WATCH` mode for multi-stage games/quests, session MP4/GIF timelapses.
- **AgyPhone 2.1.3 (Mobile Bridge):** QR pairing (`projectagy://pair`), real incoming/outgoing AI voice calls, remote chat & PC control, **`RU / EN`** UI, **3 clean modes (`Antigravity` / `AgyQuickTask` / `AgyDive`)**, custom assistant name field, and live actor chain display.
- **24 MCP Tools (`mcp/project_agy_mcp.py`):**
  - Calls & messaging: `phone_status`, `phone_message`, `phone_ask`, `phone_call`, `phone_schedule_call`, `phone_background_task`, `phone_history`
  - PC control: `pc_play_youtube`, `pc_media_control`, `pc_window_control`, `pc_screenshot`, `pc_mouse`, `pc_keyboard`, `pc_clipboard`, `pc_app`, `pc_shell`, **`pc_run_admin`** (official Windows UAC elevation)
  - Orchestration: `agy_status`, `agy_switch_mode`, `nevada_command`, `agydive_task`, `agy_timer`, **`tester`** (silent live-UI AgyDive QA), **`check-limit`** (`5h` pacing: `quality >=10%`, `economy 5–9.9%`, `minimal <5%` with per-action watch at `<=15%` and stop in `minimal`).

### Quick Start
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

<a name="third-party-licenses--commercial-use"></a>
## Third-Party Licenses & Commercial Use

This repository's own source code (`agy/`, `agystorm/`, `android/`, `pulse-console/`) is licensed under the **[MIT License](LICENSE)**.  
However, **external models, CLIs, and cloud services have their own separate licenses and Terms of Service** — verify them before commercial redistribution:

| Component | License / Terms | Commercial Use Note |
|---|---|---|
| **Project AGY / AGYstorm / AgyPhone source** | MIT | Permitted (own code). |
| **`GigaAM v3`** (STT) | MIT | Permitted. |
| **`Google Antigravity` (`agy.exe`, ACP, MCP)** | Google Antigravity Terms | Permitted only with the **user's own account** over official interfaces (`agy acp --stdio`, `agy -p`, MCP). Do **not** redistribute `agy.exe`, extract OAuth tokens, proxy consumer quotas, or pool/resell accounts. |
| **`Silero TTS v5_ru`** (`v5_ru.pt`) | **CC BY-NC 4.0** | **Non-commercial only.** Do not bundle in paid/commercial products without a separate license from Silero. |
| **`Piper ru_RU-irina-medium`** | Engine: MIT / Model card: **`Unknown`** (RHVoice-derived) | Ambiguous for commercial use; consider explicitly permissive voices (`ru_RU-dmitri-medium` CC0, `ru_RU-natasha-medium` CC BY 4.0) or Windows SAPI. |
| **`edge-tts`** / Edge Read Aloud | Library: LGPL/GPL / Service: Microsoft Consumer ToS | Microsoft Edge consumer Read Aloud is personal/non-commercial; use **Azure AI Speech** for commercial TTS. |

---

<a name="русский"></a>
## Русский

**Project AGY** объединяет в **одном локальном процессе Windows**:
- настраиваемого **голосового ассистента** (имя по умолчанию — **`Nevada`**, можно сменить на любое без перезапуска);
- **`AgyQuickTask`** — тихий режим быстрых задач на ПК (бывший `Nevada Silent`);
- **`AgyDive`** — визуальный Computer Use агент (аналог OpenAI Skydive) со скрытым в простое оверлеем;
- **`AgyPhone 2.1.3`** — Android-приложение с QR-привязкой, языком **`RU / EN`**, 3 режимами (**`Antigravity` / `AgyQuickTask` / `AgyDive`**) и **настоящими входящими голосовыми звонками**;
- **MCP-сервер на 24 инструмента** для Antigravity (`tester`, `check-limit`, `pc_run_admin` и др.).

**Project AGYstorm** — облегчённая **CPU-only** версия для слабых ПК (ориентир: *Intel Core i5-2500K, GTX 560 1 ГБ, 12 ГБ DDR3, Windows 10*).

### Что нового в 2.1.3
- **Смена имени ассистента на лету:** `Nevada` — теперь только имя по умолчанию; при смене имени (из веб-панели или `AgyPhone`) обновляются wake-word с русскими падежами, `hotwords` Whisper, трей, бейджи и выполняется сброс ACP-сессии, чтобы нейронка сразу знала новое имя и не называла себя «Невадой».
- **`Nevada Silent` → `AgyQuickTask`:** во всех интерфейсах, цепочках (`PHONE → AGYQUICKTASK → AGYDIVE`), трее, оверлее и `AgyPhone` (обычный нетихий режим `Nevada` убран с телефона).
- **Чистая веб-панель `http://127.0.0.1:8765/` + `RU / EN`:** убрано лишнее, 3 карточки режимов (`Antigravity` / `AgyQuickTask` / `AgyDive`), мгновенное переключение **RU / EN** в шапке.
- **`AgyPhone 2.1.3` (`code 12`):** добавлен английский язык **`RU / EN`**, оставлены 3 режима без приписки «тихий», синхронизация имени ассистента, красный акцент `AgyDive` (`#E61C1D`).

### Структура репозитория
- `agy/` — основная версия **Project AGY** (CUDA/RTX `Whisper large-v3` + `GigaAM`, `Silero TTS v5 baya`, `Low → Xhigh`, чёрный + красный `#E61C1D`).
- `agystorm/` — лёгкая версия **Project AGYstorm** (только CPU `GigaAM v3 int8`, `Piper Irina` оффлайн, только `Low` без `xhigh`, оверлей 20 FPS, чёрный + красный + `#7A14FF`).
- `android/` — исходники единого клиента **AgyPhone 2.1.3** (`code 12`).
- `pulse-console/` — опциональная боковая панель мониторинга активности, логов и diff-ов Antigravity.

> **Важно:** веса моделей (`models/`), пользовательские данные (`data/`), ключи подписи (`*.jks`, `keystore.properties`) и zip-архивы в Git не хранятся. Подписанный `AgyPhone.apk` прикладывается к [GitHub Releases](../../releases).

### Быстрый старт и обновление
1. **Windows 10/11 (x64)**, **Python 3.11–3.15**, **Git**.
2. Установите официальный `agy.exe` и выполните вход:
   ```powershell
   powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
   agy login
   ```
3. Поставьте зависимости: `agy/requirements.txt` (для `AGY`) или `agystorm/requirements-storm.txt` (для `AGYstorm`, без `torch`, CUDA и `edge-tts`).
4. При обновлении сохраните `data/config.json`, `data/personal_vocab.json`, `data/history.json`, `data/tasks.json`.
5. Запуск: `Start Project AGY.vbs` или `Start Project AGYstorm.vbs` (панель управления: `http://127.0.0.1:8765`).
6. Подключите `mcp/project_agy_mcp.py` в `%USERPROFILE%\.gemini\config\mcp_config.json` и перезапустите Antigravity.

### Лицензия и сторонние компоненты
Исходный код этого репозитория распространяется по лицензии [MIT](LICENSE). **Внешние модели и сервисы имеют свои лицензии:** `Silero TTS v5_ru` — строго **CC BY-NC 4.0** (некоммерческая), модель `Piper ru_RU-irina-medium` помечена как `Unknown` (на базе RHVoice), а потребительский сервис Microsoft Edge (`edge-tts`) не предназначен для коммерческого использования. Подробная таблица приведена выше в разделе [Third-Party Licenses & Commercial Use](#third-party-licenses--commercial-use).
