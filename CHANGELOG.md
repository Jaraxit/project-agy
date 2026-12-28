# Changelog

Complete version history of **Project AGY**, **Project AGYstorm**, and **AgyPhone** — including pre-GitHub releases and the original standalone projects.

---

## [2.4.0beta4] - 2026-12-28

### English

- **AgyDive** captures the screen and reads Windows UI Automation in parallel. It tracks the caret and selected text, so keyboard edits count as progress even when the screen barely changes.
- **Keyboard actions** can repeat up to 60 times. For example, `KEY shift+right*4` selects four characters. The same confirmation rules apply to repeated shortcuts. Auto mode groups up to 20 actions and skips intermediate narration.
- **AgyConsole** now displays the full text of each thinking event, preserving paragraphs and line breaks. Long lines wrap instead of being cut off at 150 characters.
- **Gemini Web** adds Gemini chat to Antigravity through the optional Composer and Tailscale Bridge integration. The default appearance stays intact. The button now fits the Russian toolbar when the input is empty, and history labels and common bridge messages are available in English.
- **AgyPhone** is signed with the same certificate as beta3. This build updates the version to `2.4.0beta4` (`versionCode = 26`) with no changes to phone features.

**Gemini Web is off by default.** The AgyHub switch saves your preference. Installing or stopping the separate bridge is a manual step. If you use Gemini Web, prompts, synced conversation context and selected attachments can be sent to Google Gemini. [Setup guide](agy/integrations/gemini-web/README.md)

### Русский

- **AgyDive** параллельно делает снимок экрана и читает данные Windows UI Automation. По положению курсора и выделению текста агент видит результат правок, даже когда изображение почти не меняется.
- **Команды клавиатуры** можно повторять до 60 раз. Например, `KEY shift+right*4` выделяет четыре символа. Для повторов действуют те же правила подтверждения. В авторежиме агент объединяет до 20 действий и пропускает промежуточные реплики.
- **AgyConsole** теперь показывает текст каждого блока размышлений целиком, сохраняя абзацы и разрывы строк. Длинные строки переносятся без обрезки на 150-м символе.
- **Gemini Web** добавляет чат Gemini в Antigravity через опциональную интеграцию Composer и Tailscale Bridge. Стандартное оформление сохраняется. Исправлено положение кнопки на русской панели при пустом поле ввода. Подписи истории и основные сообщения моста переведены на английский.
- **AgyPhone** подписан тем же сертификатом, что и beta3. Версия обновлена до `2.4.0beta4` (`versionCode = 26`). Функции приложения на телефоне не изменились.

**Gemini Web по умолчанию выключен.** Переключатель AgyHub сохраняет выбор. Мост устанавливается и останавливается отдельно. При работе с Gemini Web запросы, синхронизированный контекст разговора и выбранные вложения могут передаваться в Google Gemini. [Установка](agy/integrations/gemini-web/README.md)

---

## [2.4.0beta3] - 2026-12-27

### Added — AgyScout Omniscient Read-Only Layer, Opt-In Screenshots, Connectors & Memory
- **Omniscient Read-Only Inspector (`bridge/scout_reader.py`, `bridge/scout.py`):**
  - Expanded `AgyScout` with **35 strictly read-only actions** (`fs_list`, `fs_stat`, `fs_read`, `fs_search`, `binary_meta`, `archive_list`, `diff_preview`, `log_tail`, `registry_read` `KEY_READ`, `processes`, `services`, `scheduled_tasks`, `startup_items`, `installed_apps`, `win_events`, `gpu_sensors`, `power_status`, `audio_devices`, `usb_devices`, `net_diag`, `windows`, `ui_tree`, `screen_ocr`, `screen_capture`, `clipboard_read`, `env_vars`, `git_read`, `github_read`, `web_read`, `sqlite_read` `?mode=ro`, `adb_read`, `memory_read`, `connectors_read`, `agy_state`, `winget_updates`).
  - Added up to **2 follow-up `readRequests` rounds** per turn (`read_result` mode preserving `origin_mode` and `self.current`) so Scout gathers facts quietly itself instead of creating approval prompts for read-only checks.
  - Hard read-only guarantee: Scout can never edit, delete, install, kill, modify the Registry, or run mutating commands; every side-effecting change still requires an explicit user-approved `delegateProposal` to **`Antigravity`**.
- **Opt-In Periodic Screen Observations (`scoutScreenshotsEnabled: false` by default):**
  - Added toggle under **`AgyHub → Settings → AgyScout Settings → Screenshots`** with interval scaled by monitoring power (`180 s` Eco / `90 s` Standard / `45 s` Max).
  - Skips unchanged frames (`diff < 1.8`), password managers, banking/crypto windows, and private/incognito tabs (including a post-grab TOCTOU recheck).
  - Runs local Windows WinRT OCR (`ru` + `en`), redacts secrets, extracts error lines (`error`, `traceback`, `failed`, `ошибка`, `сбой`, ...), retains up to **8** rolling observations and local JPEGs (`≤ 1280 px`) in `data/scout_screens/` (wiped on `clear()`), and sends only redacted OCR text, window title, error lines, and local filename to the prompt.
- **External Read/Push Connectors & Preference Memory (`bridge/scout_connectors.py`, `bridge/scout.py`):**
  - Added optional connectors for **RSS/Atom**, **ICS calendars** (`TZID` timezone support via `ZoneInfo`, skips nested `VALARM`), **IMAP mail headers** (`timeout=15`, `select()` `"OK"` check), and **Telegram / Discord** push webhooks (strict HTTPS/host/path validation and `types=` channel isolation).
  - Added persistent user preference memory (`SharedMemoryStore` integration) and chat commands `/remember`, `/forget`, `/memory`, `/connectors`.
- **17 New MCP Tools (`35` → `52` total in `mcp/project_agy_mcp.py`, `core/power_tools.py`, `core/extra_tools.py`):**
  - Added `push_notify`, `check-processes`, `win_events`, `net_diag`, `log_watch`, `clipboard_history`, `power_ctl`, `audio_device_ctl`, `startup_audit`, `winget_check`, `gpu_sensors`, `window_snap`, `archive_helper`, `qr_tool`, `diff_preview`, `usb_devices`, and `adb_quick`.
  - Updated all modular system prompts (`core/prompt_builder.py`, `mcp/project_agy_mcp.py`, `bridge/agy_runner.py`, `mcp/ANTIGRAVITY_CALL_RULE.md`, `GEMINI.md`, `INSTALL_WITH_ANTIGRAVITY.md`, `SCOUT.md`) from **`35` → `52` tools** with accurate `archive_helper` wording (ZIP create/extract with zip-slip protection; list ZIP/tar).
- **AgyConsole Regular Subagents Support (`agy-console/sidecars/pulse/backend.mjs`):**
  - Added `scanTranscriptSubagents()` reading compact `transcript.jsonl` (cached by `size`/`mtime`, correctly unescaping JSON quotes inside `step.content` and `args.Role`/`args.TypeName`).
  - Added `mergeSubagents()` and prioritized recently active non-Swarm subagents over stale killed Swarm `members.json` so `AgyConsole` shows live subagent consoles outside `/swarm` too.

### Changed — AgyScout UX, Non-CCleaner Persona & Soft Language Defaults
- **Anti-CCleaner Persona:** Rewrote `AgyScout`'s prompt and `context()` order to focus on active projects, git/GitHub, real bugs/crashes/logs/screen errors, connectors, preferences, and approved news — ignoring routine temp/cache/`Downloads`/RAM/CPU/registry clutter unless critically broken (`< 10 GB` free) or explicitly requested.
- **Chat Order, Pending-Approval Arrow & Settings Cleanup (`AgyHub`, `AgyPhone`):**
  - `AgyScout` chat now flows **oldest top → newest bottom** and opens at the **latest (bottom)** messages on both `AgyHub` and `AgyPhone`.
  - Added floating **`#scoutJumpPending`** arrow button in `AgyHub` that scrolls smoothly to the nearest pending approval (delegation or topic) and hides automatically when all pending cards are visible.
  - Removed the top `Disk / RAM / CPU` radar strip (`#scoutPcStrip`) from the `AgyScout` tab; moved Scout toggles (`PC analysis`, `Topic news`, `Push`, `Screenshots`, `Scan PC now`) into **`AgyHub → Settings → AgyScout Settings`**.
  - Unified topic proposals and approvals inline inside the chat stream (removed the separate side Topic Subscriptions card), added inline markdown rendering (`**bold**`, `` `code` ``), and added `Read` / `Screen` log filter chips.
- **Antigravity → AgyScout Reply Routing & Calmer Topic Proposals:**
  - `Antigravity` responses to Scout-delegated tasks now return to `AgyScout` (`delegation_result` mode) instead of posting raw output straight to the user, with fallback summary when `ok=True` and `answer is None`.
  - Reduced topic proposal frequency to `MAX_PENDING_TOPICS=1`, `6 h` (`Balanced`) / `2 h` (`Active`) / disabled (`Quiet`), quietly with `notify=False`.
  - Added opt-in `scoutPushEnabled` push delivery toggle.
- **Soft Default Language Propagation (`nevada`, `commentator`, `agydive`, `prompt_builder`, `scout`):**
  - Propagated `ui_language` cleanly on startup (`project_agy.py` → `agydive.set_language`, `nevada/brain.py` → `ScreenCommentator` init & lazy creation, plus snake_case/camelCase `_cfg_get` fallback) and synced custom `assistant_name` into `ScreenCommentator`.
  - Converted **every** English prompt instruction from strict lock (`ONLY in natural English` / `Reply in en`) to a **soft default**: modules default to English when Project AGY is set to English, while still replying in the user's language if the user writes/speaks in or asks for another language.
- **AgyPhone `2.4.0beta3` (`versionCode = 25`):**
  - Bumped version and fallback string (`2.2.8` → `2.4.0beta3`).
  - `PrefsStore` defaults `assistantName` to empty string so server name wins on fresh pairing; `MainActivity` sends `assistantName` only when actually changed.
  - `BridgeConnectionService` adds HTTP fallback on `CMD_SCOUT_TOPIC_ACTION` plus `!isAppInForeground` and `notify` gates on WebSocket/HTTP notifications.
  - `ChatScreen` localizes inline delegation statuses and auto-scrolls to the latest message on opening the Scout tab.

### Fixed — 7-Audit Critical, Security & Legacy Bugfix Sweep
- **Core (`core/config.py`, `updater.py`, `models_downloader.py`, `state.py`, `load_monitor.py`, `tunnel.py`, `chimes.py`):**
  - Fixed critical bool-coercion bug where string `'False'` evaluated truthy for `scoutPcScanEnabled`, `scoutNewsEnabled`, `scoutPushEnabled`, and `scoutScreenshotsEnabled` (+ explicit `bool(...)` in `to_dict()`).
  - `updater.py`: `_SafeAuthRedirect` strips `Authorization` headers on cross-origin 302 redirects and uses non-interactive `GIT_TERMINAL_PROMPT=0` / `GCM_INTERACTIVE=never` for `git pull`.
  - `models_downloader.py`: extracts `tar.bz2` inside `models/.downloads` (fixes cross-drive `WinError 17`), discards/retries HTTP `416`, and fails on truncated downloads (`read < total`).
  - `state.py`: catches `TimeoutExpired` around graceful `taskkill` so `/F` always runs, and guards PID `int()` parsing.
  - `load_monitor.py`: added `_override_gen` race guard between manual override and `tick()`, updating `_auto_active` only after `_set_gaming_fn` succeeds.
  - `tunnel.py`: serialized `on_url` with `stop()` via `_cb_lock` and used per-generation `.part` temp files.
  - `chimes.py`: bracketed `OutputStream` with `register_output_stream_active(+1/-1)`.
- **Power & Extra Tools (`core/power_tools.py`, `core/extra_tools.py`):**
  - Prefixed `_run_ps_json` with UTF-8 `[Console]::OutputEncoding` (fixes garbled Cyrillic across PowerShell tools).
  - Loaded `[Windows.Globalization.Language]` WinRT type in `pc_ocr`; guarded `port_pid <= 0` in `check_processes`; made `ClipboardHistoryStore._save` atomic; consolidated `keep_awake` onto a single dedicated `agy-keep-awake` thread owning `SetThreadExecutionState`.
  - `audio_device_ctl(set_default)`: fixed flow filter, regex escaping, and `Groups[1].Value`.
  - `winget_check` & `gpu_sensors`: added returncode checks and guarded WMI fallback.
  - `window_snap`: uses monitor work area (`GetMonitorInfoW().rcWork`).
  - `archive_helper`: non-empty path checks, skips self-zipping, UTF-8 `tar` handling.
  - `qr_tool`: `generate` now reuses pure-Python `bridge.qr`; `decode` uses `np.fromfile` + `cv2.imdecode` for Unicode/Cyrillic paths.
  - `diff_preview`: non-empty path checks and streaming SHA-256 hashing.
  - `adb_quick`: explicit UTF-8 subprocess decoding.
- **Bridge, Security & QR (`bridge/qr.py`, `pc_fast.py`, `agy_runner.py`, `call_manager.py`, `scout_connectors.py`, `scout_reader.py`, `scout.py`, `server.py`):**
  - `qr.py`: fixed transposed ISO/IEC 18004 copy-1 format bits around top-left finder pattern.
  - `pc_fast.py`: escapes Unicode curly quotes `\u2018`–`\u201b` inside `_escape_ps()`.
  - `agy_runner.py`: non-blocking `_kill_process_tree_async` and `_abort()` cleanup in `_runner()` `finally` when `proc.returncode is None`.
  - `call_manager.py`: routes dashboard `user_to_agent` Web Call audio solely to that dashboard client instead of hijacking paired phones.
  - `scout_connectors.py`: strict Discord HTTPS webhook check, `_mask_connector` masks RSS/ICS URLs to hostname + `urlSet`, dedups `poll_readers` under `_lock`, and prevents Telegram/Discord cross-leak via `broadcast_push(..., types=...)`.
  - `scout_reader.py`: redacts `webhookUrl`, `updateGithubToken`, `user:pass@`, and partial PEM blocks; blocks `config.json`, `scout_connectors.json`, and `keystore.properties` in `fs_read`; `_is_public_url` blocks all non-global IPs including CGNAT/Tailscale `100.64.0.0/10` (with safe `getattr(ip, "ipv4_mapped", None)`); `_SafePublicRedirect`; rejects leading `-` and adds `--end-of-options` in `git_read`; SQLite 4 s `set_progress_handler` deadline; redacts `log_tail`, `ui_tree`, `clipboard_read`, and `_fs_read` before slicing; fixes `startLine > len(lines)`; typed Win32 `HWND` ctypes; post-grab sensitive-window recheck.
  - `scout.py`: serialized `step()` with `_step_lock`; `clear()` cancels `_delegate_tasks` and clears `inspections`/`last_scan`/cooldowns; `rev` guards across `readRequests` loop and `scan_screen`; safe `self.tasks.get(key)`; skips false cooldown on failed `scan()`.
  - `server.py`: inverted `allowPcCommands=false` to strict read-only allowlist; `push_notify` enforces `types=allowed_types`; `voice_speak` checks `agyQuickTask` module gate; Android WS dedup by `device_id`; `_restore_timers()` re-persists pruned list; case-insensitive `diveDeepModel` normalization; live `ui_language` propagation to `nevada` & `agydive`.
- **AgyHub Web UI & Desktop Shell (`bridge/public/*`, `desktop-hub/main.js`):**
  - `withTokenUrl()` blocks `javascript:`/`data:` URLs and appends tokens only to same-origin requests; replaced inline `deleteTimer` handler (removes XSS vector); `scoutPendingBadge` sums delegations + topics; HTTP `/api/config` fallback on `toggleScoutSource`; `applyConfigToUi()` syncs Scout toggles; `scout_status` preserves scroll offset when user scrolls up.
  - `desktop-hub/main.js`: edition-aware `Start Project AGYstorm.vbs`, guarded tray `Reload` + `restore()`, popup `did-create-window` guards, `try/catch` around `loadURL` → `errorHtml()`.
- **Legacy Nevada, Voice & AgyDive Fixes:**
  - `voice/stt_unified.py`: added missing `logging`/`log`, tracked `_ACTIVE_INPUT_STREAMS` in `reinit_portaudio_if_idle`, initialized `_stream_samplerate`/`_resampler` and flushed queue before `s.start()`.
  - `voice/tts_unified.py`: guarded `stream.abort()` with `AUDIO_IO_LOCK`, skips Russian Piper for English text (SAPI fallback), handles `RPC_E_CHANGED_MODE`.
  - `voice/engine.py`: added missing `import re`, gated `known_greetings` behind `tts_recent`, derived `_gigaam_corroborates` word-prefix stems from active `assistant_name`.
  - `voice/wake.py`: added `assistant_name` property and `is_default_assistant_name()` method (fixing `AttributeError` in GigaAM cross-check).
  - `nevada/router.py`: removed bare `"не X, а Y"` vocab-poisoning regex, expanded `_WIN_ALL_STOP_RE`, checked `has_pending_confirm` before `_STOP_RE` (`"отмена"` cancels confirmation instead of stopping everything).
  - `nevada/extras.py`: hardened destructive delete check with `re.DOTALL` and `ri`/`del`/`erase`/`-r`/`-rec*`.
  - `nevada/brain.py`: `set_models()` updates `commentator`, `set_language()` & `assistant_name` sync with `ScreenCommentator`, snake_case/camelCase `_cfg_get`.
  - `nevada/acp_client.py`: `_cancelled` flag stops cancelled calls escalating to `fallback_model` or re-running empty `exit 0`.
  - `agydive/overlay/controller.py`: `elif self.config.on_pause_toggle:` stops `GUIDE`/`ACTION` snapping back to `Auto`.
  - `agydive/overlay/hud_window.py`: handles `WM_CAPTURECHANGED` (`0x0215`) to clear `_dragging`.
  - `agydive/overlay/theme.py`: mutates `DIVE_THEME` in place and updates `STATE_COLORS`.
  - `agydive/facade.py`: normalizes `diveDeepModel` (`off`/`none`/`""`), updates backend model without requiring `fallback_model`, restores `self._silent` in `exit_session()`, adds `set_language()`.
  - `agydive/engine/input_ctl.py`: retries `PostThreadMessageW` in `UserOverrideGuard.stop()`.
  - `project_agy.py`: `_on_interrupt` stops TTS only (no longer triggers full `panic_stop` killing `AgyDive`), maps HUD mode strings to `agydive_<mode>`, calls `set_wake_enabled()`, syncs `assistantName`, `uiLanguage` (including startup `agydive.set_language`), and `agydive.set_models()`.
- **MCP & Test Suite (`mcp/project_agy_mcp.py`, `core/test_core.py`, `bridge/test_bridge.py`, `bridge/test_scout.py`):**
  - Added `action_to_tool["check_processes"]` mapping in `mcp/project_agy_mcp.py`.
  - Updated tests for `52` MCP tools, TTS-only `_on_interrupt`, and `FakeImap.select` tuple return.

---

## [2.4.0beta2] - 2026-12-27

### Added — AgyScout Whole-PC Radar, Opt-In Topic Subscriptions & Audit Log
- **Modular Read-Only Whole-PC Scanners (`bridge/scout_scanners.py`, `bridge/scout.py`):**
  - `scan_system_health`: CPU, RAM, fixed-disk free space, top RAM consumers (name + MB only), and alerts.
  - `scan_storage_hotspots`: bounded read-only measurement of temp/cache directories and large files (> 250 MB) — **never deletes anything**.
  - `scan_registry_and_startup`: strictly `KEY_READ` Windows Registry audit for orphaned `Uninstall` entries (already-removed apps), broken `Run` startup targets, and installed app names — **never writes to the Registry**.
  - `scan_environment_signals`: top-level folder and recent download filenames (redacted, zero file contents read).
- **Consent-Gated Topic & News Subscriptions (`topics` + Google News RSS):**
  - `AgyScout` infers broad relevant topics from general PC/project/activity signals and **always asks consent first** (`proposed` → `Track` / `No` buttons or `/topic allow <id>` / `/topic mute <id>`).
  - External HTTPS RSS feeds are fetched **only** for `approved` topics with headline deduplication and per-source toggles (`scoutPcScanEnabled`, `scoutNewsEnabled`) + manual **Scan PC now** (`/scan`, `POST /api/scout/scan`, WS `scout_scan_now`).
  - Added PC Radar summary strip, Topic Subscriptions card, and extended log filter chips (`PC`, `Disk`, `Registry`, `News`, `GitHub`, `Model`, `Tasks`, `Delegate`, `Error`) in both **AgyHub** and **AgyPhone**.
- **Persistent, Live-Streaming AgyScout Audit Log (`bridge/scout.py`, `bridge/server.py`, `AgyHub`, `AgyPhone`):**
  - Records every `lifecycle`, `scan` (repo, commit SHAs/titles, issue/PR refs, latency, or HTTP error), `context`, `model` (pass, escalation, elapsed ms, failures), `reply`, `skip`, `task`, `chat`, `error`, and `delegate` event in `data/scout.json` (`auditLog`, capped at 300 entries, every text field redacted through `excerpt()`).
  - Streams live entries over WebSocket (`scout_log`) and exposes authenticated `GET /api/scout/log?limit=200`.
  - Added filterable **Activity Log** cards/dialogs in both **AgyHub** (`#tab-scout` → `Лог действий AgyScout`) and **AgyPhone** (`Лог` / `Log` button with category chips: `All`, `Scan`, `Model`, `Task`, `Delegate`, `Error`).
- **Explicit User-Permission-Gated Delegation (`AgyScout` → `Antigravity`):**
  - `AgyScout` itself stays strictly in `--sandbox --mode plan` (`allow_pc_commands=False`) and can **never** run Antigravity automatically.
  - Model `delegateProposal` JSON suggestions or user `/delegate <task>` commands create a `pending` request (`data/scout.json` → `delegations`, max 5 pending) and send an urgent notification to AgyHub & AgyPhone.
  - Added `Approve` / `Decline` controls in **AgyHub** (side card + amber tab badge) and **AgyPhone** (inline top banner + `Approvals (N)` dialog), chat commands `/approve <id>`, `/reject <id>`, `/log`, `/delegate <task>`, WS `scout_delegation_decision`, and REST `POST /api/scout/delegations/{id}/approve|reject`.
  - Atomic `pending → running` transition prevents double-dispatch; declining never executes anything; runs approved tasks via `run_agy_prompt` respecting `allowPcCommands`, `agyMode`, `chatModel`, and `workspaceDir`.
- **Independent AgyScout Activity & Monitoring Power Levels (`core/config.py`, `bridge/scout.py`, `bridge/server.py`, `AgyHub`):**
  - **Message Activity (`scoutActivityLevel`)** — `low` (`Quiet`, ≤ 2 h), `medium` (`Balanced`, ≤ 30 min), `high` (`Active`, ≤ 10 min). Controls how often Scout messages the user proactively (suppressed findings still get recorded in the Activity Log).
  - **Monitoring Power (`scoutMonitoringPower`)** — `low` (`Eco`: 15 min scan / 15 min analysis / 3 h deep cooldown), `medium` (`Standard`: 5 min / 5 min / 1 h), `high` (`Max`: 1 min / 2 min / 20 min). Controls how aggressively Scout actually scans GitHub, runs background analysis, escalates, and steps tasks.
  - Exposed as two 3-way segmented controls in **AgyHub → AgyScout** with a dynamic GitHub interval badge (`15 min` / `5 min` / `1 min`) and live hot-apply.

### Fixed — AgyScout Baseline Audit (`2.4.0beta1` Follow-Up)
- Added `core.ssl_utils.get_ssl_context()` (`certifi`) to `github_snapshot()`.
- Added empty-`repo` guard (`"No repo"`) so unconfigured repos skip gracefully instead of throwing `ValueError` every 5 minutes.
- Persisted `data/scout.json` immediately on `scan()` (`self.save()`).
- Stopped `AgyScout.close()` from writing spurious `"AgyScout stopped"` logs when Scout was never started.
- Added an actionable HTTP `401`/`404` hint in the Activity Log when a private repo lacks GitHub access.
- Added non-interactive `git credential fill` (`GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never`) fallback to `core.updater.resolve_github_token()` so detached background `AgyScout` and the updater can read private GitHub repos using an existing Git Credential Manager sign-in even when `gh` is not on system `PATH`.
- Updated **AgyPhone** to **`2.4.0beta2` (`versionCode = 24`)** and fixed stale `2.2.8` settings footer string.

## [2.4.0beta1] - 2026-12-27

- AgyHub now shows all five modules in one row with a shorter Scout description. The desktop app bypasses the HTTP cache so upgrades load the current interface.
- Added optional AgyScout with a dedicated synchronized AgyHub and AgyPhone chat, GitHub monitoring, proactive suggestions and resumable analysis tasks.
- Added per-role model and effort selection backed by `agy models`. AgyDive and Scout have independent deep passes. AGYstorm keeps XHigh disabled.
- AgyPhone 2.4.0beta1 (code 23) routes Scout notifications, taps and direct replies to the Scout conversation. The bridge also uses the existing offline queue and Windows toast.
- Fixed beta version ordering so a later stable 2.4.0 can replace this build.

## [2.3.4] - 2026-12-27

### Changed & Fixed — Wake-Word False-Positive Elimination
- **Root Cause Found in Live Logs:** Every false trigger originated from Whisper's biased hotword/prompt rescue echoing bare `"Невада."` on casual background speech (`hotwords="..., Невада, ..."` with no confidence filter), plus `Antigravity` / `AgyDive` being enabled as standalone wake words by default.
- **Default Wake Actors Restricted to Assistant Name (`voice/engine.py`, `core/config.py`, `project_agy.py`):**
  - Changed default `wakeActors` / `VoiceConfig.wake_actors` from `("nevada", "antigravity", "agydive")` to **`("nevada",)`** so mentioning **`Antigravity`** or **`AgyDive`** in conversation no longer wakes the microphone (delegation still works via `"Невада, попроси Antigravity ..."` / `"Невада, открой AgyDive"`, and opt-in remains available via `wakeActors` in `data/config.json`).
  - Synced `core/__init__.py` `__version__` to **`2.3.4`** so startup logs match the release version.
- **Default Wake-Word Engine Switched to Unbiased `Whisper` (`voice/engine.py`, `voice/stt_unified.py`, `core/config.py`, `project_agy.py`):**
  - Added `wakeEngine: "whisper"` default for `AGY` (`"gigaam"` for CPU-only `AGYstorm` and Gaming Mode / unloaded Whisper fallback).
  - Added `unbiased=True` mode to `WhisperTurboStt` stripping `hotwords` and `initial_prompt` completely during wake checks and rejecting segments with `no_speech_prob > 0.55` or `avg_logprob < -1.15`.
- **Multi-Layer Anti-False-Positive Defense (`voice/engine.py`, `voice/wake.py`):**
  - **Acoustic confidence guard:** Rejects Whisper wake hits when `no_speech_prob > 0.45` or `avg_logprob < -1.05`.
  - **Dual-engine cross-check on bare standalone wakes:** When Whisper hears a standalone wake word (`cmd == ""`) and `GigaAM` is ready, rejects if `GigaAM` heard unrelated speech with zero phonetic overlap (or requires strict exact high-confidence Whisper when `GigaAM` heard `<3` chars).
  - **Duration & cooldown guards:** Ignores clips shorter than `0.38 s` (`wake_min_duration_s`) and adds a `2.0 s` wake cooldown (`wake_cooldown_s`).
  - **Tightened `WakeWordDetector`:** Removed noisy single-word variants (`невага`, `невана`, `невара`, `неваро`, `невата`, `невад`, `евада`, `нивадо`, `неведо`) and blocked fuzzy/phonetic matches on standalone/trailing wake hits.

---

## [2.3.3] - 2026-12-26

### Fixed — Out-of-the-Box Voice & UI Polish Report
- **Automatic STT Fallback to `GigaAM` + Downloadable `Whisper Turbo` (`voice/engine.py`, `core/models_downloader.py`, `AgyHub`):**
  - When a user selects `whisper_turbo` / `whisper_large_v3` / `smart` before its weights are downloaded (`whisper.ready == false`), `_effective_command_engine()` automatically falls back to `gigaam` (if `gigaam.ready == true`) **without overwriting the user's chosen `sttEngine`**.
  - Added `whisper_turbo` (`deepdml/faster-whisper-large-v3-turbo-ct2`, `~1.6 GB`) to `MODEL_CATALOG`, added `STT_ENGINE_TO_MODEL`, hot-loads newly selected STT engines asynchronously in `set_stt_engine()`, and shows a 1-click download warning right under `#cfgStt` in `AgyHub`.
- **Accurate `silero_v5_ru` Installation Check & Cyrillic Windows Path Safety (`core/ssl_utils.py`, `core/models_downloader.py`, `voice/tts_unified.py`):**
  - `installed` now checks that an actual `v5_ru.pt` weight file exists and exceeds `50 MB` (never returning `true` from an empty repo folder).
  - Redirects `TORCH_HOME` / `torch.hub.set_dir()` to an ASCII-safe directory when the Windows user profile contains non-ASCII/Cyrillic characters (fixes C++ `fopen errno 2`), and adds a 120 s cooldown in `UnifiedTTS` so missing Silero falls back cleanly to `local_piper` / `sapi` without log spam.
- **Clear `Phone offline` Badge & `agy.exe` Banner (`bridge/server.py`, `bridge/public/index.html`, `bridge/public/app.js`, `nevada/brain.py`):**
  - Renamed header badge from confusing `Оффлайн` / `Offline` to **`Телефон оффлайн` / `Phone offline`** (and `Телефон онлайн` / `Phone online`).
  - Added `agyCliFound` / `agyCliInstallCmd` in `/health` and `/api/status`, an amber install banner in `AgyHub` when `agy.exe` is missing, and clean `FileNotFoundError` logging in `nevada/brain.py`.

---

## [2.3.2] - 2026-12-26

### Added
- **Whisper `large-v3` & `Silero TTS v5` Included in Base `AGY` Package (`core/models_downloader.py`, `INSTALL_WITH_ANTIGRAVITY.md`):**
  - Updated `MODEL_BUNDLES["all_core"]` to include **`whisper_large_v3`**, **`silero_v5_ru`**, `gigaam`, `silero_vad`, and `ru_RU-irina-medium` (while keeping `all_storm_core` lightweight without Whisper `large-v3` or Silero v5).
  - Split speech model downloader into **Speech Recognition (STT)** (`silero_vad`, `gigaam`, `whisper_large_v3`) and **Speech Synthesis (TTS)** (`silero_v5_ru`, `ru_RU-irina-medium`, `ru_RU-dmitri-medium`, `en_US-amy-medium`, `en_US-ryan-medium`) with dedicated `all_stt` and `all_tts` buttons in `AgyHub`.
- **Explicit Dependency Links (`Modules ↔ MCP Tools ↔ Speech Models`):**
  - Disabling a parent module (`agyDive`, `agyPhone`, `agyQuickTask`) now automatically locks and dims all linked MCP tools inside `AgyHub → Modules` with a `Requires: <Module>` badge and updates effective active counts (backend + `mcp/project_agy_mcp.py` enforce `voice_speak` → `agyQuickTask` as well as `agydive_task`/`tester` → `agyDive`, `nevada_command` → `agyQuickTask`, `phone_*` → `agyPhone`).
  - Speech models expose `usedBy` badges (dimmed when their parent module is OFF), and `AgyHub → Settings → Voice` warns with a 1-click download button if the selected voice's backing model isn't installed yet.
- **HTTP `Range` Resume & Per-Model Retry Button (`core/models_downloader.py`, `AgyHub`):** Preserves `.part` downloads on failure, resumes via `Range: bytes=<offset>-` (`206 Partial Content` / `416`), and shows a **Retry / Повторить** button for failed downloads.

### Fixed — External Clean-Install Tester Report
- **SSL `CERTIFICATE_VERIFY_FAILED` (`core/ssl_utils.py`, `core/models_downloader.py`, `core/updater.py`, `core/tunnel.py`, `core/power_tools.py`, `requirements*.txt`):** Added shared `certifi` CA helper (`get_ssl_context()` / `apply_certifi_env()`) and wired it into `urllib`, `torch.hub.load`, and `huggingface_hub.snapshot_download` (plus added `certifi>=2024.0.0` to requirements).
- **`AgyHub.lnk` Auto-Starts Backend (`desktop-hub/Launch AgyHub Desktop.bat`):** Checks `http://127.0.0.1:<port>/health` and launches `Start Project AGY.vbs` (or `Start Project AGYstorm.vbs` for `agystorm`) detached via WMI `Win32_Process.Create`, waiting up to 12 s before opening the UI.
- **Friendly Missing `agy.exe` Error (`agydive/agent/acp_client.py`):** Detects missing `agy` before `Popen` and raises a clear message with install & login commands instead of raw `[WinError 2]`.
- **PowerShell 5.1 UTF-8 JSON Responses (`bridge/server.py`):** Added lightweight ASGI middleware appending `; charset=utf-8` to `Content-Type: application/json` responses.
- **Installer Guide Fixes (`INSTALL_WITH_ANTIGRAVITY.md`):**
  - Launch the AGY server strictly via **`Invoke-CimMethod -ClassName Win32_Process -MethodName Create`** so it is **not** a child process of Antigravity and keeps running in the background after shell exit.
  - Fixed `agy-console` relative path (`..\agy-console`), exact `sync_to_gemini_md` tuple-unpacking one-liner, `gh` CLI check/install (`GitHub.cli`), Whisper `large-v3` + `Silero v5` bundle details, and `5–10 min` `pip install` warning.
- **Version Assertion Fix (`bridge/test_bridge.py`):** Compare `/api/status` version against `BridgeServer.VERSION` dynamically (caught `2.3.0` vs `2.3.1` CI failure).

---

## [2.3.1] - 2026-12-26

### Added
- **Hybrid `Vision + Windows UIA` Text & Formatting Reader (`agydive/agent/uia_context.py`, `agydive/agent/config.py`, `agydive/agent/orchestrator.py`):**
  - Zero-dependency persistent background PowerShell STA worker (`UIAutomationClient`, loaded once at startup, `~55 ms` per snapshot on Chrome `contenteditable` with zero browser flags and zero CDP).
  - Streams a compact `[UIA]` context block alongside screenshots: focused element type/name, exact text bounded strictly inside the active control, inline formatting runs (`[B]...[/B]`, `[I]...[/I]`), caret/selection range with `FontWeight` (`B=ON/OFF`), `IsItalic`, `FontName`, `FontSize`, hex color, and nearby toolbar `TogglePattern` states (`ON/OFF` + normalized coords).
  - Masks password fields (`IsPassword=true` → `<password>`), gracefully returns empty on games/canvas/non-Windows/timeouts, skips expensive char-stepping on read-only pages, and adds `uia_context_enabled: bool = True` toggle in `AppConfig`.
  - Updated `SYSTEM_PROMPT_RU` so `AgyDive` trusts `[UIA]` over pixel guesses before clicking stateful toggles (e.g. `B` / `ctrl+b`).
  - Verified on real 27-rule multi-step stress test with **visible crimson `AgyDive` overlay** (`overlay=True`, `exclude_from_capture=True`): `41` live `[UIA]` snapshots with `0` errors, **`Rule 1 → 9` in `12.5 s`**, **`Rule 11 → 25` in `58.3 s`** (faster than `v2.2.9.1` `61.9 s`, `exp4` `146.1 s`, and `v2.3.0` `93.0 s`), reaching **`19/27` (`Rule 26`) in `185.0 s`** (`41` steps vs `100` steps / `457.9 s` in `v2.3.0` — **`2.48×` faster**, zero bold-toggle oscillation).

### Fixed
- **`WATCH` Timeout Aborting Continuous Tasks (`agydive/agent/orchestrator.py`):** Added single-timeout recovery (`watch_timeout_streak < 1`) in `continuous=True` mode so a silent `WATCH` timeout returns control to the model with a `[UIA]` diagnostic nudge instead of prematurely terminating the entire multi-step run, and instructed the model not to call `WATCH` after instant text input/clicks.
- **Unit Tests (`agydive/agent/test_agent.py`):** Added `TestUiaContext` covering mixed bold/italic run collapsing, selection formatting, password masking, noise filtering, and prompt injection (`32/32 OK`).

---

## [2.3.0] - 2026-12-26

### Added & Improved — `AgyDive` Universal Upgrades
- **Bounded Mid-Task ACP Session Rotation (`agydive/agent/orchestrator.py`, `agydive/agent/config.py`):** Rotates long continuous/multi-step ACP sessions every `10` screenshots (`session_max_images=10`, `session_rotate_turns=24`, `continuous_max_steps=100`) while carrying forward a compact rolling step ledger + current goal — prevents the 2.5s → 19s latency creep on long 20–100 step tasks (`stalls >10s` cut from `19` to `4`, max stall `20.3s → 11.3s`, late steps `3.0–3.7s`).
- **Stray Trailing Punctuation Cleanup in `KEY` Combos (`agydive/agent/dsl.py`):** Strips accidental trailing `}` / `]` / `>` / `` ` `` / `;` / `,` from hotkey combos (e.g. `KEY ctrl+b}` → `ctrl+b`).
- **Adaptive `dense_mode` Auto-Decay:** Drops capture resolution back from `1280×720@q68` to fast `scout` (`800×450@q52`) after 2 consecutive clean progressing steps (unless user explicitly requested text/detail).
- **Rolling Cross-Step Memory & No-Op Loop Detector:** Maintains an 8-step rolling summary across turns, nudges the model immediately when the exact same action produces no screen change, fixes soft-redirect hints being overwritten by empty-output retries, and tunes `settle_delay_ms=90` / `cursor_glide_ms=55`.
- **Sharper Universal Prompting:** Keyboard selection/verification guidance for editors and clean search-engine fallback if a search engine shows a CAPTCHA (never bypassing CAPTCHAs).

### Fixed — Comprehensive Multi-Agent Security & Reliability Audit (`core/`, `bridge/`, `agydive/`, `nevada/`, `voice/`, `mcp/`, `desktop-hub/`, `android/`)
- **Critical Security Fixes:**
  - Blocked localhost **CSRF** (`bridge/server.py`: `Origin`/`Sec-Fetch-Site` + `Content-Type` validation on loopback mutations) and **CSWSH** on `/ws?client=dashboard`.
  - Fixed **path traversal** in `CheckpointManager._safe_name()` (`core/power_tools.py`: `.`/`..` could delete parent `data/` directory) + containment checks on `restore()`.
  - Fixed **Android Bearer token leak** on external URLs (`ChatScreen.kt`: `sameOrigin()` check) and added confirmation dialog before exported `agyphone://pair` / `projectagy://pair` deep links overwrite server/token (`MainActivity.kt`).
  - Hardened **`desktop-hub/Launch AgyHub Desktop.bat`** (env-var config path, strict integer port validation, quoted URLs) and **`desktop-hub/main.js`** (exact `URL.origin` comparison, integer port check, `2xx` health check, `spawn` error handler).
  - Hardened **`AgyDive` SafetyGate & DSL** (`safety.py`, `dsl.py`): stops remaining actions in a streamed batch after `ASK`; blocks `lalt+f4`, `ralt+f4`, `winright+r`, `shift+alt+f4`, `irm | iex`, `rm -r -f`, and risky `LAUNCH` targets (`wt.exe`, `msconfig`, `taskkill`, `netsh`, `.bat/.ps1/.vbs`).
  - Enforced `allowPcCommands=false` on mutating `/api/pc/{action}` endpoints and matched voice-privacy masking on `GET /api/history`.
- **Stability, Concurrency & Resource Fixes:**
  - Fixed **`timelapse.py` FFmpeg stderr pipe deadlock** (`-loglevel error`, stderr reader thread, kill/wait zombie cleanup, removed stray `return False` in `finally`).
  - Fixed **`pc_ocr()` fd leak** and PowerShell stream disposal (`core/power_tools.py`).
  - Fixed **`ModelDownloader`** concurrent extraction race + atomic swap + `.part` cleanup; **`CloudflareTunnelManager`** `on_url` generation race + unexpected exit clear + `.exe.part` cleanup.
  - Fixed **`updater.py`** transactional rollback on partial copy failure and empty `gh auth token` `IndexError`.
  - Fixed **`prompt_builder.py`** string `"false"` coercion, reversed marker crash, and thread-safe temp file naming; **`config.py`** `_parse_bool` for `modules`.
  - Fixed **`orchestrator.py`** steering discarded during `WATCH`, turn-level soft-redirect cap, `guard.disarm()` before `continue`, `WAIT` forcing continuation, and stale `loop_warning` clearing.
  - Fixed **`dsl.py`** comma-joined coords with `y < 100` (`CLICK 500,50`), colon without space (`SAY:Привет`), and mid-line `| SAY` delta slicing; **`fast_path.py`** mute regex precedence; **`capture.py`** DXGI BGRA format check and GDI DC guard; **`acp_client.py`** external `cancel()` check and non-nested lock on timeout.
  - Fixed **`voice/` & `nevada/`**: `EnergyVAD.set_end_silence_ms()` (real 340ms fast-wake!), `tts_unified.py` `is_speaking` race + Russian app-launch language detection, `personal_vocab.py` transient IO wipe protection, `router.py` `"запомни кто-то"`/`"поэтом"` false vocab pollution, `commentator.py` pre-speak guard re-check, `brain.py` expired confirmation re-check, `wake.py` vocab aliases for custom names, `stt_unified.py` watchdog exception guard.
  - Fixed **`mcp/project_agy_mcp.py`**: `pc_run_admin` quoting with spaces in `%TEMP%` and keeping temp files on UAC timeout, `_check_tool_allowed` cache key & fail-safe on parse error, `_pc_call` offline fallback for 11 power tools, and `tester(action="start", goal=...)` timeout.
  - Fixed **`bridge/` & `app.js`**: chat cancel identity race, WebPhone Accept button hidden by `call_ringing`, `screenshotBase64` escaping, `JSON.parse` guard, `prompt_config_updated` WS handler, `call_ended` audio/mic cleanup, double-`finish()` guard, `setInterval` poll leak cleanup, missing `_apply_config_patch` fields, `tray.py` `wndproc` guard + `lparam & 0xFFFF`, `events.py` unawaited coroutine cleanup.
  - Fixed **`android/`**: `AppUpdater` requires SHA-256 + `runCatching(startActivity)`, `MainActivity` downsampled image picker + `finally` recycle, `ChatScreen` streaming MP4 download + full-URL cache hash, `NotificationActionReceiver` FGS `try/catch`, `PrefsStore` persisting `assistantName`.

---

## [2.2.9.1] - 2026-12-26

### Fixed
- **Python 3.12 Crash in `AgyDive` (`agydive/overlay/win32_layered.py`):** Replaced `wintypes.HCURSOR` (missing in Python 3.12 `ctypes.wintypes`) with `wintypes.HANDLE` on lines 296, 297, and 299. AST scan confirmed zero remaining missing `wintypes` attributes across the codebase.
- **UTF-8 `mojibake` in Logs (`project_agy.py`, `Start Project AGY*.bat`):** Reconfigured `sys.stdout` / `sys.stderr` to UTF-8 (`errors="replace"`) on startup and added `PYTHONUTF8=1` + `PYTHONIOENCODING=utf-8` to all launch `.bat` scripts.
- **Silent Subsystem Import Failures (`project_agy.py`, `bridge/server.py`, `AgyHub`):** Upgraded `_try_build_agydive` / `_try_build_nevada` to log `ERROR` with full tracebacks, store exact `subsystemErrors` in `/health` and `/api/status`, and display a red error banner inside `AgyHub` when a subsystem fails to load. Also logged exit PID + signal/reason cleanly.
- **Config ↔ System Prompt Desync (`core/prompt_builder.py`, `bridge/server.py`, `mcp/project_agy_mcp.py`):** Automatically suppresses prompt sections whose backing module or MCP tool is disabled (`tester_push`, `calls_policy`, `limit_control`, `admin_no_deflect`, `voice_speak_caution`), appends a crisp disabled list (`НЕ вызывай!`), exposes `blockedReason` badges in `AgyHub → Modules`, and auto-syncs `GEMINI.md` managed markers when modules/tools change.
- **Rich MCP Diagnostics & Smaller Payloads (`mcp/project_agy_mcp.py`):** `disabled` errors now include the exact `AgyHub` URL (`http://127.0.0.1:<port>/ → Modules`), live `serverOnline` probe, and any `subsystemErrors`. `agydive_task` and `tester` now save inline `screenshot_b64` to `data/screenshots/` and return `screenshot_path` instead of dumping 30+ KB base64 inline (opt-in via `include_screenshot_b64=True`). `agy_switch_mode` can also toggle `agyDive` / `agyPhone` / `agyQuickTask`.
- **Safer Paint Behavior (`agydive/agent/orchestrator.py`):** Instructed `AgyDive` to deselect shapes via `KEY esc` (never fixed empty-canvas clicks while Fill/Brush/Shape is active), inspect contours before Fill, and avoid wiping the whole canvas with `ctrl+a` + `delete` for small fixes.
- **Installer Docs & Source-Only GitHub Releases (`INSTALL_WITH_ANTIGRAVITY.md`):** Added tips for Python 3.12+, removing duplicate installer folders, WinRAR `Inaccessible` extraction, `mcp_config.json` paths, and `host: "127.0.0.1"` when `AgyPhone` is unused. Removed the 4 legacy installer zip archives from GitHub Releases (`v2.2.9` & `v2.2.9.1`).

---

## [2.2.9] - 2026-12-26

### Added
- **Modular Toggleable System Prompt for Antigravity (`core/prompt_builder.py`, `AgyHub → Modules`, `bridge/agy_runner.py`, `mcp/project_agy_mcp.py`):**
  - Split Antigravity's Project AGY instructions into 7 independent toggleable sections (`mcp_awareness`, `mcp_proactive`, `tester_push`, `calls_policy`, `limit_control`, `admin_no_deflect`, `voice_speak_caution`), each with editable text + reset-to-default, custom extra prompt text, master on/off switch, live assembled preview, and safe marker-based sync to `GEMINI.md` (`<!-- PROJECT_AGY_PROMPT_START -->` / `<!-- PROJECT_AGY_PROMPT_END -->`, preserving user rules outside markers).
  - Wired into `GET/POST /api/prompt-config`, `bridge/agy_runner.py` (chat, voice calls, background tasks), and `mcp/project_agy_mcp.py` (`_load_dynamic_instructions()`).
- **Stop Commentator Mode with `1× Wake Word` (`project_agy.py`):**
  - Saying bare `"Nevada"` (or custom `assistantName`) once while `ScreenCommentator` is active immediately stops Commentator (plus active TTS) and opens the 4s listen window without calling the LLM; `"Nevada, <cmd>"` stops Commentator and runs the command right away. Preserves triple-wake restart and ignores random barge-in noise during `panic_stop("voice_interrupt")`.
- **GitHub Auto-Updater for Public & Collaborator Repos (`core/updater.py`, `AgyHub → System`):**
  - Added `GET /api/update/check`, `POST /api/update/apply`, and `POST /api/update/config` supporting both **public** repos (no token) and **private/Collaborator** repos (optional local `updateGithubToken` redacted from `/api/status`, env token, or `gh auth token`).
  - Supports `git pull --ff-only` for git checkouts and safe ZIP staging (path-traversal + symlink checks, backup to `data/update_backup/<ts>/`) preserving `data/`, `models/`, `*.jks`, `keystore.properties`, and `desktop-hub/node_modules/`.
- **`AgyHub` Electron Desktop Wrapper (`desktop-hub/`):**
  - Lightweight Electron shell (`main.js`, `package.json`, `icon.png`/`icon-storm.png`/`icon.ico`, `Launch AgyHub Desktop.bat`, `Create AgyHub Shortcut.ps1`) wrapping `http://127.0.0.1:8765/` without rewriting the UI, with auto-backend launch, dark Windows 11 titlebar, single-instance lock, system tray, external link routing, and automatic Edge/Chrome `--app=` fallback when `node_modules` isn't installed.
- **Interactive Installer Prompt (`INSTALL_WITH_ANTIGRAVITY.md`):**
  - Baked into the source root and release archives: turns Antigravity into an interactive installer that asks edition (`AGY` / `AGYstorm`), fresh vs upgrade, initial main modules, speech models, assistant name/language, Windows autostart, desktop `AgyHub` shortcut + Electron install, prompt sections, and GitHub updater config before executing every step.
- **Auto Gaming Mode Above 60% External CPU Load (`core/load_monitor.py`, `project_agy.py`, `AgyHub → Settings`):**
  - Zero-dependency Win32 `GetSystemTimes` + `GetProcessTimes` + Toolhelp32 process-tree monitor subtracting `AGY` and all its child processes. Enters Gaming Mode automatically when non-AGY CPU exceeds `60%` for 2 consecutive samples (~6s), exits after 4 samples `<= 45%` (~12s), respects manual overrides (120s cooldown), and exposes `autoGamingMode` toggle in `AgyHub → Settings`.

---

## [2.2.8.1] - 2026-12-26

### Changed
- **AgyDive Direct Launch & Fewer Confirmations (`agydive/agent/orchestrator.py`, `agydive/agent/fast_path.py`):**
  - Updated `SYSTEM_PROMPT_RU` so `AgyDive` always launches apps directly via `LAUNCH` (`mspaint.exe`, `notepad.exe`, `calc.exe`, `explorer.exe`, `chrome.exe`, `taskmgr.exe`, `ms-settings:`) or `FOCUS`/GUI clicks and actively avoids confirmation-triggering shortcuts (`KEY win+r`, `KEY win+x`, `KEY alt+f4`, `KEY ctrl+q`, `LAUNCH cmd/powershell/pwsh/regedit`).
  - Added a soft safety redirect (up to 2 nudges per turn) when the model attempts `KEY win+r` / `KEY win+x`: instead of interrupting the user with a yes/no prompt, `AgyDive` tells the model to use `LAUNCH` / Start menu directly (while preserving `SafetyGate`'s strict `needs_confirm=True` for `win+r` and all high-risk/destructive checks).
  - Added `mspaint`, `mspaint.exe`, and `паинт` fast-path aliases.
  - Bumped `AgyHub` badge to `v2.2.8.1` (`AgyPhone.apk` remains `2.2.8`).

---

## [2.2.8] - 2026-12-26

### Fixed
- **AgyPhone Timelapse Playback & External Sharing (`ChatScreen.kt`, `file_paths.xml`, `AgyPhone 2.2.8`, `versionCode=22`):**
  - Replaced detached `MediaController` (which floated outside `AlertDialog` at the bottom of the screen) with clean inline Compose controls inside the dialog (Play/Pause, seekbar `Slider`, clock, Restart).
  - Downloads MP4 timelapses once via authenticated `OkHttpClient` (`Authorization: Bearer`) into `cacheDir/timelapses/` for instant offline-capable local playback.
  - Added `<cache-path>` entries for `timelapses/` and `images/` in `res/xml/file_paths.xml` and switched **Open externally** to `FileProvider` `content://` URIs with `FLAG_GRANT_READ_URI_PERMISSION`, eliminating the `"Нет подключения к интернету"` error when launching external video players.
- **Frozen 1-Frame `10s` Timelapses & Smart Recall (`agydive/timelapse.py`, `agydive/facade.py`, `bridge/server.py`):**
  - Added H.264 `baseline` level `3.1` + 1s GOP (`-g 24 -keyint_min 24 -movflags +faststart`) for reliable Android MediaCodec seeking.
  - Raised `TimelapseRecorder(max_frames=120)` and captured a post-action `DONE` frame on single-step tasks so they produce a real before → after clip.
  - Skipped generating/overwriting `_last_timelapse` on pure `DONE` runs without real actions (e.g. `"Нет записи таймлапса"`).
  - Added smart timelapse recall in `bridge/server.py`: asking `AgyDive` to send/show the timelapse immediately returns the latest saved video instead of launching a pointless 1-step task.

### Added
- **Multi-Image Attachments in `AgyPhone` (up to 6 photos per message):**
  - Switched `PickVisualMedia` → `PickMultipleVisualMedia(6)` with background JPEG compression (`1280px`, quality `80`), horizontal thumbnail strip with individual `✕` remove chips, count badge (`N/6`), `+` button, multi-image bubble grid, and full-screen in-app image preview with `FileProvider` external sharing.
  - Extended `bridge/server.py` WS `chat_send` (`images[]`, keeping `imageBase64` backward compatibility), storing `attachments[]` and passing every image path into `Antigravity` / `Nevada` / `AgyDive` prompts (`read_file`).
  - Updated `AgyHub` (`bridge/public/app.js`) to render `attachments[]` and `/api/uploads/` images as clickable thumbnails instead of `<video>`.
- **Stronger Proactive `tester` & MCP Prompts:** Upgraded `bridge/agy_runner.py` (`build_agy_prompt` for both voice calls and chat), `mcp/ANTIGRAVITY_CALL_RULE.md`, `mcp/project_agy_mcp.py` (`SERVER_INSTRUCTIONS`), and `PROMPT_FOR_ANTIGRAVITY.md` to actively drive `tester`, `ui_tree`/`ui_action`, `pc_ocr`, `screen_wait_change`, `pc_run_admin`, `service_ctl`, `system_diag`, `active_context`, `shared_memory`, `pc_checkpoint`, `pc_toast`, and `check-limit`.

---

## [2.2.7] - 2026-12-26

### Added
- **In-App Timelapse Card & Single-Image Chat Attachments (`AgyPhone 2.2.7`, `versionCode=21`):** Parsed `attachmentUrl`, `mediaType`, `durationS`, and `steps` in `AgyPhone`, added `PickVisualMedia` single-image upload, added authorized `/api/uploads/{filename}` with traversal protection, and extended `AgyDive` timelapses to `10.0s`.

### Fixed
- Reverted accidental `prompt_text` substitution inside `_handle_call_speech` (`bridge/server.py`).

---

## [2.2.6] - 2026-12-26

### Security
- **Cloudflare Quick Tunnel Auth Bypass / RCE (`bridge/server.py`):** Added `_is_direct_localhost()` rejecting proxy headers (`CF-Connecting-IP`, `X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `X-Forwarded-Host`) and non-loopback `Host` headers on both HTTP and WebSocket auth.
- **`allowPcCommands=False` Bypass (`bridge/agy_runner.py`):** Never pass `--dangerously-skip-permissions` when `allowPcCommands=False`, even when `agyMode="auto"`.

### Fixed
- **14 Audit Bugs + 3 Minors (`AgyPhone 2.2.6`, `versionCode=20`):** Fixed `/api/pc/voice_speak` `self.cfg` HTTP 500; `project_agy.py` `on_toggle_silent` 1-arg `TypeError`; `nevada/brain.py` window control & `capture_full` fallback; `exit_session("module_disabled")` on disabling `agyDive`; `pcSilent`/`nevadaSilent` Android↔server mismatch; `models_downloader.py` `is_relative_to` + link rejection + `tokens.txt` same-file copy guard; `CloudflareTunnelManager` cancellation, watchdog timeout, exit code handling & `publicUrl` preservation; exact `tool_name` gating in `mcp/project_agy_mcp.py`; `AgyDiveController._busy` cleanup in `try/finally`; `wakeEnabled=False` preserved on module toggle; `call_manager.py` `ack_pending()` moved after successful call start; `SharedMemoryStore` cross-process lock + unique temp files; Android `call_ended` `callId` check + real `PackageInfo.versionName`; and Silero TTS thread lock + SSML `rate`.
- **Live IDE Plugin Labels:** Renamed `displayName`, `sidecar.json`, and `index.html` header inside the plugin to **`AgyConsole` / `AGYCONSOLE`**.

---

## [2.2.5] - 2026-12-26

### Fixed
- **Full-Screen Incoming Call Overlay on Unlocked Android 14–16 (`IncomingCallOverlay.kt`, `AgyPhone 2.2.5`, `versionCode=19`):** Added a lightweight native `TYPE_APPLICATION_OVERLAY` full-screen incoming call UI (matching `AGY` / `AGYstorm` themes, pulsing halo, `Accept / Decline`) shown automatically when `SYSTEM_ALERT_WINDOW` is granted and the screen is unlocked (bypassing Android 14–16 BAL blocks on background `startActivity()`).
- **Heads-Up Call Banner & Tap Action (`BridgeConnectionService.kt`, `AgyPhoneApp.kt`):** Bumped `CHANNEL_CALLS` to `agy_bridge_incoming_calls_v3`, removed `.setSilent(true)` (which suppressed heads-up call peeking on Pixel Android 16; replaced with `.setVibrate(longArrayOf(0))` while keeping channel sound `null` for `CallAudioManager`), and added `.setContentIntent(fullScreenIntent)`.

---

## [2.2.4] - 2026-12-26

### Added
- **`AgyHub` Redesign (`http://127.0.0.1:8765/`):** Renamed Control Center to **`AgyHub`** with an obsidian-black & `#E61C1D` red (or `#7A14FF` AGYstorm) brand header, matching red-black **`AGY`** SVG favicon, navigation tabs with live counts (`4/4` modules, active timers), 4-card Overview KPI status strip, sleek pill toggle switches, toast feedback, auto-fit active mode cards, and updated tray label (`Открыть AgyHub`).
- **Modular Subsystems & Per-Tool MCP Toggles:**
  - Added `modules` (`agyDive`, `agyPhone`, `agyConsole`, `agyQuickTask`) and `disabledMcpTools` in `core/config.py`, plus `GET/POST /api/modules` in `bridge/server.py` (immediately stops `AgyDive` / pauses wake word when toggled off and broadcasts `settings_updated`).
  - Added **Modules** tab in **`AgyHub`** with live 4-subsystem toggles and grouped toggles for all **35 MCP tools** (`PHONE`, `PC`, `CORE`, `POWER`) with search and `All ON / All OFF`.
  - Added live stat-cached gating in `mcp/project_agy_mcp.py` (`_check_tool_allowed`) and server route guards across `nevada_command`, `agydive_run`, `tester`, and `/api/pc/*`.
- **Real-Time Mobile Sync & Clear History (`AgyPhone 2.2.4`, `versionCode=18`):**
  - Turning off `AgyDive` or `AgyQuickTask` hides its mode pill and messages in `AgyPhone` (falling back to `Antigravity`); turning off `AgyPhone` pauses incoming call ringing.
  - Added `POST /api/history/clear`, WS `clear_history`, `BridgeStorage.clear_history()`, and a confirmation-guarded **`DeleteSweep`** clear icon button in `AgyPhone` (and **`AgyHub`** Chat / Call History) clearing messages and call logs on both phone and PC.

### Fixed
- Added `modules` and `disabledMcpTools` aliases to `_ALIAS_MAP` in `core/config.py` so saved modular states persist cleanly across server restarts.
- Fixed `AgyHub` `history_cleared` handler to clear `#callHistoryList` (previously targeted `#callHistory`) and synced `#chatTarget` / `#agentTestActor` options + `agydive` tab visibility when modules are disabled.
- Fixed `BridgeConnectionService.kt` clear-history HTTP fallback to use existing `httpExecutor` and `pollHttpClient` with non-deprecated `ByteArray(0).toRequestBody(null)`.

---

## [2.2.3] - 2026-12-26

### Fixed
- **Incoming Call Crash on Android 14 / 15 / 16 (Pixel 10 Pro):** Removed invalid `ActivityOptions.setPendingIntentBackgroundActivityStartMode(MODE_BACKGROUND_ACTIVITY_START_ALLOWED)` from `PendingIntent.getActivity(...)` and `startActivity(...)` in `BridgeConnectionService.kt` (which crashed immediately after ringtone playback began on API 34–36). Added a safe fallback `NotificationCompat` builder without `CallStyle`/`setColorized`.

---

## [2.2.2] - 2026-12-26

### Fixed
- **Android Back Button in Settings (`AgyPhone 2.2.2`, `versionCode=16`):** Added `BackHandler(enabled = showSettings)` in `MainActivity.kt` so pressing Back inside Settings returns to Chat instead of closing the app.
- **Android 13–16 Restricted Settings for Overlay Permission:** Added an **App Info / О прилож.** button and clear unlock hint (`App Info → ⋮ → Allow restricted settings`) beneath the `overlay` readiness item, and stopped showing the top Chat warning banner for `overlay` when `USE_FULL_SCREEN_INTENT` is already granted.

---

## [2.2.1] - 2026-12-26

### Added
- **In-App APK Update Checker & Installer (`AgyPhone 2.2.1`, `versionCode=15`):**
  - Added authenticated `GET /api/apk/info` endpoint in `bridge/server.py` (reads `apk_meta.json` or `android/app/build.gradle.kts`, caches by `(mtime, size)`, returns `versionCode`, `versionName`, `sizeBytes`, `sha256`, and `/api/apk`).
  - Added `AppUpdater.kt`, `FileProvider` (`res/xml/file_paths.xml`), and `REQUEST_INSTALL_PACKAGES` in `AndroidManifest.xml`.
  - Automatic background check on PC connect (works over LAN, VPN, and Cloudflare Tunnel), compact update banner in `ChatScreen.kt`, **Updates** card in `SettingsScreen.kt` (RU/EN), download progress bar, `SHA-256` verification, and one-shot unknown-app-sources permission resume (no cancel loop).
  - Release build script now generates `apk_meta.json` alongside `AgyPhone.apk`.
- **11 New Power MCP Tools (`24 → 35` total, `core/power_tools.py`):**
  - Added `ui_tree`, `ui_action` (Windows UI Automation), `screen_wait_change` (local zero-token pixel diff wait), `pc_ocr` (built-in WinRT OCR `ru` + `en-GB`), `service_ctl` (`Win32_Process.Create` detached launch + health/log tail), `system_diag` (CPU/RAM/GPU/disks/ports/top processes), `active_context` (foreground window + clipboard + recent Downloads), `pc_toast` (silent `0 dB` Toast), `voice_speak` (sparingly-used offline speech), `shared_memory` (`data/shared_memory.json`), and `pc_checkpoint` (save/restore clipboard, windows, and config files).
  - Updated prompts across `Antigravity` (`GEMINI.md`, `ANTIGRAVITY_CALL_RULE.md`, `SERVER_INSTRUCTIONS`), `AgyQuickTask` (`nevada/router.py`), and `AgyDive` (`agydive/agent/orchestrator.py`), and expanded `README.md` with individual descriptions for all 35 MCP tools.
- **Renamed `Pulse Console` → `AgyConsole`** (`agy-console/` folder, sidecar display titles, installer docs, and `README.md`).
- **Upgraded `AgyConsole` Event Colors & `ACT` Mode:** Added distinct colors and filter chips (`ALL | ±DIFF | $CMD | THK | RD | WAIT`) for **model thoughts (`THK` violet)**, **file reads (`RD` cyan)**, and **waits/timers/renders/downloads (`WAIT`/`TMR` electric blue)** via new `waiting_task` state (stays visible in `ACT` mode).
- **Real-UI Demos in `README.md`:** Replaced mockups with **100% real `AgyPhone.apk` v2.2.1** captures from an isolated Android 33 emulator (Incoming Call, Chat + live Update `2.2.2` banner, Settings with 9 voices), **100% real `agydive.overlay.renderer` pixels** over the real Control Center, and upgraded real **`AgyConsole`** `DEMO 12×` captures. Removed remaining Edge voice mentions from main `README.md`.

---

## [2.2.0] - 2026-12-26

### Added
- **Unified Codebase (`Project AGY` + `Project AGYstorm`):**
  - Added `--edition {agy,agystorm}` CLI option in `project_agy.py`, `apply_edition_profile(edition)` in `core/config.py`, and dynamic `set_overlay_theme()` (`#E61C1D` red vs `#7A14FF` purple) in `agydive/overlay/theme.py` & `agydive/facade.py`.
  - Added `Start Project AGYstorm.bat`, `Start Project AGYstorm.vbs`, `Stop Project AGYstorm.bat`, and `requirements-storm.txt` inside the single codebase; removed the duplicate `agystorm/` directory.
- **On-Demand Speech Model Downloader (`core/models_downloader.py`):**
  - Download `silero_vad`, `gigaam`, `ru_RU-irina-medium`, `ru_RU-dmitri-medium`, `en_US-amy-medium`, `en_US-ryan-medium`, `silero_v5_ru`, or bulk groups (`all_core`, `all_en`) with safe tar extraction and `/api/models` + `/api/models/download` endpoints.
  - Added **Speech Models** UI inside Control Center **Settings → Voice**, shrinking all 4 release archives to **~13.5 MB** (excluding `models/`).
- **1-Click Cloudflare Tunnel (`core/tunnel.py`):**
  - Auto-downloads official `cloudflared-windows-amd64.exe` into `%LOCALAPPDATA%\Project AGY\bin\`, exposes `/api/tunnel`, `/api/tunnel/start`, `/api/tunnel/stop`, stops cleanly on daemon exit, and adds a toggle button inside Control Center **Phone** tab for outside-home `AgyPhone` access.
- **English & Male Offline Voices (9 total):**
  - `Silero v5_ru`: `baya`, `kseniya`, `xenia`, **`aidar`**, **`eugene`**.
  - `Piper`: `ru_RU-irina-medium`, **`ru_RU-dmitri-medium`**, **`en_US-amy-medium`**, **`en_US-ryan-medium`** (multi-folder discovery + dynamic Piper reload + auto-routing English text away from Russian-only Silero).
  - Updated `nevada/brain.py` responses to gender-neutral Russian phrasing.
- **CI (`android-build`):** Added GitHub Actions job building `AgyPhone` debug APK with JDK 21, Android SDK 36, and Gradle 9.2.1; updated `python-check` to test `apply_edition_profile('agystorm')`.

### Changed
- **Faster Wake-Word Reaction:** Added `wake_end_silence_ms = 340.0` in `voice/engine.py` (while keeping `950.0 ms` pause tolerance for active commands) — ~3× faster chime response after saying the wake word.
- **`AgyPhone 2.2.0` (`versionCode=14`):** Added all 9 RU/EN female/male voices and updated footer branding.

### Fixed
- **Full-Screen Incoming Calls on Android 12–15:** Added `ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED` on API 34+ and `FLAG_ACTIVITY_REORDER_TO_FRONT` in `BridgeConnectionService.kt`, and surfaced `"overlay"` permission warnings in `MainActivity.kt`.
- **Declined / Missed Call Notifications:** Both `decline_incoming_call()` and `_ring_timeout()` in `bridge/call_manager.py` now leave an urgent message with full actor chain context so declined/ignored calls trigger a chat message and Android notification.
- **Focus-Flaky Tk Test:** Updated `bridge/test_bridge.py` to skip only the Tk `<Double-Button-1>` subcheck when the OS denies foreground focus (keeping Win32 `WM_LBUTTONDBLCLK` strict).

---

## [2.1.4] - 2026-12-26

### Removed
- **Edge TTS completely removed** across `Project AGY`, `Project AGYstorm`, and `AgyPhone`:
  - Uninstalled `edge-tts`, dropped from `requirements.txt`, removed `_synthesize_edge`, `_resolve_edge_voice`, Edge circuit breaker/cooldown logic, and Edge tests from `voice/tts_unified.py` and `voice/selftest.py`.
  - Removed Edge voices (`SvetlanaNeural`, `DmitryNeural`, `AndrewNeural`) from `bridge/server.py` (`AVAILABLE_VOICES`), `<option value="edge">` from Control Center `index.html`, and Edge chips from `AgyPhone 2.1.4` (`versionCode=13`).
  - Kept a safe 1-line legacy redirect in `UnifiedTTS._normalize_provider()` so stale `data/config.json` files with `"edge"` fall back cleanly to offline `"auto"`.
  - Updated `core/test_core.py`, `bridge/test_bridge.py`, `README.md`, and installer prompt (`PROMPT_FOR_ANTIGRAVITY.md`).

---

## [2.1.3] - 2026-12-26

### Added
- **Customizable Assistant Name (`assistantName`, default `"Nevada"`):**
  - Automatic ACP session reset (`request_session_reset()`) on rename plus explicit prompt rule so the LLM immediately adopts the new name and stops calling itself `Nevada`.
  - Dynamic name propagated to `whoami`, `status`, `CALL_PHONE` fallback, bare wake detection, and `AgyDive` exit checks.
- **Full `RU / EN` Localization:**
  - Control Center (`http://127.0.0.1:8765/`) header switcher (`RU | EN`), persisted in `localStorage` and `data/config.json` (`uiLanguage`).
  - `AgyPhone 2.1.3` (`versionCode=12`) complete in-app `RU / EN` localization (`Strings.kt`, persisted in `PrefsStore`).
- **GitHub Repository Refresh:**
  - Privacy-safe headless Chrome Control Center screenshots (EN / RU) and launcher icon previews (`docs/assets/`).
  - Bilingual `Third-Party Licenses & Commercial Use` table (`MIT`, `Silero v5_ru` CC BY-NC 4.0, `GigaAM v3` MIT, `Piper Irina` Unknown, `edge-tts` ToS, `Antigravity` BYOA).
  - Restored `*.example` config templates with `assistantName` and `uiLanguage`.
  - Signed **`AgyPhone.apk` v2.1.3** attached to GitHub Release `v2.1.3`.

### Changed
- **Renamed `Nevada Silent` → `AgyQuickTask`** across the Control Center, identity chain labels (`PHONE → AGYQUICKTASK → AGYDIVE`), tray menu, `AgyDive` overlay, MCP tool descriptions, and `AgyPhone`. **`Nevada`** is now solely the default customizable voice assistant name.
- **Decluttered Control Center (`http://127.0.0.1:8765/`):** Removed redundant header controls/debug buttons, streamlined to 3 mode cards (`Antigravity`, `AgyQuickTask`, `AgyDive`) and 5 crisp tabs (`Overview`, `Settings`, `Phone`, `AgyDive`, `System`), fixed duplicate `loadLogs()`, and unified `AgyDive` red accent (`#E61C1D`).
- **Simplified `AgyPhone 2.1.3`:** Removed the non-silent `Nevada` mode option; kept 3 modes (`Antigravity`, `AgyQuickTask`, `AgyDive`) without the "silent" suffix and without mutating the PC's global speaker toggle.

### Fixed
- Stripped 7 residual `"gemini-helium-xhigh"` fallback literals in `agystorm/` (`facade.py`, `acp_client.py`, `brain.py`) caught by GitHub Actions CI.

---

## [2.1.2] - 2026-12-26

### Added
- **Initial Hot-Swappable Assistant Name (`assistantName`):**
  - Added `assistantName` field/alias/env (`PROJECT_AGY_ASSISTANT_NAME`) in `core/config.py`, dynamic display labels in `core/identity.py` & `core/tray.py`.
  - Generated Russian case/declension wake-word variants and single-word fuzzy matching (`>=5` chars) in `voice/wake.py`, disabling default `"Невада"` triggers while a custom name is set.
  - Added hot-reload `set_assistant_name()` in `voice/engine.py` (updating wake detector + Whisper `hotwords`), `nevada/brain.py`, and `bridge/server.py` (UTF-8 `/api/config` hot-swap).
  - Added **Assistant Name** input field in Control Center (`#cfgAssistantName`) and `AgyPhone 2.1.2` (`versionCode=11`).

### Fixed
- Updated stale TTS default assertions in `core/test_core.py` (`silero` / `baya` / `+0%`).

---

## [2.1.1] - 2026-12-26

### Added
- **Project AGYstorm (`agystorm/`):** Lightweight CPU-only edition tuned for weak PCs (*Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3, Windows 10*):
  - `GigaAM v3 int8` ONNX STT (`0 MB VRAM`, `3` CPU threads, denoiser disabled by default).
  - Official `sherpa-onnx` female **`Piper Irina`** (`ru_RU-irina-medium`, `~84 ms` warm on CPU; male `dmitri` replaced).
  - **`gemini-helium-low` only** — `xhigh` escalation disabled (`disableXhigh=True`, `fallbackModel=""`).
  - Reduced-effects UI (no blur/animations), `20 FPS` overlay, `640×360` turbo / `960px` dense capture, purple **`#7A14FF`** accent.
  - Dedicated Desktop launch shortcut (`Project AGYstorm.lnk`) and minimal `requirements-storm.txt` (no `torch`, no CUDA).
- **Offline `Silero TTS v5_ru` (`baya`)** as default voice in `Project AGY` (`48 kHz`, CPU, `~350 ms` warm, `0 MB VRAM`), replacing unreliable Edge Read Aloud timeouts.
- **Voice Audition Tool:** Created standalone HTML voice picker with 9 embedded live female audio players and measured latencies (`Silero v5`, `Silero v4`, `Piper Irina`, `SAPI Irina`).
- **Unified `AgyPhone 2.1.1` (`versionCode=10`):** Shared APK for both `Project AGY` and `Project AGYstorm` with live theme switcher (`AGY` / `AGYstorm`), 3 launcher icons (`Default`, `Fancy`, `AGYstorm`), and updated voice chips (`Silero v5 Baya/Kseniya/Xenia`, `Piper Irina`).
- **Lossless Optimizations Backported to `Project AGY`:** Legacy/low-VRAM CUDA guard (`<3.5 GB VRAM` or `CC < 6.0`), fixed `ProjectAgyConfig` propagation into `AgyDiveController`, and explicit `disableXhigh` support.
- **Upgraded Release Packaging & Installer Prompt:** Rebuilt all 4 release zips (`Recommended` + `Manual` for both editions) with synced `Pulse Console`, base Python/Git/`agy.exe` installation steps, and in-place upgrade instructions preserving `data/`.
- **Motion Diff Video:** `Project AGY - New & AGYstorm.mp4` (`96.8s`, `1080p30`, stereo SFX) highlighting new features and the purple `AGYstorm` edition.
- **Private GitHub Repository:** Initial sanitized publish to `Jaraxit/project-agy` (`PRIVATE`, MIT license, issue templates, `.github/workflows/ci.yml`, bilingual `README.md`).

---

## [2.1.0] - 2026-12-25

### Added
- **`pc_run_admin` MCP Tool (24 tools total):** Runs elevated Windows admin commands through official UAC prompt (`Yes`/`No`) instead of asking the user to open PowerShell manually.
- **`check-limit` `15%` Per-Action Rule:** Automatically switches to checking remaining `5h` quota after every action between `5–15%` (`after_every_action`) and stops polling in `minimal` (`<5%`).
- **Instant Win32 `window_control` Route:** Sub-15 ms restore/maximize/focus/minimize/close targeting apps including `Antigravity`, with tray/launch fallback and Whisper mishearing normalization.
- **Audio Cue Overhaul & Quiet Actions:**
  - `wake` = dial-up cue (former `tripleN`), `done` = reversed `wake`, `restart` = `1.3×` accelerated dial-up (`Dial Up Internet`).
  - Simple successful commands stay quiet and play only the `done` chime (no verbose TTS chatter); TTS speaks strictly when an answer/explanation/confirmation/error is needed.
- **Triple-Name Full Restart:** Repeating the assistant's wake word 3× restarts all of `Project AGY` with its distinct cue (fixed double/triple false-trigger race).
- **Persistent `AgyDive` `WATCH` Mode:** Keeps `AgyDive` alive between stages for multi-step games/quests instead of exiting immediately.
- **Instant Close/Interrupt inside `AgyDive`:** Bare wake name exits `AgyDive` (waits 4 s for follow-up command; executes immediately if one follows).
- **Screen Commentator:** Speaks short periodic commentary about what's on screen (`15s` in `AGY`, `25s` in `AGYstorm`).
- **Personal STT Vocabulary:** User-editable hotwords, wake aliases, and voice-driven error corrections (`"я сказал X, а не Y"`).

### Changed
- Unified brand palette: **Black (`#050507`) + Signal Red (`#E61C1D`)** across `Project AGY` web panel, `AgyDive` overlay (replaced orange `#FF8A00`), and `AgyPhone`.

### Fixed
- Stabilized Screen Commentator stop/freeze bug and tightened wake-word detection sensitivity.
- Resolved `Antigravity` window-restore failures when hidden to tray.

---

## [2.0.3] - 2026-12-25

### Added
- **`tester` MCP Tool (`ANTIGRAVITY → TESTER (AGYDIVE)`):** Launches silent live-UI `AgyDive` sessions during development so the agent can test windows, overlays, DPI, clicks, and Windows settings autonomously and inspect screenshots.
- **`check-limit` MCP Tool:** Wraps official `agy usage --json` to report remaining `5h` and `weekly` quotas with 3 pacing modes: `quality` (`>=10%` 5h), `economy` (`5–9.9%` 5h), and `minimal` (`<5%` 5h).
- **Post-Install Agent Summary:** Updated `PROMPT_FOR_ANTIGRAVITY.md` so Antigravity summarizes all MCP tools and clearly introduces the assistant, `AgyPhone`, and `AgyDive` after installation.

### Fixed
- Added explicit `agy.exe` availability check and official install instructions to the Recommended installer prompt.
- Fixed voice synthesis dropouts and restored live TTS speech path.

---

## [2.0.2] - 2026-12-24

### Changed
- **Default Model Routing:** Switched both `Nevada` and `AgyDive` to **`gemini-helium-low`** by default with fallback escalation to **`gemini-helium-xhigh`** (removed slow `gemini-neon`).
- **Tuned Escalation Sensitivity:** Reduced overly frequent switches to `xhigh` inside `AgyDive`.
- **Masked Raw Heard STT Text:** Removed display of raw recognized speech across PC dashboard/overlays/logs (kept full transcript only inside `AgyPhone`).

### Fixed
- Comprehensive STT & input overhaul: upgraded `smart` mode (`GigaAM v3 int8` wake + `Whisper large-v3` CUDA rescue/commands, `GTCRN` denoiser, `Silero VAD`), fixed double-click (`WM_LBUTTONDBLCLK`) and Russian Unicode keyboard input bugs.
- Rebuilt both installer packages (`Recommended` & `Manual`).

---

## [2.0.1] - 2026-12-24

### Added
- **Two Distribution Packages:**
  1. `1. AGY Install (Recommended).zip` — minimal bundle + guided `PROMPT_FOR_ANTIGRAVITY.md` so Antigravity deploys/configures everything.
  2. `2. Manual Install.zip` — standalone installer wizard for manual setup.
- **Optional `Pulse Console` Integration:** Prompted confirmation in Recommended installer and optional checkbox in Manual installer, with description of what Pulse Console does.
- **Dual `AgyPhone` Launcher Icons:** `Default` (block letters) and `Fancy` (interlocking letters) switchable inside Settings.
- **Motion Promo Video:** Minimalist black/red animated overview of `Project AGY` with SFX, fast slide transitions, OpenAI Skydive comparison, `Nevada` vs `AgyDive` examples, `Pulse Console`, and installer flow (compressed under `19 MB`).

### Changed
- Simplified `Nevada` audio cues to 2 crisp sounds (start & finish) and made `Nevada → AgyDive` handoff enter full standalone `AgyDive` mode (closable via `Nevada`).

---

## [2.0.0] - 2026-12-24

### Added
- **Unified Project AGY Architecture:** Merged 3 previously separate projects (**AgyPhone**, **AgySkydive → AgyDive**, and **Nevada**) into a **single Windows background process** (`project_agy.py`) with Windows autostart (`Start Project AGY.vbs`).
- **Unified Control Center (`http://127.0.0.1:8765/`):** Web dashboard with QR pairing, chat, calls, live activity, timers, screenshots, diagnostics, and logs.
- **Transparent Actor Identity:** Unified color-coded chain display across tray, overlay, Control Center, and `AgyPhone` (e.g., `PHONE → NEVADA (ТИХО) → AGYDIVE`).
- **Proactive Calling Rule:** Global Antigravity rule & MCP instructions encouraging `phone_call`, `phone_background_task`, `phone_schedule_call`, `phone_message`, and `phone_ask` whenever decisions or notifications matter.
- **Silent HUD by Default:** Changed `AgyDive` overlay window so it stays completely hidden when idle and only appears during active `AgyDive` tasks.
- **Best-of-3 Voice & Fast-Path Synthesis:** Combined the strongest STT/wake/fast-path techniques from all three precursor projects into `voice/` and `nevada/router.py`.
- **Signed `AgyPhone` Android Client:** Kotlin + Jetpack Compose client with QR pairing (`projectagy://pair`), incoming/outgoing voice calls, and live remote mode switching.

---

## [1.0.0] - Pre-Merge Standalone Projects

Three separate precursor tools prior to **Project AGY**:
- **Nevada:** Voice-triggered Windows desktop assistant.
- **AgySkydive** *(later renamed **AgyDive**)*: Visual Computer Use overlay inspired by OpenAI Skydive.
- **AgyPhone:** Bidirectional Android calling and chat bridge for Antigravity.
