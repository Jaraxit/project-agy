# Project AGY & Project AGYstorm

> **Unofficial open-source project.** Not affiliated with or endorsed by Google or OpenAI.  
> **Неофициальный open-source проект.** Не связан с Google или OpenAI.

**Jump to / Перейти:** [AgyHub](#agyhub) · [AgyPhone](#agyphone) · [AgyQuickTask](#agyquicktask) · [AgyDive](#agydive) · [AgyConsole](#agyconsole) · [AGY vs AGYstorm](#agy-vs-agystorm) · [35 MCP Tools](#mcp-tools) · [Quick Start](#quick-start) · [Third-Party Licenses](#third-party-licenses--commercial-use) · [Changelog](CHANGELOG.md) · [MIT License](LICENSE)

**Project AGY** unifies a customizable local voice assistant (default name **`Nevada`**), a silent PC task mode (**`AgyQuickTask`**), a visual computer-use agent (**`AgyDive`**), a bidirectional Android phone bridge (**`AgyPhone 2.2.5`**), the **`AgyHub`** modular web console (`http://127.0.0.1:8765/`), an optional real-time diff/swarm console (**`AgyConsole`**), and a **35-tool MCP server** for **`Antigravity`** inside one Windows codebase.

**Project AGYstorm** is the built-in lightweight **CPU-only / Low-spec** edition (`--edition agystorm`, target profile: *Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3, Windows 10*).

<p align="center">
  <img src="docs/assets/agyhub-en.png" alt="AgyHub (EN)" width="49%" />
  <img src="docs/assets/agyhub-ru.png" alt="AgyHub (RU)" width="49%" />
</p>

> *All screenshots and animated GIF demos below are rendered inside isolated sandbox environments with zero real personal data.*  
> *Все скриншоты и GIF-демонстрации ниже сняты в изолированных песочных окружениях без реальных пользовательских данных.*

---

<a name="agyhub"></a>
## AgyHub

<p align="center">
  <img src="docs/assets/agyhub-modules.png" alt="AgyHub Modules & 35 MCP Tools" width="88%" />
</p>

**EN:** Unified modular web console running locally at **`http://127.0.0.1:8765/`** (formerly `Control Center`).
- **Live Hub Overview:** 4-card KPI strip (`AgyPhone`, `Modules 4/4`, `MCP Tools 35/35`, `Queue · Timers`), active mode cards (`Antigravity` / `AgyQuickTask` / `AgyDive`), chat with clear-history icon, live activity feed, toast notifications, and **RU / EN** switcher.
- **Modular Subsystems & Per-Tool MCP Toggles:** toggle **`AgyDive`**, **`AgyPhone`**, **`AgyQuickTask`**, **`AgyConsole`**, or any of the **35 MCP tools** (`PHONE`, `PC`, `CORE`, `POWER`) live with search and `All ON / All OFF` — persisted in `data/config.json`, enforced immediately by the MCP gate, and synced in real time to **`AgyPhone`**.
- **Themes & Remote Access:** obsidian-black & red `#E61C1D` (**AGY**) or purple `#7A14FF` (**AGYstorm**), reduced-effects mode, on-demand speech model downloader, and 1-click **Cloudflare Tunnel**.

**RU:** Единая модульная веб-панель **`http://127.0.0.1:8765/`** (бывший `Control Center`): KPI-полоса состояния, карточки режимов, чат с кнопкой очистки истории, живой фид активности, язык **RU / EN**, переключение **4 подсистем** (`AgyDive`, `AgyPhone`, `AgyQuickTask`, `AgyConsole`) и каждого из **35 MCP-инструментов** с поиском и мгновенной синхронизацией с **`AgyPhone`**, плюс загрузка моделей речи и **Cloudflare Tunnel** в 1 клик.

---

<a name="agyphone"></a>
## AgyPhone

<p align="center">
  <img src="docs/assets/demo-agyphone.gif" alt="AgyPhone Animated Demo" width="88%" />
</p>
<p align="center">
  <img src="docs/assets/icon-default.png" alt="Default Icon" width="60" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-fancy.png" alt="Fancy Icon" width="60" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-storm.png" alt="AGYstorm Icon" width="60" />
</p>

**EN:** Unified Kotlin / Jetpack Compose Android companion (**`AgyPhone 2.2.5`**, `versionCode=19`) shared by both **AGY** and **AGYstorm**.
- **Modular sync with `AgyHub`:** disabling **`AgyDive`**, **`AgyQuickTask`**, or **`AgyPhone`** in **`AgyHub → Modules`** hides the corresponding mode buttons/messages in real time and pauses incoming calls when `AgyPhone` is off.
- **1-tap Clear History icon:** top-bar `DeleteSweep` icon clears chat messages and call records on both phone and PC (with RU/EN confirmation dialog).
- **Full-screen incoming AI calls** on Android 12–16 (fixed Android 14–16 crash, `Accept / Decline`, lock-screen wakeup) + guaranteed urgent chat message on declined/missed calls.
- **3 clean modes** (`Antigravity`, `AgyQuickTask`, `AgyDive`), **RU / EN** UI switcher, **9 offline voices** (RU/EN, female & male), and custom assistant name sync.
- **1-click in-app APK updater** (`GET /api/apk/info` + `FileProvider` + `SHA-256` verification) — works over LAN, VPN, or **Cloudflare Tunnel**.
- **Themes & Icons:** `AGY` (`#E61C1D`) or `AGYstorm` (`#7A14FF`), 3 launcher icons (`Default`, `Fancy`, `AGYstorm`).

**RU:** Единый Android-клиент (**`AgyPhone 2.2.5`**, `code 19`) для **AGY** и **AGYstorm**: модульная синхронизация с **`AgyHub`**, иконка очистки чатов и звонков, полноэкранные входящие ИИ-звонки (в т. ч. оверлей на разблокированном Android 14–16 при включённом «Поверх других приложений», авто-сообщение при сбросе/пропуске), 3 режима (`Antigravity` / `AgyQuickTask` / `AgyDive`), язык **RU / EN**, 9 оффлайн-голосов, доступ вне дома через **Cloudflare Tunnel** и встроенная проверка/установка обновлений APK с проверкой `SHA-256`.

<details>
<summary>Static preview / Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agyphone.png" alt="AgyPhone Preview" width="82%" /></p>
</details>

---

<a name="agyquicktask"></a>
## AgyQuickTask

<p align="center">
  <img src="docs/assets/demo-agyquicktask.gif" alt="AgyQuickTask Animated Demo" width="88%" />
</p>

**EN:** Fast local voice assistant & zero-speaker quiet PC task mode (formerly `Nevada Silent`; **`Nevada`** is now only the default customizable wake name).
- **Hot-renameable identity:** change the assistant name on the fly — updates Russian case/declension wake-word matching, Whisper `hotwords`, tray, badges, and resets the ACP session immediately.
- **Fast wake reaction (`~340 ms`):** `wake_end_silence_ms = 340.0` with full `950 ms` pause tolerance once listening.
- **Silent PC pipeline:** executes PowerShell/Win32 actions, media control, window placement, and timers with **0 dB speaker output**, delegating visual steps cleanly to **`AgyDive`** (`PHONE → AGYQUICKTASK → AGYDIVE`).
- **9 offline voices:** `Silero TTS v5` (`baya`, `kseniya`, `xenia`, `aidar`, `eugene`) + `Piper` (`ru_RU-irina-medium`, `ru_RU-dmitri-medium`, `en_US-amy-medium`, `en_US-ryan-medium`) with automatic English routing and gender-neutral phrasing.

**RU:** Быстрый голосовой ассистент и тихий режим задач на ПК (бывший `Nevada Silent`; **`Nevada`** — теперь только имя по умолчанию). Поддерживает смену имени на лету (со сбросом ACP-сессии), быстрый отклик на wake word (`~340 мс`), выполнение поручений без звука на колонках, делегирование визуальных шагов в **`AgyDive`** и **9 оффлайн-голосов** (RU/EN, женские и мужские).

<details>
<summary>Static preview / Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agyquicktask.png" alt="AgyQuickTask Preview" width="82%" /></p>
</details>

---

<a name="agydive"></a>
## AgyDive

<p align="center">
  <img src="docs/assets/demo-agydive.gif" alt="AgyDive Animated Demo" width="88%" />
</p>

**EN:** Visual desktop Computer Use agent inspired by OpenAI Skydive, integrated directly into the same process with a transparent click-through overlay.
- **Hidden when idle:** zero permanent overlay clutter — appears only while executing visual tasks (or silently during Antigravity QA via the **`tester`** MCP tool).
- **Rich visual feedback:** themed cursor (`#E61C1D` red in AGY, `#7A14FF` purple in AGYstorm), click ripples, thought bubbles, compact floating HUD with live actor chain & step latency, plus MP4/GIF session timelapses.
- **`WATCH` mode:** stays active across multi-stage tasks, games, and loading screens without prematurely exiting.
- **Fast model routing:** defaults to `gemini-helium-low` (`Low`-only with zero `xhigh` in **AGYstorm**; optional `xhigh` escalation in full **AGY**).

**RU:** Визуальный агент Computer Use (аналог OpenAI Skydive) с прозрачным оверлеем, который полностью скрыт в простое. Показывает курсор, подсветку кликов, мысли и компактный HUD (`#E61C1D` красный в AGY / `#7A14FF` фиолетовый и строго `Low` в AGYstorm), поддерживает режим **`WATCH`** для многоэтапных задач, запись таймлапсов и тихое тестирование интерфейса через MCP-инструмент **`tester`**.

<details>
<summary>Static preview / Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agydive.png" alt="AgyDive Preview" width="82%" /></p>
</details>

---

<a name="agyconsole"></a>
## AgyConsole

<p align="center">
  <img src="docs/assets/demo-agyconsole.gif" alt="AgyConsole Animated Demo (Built-in Swarm DEMO Mode)" width="90%" />
</p>

**EN:** Optional read-only sidecar terminal UI plugin for **Antigravity** (formerly `Pulse Console`) streaming live code diffs, shell commands, and multi-agent activity.
- **Live typewriter diff & command stream:** `+ / -` tinted code changes, exit codes, `L/s` and estimated `t/s` telemetry, and a real-time velocity sparkline.
- **Up to 12-pane Swarm matrix:** `AUTO`, `ACT`, `SOLO`, `12×`, and `ALL` layouts with a scrolling **SWARM BOARD** `@mention` ticker.
- **Themes & standalone mode:** cycle CRT terminal themes (`PHOS`, `AMBR`, `CYBR`, `HOST`), optional scanlines/SFX, and built-in **`DEMO`** mode (shown above — zero real logs). Run in the Antigravity side pane or on a second monitor via `node standalone.mjs --port 7799`.

**RU:** Опциональный read-only UI-плагин (Sidecar) для **Antigravity** (бывший `Pulse Console`). В реальном времени показывает живой построчный diff (`+ / -`), команды терминала, спарклайн скорости (`L/s`, `t/s`), матрицу до **12 мини-консолей** для `/swarm` с бегущей строкой доски роя, CRT-темы и встроенный режим **`DEMO`**. Открывается в боковой панели IDE или на втором мониторе (`node standalone.mjs --port 7799`).

<details>
<summary>Static preview / Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agyconsole.png" alt="AgyConsole Preview" width="85%" /></p>
</details>

---

<a name="agy-vs-agystorm"></a>
## AGY vs AGYstorm

Both editions run from the **same unified `agy/` codebase** (`Start Project AGY.vbs` vs `Start Project AGYstorm.vbs --edition agystorm`).

| Feature | Project AGY | Project AGYstorm |
|---|---|---|
| Target hardware | Modern PC / RTX GPU (CUDA) | Weak PC / old GPU (i5-2500K, GTX 560 1 GB, CPU-only) |
| STT engine | `GigaAM v3 int8` wake + `Whisper large-v3` (`cuda/float16`) rescue & commands | `GigaAM v3 int8` ONNX only (`0 MB VRAM`, `3` CPU threads) |
| Denoiser / VAD | `Silero VAD` + `GTCRN` denoiser | `Silero VAD` (`0.6 MB`), denoiser off by default |
| Offline TTS | **Silero TTS v5** (`baya`, `kseniya`, `xenia`, `aidar`, `eugene`) + **Piper** RU/EN (`irina`, `dmitri`, `amy`, `ryan`) | **Piper Irina (`ru_RU-irina-medium`)**, `22 kHz` offline CPU (`~84 ms` warm) |
| Model routing | `gemini-helium-low` → fallback `gemini-helium-xhigh` | **`gemini-helium-low` only** (`xhigh` completely disabled) |
| Overlay & capture | Red `#E61C1D`, `60 FPS`, `800×450` / `1280×720` dense | Purple `#7A14FF`, `20 FPS`, `640×360` turbo / `960px` dense, no blur |
| Shared mobile app | **AgyPhone 2.2.5** (`code 19`, modular sync, clear icon, in-app updates, RU/EN) | **AgyPhone 2.2.5** (same APK) |

---

<a name="mcp-tools"></a>
## All 35 MCP Tools (`agy/mcp/project_agy_mcp.py`)

Why Project AGY turns **Antigravity** into a full desktop co-pilot — every single MCP tool exposed to the agent (all 35 documented individually):

### Calls, Phone & User Communication (7)
| Tool | Who uses it | What it does (EN / RU) |
|---|---|---|
| `phone_status` | Antigravity | Check whether `AgyPhone` is online, queued tasks, and active calls. / Проверка статуса телефона, очереди и звонка. |
| `phone_message` | Antigravity | Send a short status, link, code, or report to `AgyPhone` chat. / Отправить короткий статус или отчёт в чат телефона. |
| `phone_ask` | Antigravity | Ask a non-urgent question with notification-shade reply. / Несрочный вопрос с ответом из шторки уведомлений. |
| `phone_call` | Antigravity | Initiate a real full-screen AI voice call (non-blocking `continue_conversation=true`, queues if offline). / Реальный входящий ИИ-звонок (с очередью если оффлайн). |
| `phone_schedule_call` | Antigravity | Schedule a phone call after N seconds/minutes. / Запланировать звонок через заданное время. |
| `phone_background_task` | Antigravity | Run a task in background and call the user when done. / Выполнить задачу в фоне и позвонить по завершении. |
| `phone_history` | Antigravity | Read recent chat messages and voice call transcripts. / Прочитать историю сообщений и расшифровок звонков. |

### Direct PC Control & UAC Elevation (10)
| Tool | Who uses it | What it does (EN / RU) |
|---|---|---|
| `pc_play_youtube` | Antigravity / QuickTask | Search and play a video or track on YouTube. / Поиск и воспроизведение видео/музыки на YouTube. |
| `pc_media_control` | Antigravity / QuickTask | System volume, per-app mixer, mute, play/pause/next/prev. / Громкость, микшер приложений и медиа-кнопки. |
| `pc_window_control` | Antigravity / QuickTask | List, focus, minimize, maximize, restore, close, move/resize windows. / Управление окнами Windows. |
| `pc_screenshot` | Antigravity / AgyDive | Capture desktop screenshot (PNG + cursor position). / Реальный снимок экрана Windows. |
| `pc_mouse` | Antigravity / AgyDive | Move, click, double/triple click, drag, scroll. / Точное управление мышью (вкл. `WM_LBUTTONDBLCLK`). |
| `pc_keyboard` | Antigravity / AgyDive | Unicode typing (RU/EN/UA), hotkeys, key holds. / Ввод текста в любой раскладке и горячие клавиши. |
| `pc_clipboard` | Antigravity / QuickTask | Get, set, or clear Windows clipboard (UTF-8). / Чтение, запись и очистка буфера обмена. |
| `pc_app` | Antigravity / QuickTask | Open apps/files/URLs, list processes, terminate PID. / Запуск программ/ссылок и управление процессами. |
| `pc_shell` | Antigravity / QuickTask | Run PowerShell in the user's desktop session. / Выполнение PowerShell в сессии рабочего стола. |
| `pc_run_admin` | Antigravity | Run an elevated command through the official Windows UAC prompt (never bypasses UAC). / Команды от админа через штатный UAC. |

### Orchestration, QA & Pacing (7)
| Tool | Who uses it | What it does (EN / RU) |
|---|---|---|
| `agy_status` | Antigravity | Full health snapshot: identity chain, voice, `AgyDive`, bridge, timers. / Полный статус всех подсистем. |
| `agy_switch_mode` | Antigravity | Switch active mode (`antigravity` / `agyquicktask` / `agydive`) and silent state. / Переключение активного режима и тишины. |
| `nevada_command` | Antigravity | Delegate a quick system/voice task to `AgyQuickTask` (supports `silent=true`). / Делегирование быстрых задач в `AgyQuickTask`. |
| `agydive_task` | Antigravity | Delegate visual desktop automation (`auto` or `guide`) to `AgyDive`. / Визуальная автоматизация экрана через `AgyDive`. |
| `agy_timer` | Antigravity / QuickTask | Set a timer with optional callback phone call on completion. / Таймер с уведомлением или звонком. |
| `tester` | Antigravity | Silent `AgyDive` QA mode for testing live GUIs/settings during dev (`run`, `start`, `screenshot`, `answer`, `stop`). / Тихое живое тестирование UI при разработке. |
| `check-limit` | Antigravity | Official `agy usage --json` pacing (`quality >=10%`, `economy 5–9.9%`, `minimal <5%`, per-action watch at `<=15%`). / Контроль 5-часового и недельного лимита. |

### Power Tools: UIA, OCR, Diagnostics, Memory & Rollback (11 NEW)
| Tool | Who uses it | What it does (EN / RU) |
|---|---|---|
| `ui_tree` | AgyDive / tester / Antigravity | Inspect exact Windows UI Automation tree (names, types, Toggle/Value state, center coords) — **0 vision tokens**. / Точное дерево кнопок и полей Windows UIA. |
| `ui_action` | AgyDive / tester / Antigravity | Exact UIA `click` / `toggle` / `set_value` / `focus` by name or `AutomationId` (Win32 click fallback). / Точное нажатие/переключение/ввод вместо слепых координат. |
| `screen_wait_change` | AgyDive / QuickTask | Locally block until screen/region pixels change (builds, renders, dialogs, game quests) — **0 LLM polling tokens**. / Бесплатное ожидание изменений на экране. |
| `pc_ocr` | AgyDive / QuickTask / Antigravity | Built-in Windows WinRT OCR (`ru` + `en-GB`) returning text + line bounding boxes — **0 LLM tokens**. / Локальный OCR экрана и ошибок без нейросети. |
| `service_ctl` | Antigravity / QuickTask | Detached launch outside Job Objects (`start_detached`), `stop`, `status`, `wait_health`, `tail_log`. / Надёжный запуск фоновых серверов, health-check и хвост логов. |
| `system_diag` | Antigravity / QuickTask | One-shot PC diagnostics: CPU%, RAM, GPU/VRAM, disk free GB, top RAM processes, and listening TCP ports. / Диагностика железа, дисков, процессов и портов. |
| `active_context` | Antigravity / QuickTask / AgyDive | Structured context: active window title/PID/rect, clipboard kind/preview, and 5 newest `Downloads` files. / Активное окно, буфер обмена и свежие загрузки. |
| `pc_toast` | Antigravity / QuickTask | Silent native Windows 10/11 Toast notification (`0 dB`, no call/speaker spam). / Тихое системное уведомление Windows. |
| `voice_speak` | Antigravity | Speak a short phrase via chosen offline voice (`Silero v5` / `Piper`) — **used sparingly, only when requested or essential**. / Озвучка короткой фразы (только по необходимости). |
| `shared_memory` | All 3 agents | Persistent UTF-8 JSON memory (`set` / `get` / `search` / `list` / `delete`) shared by `Antigravity`, `AgyQuickTask`, and `AgyDive`. / Общая память фактов и предпочтений. |
| `pc_checkpoint` | AgyDive / QuickTask / Antigravity | Save/restore clipboard text, visible window positions, and backup copies of config files before risky edits. / Точка отката окон, буфера и конфигов. |

---

## Repository Layout
| Folder | Description |
|---|---|
| `agy/` | **Unified codebase** for both **Project AGY** and **Project AGYstorm** (`--edition agystorm`). |
| `android/` | Unified **AgyPhone 2.2.5** (`versionCode=19`) Kotlin / Jetpack Compose client. |
| `agy-console/` | Optional **AgyConsole** (formerly `Pulse Console`) sidecar UI plugin. |
| `docs/assets/` | Isolated sandbox screenshots, animated GIF demos, and launcher icon previews. |

> **Note:** ML model weights (`models/`), runtime data (`data/`), signing keys (`*.jks`, `keystore.properties`), prebuilt APKs, and release archives are excluded from Git. Signed `AgyPhone.apk` binaries are attached to [GitHub Releases](../../releases).

---

<a name="quick-start"></a>
## Quick Start / Быстрый старт

1. Windows 10/11 (64-bit), Python `3.11–3.15`, Git.
2. Install the official Antigravity CLI (`agy.exe`) and sign in:
   ```powershell
   powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
   agy login
   ```
3. Install Python dependencies inside `agy/`:
   - Full edition: `pip install -r requirements.txt` (includes `torch`, `omegaconf`, `scipy` for Silero TTS v5)
   - Lite edition: `pip install -r requirements-storm.txt` (CPU-only, no `torch`, no CUDA)
4. Download speech models on demand from **`AgyHub` (`http://127.0.0.1:8765/`) → Settings → Speech Models** (`all_core` / `all_en`, keeping release zips ~13.6 MB).
5. Launch via `Start Project AGY.vbs` or `Start Project AGYstorm.vbs` (`--edition agystorm`). For remote access outside home Wi-Fi, click **Start Cloudflare Tunnel** in the **Phone** tab.
6. Register `mcp/project_agy_mcp.py` in `%USERPROFILE%\.gemini\config\mcp_config.json` and restart Antigravity so all 35 MCP tools load.
7. *(Optional)* Build `AgyPhone` locally with JDK 17/21 + Gradle 9.2+: `cd android && gradle assembleRelease --no-daemon`.

---

<a name="third-party-licenses--commercial-use"></a>
## Third-Party Licenses & Commercial Use

This repository's own source code (`agy/`, `android/`, `agy-console/`) is licensed under the **[MIT License](LICENSE)**.  
External models, CLIs, and services carry their own separate licenses and Terms of Service:

| Component | License / Terms | Commercial Use Note |
|---|---|---|
| **Project AGY / AGYstorm / AgyPhone / AgyConsole source** | MIT | Permitted (own code). |
| **`GigaAM v3`** (STT) | MIT | Permitted. |
| **`Google Antigravity` (`agy.exe`, ACP, MCP)** | Google Antigravity Terms | Permitted only with the **user's own account** over official interfaces (`agy acp --stdio`, `agy -p`, MCP). Do **not** redistribute `agy.exe`, extract OAuth tokens, proxy quotas, or resell accounts. |
| **`Silero TTS v5_ru`** (`v5_ru.pt`) | **CC BY-NC 4.0** | **Non-commercial only.** Do not bundle in paid/commercial products without a separate license from Silero. |
| **`Piper ru_RU-irina-medium`** | Engine: MIT / Model card: **`Unknown`** (RHVoice-derived) | Ambiguous for commercial use; consider permissive voices (`ru_RU-dmitri-medium` CC0, `ru_RU-natasha-medium` CC BY 4.0) or Windows SAPI. |
