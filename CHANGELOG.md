# Changelog

Complete version history of **Project AGY**, **Project AGYstorm**, and **AgyPhone** — including pre-GitHub releases and the original standalone projects.

---

## [2.4.7.3] - 2027-01-01

**Release Date:** 2027-01-01 · **AgyPhone:** `2.4.7` (`versionCode = 28`, unchanged)

### English
- **AgyScout:** stop now cancels linked pending and running delegations, prevents delayed dispatch after cancellation, and treats incomplete CLI exits as failures. Persistent running jobs are marked interrupted on restart; completion results are claimed once to avoid duplicate processing.
- **AgyDive:** the clipboard fallback of `READ_PAGE` refuses unsupported formats instead of overwriting images, file lists or formatted text. UI Automation remains the preferred path; ordinary Unicode text is restored.
- **Updater:** Git checkouts with the runtime in the `agy/` subdirectory use the Git fast-forward path and clean-tree validation; source ZIP fallback includes the known installer/repair helpers.
- **Wake and voice:** TinyASR remains the default. Recognition failures fall back to available GigaAM and then ready unbiased Whisper outside Gaming Mode; a successful no-match does not trigger a second engine. Whisper's standalone confirmation no longer accepts unrelated words merely sharing a prefix. CoreAudio GUID fields use explicit Windows-width types.
- **AgyPhone bridge:** offline HTTP polling no longer emits unanswerable call placeholders or consumes queued calls; the actual WebSocket ring is replayed on reconnect. Clearing history removes all old queued chat messages while keeping queued calls. The signed Android APK is unchanged.
- **Tests:** added Scout, updater, offline call/history and wake fallback regressions to CI. The private Electron package version uses valid SemVer build metadata; the displayed AGY version is 2.4.7.3.

### Русский
- **AgyScout:** остановка отменяет связанные ожидающие и запущенные делегирования, не допускает позднего запуска после отмены и считает ненулевой код завершения CLI ошибкой. Прерванные перезапуском поручения не запускаются автоматически повторно; результаты обрабатываются один раз.
- **AgyDive:** резервный путь `READ_PAGE` больше не перезаписывает буфер при наличии изображений, файлов или форматированного текста. UI Automation остаётся основным путём; обычный Unicode-текст восстанавливается.
- **Автообновление:** репозиторий с рантаймом в `agy/` обновляется через Git с проверкой чистоты рабочей копии. При обновлении из ZIP исходников копируются необходимые файлы восстановления и установки.
- **Голос:** TinyASR остаётся движком по умолчанию. При сбое используется доступный GigaAM, затем готовый Whisper вне игрового режима; обычное отсутствие wake-слова не вызывает повторное распознавание. Проверка Whisper больше не принимает посторонние слова только по совпадающему префиксу.
- **AgyPhone:** HTTP-поллинг не показывает фиктивные звонки и не удаляет их из очереди: вызов поступает через WebSocket после подключения. Очистка истории удаляет старые сообщения из очереди, но не ожидающие звонки. Подписанный APK не изменён.
- **Тесты:** в CI добавлены регрессионные проверки Scout, автообновления, офлайн-звонков, очистки истории и резервного распознавания.

---

## [2.4.7] - 2026-12-31

**Release Date:** 2026-12-31 · **AgyPhone:** `2.4.7` (`versionCode = 28`)

### English
- Updated the 2.4.7 Windows package. Setup repairs existing installations in place, launches from the local Python environment and reports failed downloads. Uninstall asks for confirmation in the wizard and preserves user files. The same ZIP includes both editions and the signed AgyPhone APK.
- AgyDive groups independent actions, expands visible tree paths with UI Automation and waits for short interface transitions before taking the next screenshot. Auto mode now recognizes numbered groups of tasks in English and Russian.
- The default capture profile uses a 960-pixel long edge and five images per session. Low-spec mode keeps its smaller frames. Finite workflows can confirm completion with two local screen samples.
- All three [Benchmark V2 runs](docs/agydive-benchmark-v2.json) completed 20/20. Median 52.72 s, best 44.92 s. The earlier preview recorded 44.27 s.
- Rebuilt signed R8 release `AgyPhone.apk` (`2.4.7`, `versionCode = 28`) and added `"made by Jaraxit"` / `"сделано Jaraxit"` author credit next to the version in AgyHub and AgyPhone.
- Increased chime stream lead-in/tail silence padding (`core/chimes.py`: `140/60 ms` → `220/300 ms`) so cold WASAPI and Bluetooth A2DP buffers never clip Nevada's startup/wake sound.

### Русский
- Обновлён пакет 2.4.7 для Windows. Исправлены установка поверх прежней версии и выбор локального Python. Мастер предупреждает о сбоях загрузки и запрашивает подтверждение перед удалением. Пользовательские файлы сохраняются. В одном ZIP собраны обе редакции и подписанный APK AgyPhone.
- AgyDive объединяет независимые действия, раскрывает видимые ветки дерева через UI Automation и даёт интерфейсу время переключиться перед следующим снимком. Режим Auto распознаёт группы заданий с указанным количеством на русском и английском языках.
- Стандартный профиль использует кадры с длинной стороной 960 пикселей и пять изображений на сессию. Облегчённый режим сохраняет уменьшенные кадры. Для конечных задач агент может подтвердить завершение двумя локальными снимками.
- Все три [прогона Benchmark V2](docs/agydive-benchmark-v2.json) завершились с 20/20. Медиана составила 52.72 с, лучший результат составил 44.92 с. Предварительная сборка показала 44.27 с.
- Пересобран подписанный R8-релиз `AgyPhone.apk` (`2.4.7`, `versionCode = 28`) и добавлена подпись `"сделано Jaraxit"` / `"made by Jaraxit"` рядом с версией в AgyHub и AgyPhone.
- Увеличена тихая подложка в начале и конце сигналов (`core/chimes.py`: `140/60 мс` → `220/300 мс`), чтобы буферы WASAPI и Bluetooth A2DP не обрезали звук запуска и активации Nevada.

## [2.4.6.1] - 2026-12-31

**Release Date:** 2026-12-31 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English
- **Removed `Gemini Web` completely:** deleted `agy/integrations/gemini-web/` and `docs/assets/gemini-web-composer.png`, removed all `geminiWeb` code/config/UI/CI/license references (preserving backward compatibility when loading legacy `data/config.json` files), and fixed CI's `agystorm` check (`sttEngine == 'tinyasr'`).
- **Official Standalone Installers (Console + Native WPF GUI):**
  - Added `install.ps1` (one-line PowerShell installer: `irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex`) with Python `3.10–3.13` detection/`winget` setup, release download, `.venv`, TinyASR + TTS download, 52-tool MCP registration, `AgyConsole` plugin sync, shortcuts, `-Uninstall`, and `-Silent` flags.
  - Added native Windows WPF GUI Setup Wizard (`installer/ProjectAGY-Setup.ps1` + `Install Project AGY.bat`) with EN/RU switcher, edition cards (`Project AGY` / `AGYstorm`), folder picker, module/model toggles (**`AgyScout` unchecked/OFF by default**), and live log console (safe PS 5.1 log polling).
- **Real Self-Updater (`core/updater.py`, `bridge/server.py`, `AgyHub`, `project_agy.py`):**
  - Added automatic `AgyConsole` sidecar UI sync with rollback, `requirements*.txt` SHA-256 diff + optional `pip install`, graceful daemon auto-restart (`on_restart` / `--wait-pid` / `POST /api/update/restart`), AgyHub `#updateBanner` with throttled 6 h auto-check and automatic page reload, plus `Update Project AGY.bat` and `--check-update` / `--update` CLI flags.
- **Version badge (`v2.4.6.1`) added to every visual module:** AgyHub header/footer/updater, AgyDive floating overlay HUD (`renderer.py`), AgyConsole HUD bar, Electron Desktop Hub window/tray/splash (`main.js`, keeping `package.json` valid semver `2.4.6`), Windows tray tooltip & menu (`core/tray.py`), and both installers.
- **Complete `README.md` rework & GitHub standards:** added plain-language everyday guide & analog comparison, explicit **AgyScout Privacy** notice (OFF by default, screenshots OFF by default, fully disableable), **AgyDive vs OpenAI Skydive quota economy** (measured `v2.4.6.1` Benchmark v2: `94.46 s`, `20/20`, `0` errors; `44.27 s` vs `47.42 s` clearly labeled as preliminary **`v2.4.7` WIP preview**), dedicated **Modularity** section, refreshed bilingual screenshots in `docs/assets/` (zero personal data), deep engineering breakdown with Mermaid diagram, `docs/INSTALL.md`, `CODE_OF_CONDUCT.md`, and `.github/PULL_REQUEST_TEMPLATE.md`.

### Русский
- **Полностью удалён `Gemini Web`:** удалены `agy/integrations/gemini-web/` и `docs/assets/gemini-web-composer.png`, вычищены все упоминания `geminiWeb` из кода, конфигов, AgyHub, CI и `THIRD_PARTY_NOTICES.md` (старый `data/config.json` с ключом `geminiWeb` продолжает загружаться без ошибок); в CI исправлена проверка `agystorm` (`sttEngine == 'tinyasr'`).
- **Настоящие установщики (консольный + нативный GUI WPF):**
  - Добавлен `install.ps1` (одной строкой в PowerShell: `irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex`) с автопроверкой/установкой Python, скачиванием релиза, `.venv`, TinyASR + TTS, регистрацией 52 MCP-инструментов, установкой `AgyConsole`, ярлыками и флагами `-Silent`/`-Uninstall`.
  - Добавлен нативный WPF-мастер установки (`installer/ProjectAGY-Setup.ps1` + `Install Project AGY.bat`) с переключателем EN/RU, выбором редакции, папки, модулей (**`AgyScout` выключен по умолчанию**), моделей и живым логом.
- **Настоящее автообновление:** синхронизация UI `AgyConsole` с откатом, проверка изменений `requirements*.txt` + `pip install`, автоматический мягкий перезапуск демона (`on_restart` / `--wait-pid` / `POST /api/update/restart`), баннер обновлений и автоперезагрузка AgyHub, плюс `Update Project AGY.bat` и флаги `--check-update` / `--update`.
- **Пометка версии `v2.4.6.1` во всех визуальных модулях:** AgyHub, плавающий HUD AgyDive, верхняя панель AgyConsole, Electron-оболочка Desktop Hub, трей Windows и оба установщика.
- **Полный реворк `README.md` и стандарты GitHub:** понятное описание и сценарии для обычных пользователей, сравнение с аналогами, акцент на экономичности **AgyDive** против **OpenAI Skydive** (реальный прогон `v2.4.6.1` Benchmark v2: `94.46 с`, `20/20`, `0` ошибок; `44.27 с` против `47.42 с` явно помечено как предварительный результат **`v2.4.7` в разработке**), заметный блок о приватности **`AgyScout` (ВЫКЛ по умолчанию, скриншоты ВЫКЛ по умолчанию)**, отдельный раздел про модульность, обновлённые двуязычные скриншоты (без личных данных), глубокая инженерная секция с Mermaid-диаграммой, `docs/INSTALL.md`, `CODE_OF_CONDUCT.md` и `.github/PULL_REQUEST_TEMPLATE.md`.

---

## [2.4.6] - 2026-12-31

**Release Date:** 2026-12-31 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English
- **TinyASR (`en-ru-uk`, INT4 Zipformer, Apache-2.0) is now the default offline STT & wake engine for both `Project AGY` and `Project AGYstorm`:**
  - Bundled `agy/voice/bin/tinyasr.dll` (`1.13 MB`, built unmodified from `dkaraush/tinyasr` with `--release --features c-api`, `tinyasr_version() == 10`).
  - Added thread-safe ctypes backend `agy/voice/tinyasr_stt.py` (`TinyASRStt`) + `discover_tinyasr_assets()` in `agy/voice/audio_utils.py` with atomic `.gz` unpacking and Silero VAD v5/v6 support (`models/tinyasr/silero_vad_v5.onnx`, separate from `sherpa_onnx`'s v4 VAD).
  - Fixed language routing uses the configured language (`ru`/`en`/`uk`) by default to avoid short-clip RU/UK misclassification in `tinylid`; `auto` mode restricts `tinylid` to `en,ru` unless Ukrainian is requested.
  - Added `gzip_file` downloader support (`tinyasr_en_ru_uk`, `tinyasr_tinylid`, `silero_vad_v5`) in `agy/core/models_downloader.py`, updated `MODEL_BUNDLES` (`all_core`, `all_storm_core`, `all_tinyasr`, `all_stt`), `STT_ENGINE_TO_MODEL`, `AgyHub` UI (`index.html`/`app.js`), `server.py`, and `project_agy.py`. Whisper `large-v3`/`turbo` and GigaAM v3 remain selectable/fallback engines.
- **Glued wake-word fix (`agy/voice/wake.py`):** Handles rare leading token gluing (e.g. `"Невадастоп."` → wake `"невада"`, command `"стоп"`) while blocking adjective endings (`-ский`, `-ская`, ...).
- **Verified Head-to-Head Benchmark (`18` 16 kHz clips: 10 RU Piper, 4 EN SAPI, 2 noisy 12 dB, 2 silence/noise):**
  - **`TinyASR (fixed lang, CPU 4t)`:** **`270 ms`** load · **`58.7 MB`** RSS Δ · **`59.6 ms`** avg latency · **`6.7%` RU CER** (`17.9%` WER) · **`8.3%` EN WER** (`2.8%` CER) · **`0.0%` noisy WER** · **`0/2` hallucinations** · `5/6` wake (prior to glued-word fix).
  - `GigaAM v3 int8 (CPU 4t)`: `1478 ms` load · `271.4 MB` RSS Δ · `129.9 ms` avg · `10.8%` RU CER (`16.0%` WER) · `39.9%` EN WER · `52.4%` noisy WER · `0/2` hallucinations · `4/6` wake.
  - `Whisper large-v3 (CUDA, auto)`: `6508 ms` load · `654.9 MB` RSS Δ · `1183.4 ms` avg · `11.0%` RU CER (`14.3%` WER) · `4.2%` EN WER · `0.0%` noisy WER · `1/2` hallucination (`'AgyDive.'` on white noise) · `6/6` wake.
- **Docs & Licenses:** Added `THIRD_PARTY_NOTICES.md` (TinyASR/TinyLID Apache-2.0, YODAS v3 CC BY 3.0, Silero VAD v5/v6 MIT, Gemini Web MIT) and reformatted `v2.4.5.2` changelog & GitHub release notes in Project AGY's bilingual style.
- **AgyConsole zombie background task fix (`tasks.mjs`):** Matches both American `canceled` and British `cancelled` (plus `stopped`) in `TASK_STOPPED_RE`, triggers completion checks on `was canceled`, and clears prior tasks on `All your subagents and background tasks have been stopped due to server restart`.

### Русский
- **TinyASR (`en-ru-uk`, INT4 Zipformer, Apache-2.0) теперь офлайн STT и wake-движок по умолчанию для `Project AGY` и `Project AGYstorm`:**
  - Встроена `agy/voice/bin/tinyasr.dll` (`1.13 MB`, собрана без правок из `dkaraush/tinyasr` с `--release --features c-api`, `tinyasr_version() == 10`).
  - Добавлены потокобезопасный ctypes-адаптер `agy/voice/tinyasr_stt.py` (`TinyASRStt`) и `discover_tinyasr_assets()` в `agy/voice/audio_utils.py` с атомарной распаковкой `.gz` и отдельной `models/tinyasr/silero_vad_v5.onnx` (v5/v6, не ломая v4 для `sherpa_onnx`).
  - По умолчанию используется заданный язык (`ru`/`en`/`uk`), чтобы короткие русские фразы не путались с украинским в `tinylid`; в режиме `auto` кандидаты ограничены `en,ru`.
  - В `agy/core/models_downloader.py` добавлен тип `gzip_file` (`tinyasr_en_ru_uk`, `tinyasr_tinylid`, `silero_vad_v5`), обновлены `MODEL_BUNDLES`, `STT_ENGINE_TO_MODEL`, `AgyHub` (`index.html`/`app.js`), `server.py` и `project_agy.py`. Whisper и GigaAM v3 сохранены как выбираемые/запасные движки.
- **Фикс склеенного wake-слова (`agy/voice/wake.py`):** распознаёт склейку в начале фразы (`"Невадастоп."` → wake `"невада"`, команда `"стоп"`), отсекая прилагательные окончания (`-ский`, `-ская`, ...).
- **Честный замер (`18` клипов 16 кГц: 10 RU Piper, 4 EN SAPI, 2 шум 12 dB, 2 тишина/шум):**
  - **`TinyASR (CPU 4t)`:** загрузка **`270 ms`**, **`58.7 MB` RAM**, **`59.6 ms`**, RU CER **`6.7%`**, EN WER **`8.3%`**, шум **`0.0%` WER**, галлюцинации **`0/2`**.
  - `GigaAM v3 int8 (CPU 4t)`: `1478 ms`, `271.4 MB`, `129.9 ms`, RU CER `10.8%`, EN WER `39.9%`, шум `52.4%` WER, `0/2`.
  - `Whisper large-v3 (CUDA)`: `6508 ms`, `654.9 MB`, `1183.4 ms`, RU CER `11.0%`, EN WER `4.2%`, шум `0.0%` WER, `1/2` (`'AgyDive.'` на белом шуме).
- **Документация и лицензии:** добавлен `THIRD_PARTY_NOTICES.md` и приведены в фирменный двуязычный формат заметки `v2.4.5.2`.
- **Фикс «призраков» фоновых задач в AgyConsole (`tasks.mjs`):** `TASK_STOPPED_RE` теперь распознаёт оба написания `canceled`/`cancelled` и `stopped`, обрабатывает `was canceled` и сбрасывает старые задачи по сообщению `All your subagents and background tasks have been stopped due to server restart`.

---

## [2.4.5.2] - 2026-12-30

**Release Date:** 2026-12-30 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English
- **Native UIA format ranges & UTF-16 boundaries (`_uia_worker.ps1`, `uia_context.py`):** reads native UI Automation format ranges, verifies coverage before reporting exact bold/italic counts, and preserves UTF-16 selection boundaries.
- **Capture & resolution discipline (`orchestrator.py`):** avoids a duplicate capture in the same step; requests higher resolution on the next step after two observations without progress; counts the first image after ACP session rotation.
- **Target accuracy & safer batching (`orchestrator.py`):** prefers buttons over matching labels; stops queued input when `CLICK_TEXT` misses; tries UI Automation first in `READ_PAGE`.
- **Benchmark v1 (`SkydiveBenchmark.html`, `gemini-helium-low`, `800×450@q52`, `max_images=6`):** best verified run **`30/30` in `143.70 s`** (`49` steps vs `190.94 s` / `59` steps on `v2.4.5.1`). Completion event recorded `30/30`; later poll after minute rollover showed `28/30`; timer-reset repeat excluded. **`217/217`** local tests passing (interactive Win32 window test excluded).

### Русский
- **Нативные диапазоны форматирования UIA и UTF-16 (`_uia_worker.ps1`, `uia_context.py`):** проверка покрытия текста перед точными счётчиками bold/italic, сохранение границ выделения UTF-16.
- **Дисциплина захватов (`orchestrator.py`):** убран повторный снимок за один шаг; повышение разрешения после двух наблюдений без прогресса; учёт первого изображения после ротации ACP-сессии.
- **Точность целей и батчинг (`orchestrator.py`):** приоритет кнопок над метками; остановка очереди ввода при промахе `CLICK_TEXT`; UIA-first в `READ_PAGE`.
- **Бенчмарк v1 (`SkydiveBenchmark.html`):** лучший подтверждённый прогон **`30/30` за `143.70 s`** (`49` шагов против `190.94 s` / `59` шагов в `v2.4.5.1`). **`217/217`** локальных тестов ОК.

---

## [2.4.5.1] - 2026-12-30

**Release Date:** 2026-12-30 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English
- **Universal AgyDive speed & reliability patch** recovering from `v2.4.5` regressions (`18/30` in `495.93 s` smoke; `21/30` in `279.75 s` baseline) back to **`30/30` wins** on `SkydiveBenchmark.html`:
  - **Post-mouse & `TYPE→Enter` settle fixes (`agydive/agent/orchestrator.py`):** `85 ms` post-mouse settle (`had_mouse_action`) fixing premature post-click captures after `v2.4.5`'s `high_res_timer(1)` + `settle_delay_ms=35`; `110 ms` settle for `TYPE(>=12) → KEY enter` + `hold_ms=8` for `enter`/`return`/`tab`/`escape`/`esc`; `0.45 s` settle for `ctrl+t + WATCH` to avoid waking on a blank new tab.
  - **New universal `READ_PAGE [keyword]` verb (`dsl.py`, `events.py`, `safety.py`, `orchestrator.py`):** copies active page text via `Ctrl+A`/`Ctrl+C` (saving & restoring clipboard, skipping password fields, safe top-left click `duration_ms=10/0`, 2 attempts, up to 3 non-overlapping windows `max_chars=1350` with 3rd window favoring the second half, inline `WATCH` with `guard=guard, require_hash_jump=True`, forwarding full `info_result[:1450]` to the next turn). Allowed in `auto`/`action`, blocked in `guide`.
  - **Exact UIA rich-text formatting summary & aligned timeouts (`uia_context.py`, `_uia_worker.ps1`, `orchestrator.py`):** exact `B=/I=/BI=/plain=/cov=/font=mixed/size=mixed` counts on rich-text editors; aligned timeouts (`DEFAULT_QUERY_TIMEOUT_S=0.55`, cooldown `3.0 s`, `runSw < 220 ms`, `chunkSize=12`, `uia_wait_s=0.65`), `DEFAULT_MAX_RUNS_CHARS=520`, `_collapse_runs max_chars=650`, `format_uia_snapshot max_total_chars=1600`; eliminated redundant synchronous `uia.snapshot(minimal=True)` IPC before every `TYPE` by reusing step-start UIA text.
  - **Session reliability & search formatting (`config.py`, `facade.py`, `web_search.py`):** `acp_timeout_s: 10.0 → 20.0`, `session_max_images: 10 → 6`, opt-in `adaptive_thinking: bool = False` (default `False` — pure `P12` stays default for best consistency/speed; opt-in mode switches `SYSTEM_PROMPT_FAST_B0` ↔ `SYSTEM_PROMPT_P12` with `action_loop` detection & hysteresis), `format_search_results(..., max_chars=950)`.
  - **Benchmark (`SkydiveBenchmark.html`, `gemini-helium-low`, `800×450@q52`):** default `P12` (`max_images=6`, `v2451-p12-fix2`) **`30/30` in `190.94 s`** (`59` steps, `AvgLLM 2936 ms`, `MedLLM 2509 ms`, `ThTot 7207`, `0` err); opt-in `adaptive_thinking` runs: `195.63 s` (`won=True`, `R1–25 = 72.7 s`, `AvgLLM 2798 ms`), `222.50 s` (`30/30`, **`AvgLLM 2599 ms`**, **`MedLLM 2440 ms`**), `232.14 s` (`30/30`, `AvgLLM 2867 ms`).
  - **Tests (`test_agent.py`):** added `READ_PAGE` parser/safety/clipboard/inline-`WATCH`/3-window tests and updated `session_max_images` default assertion to `6` (**`45/45` `test_agent`**).

### Русский
- **Универсальный патч скорости и надёжности AgyDive:** восстановление после регрессий `v2.4.5` (`18/30` за `495.93 s` smoke; `21/30` за `279.75 s` baseline) обратно к **`30/30` побед** на `SkydiveBenchmark.html`:
  - **Фиксы пауз (settle) после клика и `TYPE→Enter` (`agydive/agent/orchestrator.py`):** `85 ms` после действий мыши (`had_mouse_action`), `110 ms` для `TYPE(>=12) → KEY enter` + `hold_ms=8` для `enter`/`return`/`tab`/`escape`/`esc`, `0.45 s` для `ctrl+t + WATCH` (не просыпаться на пустой новой вкладке).
  - **Новый универсальный глагол `READ_PAGE [keyword]` (`dsl.py`, `events.py`, `safety.py`, `orchestrator.py`):** копирует текст активной страницы через `Ctrl+A`/`Ctrl+C` (с сохранением и восстановлением буфера, пропуском полей пароля, безопасным кликом в левый верхний угол `duration_ms=10/0`, 2 попытками, до 3 непересекающихся окон по `1350` симв. с акцентом 3-го окна на вторую половину, встроенным `WATCH` с `guard=guard, require_hash_jump=True` и передачей полного `info_result[:1450]` на следующий шаг). Разрешён в `auto`/`action`, заблокирован в `guide`.
  - **Точные счётчики форматирования UIA и согласованные таймауты (`uia_context.py`, `_uia_worker.ps1`, `orchestrator.py`):** `B=/I=/BI=/plain=/cov=/font=mixed/size=mixed`, таймауты `DEFAULT_QUERY_TIMEOUT_S=0.55`, cooldown `3.0 s`, `runSw < 220 ms`, `chunkSize=12`, `uia_wait_s=0.65`, `DEFAULT_MAX_RUNS_CHARS=520`, `_collapse_runs max_chars=650`, `format_uia_snapshot max_total_chars=1600`; убран лишний синхронный `uia.snapshot(minimal=True)` перед каждым `TYPE`.
  - **Надёжность сессии и поиск (`config.py`, `facade.py`, `web_search.py`):** `acp_timeout_s: 10.0 → 20.0`, `session_max_images: 10 → 6`, опциональный `adaptive_thinking: bool = False` (по умолчанию выключен — чистый `P12` быстрее и стабильнее; при включении переключает `SYSTEM_PROMPT_FAST_B0` ↔ `SYSTEM_PROMPT_P12`), `format_search_results(..., max_chars=950)`.
  - **Бенчмарк (`SkydiveBenchmark.html`, `gemini-helium-low`, `800×450@q52`):** `P12` по умолчанию (`max_images=6`, `v2451-p12-fix2`) — **`30/30` за `190.94 s`** (`59` шагов, `AvgLLM 2936 ms`, `MedLLM 2509 ms`, `ThTot 7207`, `0` err); опциональный `adaptive_thinking` — `195.63 s` (`won=True`, `R1–25 = 72.7 s`, `AvgLLM 2798 ms`), `222.50 s` (`30/30`, **`AvgLLM 2599 ms`**, **`MedLLM 2440 ms`**), `232.14 s` (`30/30`, `AvgLLM 2867 ms`).
  - **Тесты (`test_agent.py`):** добавлены тесты `READ_PAGE` (парсер, безопасность, буфер, встроенный `WATCH`, 3 окна) и обновлён дефолт `session_max_images=6` (**`45/45` `test_agent`**).

---

## [2.4.5] - 2026-12-29

**Release Date:** 2026-12-29 · **AgyPhone:** `2.4.0` (`versionCode = 27`, R8-minified **`13.67 MB → 1.95 MB`**)

### English
- Closed **all 12 `CRITICAL` defects** and the majority of **619 audit findings** across Bridge/Scout, Core/MCP/Launchers, AgyDive Agent/Engine/Overlay, Nevada, Voice, Android, AgyConsole, Gemini-Web, and CI (`127` files changed, `+13,191 / −6,542`):
  - **CRITICAL #1–#4 (`agydive/agent`):** atomic steering queue + `finally` drain, bounded off-reader action worker (`maxsize=64`), guarded `parser.flush()`, `CLICK_TEXT`/`SCROLL_TO` in `SafetyGate.is_risky_context_verb`.
  - **CRITICAL #5–#6 (`agydive/engine`):** thread-local balanced `CoInitializeEx`, `UserOverrideGuard` `_lifecycle_lock` + `_stop_event`.
  - **CRITICAL #7–#8 (`core`, `mcp`):** PS 5.1 curly single-quote escaping (`\u2018/\u2019/\u201a/\u201b`) in `_ps_lit()` and UAC `_ps_quote()`.
  - **CRITICAL #9–#10 (`nevada`):** `dataclasses.replace` on frozen `DelegationResult`, raw-tail `-Command` in `powershell_shim.cs` (recompiled `powershell.exe`, `8704 B`).
  - **CRITICAL #11–#12 (`voice`):** `register_input_stream_active(+1/-1)` wired in `MicStreamer`, `if co_inited: pythoncom.CoUninitialize()`.
- **AgyConsole live-load perf & scroll-pin fix:** CSS `order` replacing DOM `insertBefore` reorder, `↓` resume-tail button, `{ passive: true }` + `suppressScrollUntil`, zero forced reflows, one-shot highlighting, burst backlog flush (`60`/`1500`), diffed `#bg-tasks-bar`, GPU `scaleX` spark bar, CSS `contain: layout style paint`, adaptive `300 ms` poll.
- **Android R8 slimming & hardening:** `isMinifyEnabled = true` + `isShrinkResources = true` (**`13.67 MB → 1.95 MB`**), runtime `CleartextPolicy`, removed silent debug signing fallback, fixed 6 `!!` & 38 empty catches.
- **AgyDive engine/overlay/timelapse perf:** DXGI secondary-monitor skip & black-frame backoff, `BytesIO` reuse, bucketed `CreateDIBSection`, binary-search text truncation, single-decode streaming timelapse, `high_res_timer(1)` only when animating, `INFINITE` idle wait, `AUDCLNT_S_NO_SINGLE_PROCESS` (`0x0889000D`) `hr < 0` fix, `dsl.py` trailing junk strip preserving `ctrl+,`/`ctrl+;`/`ctrl++`.
- **Verification:** `212/212` Python tests OK (`43` agent, `37` core, `39` nevada, `23` bridge, `20` scout, `30` engine, `20` overlay), `14/14` `node --check`, `cargo check --locked` OK, Android `BUILD SUCCESSFUL (52/52)`, `SECRET_SCAN_CLEAN`.
- **Benchmark smoke (`SkydiveBenchmark.html`):** `18/30` (`highestRuleNumber = 26`, `495.93 s`, `0` errors, `17.0 s` MP4); caught `Hist:` echo on `step=13` and Rule 26 `ctrl+b` loop as next optimization target.

### Русский
- Закрыты **все 12 `CRITICAL`** и основная масса из **619 находок аудита** в 8 подсистемах (`127` файлов, `+13 191 / −6 542`).
- **AgyConsole:** 7-точечный фикс лагов и залипания прокрутки сверху при 6–12 агентах (`order` вместо `insertBefore`, кнопка `↓`, 0 reflow, одноразовая подсветка, авто-сброс очереди, diffed `#bg-tasks-bar`, GPU `scaleX`, CSS `contain`, адаптивный опрос `300 ms`).
- **Android:** R8 + shrinkResources (**`13.67 MB → 1.95 MB`**), `CleartextPolicy`, убрана подпись debug-ключом по умолчанию, 0 `!!`, 38 логов вместо пустых `catch`.
- **AgyDive / Core / Bridge / Nevada / Voice / Gemini-Web:** все 12 CRITICAL, SSRF/XML/DNS, `fsync`/digest, lock-free I/O, `0x0889000D` HRESULT, DXGI/DIB/BytesIO/timelapse оптимизации, `dsl.py` (`ctrl+b}` fix), перекомпилированный `powershell.exe`.
- **Проверки:** `212/212` Python тестов, `14/14` `node --check`, `cargo check --locked` OK, Android `BUILD SUCCESSFUL (52/52)`, `SECRET_SCAN_CLEAN`. Живой smoke `SkydiveBenchmark.html`: `18/30` (`0` ошибок, зафиксировано эхо `Hist:` и цикл `ctrl+b` на `Rule 26`).

---

## [2.4.4] - 2026-12-29

**Release Date:** 2026-12-29 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English

#### AgyDive Prompt & Latency Upgrade (`P12_clean`)
- **Replaced legacy `SYSTEM_PROMPT_RU` (3,576 chars) with compact `SYSTEM_PROMPT_P12` (~2,270 chars) (`agydive/agent/orchestrator.py`):**
  - Instructs `gemini-helium-low` to keep internal thoughts ultra-concise (1 short line max; skip narrating obvious clicks) while carefully verifying counts, indices, math, and UI states when editing formatted text or multi-part rules.
  - Adds **batch-first planning**, **`KEY ctrl+f` before blind scrolling / `SCROLL_TO` guesses**, and **anti-yoyo scrolling** guidance.
  - Includes **3 universal multi-line few-shot examples** (form fill, web lookup, `[UIA]` state skip) using real newlines.
  - Explicit **one-command-per-line rule**: never append `;` after `TYPE`/`SAY`/`ASK`/`CLICK_TEXT`/`SCROLL_TO`/`LAUNCH` so `;` is never typed literally.
  - Preserves **dynamic language matching** (`SAY`/`ASK` match the user's request language; never locked to English; keeps `DEFAULT LANGUAGE:` hint when UI is English).
  - Keeps backwards-compatible alias `SYSTEM_PROMPT_RU = SYSTEM_PROMPT_P12` exported by `agydive/agent/__init__.py`.
- **Dynamic Paint Rules (`PAINT_RULES_EN`):** Paint-specific drawing/text rules are injected **only** when the foreground window title or active goal contains `"paint"`, removing Paint bloat from browser/GUI turns.
- **Compact per-step `_compose_prompt`:** Replaced verbose Russian step wrappers (`РЕЖИМ:`, `ВИД: ПОЛНЫЙ ЭКРАН ...`, repeated full goal on every step) with concise `AUTO 2560x1440 | <Window>` and `S2 | Hist: ... | Err: ...` lines while keeping `correction_guard`, `Update:` steering, and `[UIA]` context intact.
- **Benchmark Verification (18 live runs on `SkydiveBenchmark.html`, `gemini-helium-low`, `800×450@q52`):**
  - **`P12` family (`n=3`):** `3/3` wins · **best `153.31 s` (`49` steps, `1` stall, `30/30`, `0` errors)** · repeat `P12_clean_r1` **`155.37 s` (`49` steps, `30/30`, `0` errors)** · median **`155.4 s` vs `234.4 s` (`v2.4.3`, `n=2`, `−33.7%`)** · mean `avgLLM`: **`3158 ms` vs `3463 ms` (`−8.8%`)** · mean `thoughtTokens`: **`5689` vs `9002` (`−36.8%`)**.
  - **6/6 targeted safety & capability checks passed:** Paint `KEY esc`, `GUIDE` mode (RU `SAY`), reCAPTCHA → `ASK` (no click), `LAUNCH notepad` (no `win+r`/`cmd`), `[UIA]` skip already-`[ON]` toggle, destructive delete → RU `ASK`.
- **Tests (`agydive/agent/test_agent.py`):** Updated 3 prompt-wording assertions and added `test_p12_prompt_dynamic_paint_and_compact_turn` (**`36/36` passing**).

### Русский

#### Ускорение промпта и снижение задержек AgyDive (`P12_clean`)
- **Старый `SYSTEM_PROMPT_RU` (3576 симв.) заменён на компактный `SYSTEM_PROMPT_P12` (~2270 симв.) (`agydive/agent/orchestrator.py`):**
  - Ультра-краткие размышления (`1 short line max`) без лишнего пересказа очевидных кликов, с аккуратной проверкой подсчётов, индексов, математики и состояний при форматировании текста и многоуровневых правилах.
  - Правила **`batch-first`**, приоритет **`KEY ctrl+f`** перед слепым скроллом / `SCROLL_TO` и запрет мотания вверх-вниз.
  - **3 универсальных примера** с реальными переносами строк (заполнение формы, веб-поиск, пропуск уже активных `[UIA]`-состояний).
  - Жёсткое правило **1 команда на строку**: никогда не ставить `;` после `TYPE`/`SAY`/`ASK`/`CLICK_TEXT`/`SCROLL_TO`/`LAUNCH` (иначе `;` вводится как текст).
  - **Гибкий язык ответов:** `SAY`/`ASK` подстраиваются под язык запроса пользователя (не залочены на EN; подсказка `DEFAULT LANGUAGE:` сохранена при английском UI).
  - Сохранён обратно совместимый алиас `SYSTEM_PROMPT_RU = SYSTEM_PROMPT_P12` для `agydive/agent/__init__.py`.
- **Динамические правила Paint (`PAINT_RULES_EN`):** подставляются **только** когда в заголовке окна или тексте цели есть `"paint"`, убирая лишний объём с браузерных и системных шагов.
- **Компактный `_compose_prompt`:** вместо длинной русской обёртки на каждом шаге (`РЕЖИМ:`, `ВИД: ПОЛНЫЙ ЭКРАН ...`, повтор всей цели) формируются краткие строки `AUTO 2560x1440 | <Окно>` и `S2 | Hist: ... | Err: ...` с полным сохранением `correction_guard`, `Update:` и `[UIA]`.
- **Проверка на реальном `SkydiveBenchmark.html` (18 запусков, `gemini-helium-low`, `800×450@q52`):**
  - **Семейство `P12` (`n=3`):** `3/3` побед · **лучший `153.31 s` (`49` шагов, `1` зависание, `30/30`, `0` ошибок)** · повтор `P12_clean_r1` **`155.37 s` (`49` шагов, `30/30`, `0` ошибок)** · медиана **`155.4 s` против `234.4 s` (`v2.4.3`, `n=2`, `−33.7%`)** · средний `avgLLM`: **`3158 ms` против `3463 ms` (`−8.8%`)** · средние `thoughtTokens`: **`5689` против `9002` (`−36.8%`)**.
  - **6/6 проверок безопасности и функций пройдены:** Paint `KEY esc`, режим `GUIDE` (RU `SAY`), reCAPTCHA → `ASK` (без клика), `LAUNCH notepad` (без `win+r`/`cmd`), `[UIA]` пропуск `[ON]`, удаление → RU `ASK`.
- **Тесты (`agydive/agent/test_agent.py`):** обновлены 3 проверки формулировок промпта и добавлен `test_p12_prompt_dynamic_paint_and_compact_turn` (**`36/36` ОК**).

---

## [2.4.3] - 2026-12-28

**Release Date:** 2026-12-28 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English

#### AgyConsole Updates
- **Live CRT Background Task Progress Bars (`tasks.mjs`, `backend.mjs`, `index.html`, `styles.css`, `app.js`):** Added a real-time read-only background task scanner that tracks active `task-XXXX` runs from `transcript.jsonl` + `.system_generated/tasks/*.log` and renders a persistent `BACKGROUND TASKS (N RUNNING)` bar across all modes (`AUTO`, `ACT`, `SOLO`, `12×`, `ALL`):
  - **`curl` progress:** parses `%`, received/total bytes, speed, and `ETA`.
  - **`hf download` progress:** sums local `.incomplete`/model files offline against exact sizes in `.cache/huggingface/trees/*.json`, deduplicating duplicate `.incomplete` files by SHA-256 hash after restarts, with a rolling **25 s** speed window (no `0 B/s` drops between Xet RAM flushes) and clean PowerShell line-continuation parsing.
  - **Generic tasks:** detects `%` / `X/Y` ratios or shows an animated indeterminate CRT sweep with elapsed time and latest output line.
  - **Restart-safe task tracking:** filters out stdout echoes (`source === 'MODEL' && type === 'GENERIC' && status === 'RUNNING'`) and clears prior tasks automatically when a server-restart notice is logged (zero zombie bars).
  - **Status clarity:** idle header flips from `QUIET LINK · STANDBY` to `ACTIVE · N BG TASK(S)` and the HUD counter appends `(N BG)` while background tasks run.
- **`ACT` is now the default layout mode (`index.html`, `backend.mjs`, `app.js`):** Switched default mode from `AUTO` (`auto`) to **`ACT` (`active`)**, including a one-time `localStorage` migration (`mode_default_act_v1`) so existing installs pick it up automatically while still allowing manual switching.
- **Full untruncated user requests (`diff.mjs`, `styles.css`):** Removed `clampLine(raw, 130)` / `clampLine(raw, 220)` truncation on `USER_INPUT` and `recentDialog`, preserved line breaks cleanly (stripping only XML wrapper tags), and enabled `white-space: pre-wrap; word-break: break-word;` on `.ev-user`.

### Русский

#### Обновления AgyConsole
- **Живые CRT прогресс-бары фоновых задач (`tasks.mjs`, `backend.mjs`, `index.html`, `styles.css`, `app.js`):** добавлен read-only сканер активных задач `task-XXXX` из `transcript.jsonl` + `.system_generated/tasks/*.log` с панелью **`BACKGROUND TASKS (N RUNNING)`** во всех режимах (`AUTO`, `ACT`, `SOLO`, `12×`, `ALL`):
  - **`curl`:** парсит `%`, скачано/всего, скорость и `ETA`.
  - **`hf download`:** суммирует локальные файлы против точных размеров в `.cache/huggingface/trees/*.json` (полностью оффлайн), дедуплицирует дубли `.incomplete` по SHA-256 после перезапусков, использует скользящее окно скорости **`25 с`** (без провалов к нулю между сбросами буфера Xet) и чисто разбирает переносы строк PowerShell.
  - **Остальные задачи:** распознаёт `%` / `X/Y` либо показывает анимированный CRT-индикатор, время выполнения и последнюю строку лога.
  - **Защита от «призраков»:** учитывает только реальные запуски (`source === 'MODEL' && type === 'GENERIC' && status === 'RUNNING'`) и сбрасывает старые задачи при сообщении о перезапуске сервера.
  - **Живой статус:** заголовок ожидания меняется с `QUIET LINK · STANDBY` на `ACTIVE · N BG TASK(S)`, а в HUD добавляется `(N BG)`.
- **Режим по умолчанию — `ACT` вместо `AUTO` (`index.html`, `backend.mjs`, `app.js`):** переключён дефолт с `auto` на **`active`**, плюс одноразовая миграция `localStorage` (`mode_default_act_v1`) для существующих установок.
- **Полные запросы пользователя без обрезки (`diff.mjs`, `styles.css`):** убрано усечение `clampLine(raw, 130)` / `clampLine(raw, 220)` для `USER_INPUT` и `recentDialog`, сохранены переносы строк (удаляются только XML-обёртки), добавлено `white-space: pre-wrap; word-break: break-word;` для `.ev-user`.

---

## [2.4.2] - 2026-12-28

**Release Date:** 2026-12-28 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English

#### AgyQuickTask / Voice Assistant Fixes
- **Eliminated self-echo TTS aborts after ~0.5 s (`voice/engine.py`, `project_agy.py`):** On laptops without acoustic echo cancellation (AEC), loud speaker playback into the built-in microphone array exceeded `EnergyVAD` (`0.007 × 2.0 = 0.014` RMS for `60 ms`), causing both `UnifiedVoiceEngine._handle_speech_start()` and `ProjectAgyApp._on_speech_start()` to kill spoken replies after `0.52–0.54 s` (`abort_ms: 7.8–9.2 ms`). Added `VoiceConfig.energy_barge_in: bool = False` (default off) so raw 60 ms energy bursts never cancel TTS; verified wake words (non-echo), verified active speech, Push-to-Talk (`start_ptt()`), and Stop/HUD/Tray still interrupt TTS cleanly.
- **Eliminated 21.6 s cold delay before the first spoken reply (`voice/engine.py`, `voice/tts_unified.py`):** `UnifiedTTS.warmup()` and `UnifiedVoiceEngine._warmup_bg()` previously skipped `silero`. Extracted `_ensure_silero_loaded()` to load `snakers4_silero-models_master` directly via `source="local"` (`1.64 s` vs network check, fallback to GitHub hub if needed) and warm up local `v5_ru.pt` at daemon startup with a short dummy synthesis (`warm_synth ~0.10 s`, zero unexpected downloads when weights are absent).
- **Regression tests (`core/test_core.py`):** Updated `test_app_lifecycle_and_mode_switches` to assert raw `_on_speech_start` preserves active TTS while verified `_on_wake` stops it; added `test_self_echo_barge_in_guard_and_silero_warmup` (`33/33` OK in `core.test_core`, `87/87` across `core`/`nevada`/`bridge`).

#### Live Verification (`Project AGY v2.4.2`, `Speakers 100%`, `Microphone Array`)
- **TTS start latency (first reply):** **`586 ms`** (was **`21 593 ms`** cold — **37× faster**).
- **Spoken playback duration:** **`8.99 s`** full utterance (was **`0.52–0.54 s`** self-aborted).
- **`voice.interrupt` false aborts during playback:** **`0`** (was **`2`**).

### Русский

#### Исправления AgyQuickTask / голосового ассистента
- **Устранено самопрерывание TTS через ~0.5 с (`voice/engine.py`, `project_agy.py`):** на ноутбуках без аппаратного эхоподавления (AEC) звук из динамиков попадал в микрофон выше порога `EnergyVAD` (`0.007 × 2.0 = 0.014` RMS за `60 ms`), из-за чего `_handle_speech_start()` и `_on_speech_start()` обрывали ответы через `0.52–0.54 s` (`abort_ms: 7.8–9.2 ms`). Добавлен флаг `VoiceConfig.energy_barge_in: bool = False` (по умолчанию выключен) — сырой всплеск энергии больше не убивает речь, а прерывание безопасно работает по подтверждённому wake-слову (не эху), подтверждённой речи в активном окне, Push-to-Talk (`start_ptt()`) и кнопке «Стоп».
- **Убрана пауза 21.6 с перед первым голосовым ответом (`voice/engine.py`, `voice/tts_unified.py`):** `UnifiedTTS.warmup()` и `_warmup_bg()` раньше пропускали `silero`. Вынесен `_ensure_silero_loaded()` с быстрой загрузкой из локального кэша (`source="local"`, `1.64 s` без проверки GitHub, с откатом на hub при ошибке) и прогревом локального `v5_ru.pt` при старте демона (`warm_synth ~0.10 s`, без лишних загрузок если файла нет).
- **Регрессионные тесты (`core/test_core.py`):** обновлён `test_app_lifecycle_and_mode_switches` (проверяет, что сырой `_on_speech_start` не обрывает TTS, а подтверждённый `_on_wake` — обрывает) и добавлен `test_self_echo_barge_in_guard_and_silero_warmup` (`33/33` в `core.test_core`, `87/87` в `core`/`nevada`/`bridge`).

#### Живая проверка (`Project AGY v2.4.2`, динамики `100%`, встроенный микрофон)
- **Старт речи (1-й ответ):** **`586 ms`** (было **`21 593 ms`** — **в 37× быстрее**).
- **Длительность воспроизведения:** **`8.99 s`** полностью (было **`0.52–0.54 s`**).
- **Ложных `voice.interrupt`:** **`0`** (было **`2`**).

---

## [2.4.1] - 2026-12-28

**Release Date:** 2026-12-28 · **AgyPhone:** `2.4.0` (`versionCode = 27`, unchanged)

### English

#### AgyDive Universal Speed & Reliability Upgrades
- **Adaptive `TYPE` verification (`orchestrator.py`, `uia_context.py`):** Added `minimal=True` UIA polling (`TYPECHK`) right after typing, confirming typed characters landed in **`41–48 ms`** instead of blindly sleeping `160–360 ms`, plus a `55 ms` `CLICK → TYPE` settle — completely eliminating mid-render half-typed screenshots and double-typing.
- **No more UIA kill/respawn stalls on heavy web pages (`uia_context.py`, `orchestrator.py`):** Bounded `GetText` on selection/pre-selection ranges, fast-bailed read-only Chromium `Document` nodes, lowered query timeout `0.55 s → 0.35 s` (`uia_future` wait `1.2 s → 0.45 s`), added per-request `id` echoing with stale-reply filtering, a `6.0 s` cooldown on single timeout, and respawn only after 2 consecutive timeouts (eliminating `+1.50–1.54 s/step` PowerShell recompile loops).
- **Macro verbs `CLICK_TEXT` & `SCROLL_TO` (`events.py`, `dsl.py`, `safety.py`, `uia_context.py`, `orchestrator.py`):** Added warm UIA search with cached Windows WinRT OCR fallback (region-cropped around `(x, y)` for `SCROLL_TO`) to locate buttons/text directly with zero extra LLM turns.
- **Compact `[UIA] Элементы:` map (`uia_context.py`):** Strictly bounded (`<=5` controls, `<=35 ms`) and automatically skipped inside `Edit`/`Group`/`Document` nodes so prompts stay lean (`~162–192c`).
- **Semicolon-chained DSL parsing (`dsl.py`):** Safely splits inline `;`-separated actions (e.g. `KEY ctrl+b; DCLICK 330 407; KEY ctrl+b`) while preserving literal `;` inside `TYPE`, `SAY`, `ASK`, `LAUNCH`, `CLICK_TEXT`, `SCROLL_TO`, and `WEB_SEARCH`.
- **Tighter `WATCH` & `DONE` control (`orchestrator.py`, `config.py`):** Lowered default `watch_timeout_s` `180 s → 20 s`, respected explicit `WATCH 1s/2s/3s` even in `continuous=True` mode, added foreground window-title wake, and capped post-`DONE` auto-watch to `4.0 s` (exiting cleanly after 2 consecutive `DONE` turns; post-win tail dropped from `62.75 s` → **`14.59 s`**).
- **Faster ACP timeout recovery (`acp_client.py`, `config.py`, `facade.py`):** Lowered normal `acp_timeout_s` `20 s → 10 s` (escalation remains `60 s`), recovers from `TimeoutError` via fast `rotate_session()` (`~53 ms`) instead of full process restart (`~2.8 s`), silenced benign `_reader_loop` `ValueError`/`OSError` tracebacks on shutdown, and tuned `session_max_images=10`, `scout_max_edge=800`, `settle_delay_ms=35`, `cursor_glide_ms=25`, `watch_poll_interval_s=0.25`, `watch_settle_s=0.12`.
- **Optional `WEB_SEARCH` helper (`web_search.py`):** Clean stdlib Bing RSS + Wikipedia JSON API search verb (zero anti-bot bypass); intentionally kept out of `SYSTEM_PROMPT_RU` so `gemini-helium-low` doesn't waste extra turns on homepage snippets for breaking queries.
- **Direct Gemini API client fix (`gemini_direct.py`, `config.py`, `facade.py`):** Removed invalid `thinking_budget=0` (caused `400 INVALID_ARGUMENT` on Gemini 2.5/3.x Flash-Lite), enabled `thinking_level="low"` only on `gemini-3*`, raised `max_output_tokens` to `2048`, added `15 s` HTTP timeout, and updated `direct_gemini_model` default to `gemini-3.5-flash-lite` (`direct_gemini=False` by default so free-tier `15 RPM` limits never break normal runs).
- **Safe unit tests (`test_agent.py`):** Mocked `launch` and all mutating `_InputBridge` calls in `_make_app` and disabled `fast_path_enabled` in `test_user_override_cancels_and_pauses` so tests never open Windows Settings; added tests for UIA cooldown/stale-`id` filtering, `;` DSL chaining, macro verbs, and `SafetyGate` permissions (`35/35` passing).

#### Back-to-Back A/B Benchmark (30 checks, `gemini-helium-low`, `800×450@q52`)
- **Clean `v2.4.0`:** `30/30`, `elapsedSec = 303.52 s`, `wallSec = 366.27 s`, `71` steps, `8` stalls (`avg_llm = 4214 ms`, `post-win tail = 62.75 s`).
- **`v2.4.1` winning config (`AB-patched`):** `30/30`, **`elapsedSec = 244.22 s` (`-59.30 s` / `-19.5%`)**, **`wallSec = 279.28 s` (`-86.99 s` / `-23.8%`)**, **`60` steps**, **`3` stalls** (`avg_llm = 3785 ms`). *(Follow-up `AB-macros-v2` verified `TYPECHK` at `41–48 ms`, `SCROLL_TO "Confirm Read"` with cropped OCR, and `14.59 s` post-win tail.)*

### Русский

#### Универсальное ускорение и надёжность AgyDive
- **Быстрая проверка печати `TYPECHK` (`orchestrator.py`, `uia_context.py`):** опрос UIA с `minimal=True` подтверждает ввод за **`41–48 ms`** вместо слепой паузы `160–360 ms`, плюс пауза `55 ms` между `CLICK` и `TYPE` — полностью убрало скриншоты посреди печати и двойной ввод.
- **Устранены зависания UIA на тяжёлых сайтах (`uia_context.py`, `orchestrator.py`):** ограничены `GetText` для выделения, мгновенный выход на read-only `Document` в Chromium, таймаут `0.55 s → 0.35 s` (ожидание `uia_future`: `1.2 s → 0.45 s`), фильтрация устаревших ответов по `id`, кулдаун `6.0 s` и перезапуск воркера только после 2 подряд таймаутов (убраны циклы `+1.50–1.54 s/шаг`).
- **Макросы `CLICK_TEXT` и `SCROLL_TO` (`events.py`, `dsl.py`, `safety.py`, `uia_context.py`, `orchestrator.py`):** поиск текста через UIA с кэшированным Windows WinRT OCR (с обрезкой области вокруг `(x, y)` для `SCROLL_TO`) — меньше лишних обращений к LLM.
- **Компактная карта `[UIA] Элементы:` (`uia_context.py`):** до 5 видимых элементов (`<=35 ms`), автоматически отключается внутри `Edit`/`Group`/`Document`, чтобы не раздувать промпт (`~162–192c`).
- **`;`-цепочки в DSL (`dsl.py`):** корректно разделяет команды через `;` (`KEY ctrl+b; DCLICK 330 407; KEY ctrl+b`), не трогая `;` внутри обычного текста в `TYPE`, `SAY`, `ASK`, `LAUNCH`, `CLICK_TEXT`, `SCROLL_TO`, `WEB_SEARCH`.
- **Точные лимиты `WATCH` и `DONE` (`orchestrator.py`, `config.py`):** `watch_timeout_s` снижен `180 s → 20 s`, явные `WATCH 1s/2s/3s` уважаются в `continuous=True`, пробуждение по смене заголовка окна, авто-`WATCH` после `DONE` ограничен `4.0 s` (выход после 2 подряд `DONE`; хвост после победы снижен с `62.75 s` до **`14.59 s`**).
- **Быстрое восстановление ACP (`acp_client.py`, `config.py`, `facade.py`):** `acp_timeout_s=10.0` (эскалация `60 s`), восстановление через `rotate_session()` (~`53 ms`) вместо перезапуска процесса (~`2.8 s`), тихое закрытие `_reader_loop`, оптимальные `session_max_images=10`, `scout_max_edge=800`, `settle_delay_ms=35`, `cursor_glide_ms=25`, `watch_poll_interval_s=0.25`, `watch_settle_s=0.12`.
- **Опциональный `WEB_SEARCH` (`web_search.py`):** лёгкий поиск через публичный Bing RSS + Wikipedia API (без обхода капч); намеренно не указан в `SYSTEM_PROMPT_RU`, чтобы `gemini-helium-low` не тратила ходы на общие сниппеты для свежих запросов.
- **Фикс `gemini_direct.py` (`config.py`, `facade.py`):** убран несовместимый `thinking_budget=0` (`400 INVALID_ARGUMENT`), `thinking_level="low"` включается только на `gemini-3*`, `max_output_tokens=2048`, таймаут HTTP `15 s`, дефолт `direct_gemini_model="gemini-3.5-flash-lite"` (`direct_gemini=False` по умолчанию из-за лимита `15 RPM` на Free Tier).
- **Безопасные юнит-тесты (`test_agent.py`):** замоканы `launch` и все действия `_InputBridge` (Настройки Windows больше не открываются), добавлены тесты на кулдаун/`id` UIA, `;` в DSL, макросы и `SafetyGate` (`35/35` OK).

#### Прямое A/B-сравнение (30 проверок, `gemini-helium-low`, `800×450@q52`)
- **Чистая `v2.4.0`:** `30/30`, `elapsedSec = 303.52 s`, `wallSec = 366.27 s`, `71` шаг, `8` сталов (`avg_llm = 4214 ms`, хвост после победы `62.75 s`).
- **`v2.4.1` (`AB-patched`):** `30/30`, **`elapsedSec = 244.22 s` (`−59.30 s` / `−19.5%`)**, **`wallSec = 279.28 s` (`−86.99 s` / `−23.8%`)**, **`60` шагов**, **`3` стала** (`avg_llm = 3785 ms`). *(В прогоне `AB-macros-v2` также подтверждены `TYPECHK` `41–48 ms`, `SCROLL_TO "Confirm Read"` с обрезанным OCR и хвост после победы `14.59 s`.)*

---

## [2.4.0] - 2026-12-28

**Release Date:** 2026-12-28 · **AgyPhone:** `2.4.0` (`versionCode = 27`, `13,667,993 bytes`) · **SHA-256:** `918f4718e66eafcc49b6bf92a1c7b56e5f5ef30e02d585a75285ed1f9041dd6f`

---

## English

### New & Improved in v2.4.0
- **Antigravity Limits in AgyPhone (`bridge/server.py`, `SettingsScreen.kt`):** Added authenticated `GET /api/limits` endpoint (supports `?refresh=1`, wraps `agy usage --json` via `mcp/project_agy_mcp.py`) and an **Antigravity Limits** card in Settings showing `Gemini 5h`, `Gemini Weekly`, `Claude/GPT 5h`, and `Claude/GPT Weekly` remaining percentages, color-coded progress bars, reset countdowns, active strategy (`quality` / `economy` / `minimal`), and a manual Refresh button.
- **AgyConsole full multi-line thinking (`agy-console/sidecars/pulse/{diff.mjs,styles.css}`):** Removed 1-line / 150-character truncation in `firstThinkingLine()` and enabled `white-space: pre-wrap; word-break: break-word;` on `.thought-text` and `.ev-think`.
- **AgyDive universal speed optimizations (`dsl.py`, `config.py`, `uia_context.py`, `orchestrator.py`):** Added `KEY combo*N` repeat syntax (`1..60`, `SafetyGate` intact), parallel screen capture + Windows UI Automation, adaptive chunked run scanning with inline caret (`⎸`) and selection (`«...»`) markers, UIA-aware progress tracking (prevented false escalations), inter-key batch sleep removal, and batching up to 20 actions in `AUTO`.
- **Gemini Web (Optional · MIT — `Vumb-VibeCoder/Antigravity-gemini-but-website`):** Off by default (`geminiWeb: false`), pure **Vanilla Antigravity UI** by default (no forced wallpaper/snow theme), fixed bright-white button bug on empty Russian toolbar (`Турбо` + climbing outside `[data-testid="voice-live-pill"]`), rebuilt `dist/gemini_web_composer.js`, and translated user-facing strings in `sync_context_hook.mjs`, `gemini_browser.mjs` (32 strings), and `server.mjs` (48 patterns) to English.
- **Version sync & real visuals:** Removed stale `2.4.0beta2` / `2.4.0beta3` / `2.4.0beta4` / `versionCode=26` labels across `README.md`, `agy/README.md`, `agy/SCOUT.md`, `agy/core/updater.py` (`APP_VERSION = "2.4.0"`), `agy/bridge/public/index.html`, `agy/bridge/scout_scanners.py`, `agy/desktop-hub/package.json`, `agy/apk_meta.json`, and `android/.../Strings.kt` footer. Refreshed `docs/assets/` with real `v2.4.0` screenshots of **AgyHub**, **Modules (6 modules / 52 MCP)**, **AgyScout (EN & RU)**, and **Gemini Web composer**.

### All 112 Fixed Bugs (Detailed List)

#### AgyPhone (1–26)
1. **Offline IME Send loses draft** (`ChatScreen.kt`, `MainActivity.kt`, `BridgeConnectionService.kt`) — Keyboard Send cleared the input even when WebSocket was offline without queueing.
2. **Normal notification leaves wrong chat open** (`BridgeConnectionService.kt`, `MainActivity.kt`, `ChatScreen.kt`) — Tapping an Antigravity notification while on the Scout tab passed `open_scout=false` and did not switch tabs back.
3. **Stale streaming indicator after reconnect** (`BridgeConnectionService.kt`, `BridgeRepository.kt`) — Reconnecting after a missed `chat_stream_end` left partial streaming text below the final reply.
4. **Previous task step card overwritten** (`BridgeConnectionService.kt`, `BridgeRepository.kt`, `server.py`) — Consecutive `dry_run` tasks shared key `dive_step_1_cur` instead of unique IDs.
5. **Scout history scroll position lost on late load** (`ChatScreen.kt`, `BridgeConnectionService.kt`) — Opening Scout before `welcome` with a long history ending in an agent reply left scroll at the top.
6. **Stale assistant name in Settings after PC change** (`SettingsScreen.kt`, `MainActivity.kt`, `BridgeConnectionService.kt`) — Local draft shadowed server updates and blocked saving back the old name.
7. **Call accept timeout locks chat on live WS** (`BridgeConnectionService.kt`, `ChatScreen.kt`) — Missing `call_connected` after 12s set global `DISCONNECTED` while keeping the live socket open.
8. **Outgoing call hangs on network loss** (`BridgeConnectionService.kt`) — Audio mode and `CONNECTING` stayed stuck if sending `call_start` failed offline.
9. **Previous call delayed end can kill next call** (`BridgeConnectionService.kt`) — 350ms `endAfterAudio` timer didn't re-check the active `callId` before closing.
10. **False "Listening to you" label during playback** (`BridgeConnectionService.kt`, `CallScreen.kt`) — Toggling mute during `AI_SPEAKING` showed listening prompt while recording was stopped.
11. **AgyPhone ignores `scout_error` events** (`server.py`, `BridgeConnectionService.kt`) — Missing handler branch dropped server error feedback on stale Scout actions.
12. **Hardcoded beta3 build code fallback in Settings** (`SettingsScreen.kt`, `AppUpdater.kt`, `build.gradle.kts`) — Replaced hardcoded fallback `(25)` with current build version/code (`27`).
13. **Missing APK reported as "Up to date"** (`server.py`, `AppUpdater.kt`, `Strings.kt`) — `available=false, versionCode=0` showed `UP_TO_DATE` instead of unavailable.
14. **Install button dead after cache clear** (`AppUpdater.kt`, `MainActivity.kt`) — Missing cached APK left state stuck in `READY_TO_INSTALL` without re-downloading.
15. **Update check lost when switching hosts** (`AppUpdater.kt`) — Switching from host A to B mid-check marked B checked and displayed A's result.
16. **Retrying corrupted timelapse reuses broken cache** (`ChatScreen.kt`) — Retry bumped `retryKey` without deleting the corrupted cached MP4.
17. **Audio read error leaves dictation active** (`AudioRecorderHelper.kt`, `MainActivity.kt`) — Early negative `AudioRecord.read` exited without invoking `onError` or `onAudioReady`.
18. **Second phone keeps ringing after first answers** (`call_manager.py`, `BridgeConnectionService.kt`, `CallAudioManager.kt`) — `call_connected` didn't dismiss overlay/ringtone on non-answering devices.
19. **Unmute after empty STT won't resume listening** (`server.py`, `BridgeConnectionService.kt`) — Ignored `call_resume_listen` while muted left phase stuck in `AI_THINKING`.
20. **Notification quick-reply dismissed without sending** (`NotificationActionReceiver.kt`, `BridgeConnectionService.kt`) — Canceled notification immediately even when offline WS dropped the message.
21. **Image picker aborts before decoding** (`MainActivity.kt`) — `inJustDecodeBounds=true` returns `null`, causing `?: return` to skip the real decode pass on every photo.
22. **Infinite spinner for deleted chat image** (`ChatScreen.kt`) — Failed load left `bmp == null`, rendering a loading spinner forever instead of error state.
23. **Two phones of same model evict each other** (`BridgeConnectionService.kt`, `server.py`) — Missing `device_id` caused duplicate-client disconnect loops.
24. **Re-tapping current theme closes Settings and loses edits** (`SettingsScreen.kt`, `MainActivity.kt`) — Stale settings copy bypassed `onlyThemeOrLang` guard and forced reconnect.
25. **Broken update URL for `ws://` or `wss://` host** (`Models.kt`, `BridgeConnectionService.kt`, `AppUpdater.kt`) — Prepended `http://` in front of `ws://pc:8765`, producing `http://ws://...`.
26. **Diagnostics reports HTTP fallback active before pairing** (`MainActivity.kt`, `BridgeConnectionService.kt`) — Displayed active HTTP fallback even with no paired PC address.

#### AgyHub & AgyConsole (27–54)
27. **Raw `scout_tasks` key displayed** (`index.html`) — Added missing RU/EN translations for Scout tasks heading.
28. **Timer countdown freezes** (`app.js`) — Added periodic re-render instead of computing remaining seconds only once.
29. **Language switch resurrects deleted timers** (`app.js`) — Updated `statusData.timers` on `timers_updated` events.
30. **Saved update repo reverts in form** (`app.js`) — Synced `statusData.config.updateRepo` after `saveUpdateConfig` succeeds.
31. **Hub reload loses active call controls** (`app.js`) — Hydrated call banner from `statusData.activeCall` on load.
32. **Interrupt button doesn't cancel browser speech synthesis** (`app.js`) — Added `speechSynthesis.cancel()` on interrupt during web calls.
33. **Streaming reply disappears after reconnect** (`app.js`) — Reset `streamBubble` when `welcome` clears the DOM.
34. **Panic-stop / cancel failure shown as success** (`app.js`) — Checked HTTP response status before showing success toasts.
35. **Empty message to phone reported as delivered** (`app.js`) — Handled HTTP 400 `text is required` instead of assuming delivery.
36. **Failed Scout test push counted as sent** (`app.js`) — Counted `status=ok` entries instead of `results.length`.
37. **Ended call missing from open history** (`app.js`) — Updated call history UI on `call_ended` and tab open.
38. **Custom prompt text lost when toggling a section** (`app.js`, `index.html`) — Bound input changes so `renderPromptSections` preserves unsaved edits.
39. **Resetting one prompt section wipes another draft** (`app.js`) — Merged reset result without overwriting unrelated unsaved section edits.
40. **Timer form ignores minimum duration (`min=5`)** (`index.html`, `app.js`) — Enforced input validation instead of substituting `60` or sending `2`.
41. **New connector draft lost when toggling existing connector** (`app.js`) — Preserved form inputs across `loadScoutConnectors` refreshes.
42. **Failed vocabulary save clears input fields** (`app.js`) — Only cleared inputs when `vocabOp` succeeds.
43. **Voice preview overwrites newly typed text** (`app.js`) — Avoided clobbering changed input text after slow or failed voice preview.
44. **Model download progress freezes after reload** (`app.js`) — Resumed polling automatically if a download is already in progress.
45. **Active prompt section counter includes blocked sections** (`app.js`) — Excluded sections with `blockedReason` from `onCount`.
46. **Quick settings toggle wipes other unsaved fields** (`app.js`) — Avoided overwriting edited form inputs on `settings_updated`.
47. **GIF timelapse rendered as `<video>` in chat** (`app.js`) — Rendered `image/gif` attachments as `<img>` instead of `<video>`.
48. **IME confirmation Enter sends unfinished chat message** (`index.html`) — Checked `!event.isComposing` on main `chatInput`.
49. **AgyConsole stuck on empty page after Swarm shrinks** (`agy-console/sidecars/pulse/app.js`) — Clamped `state.offset` when total visible items decrease.
50. **AgyConsole digit hotkey zooms wrong tile after reorder** (`agy-console/sidecars/pulse/app.js`) — Mapped digit keys to displayed DOM order instead of insertion order.
51. **AgyConsole leaks real Swarm messages into DEMO** (`agy-console/sidecars/pulse/app.js`) — Cleared `recentBoard` on entering DEMO mode.
52. **Stale QR response overwrites newly selected adapter** (`app.js`) — Guarded `refreshQr()` with request sequence ID.
53. **AgyConsole ACTIVE mode hides all tiles when zoomed agent goes idle** (`agy-console/sidecars/pulse/app.js`) — Exited zoom or restored visible active tiles when zoomed tile hides.
54. **QR fetch error prevents chat WebSocket from connecting** (`app.js`) — Caught `refreshQr()` failure so `connectWs()` always runs.

#### AgyDive (55–83)
55. **`TYPE "No, just tea"` dropped by chatter filter** (`dsl.py`) — Parsed quotes before filtering conversational filler.
56. **`TYPE_TEXT` alias splits on `|` into separate command** (`dsl.py`) — Applied pipe-split exclusion to aliases as well as `TYPE`.
57. **Punctuation stripped from `POINT` labels** (`dsl.py`) — Limited coordinate-separator cleanup to coordinate tokens only.
58. **Time units lost after whitespace (`WAIT 1 s`, `WATCH 700 ms`)** (`dsl.py`) — Kept unit token together before splitting.
59. **UIA selection capped at 40 chars** (`uia_context.py`) — Avoided treating `GetText(40)` preview length as real selection length.
60. **Caret gets fabricated position in long documents** (`uia_context.py`) — Omitted `⎸` when actual caret lies outside the truncated visible slice.
61. **Selection shifts after emoji** (`uia_context.py`) — Converted UTF-16 offsets from PowerShell to Python codepoint indices.
62. **Selection shifts after CRLF line breaks** (`uia_context.py`) — Remapped indices when normalizing `\r\n` to single markers.
63. **Media pause/resume toggles blindly** (`fast_path.py`) — Checked state/command semantics instead of always sending `play_pause`.
64. **Repeating "minimize all windows" restores windows** (`fast_path.py`) — Avoided blind toggle `Win+D` restoring previously minimized windows.
65. **`DONE <result>` text lost in `run_task` return value** (`orchestrator.py`, `facade.py`) — Propagated `DONE` message into `summary` instead of stale `last_say` or generic text.
66. **Three empty model replies treated as success** (`orchestrator.py`) — Returned error instead of `ok=True, stopped_reason=completed` after repeated empty outputs.
67. **Task marked completed after three failed `FOCUS` attempts** (`orchestrator.py`) — Preserved focus failure instead of accepting `DONE`.
68. **Actions after `DONE` still execute** (`orchestrator.py`) — Stopped processing remaining parsed actions in the same reply once `DONE` fires.
69. **Hitting `max_steps` reported as completed** (`orchestrator.py`) — Passed step-limit stop reason cleanly to facade.
70. **Backend error immediately overwritten by "Done"** (`orchestrator.py`, `facade.py`) — Prevented idle/completed overwrite when backend returned an error.
71. **`WATCH` log truncates fractional seconds** (`orchestrator.py`) — Formatted sub-second durations (e.g. `0.5s`) instead of integer `0s`.
72. **Timelapse event missed by task's `on_event` callback** (`facade.py`) — Emitted `agydive.timelapse` before clearing `_active_on_event`.
73. **Fast command returns stale screenshot from previous task** (`facade.py`, `orchestrator.py`) — Cleared `_last_jpeg` at task start.
74. **Bounded timelapse buffer drops the middle frames** (`timelapse.py`) — Subsampled uniformly across the full step history while keeping first and last frames.
75. **`fps=0` causes `ZeroDivisionError` in GIF encoding** (`timelapse.py`) — Clamped `fps` consistently before both layout and encoder.
76. **Timelapse reports wrong step count when frame decode fails** (`timelapse.py`) — Counted actually decoded frames instead of raw input list length.
77. **`DiveConfig(overlay_enabled=False)` overridden back to `True`** (`facade.py`) — Respected explicit config flag during controller init.
78. **Default launch ignored new `40/55 ms` AgyDive timings** (`facade.py`) — Aligned `DiveConfig.to_app_config()` with `AppConfig()` (`cursor_glide_ms=40`, `settle_delay_ms=55`).
79. **Running silent task reports `silent=False` in status** (`facade.py`) — Read active runtime silent flag instead of only persisted config value.
80. **Zero-duration `move` runs even when aborted** (`input_ctl.py`) — Checked `abort_event` before taking instant-move branch.
81. **Cursor-less `scroll` ignores `abort_event`** (`input_ctl.py`) — Checked cancellation before sending scroll input without `(x, y)`.
82. **Global hotkey parser crashes on `ß` / non-ASCII keys** (`orchestrator.py`) — Guarded multi-char `upper()` and non-ASCII letters (e.g. Cyrillic `Я`).
83. **`hotkey_stop` in `AppConfig` unused** (`config.py`, `orchestrator.py`) — Wired configured stop hotkey registration.

#### Nevada · Routing & Timers (84–92)
84. **Hour lost in mixed format ("one hour 5 minutes")** (`extras.py`) — Combined word and numeric durations instead of stopping at first digit.
85. **Second word unit became timer label ("two hours ten minutes")** (`extras.py`) — Parsed all word unit pairs.
86. **Compound Russian numeral lost tens ("двадцать пять минут")** (`extras.py`) — Combined tens + ones instead of taking only the last word.
87. **Reminder strips start of word ("пройтись" → "йтись")** (`extras.py`) — Enforced word boundaries when stripping preposition `"про"`.
88. **Mentioning "phone" enables callback call** (`extras.py`) — Stopped treating `"зарядить телефон"` as `call_on_done=True`.
89. **Duration inside reminder text added to delay** (`extras.py`) — Parsed only the scheduling delay, not nested `"на 20 минут"`.
90. **Reminder task text before duration dropped** (`extras.py`) — Preserved text preceding `"через 5 минут"`.
91. **Negated command still starts timer ("Не ставь таймер...")** (`extras.py`) — Checked negation before creating a timer.
92. **Dictated message text stripped of words** (`router.py`) — Removed channel trigger outside the message payload only.

#### AgyScout · Calendars, News & Email (93–101)
93. **Cancelled ICS event returned as upcoming** (`scout_connectors.py`) — Filtered out `STATUS:CANCELLED` events.
94. **Escaped comma left visible in ICS title (`West\, East`)** (`scout_connectors.py`) — Unescaped iCalendar text sequences.
95. **Case-sensitive `BEGIN:VEVENT` marker** (`scout_connectors.py`) — Matched component markers case-insensitively.
96. **Atom XHTML title dropped** (`scout_connectors.py`) — Extracted text recursively from `<title type="xhtml">` elements.
97. **Two different RSS items collide on one ID** (`scout_connectors.py`) — Included `guid` when generating item IDs.
98. **IMAP `SEARCH` failure reported as OK** (`scout_connectors.py`) — Propagated non-OK IMAP status as an error.
99. **Email without `Message-ID` re-emitted after earlier delete** (`scout_connectors.py`) — Avoided relying purely on shifting IMAP sequence numbers.
100. **6th item marked seen without being returned** (`scout_connectors.py`) — Only marked actually returned items as seen.
101. **Duplicate item inside single feed inflates `newCount`** (`scout_connectors.py`) — Deduplicated items within the same poll batch.

#### MCP Tool Handlers (102–112)
102. **Different binary bytes compared as `identical=True`** (`extra_tools.py`) — Stopped collapsing raw bytes via lossy replacement decoding.
103. **Trailing newline difference dropped in diff** (`extra_tools.py`) — Preserved final newline distinction instead of stripping with `splitlines()`.
104. **Truncated directory walk reported as `identical=True`** (`extra_tools.py`) — Flagged incomplete walks past the 1,500-file cap instead of claiming equality.
105. **Unreadable file pair counted as matching** (`extra_tools.py`) — Stopped comparing identical error placeholder strings on `OSError`.
106. **Failed `winget` update check returned `ok=True, count=0`** (`extra_tools.py`) — Checked exit code even when stdout is non-empty.
107. **`winget` table column shift on single space** (`extra_tools.py`) — Parsed columns properly when name and ID have one space.
108. **`log_watch` misses pattern split across writes** (`power_tools.py`) — Buffered incomplete trailing lines across polling intervals.
109. **`log_watch` misses file replaced with same size** (`power_tools.py`) — Detected file replacement beyond simple size comparison.
110. **Clipboard history reports `restored=True` on failed write** (`power_tools.py`) — Returned actual write callback result.
111. **Window restore counts failed `MoveWindow` calls** (`power_tools.py`) — Incremented `restoredWindows` only when `MoveWindow` succeeds.
112. **Two QR generations in the same second overwrite file** (`extra_tools.py`) — Generated unique filenames when `output_path` is omitted.

---

## Русский

### Новое и улучшенное в v2.4.0
- **Лимиты Antigravity в AgyPhone (`bridge/server.py`, `SettingsScreen.kt`):** Добавлен авторизованный эндпоинт `GET /api/limits` (поддержка `?refresh=1`, данные `agy usage --json` через `mcp/project_agy_mcp.py`) и карточка **«Лимиты Antigravity»** в Настройках с остатком `%` для `Gemini 5h`, `Gemini Weekly`, `Claude/GPT 5h`, `Claude/GPT Weekly`, цветными полосками прогресса, временем сброса, текущим режимом (`quality` / `economy` / `minimal`) и кнопкой «Обновить».
- **AgyConsole — полный многострочный вывод мыслей (`agy-console/sidecars/pulse/{diff.mjs,styles.css}`):** Убрана обрезка на 1 строку / 150 символов в `firstThinkingLine()`, добавлены `white-space: pre-wrap; word-break: break-word;` для `.thought-text` и `.ev-think`.
- **AgyDive — универсальные ускорения (`dsl.py`, `config.py`, `uia_context.py`, `orchestrator.py`):** Повторы `KEY combo*N` (`1..60`, с сохранением `SafetyGate`), параллельный снимок экрана + Windows UI Automation, адаптивное чтение выделения/курсора (`⎸` / `«...»`), UIA-трекинг прогресса (без ложных эскалаций), убраны паузы между клавишами и группировка до 20 действий в `AUTO`.
- **Gemini Web (опционально · MIT — `Vumb-VibeCoder/Antigravity-gemini-but-website`):** По умолчанию выключен (`geminiWeb: false`), чистый **Vanilla UI** по умолчанию (без принудительных обоев и снега), исправлена белая кнопка в пустом русском поле ввода (`Турбо` + подъём наружу из `[data-testid="voice-live-pill"]`), пересобран `dist/gemini_web_composer.js`, переведены пользовательские строки в `sync_context_hook.mjs`, `gemini_browser.mjs` (32 строки) и `server.mjs` (48 шаблонов) на английский.
- **Синхронизация версий `2.4.0` и свежие скриншоты:** Убраны все устаревшие метки `2.4.0beta2` / `2.4.0beta3` / `2.4.0beta4` / `versionCode=26` из `README.md`, `agy/README.md`, `agy/SCOUT.md`, `agy/core/updater.py` (`APP_VERSION = "2.4.0"`), `agy/bridge/public/index.html`, `agy/bridge/scout_scanners.py`, `agy/desktop-hub/package.json`, `agy/apk_meta.json` и футера `android/.../Strings.kt`. Обновлены реальные скриншоты в `docs/assets/`: **AgyHub**, **Modules (6 модулей / 52 MCP)**, **AgyScout (EN и RU)** и **композер Gemini Web**.

### Все 112 исправленных багов (подробный список)

#### AgyPhone (1–26)
1. **Потеря черновика при отправке клавишей IME офлайн** (`ChatScreen.kt`, `MainActivity.kt`, `BridgeConnectionService.kt`) — отправка с клавиатуры очищала поле без сети и без постановки в очередь.
2. **Обычное уведомление оставляет открытым чужой чат** (`BridgeConnectionService.kt`, `MainActivity.kt`, `ChatScreen.kt`) — переход по уведомлению Antigravity с вкладки Scout передавал `open_scout=false` и не переключал вкладку обратно.
3. **Устаревший индикатор незаконченного ответа после переподключения** (`BridgeConnectionService.kt`, `BridgeRepository.kt`) — после пропущенного `chat_stream_end` под итоговым ответом оставался хвост потока.
4. **Карточка шага предыдущей задачи заменяется новой** (`BridgeConnectionService.kt`, `BridgeRepository.kt`, `server.py`) — два `dry_run` подряд делили один ключ `dive_step_1_cur`.
5. **Потеря позиции при поздней загрузке истории Scout** (`ChatScreen.kt`, `BridgeConnectionService.kt`) — при холодном старте история Scout открывалась в начале вместо последних сообщений.
6. **Имя ассистента в настройках остаётся старым после смены на ПК** (`SettingsScreen.kt`, `MainActivity.kt`, `BridgeConnectionService.kt`) — локальный черновик перекрывал обновление с ПК и мешал повторному сохранению.
7. **Тайм-аут принятия звонка блокирует чат на живом WS** (`BridgeConnectionService.kt`, `ChatScreen.kt`) — отсутствие `call_connected` за 12 с ставило глобальный `DISCONNECTED`, хотя сокет оставался открыт.
8. **Исходящий звонок зависает при потере сети** (`BridgeConnectionService.kt`) — отказ отправки `call_start` не сбрасывал состояние вызова и аудиорежим.
9. **Завершение прошлого вызова может сбросить следующий** (`BridgeConnectionService.kt`) — отложенный таймер `endAfterAudio` (350 мс) не перепроверял `callId`.
10. **Ложная подпись «Слушаю тебя» при воспроизведении** (`BridgeConnectionService.kt`, `CallScreen.kt`) — переключение mute во время речи показывало прослушивание при выключенном микрофоне.
11. **AgyPhone игнорирует `scout_error`** (`server.py`, `BridgeConnectionService.kt`) — не было ветки обработки ошибок действий Scout.
12. **В настройках показывался старый код сборки (`25`)** (`SettingsScreen.kt`, `AppUpdater.kt`, `build.gradle.kts`) — fallback обновлён до актуальной версии и кода (`27`).
13. **При отсутствии APK показывалось «Установлена последняя версия»** (`server.py`, `AppUpdater.kt`, `Strings.kt`) — `available=false, versionCode=0` ошибочно считалось `UP_TO_DATE`.
14. **Кнопка установки ломалась после очистки кеша** (`AppUpdater.kt`, `MainActivity.kt`) — при удалённом файле статус зависал в `READY_TO_INSTALL` без повторной загрузки.
15. **Проверка обновлений для нового хоста терялась** (`AppUpdater.kt`) — переключение A→B во время проверки помечало B проверенным и показывало ответ A.
16. **Повтор загрузки испорченного таймлапса брал тот же кеш** (`ChatScreen.kt`) — битый MP4 не удалялся при нажатии «Повторить».
17. **Ошибка чтения аудио оставляла диктовку включённой** (`AudioRecorderHelper.kt`, `MainActivity.kt`) — ранний отрицательный `AudioRecord.read` не вызывал ни `onError`, ни `onAudioReady`.
18. **Второй телефон продолжает звонить после ответа первого** (`call_manager.py`, `BridgeConnectionService.kt`, `CallAudioManager.kt`) — `call_connected` не гасил рингтон и оверлей на другом устройстве.
19. **После пустого распознавания снятие mute не возобновляло запись** (`server.py`, `BridgeConnectionService.kt`) — `call_resume_listen` игнорировался в mute и фаза застревала в `AI_THINKING`.
20. **Быстрый ответ из уведомления пропадал без сети** (`NotificationActionReceiver.kt`, `BridgeConnectionService.kt`) — уведомление закрывалось сразу, а сообщение терялось без WS.
21. **Выбор фото обрывался до декодирования** (`MainActivity.kt`) — `inJustDecodeBounds=true` возвращает `null`, и `?:` обрывал обработку каждого снимка.
22. **Вечная загрузка удалённого фото в галерее чата** (`ChatScreen.kt`) — при ошибке загрузки `bmp == null` навсегда оставлял спиннер.
23. **Два телефона одной модели вытесняли друг друга** (`BridgeConnectionService.kt`, `server.py`) — без `device_id` сервер считал их дубликатами.
24. **Повторный клик по текущей теме закрывал настройки и сбрасывал правки** (`SettingsScreen.kt`, `MainActivity.kt`) — передавалась старая копия настроек и срабатывало переподключение.
25. **Битый URL обновлений для `ws://` / `wss://`** (`Models.kt`, `BridgeConnectionService.kt`, `AppUpdater.kt`) — получался адрес `http://ws://pc:8765/...`.
26. **Диагностика объявляла HTTP-резерв рабочим до привязки** (`MainActivity.kt`, `BridgeConnectionService.kt`) — статус показывал активность без адреса ПК.

#### AgyHub и AgyConsole (27–54)
27. **Вместо заголовка поручений выводился ключ `scout_tasks`** (`index.html`) — добавлены переводы RU/EN.
28. **Обратный отсчёт таймера застывал** (`app.js`) — добавлена периодическая перерисовка остатка.
29. **Смена языка возвращала удалённые таймеры** (`app.js`) — `timers_updated` теперь обновляет `statusData.timers`.
30. **Сохранённый репозиторий обновлений подменялся старым** (`app.js`) — обновляется `statusData.config.updateRepo`.
31. **После перезагрузки Hub терялось управление активным звонком** (`app.js`) — панель звонка восстанавливается из `statusData.activeCall`.
32. **Кнопка перебивания не останавливала `speechSynthesis`** (`app.js`) — добавлен `speechSynthesis.cancel()`.
33. **Потоковый ответ пропадал после переподключения** (`app.js`) — `streamBubble` сбрасывается при очистке DOM в `welcome`.
34. **Ошибка остановки выдавалась за успех** (`app.js`) — добавлена проверка HTTP-статуса для panic-stop и отмены AgyDive.
35. **Пустое сообщение на телефон считалось доставленным** (`app.js`) — корректная обработка HTTP 400.
36. **Неудачный тестовый push Scout засчитывался успешным** (`app.js`) — считаются только записи со `status=ok`.
37. **Завершённый звонок не попадал в открытую историю** (`app.js`) — обновление списка при `call_ended` и входе во вкладку.
38. **Текст своего промпта терялся при переключении секции** (`app.js`, `index.html`) — добавлен обработчик ввода для `promptCustomText`.
39. **Сброс одной секции стирал черновик другой** (`app.js`) — сохраняются несохранённые правки остальных секций.
40. **Форма таймера игнорировала `min=5`** (`index.html`, `app.js`) — добавлена валидация вместо подстановки 60 или отправки 2.
41. **Черновик нового коннектора пропадал при переключении существующего** (`app.js`) — значения формы сохраняются при обновлении списка.
42. **Сбой сохранения словаря очищал поля ввода** (`app.js`) — поля очищаются только при успехе `vocabOp`.
43. **Предпрослушивание голоса перезаписывало новый текст** (`app.js`) — не затирается изменённый во время запроса текст.
44. **Индикатор загрузки моделей застывал после обновления окна** (`app.js`) — возобновляется опрос для активных загрузок.
45. **Счётчик секций промпта учитывал заблокированные** (`app.js`) — исключены секции с `blockedReason`.
46. **Быстрые переключатели стирали другие несохранённые поля** (`app.js`) — `settings_updated` не перезаписывает изменённые поля формы.
47. **GIF-таймлапс в чате создавался как `<video>`** (`app.js`) — `image/gif` выводится через `<img>`.
48. **Enter в IME отправлял незавершённое сообщение** (`index.html`) — добавлена проверка `!event.isComposing` для `chatInput`.
49. **AgyConsole застревал на пустой странице после уменьшения Swarm** (`agy-console/sidecars/pulse/app.js`) — сбрасывается/ограничивается `state.offset`.
50. **Цифровая клавиша в AgyConsole увеличивала не ту плитку** (`agy-console/sidecars/pulse/app.js`) — привязка к текущему порядку DOM.
51. **AgyConsole мешал реальные сообщения Swarm в DEMO** (`agy-console/sidecars/pulse/app.js`) — очистка `recentBoard` при входе в DEMO.
52. **Поздний ответ QR подменял новый адрес** (`app.js`) — добавлен счётчик актуальности запроса `refreshQr()`.
53. **В режиме ACTIVE AgyConsole прятал все плитки при простое увеличенной** (`agy-console/sidecars/pulse/app.js`) — сброс зума/возврат активных плиток.
54. **Ошибка загрузки QR выключала WebSocket чата** (`app.js`) — `refreshQr()` обёрнут так, чтобы `connectWs()` вызывался всегда.

#### AgyDive (55–83)
55. **Фраза `TYPE "No, just tea"` отбрасывалась фильтром** (`dsl.py`) — разбор кавычек перенесён до фильтра реплик.
56. **Алиас `TYPE_TEXT` резал текст по `|`** (`dsl.py`) — исключение из split распространено на алиасы.
57. **Пропадала пунктуация в подписях `POINT`** (`dsl.py`) — очистка разделителей координат ограничена координатами.
58. **Единицы времени терялись после пробела (`WAIT 1 s`, `WATCH 700 ms`)** (`dsl.py`) — сохраняется единица перед разбиением.
59. **Выделение в UIA обрезалось до 40 символов** (`uia_context.py`) — не подменяется длина выделения длиной превью `GetText(40)`.
60. **Курсор в длинном документе получал ложную позицию** (`uia_context.py`) — маркер `⎸` не рисуется вне видимого окна.
61. **Выделение смещалось после эмодзи** (`uia_context.py`) — корректный перевод UTF-16 границ в индексы Python.
62. **Выделение смещалось после `\r\n`** (`uia_context.py`) — пересчёт границ после нормализации переносов.
63. **Пауза/продолжение музыки работали вслепую через `play_pause`** (`fast_path.py`) — учтено состояние/семантика команды.
64. **Повтор «сверни все окна» разворачивал окна** (`fast_path.py`) — убран слепой переключатель `Win+D`.
65. **Текст `DONE` терялся в возврате `run_task`** (`orchestrator.py`, `facade.py`) — передаётся в `summary`.
66. **Три пустых ответа считались успехом** (`orchestrator.py`) — возвращается ошибка вместо `completed`.
67. **После трёх ошибок `FOCUS` задача отмечалась выполненной** (`orchestrator.py`) — сохраняется отказ фокусировки.
68. **После `DONE` исполнялись следующие команды из того же ответа** (`orchestrator.py`) — выполнение останавливается сразу на `DONE`.
69. **Достижение `max_steps` выдавалось за завершение** (`orchestrator.py`) — корректная причина остановки.
70. **Ошибка сервера затиралась статусом «Готово»** (`orchestrator.py`, `facade.py`) — ошибка сохраняется без перезаписи.
71. **Журнал `WATCH` терял дробную часть (`0.5s` → `0s`)** (`orchestrator.py`) — сохраняются доли секунды.
72. **Таймлапс терял обработчик исходной задачи** (`facade.py`) — `agydive.timelapse` уходит до очистки `_active_on_event`.
73. **Быстрая команда возвращала прошлый скриншот** (`facade.py`, `orchestrator.py`) — сброс `_last_jpeg` на старте.
74. **Буфер таймлапса вырезал середину записи** (`timelapse.py`) — равномерная выборка с сохранением первого и последнего шагов.
75. **`fps=0` вызывал `ZeroDivisionError` в GIF** (`timelapse.py`) — единое ограничение `fps` для всех этапов.
76. **Неверный `steps` в таймлапсе при битом кадре** (`timelapse.py`) — подсчёт по реально декодированным кадрам.
77. **`DiveConfig(overlay_enabled=False)` включался обратно** (`facade.py`) — учитывается явный флаг конфига.
78. **Штатный запуск не применял тайминги `40/55 ms`** (`facade.py`) — `DiveConfig.to_app_config()` синхронизирован с `AppConfig()`.
79. **Статус тихой задачи показывал `silent=False`** (`facade.py`) — берётся текущее состояние запуска.
80. **`move(..., duration_ms=0)` срабатывал после отмены** (`input_ctl.py`) — проверка `abort_event` до ветки мгновенного перемещения.
81. **Прокрутка без координат игнорировала отмену** (`input_ctl.py`) — проверка `abort_event` добавлена и для этой ветки.
82. **Парсер горячих клавиш падал на `ß` / кириллице** (`orchestrator.py`) — безопасный разбор многосимвольных и не-ASCII букв.
83. **`hotkey_stop` из `AppConfig` не использовался** (`config.py`, `orchestrator.py`) — подключена регистрация сочетания остановки.

#### Nevada · маршрутизация и таймеры (84–92)
84. **Терялся час в смешанной записи («один час 5 минут»)** (`extras.py`).
85. **Вторая словесная единица уходила в подпись** (`extras.py`).
86. **Составное числительное теряло десятки («двадцать пять» → 5)** (`extras.py`).
87. **У напоминания отрезалось начало слова («пройтись» → «йтись»)** (`extras.py`).
88. **Упоминание «телефон» заказывало звонок (`call_on_done=True`)** (`extras.py`).
89. **Срок внутри текста напоминания прибавлялся к отсрочке** (`extras.py`).
90. **Терялась задача перед «через 5 минут»** (`extras.py`).
91. **Отрицание «Не ставь таймер...» запускало таймер** (`extras.py`).
92. **Искажался текст диктуемого сообщения** (`router.py`).

#### AgyScout · календари, новости и почта (93–101)
93. **Отменённая встреча `STATUS:CANCELLED` оставалась предстоящей** (`scout_connectors.py`).
94. **Служебное экранирование `\,` оставалось в названии события** (`scout_connectors.py`).
95. **Маркер `BEGIN:VEVENT` был чувствителен к регистру** (`scout_connectors.py`).
96. **Atom терял запись с `<title type="xhtml">`** (`scout_connectors.py`).
97. **Разные RSS-новости получали один ID (не учитывался `guid`)** (`scout_connectors.py`).
98. **Ошибка IMAP `SEARCH` записывалась как `ok`** (`scout_connectors.py`).
99. **Письмо без `Message-ID` повторялось после удаления раннего** (`scout_connectors.py`).
100. **Шестое уведомление помечалось просмотренным без выдачи** (`scout_connectors.py`).
101. **Дубликат в одном ответе увеличивал `newCount`** (`scout_connectors.py`).

#### Обработчики инструментов MCP (102–112)
102. **Разные байты `FE` и `FF` давали `identical=True`** (`extra_tools.py`).
103. **Терялось отличие завершающего `\n` в diff** (`extra_tools.py`).
104. **Неполный обход папок (>1500 файлов) объявлялся `identical=True`** (`extra_tools.py`).
105. **Ошибки чтения `OSError` двух файлов засчитывались как совпадение** (`extra_tools.py`).
106. **Сбой `winget` выдавался за `ok=True, count=0`** (`extra_tools.py`).
107. **Смещались столбцы таблицы `winget` при одном пробеле** (`extra_tools.py`).
108. **`log_watch` терял совпадение на стыке записей** (`power_tools.py`).
109. **`log_watch` не замечал замену файла того же размера** (`power_tools.py`).
110. **История буфера возвращала `restored=True` при отказе записи** (`power_tools.py`).
111. **Счётчик `restoredWindows` рос при ошибке `MoveWindow`** (`power_tools.py`).
112. **Два `qr_tool` в одну секунду перезаписывали один файл** (`extra_tools.py`).

---

## [2.4.0beta4] - 2026-12-28

### English

- **AgyDive** captures the screen and reads Windows UI Automation in parallel. It tracks the caret and selected text, so keyboard edits count as progress even when the screen barely changes.
- **Keyboard actions** can repeat up to 60 times. For example, `KEY shift+right*4` selects four characters. The same confirmation rules apply to repeated shortcuts. Auto mode groups up to 20 actions and skips intermediate narration.
- **AgyConsole** now displays the full text of each thinking event, preserving paragraphs and line breaks. Long lines wrap instead of being cut off at 150 characters.
- **Gemini Web** adds Gemini chat to Antigravity through the optional Composer and Tailscale Bridge integration. The default appearance stays intact. The button now fits the Russian toolbar when the input is empty, and history labels and common bridge messages are available in English.
- **AgyPhone** is signed with the same certificate as beta3. This build updates the version to `2.4.0beta4` (`versionCode = 26`) with no changes to phone features.

**Gemini Web is off by default.** The AgyHub switch saves your preference. Installing or stopping the separate bridge is a manual step. If you use Gemini Web, prompts, synced conversation context and selected attachments can be sent to Google Gemini. [Setup guide](https://github.com/Jaraxit/project-agy/blob/v2.4.0/agy/integrations/gemini-web/README.md)

### Русский

- **AgyDive** параллельно делает снимок экрана и читает данные Windows UI Automation. По положению курсора и выделению текста агент видит результат правок, даже когда изображение почти не меняется.
- **Команды клавиатуры** можно повторять до 60 раз. Например, `KEY shift+right*4` выделяет четыре символа. Для повторов действуют те же правила подтверждения. В авторежиме агент объединяет до 20 действий и пропускает промежуточные реплики.
- **AgyConsole** теперь показывает текст каждого блока размышлений целиком, сохраняя абзацы и разрывы строк. Длинные строки переносятся без обрезки на 150-м символе.
- **Gemini Web** добавляет чат Gemini в Antigravity через опциональную интеграцию Composer и Tailscale Bridge. Стандартное оформление сохраняется. Исправлено положение кнопки на русской панели при пустом поле ввода. Подписи истории и основные сообщения моста переведены на английский.
- **AgyPhone** подписан тем же сертификатом, что и beta3. Версия обновлена до `2.4.0beta4` (`versionCode = 26`). Функции приложения на телефоне не изменились.

**Gemini Web по умолчанию выключен.** Переключатель AgyHub сохраняет выбор. Мост устанавливается и останавливается отдельно. При работе с Gemini Web запросы, синхронизированный контекст разговора и выбранные вложения могут передаваться в Google Gemini. [Установка](https://github.com/Jaraxit/project-agy/blob/v2.4.0/agy/integrations/gemini-web/README.md)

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
