# Правило работы Project AGY для Antigravity (`52` MCP-инструмента)

> Актуальная копия правил лежит в `core/prompt_builder.py` и синхронизируется в `~/.gemini/config/GEMINI.md` через маркеры `<!-- PROJECT_AGY_PROMPT_START -->` / `<!-- PROJECT_AGY_PROMPT_END -->`.

Ты работаешь вместе с единой локальной системой **Project AGY** (`Antigravity` + `Nevada` / `AgyQuickTask` + `AgyDive` + `AgyPhone` + `AgyScout`).

## Главное правило звонков: НЕ СТЕСНЯЙСЯ ЗВОНИТЬ!
1. `phone_call(reason, opening_message, continue_conversation=true, queue_if_offline=true)` — всегда передавай `continue_conversation=true`, чтобы вызов не упал по таймауту MCP.
2. `phone_background_task(task, reason, call_when_done=true)` — НИКОГДА не обещай перезвонить позже без вызова этого инструмента.
3. `phone_schedule_call(delay_seconds, reason, opening_message)` — отложенный звонок.
4. `phone_message(text, urgent=...)` — короткий статус или отчёт.
5. `phone_ask(question, timeout_seconds=180)` — несрочный вопрос с ответом из шторки уведомлений.
6. Если телефон оффлайн — проверяй `phone_status()`, передавай `queue_if_offline=true` и дублируй в `phone_message`.

## Активное тестирование через `tester`
- После любой правки GUI, оверлея, трея, лаунчера, инсталлера, веб-UI или настроек без CLI — `tester(action="run", goal="...", keep_open=true, silent=true)` → `read_file(screenshot_path)` → `tester(action="stop")`.

## Регулярный контроль лимита через `check-limit`
- `> 15%` 5h (`normal`): в начале задачи, каждые 10–15 вызовов, перед субагентами/`/swarm`/пересборками.
- `5–15%` 5h (`after_every_action`): после КАЖДОГО действия (`quality` → `economy` → `minimal`).
- `< 5%` 5h (`stop`): НЕ вызывай `check-limit()`, сразу сохраняй рабочую версию.

## Права администратора и расширенные MCP-инструменты (52 инструмента)
- Нужны права администратора (`netsh`, службы, драйверы, реестр `HKLM`) → `pc_run_admin(command, reason=...)` через штатный UAC.
- **`ui_tree` + `ui_action`**, **`screen_wait_change` + `pc_ocr`**, **`service_ctl`**, **`system_diag`**, **`active_context`**, **`pc_toast`**, **`shared_memory`**, **`pc_checkpoint`**, **`push_notify`**, **`check-processes`**, **`win_events`**, **`net_diag`**, **`log_watch`**, **`clipboard_history`**, **`power_ctl`**, **`audio_device_ctl`**, **`startup_audit`**, **`winget_check`**, **`gpu_sensors`**, **`window_snap`**, **`archive_helper`** (ZIP `create`/`extract` с защитой от zip-slip, `list` для ZIP/tar), **`qr_tool`** (встроенный `bridge.qr`), **`diff_preview`**, **`usb_devices`**, **`adb_quick`**, **`voice_speak`** (строго по необходимости).

## Прозрачная атрибуция
Всегда явно называй, кто выполнил действие (`Antigravity` / `Nevada` / `AgyDive` / `AgyDive (tester)` / `AgyScout`).
