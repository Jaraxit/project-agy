# Project AGY v2.4.0beta2

Единая локальная платформа для Windows, объединяющая в одном Python-процессе:
- **ANTIGRAVITY** (`#7C5CFC`) — основной ИИ-агент и чат (Antigravity / `agy.exe`)
- **NEVADA** (`#00C2A8`) — быстрый голосовой и системный ассистент (и тихий режим **NEVADA (ТИХО)** `#64748B`)
- **AGYDIVE** (`#FF8A00`) — визуальный агент управления экраном с 5-слойным стеклянным HUD-оверлеем
- **[AgyScout](SCOUT.md)** — фоновый анализ GitHub и AGY, длительные задания и синхронный чат.
- **AgyPhone 2.4.0beta2** — Android-клиент, веб-телефон и Control Center на порту `8765`

---

## Архитектура

```text
Project AGY/
├── project_agy.py            # Единая точка входа (mutex ПЕРВЫМ до тяжёлых импортов!)
├── core/                     # Общий фундамент
│   ├── config.py             # ProjectAgyConfig (data/config.json, atomic writes, env PROJECT_AGY_*, hot-reload)
│   ├── events.py             # EventBus (ring buffer 500, sync+async) + rotating UTF-8 logger (5 MB × 5)
│   ├── identity.py           # Actor enum, цвета/иконки, IdentityTracker (chain_label: NEVADA (ТИХО) → AGYDIVE)
│   ├── state.py              # SingleInstanceMutex (Local\ProjectAGY_SingleInstance_v1), runtime.json, safe PID stop
│   ├── chimes.py             # Неблокирующий pure-Python PCM-синтезатор сигналов (60–180 мс)
│   └── tray.py               # Win32 ctypes Shell_NotifyIconW иконка в трее + контекстное меню
├── voice/                    # Единый голосовой движок (GigaAM v3 + Whisper large-v3 CUDA + Silero VAD + GTCRN + Silero v5/Piper/SAPI)
├── nevada/                   # Мозг Nevada (ACP client, защищённый desktop bridge, router, таймеры)
├── agydive/                  # Визуальный агент AgyDive (engine, agent, 5-слойный overlay)
├── bridge/                   # Starlette HTTP/WS Bridge Server + Web Control Center (:8765)
├── mcp/                      # Stdio MCP-сервер (project_agy_mcp.py) — 23 инструмента (+tester, +check-limit) + правила
├── android/                  # Исходники AgyPhone 2.0.2 (Kotlin + Jetpack Compose)
├── models/                   # Локальные модели (~330 МБ): gigaam/, vad/, denoiser/, piper/, vits-piper-ru_RU-dmitri-medium/
├── data/                     # config.json, history.json, tasks.json, runtime.json, logs/, screenshots/
├── Start Project AGY.bat     # Интерактивный запуск
├── Start Project AGY Safe.bat# Запуск с автоперезапуском при падении (watchdog)
├── Start Project AGY.vbs     # Скрытый запуск через pythonw.exe (WindowStyle 0, без OneDrive)
└── Stop Project AGY.bat      # Безопасная остановка ТОЛЬКО PID из data/runtime.json (не трогает другие agy.exe!)
```

### Поток делегирования и идентичность
Каждый шаг и запрос явно отслеживается через `IdentityTracker`:
- `ANTIGRAVITY` (`#7C5CFC`) — сложный код, чат и фоновые задачи
- `NEVADA` (`#00C2A8`) — быстрые голосовые/системные команды, таймеры, звонки
- `NEVADA (ТИХО)` (`#64748B`) — нулевой звук на ПК (ни TTS, ни писков), ответы только в HUD/телефон
- `AGYDIVE` (`#FF8A00`) — визуальные клики, наведение, `Guide` и `Auto` режимы
- Цепочка отображается целиком в трее, оверлее, дашборде и на телефоне: например, `PHONE → NEVADA (ТИХО) → AGYDIVE`.

---

## Сравнение STT / TTS (из 3 исходных проектов)

| Движок | Роль | Где работает | Задержка | VRAM | Плюсы / минусы |
|---|---|---|---|---|---|
| **GigaAM v3 int8 ONNX** (`sherpa_onnx`, из Nevada) | Wake-word и **Игровой режим** | CPU | ~243 мс | **0 МБ** | Бесплатно, оффлайн, отлично понимает русский и англицизмы |
| **Whisper large-v3** (`faster-whisper` `cuda/float16`, `beam_size=5`) | Активные команды, стриминг, телефон | CUDA (RTX 4060) | ~815 мс | ~3.9 ГБ | Максимальная точность RU+EN (WER `26.7%` vs `42.1%` у turbo), `Silero VAD` + адаптивный шумодав `GTCRN` |
| **Smart Mode** (`sttEngine="smart"`, по умолчанию) | Оба вместе | CPU → CUDA | Минимальная | Динамическая | GigaAM слушает wake в фоне; WASAPI 48kHz 2ch; Whisper `large-v3` распознаёт команды |
| **Silero TTS v5** (`baya`, `kseniya`, `xenia`) | TTS по умолчанию (`ttsProvider="silero"`) | CPU (оффлайн) | ~350 мс | 0 МБ | Основной голос, фоллбэк `local_piper → sapi` |
| **Local Piper Dmitri** (`sherpa_onnx` + `espeak-ng`) | Оффлайн-резерв (`ttsProvider="local_piper"`) | CPU | ~44–100 мс | 0 МБ | Мгновенно, полностью оффлайн |
| **Windows SAPI5 Irina** | Аварийный резерв | CPU | ~29 мс | 0 МБ | Всегда доступен в Windows без интернета и моделей |

> По умолчанию для Nevada и AgyDive используется `gemini-helium-low` (`voiceModel="gemini-helium-low"`, `chatModel="gemini-helium-low"`), а при ошибке или неудачной попытке выполняется автоматическая эскалация на `fallbackModel="gemini-helium-xhigh"` с возвратом к `gemini-helium-low` на следующем запросе.

---

## Режимы работы и управление

- **Antigravity** — чат и задачи через основной агент Antigravity.
- **Nevada (Голос)** — голосовой ассистент с короткими неблокирующими сигналами (60–180 мс) и Piper TTS.
- **Nevada (Тихо)** — без звука и писков на ПК; удобно ночью, в игре или при управлении с телефона (включая тихий запуск AgyDive с отправкой скриншотов на телефон).
- **AgyDive Guide** — только подсказки, подсветка и стрелки (блокирует клики и ввод).
- **AgyDive Auto** — автономное управление экраном с `SafetyGate` и аварийным прерыванием (`Esc`, `Pause`, `Ctrl+Shift+Esc`, движение физической мышью).
- **Игровой режим** — принудительный переход STT на GigaAM CPU (0 МБ VRAM).

Управление доступно из:
1. **Иконки в трее Windows** (динамический цвет по активному актёру + правый клик).
2. **Web Control Center**: `http://127.0.0.1:8765/`.
3. **Стеклянного HUD-оверлея** на экране.
4. **Приложения AgyPhone 2.0** на Android.

---

## Запуск, остановка и аргументы CLI

```bat
"Start Project AGY.bat"
"Start Project AGY.bat" --silent --no-overlay
"Start Project AGY Safe.bat"
"Stop Project AGY.bat"
```

Флаги `project_agy.py`:
- `--port <int>` — порт Bridge-сервера (по умолчанию `8765`)
- `--host <addr>` — адрес привязки (по умолчанию `0.0.0.0`)
- `--no-tray` — без иконки в трее
- `--no-overlay` — без оверлея AgyDive
- `--no-voice` — без локального микрофона/STT/TTS
- `--silent` — запуск в тихом режиме Nevada
- `--check-only` — проверка конфига, моделей и доступности модулей
- `--selftest` — быстрый self-test ядра

---

## Конфигурация и безопасность

- Хранится в `data/config.json` (атомарная запись + горячая перезагрузка).
- Переопределяется переменными окружения `PROJECT_AGY_*` (например, `PROJECT_AGY_PORT`, `PROJECT_AGY_NEVADA_SILENT`, `PROJECT_AGY_STT_ENGINE`, `PROJECT_AGY_TOKEN`).
- Токен сопряжения (`pairingToken`) **никогда не хардкодится в исходниках**: при первом запуске мигрируют безопасные поля из старого `agy-phone/server/data/config.json` либо генерируется случайный токен через `secrets.token_urlsafe(16)`.
- Логи пишутся в UTF-8 в `data/logs/project_agy.log` (ротация 5 МБ × 5 файлов).
- `Stop Project AGY.bat` завершает **только PID** из `data/runtime.json` (с проверкой `project_agy` в командной строке), не трогая посторонние процессы `agy.exe`.

---

## API, MCP и телефон (AgyPhone 2.0)

- **Bridge HTTP / WS**: `http://<LAN-IP>:8765/` и `ws://<LAN-IP>:8765/ws?token=<TOKEN>`.
  - Авторизация: локальный `127.0.0.1` для Control Center/MCP, либо `Authorization: Bearer <TOKEN>` / `?token=<TOKEN>`.
  - Основные эндпоинты: `GET /health`, `GET /api/status`, `GET /api/qr`, `GET /api/apk` (защищён токеном или коротким QR nonce), `GET /api/screenshot`, `POST /api/config`, `POST /api/mode`, `POST /api/nevada/command`, `POST /api/agydive/run`, `POST /api/agent/call`, `GET /api/phone/pending`, `POST /api/phone/ack`, `GET/POST /api/timers`.
- **MCP-сервер**: `mcp/project_agy_mcp.py` (stdio, 16 классических `phone_*` / `pc_*` + 7 новых: `agy_status`, `agy_switch_mode`, `nevada_command`, `agydive_task`, `agy_timer`, **`tester`**, **`check-limit`**).
- **Установка AgyPhone 2.0 APK**:
  1. Откройте Control Center (`http://127.0.0.1:8765/`) → вкладка **Телефон и Звонки**.
  2. Скачайте `AgyPhone.apk` по защищённой QR-ссылке (или скопируйте файл `Project AGY\AgyPhone.apk` на телефон).
  3. При обновлении с v1.2.1 может потребоваться разовая переустановка из-за нового ключа подписи.
  4. Отсканируйте QR-код сопряжения (`projectagy://pair` / `agyphone://pair`).
  5. На экране **Call Readiness** выдайте разрешения: Уведомления, Full-Screen Intent, Поверх других окон, Без оптимизации батареи, Обход «Не беспокоить», Микрофон. Нажмите **Тестовый звонок**.

---

## Брандмауэр Windows (порт 8765)

Если телефон в локальной Wi-Fi сети не подключается к `http://<LAN-IP>:8765`, выполните в **PowerShell от имени администратора**:

```powershell
netsh advfirewall firewall add rule name="Project AGY Bridge (TCP 8765)" dir=in action=allow protocol=TCP localport=8765 profile=private,public
```

*(Существующее правило `python.exe` может быть разрешено только для профиля `Public` — добавление правила для `private,public` гарантирует доступ из домашней сети.)*

---

## Автозапуск (рекомендуемый способ)

1. Нажмите `Win+R` → `shell:startup`.
2. Создайте ярлык на **`Start Project AGY.vbs`** (запускает `pythonw.exe project_agy.py` скрыто, без окна консоли и без путей OneDrive).
3. Для автоматического перезапуска при сбое используйте ярлык на **`Start Project AGY Safe.bat`** (с режимом окна «Свёрнуто»).

---

## Сторонние интеграции и лицензии (MIT)

- **Опциональный модуль `Gemini Web` (`integrations/gemini-web/`, выключен по умолчанию):**
  - Встраивает **`Antigravity-gemini-but-website`** (Gemini Web Composer + Tailscale Bridge, порт `127.0.0.1:8788`).
  - Установка опциональна: `powershell -ExecutionPolicy Bypass -File "integrations\gemini-web\Install Gemini Web.ps1" [-BuildRust]` (также поддерживается в `INSTALL_WITH_ANTIGRAVITY.md`).
  - **MIT License — упоминания авторов:**
    - Copyright (c) 2026 **Asa** (`Vumb-VibeCoder`) — [Vumb-VibeCoder/Antigravity-gemini-but-website](https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website)
    - Copyright (c) 2026 **furinamikuvn (Nukumizu)** — [furinamikuvn/antigravity-custom-theme-mod](https://github.com/furinamikuvn/antigravity-custom-theme-mod) *(Tawa Rust Edition)*
    - Copyright (c) 2026 **giakiet22102006** — [giakiet22102006/antigravity-custom-theme-skill](https://github.com/giakiet22102006/antigravity-custom-theme-skill)
    - **Antigravity Custom Theme Contributors**
  - Полный текст лицензии и список локальных правок: [`integrations/gemini-web/LICENSE`](integrations/gemini-web/LICENSE) и [`integrations/gemini-web/THIRD_PARTY_NOTICES.md`](integrations/gemini-web/THIRD_PARTY_NOTICES.md).
