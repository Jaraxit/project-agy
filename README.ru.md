<div align="center">

<img src="docs/assets/icon-default.png" width="92" alt="Логотип Project AGY" />

# Project AGY

**Расширьте возможности Google Antigravity — дайте агенту управление приложениями, ставьте задачи голосом и получайте ответы на Android.**

**[English](README.md) | Русский**

[![Version](https://img.shields.io/badge/version-v2.4.7.3-E61C1D?style=for-the-badge)](https://github.com/Jaraxit/project-agy/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)](LICENSE)
[![MCP Tools](https://img.shields.io/badge/MCP-52%20Tools-F59E0B?style=for-the-badge)](#модульность)
[![CI](https://github.com/Jaraxit/project-agy/actions/workflows/ci.yml/badge.svg?style=for-the-badge)](https://github.com/Jaraxit/project-agy/actions/workflows/ci.yml)

[Что Project AGY добавляет к Antigravity](#что-project-agy-добавляет-к-antigravity) · [Сравнение модулей](#сравнение-модулей) · [Установка](#быстрая-установка) · [Модульность](#модульность) · [Автообновление](#автообновление) · [Бенчмарки](#бенчмарки) · [Для инженеров](#для-инженеров-и-разработчиков)

</div>

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-jaraxit-project-agy-1183be98/badge.svg)](https://www.tensorblock.co/mcp/servers/github-jaraxit-project-agy-1183be98)

## Что Project AGY добавляет к Antigravity

**Project AGY** связывает Antigravity CLI (`agy.exe`) с приложениями на компьютере и телефоном. Вы по-прежнему ставите задачу Antigravity и сами выбираете, какие инструменты дать агенту и как с ним общаться.

Например, после правки интерфейса можно попросить Antigravity проверить результат прямо в запущенном приложении:

> Открой настройки, включи тёмную тему и заново открой настройки. Проверь, что тема сохранилась и все надписи хорошо читаются. Пришли результат на телефон.

**AgyDive** может пройти этот сценарий мышью и клавиатурой и проверить результат на экране. В **AgyConsole** видно, как агент меняет код. Если подключить **AgyPhone**, ответить агенту можно прямо из уведомления на Android.

| Что вы хотите сделать | Какой модуль включить |
| --- | --- |
| Проверить изменения интерфейса в работающем приложении | **AgyDive** |
| Дать Antigravity голосовую команду или написать короткий запрос, не переключая окно | **AgyQuickTask / Nevada** |
| Получать отчёты, принимать звонки и отвечать с Android | **AgyPhone** |
| Следить за изменениями кода и фоновыми задачами внутри Antigravity | **AgyConsole** |
| Следить за обсуждением на GitHub или продолжить долгую задачу после перезапуска | **AgyScout** |

Для проверки интерфейса можно начать с одного **AgyDive**. В панели **AgyHub** вы выбираете модули, включаете отдельные инструменты MCP и редактируете инструкции для Antigravity.

> [!NOTE]
> **AgyScout** и периодические снимки экрана по умолчанию выключены. Scout спрашивает разрешение перед передачей задачи в Antigravity. Для новых долгих задач можно заранее [разрешить работу во время простоя](agy/SCOUT.md). В этом режиме Scout ждёт пять минут без ввода и прерывает выполнение, когда вы возвращаетесь.

## Быстрая установка

**Для запуска** нужны Windows 10 или 11 и аккаунт Antigravity для работы с агентом. При установке выберите Project AGY или облегчённую редакцию AGYstorm для работы на CPU.

### Подключение Antigravity CLI (`agy.exe`)

Для работы агента нужен **Antigravity CLI**. Если вы уже им пользуетесь, проверьте доступные модели командой `agy models` и переходите к установке Project AGY. Распознавание речи и активация по ключевому слову работают локально и без CLI.

1. **Установите Antigravity CLI** (PowerShell):
   ```powershell
   irm https://antigravity.google/cli/install.ps1 | iex
   ```
2. **Войдите в свой аккаунт:**
   ```powershell
   agy login
   ```
3. **Проверьте подключение и список доступных моделей:**
   ```powershell
   agy models
   ```
4. **Путь к `agy.exe` (находится автоматически):** Project AGY ищет `agy` / `agy.exe` в `PATH` и по пути `%LOCALAPPDATA%\agy\bin\agy.exe`. Если CLI установлен в другую папку, укажите путь в `agyPath` (`data/config.json`) или в переменной окружения `PROJECT_AGY_AGY_PATH`.

> После установки `agy.exe` перезапустите терминал и Project AGY, чтобы обновился `PATH`.

### Установка Project AGY

Выберите один из двух способов установки.

#### Способ A — Консольный установщик PowerShell (одной строкой)

```powershell
irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
```

Автоматически проверяет/ставит Python `3.10–3.13` через `winget`, скачивает последний релиз, создаёт `.venv`, загружает **TinyASR (~38 МБ)** и TTS-голос, регистрирует **52 MCP-инструмента** (с резервной копией `.bak`), устанавливает `AgyConsole`, оставляет **`AgyScout` выключенным по умолчанию** и создаёт ярлыки на Рабочем столе и в меню «Пуск».

#### Способ B — Мастер установки Windows

Скачайте [ZIP для Windows](https://github.com/Jaraxit/project-agy/releases/download/v2.4.7.3/Project-AGY-Windows-2.4.7.3.zip), распакуйте в отдельную папку и запустите **`Install Project AGY.bat`**. Обе редакции и подписанный APK входят в архив.

| Английский мастер установки | Русский мастер установки |
| :---: | :---: |
| ![Мастер установки Project AGY EN](docs/assets/installer-gui-en.png) | ![Мастер установки Project AGY RU](docs/assets/installer-gui-ru.png) |

Все флаги CLI (`-Edition agystorm`, `-InstallDir`, `-Modules`, `-NoModels`, `-Silent`, `-Uninstall`) описаны в [`docs/INSTALL.md`](docs/INSTALL.md).

---

## Автообновление

Обновить Project AGY можно из AgyHub или командной строки.

- **В один клик в AgyHub:** панель сама проверяет релизы на GitHub (не чаще раза в 6 часов). При выходе новой версии появляется баннер — нажмите **«Обновить и перезапустить»**. Апдейтер скачивает архив, сверяет SHA-256 (если указан в релизе), сохраняет `data/` и `models/`, синхронизирует файлы интерфейса `AgyConsole`, обновляет `pip`-зависимости при изменении `requirements*.txt`, мягко перезапускает демон и автоматически обновляет вкладку браузера.
- **Отдельный BAT / CLI:** запустите **`Update Project AGY.bat`** или выполните:
  ```powershell
  python project_agy.py --check-update
  python project_agy.py --update
  ```

---

## Модульность

Откройте **AgyHub → Модули** и выберите, какие возможности добавить к Antigravity. По умолчанию включены четыре модуля из пяти.

| English (вкладка `Modules` — 4/5 по умолчанию, `AgyScout` ВЫКЛ) | Русский (вкладка «Модули» — 4/5, `AgyScout` ВЫКЛ) |
| :---: | :---: |
| ![Модули AgyHub EN](docs/assets/agyhub-modules-en.png) | ![Модули AgyHub RU](docs/assets/agyhub-modules-ru.png) |

1. **52 отдельно переключаемых MCP-инструмента**, сгруппированных по `PHONE`, `PC`, `CORE`, `POWER` и `DIAG` — любой инструмент можно отключить прямо в AgyHub.
2. **7 модульных секций системного промпта** для Antigravity — включайте, редактируйте, смотрите предпросмотр и синхронизируйте с `GEMINI.md`.
3. **Сменные движки ИИ и речи:**
   - **STT:** `TinyASR` (`en-ru-uk`, ~38 МБ, по умолчанию) · `GigaAM v3` · `Whisper large-v3 / turbo`
   - **TTS:** `Silero v5` · `Piper` (локально на CPU) · `Edge TTS` · `SAPI`
   - **LLM:** Gemini ACP (разные уровни effort) · опциональные локальные OpenAI-совместимые эндпоинты
4. **2 редакции:** **Project AGY** (`#E61C1D`, обсидиан/красный, адаптивно GPU/CPU) и **Project AGYstorm** (`#7A14FF`, фиолетовый, CPU-only для слабых ПК).

---

## Сравнение модулей

### AgyScout · Долгие задачи

Где агент продолжит работу, когда вы закроете чат?

| Ассистент | Где работает | Пример задачи |
| --- | --- | --- |
| **AgyScout** | На вашем ПК с Windows вместе с Antigravity CLI | Следить за задачей на GitHub даже после перезапуска. Для нового долгого поручения можно разрешить передачу работы в Antigravity после пяти минут без ввода. |
| [Grok Bot](https://grok.com/help/products-and-models/what-is-grok-bot) | На постоянно доступном облачном компьютере | Запускать сценарий по расписанию или по событию в GitHub, Slack или Gmail. Перед рискованными действиями бот запросит подтверждение. |
| [OpenAI Dots](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot) | На выделенном облачном компьютере. Доступ к вашему ПК подключается отдельно через приложение ChatGPT | Продолжать работу над проектом между разговорами, опираясь на сохранённый контекст и данные из подключённых приложений. |

Для работы AgyScout компьютер должен оставаться включённым. Если хотите, чтобы агент работал, пока вы отошли, включите [режим простоя](agy/SCOUT.md). Когда вы вернётесь к клавиатуре или мыши, выполнение прервётся.

### AgyPhone · Связь с Antigravity с телефона

| Клиент | К чему подключается | Что доступно вдали от ПК |
| --- | --- | --- |
| **AgyPhone** | Android → Project AGY на компьютере | Можно попросить агента позвонить после сборки, ответить из уведомления или проверить остаток лимита. APK входит в поставку Project AGY. |
| [Antigravity Remote Control](https://antigravity.google/docs/remote-control/?tab=mobile) | Android, iOS, iPadOS или браузер → локальные сессии Antigravity App и CLI | Можно продолжить открытую сессию с другого устройства, сохранив рабочую папку и инструменты. |
| [ZeroG](https://apps.apple.com/bb/app/zerog-remote-for-antigravity/id6763589468) | iPhone → Antigravity IDE | Чат, вложения, подтверждение запросов и доступ к терминалу по желанию. Приложение можно скачать бесплатно, есть платная версия Pro. |

Если нужно продолжить сессию CLI с телефона, начните с Remote Control от Google. AgyPhone пригодится, когда агенту нужно самому связаться с вами, например задать вопрос, без ответа на который работа остановилась.

### AgyDive · Управление приложениями

| Агент | Откуда запускается | Пример задачи |
| --- | --- | --- |
| **AgyDive** | Из Antigravity через Project AGY | После правки кода запустить режим `tester`, пройти сценарий в работающем приложении и проверить результат на экране. |
| [OpenAI Skydive](https://deploymentsafety.openai.com/gpt-6-1-terra/skydive) | Из ChatGPT | Голосом или текстом описать задачу и поручить агенту выполнить её на компьютере. |

В нашем [тесте из 20 заданий](#бенчмарки) оба агента справились со всеми заданиями. Время AgyDive 2.4.7 в трёх прогонах — **44,92**, **52,72** и **54,73 секунды**. Единственный результат Skydive — **47,42 секунды** — оказался между лучшим временем AgyDive и его медианой. Одного контрольного прогона мало, чтобы судить, кто обычно быстрее.

---

## Обзор интерфейса

### Панель управления AgyHub (EN / RU)

| English | Русский |
| :---: | :---: |
| ![Обзор AgyHub EN](docs/assets/agyhub-en.png) | ![Обзор AgyHub RU](docs/assets/agyhub-ru.png) |

### Оверлей AgyDive и матрица AgyConsole (`v2.4.7`)

| AgyDive (версия `v2.4.7` в HUD) | AgyConsole (версия `v2.4.7` в HUD) |
| :---: | :---: |
| ![Оверлей AgyDive v2.4.7.3](docs/assets/demo-agydive.png) | ![Матрица AgyConsole v2.4.7.3](docs/assets/demo-agyconsole.png) |

### AgyScout (по умолчанию выключен)

| English | Русский |
| :---: | :---: |
| ![AgyScout EN](docs/assets/agyscout-en.png) | ![AgyScout RU](docs/assets/agyscout-ru.png) |

### Анимации работы

| AgyQuickTask | AgyDive | AgyPhone |
| :---: | :---: | :---: |
| ![Демо AgyQuickTask](docs/assets/demo-agyquicktask.gif) | ![Демо AgyDive](docs/assets/demo-agydive.gif) | ![Демо AgyPhone](docs/assets/demo-agyphone.gif) |

---

## Бенчмарки

### 1. Распознавание речи (STT): TinyASR vs GigaAM v3 vs Whisper large-v3

Замер на 18 аудиоклипах 16 кГц (`10 RU Piper`, `4 EN SAPI`, `2 шумных 12 дБ`, `2 тишина/белый шум`):

| Движок | Загрузка модели | RSS Δ (RAM) | Средняя задержка | RU CER | EN WER | Шум (12 дБ) WER | Галлюцинации |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **`TinyASR en-ru-uk` (по умолчанию, CPU 4t)** | **`270 ms`** | **`58.7 MB`** | **`59.6 ms`** | **`6.7%`** | **`8.3%`** | **`0.0%`** | **`0 / 2`** |
| `GigaAM v3 int8` (CPU 4t) | `1478 ms` | `271.4 MB` | `129.9 ms` | `10.8%` | `39.9%` | `52.4%` | `0 / 2` |
| `Whisper large-v3` (CUDA, auto) | `6508 ms` | `654.9 MB` | `1183.4 ms` | `11.0%` | `4.2%` | `0.0%` | `1 / 2` |

### 2. Визуальный агент экрана: AgyDive vs OpenAI Skydive

| Бенчмарк | Система / сборка | Счёт | Время | Примечания |
| :--- | :--- | :---: | ---: | :--- |
| **Benchmark v1** (30 заданий) | `AgyDive v2.4.0` | `30 / 30` | `303.52 s` | Базовая версия |
| **Benchmark v1** (30 заданий) | `AgyDive v2.4.4` (`P12_clean`) | `30 / 30` | `153.31 s` | На `49.5%` быстрее `v2.4.0` |
| **Benchmark v1** (30 заданий) | `AgyDive v2.4.5.2` | `30 / 30` | `143.70 s` | На `52.6%` быстрее `v2.4.0` |
| **Benchmark v1** (30 заданий) | `OpenAI Skydive` (референс) | `30 / 30` | `93.50 s`  | Контрольный прогон |
| **Benchmark v2** (20 GUI-заданий) | `AgyDive v2.4.5.2` (база) | `20 / 20` | `81.74 s` | `28` шагов, `0` ошибок |
| **Benchmark v2** (20 GUI-заданий) | **`AgyDive v2.4.6.1`** (предыдущий релиз) | **`20 / 20`** | **`94.46 s`** | `28` шагов, `1` заминка, `avgLLM 3229 ms`, `0` ошибок |
| **Benchmark v2** (20 GUI-заданий) | **OpenAI Skydive** | 20 / 20 | **47.42 с** | Один контрольный прогон |
| **Benchmark v2** (20 GUI-заданий) | AgyDive 2.4.7, ранняя сборка | 20 / 20 | **44.27 с** | Лучший из трёх, 15 шагов, медиана 54.03 с |
| **Benchmark v2** (20 GUI-заданий) | **AgyDive 2.4.7** | 20 / 20 | **44.92 с** | Лучший из трёх, 15 шагов, медиана 52.72 с |

> Время измеряется таймером страницы от старта до выполнения всех заданий. Для 2.4.7 использованы Gemini Helium Low, кадры 960×540, JPEG 52 и ротация сессии после пяти кадров. Значение 44.27 с относится к предварительному прогону `gui-v2f`. Время зависит от задержки модели и выбранных действий. [Все замеры](docs/agydive-benchmark-v2.json).

---

## Для инженеров и разработчиков

<details>
<summary><strong>Нажмите, чтобы раскрыть диаграмму архитектуры и техническое описание</strong></summary>

### Архитектура

```mermaid
flowchart LR
    U["Пользователь (Голос / HUD / Браузер / Android)"] --> V["Voice Engine (tinyasr.dll + Silero VAD v5 + TTS)"]
    U --> H["AgyHub (HTTP/WS + защита CSRF/CSWSH)"]
    U --> P["AgyPhone (Kotlin/Compose APK, 1.95 МБ)"]
    V --> D["Единый процесс-демон (project_agy.py)"]
    H --> D
    P -->|"LAN / Cloudflare Tunnel"| H
    D --> N["Nevada / AgyQuickTask"]
    D --> AD["AgyDive (DXGI + SendInput + Warm STA UIA + оверлей 60 fps)"]
    D --> SC["AgyScout (опц., ВЫКЛ по умолчанию, 35 read-only инструментов)"]
    AG["Antigravity IDE"] <-->|"stdio JSON-RPC (52 инструмента)"| M["MCP-сервер (project_agy_mcp.py)"]
    M --> H
    AG -->|"транскрипты / задачи"| AC["AgyConsole (Node.js sidecar матрица)"]
```

### Как всё устроено под капотом

- **Единый процесс-демон (`agy/project_agy.py`):** захватывает именованный мьютекс Windows `Local\ProjectAGY_SingleInstance_v1` *до* импорта ML/GUI-библиотек. Поддерживает Per-Monitor V2 DPI, безопасный UTF-8 под `pythonw.exe` и мягкий перезапуск `--wait-pid`, общий для трея и автоапдейтера.
- **Нативный речевой конвейер на Rust (`agy/voice/`):**
  - `agy/voice/bin/tinyasr.dll` (`1.13 MB`, zero-dependency Rust `cdylib`, собран без правок из `dkaraush/tinyasr` с `--release --features c-api`, `TINYASR_VERSION=10`).
  - INT4 Zipformer (`en-ru-uk.tzf`, 31.9 МБ) + `tinylid.bin` + отдельная `models/tinyasr/silero_vad_v5.onnx` (v5/v6, не ломая v4 для `sherpa_onnx`).
  - Потокобезопасная `ctypes`-обёртка (`tinyasr_stt.py`), нечёткий матчер wake word RU/EN (`wake.py`) с разделением слитных слов, barge-in и кэшированный TTS (Silero v5 / Piper / Edge).
- **Движок управления экраном `AgyDive` (`agy/agydive/`):**
  - Постоянный ACP `--stdio` клиент с проверками безопасности и динамическим сборщиком промптов.
  - **Захват:** DXGI Desktop Duplication с откатом, масштабирование Per-Monitor V2 DPI, адаптивное JPEG-сжатие.
  - **Ввод и UIA:** Win32 `SendInput` + тёплый постоянный PowerShell STA воркер UI Automation (сначала читает точное дерево контролов, потом переходит к визуальным координатам).
  - **Оверлей (`agydive/overlay/`):** click-through окна Win32 layered 60 FPS (`renderer.py` + `win32_layered.py` + `hud_window.py`) на Pillow + NumPy с кэшем стеклянной подложки, динамическими зонами клика и пометкой версии (`v2.4.7`).
- **Мост, безопасность и автоапдейтер (`agy/bridge/`, `agy/core/updater.py`):**
  - Starlette/Uvicorn HTTP + WebSockets с сессионными Bearer-токенами, проверками Origin/CSRF/CSWSH, rate limiting и опциональным Cloudflare Tunnel.
  - **Автоапдейтер:** проверка SHA-256, защита от symlink/ADS/зарезервированных имён/path traversal/zip-bomb, защита `data/` и `models/`, атомарная замена с автоматическим откатом, синхронизация sidecar `AgyConsole`, сверка SHA-256 `requirements*.txt` + опциональный `pip install` и мягкий отвязанный перезапуск.
  - **AgyScout (`bridge/scout_reader.py`):** 35 строго read-only инструментов (SSRF-фильтр, скрытие секретов, SQLite `?mode=ro`, Registry `KEY_READ`).
- **MCP-сервер на 52 инструмента (`agy/mcp/project_agy_mcp.py`):** телефон, ПК, UI Automation, OCR, диагностика, точки отката, общая память, `tester` и `check-limit` по stdio JSON-RPC.
- **Android-клиент `AgyPhone` (`android/`):** Kotlin + Jetpack Compose + `TYPE_APPLICATION_OVERLAY` + `ForegroundService`, R8 APK (~`1.95 МБ`), отображение лимитов Antigravity, интерфейс RU/EN.
- **Sidecar `AgyConsole` (`agy-console/`):** Node.js плагин-матрица, отслеживающий транскрипты Antigravity и логи фоновых задач в реальном времени с посимвольными диффами, тикером Swarm board, прогресс-барами и меткой `v2.4.7`.

### Структура репозитория

```text
project-agy/
├── install.ps1                    # Консольный установщик в 1 строку (v2.4.7.3)
├── Install Project AGY.bat        # 1-клик запуск WPF-мастера установки
├── installer/ProjectAGY-Setup.ps1 # Нативный Windows WPF-мастер (EN/RU)
├── agy/                           # Ядро Python (демон, мост, голос, agydive, nevada, mcp)
│   ├── Update Project AGY.bat     # Отдельный запуск автообновления
│   ├── project_agy.py             # Единая точка входа (--update, --check-update, --edition)
│   ├── core/                      # config, identity, events, tray, updater, models_downloader
│   ├── voice/                     # TinyASR DLL + ctypes-обёртка, wake, TTS
│   ├── agydive/                   # ACP-агент, DXGI/input, Win32 оверлей 60 fps
│   ├── bridge/                    # HTTP/WS сервер, веб-панель AgyHub, AgyScout (read-only)
│   ├── mcp/                       # MCP stdio-сервер (52 инструмента)
│   └── desktop-hub/               # Опциональная Electron-оболочка (динамическая версия)
├── agy-console/                   # Плагин-матрица диффов и Swarm для Antigravity
├── android/                       # Android-приложение AgyPhone (Kotlin/Compose)
├── docs/                          # INSTALL.md и двуязычные скриншоты/GIF
├── .github/                       # CI workflow, шаблоны Issue и PR
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── SECURITY.md
├── THIRD_PARTY_NOTICES.md
└── CHANGELOG.md
```

### Локальный запуск тестов

```powershell
$env:PYTHONPATH = "agy"
python -m compileall -q agy
python -m unittest voice.test_tinyasr agydive.agent.test_agent agydive.overlay.test_overlay core.test_core bridge.test_bridge bridge.test_scout nevada.test_nevada
```

</details>

---

## Сообщество, безопасность и лицензии

- **Руководство по установке:** [`docs/INSTALL.md`](docs/INSTALL.md)
- **История изменений:** [`CHANGELOG.md`](CHANGELOG.md)
- **Участие в разработке:** [`CONTRIBUTING.md`](CONTRIBUTING.md) · **Кодекс поведения:** [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
- **Политика безопасности:** [`SECURITY.md`](SECURITY.md)
- **Уведомления о сторонних компонентах:** [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) (`TinyASR` Apache-2.0, `Silero VAD` MIT, `sherpa-onnx` Apache-2.0, `Piper` MIT и др.)
- **Лицензия:** [MIT License](LICENSE)
