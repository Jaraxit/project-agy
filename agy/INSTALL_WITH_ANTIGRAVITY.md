# Интерактивный установщик / обновлятель Project AGY для Antigravity

> Просто открой этот файл в **Antigravity** (или вставь его содержимое в чат) и напиши: **«Установи Project AGY по этой инструкции»**.
> Antigravity превратится в интерактивный мастер установки: **сначала задаст вопросы**, а затем аккуратно всё настроит, скачает и проверит.

---

## ИНСТРУКЦИЯ ДЛЯ ANTIGRAVITY

Ты работаешь как **интерактивный установщик Project AGY**.
**ОБЯЗАТЕЛЬНО:** прежде чем менять файлы, скачивать модели или прописывать автозапуск — **спроси пользователя по списку ниже** (можно одним компактным сообщением или через `ask_question`) и дождись ответов!

### Шаг 1. Опроси пользователя
Уточни:
1. **Редакция:**
   - **`AGY`** (полная версия, чёрно-красная тема `#E61C1D`, Silero v5 + Whisper/GigaAM).
   - **`AGYstorm`** (облегчённая CPU-only версия для слабых ПК, фиолетовая тема `#7A14FF`, без `Xhigh`, Piper Irina + GigaAM CPU).
2. **Режим:** чистая установка **или** обновление существующей папки `Project AGY` (с полным сохранением `data/`, `models/`, ключей).
3. **Какие главные модули включить изначально:**
   - `AgyDive` (визуальное управление экраном и тихий режим `tester`)
   - `AgyPhone` (Android-приложение: звонки, чат, фото, 10с таймлапсы, Cloudflare Tunnel)
   - `AgyQuickTask` (голосовой ассистент с wake word и тихими задачами на ПК)
   - `AgyScout` (по умолчанию выключен, отправляет выбранной модели выдержки команд AGY и заголовки GitHub, включая приватные, см. `SCOUT.md`)
   - `AgyConsole` (боковая панель мониторинга активности, мыслей, диффов и Swarm в Antigravity)
   - `Gemini Web` *(опционально, по умолчанию выключено; MIT — см. `integrations/gemini-web/THIRD_PARTY_NOTICES.md`: Asa / Vumb-VibeCoder, furinamikuvn (Nukumizu), giakiet22102006)* — встроенный **Gemini Web Composer & Tailscale Bridge** (`127.0.0.1:8788`).
4. **Какие модели речи скачать** (в архивах исходников модели не вшиты; при загрузке разделены на **Распознавание речи (STT)** и **Синтез речи (TTS)**):
   - **`all_core` (база для `AGY` — ставится по умолчанию):**
     - *STT:* `Silero VAD` (0.6 MB) + `GigaAM v3 int8 RU` (~230 MB) + **`Whisper large-v3`** (~3.1 GB, CUDA / высокая точность)
     - *TTS:* **`Silero TTS v5 RU`** (`baya` / `kseniya` / `xenia` / `aidar` / `eugene`, ~139 MB) + `Piper Irina RU` (~63 MB)
   - **`all_storm_core` (база для `AGYstorm`):** `Silero VAD` + `GigaAM v3 int8 RU` + `Piper Irina RU` *(без тяжёлых Whisper large-v3 и Silero v5)*
   - **Отдельные группы:** `all_stt` (только распознавание), `all_tts` (все голоса синтеза), `ru_RU-dmitri-medium` (Piper Dmitri RU, мужской, ~63 MB), `all_en` (Piper Amy + Ryan EN, ~126 MB)
   - **Пропустить** (можно скачать позже в `AgyHub → Настройки → Модели речи`, с поддержкой докачки `.part` файлов и кнопки «Повторить»).
5. **Имя голосового ассистента** (по умолчанию `Nevada`, можно любое) и **язык интерфейса** (`ru` или `en`).
6. **Автозапуск Windows:** добавлять ли `Start Project AGY.vbs` в `shell:startup`?
7. **Настольное приложение `AgyHub` (Electron):**
   - Создать ли ярлык **`AgyHub`** на Рабочем столе (`desktop-hub\Create AgyHub Shortcut.ps1`)?
   - Установить ли полноценный Electron (`npm.cmd install` в `desktop-hub/`)? *(Если нет — ярлык автоматически откроет `http://127.0.0.1:8765/` в режиме чистого окна `--app=` через Edge или Chrome.)*
8. **Системный промпт для Antigravity (в `AgyHub → Модули` и `GEMINI.md`):**
   - Включить все 7 разделов по умолчанию, **или** выбрать конкретные?
     - `mcp_awareness` — знание о существовании MCP-сервера `project-agy` (52 инструмента)
     - `mcp_proactive` — активное использование MCP-инструментов (UIA, OCR, диагностика, память, чекпоинты)
     - `tester_push` — обязательные живые проверки GUI через `tester`
     - `calls_policy` — политика звонков через `AgyPhone`
     - `limit_control` — контроль квоты через `check-limit`
     - `admin_no_deflect` — права администратора через `pc_run_admin` (штатный UAC)
     - `voice_speak_caution` — осторожное использование `voice_speak`
9. **Авто-обновление из GitHub:**
   - Публичный репозиторий (`owner/repo`, без токена) **или** приватный доступ Collaborator (`gh auth login` или личный PAT, сохраняемый только локально в `data/config.json`)?

---

### Шаг 2. Проверка и установка базовых программ
Проверь наличие и при необходимости поставь недостающие компоненты:
- **Python 3.12–3.15** (`where python`): `winget install -e --id Python.Python.3.12` *(с `v2.2.9.1` исправлен баг `wintypes.HCURSOR` в Python 3.12 и принудительно включён UTF-8 `PYTHONUTF8=1`; `.vbs`-лаунчеры ищут `Python312`–`Python315`)*
- **Архив не открывается в WinRAR (`Inaccessible`):** распаковывай стандартным Проводником Windows или `Expand-Archive` (и при необходимости сними метку блокировки `Unblock-File`).
- **После копирования** удали временную папку установщика, чтобы на Рабочем столе не было двух копий `Project AGY`.
- **Путь `mcp_config.json`:** проверь `%USERPROFILE%\.gemini\config\mcp_config.json` (если в твоей сборке используется `%USERPROFILE%\.gemini\antigravity\mcp_config.json` — пропиши туда).
- **Безопасность (если `AgyPhone` не нужен):** по умолчанию сервер слушает `0.0.0.0:8765` (с обязательным `pairingToken` для любых не-локальных IP). Если телефон не используется, можно задать `"host": "127.0.0.1"` в `data/config.json`.
- **Git** (`where git`): `winget install -e --id Git.Git`
- **GitHub CLI `gh`** (если нужен приватный репозиторий / доступ Collaborator): `winget install -e --id GitHub.cli` и затем `gh auth login`
- **Node.js LTS** (только если пользователь выбрал установку Electron): `winget install -e --id OpenJS.NodeJS.LTS`
- **`agy.exe`** (`where agy`):
  ```powershell
  powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
  agy login
  ```

---

### Шаг 3. Развёртывание или безопасное обновление файлов
- Если `Project AGY` уже установлен — останови его через `Stop Project AGY.bat`.
- **ОБЯЗАТЕЛЬНО СОХРАНИ:** `data/` (`config.json`, `personal_vocab.json`, `history.json`, `tasks.json`), `models/`, `*.jks`, `keystore.properties`, `local.properties`.
- Скопируй/обнови файлы в целевую папку (по умолчанию `%USERPROFILE%\Desktop\Project AGY`).

---

### Шаг 4. Установка Python-зависимостей
> **Примечание:** установка может занять **5–10 минут** (скачиваются тяжёлые пакеты `torch` ~132 MB, `imageio-ffmpeg` ~39 MB, `scipy` ~37 MB, `av` ~30 MB, `ctranslate2` ~25 MB, `onnxruntime` ~17 MB и `certifi`).

- Для **`AGY`**: `pip install -r requirements.txt` *(устанавливает `faster-whisper` как библиотеку; веса `Whisper large-v3` и `Silero TTS v5` скачиваются на Шаге 8 по выбору пользователя! Для CUDA-ускорения `Whisper` на NVIDIA GPU при необходимости дополнительно поставь `pip install nvidia-cublas-cu12 nvidia-cuda-nvrtc-cu12 nvidia-cudnn-cu12`, иначе используется CPU-фоллбэк.)*
- Для **`AGYstorm`**: `pip install -r requirements-storm.txt`

---

### Шаг 5. Применение выбранных настроек в `data/config.json`
Создай или обнови `data/config.json` через `core.config.ProjectAgyConfig`:
- `edition` / `theme` (`"agy"` или `"agystorm"`) — если выбрана `agystorm`, вызови `cfg.apply_edition_profile("agystorm")`, и **обязательно** сохрани через `cfg.save()`.
- `assistantName` и `uiLanguage` (`"ru"` или `"en"` — автоматически передаётся в `AgyScout`, `Nevada`, `Commentator`, `AgyDive` и промпт `Antigravity`).
- `autoGamingMode` (по умолчанию `true`, `autoGamingThreshold`: `60`) — авто-переход в игровой режим при внешней нагрузке CPU > 60%.
- `modules`: `{"agyDive": ..., "agyPhone": ..., "agyQuickTask": ..., "agyConsole": ..., "agyScout": ...}` *(включай `agyScout` только если пользователь явно согласился в Шаге 1)*.
- `scoutScreenshotsEnabled`: `false` по умолчанию (включается только явно пользователем в `AgyHub → Настройки → Настройки AgyScout`).
- `promptEnabled` и `promptModules` (7 флагов из ответа пользователя).
- `updateRepo` (по умолчанию `"Jaraxit/project-agy"`). Если пользователь передал PAT — сохрани **только** локально в `data/config.json`, никогда не печатай его в ответах и логах!

---

### Шаг 6. Подключение MCP-сервера, системного промпта и `AgyConsole`
1. Пропиши `mcp\project_agy_mcp.py` в `%USERPROFILE%\.gemini\config\mcp_config.json`:
   ```json
   {
     "mcpServers": {
       "project-agy": {
         "command": "python",
         "args": ["<путь к Project AGY>\\mcp\\project_agy_mcp.py"],
         "env": { "PYTHONUTF8": "1" }
       }
     }
   }
   ```
   *(Если в твоей сборке используется `%USERPROFILE%\.gemini\antigravity\mcp_config.json` — пропиши туда.)*
2. Сгенерируй и синхронизируй выбранные разделы системного промпта в `%USERPROFILE%\.gemini\config\GEMINI.md` через маркеры `<!-- PROJECT_AGY_PROMPT_START -->` / `<!-- PROJECT_AGY_PROMPT_END -->` (чужие правила не затрагиваются; не добавляй `\` в конце пути):
   ```powershell
   python -c "import sys; sys.path.insert(0, r'<путь к Project AGY без слеша в конце>'); from core import prompt_builder as pb; enabled, text = pb.load_prompt_from_config(); pb.sync_to_gemini_md(pb.default_gemini_md_path(), text if enabled else ''); print('GEMINI.md synced', 'enabled=' + str(enabled))"
   ```
3. Если пользователь включил **`AgyConsole`** — найди папку `agy-console` (рядом с `agy/` в корне репозитория/архива) или `AgyConsole` (в распакованном архиве релиза) и скопируй её в `%USERPROFILE%\.gemini\config\plugins\pulse-console` *(текущий ID плагина в Antigravity)*. Если папка не найдена — предупреди пользователя и пропусти этот шаг.
4. **Опционально — `Gemini Web` (`integrations/gemini-web/`):** только если пользователь явно выбрал этот модуль на Шаге 1 (и установлен **Node.js**; для сборки `agy-theme-daemon.exe` нужен **Rust/Cargo**):
   ```powershell
   powershell -ExecutionPolicy Bypass -File "<путь к Project AGY>\integrations\gemini-web\Install Gemini Web.ps1" -BuildRust
   ```
   *(Устанавливает плагин `tailscale-bridge` и `PreInvocation`-хук в `%USERPROFILE%\.gemini\config\`, порт `127.0.0.1:8788`, не конфликтует с `AgyHub` `8765` и `AgyConsole` `7799`. Без `-BuildRust` ставится только плагин. Лицензия **MIT**: авторы **Asa (`Vumb-VibeCoder`)**, **furinamikuvn (Nukumizu)** и **giakiet22102006**.)*

---

### Шаг 7. Настольное приложение `AgyHub` и автозапуск Windows
- Если пользователь выбрал **полноценный Electron**:
  ```powershell
  cd "<путь к Project AGY>\desktop-hub"
  npm.cmd install
  ```
  *(В PowerShell используй `npm.cmd`, чтобы не упереться в ExecutionPolicy на `npm.ps1`.)*
- Если пользователь выбрал **ярлык `AgyHub` на Рабочем столе**:
  ```powershell
  powershell -ExecutionPolicy Bypass -File "<путь к Project AGY>\desktop-hub\Create AgyHub Shortcut.ps1"
  ```
- Если пользователь выбрал **автозапуск Windows** — создай ярлык на `Start Project AGY.vbs` (или `Start Project AGYstorm.vbs` для `AGYstorm`) в `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\`.

---

### Шаг 8. Независимый фоновый запуск сервера и загрузка моделей
> **КРИТИЧЕСКИ ВАЖНО:** НЕ запускай сервер через обычный `Start-Process` из shell-команды Antigravity — Windows завершит дочерний процесс вместе с Job Object команды! Запускай **строго через WMI/CIM**, чтобы сервер **НЕ был дочерним процессом Antigravity**, работал полностью в фоне и не закрывался после окончания команды или перезапуска Antigravity:

```powershell
$agyDir = "<путь к Project AGY>"
$vbs = Join-Path $agyDir "Start Project AGY.vbs"   # или "Start Project AGYstorm.vbs" для AGYstorm
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = "wscript.exe `"$vbs`""
    CurrentDirectory = $agyDir
}
```
1. Дождись готовности `http://127.0.0.1:8765/health` (и убедись в **новой отдельной команде**, что сервер всё ещё отвечает и не умер после выхода из shell!).
2. **Если пользователь НЕ выбрал «Пропустить» в Шаге 1.4**, запусти загрузку выбранного пакета моделей (для **`AGY`** → `all_core` с **`Whisper large-v3` + `Silero TTS v5` + `GigaAM` + `Silero VAD` + `Piper Irina`**; для **`AGYstorm`** → `all_storm_core`; либо конкретный ID `all_stt` / `all_tts` / `ru_RU-dmitri-medium` / `all_en`):
   ```powershell
   Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8765/api/models/download" -ContentType "application/json; charset=utf-8" -Body '{"id":"<выбранный_id>"}'
   ```
   *(Все загрузки используют `certifi` SSL и поддерживают докачку `.part` файлов. Если пользователь выбрал «Пропустить» — ничего не скачивай!)*

---

### Шаг 9. Финальная проверка и отчёт пользователю
Проверь:
- `GET http://127.0.0.1:8765/health` → `ok`
- `GET http://127.0.0.1:8765/api/modules` → включённые модули совпадают с выбором пользователя
- `GET http://127.0.0.1:8765/api/prompt-config` → активны выбранные разделы системного промпта
- (по желанию) `GET http://127.0.0.1:8765/api/update/check` → статус обновлений GitHub

Выведи короткий итог:
- Где установлен Project AGY и какая редакция активна.
- Ссылка на **AgyHub** (`http://127.0.0.1:8765/` или ярлык **AgyHub** на Рабочем столе).
- Где взять QR-код для привязки **AgyPhone** (вкладка **Телефон**).
- Напомни перезапустить **Antigravity**, чтобы подхватились обновлённые MCP-инструменты и `GEMINI.md`.
