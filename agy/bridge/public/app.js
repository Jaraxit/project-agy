(() => {
  const params = new URLSearchParams(location.search);
  const urlToken = params.get("token") || "";
  const isWebPhoneMode = params.get("mode") === "phone";

  const I18N = {
    ru: {
      ready_sub: "Готов к командам",
      phone_offline: "Телефон оффлайн",
      phone_online: "Телефон онлайн: ",
      phone_paused: "На паузе",
      phone_paused_warn: "Модуль AgyPhone выключен — входящие звонки поставлены на паузу. Включите его во вкладке «Модули».",
      btn_call: "Звонок",
      btn_stop: "Стоп",
      call_active: "Звонок",
      call_incoming: "Входящий звонок",
      call_listen_hint: "Говори или нажми «Сказать»",
      btn_accept: "Принять",
      btn_speak: "🎙 Сказать",
      btn_interrupt: "Перебить",
      btn_hangup: "Завершить",
      tab_overview: "Обзор",
      tab_settings: "Настройки",
      tab_phone: "Телефон",
      tab_system: "Система",
      tab_modules: "Модули",
      agy_models: "Модели агентов",
      scout_task: "Долгая задача", scout_tasks: "Активные поручения",
      scout_delegate_opt: "Запрос → Antigravity",
      scout_topic_opt: "Подписка на тему",
      sr_tgl_push: "Push",
      scout_help_inline: "Все разрешения (темы новостей и задачи для Antigravity) подтверждаются прямо кнопками в сообщениях чата.",
      scout_del_title: "Запросы в Antigravity",
      scout_del_hint: "Запускается только после явного нажатия «Разрешить».",
      scout_log_title: "Лог действий AgyScout",
      scout_f_all: "Все",
      scout_f_read: "Чтение",
      scout_f_screen: "Экран",
      sr_idle: "Новые долгие задачи · разрешить Antigravity и AgyDive без запроса Scout после 5 мин простоя. Ввод прерывает запуск.",
      sr_tgl_screens: "Скриншоты",
      scout_f_pc: "ПК",
      scout_f_storage: "Диск",
      scout_f_reg: "Реестр",
      scout_f_news: "Новости",
      scout_f_conn: "Коннекторы",
      scout_f_scan: "GitHub",
      sc_conn_title: "Внешние коннекторы AgyScout",
      sc_cfg_title: "Настройки AgyScout",
      sc_cfg_hint: "Источники фонового чтения (строго read-only), уведомления и опциональные скриншоты с локальным OCR.",
      sc_conn_hint: "RSS/Atom, календарь .ics (48 ч), почта IMAP (только заголовки), push в Telegram / Discord.",
      sc_conn_poll: "Проверить",
      sc_conn_test: "Тест push",
      sc_conn_type: "Тип",
      sc_conn_name: "Название",
      sc_conn_add: "Добавить коннектор",
      scout_f_model: "Модель",
      scout_f_task: "Задачи",
      scout_f_delegate: "Делегирование",
      scout_f_error: "Ошибки",
      sr_disk: "Диск",
      sr_ram: "RAM / CPU",
      sr_cache: "Кэш / мусор",
      sr_reg: "Реестр / автозапуск",
      sr_topics: "Темы",
      sr_tgl_pc: "Анализ ПК",
      sr_tgl_news: "Новости по темам",
      sr_scan_now: "Сканировать ПК",
      scout_topics_title: "Подписки на темы",
      scout_topics_hint: "Scout сначала спрашивает разрешение и читает новости только по одобренным темам.",
      scout_topic_ph: "Добавить тему...",
      btn_add_short: "+",
      scout_act_lbl: "Активность сообщений",
      scout_act_low: "Тихий",
      scout_act_med: "Обычный",
      scout_act_high: "Активный",
      scout_mon_lbl: "Мощность мониторинга",
      scout_mon_low: "Эконом",
      scout_mon_med: "Стандарт",
      scout_mon_high: "Максимум",
      scout_ph: "Спроси или дай поручение…",
      scout_tasks: "Поручения",
      scout_desc: "Фоновый анализ AGY и GitHub",
      scout_privacy: "Отправляет выбранной модели выдержки текстовых команд AGY и заголовки GitHub, включая приватные.",
      scout_help: "Выбери «Долгая задача», чтобы следить за изменениями или продолжать анализ после перезапуска AGY. Пример — сообщи, когда закроют issue #12. Для паузы выключи модуль.",
      kpi_modules: "Модули",
      kpi_mcp: "MCP-инструменты",
      kpi_queue_timers: "Очередь · Таймеры",
      sec_subsystems: "Части Project AGY",
      mod_sync_hint: "Синхронизируется с AgyPhone мгновенно",
      sec_mcp_tools: "MCP-инструменты",
      mcp_search_ph: "Поиск инструмента...",
      btn_all_on: "Все вкл",
      btn_all_off: "Все выкл",
      mod_on: "ВКЛ",
      mod_off: "ВЫКЛ",
      mod_agydive_desc: "Визуальное управление экраном и тестер",
      mod_agyphone_desc: "Звонки, чат и пульт с Android-телефона",
      mod_agyqt_desc: "Голосовой wake word и тихие команды на ПК",
      mod_agyconsole_desc: "Боковая консоль диффов, мыслей и Swarm",
      mc_agy: "Код и задачи",
      mc_qt: "Тихие задачи на ПК",
      mc_dive: "Управление экраном",
      chat_title: "Чат",
      btn_new: "Новый",
      btn_clear_title: "Очистить историю чата и звонков",
      clear_confirm: "Удалить историю чатов и звонков на обоих устройствах и отменить все задания AgyScout?",
      history_cleared: "История очищена",
      chat_ph: "Напиши задачу...",
      btn_send: "Отправить",
      activity_title: "Активность",
      sec_modes: "Режимы",
      lbl_ui_lang: "Язык интерфейса",
      lbl_assistant_name: "Имя ассистента (wake word)",
      tgl_wake: "Wake Word",
      tgl_wake_sub: "Слушать имя с микрофона",
      tgl_silent: "AgyQuickTask на ПК",
      tgl_silent_sub: "Без голоса и звуков на колонках",
      tgl_gaming: "Игровой режим",
      tgl_gaming_sub: "TinyASR / GigaAM на CPU (0 VRAM)",
      tgl_auto_gaming: "Авто-игровой режим (>60%)",
      tgl_auto_gaming_sub: "Включается при нагрузке ПК другими программами",
      tgl_commentator: "Комментатор (15с)",
      tgl_commentator_sub: "Короткий комментарий экрана",
      tgl_allow_pc: "Команды на ПК",
      tgl_allow_pc_sub: "Выполнять действия в Windows",
      lbl_theme: "Тема",
      lbl_denoiser: "Шумоподавление",
      opt_on: "Вкл",
      opt_off: "Выкл",
      tgl_low_fx: "Облегчённая графика",
      tgl_low_fx_sub: "Без blur и анимаций",
      lbl_agy_mode: "Режим agy",
      lbl_dive_mode: "Режим AgyDive",
      lbl_voice_model: "Модель голоса",
      lbl_chat_model: "Модель чата",
      lbl_public_url: "Внешний URL",
      sec_voice: "Голос (STT / TTS)",
      lbl_voice: "Голос",
      lbl_rate: "Скорость",
      lbl_tts_test: "Проверка голоса",
      btn_test_voice: "Прослушать",
      btn_save: "Сохранить",
      sec_vocab: "Словарь STT",
      vocab_word_ph: "Слово (hotword)",
      vocab_wake_ph: "Алиас имени",
      vocab_wrong_ph: "Неверно",
      vocab_right_ph: "Верно",
      lbl_host: "Адрес ПК",
      qr_apk: "APK",
      qr_pair: "Привязка",
      btn_download_apk: "Скачать APK",
      btn_copy: "Копировать",
      sec_phone_test: "Звонок / сообщение",
      msg_ph: "Текст...",
      btn_ring: "Позвонить",
      btn_msg: "Написать",
      sec_call_hist: "История звонков",
      dive_ph: "Что сделать на экране...",
      lbl_silent: "Тихо",
      btn_run: "Запустить",
      btn_cancel: "Отмена",
      sec_steps: "Шаги",
      sec_screen: "Экран",
      sec_timelapse: "Таймлапс",
      empty_timelapse: "Нет записей",
      sec_timers: "Таймеры",
      timer_ph: "Напоминание",
      lbl_timer_call: "Позвонить",
      btn_add: "Создать",
      sec_health: "Состояние",
      sec_logs: "Логи",
      btn_refresh: "Обновить",
      saved_ok: "Сохранено",
      synthesizing: "Синтезирую...",
      no_timers: "Таймеров нет",
      left_s: "Осталось",
      will_call: "позвонит",
      voice_msg: "🎙 Голосовое сообщение",
      copied: "Скопировано",
      stopped: "Остановлено",
      apk_missing: "APK не собран",
      token_lbl: "Токен",
      default_test_phrase: "Привет! AgyHub на связи.",
      logs_empty: "Лог пуст",
      vocab_counts: (w, c, a) => `Слов: ${w} · Замен: ${c} · Алиасов: ${a}`,
      queue_lbl: (q) => `Очередь: ${q}`,
      queued_offline: "В очереди (оффлайн)",
      delivered: "Доставлено",
      comm_on: "Включён (15с)",
      comm_off: "Выключен",
      tl_ready: "Таймлапс готов",
      err_prefix: "Ошибка",
      mic_prompt: "Введи реплику:",
      voice_sent: "Реплика отправлена",
      sec_models: "Модели речи",
      sec_models_stt: "Распознавание голоса (STT)",
      sec_models_tts: "Синтез голоса (TTS)",
      btn_dl_core: "База AGY (Whisper + Silero v5)",
      btn_dl_storm: "База AGYstorm",
      btn_dl_stt: "Скачать STT",
      btn_dl_tts: "Скачать TTS",
      btn_dl_en: "+ Англ. голоса",
      mdl_ok: "Установлена",
      mdl_dl: "Скачать",
      mdl_retry: "Повторить",
      mdl_resume: "докачка",
      requires_mod: "Требует",
      mod_disabled_note: "выкл.",
      voice_mdl_missing: "Для выбранного голоса не установлена модель:",
      stt_mdl_missing: "Модель STT ещё не скачана (активен запасной TinyASR / GigaAM):",
      agy_cli_missing: "Не найден agy.exe (Antigravity CLI). Установите в PowerShell:",
      tunnel_title: "Внешний доступ (Cloudflare)",
      tunnel_off: "Выключен (только дома / VPN)",
      tunnel_starting: "Запускаю туннель...",
      tunnel_downloading: "Скачиваю cloudflared...",
      btn_tunnel_on: "Включить",
      btn_tunnel_off: "Выкл",
      ws_ok: "WS: онлайн",
      ws_off: "WS: переподключение...",
      empty_mcp: "Ничего не найдено",
      sec_prompt_mod: "Системный промпт для Antigravity",
      prompt_mod_hint: "Включай отдельные части промпта, правь их текст и синхронизируй с GEMINI.md",
      prompt_master: "Активен",
      prompt_custom_lbl: "Дополнительный текст (свой промпт)",
      prompt_custom_ph: "Любые свои правила для Antigravity...",
      btn_save_gemini: "Сохранить и в GEMINI.md",
      btn_preview_prompt: "Предпросмотр",
      btn_edit_text: "Текст",
      btn_reset_sec: "Сбросить",
      badge_custom: "изменён",
      prompt_saved: "Промпт сохранён",
      prompt_synced: "Синхронизировано с GEMINI.md",
      sec_updates: "Обновления (GitHub)",
      upd_hint: "Публичный репозиторий или приватный доступ Collaborator",
      upd_repo_lbl: "Репозиторий (owner/repo)",
      upd_token_lbl: "Collaborator PAT (необязательно для public / gh login)",
      btn_clear_tok: "Сбросить",
      btn_check_upd: "Проверить",
      btn_apply_upd: "Обновить сейчас",
      btn_upd_restart: "Обновить и перезапустить",
      upd_checking: "Проверяю GitHub...",
      upd_downloading: "Скачиваю и устанавливаю обновление...",
      upd_restarting: "Перезапуск сервера… страница обновится автоматически.",
      upd_restart_ready: "Обновлено! Если страница не перезагрузилась — обновите вручную.",
      upd_up_to_date: "Установлена последняя версия",
      upd_available: "Доступно обновление:",
      upd_banner: (v) => `Доступна новая версия Project AGY v${v}`,
      upd_confirm: "Обновить Project AGY из GitHub и автоматически перезапустить? Папки data/ и models/ сохранятся.",
      upd_done: "Обновление применено!",
      upd_tok_set: "Токен сохранён",
      made_by: "сделано Jaraxit",
    },
    en: {
      ready_sub: "Ready for commands",
      phone_offline: "Phone offline",
      phone_online: "Phone online: ",
      phone_paused: "Paused",
      phone_paused_warn: "AgyPhone module is disabled — incoming calls are paused. Re-enable it in the Modules tab.",
      btn_call: "Call",
      btn_stop: "Stop",
      call_active: "Call",
      call_incoming: "Incoming call",
      call_listen_hint: "Speak or press Talk",
      btn_accept: "Accept",
      btn_speak: "🎙 Talk",
      btn_interrupt: "Interrupt",
      btn_hangup: "End",
      tab_overview: "Overview",
      tab_settings: "Settings",
      tab_phone: "Phone",
      tab_system: "System",
      tab_modules: "Modules",
      agy_models: "Agent models",
      scout_task: "Long task", scout_tasks: "Active tasks",
      scout_delegate_opt: "Request → Antigravity",
      scout_topic_opt: "Subscribe to topic",
      sr_tgl_push: "Push",
      scout_help_inline: "All approvals (news topics and Antigravity tasks) are confirmed inline right inside chat messages.",
      scout_del_title: "Antigravity Requests",
      scout_del_hint: "Runs only after you explicitly click Approve.",
      scout_log_title: "AgyScout Activity Log",
      scout_f_all: "All",
      scout_f_read: "Read",
      scout_f_screen: "Screen",
      sr_idle: "New long tasks · allow Antigravity and AgyDive without Scout confirmation after 5 min idle. Input interrupts the run.",
      sr_tgl_screens: "Screenshots",
      scout_f_pc: "PC",
      scout_f_storage: "Storage",
      scout_f_reg: "Registry",
      scout_f_news: "News",
      scout_f_conn: "Connectors",
      scout_f_scan: "GitHub",
      sc_conn_title: "AgyScout External Connectors",
      sc_cfg_title: "AgyScout Settings",
      sc_cfg_hint: "Read-only background scan sources, notifications, and opt-in screenshots with local OCR.",
      sc_conn_hint: "RSS/Atom, .ics calendar (48h), IMAP mail (headers only), Telegram / Discord push.",
      sc_conn_poll: "Poll now",
      sc_conn_test: "Test push",
      sc_conn_type: "Type",
      sc_conn_name: "Name",
      sc_conn_add: "Add connector",
      scout_f_model: "Model",
      scout_f_task: "Tasks",
      scout_f_delegate: "Delegation",
      scout_f_error: "Errors",
      sr_disk: "Disk",
      sr_ram: "RAM / CPU",
      sr_cache: "Cache / temp",
      sr_reg: "Registry / startup",
      sr_topics: "Topics",
      sr_tgl_pc: "PC audit",
      sr_tgl_news: "Topic news",
      sr_scan_now: "Scan PC now",
      scout_topics_title: "Topic subscriptions",
      scout_topics_hint: "Scout asks permission first and only fetches news for approved topics.",
      scout_topic_ph: "Add topic...",
      btn_add_short: "+",
      scout_act_lbl: "Message activity",
      scout_act_low: "Quiet",
      scout_act_med: "Balanced",
      scout_act_high: "Active",
      scout_mon_lbl: "Monitoring power",
      scout_mon_low: "Eco",
      scout_mon_med: "Standard",
      scout_mon_high: "Max",
      scout_ph: "Ask or assign a task…",
      scout_tasks: "Tasks",
      scout_desc: "Background AGY and GitHub analysis",
      scout_privacy: "Sends AGY text command excerpts and GitHub titles, including private ones, to the selected model.",
      scout_help: "Choose Long task to track changes or continue analysis after AGY restarts. For example, tell me when issue #12 closes. Disable the module to pause.",
      kpi_modules: "Modules",
      kpi_mcp: "MCP Tools",
      kpi_queue_timers: "Queue · Timers",
      sec_subsystems: "Project AGY Modules",
      mod_sync_hint: "Syncs to AgyPhone instantly",
      sec_mcp_tools: "MCP Tools",
      mcp_search_ph: "Search tool...",
      btn_all_on: "All ON",
      btn_all_off: "All OFF",
      mod_on: "ON",
      mod_off: "OFF",
      mod_agydive_desc: "Visual screen control & UI tester",
      mod_agyphone_desc: "Android calls, chat & remote bridge",
      mod_agyqt_desc: "Voice wake word & quiet PC tasks",
      mod_agyconsole_desc: "Sidecar diff, thoughts & Swarm console",
      mc_agy: "Code & tasks",
      mc_qt: "Quiet PC tasks",
      mc_dive: "Screen control",
      chat_title: "Chat",
      btn_new: "New",
      btn_clear_title: "Clear chat & call history",
      clear_confirm: "Delete chat and call history on both devices and cancel all AgyScout tasks?",
      history_cleared: "History cleared",
      chat_ph: "Type a task...",
      btn_send: "Send",
      activity_title: "Activity",
      sec_modes: "Modes",
      lbl_ui_lang: "Interface language",
      lbl_assistant_name: "Assistant name (wake word)",
      tgl_wake: "Wake Word",
      tgl_wake_sub: "Listen for name on mic",
      tgl_silent: "AgyQuickTask on PC",
      tgl_silent_sub: "No voice or chimes on speakers",
      tgl_gaming: "Gaming mode",
      tgl_gaming_sub: "TinyASR / GigaAM on CPU (0 VRAM)",
      tgl_auto_gaming: "Auto gaming mode (>60%)",
      tgl_auto_gaming_sub: "Enables when non-AGY apps load the PC",
      tgl_commentator: "Commentator (15s)",
      tgl_commentator_sub: "Brief screen commentary",
      tgl_allow_pc: "PC commands",
      tgl_allow_pc_sub: "Run actions on Windows",
      lbl_theme: "Theme",
      lbl_denoiser: "Noise suppression",
      opt_on: "On",
      opt_off: "Off",
      tgl_low_fx: "Reduced graphics",
      tgl_low_fx_sub: "No blur or animations",
      lbl_agy_mode: "agy mode",
      lbl_dive_mode: "AgyDive mode",
      lbl_voice_model: "Voice model",
      lbl_chat_model: "Chat model",
      lbl_public_url: "Public URL",
      sec_voice: "Voice (STT / TTS)",
      lbl_voice: "Voice",
      lbl_rate: "Rate",
      lbl_tts_test: "Voice test",
      btn_test_voice: "Preview",
      btn_save: "Save",
      sec_vocab: "STT dictionary",
      vocab_word_ph: "Word (hotword)",
      vocab_wake_ph: "Name alias",
      vocab_wrong_ph: "Heard",
      vocab_right_ph: "Correct",
      lbl_host: "PC address",
      qr_apk: "APK",
      qr_pair: "Pair",
      btn_download_apk: "Download APK",
      btn_copy: "Copy",
      sec_phone_test: "Call / message",
      msg_ph: "Text...",
      btn_ring: "Call",
      btn_msg: "Send",
      sec_call_hist: "Call history",
      dive_ph: "What to do on screen...",
      lbl_silent: "Quiet",
      btn_run: "Run",
      btn_cancel: "Cancel",
      sec_steps: "Steps",
      sec_screen: "Screen",
      sec_timelapse: "Timelapse",
      empty_timelapse: "No recordings",
      sec_timers: "Timers",
      timer_ph: "Reminder",
      lbl_timer_call: "Call",
      btn_add: "Create",
      sec_health: "Health",
      sec_logs: "Logs",
      btn_refresh: "Refresh",
      saved_ok: "Saved",
      synthesizing: "Synthesizing...",
      no_timers: "No timers",
      left_s: "Left",
      will_call: "call",
      voice_msg: "🎙 Voice message",
      copied: "Copied",
      stopped: "Stopped",
      apk_missing: "APK not built",
      token_lbl: "Token",
      default_test_phrase: "Hello! AgyHub is online.",
      logs_empty: "Log is empty",
      vocab_counts: (w, c, a) => `Words: ${w} · Fixes: ${c} · Aliases: ${a}`,
      queue_lbl: (q) => `Queue: ${q}`,
      queued_offline: "Queued (offline)",
      delivered: "Delivered",
      comm_on: "On (15s)",
      comm_off: "Off",
      tl_ready: "Timelapse ready",
      err_prefix: "Error",
      mic_prompt: "Enter message:",
      voice_sent: "Speech sent",
      sec_models: "Speech models",
      sec_models_stt: "Speech recognition (STT)",
      sec_models_tts: "Speech synthesis (TTS)",
      btn_dl_core: "AGY Core (Whisper + Silero v5)",
      btn_dl_storm: "AGYstorm Core",
      btn_dl_stt: "Download STT",
      btn_dl_tts: "Download TTS",
      btn_dl_en: "+ EN voices",
      mdl_ok: "Installed",
      mdl_dl: "Download",
      mdl_retry: "Retry",
      mdl_resume: "resume",
      requires_mod: "Requires",
      mod_disabled_note: "off",
      voice_mdl_missing: "Selected voice requires missing model:",
      stt_mdl_missing: "Selected STT model isn't downloaded yet (TinyASR / GigaAM fallback active):",
      agy_cli_missing: "agy.exe (Antigravity CLI) not found. Install in PowerShell:",
      tunnel_title: "Remote access (Cloudflare)",
      tunnel_off: "Off (LAN / VPN only)",
      tunnel_starting: "Starting tunnel...",
      tunnel_downloading: "Downloading cloudflared...",
      btn_tunnel_on: "Enable",
      btn_tunnel_off: "Off",
      ws_ok: "WS: online",
      ws_off: "WS: reconnecting...",
      empty_mcp: "No matching tools",
      sec_prompt_mod: "Antigravity System Prompt",
      prompt_mod_hint: "Toggle prompt sections, edit their text, and sync to GEMINI.md",
      prompt_master: "Enabled",
      prompt_custom_lbl: "Additional custom text",
      prompt_custom_ph: "Any extra rules for Antigravity...",
      btn_save_gemini: "Save & Apply to GEMINI.md",
      btn_preview_prompt: "Preview",
      btn_edit_text: "Text",
      btn_reset_sec: "Reset",
      badge_custom: "edited",
      prompt_saved: "Prompt saved",
      prompt_synced: "Synced to GEMINI.md",
      sec_updates: "Updates (GitHub)",
      upd_hint: "Public repo or private Collaborator access",
      upd_repo_lbl: "Repository (owner/repo)",
      upd_token_lbl: "Collaborator PAT (optional for public / gh login)",
      btn_clear_tok: "Clear",
      btn_check_upd: "Check",
      btn_apply_upd: "Update now",
      btn_upd_restart: "Update & Restart",
      upd_checking: "Checking GitHub...",
      upd_downloading: "Downloading and installing update...",
      upd_restarting: "Restarting server… page will reload automatically.",
      upd_restart_ready: "Updated! Reload the page if it did not refresh automatically.",
      upd_up_to_date: "Up to date",
      upd_available: "Update available:",
      upd_banner: (v) => `Project AGY v${v} is available`,
      upd_confirm: "Update Project AGY from GitHub and restart automatically? data/ and models/ will be preserved.",
      upd_done: "Update applied!",
      upd_tok_set: "Token saved",
      made_by: "made by Jaraxit",
    },
  };

  let uiLang = localStorage.getItem("agy_ui_lang") === "en" ? "en" : "ru";
  let ws = null;
  let statusData = null;
  let currentCallId = null;
  let streamBubble = null;
  let audioEl = new Audio();
  let recognition = null;
  let lastBaseUrl = "";
  let lastQueueCount = 0;
  let lastTimersCount = 0;
  let _modState = {
    modules: { agyDive: true, agyPhone: true, agyConsole: true, agyQuickTask: true, agyScout: false },
    mcpTools: [],
    disabledMcpTools: [],
  };

  const ACTOR_META = {
    antigravity: { label: "ANTIGRAVITY", bodyAttr: "antigravity", mode: "antigravity" },
    nevada: { label: "NEVADA", bodyAttr: "nevada", mode: "nevada_silent" },
    nevada_silent: { label: "AGYQUICKTASK", bodyAttr: "nevada_silent", mode: "nevada_silent" },
    agydive: { label: "AGYDIVE", bodyAttr: "agydive", mode: "agydive" },
  };

  const MOD_ICONS = {
    agyScout: `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 12L21 3"/></svg>`,
    agyDive: `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><circle cx="12" cy="10" r="2.5"/><path d="M8 21h8"/><path d="M12 17v4"/></svg>`,
    agyPhone: `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="2" width="14" height="20" rx="2.5"/><path d="M12 18h.01"/></svg>`,
    agyQuickTask: `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/></svg>`,
    agyConsole: `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>`,
  };

  function t(key, ...args) {
    const dict = I18N[uiLang] || I18N.ru;
    const val = dict[key] ?? I18N.ru[key] ?? key;
    return typeof val === "function" ? val(...args) : val;
  }

  function showToast(msg, kind = "") {
    const stack = document.getElementById("toastStack");
    if (!stack || !msg) return;
    const el = document.createElement("div");
    el.className = "toast" + (kind ? ` ${kind}` : "");
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity 0.25s"; setTimeout(() => el.remove(), 260); }, 2600);
  }

  let scoutInfo = {};
  let scoutLogs = [];
  let scoutLogFilter = "all";

  function renderScoutLog() {
    const list = document.getElementById("scoutLogList");
    const cnt = document.getElementById("scoutLogCount");
    if (!list) return;
    const en = uiLang === "en";
    const rows = scoutLogs.filter((entry) => {
      if (scoutLogFilter === "all") return true;
      if (scoutLogFilter === "error") return entry.kind === "error" || entry.status === "error";
      return entry.kind === scoutLogFilter;
    });
    if (cnt) cnt.textContent = String(scoutLogs.length);
    list.replaceChildren();
    for (const entry of rows.slice().reverse()) {
      const row = document.createElement("div");
      row.className = `scout-log-row st-${entry.status || "ok"}`;
      const tm = document.createElement("span");
      tm.className = "scout-log-time";
      tm.textContent = entry.ts ? new Date(entry.ts).toLocaleTimeString(en ? "en-US" : "ru-RU", { hour12: false }) : "—";
      const kind = document.createElement("span");
      kind.className = `scout-log-kind k-${entry.kind || "info"}`;
      kind.textContent = entry.kind || "info";
      const body = document.createElement("div");
      const head = document.createElement("div");
      head.textContent = entry.summary || "";
      body.append(head);
      const meta = [entry.model, entry.target, entry.status && entry.status !== "ok" ? entry.status : ""].filter(Boolean).join(" · ");
      if (meta || entry.detail) {
        const det = document.createElement("div");
        det.className = "scout-log-detail";
        det.textContent = [meta, entry.detail].filter(Boolean).join("\n");
        body.append(det);
      }
      row.append(tm, kind, body);
      list.append(row);
    }
    if (!list.childElementCount) {
      const empty = document.createElement("div");
      empty.className = "muted small";
      empty.textContent = en ? "No actions recorded yet" : "Записей пока нет";
      list.append(empty);
    }
  }

  function updateScoutPendingBadge(info) {
    const badge = document.getElementById("scoutPendingBadge");
    if (!badge) return;
    const pendingD = Array.isArray(info?.delegations) ? info.delegations.filter((d) => d.status === "pending").length : 0;
    const pendingT = Array.isArray(info?.topics) ? info.topics.filter((t) => t.status === "proposed").length : 0;
    const totalPending = pendingD + pendingT;
    badge.hidden = totalPending === 0;
    badge.textContent = totalPending ? `!${totalPending}` : "";
  }

  window.setScoutLogFilter = function (filter) {
    scoutLogFilter = filter || "all";
    document.querySelectorAll("#scoutLogFilters .chip").forEach((b) => {
      b.classList.toggle("active", b.dataset.filter === scoutLogFilter);
    });
    renderScoutLog();
  };

  window.refreshScoutLog = async function () {
    try {
      const headers = {};
      const tok = urlToken || statusData?.pairingToken || "";
      if (tok) headers.Authorization = "Bearer " + tok;
      const res = await fetch("/api/scout/log?limit=200", { headers });
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.logs)) scoutLogs = data.logs;
      renderScoutLog();
      if (Array.isArray(data.delegations)) {
        scoutInfo = { ...scoutInfo, delegations: data.delegations };
        updateScoutPendingBadge(scoutInfo);
      }
    } catch (err) {
      console.warn("refreshScoutLog failed:", err);
    }
  };

  window.decideScoutDelegation = async function (id, decision) {
    const en = uiLang === "en";
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "scout_delegation_decision", id, decision }));
      showToast(decision === "approve"
        ? (en ? "Approved — sending to Antigravity" : "Разрешено — передаю в Antigravity")
        : (en ? "Delegation declined" : "Запрос отклонён"));
      return;
    }
    try {
      const headers = { "Content-Type": "application/json" };
      const tok = urlToken || statusData?.pairingToken || "";
      if (tok) headers.Authorization = "Bearer " + tok;
      const res = await fetch(`/api/scout/delegations/${encodeURIComponent(id)}/${decision}`, {
        method: "POST",
        headers,
        body: JSON.stringify({ by: "dashboard" }),
      });
      if (!res.ok) throw new Error("HTTP " + res.status);
      window.refreshScoutLog();
    } catch (err) {
      showToast(String(err), "err");
    }
  };

  window.setScoutLevel = async function (field, level) {
    const en = uiLang === "en";
    if (!["scoutActivityLevel", "scoutMonitoringPower"].includes(field)) return;
    if (!["low", "medium", "high"].includes(level)) return;
    const patch = { [field]: level };
    scoutInfo = {
      ...scoutInfo,
      ...(field === "scoutActivityLevel" ? { activityLevel: level } : { monitoringPower: level }),
    };
    renderScoutLevels(scoutInfo);
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "update_settings", ...patch }));
      showToast(en ? "AgyScout level saved" : "Уровень AgyScout обновлён");
      return;
    }
    try {
      const headers = { "Content-Type": "application/json" };
      const tok = urlToken || statusData?.pairingToken || "";
      if (tok) headers.Authorization = "Bearer " + tok;
      const res = await fetch("/api/config", { method: "POST", headers, body: JSON.stringify(patch) });
      if (!res.ok) throw new Error("HTTP " + res.status);
      showToast(en ? "AgyScout level saved" : "Уровень AgyScout обновлён");
    } catch (err) {
      showToast(String(err), "err");
    }
  };

  function renderScoutLevels(info) {
    const en = uiLang === "en";
    const act = ["low", "medium", "high"].includes(info?.activityLevel) ? info.activityLevel : "medium";
    const mon = ["low", "medium", "high"].includes(info?.monitoringPower) ? info.monitoringPower : "medium";
    document.querySelectorAll("#scoutActSeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.level === act);
    });
    document.querySelectorAll("#scoutMonSeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.level === mon);
    });
    const actHintMap = en
      ? { low: "≤ 2 h · important only", medium: "≤ 30 min", high: "≤ 10 min · proactive" }
      : { low: "≤ 2 ч · только важное", medium: "≤ 30 мин", high: "≤ 10 мин · чаще" };
    const monHintMap = en
      ? { low: "scan 15 min · eco", medium: "scan 5 min", high: "scan 1 min · intensive" }
      : { low: "скан 15 мин · эконом", medium: "скан 5 мин", high: "скан 1 мин · интенсивно" };
    const scanBadgeMap = { low: "15 min", medium: "5 min", high: "1 min" };
    const ah = document.getElementById("scoutActHint");
    const mh = document.getElementById("scoutMonHint");
    const sb = document.getElementById("scoutScanBadge");
    if (ah) ah.textContent = actHintMap[act];
    if (mh) mh.textContent = monHintMap[mon];
    if (sb) sb.textContent = scanBadgeMap[mon];
  }

  window.triggerScoutScan = async function () {
    const en = uiLang === "en";
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "scout_scan_now" }));
      showToast(en ? "Full PC + GitHub + topics scan started" : "Запущено полное сканирование ПК, GitHub и тем");
      return;
    }
    try {
      const headers = {};
      const tok = urlToken || statusData?.pairingToken || "";
      if (tok) headers.Authorization = "Bearer " + tok;
      const res = await fetch("/api/scout/scan", { method: "POST", headers });
      if (!res.ok) throw new Error("HTTP " + res.status);
      showToast(en ? "Scan started" : "Сканирование запущено");
    } catch (err) {
      console.warn("triggerScoutScan failed:", err);
      showToast(String(err), "err");
    }
  };

  window.toggleScoutPush = async function (enabled) {
    if (enabled && "Notification" in window && Notification.permission === "default") {
      try { await Notification.requestPermission(); } catch (err) { console.warn("Notification permission request failed:", err); }
    }
    window.toggleScoutSource("scoutPushEnabled", enabled);
  };

  function maybeFireScoutWebPush(msg) {
    if (!msg || msg.role !== "agent" || msg.push === false || scoutInfo?.pushEnabled === false) return;
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const onScout = document.getElementById("tab-scout")?.classList.contains("active");
    if (document.visibilityState === "visible" && document.hasFocus() && onScout) return;
    try {
      const n = new Notification("AgyScout", {
        body: String(msg.text || "").slice(0, 180),
        tag: msg.id || "agyscout",
      });
      n.onclick = () => {
        try { window.focus(); } catch (err) { console.warn("window.focus failed:", err); }
        window.switchTab("scout");
        n.close();
      };
    } catch (err) {
      console.warn("Notification dispatch failed:", err);
    }
  }

  window.toggleScoutSource = async function (field, enabled) {
    if (!["scoutPcScanEnabled", "scoutNewsEnabled", "scoutPushEnabled", "scoutScreenshotsEnabled", "scoutIdleDelegationEnabled"].includes(field)) return;
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "update_settings", [field]: Boolean(enabled) }));
      return;
    }
    try {
      const headers = { "Content-Type": "application/json" };
      const tok = urlToken || statusData?.pairingToken || "";
      if (tok) headers.Authorization = "Bearer " + tok;
      const res = await fetch("/api/config", { method: "POST", headers, body: JSON.stringify({ [field]: Boolean(enabled) }) });
      if (!res.ok) throw new Error("HTTP " + res.status);
    } catch (err) {
      console.warn("toggleScoutSource failed:", err);
      showToast(String(err), "err");
    }
  };

  window.scoutTopicAction = async function (id, action) {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "scout_topic_action", id, action }));
      return;
    }
    try {
      const headers = { "Content-Type": "application/json" };
      const tok = urlToken || statusData?.pairingToken || "";
      if (tok) headers.Authorization = "Bearer " + tok;
      const res = await fetch(`/api/scout/topics/${encodeURIComponent(id)}`, { method: "POST", headers, body: JSON.stringify({ action }) });
      if (!res.ok) throw new Error("HTTP " + res.status);
      window.refreshScoutLog();
    } catch (err) {
      console.warn("scoutTopicAction failed:", err);
      showToast(String(err), "err");
    }
  };

  function renderScoutPcAndTopics(info) {
    const pcTgl = document.getElementById("scoutPcToggle");
    const newsTgl = document.getElementById("scoutNewsToggle");
    const pushTgl = document.getElementById("scoutPushToggle");
    const idleToggle = document.getElementById("scoutIdleToggle");
    if (idleToggle && typeof info?.idleDelegationEnabled === "boolean") idleToggle.checked = info.idleDelegationEnabled;
    const scrTgl = document.getElementById("scoutScreenshotsToggle");
    if (pcTgl && typeof info?.pcScanEnabled === "boolean") pcTgl.checked = info.pcScanEnabled;
    if (newsTgl && typeof info?.newsEnabled === "boolean") newsTgl.checked = info.newsEnabled;
    if (pushTgl && typeof info?.pushEnabled === "boolean") pushTgl.checked = info.pushEnabled;
    if (scrTgl && typeof info?.screenshotsEnabled === "boolean") scrTgl.checked = info.screenshotsEnabled;
    const topics = Array.isArray(info?.topics) ? info.topics : [];
    const pendingT = topics.filter((t) => t.status === "proposed").length;
    const pendingD = Array.isArray(info?.delegations) ? info.delegations.filter((d) => d.status === "pending").length : 0;
    const totalPending = pendingD + pendingT;
    const tabBadge = document.getElementById("scoutPendingBadge");
    if (tabBadge) {
      tabBadge.hidden = totalPending === 0;
      tabBadge.textContent = totalPending ? `!${totalPending}` : "";
    }
  }

  function renderScout(info) {
    scoutInfo = info || {};
    const el = (id) => document.getElementById(id);
    const en = uiLang === "en";
    const stamp = (ts) => new Date(ts * 1000).toLocaleString(en ? "en-US" : "ru-RU", { dateStyle: "short", timeStyle: "short" });
    el("scoutState").textContent = info.model || (info.queued ? (en ? "Queued" : "В очереди") : (en ? "Monitoring" : "Наблюдаю"));
    el("scoutRepo").textContent = [info.repo, info.github, info.lastScan && stamp(info.lastScan)].filter(Boolean).join(" · ");
    el("scoutHint").textContent = !info.github || ["OK", "…"].includes(info.github) ? "" :
      (en ? "Check repository and token in System. Local monitoring continues." : "Проверь репозиторий и токен в разделе «Система». Локальный анализ продолжается.");
    renderScoutLevels(scoutInfo);
    if (Array.isArray(info.logs)) {
      scoutLogs = info.logs;
    }
    renderScoutLog();
    updateScoutPendingBadge(scoutInfo);
    renderScoutPcAndTopics(scoutInfo);
    const list = el("scoutTasks");
    list.replaceChildren();
    for (const job of info.tasks || []) {
      const row = document.createElement("div");
      row.className = "scout-job";
      const goal = document.createElement("strong");
      goal.textContent = job.goal;
      const meta = document.createElement("div");
      meta.className = "muted small";
      meta.textContent = job.id + " · " + (en ? "Steps " : "Шагов ") + job.steps + (job.due ? " · " + stamp(job.due) : "");
      const stop = document.createElement("button");
      stop.className = "btn ghost small-btn";
      stop.textContent = en ? "Stop" : "Остановить";
      stop.onclick = () => window.sendScout("/stop " + job.id);
      row.append(goal, meta, stop);
      list.append(row);
    }
    if (!list.childElementCount) list.textContent = en ? "No active tasks" : "Нет активных заданий";
  }

  window.renderScoutConnFields = function () {
    const type = document.getElementById("scConnType")?.value || "rss";
    const box = document.getElementById("scConnFields");
    if (!box) return;
    const en = uiLang === "en";
    if (type === "rss" || type === "ics") {
      box.innerHTML = `<div class="field" style="grid-column:1/-1"><label>URL</label><input id="scCfgUrl" placeholder="${type === "rss" ? "https://example.com/feed.xml" : "https://calendar.../basic.ics"}" /></div>`;
    } else if (type === "imap") {
      box.innerHTML = `
        <div class="field"><label>IMAP Host</label><input id="scCfgHost" placeholder="imap.gmail.com" /></div>
        <div class="field"><label>Port</label><input id="scCfgPort" value="993" /></div>
        <div class="field"><label>${en ? "Username / Email" : "Логин / Email"}</label><input id="scCfgUser" /></div>
        <div class="field"><label>${en ? "App Password" : "Пароль приложения"}</label><input id="scCfgPass" type="password" /></div>`;
    } else if (type === "telegram") {
      box.innerHTML = `
        <div class="field"><label>Bot Token</label><input id="scCfgBotToken" type="password" placeholder="123456:ABC..." /></div>
        <div class="field"><label>Chat ID</label><input id="scCfgChatId" placeholder="123456789" /></div>`;
    } else if (type === "discord") {
      box.innerHTML = `<div class="field" style="grid-column:1/-1"><label>Webhook URL</label><input id="scCfgWebhook" type="password" placeholder="https://discord.com/api/webhooks/..." /></div>`;
    }
  };

  function renderScoutConnList(items) {
    const el = document.getElementById("scConnList");
    if (!el) return;
    const en = uiLang === "en";
    el.replaceChildren();
    for (const c of items || []) {
      const row = document.createElement("div");
      row.className = "tl-item";
      const info = document.createElement("div");
      info.innerHTML = `<strong>${esc(c.name)}</strong> <span class="badge">${esc(c.type)} · ${esc(c.direction)}</span><div class="muted small">${esc(c.lastStatus || "idle")}${c.config?.host ? " · " + esc(c.config.host) : ""}</div>`;
      const acts = document.createElement("div");
      acts.className = "row";
      const tgl = document.createElement("button");
      tgl.type = "button"; tgl.className = "btn ghost small-btn";
      tgl.textContent = c.enabled ? (en ? "Off" : "Выкл") : (en ? "On" : "Вкл");
      tgl.onclick = async () => {
        await fetch(`/api/scout/connectors/${encodeURIComponent(c.id)}/toggle`, {
          method: "POST", headers: { ...authHeaders(), "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: !c.enabled }),
        });
        loadScoutConnectors();
      };
      const del = document.createElement("button");
      del.type = "button"; del.className = "btn danger small-btn";
      del.textContent = en ? "Delete" : "Удалить";
      del.onclick = async () => {
        await fetch(`/api/scout/connectors/${encodeURIComponent(c.id)}`, { method: "DELETE", headers: authHeaders() });
        loadScoutConnectors();
      };
      acts.append(tgl, del);
      row.append(info, acts);
      el.append(row);
    }
    if (!el.childElementCount) {
      el.innerHTML = `<div class="muted small">${en ? "No external connectors yet." : "Коннекторов пока нет."}</div>`;
    }
  }

  async function loadScoutConnectors() {
    if (!document.getElementById("scConnFields")?.childElementCount) window.renderScoutConnFields();
    try {
      const res = await fetch("/api/scout/connectors", { headers: authHeaders() });
      if (!res.ok) return;
      const d = await res.json();
      renderScoutConnList(d.connectors || []);
    } catch (err) {
      console.warn("loadScoutConnectors failed:", err);
    }
  }

  window.addScoutConnector = async function () {
    const type = document.getElementById("scConnType")?.value || "rss";
    const name = (document.getElementById("scConnName")?.value || "").trim();
    const val = (id) => (document.getElementById(id)?.value || "").trim();
    let config = {};
    if (type === "rss" || type === "ics") config = { url: val("scCfgUrl") };
    else if (type === "imap") config = { host: val("scCfgHost"), port: Number(val("scCfgPort") || 993), username: val("scCfgUser"), password: val("scCfgPass") };
    else if (type === "telegram") config = { botToken: val("scCfgBotToken"), chatId: val("scCfgChatId") };
    else if (type === "discord") config = { webhookUrl: val("scCfgWebhook") };
    try {
      const res = await fetch("/api/scout/connectors", {
        method: "POST",
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ type, name: name || type.toUpperCase(), config }),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) return showToast(d.error || "Error", "err");
      document.getElementById("scConnName").value = "";
      window.renderScoutConnFields();
      renderScoutConnList(d.connectors || []);
      showToast(uiLang === "en" ? "Connector added" : "Коннектор добавлен");
    } catch (e) { showToast(String(e), "err"); }
  };

  window.pollScoutConnectors = async function () {
    try {
      const res = await fetch("/api/scout/connectors/poll", { method: "POST", headers: authHeaders() });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const d = await res.json();
      renderScoutConnList(d.connectors || []);
      showToast(uiLang === "en" ? "Connectors polled" : "Коннекторы проверены");
    } catch (err) {
      console.warn("pollScoutConnectors failed:", err);
      showToast(String(err), "err");
    }
  };

  window.testScoutConnectorPush = async function () {
    try {
      const res = await fetch("/api/scout/connectors/test-push", { method: "POST", headers: authHeaders() });
      const d = await res.json();
      renderScoutConnList(d.connectors || []);
      const results = d.results || [];
      const sent = results.filter(r => r.status === "ok").length;
      showToast((uiLang === "en" ? "Sent " : "Отправлено ") + sent + "/" + results.length,
        !res.ok || !sent || sent < results.length ? "err" : "ok");
    } catch (err) {
      console.warn("testScoutConnectorPush failed:", err);
      showToast(String(err), "err");
    }
  };

  window.sendScout = function (command) {
    const input = document.getElementById("scoutInput");
    const mode = document.getElementById("scoutMode");
    if (!command && !input.value.trim()) return;
    if (!ws || ws.readyState !== 1) return showToast(t("ws_off"), "err");
    const prefix = mode.value === "task" ? "/task " : mode.value === "delegate" ? "/delegate " : mode.value === "topic" ? "/topic add " : "";
    const text = command || prefix + input.value.trim();
    ws.send(JSON.stringify({ type: "chat_send", target: "agyscout", text }));
    if (!command) { input.value = ""; mode.value = "chat"; input.focus(); }
  };

  let modelCatalog = [];
  let modelChoices = {};
  let noXhigh = false;
  function setModelChoices(cfg) {
    noXhigh = cfg.disableXhigh || cfg.edition === "agystorm";
    const low = cfg.voiceModel || "gemini-helium-low";
    const high = cfg.fallbackModel || "gemini-helium-xhigh";
    modelChoices = {
      voiceModel: low, fallbackModel: high,
      diveModel: cfg.diveModel || low, diveDeepModel: cfg.diveDeepModel || high,
      scoutModel: cfg.scoutModel || "gemini-helium-low", scoutDeepModel: cfg.scoutDeepModel || "gemini-helium-xhigh",
      chatModel: cfg.chatModel || low, callModel: cfg.callModel || low,
    };
    if (noXhigh) for (const k of ["fallbackModel", "diveDeepModel", "scoutDeepModel"]) delete modelChoices[k];
    renderModelChoices();
  }

  async function loadAgyModels() {
    try {
      const res = await fetch("/api/agy-models" + authQuery(), { headers: authHeaders() });
      if (res.ok) modelCatalog = (await res.json()).models || [];
    } catch { /* editable IDs remain available offline */ }
    renderModelChoices();
  }

  function renderModelChoices() {
    const en = uiLang === "en";
    const names = {
      voiceModel: "AgyQuickTask", fallbackModel: en ? "QuickTask · retry" : "QuickTask · повтор",
      diveModel: "AgyDive", diveDeepModel: en ? "AgyDive · deep" : "AgyDive · сложный шаг",
      scoutModel: "AgyScout", scoutDeepModel: en ? "AgyScout · deep" : "AgyScout · сложный шаг",
      chatModel: en ? "Antigravity · chat" : "Antigravity · чат", callModel: en ? "Antigravity · calls" : "Antigravity · звонки",
    };
    const grid = document.getElementById("agyModelGrid");
    grid.replaceChildren();
    const ranks = ["", "none", "low", "medium", "high", "xhigh", "max"];
    for (const [k, current] of Object.entries(modelChoices)) {
      const row = document.createElement("div");
      row.className = "model-choice";
      const label = document.createElement("label");
      label.textContent = names[k];
      label.htmlFor = "cfg-" + k;
      const models = modelCatalog.filter(m => !noXhigh || m.effort !== "xhigh");
      if (k.endsWith("DeepModel")) models.push({id:"off", name:en ? "Disabled" : "Отключено", effort:""});
      if (!models.some(m => m.id === current)) models.push({id: current, name: current, effort: ""});
      if (!modelCatalog.length) {
        const input = document.createElement("input");
        input.id = label.htmlFor;
        input.value = current;
        input.oninput = () => { if (input.value.trim()) modelChoices[k] = input.value.trim(); };
        row.append(label, input);
      } else {
        const family = document.createElement("select"), effort = document.createElement("select");
        family.id = label.htmlFor;
        effort.setAttribute("aria-label", names[k] + " effort");
        const selected = models.find(m => m.id === current);
        for (const name of new Set(models.map(m => m.name))) family.add(new Option(name, name));
        family.value = selected.name;
        const fill = (preferred) => {
          const options = models.filter(m => m.name === family.value).sort((a,b) => ranks.indexOf(a.effort) - ranks.indexOf(b.effort));
          effort.replaceChildren();
          for (const m of options) effort.add(new Option(m.effort || "—", m.id));
          const pick = options.find(m => m.effort === preferred) || options[0];
          effort.value = modelChoices[k] = pick.id;
          effort.disabled = options.length === 1;
        };
        family.onchange = () => fill(models.find(m => m.id === modelChoices[k])?.effort);
        effort.onchange = () => { modelChoices[k] = effort.value; };
        fill(selected.effort);
        row.append(label, family, effort);
      }
      grid.append(row);
    }
    document.getElementById("agyCatalogHint").textContent = modelCatalog.length
      ? (en ? "Available in agy · model / effort" : "Доступно в agy · модель / effort")
      : (en ? "Enter the full model ID including effort" : "Введи полный ID модели с уровнем effort");
  }

  window.reloadAgyModels = loadAgyModels;

  function applyTranslations() {
    renderScout(scoutInfo);
    renderModelChoices();
    document.documentElement.lang = uiLang;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = t(k);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const k = el.getAttribute("data-i18n-placeholder");
      if (k) el.placeholder = t(k);
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const k = el.getAttribute("data-i18n-title");
      if (k) el.title = t(k);
    });
    const ruBtn = document.getElementById("langRuBtn");
    const enBtn = document.getElementById("langEnBtn");
    if (ruBtn) ruBtn.classList.toggle("active", uiLang === "ru");
    if (enBtn) enBtn.classList.toggle("active", uiLang === "en");
    const sel = document.getElementById("cfgUiLang");
    if (sel) sel.value = uiLang;
    const ttsInp = document.getElementById("ttsTestInput");
    if (ttsInp && (ttsInp.value === I18N.ru.default_test_phrase || ttsInp.value === I18N.en.default_test_phrase)) {
      ttsInp.value = t("default_test_phrase");
    }
    if (statusData) {
      updateIdentityBanner(statusData.identity);
      updatePresence(statusData.phones, lastQueueCount);
      renderTimers(statusData.timers || []);
      applyAssistantNameUi(statusData.config?.assistantName || "Nevada");
    }
    renderModulesGrid();
    renderMcpTools();
    renderPromptSections();
  }

  window.setUiLang = async function (lang, persistServer = true) {
    uiLang = String(lang || "ru").toLowerCase().startsWith("en") ? "en" : "ru";
    localStorage.setItem("agy_ui_lang", uiLang);
    applyTranslations();
    if (persistServer) {
      try {
        await fetch("/api/config" + authQuery(), {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({ uiLanguage: uiLang }),
        });
      } catch (err) {
        console.warn("setUiLang persist failed:", err);
      }
    }
  };

  function authQuery(extra = {}) {
    const qs = new URLSearchParams(extra);
    if (urlToken) qs.set("token", urlToken);
    const s = qs.toString();
    return s ? `?${s}` : "";
  }

  function authHeaders() {
    const h = { "Content-Type": "application/json" };
    if (urlToken) h["Authorization"] = `Bearer ${urlToken}`;
    return h;
  }

  function esc(s) {
    return String(s || "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  }

  function withTokenUrl(u) {
    if (!u) return "";
    const raw = String(u).trim();
    if (!raw) return "";
    // Block javascript:/data:/vbscript: and external URLs; only attach pairingToken to same-origin paths.
    let parsed;
    try {
      parsed = new URL(raw, window.location.origin);
    } catch {
      return "";
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
    const sameOrigin = parsed.origin === window.location.origin;
    if (!sameOrigin) return raw.startsWith("//") ? "" : parsed.href;
    if (urlToken && !parsed.searchParams.has("token")) {
      parsed.searchParams.set("token", urlToken);
    }
    return parsed.pathname + parsed.search + parsed.hash;
  }

  let scoutInitialScrollDone = false;
  let scoutJumpIdx = 0;

  function isScoutNearBottom(box) {
    if (!box) return true;
    return box.scrollHeight - box.scrollTop - box.clientHeight < 120;
  }

  function scrollScoutToBottom() {
    const box = document.getElementById("scoutBox");
    if (!box) return;
    box.scrollTop = box.scrollHeight;
  }

  function getPendingScoutMsgEls() {
    const box = document.getElementById("scoutBox");
    if (!box) return [];
    return Array.from(box.querySelectorAll('.msg[data-pending-approval="1"]'));
  }

  function updateScoutJumpBtn() {
    const btn = document.getElementById("scoutJumpPending");
    const box = document.getElementById("scoutBox");
    if (!btn || !box) return;
    const pending = getPendingScoutMsgEls();
    if (!pending.length) {
      btn.hidden = true;
      btn.textContent = "";
      btn.classList.remove("dir-up", "dir-down");
      return;
    }
    const bRect = box.getBoundingClientRect();
    const viewTop = box.scrollTop;
    const viewBottom = viewTop + box.clientHeight;
    const viewCenter = viewTop + box.clientHeight / 2;
    const hasLayout = bRect.height > 0 && box.clientHeight > 0;
    const relBounds = (el) => {
      if (hasLayout) {
        const er = el.getBoundingClientRect();
        const top = (er.top - bRect.top) + box.scrollTop;
        const bottom = (er.bottom - bRect.top) + box.scrollTop;
        return { top, bottom, center: (top + bottom) / 2 };
      }
      const top = el.offsetTop;
      const bottom = top + el.offsetHeight;
      return { top, bottom, center: top + el.offsetHeight / 2 };
    };
    let hasAbove = false;
    let hasBelow = false;
    let nearestDist = Infinity;
    let nearestDir = "up";
    let anyVisible = false;
    for (const el of pending) {
      const { top, bottom, center } = relBounds(el);
      if (hasLayout && bottom > viewTop + 6 && top < viewBottom - 6) {
        anyVisible = true;
      } else if (bottom <= viewTop + 6) {
        hasAbove = true;
      } else {
        hasBelow = true;
      }
      const dist = Math.abs(center - viewCenter);
      if (dist < nearestDist && !(hasLayout && bottom > viewTop + 6 && top < viewBottom - 6)) {
        nearestDist = dist;
        nearestDir = center < viewCenter ? "up" : "down";
      }
    }
    // If every pending card is already visible on screen, hide the jump arrow.
    if (anyVisible && !hasAbove && !hasBelow) {
      btn.hidden = true;
      btn.classList.remove("dir-up", "dir-down");
      return;
    }
    const dir = hasAbove && !hasBelow ? "up" : (hasBelow && !hasAbove ? "down" : nearestDir);
    const arrow = dir === "up" ? "↑" : "↓";
    const en = uiLang === "en";
    btn.classList.toggle("dir-up", dir === "up");
    btn.classList.toggle("dir-down", dir === "down");
    btn.title = en ? "Jump to nearest pending approval" : "Перейти к ближайшему запросу разрешения";
    btn.innerHTML = `<span class="jump-arrow" aria-hidden="true">${arrow}</span><span>${pending.length} ${en ? (pending.length === 1 ? "approval" : "approvals") : "ждут"}</span>`;
    btn.hidden = false;
  }

  window.jumpToPendingApproval = function () {
    const box = document.getElementById("scoutBox");
    const pending = getPendingScoutMsgEls();
    if (!box || !pending.length) return;
    const bRect = box.getBoundingClientRect();
    const viewCenter = box.scrollTop + box.clientHeight / 2;
    const relOf = (el) => {
      const er = el.getBoundingClientRect();
      const top = (er.top - bRect.top) + box.scrollTop;
      const bottom = (er.bottom - bRect.top) + box.scrollTop;
      return { top, bottom, center: (top + bottom) / 2 };
    };
    const offscreen = pending.filter((el) => {
      const { top, bottom } = relOf(el);
      return !(bottom > box.scrollTop + 6 && top < box.scrollTop + box.clientHeight - 6);
    });
    let target;
    if (offscreen.length) {
      target = offscreen.reduce((best, el) => {
        const dBest = Math.abs(relOf(best).center - viewCenter);
        const dCur = Math.abs(relOf(el).center - viewCenter);
        return dCur < dBest ? el : best;
      }, offscreen[0]);
    } else {
      target = pending[scoutJumpIdx % pending.length];
      scoutJumpIdx = (scoutJumpIdx + 1) % pending.length;
    }
    const { top, bottom } = relOf(target);
    const desiredTop = Math.max(0, (top + bottom) / 2 - box.clientHeight / 2);
    box.scrollTo({ top: desiredTop, behavior: "smooth" });
    target.classList.remove("pending-flash");
    void target.offsetWidth;
    target.classList.add("pending-flash");
    setTimeout(() => {
      target.classList.remove("pending-flash");
      updateScoutJumpBtn();
    }, 1650);
  };

  window.switchTab = function (id) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === id));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${id}`));
    if (id === "agydive") { refreshScreenshot(); loadTimelapses(); }
    if (id === "scout") {
      const badge = document.getElementById("scoutUnread");
      badge.hidden = true;
      badge.textContent = "";
      window.refreshScoutLog();
      const box = document.getElementById("scoutBox");
      if (box && !box.dataset.jumpScrollBound) {
        box.dataset.jumpScrollBound = "1";
        box.addEventListener("scroll", updateScoutJumpBtn, { passive: true });
      }
      requestAnimationFrame(() => {
        if (!scoutInitialScrollDone) {
          scrollScoutToBottom();
          scoutInitialScrollDone = true;
        }
        updateScoutJumpBtn();
      });
    }
    if (id === "settings") { loadAgyModels(); loadVocab(); loadModels(); loadScoutConnectors(); }
    if (id === "system") { refreshHealth(); loadTimers(); loadLogs(); loadUpdateMeta(); }
    if (id === "phone") { refreshQr(); loadTunnel(); }
    if (id === "modules") { loadModules(); loadPromptConfig(); }
  };

  window.previewTheme = function (val) {
    document.body.dataset.theme = val === "agystorm" ? "agystorm" : "agy";
  };

  window.previewLowSpec = function (enabled) {
    document.body.dataset.lowSpec = enabled ? "true" : "false";
  };

  function applyAssistantNameUi(rawName) {
    const clean = String(rawName || "Nevada").trim().slice(0, 32) || "Nevada";
    ACTOR_META.nevada.label = clean.toUpperCase();
    const wakeSub = document.getElementById("wakeSubText");
    if (wakeSub) {
      wakeSub.textContent = uiLang === "en" ? `Listen for "${clean}" on mic` : `Слушать «${clean}» с микрофона`;
    }
    const inp = document.getElementById("cfgAssistantName");
    if (inp && document.activeElement !== inp) inp.value = clean;
  }

  function updateModeActiveCards(activeMode) {
    document.querySelectorAll(".mode-card[data-mode]").forEach((card) => {
      card.classList.toggle("active", card.dataset.mode === activeMode);
    });
  }

  function updateIdentityBanner(id) {
    if (!id) return;
    const actor = String(id.actor || "antigravity").toLowerCase();
    const silent = Boolean(id.silent);
    const key = actor === "nevada" && silent ? "nevada_silent" : (ACTOR_META[actor] ? actor : "antigravity");
    const meta = ACTOR_META[key];
    document.body.dataset.actor = meta.bodyAttr;
    document.getElementById("actorBadge").textContent = meta.label;
    document.getElementById("chainLabel").textContent = id.chain_label || meta.label;
    document.getElementById("actorTask").textContent = id.task
      ? `${id.task}${id.total_steps ? ` (${id.step || 0}/${id.total_steps})` : ""}`
      : t("ready_sub");
    updateModeActiveCards(meta.mode);
  }

  function updateQueueTimersKpi() {
    const qv = document.getElementById("kpiQueueVal");
    if (qv) qv.textContent = `${lastQueueCount} · ${lastTimersCount}`;
    const tb = document.getElementById("navTimerBadge");
    if (tb) {
      tb.textContent = String(lastTimersCount);
      tb.style.display = lastTimersCount > 0 ? "inline-flex" : "none";
    }
    const badge = document.getElementById("statusSummary");
    if (badge) badge.textContent = t("queue_lbl", lastQueueCount);
  }

  function updatePresence(phones, queueCount) {
    const dot = document.getElementById("phoneDot");
    const txt = document.getElementById("phoneText");
    const kv = document.getElementById("kpiPhoneVal");
    const ks = document.getElementById("kpiPhoneSub");
    const phoneEnabled = _modState.modules.agyPhone !== false;

    if (!phoneEnabled) {
      dot.classList.remove("online");
      txt.textContent = t("phone_paused");
      if (kv) kv.textContent = t("phone_paused");
      if (ks) ks.textContent = t("mod_off");
    } else if (phones && phones.length > 0) {
      const names = phones.map((p) => p.deviceName).join(", ");
      dot.classList.add("online");
      txt.textContent = t("phone_online") + names;
      if (kv) kv.textContent = `${phones.length} online`;
      if (ks) ks.textContent = names;
    } else {
      dot.classList.remove("online");
      txt.textContent = t("phone_offline");
      if (kv) kv.textContent = t("phone_offline");
      if (ks) ks.textContent = "AgyPhone";
    }

    if (typeof queueCount === "number") lastQueueCount = queueCount;
    updateQueueTimersKpi();
  }

  function renderMessageAction(msg) {
    const act = msg?.action;
    if (!act || !act.type || !act.id) return null;
    const en = uiLang === "en";
    const wrap = document.createElement("div");
    wrap.className = "msg-actions";
    const st = String(act.status || "");
    if (act.type === "delegation") {
      if (st === "pending") {
        const okBtn = document.createElement("button");
        okBtn.type = "button"; okBtn.className = "btn success small-btn";
        okBtn.textContent = en ? "Approve (Antigravity)" : "Разрешить (Antigravity)";
        okBtn.onclick = () => window.decideScoutDelegation(act.id, "approve");
        const noBtn = document.createElement("button");
        noBtn.type = "button"; noBtn.className = "btn danger small-btn";
        noBtn.textContent = en ? "Decline" : "Отклонить";
        noBtn.onclick = () => window.decideScoutDelegation(act.id, "reject");
        wrap.append(okBtn, noBtn);
      } else {
        const lbl = en
          ? { running: "Running…", done: "Done", rejected: "Declined", error: "Error", cancelled: "Cancelled" }
          : { running: "Выполняется…", done: "Готово", rejected: "Отклонено", error: "Ошибка", cancelled: "Отменено" };
        const badge = document.createElement("span");
        badge.className = `msg-action-badge st-${st}`;
        badge.textContent = lbl[st] || st;
        wrap.append(badge);
      }
      return wrap;
    }
    if (act.type === "topic") {
      if (st === "proposed") {
        const okBtn = document.createElement("button");
        okBtn.type = "button"; okBtn.className = "btn success small-btn";
        okBtn.textContent = en ? "Track updates" : "Отслеживать";
        okBtn.onclick = () => window.scoutTopicAction(act.id, "approve");
        const noBtn = document.createElement("button");
        noBtn.type = "button"; noBtn.className = "btn ghost small-btn";
        noBtn.textContent = en ? "No thanks" : "Не надо";
        noBtn.onclick = () => window.scoutTopicAction(act.id, "mute");
        wrap.append(okBtn, noBtn);
      } else {
        const lbl = en
          ? { approved: "Tracking", muted: "Muted", deleted: "Removed" }
          : { approved: "Отслеживаю", muted: "Отключено", deleted: "Удалено" };
        const badge = document.createElement("span");
        badge.className = `msg-action-badge st-${st}`;
        badge.textContent = lbl[st] || st;
        wrap.append(badge);
        if (st === "approved") {
          const muteBtn = document.createElement("button");
          muteBtn.type = "button"; muteBtn.className = "btn ghost small-btn";
          muteBtn.textContent = en ? "Mute" : "Пауза";
          muteBtn.onclick = () => window.scoutTopicAction(act.id, "mute");
          wrap.append(muteBtn);
        }
      }
      return wrap;
    }
    return null;
  }

  function appendMessage(msg, { autoScroll = true } = {}) {
    const isScout = msg.actor === "agyscout";
    const box = document.getElementById(isScout ? "scoutBox" : "chatBox");
    if (!box) return;
    const existing = msg.id ? box.querySelector(`[data-msg-id="${CSS.escape(msg.id)}"]`) : null;
    const div = existing || document.createElement("div");
    div.className = "msg " + (msg.role === "user" ? "user" : "agent");
    if (msg.id) div.dataset.msgId = msg.id;
    const locale = uiLang === "en" ? "en-US" : "ru-RU";
    const time = new Date(msg.ts || Date.now()).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
    const rawB64 = typeof msg.screenshotBase64 === "string" ? msg.screenshotBase64.replace(/[^A-Za-z0-9+/=]/g, "") : "";
    const imgHtml = rawB64
      ? `<img class="thumb" src="data:image/jpeg;base64,${esc(rawB64)}" alt="screen" />`
      : "";
    let attachHtml = "";
    const atts = Array.isArray(msg.attachments) && msg.attachments.length > 0
      ? msg.attachments
      : (msg.attachmentUrl ? [{ url: msg.attachmentUrl, mediaType: msg.mediaType || "" }] : []);
    if (atts.length > 0) {
      const parts = atts.map((att) => {
        const rawUrl = String(att.url || "");
        const aUrl = esc(withTokenUrl(rawUrl));
        const mt = String(att.mediaType || "").toLowerCase();
        const isVideo = mt.startsWith("video/") || rawUrl.split("?")[0].toLowerCase().endsWith(".mp4");
        return isVideo
          ? `<video class="thumb" controls muted playsinline preload="metadata" src="${aUrl}" style="max-width:100%;border-radius:8px;margin-top:8px"></video>`
          : `<a href="${aUrl}" target="_blank" rel="noopener"><img class="thumb" src="${aUrl}" alt="attachment" style="max-width:140px;max-height:140px;object-fit:cover;border-radius:8px;margin-top:6px" /></a>`;
      });
      attachHtml = `<div style="display:flex;flex-wrap:wrap;gap:6px">${parts.join("")}</div>`;
    }
    const shownText = (msg.role === "user" && (msg.fromVoice || msg.masked)) ? t("voice_msg") : msg.text;
    const formatted = esc(shownText)
      .replace(/`([^`\n]{1,160})`/g, "<code>$1</code>")
      .replace(/\*\*([^*\n]{1,200})\*\*/g, "<strong>$1</strong>");
    div.innerHTML = `<div class="msg-meta">${esc(msg.chain_label || msg.sender || msg.role)} · ${time}</div><div>${formatted}</div>${imgHtml}${attachHtml}`;
    const wasNearBottom = isScout ? isScoutNearBottom(box) : true;
    const actionEl = isScout ? renderMessageAction(msg) : null;
    if (isScout) {
      const act = msg?.action;
      const st = String(act?.status || "");
      const isPending = Boolean(
        (act?.type === "delegation" && st === "pending") ||
        (act?.type === "topic" && st === "proposed")
      );
      if (isPending) div.dataset.pendingApproval = "1";
      else delete div.dataset.pendingApproval;
    }
    if (actionEl) div.appendChild(actionEl);
    if (!existing) box.appendChild(div);
    if (autoScroll && !existing && (!isScout || msg.role === "user" || wasNearBottom)) {
      box.scrollTop = box.scrollHeight;
    }
    if (isScout) updateScoutJumpBtn();
  }

  function pushTimeline(elId, title, detail = "", kind = "") {
    const el = document.getElementById(elId);
    if (!el) return;
    const item = document.createElement("div");
    item.className = "tl-item" + (kind ? ` tl-${kind}` : "");
    const locale = uiLang === "en" ? "en-US" : "ru-RU";
    const tm = new Date().toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    item.innerHTML = `<div><strong>${esc(title)}</strong>${detail ? `<div class="muted small">${esc(detail)}</div>` : ""}</div><small>${tm}</small>`;
    el.prepend(item);
    while (el.children.length > 40) el.removeChild(el.lastChild);
  }

  let callRows = [];
  function renderCallHistory(calls) {
    callRows = calls || [];
    const el = document.getElementById("callHistoryList");
    if (!el) return;
    el.innerHTML = "";
    const locale = uiLang === "en" ? "en-US" : "ru-RU";
    (calls || []).slice().reverse().forEach((c) => {
      const div = document.createElement("div");
      div.className = "tl-item tl-phone";
      const tm = new Date(c.startedAt || Date.now()).toLocaleString(locale, { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
      const act = c.actor === "nevada" ? "AGYQUICKTASK" : String(c.actor || "antigravity").toUpperCase();
      div.innerHTML = `<div><strong>${esc(act)} · ${esc(c.status)}</strong><div class="muted small">${esc(c.reason || "")}</div></div><small>${tm}</small>`;
      el.appendChild(div);
    });
  }

  let _timersIntervalId = null;
  let _activeTimerCount = 0;

  function _tickTimerNodes() {
    if (document.hidden) return;
    document.querySelectorAll("#timersList [data-deadline]").forEach(node => {
      node.textContent = Math.max(0, Math.round(Number(node.dataset.deadline) - Date.now() / 1000));
    });
  }

  function _syncTimerTicker() {
    const shouldRun = _activeTimerCount > 0 && !document.hidden;
    if (shouldRun && _timersIntervalId === null) {
      _timersIntervalId = setInterval(_tickTimerNodes, 1000);
    } else if (!shouldRun && _timersIntervalId !== null) {
      clearInterval(_timersIntervalId);
      _timersIntervalId = null;
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && _activeTimerCount > 0) _tickTimerNodes();
    _syncTimerTicker();
  });

  function renderTimers(timers) {
    if (statusData) statusData.timers = timers || [];
    const list = timers || [];
    lastTimersCount = list.length;
    _activeTimerCount = list.length;
    updateQueueTimersKpi();
    const el = document.getElementById("timersList");
    if (!el) {
      _syncTimerTicker();
      return;
    }
    el.innerHTML = "";
    if (!list.length) {
      el.innerHTML = `<div class="muted small">${esc(t("no_timers"))}</div>`;
      _syncTimerTicker();
      return;
    }
    list.forEach((tm) => {
      const div = document.createElement("div");
      div.className = "tl-item";
      const tid = tm.timerId || tm.id;
      const due = Number(tm.dueAt ?? tm.fire_at ?? 0);
      const remRaw = tm.remainingSeconds ?? tm.remaining_s;
      const deadline = due || Date.now()/1000 + Number(remRaw || 0);
      const rem = Math.max(0, Math.round(deadline - Date.now()/1000));
      const willCall = Boolean(tm.callOnDone ?? tm.call_on_done);
      const delBtn = document.createElement("button");
      delBtn.className = "btn danger small-btn";
      delBtn.textContent = "✕";
      delBtn.onclick = () => window.deleteTimer(tid);
      div.innerHTML = `<div><strong>${esc(tm.label || t("sec_timers"))}</strong><div class="muted small">${esc(t("left_s"))}: <span data-deadline="${deadline}">${rem}</span>s ${willCall ? `· 📞 ${esc(t("will_call"))}` : ""}</div></div>`;
      div.appendChild(delBtn);
      el.appendChild(div);
    });
    _syncTimerTicker();
  }

  const editedSettings = new Set();
  document.addEventListener("input", ({target}) => {
    if (target.id === "promptCustomText") {
      _promptState.promptCustomText = target.value;
      customPromptEdited = true;
    }
    if (target.id?.startsWith("cfg") && !["cfgUiLang","cfgSilent","cfgGaming","cfgWake","cfgAutoGaming","cfgCommentator"].includes(target.id))
      editedSettings.add(target);
  });
  function applyConfigToUi(cfg, voices, voiceHealth) {
    const drafts = Array.from(editedSettings, el => [el, el.value, el.checked]);
    populateSettings(cfg, voices, voiceHealth);
    for (const [el, value, checked] of drafts) {
      if (el.type === "checkbox") el.checked = checked;
      else el.value = value;
    }
  }
  function populateSettings(cfg, voices, voiceHealth) {
    if (!cfg) return;
    if (cfg.modules) applyModulesUi(cfg.modules);
    if (cfg.theme) previewTheme(cfg.theme);
    if (cfg.edition) {
      const eb = document.getElementById("editionBadge");
      if (eb) eb.textContent = String(cfg.edition).toLowerCase() === "agystorm" ? "AGYstorm" : "AGY";
    }
    if (typeof cfg.reducedEffects === "boolean") {
      document.getElementById("cfgReducedEffects").checked = cfg.reducedEffects;
      previewLowSpec(cfg.reducedEffects);
    }
    if (cfg.theme) document.getElementById("cfgTheme").value = cfg.theme;
    if (typeof cfg.enableDenoiser === "boolean") {
      document.getElementById("cfgDenoiser").value = cfg.enableDenoiser ? "true" : "false";
    }
    if (cfg.uiLanguage && !localStorage.getItem("agy_ui_lang")) {
      uiLang = String(cfg.uiLanguage).toLowerCase().startsWith("en") ? "en" : "ru";
    }
    applyAssistantNameUi(cfg.assistantName || "Nevada");
    document.getElementById("cfgSilent").checked = Boolean(cfg.nevadaSilent);
    document.getElementById("cfgGaming").checked = Boolean(cfg.gamingMode);
    const subBanner = document.getElementById("subsystemErrorBanner");
    if (subBanner) {
      const errs = statusData?.subsystemErrors || {};
      const entries = Object.entries(errs);
      if (entries.length) {
        subBanner.style.display = "flex";
        subBanner.textContent = "Ошибка загрузки подсистем: " + entries.map(([k, v]) => `${k}: ${v}`).join(" | ");
      } else {
        subBanner.style.display = "none";
      }
    }
    const agyBanner = document.getElementById("agyCliBanner");
    if (agyBanner) {
      if (statusData && statusData.agyCliFound === false) {
        const cmd = statusData.agyCliInstallCmd || "irm https://antigravity.google/cli/install.ps1 | iex";
        agyBanner.style.display = "flex";
        agyBanner.innerHTML = `<span>${esc(t("agy_cli_missing"))} <code>${esc(cmd)}</code> → <code>agy login</code></span>`;
      } else {
        agyBanner.style.display = "none";
      }
    }
    const agEl = document.getElementById("cfgAutoGaming");
    if (agEl) agEl.checked = cfg.autoGamingMode !== false;
    const scPc = document.getElementById("scoutPcToggle");
    const scNews = document.getElementById("scoutNewsToggle");
    const scPush = document.getElementById("scoutPushToggle");
    const scIdle = document.getElementById("scoutIdleToggle");
    if (scIdle && typeof cfg.scoutIdleDelegationEnabled === "boolean") scIdle.checked = cfg.scoutIdleDelegationEnabled;
    const scScr = document.getElementById("scoutScreenshotsToggle");
    if (scPc && typeof cfg.scoutPcScanEnabled === "boolean") scPc.checked = cfg.scoutPcScanEnabled;
    if (scNews && typeof cfg.scoutNewsEnabled === "boolean") scNews.checked = cfg.scoutNewsEnabled;
    if (scPush && typeof cfg.scoutPushEnabled === "boolean") scPush.checked = cfg.scoutPushEnabled;
    if (scScr && typeof cfg.scoutScreenshotsEnabled === "boolean") scScr.checked = cfg.scoutScreenshotsEnabled;
    document.getElementById("cfgWake").checked = Boolean(cfg.wakeEnabled);
    document.getElementById("cfgAllowPc").checked = Boolean(cfg.allowPcCommands);
    document.getElementById("cfgAgyMode").value = cfg.agyMode || "accept-edits";
    document.getElementById("cfgDiveMode").value = cfg.agydiveMode || "auto";
    setModelChoices(cfg);
    document.getElementById("cfgPublicUrl").value = cfg.publicUrl || "";
    document.getElementById("cfgStt").value = cfg.sttEngine || "tinyasr";
    if (typeof updateSttModelWarning === "function") updateSttModelWarning();
    document.getElementById("cfgTts").value = cfg.ttsProvider || "silero";
    document.getElementById("cfgRate").value = cfg.voiceRate || "+0%";
    if (voices) {
      const vs = document.getElementById("cfgVoice");
      vs.innerHTML = "";
      voices.forEach((v) => {
        const opt = document.createElement("option");
        opt.value = v.id;
        opt.textContent = v.label;
        if (v.id === cfg.voiceName) opt.selected = true;
        vs.appendChild(opt);
      });
    }
    if (voiceHealth) {
      const txt = `STT: ${voiceHealth.sttReady ? "OK" : "OFF"} · TTS: ${voiceHealth.ttsReady ? "OK" : "OFF"}`;
      document.getElementById("sttBadge").textContent = txt;
      const kv = document.getElementById("kpiVoiceSub");
      if (kv) kv.textContent = txt;
    }
  }

  async function loadStatus() {
    applyTranslations();
    const res = await fetch("/api/status" + authQuery(), { headers: authHeaders() });
    if (!res.ok) return;
    statusData = await res.json();

    const hostSel = document.getElementById("hostSelect");
    hostSel.innerHTML = "";
    (statusData.ips || []).forEach((ip) => {
      const opt = document.createElement("option");
      opt.value = ip.address;
      opt.textContent = `${ip.address} (${ip.name})`;
      hostSel.appendChild(opt);
    });

    applyConfigToUi(statusData.config, statusData.availableVoices, statusData.voice);
    applyTranslations();
    updateIdentityBanner(statusData.identity);
    updatePresence(statusData.phones, statusData.pendingQueueCount);
    applyCommentatorToUi(statusData.commentator);
    renderTimers(statusData.timers || []);
    document.getElementById("apkHint").textContent = statusData.apkReady
      ? `${(statusData.apkSizeBytes / 1024 / 1024).toFixed(1)} MB`
      : t("apk_missing");
    const call = statusData.activeCall;
    if (call?.callId && call.state !== "ended") {
      currentCallId = call.callId;
      const ringing = call.state === "ringing";
      showCallBanner(t(ringing ? "call_incoming" : "call_active"), call.reason, ringing && isWebPhoneMode, !ringing);
    }
    connectWs();
    refreshQr().catch(() => showToast(t("err_prefix") + " QR", "err"));
  }

  let qrRequest = 0;
  window.refreshQr = async function () {
    const request = ++qrRequest;
    const host = document.getElementById("hostSelect").value || "";
    const res = await fetch("/api/qr" + authQuery(host ? { host } : {}), { headers: authHeaders() });
    if (!res.ok) return;
    const d = await res.json();
    if (request !== qrRequest) return;
    document.getElementById("downloadQrImg").src = d.downloadQr;
    document.getElementById("pairQrImg").src = d.pairQr;
    document.getElementById("apkLink").href = d.downloadUrl;
    lastBaseUrl = d.baseUrl || "";
    document.getElementById("pairManualText").textContent = `URL: ${d.baseUrl}\n${t("token_lbl")}: ${statusData?.pairingToken || ""}`;
  };

  function connectWs() {
    if (ws) {
      const old = ws;
      ws = null;
      old.onclose = null;
      try { old.close(); } catch (err) { console.warn("ws close failed:", err); }
    }
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const tok = urlToken || statusData?.pairingToken || "";
    const ctype = isWebPhoneMode ? "webphone" : "dashboard";
    const sock = new WebSocket(`${proto}//${location.host}/ws?token=${encodeURIComponent(tok)}&client=${ctype}&device=AgyHub`);
    ws = sock;

    const wf = document.getElementById("wsStatusFoot");
    sock.onopen = () => { if (wf) wf.textContent = t("ws_ok"); };

    sock.onmessage = (ev) => {
      let d;
      try { d = JSON.parse(ev.data); } catch { return; }
      if (d.type === "welcome") {
        streamBubble = null;
        document.getElementById("streamStatus").textContent = "";
        document.getElementById("chatBox").innerHTML = "";
        document.getElementById("scoutBox").replaceChildren();
        renderScout(d.scout || {});
        const sortedHist = (d.history || []).slice().sort((a, b) => (a.ts || 0) - (b.ts || 0));
        sortedHist.forEach((m) => appendMessage(m, { autoScroll: false }));
        const scoutBox = document.getElementById("scoutBox");
        if (scoutBox) {
          scoutBox.scrollTop = scoutBox.scrollHeight;
          scoutInitialScrollDone = document.getElementById("tab-scout")?.classList.contains("active") || false;
          requestAnimationFrame(() => { scrollScoutToBottom(); updateScoutJumpBtn(); });
        }
        const mainBox = document.getElementById("chatBox");
        if (mainBox) mainBox.scrollTop = mainBox.scrollHeight;
        renderCallHistory(d.calls || []);
        renderTimers(d.timers || []);
        if (d.identity) updateIdentityBanner(d.identity);
        if (d.serverInfo) applyConfigToUi(d.serverInfo, d.serverInfo.availableVoices);
        if (d.commentator) applyCommentatorToUi(d.commentator);
      } else if (d.type === "commentator_updated") {
        applyCommentatorToUi(d.commentator);
      } else if (d.type === "prompt_config_updated") {
        loadPromptConfig();
      } else if (d.type === "agydive_timelapse") {
        renderTimelapsePreview(d);
        pushTimeline("diveStepsList", t("tl_ready"), `${d.steps || 0} · ${d.durationS || 0}s`);
      } else if (d.type === "presence") {
        if (statusData) statusData.phones = d.phones;
        updatePresence(d.phones, d.pendingQueueCount);
        if (d.identity) updateIdentityBanner(d.identity);
      } else if (d.type === "identity_updated") {
        if (statusData) statusData.identity = d.identity;
        updateIdentityBanner(d.identity);
        const actor = String(d.identity?.actor || "");
        const kind = actor === "nevada" && d.identity?.silent ? "qt" : "";
        pushTimeline("overviewTimeline", d.identity?.chain_label || actor || "", d.identity?.task || "", kind);
      } else if (d.type === "settings_updated") {
        applyConfigToUi(d.settings || d.serverInfo, d.serverInfo?.availableVoices);
        if (d.modules || d.settings?.modules) applyModulesUi(d.modules || d.settings.modules);
        if (Array.isArray(d.settings?.disabledMcpTools)) {
          _modState.disabledMcpTools = d.settings.disabledMcpTools;
          updateModuleStats();
          renderMcpTools();
        }
      } else if (d.type === "scout_status") {
        renderScout(d);
        if (d.messages) {
          const sBox = document.getElementById("scoutBox");
          const prevScrollTop = sBox ? sBox.scrollTop : 0;
          const prevScrollHeight = sBox ? sBox.scrollHeight : 0;
          const stick = !scoutInitialScrollDone || isScoutNearBottom(sBox);
          sBox.replaceChildren();
          d.messages.slice().sort((a, b) => (a.ts || 0) - (b.ts || 0)).forEach((m) => appendMessage(m, { autoScroll: false }));
          if (stick) {
            scrollScoutToBottom();
          } else if (sBox) {
            const delta = sBox.scrollHeight - prevScrollHeight;
            sBox.scrollTop = Math.max(0, prevScrollTop + (delta > 0 ? delta : 0));
          }
          updateScoutJumpBtn();
        }
      } else if (d.type === "scout_message_updated" && d.message) {
        appendMessage(d.message, { autoScroll: false });
      } else if (d.type === "scout_log" && d.entry) {
        if (!scoutLogs.some((e) => e.id === d.entry.id)) {
          scoutLogs.push(d.entry);
          if (scoutLogs.length > 300) scoutLogs.splice(0, scoutLogs.length - 300);
          renderScoutLog();
        }
      } else if (d.type === "scout_error") {
        showToast(d.message, "err");
      } else if (d.type === "push_notification") {
        const title = String(d.title || "Project AGY");
        const body = String(d.message || "");
        showToast(`${title} · ${body.slice(0, 100)}`, d.urgent ? "err" : "");
        if ("Notification" in window && Notification.permission === "granted") {
          try {
            const n = new Notification(title, { body: body.slice(0, 220), tag: d.actor || "agy" });
            n.onclick = () => { try { window.focus(); } catch (err) { console.warn("window.focus failed:", err); } if (d.actor === "agyscout") window.switchTab("scout"); n.close(); };
          } catch (err) { console.warn("push Notification failed:", err); }
        }
      } else if (d.type === "history_cleared") {
        document.getElementById("scoutBox").replaceChildren();
        scoutInitialScrollDone = false;
        updateScoutJumpBtn();
        document.getElementById("scoutUnread").hidden = true;
        document.getElementById("scoutUnread").textContent = "";
        scoutLogs = [];
        renderScoutLog();
        scoutInfo = { ...scoutInfo, delegations: [], topics: [] };
        updateScoutPendingBadge(scoutInfo);
        const box = document.getElementById("chatBox");
        if (box) box.innerHTML = "";
        callRows = [];
        const ch = document.getElementById("callHistoryList");
        if (ch) ch.innerHTML = "";
      } else if (d.type === "timers_updated") {
        renderTimers(d.timers || []);
      } else if (d.type === "tunnel_updated") {
        renderTunnel(d.tunnel);
        refreshQr();
      } else if (d.type === "pending_queue_updated") {
        lastQueueCount = d.count ?? 0;
        updateQueueTimersKpi();
      } else if (d.type === "chat_message" && d.message?.actor === "agyscout") {
        appendMessage(d.message);
        if (d.message.role === "agent") {
          maybeFireScoutWebPush(d.message);
          if (!document.getElementById("tab-scout").classList.contains("active")) {
            const badge = document.getElementById("scoutUnread");
            badge.hidden = false;
            badge.textContent = String(Number(badge.textContent) + 1);
            showToast("AgyScout · " + d.message.text.slice(0, 100));
          }
        }
      } else if (d.type === "chat_message") {
        if (streamBubble) { streamBubble.remove(); streamBubble = null; }
        document.getElementById("streamStatus").textContent = "";
        appendMessage(d.message);
      } else if (d.type === "chat_stream_start" || d.type === "chat_status") {
        document.getElementById("streamStatus").textContent = d.status || "";
      } else if (d.type === "chat_delta") {
        const box = document.getElementById("chatBox");
        if (!streamBubble) {
          streamBubble = document.createElement("div");
          streamBubble.className = "msg agent";
          streamBubble.dataset.streamText = "";
          box.appendChild(streamBubble);
        }
        const nextText = d.fullText !== undefined ? String(d.fullText) : (streamBubble.dataset.streamText || "") + String(d.delta || "");
        streamBubble.dataset.streamText = nextText;
        streamBubble.textContent = nextText;
        box.scrollTop = box.scrollHeight;
      } else if (d.type === "chat_stream_end") {
        if (streamBubble) { streamBubble.remove(); streamBubble = null; }
        document.getElementById("streamStatus").textContent = "";
      } else if (d.type === "agydive_step") {
        pushTimeline("diveStepsList", d.action || "step", d.say || d.summary || "");
        pushTimeline("overviewTimeline", "AgyDive", d.say || d.action || "");
        if (d.screenshot_b64 || d.screenshotBase64) {
          document.getElementById("liveScreen").src = `data:image/jpeg;base64,${d.screenshot_b64 || d.screenshotBase64}`;
        }
      } else if (d.type === "incoming_call" || d.type === "call_ringing") {
        const sameRinging = currentCallId === d.callId && document.getElementById("acceptWebBtn")?.style.display === "inline-flex";
        currentCallId = d.callId;
        const showAccept = d.type === "incoming_call" || (isWebPhoneMode && sameRinging);
        showCallBanner(`${t("call_incoming")} (${(d.actor || "antigravity").toUpperCase()})`, d.reason || d.openingMessage, showAccept, false);
      } else if (d.type === "call_connected") {
        currentCallId = d.callId;
        showCallBanner(`${t("call_active")} (${(d.actor || "antigravity").toUpperCase()})`, t("call_listen_hint"), false, true);
      } else if (d.type === "call_status") {
        document.getElementById("callBannerSub").textContent = d.status || "";
      } else if (d.type === "call_audio") {
        playCallAudio(d);
      } else if (d.type === "call_history_updated" && d.call) {
        renderCallHistory([...callRows.filter(c => c.callId !== d.call.callId), d.call].slice(-15));
      } else if (d.type === "call_ended") {
        currentCallId = null;
        try { audioEl.pause(); audioEl.onended = null; audioEl.onerror = null; } catch (err) { console.warn("audio stop failed:", err); }
        try { if ("speechSynthesis" in window) speechSynthesis.cancel(); } catch (err) { console.warn("speechSynthesis.cancel failed:", err); }
        try { if (recognition) recognition.stop(); } catch (err) { console.warn("recognition.stop failed:", err); }
        document.getElementById("callBanner").classList.remove("visible");
      } else if (d.type === "ping") {
        ws.send(JSON.stringify({ type: "pong" }));
      }
    };
    sock.onclose = () => {
      if (wf) wf.textContent = t("ws_off");
      if (ws === sock) setTimeout(connectWs, 3000);
    };
  }

  function showCallBanner(title, sub, showAccept, showSpeak) {
    document.getElementById("callBannerTitle").textContent = title;
    document.getElementById("callBannerSub").textContent = sub || "";
    document.getElementById("acceptWebBtn").style.display = showAccept ? "inline-flex" : "none";
    document.getElementById("speakWebBtn").style.display = showSpeak ? "inline-flex" : "none";
    document.getElementById("interruptWebBtn").style.display = showSpeak ? "inline-flex" : "none";
    document.getElementById("callBanner").classList.add("visible");
  }

  function playCallAudio(d) {
    currentCallId = d.callId;
    document.getElementById("callBannerSub").textContent = d.text || "";
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      if (ws && ws.readyState === 1) {
        ws.send(JSON.stringify({ type: "call_audio_done", callId: d.callId, utteranceId: d.utteranceId }));
      }
      if (d.expectReply) triggerWebListen();
    };
    if (d.audioBase64) {
      const mime = (d.mimeType && String(d.mimeType).includes("/")) ? d.mimeType : "audio/wav";
      audioEl.src = `data:${mime};base64,${d.audioBase64}`;
      audioEl.onended = finish;
      audioEl.onerror = finish;
      audioEl.play().catch(finish);
    } else if ("speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance(d.text);
      u.lang = uiLang === "en" ? "en-US" : "ru-RU";
      u.onend = finish;
      speechSynthesis.speak(u);
    } else {
      setTimeout(finish, 800);
    }
  }

  window.setMode = async function (mode) {
    await fetch("/api/mode" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ mode }),
    });
    updateModeActiveCards(mode);
    if (mode === "nevada_silent" || mode === "agydive" || mode === "antigravity") {
      document.getElementById("chatTarget").value = mode;
    }
  };

  window.quickToggle = async function () {
    await fetch("/api/config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        nevadaSilent: document.getElementById("cfgSilent").checked,
        gamingMode: document.getElementById("cfgGaming").checked,
        autoGamingMode: document.getElementById("cfgAutoGaming")?.checked !== false,
        wakeEnabled: document.getElementById("cfgWake").checked,
      }),
    });
    showToast(t("saved_ok"), "ok");
  };

  window.saveSettings = async function () {
    const savedName = (document.getElementById("cfgAssistantName")?.value || "Nevada").trim() || "Nevada";
    const response = await fetch("/api/config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        nevadaSilent: document.getElementById("cfgSilent").checked,
        gamingMode: document.getElementById("cfgGaming").checked,
        autoGamingMode: document.getElementById("cfgAutoGaming")?.checked !== false,
        wakeEnabled: document.getElementById("cfgWake").checked,
        allowPcCommands: document.getElementById("cfgAllowPc").checked,
        agyMode: document.getElementById("cfgAgyMode").value,
        agydiveMode: document.getElementById("cfgDiveMode").value,
        ...modelChoices,
        publicUrl: document.getElementById("cfgPublicUrl").value,
        sttEngine: document.getElementById("cfgStt").value,
        ttsProvider: document.getElementById("cfgTts").value,
        voiceName: document.getElementById("cfgVoice").value,
        voiceRate: document.getElementById("cfgRate").value,
        theme: document.getElementById("cfgTheme")?.value || "agy",
        reducedEffects: Boolean(document.getElementById("cfgReducedEffects")?.checked),
        enableDenoiser: (document.getElementById("cfgDenoiser")?.value || "true") === "true",
        assistantName: savedName,
        uiLanguage: uiLang,
      }),
    });
    if (!response.ok) return showToast(t("err_prefix") + " " + response.status, "err");
    editedSettings.clear();
    applyAssistantNameUi(savedName);
    document.getElementById("ttsTestStatus").textContent = t("saved_ok");
    showToast(t("saved_ok"), "ok");
  };

  window.testTts = async function () {
    const st = document.getElementById("ttsTestStatus");
    st.textContent = t("synthesizing");
    const res = await fetch("/api/tts/test" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        text: document.getElementById("ttsTestInput").value,
        voiceName: document.getElementById("cfgVoice").value,
        voiceRate: document.getElementById("cfgRate").value,
        ttsProvider: document.getElementById("cfgTts").value,
        returnAudio: true,
      }),
    });
    const d = await res.json();
    if (d.ok && d.audioBase64) {
      const mime = (d.mimeType && String(d.mimeType).includes("/")) ? d.mimeType : "audio/wav";
      st.textContent = `OK (${d.ttsProvider || mime}): ${d.elapsedMs} ms`;
      audioEl.src = `data:${mime};base64,${d.audioBase64}`;
      audioEl.play().catch(() => {});
    } else {
      st.textContent = `${t("err_prefix")}: ${d.error || "—"}`;
      showToast(`${t("err_prefix")}: ${d.error || "TTS"}`, "err");
    }
  };

  window.sendChat = function () {
    const inp = document.getElementById("chatInput");
    const text = inp.value.trim();
    if (!text || !ws || ws.readyState !== 1) return;
    ws.send(JSON.stringify({ type: "chat_send", text, target: document.getElementById("chatTarget").value }));
    inp.value = "";
  };

  window.newConversation = function () {
    if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "new_conversation" }));
  };

  window.clearHistory = async function () {
    if (!confirm(t("clear_confirm"))) return;
    const res = await fetch("/api/history/clear" + authQuery(), { method: "POST", headers: authHeaders() });
    if (res.ok) {
      document.getElementById("chatBox").innerHTML = "";
      document.getElementById("callHistoryList").innerHTML = "";
      showToast(t("history_cleared"), "ok");
    } else {
      showToast(t("err_prefix"), "err");
    }
  };

  window.startWebCall = function () {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "call_start", target: document.getElementById("chatTarget").value }));
    }
  };

  window.acceptWebCall = function () {
    if (ws && currentCallId) ws.send(JSON.stringify({ type: "call_accept", callId: currentCallId }));
  };

  window.interruptWebCall = function () {
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    try { audioEl.pause(); } catch (err) { console.warn("audio pause failed:", err); }
    if (ws && currentCallId) ws.send(JSON.stringify({ type: "call_interrupt", callId: currentCallId }));
    triggerWebListen();
  };

  window.hangupCall = function () {
    try { audioEl.pause(); } catch (err) { console.warn("audio pause failed:", err); }
    if (ws && ws.readyState === 1 && currentCallId) ws.send(JSON.stringify({ type: "call_end", callId: currentCallId }));
    fetch("/api/agent/hangup" + authQuery(), { method: "POST", headers: authHeaders() }).catch(() => {});
  };

  window.triggerWebListen = function () {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      const m = prompt(t("mic_prompt"));
      if (m && ws) ws.send(JSON.stringify({ type: "call_speech", callId: currentCallId, text: m }));
      return;
    }
    if (recognition) try { recognition.stop(); } catch (err) { console.warn("recognition stop failed:", err); }
    recognition = new SR();
    recognition.lang = uiLang === "en" ? "en-US" : "ru-RU";
    recognition.onresult = (e) => {
      const txt = e.results[0][0].transcript;
      if (txt && ws) {
        ws.send(JSON.stringify({ type: "call_speech", callId: currentCallId, text: txt }));
        document.getElementById("callBannerSub").textContent = t("voice_sent");
      }
    };
    recognition.onerror = (e) => {
      document.getElementById("callBannerSub").textContent = `${t("err_prefix")}: ${e.error || "mic"}`;
    };
    try { recognition.start(); } catch (err) { console.warn("recognition start failed:", err); }
  };

  window.testCallPhone = async function () {
    const res = await fetch("/api/agent/call" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        reason: "AgyHub",
        openingMessage: document.getElementById("agentTestText").value.trim(),
        actor: document.getElementById("agentTestActor").value,
        continueConversation: true,
        queueIfOffline: true,
      }),
    });
    const d = await res.json();
    pushTimeline("overviewTimeline", "Call", d.status || d.message || "", "phone");
    showToast(d.status || d.message || "Call", d.ok === false ? "err" : "ok");
  };

  window.testMessagePhone = async function () {
    if (!document.getElementById("agentTestText").value.trim()) return showToast(t("err_prefix"), "err");
    const res = await fetch("/api/agent/message" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        text: document.getElementById("agentTestText").value.trim(),
        actor: document.getElementById("agentTestActor").value,
        urgent: true,
      }),
    });
    const d = await res.json();
    if (!res.ok || d.ok === false || d.error) return showToast(d.error || t("err_prefix"), "err");
    const msg = d.queued ? t("queued_offline") : t("delivered");
    pushTimeline("overviewTimeline", "Message", msg, "phone");
    showToast(msg, "ok");
  };

  window.previewVoice = async function () {
    const inp = document.getElementById("ttsTestInput");
    const prev = inp.value;
    inp.value = `${t("default_test_phrase")} (${document.getElementById("cfgVoice").value})`;
    const preview = inp.value;
    try { await window.testTts(); } finally { if (inp.value === preview) inp.value = prev; }
  };

  window.copyLanUrl = async function () {
    const url = lastBaseUrl || location.origin;
    try {
      await navigator.clipboard.writeText(url);
      pushTimeline("overviewTimeline", t("copied"), url);
      showToast(t("copied"), "ok");
    } catch {
      prompt("URL:", url);
    }
  };

  window.panicStop = async function () {
    const response = await fetch("/api/panic-stop" + authQuery(), { method: "POST", headers: authHeaders() }).catch(() => null);
    if (!response?.ok) return showToast(t("err_prefix"), "err");
    pushTimeline("overviewTimeline", t("stopped"));
    showToast(t("stopped"), "err");
  };

  window.runDive = async function () {
    const goal = document.getElementById("diveGoal").value.trim();
    if (!goal) return;
    pushTimeline("diveStepsList", "AgyDive", goal);
    const res = await fetch("/api/agydive/run" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        goal,
        mode: document.getElementById("diveRunMode").value,
        silent: document.getElementById("diveSilent").checked,
        wait: false,
      }),
    });
    const d = await res.json();
    if (!d.ok) {
      pushTimeline("diveStepsList", t("err_prefix"), d.error || "failed");
      showToast(d.error || t("err_prefix"), "err");
    }
  };

  window.cancelDive = async function () {
    await fetch("/api/agydive/cancel" + authQuery(), { method: "POST", headers: authHeaders() });
    showToast(t("stopped"));
  };

  window.refreshScreenshot = function () {
    document.getElementById("liveScreen").src = `/api/screenshot${authQuery({ max_edge: "1280", quality: "68", t: Date.now() })}`;
  };

  window.refreshHealth = async function () {
    const res = await fetch("/health");
    document.getElementById("healthJson").textContent = JSON.stringify(await res.json(), null, 2);
  };

  window.loadTimers = async function () {
    const res = await fetch("/api/timers" + authQuery(), { headers: authHeaders() });
    if (res.ok) renderTimers((await res.json()).timers || []);
  };

  window.createTimer = async function () {
    const seconds = document.getElementById("timerSec");
    if (!seconds.reportValidity() || !seconds.value) return;
    const created = await fetch("/api/timers" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        label: document.getElementById("timerLabel").value.trim() || t("sec_timers"),
        seconds: Number(document.getElementById("timerSec").value) || 60,
        callOnDone: document.getElementById("timerCall").checked,
      }),
    });
    if (!created.ok) return showToast(t("err_prefix"), "err");
    loadTimers();
    showToast(t("saved_ok"), "ok");
  };

  window.deleteTimer = async function (id) {
    await fetch(`/api/timers/${encodeURIComponent(id)}` + authQuery(), { method: "DELETE", headers: authHeaders() });
    loadTimers();
  };

  window.loadLogs = async function () {
    const res = await fetch("/api/logs" + authQuery({ lines: "120" }), { headers: authHeaders() });
    if (res.ok) {
      const d = await res.json();
      document.getElementById("logsTail").textContent = (d.lines || []).join("\n") || t("logs_empty");
    }
  };

  function applyCommentatorToUi(st) {
    const el = document.getElementById("cfgCommentator");
    if (el && st) el.checked = Boolean(st.enabled);
  }

  window.toggleCommentator = async function () {
    const el = document.getElementById("cfgCommentator");
    if (!el) return;
    const res = await fetch("/api/commentator" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ enabled: el.checked, interval_s: 15 }),
    });
    if (res.ok) {
      const d = await res.json();
      applyCommentatorToUi(d.commentator);
      const txt = el.checked ? t("comm_on") : t("comm_off");
      pushTimeline("overviewTimeline", t("tgl_commentator"), txt);
      showToast(`${t("tgl_commentator")}: ${txt}`, "ok");
    } else {
      el.checked = !el.checked;
    }
  };

  function renderTimelapsePreview(item) {
    const wrap = document.getElementById("latestTimelapseWrap");
    if (!wrap || !item || !item.url) return;
    const u = esc(withTokenUrl(item.url));
    wrap.innerHTML = String(item.mediaType || "").includes("gif") || String(item.url).toLowerCase().endsWith(".gif")
      ? `<img src="${u}" alt="timelapse" style="max-width:100%;border-radius:10px" />`
      : `<video controls muted playsinline preload="metadata" src="${u}" style="max-width:100%;border-radius:10px"></video>`;
  }

  window.loadTimelapses = async function () {
    const res = await fetch("/api/timelapses" + authQuery(), { headers: authHeaders() });
    if (!res.ok) return;
    const d = await res.json();
    if ((d.timelapses || []).length > 0) renderTimelapsePreview(d.timelapses[0]);
  };

  function renderVocab(v) {
    const sum = document.getElementById("vocabSummary");
    const list = document.getElementById("vocabList");
    if (!sum || !list || !v) return;
    const hot = v.hotwords || [];
    const corr = v.corrections || {};
    const wakes = v.wake_aliases || [];
    sum.textContent = t("vocab_counts", hot.length, Object.keys(corr).length, wakes.length);
    list.innerHTML = "";
    function addRow(html, onDel) {
      const div = document.createElement("div");
      div.className = "tl-item";
      const info = document.createElement("div");
      info.innerHTML = html;
      const btn = document.createElement("button");
      btn.className = "btn danger small-btn";
      btn.type = "button";
      btn.textContent = "✕";
      btn.onclick = onDel;
      div.appendChild(info);
      div.appendChild(btn);
      list.appendChild(div);
    }
    hot.forEach((w) => addRow(`<strong>${esc(w)}</strong> <span class="muted small">word</span>`, () => window.vocabOp("remove_word", { word: w })));
    wakes.forEach((a) => addRow(`<strong>${esc(a)}</strong> <span class="muted small">alias</span>`, () => window.vocabOp("remove_wake", { alias: a })));
    Object.entries(corr).forEach(([wrong, right]) => addRow(`<strong>${esc(wrong)}</strong> → ${esc(right)}`, () => window.vocabOp("remove_correction", { wrong })));
  }

  window.loadVocab = async function () {
    const res = await fetch("/api/vocab" + authQuery(), { headers: authHeaders() });
    if (res.ok) renderVocab(await res.json());
  };

  window.vocabOp = async function (op, extra = {}) {
    const res = await fetch("/api/vocab" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ op, ...extra }),
    });
    if (res.ok) {
      const d = await res.json();
      renderVocab(d.vocab || d);
      return true;
    }
    showToast(t("err_prefix"), "err");
    return false;
  };

  window.vocabAddWord = async function () {
    const inp = document.getElementById("vocabWord");
    if (!inp.value.trim()) return;
    if (!await window.vocabOp("add_word", { word: inp.value.trim() })) return;
    inp.value = "";
  };

  window.vocabAddWake = async function () {
    const inp = document.getElementById("vocabWake");
    if (!inp.value.trim()) return;
    if (!await window.vocabOp("add_wake", { alias: inp.value.trim() })) return;
    inp.value = "";
  };

  window.vocabLearnCorrection = async function () {
    const w = document.getElementById("vocabWrong");
    const r = document.getElementById("vocabRight");
    if (!w.value.trim() || !r.value.trim()) return;
    if (!await window.vocabOp("learn_correction", { wrong: w.value.trim(), right: r.value.trim() })) return;
    w.value = "";
    r.value = "";
  };

  function renderTunnel(st) {
    const txt = document.getElementById("tunnelStatusText");
    const onBtn = document.getElementById("tunnelStartBtn");
    const offBtn = document.getElementById("tunnelStopBtn");
    if (!txt || !st) return;
    if (st.running && st.url) {
      txt.textContent = st.url;
      if (onBtn) onBtn.style.display = "none";
      if (offBtn) offBtn.style.display = "inline-flex";
    } else if (st.state === "downloading") {
      txt.textContent = t("tunnel_downloading");
      if (onBtn) onBtn.style.display = "none";
      if (offBtn) offBtn.style.display = "inline-flex";
    } else if (st.state === "starting") {
      txt.textContent = t("tunnel_starting");
      if (onBtn) onBtn.style.display = "none";
      if (offBtn) offBtn.style.display = "inline-flex";
    } else if (st.state === "error") {
      txt.textContent = `${t("err_prefix")}: ${st.error || ""}`;
      if (onBtn) onBtn.style.display = "inline-flex";
      if (offBtn) offBtn.style.display = "none";
    } else {
      txt.textContent = t("tunnel_off");
      if (onBtn) onBtn.style.display = "inline-flex";
      if (offBtn) offBtn.style.display = "none";
    }
  }

  window.loadTunnel = async function () {
    const res = await fetch("/api/tunnel" + authQuery(), { headers: authHeaders() });
    if (res.ok) renderTunnel(await res.json());
  };

  let _tunnelPollId = null;
  let _modelsPollId = null;

  window.startTunnel = async function () {
    await fetch("/api/tunnel/start" + authQuery(), { method: "POST", headers: authHeaders() });
    loadTunnel();
    if (_tunnelPollId) clearInterval(_tunnelPollId);
    _tunnelPollId = setInterval(async () => {
      const res = await fetch("/api/tunnel" + authQuery(), { headers: authHeaders() });
      if (!res.ok) { clearInterval(_tunnelPollId); _tunnelPollId = null; return; }
      const st = await res.json();
      renderTunnel(st);
      if (st.running || st.state === "error" || st.state === "stopped") {
        clearInterval(_tunnelPollId);
        _tunnelPollId = null;
        if (st.running) refreshQr();
      }
    }, 1500);
  };

  window.stopTunnel = async function () {
    if (_tunnelPollId) { clearInterval(_tunnelPollId); _tunnelPollId = null; }
    await fetch("/api/tunnel/stop" + authQuery(), { method: "POST", headers: authHeaders() });
    loadTunnel();
    refreshQr();
  };

  let _lastModelsData = null;

  function _modDisplayName(k) {
    return ({ agyDive: "AgyDive", agyPhone: "AgyPhone", agyQuickTask: "AgyQuickTask", agyConsole: "AgyConsole", agyScout: "AgyScout" })[k] || k;
  }

  function updateVoiceModelWarning() {
    const warn = document.getElementById("voiceModelWarn");
    const sel = document.getElementById("cfgVoice");
    if (!warn || !sel || !_lastModelsData) return;
    if (!sel._agyWarnHooked) {
      sel._agyWarnHooked = true;
      sel.addEventListener("change", updateVoiceModelWarning);
    }
    const voice = String(sel.value || "");
    const needId = (_lastModelsData.voiceToModel || {})[voice];
    if (!needId) { warn.style.display = "none"; return; }
    const item = (_lastModelsData.items || []).find((x) => x.id === needId);
    if (!item || item.installed) { warn.style.display = "none"; return; }
    warn.style.display = "";
    warn.innerHTML = `${esc(t("voice_mdl_missing"))} <strong>${esc(needId)}</strong> ` +
      `<button class="btn ghost small-btn" type="button" style="margin-left:6px" onclick="downloadModels('${esc(needId)}')">${esc(t("mdl_dl"))}</button>`;
  }

  function updateSttModelWarning() {
    const warn = document.getElementById("sttModelWarn");
    const sel = document.getElementById("cfgStt");
    if (!warn || !sel || !_lastModelsData) return;
    if (!sel._agyWarnHooked) {
      sel._agyWarnHooked = true;
      sel.addEventListener("change", updateSttModelWarning);
    }
    const eng = String(sel.value || "");
    const needId = (_lastModelsData.sttEngineToModel || {})[eng];
    if (!needId) { warn.style.display = "none"; return; }
    const item = (_lastModelsData.items || []).find((x) => x.id === needId);
    if (!item || item.installed) { warn.style.display = "none"; return; }
    warn.style.display = "";
    warn.innerHTML = `${esc(t("stt_mdl_missing"))} <strong>${esc(needId)}</strong> ` +
      `<button class="btn ghost small-btn" type="button" style="margin-left:6px" onclick="downloadModels('${esc(needId)}')">${esc(t("mdl_dl"))}</button>`;
  }

  function _renderModelCard(it) {
    const row = document.createElement("div");
    row.className = "tl-item";
    const used = Array.isArray(it.usedBy) ? it.usedBy : [];
    const depsHtml = used.map((mk) => {
      const active = _modState.modules[mk] !== false;
      const style = active
        ? "margin-left:4px;font-size:10px;opacity:.85"
        : "margin-left:4px;font-size:10px;border-color:rgba(245,158,11,.5);color:#fde68a";
      return `<span class="badge" style="${style}">${esc(_modDisplayName(mk))}${active ? "" : ` (${esc(t("mod_disabled_note"))})`}</span>`;
    }).join("");
    const anyActive = used.length === 0 || used.some((mk) => _modState.modules[mk] !== false);
    if (!anyActive) row.style.opacity = "0.55";
    const partHint = it.partialMb > 0 ? ` · ${esc(t("mdl_resume"))} ${it.partialMb} MB` : "";
    let right = "";
    if (it.installed) {
      right = `<span class="badge">${esc(t("mdl_ok"))}</span>`;
    } else if (it.state === "downloading" || it.state === "extracting") {
      right = `<span class="badge">${Math.round((it.progress || 0) * 100)}%</span>`;
    } else if (it.state === "error") {
      right = `<button class="btn ghost small-btn" type="button" style="border-color:rgba(230,28,29,.6)" onclick="downloadModels('${esc(it.id)}')">${esc(t("mdl_retry"))}</button>`;
    } else {
      right = `<button class="btn ghost small-btn" type="button" onclick="downloadModels('${esc(it.id)}')">${esc(t("mdl_dl"))}</button>`;
    }
    row.innerHTML = `<div><strong>${esc(it.label)}</strong>${depsHtml}` +
      `${it.error ? `<div class="muted small" style="color:#fca5a5">${esc(it.error)}${partHint}</div>` : (partHint ? `<div class="muted small">${partHint}</div>` : "")}</div>${right}`;
    return row;
  }

  function renderModels(d) {
    if (!d) return;
    _lastModelsData = d;
    const sttEl = document.getElementById("modelsSttList");
    const ttsEl = document.getElementById("modelsTtsList");
    const items = d.items || [];
    if (sttEl) {
      sttEl.innerHTML = "";
      items.filter((x) => x.category === "stt").forEach((it) => sttEl.appendChild(_renderModelCard(it)));
    }
    if (ttsEl) {
      ttsEl.innerHTML = "";
      items.filter((x) => x.category !== "stt").forEach((it) => ttsEl.appendChild(_renderModelCard(it)));
    }
    updateVoiceModelWarning();
    updateSttModelWarning();
  }

  window.loadModels = async function () {
    const res = await fetch("/api/models" + authQuery(), { headers: authHeaders() });
    if (res.ok) {
      const data = await res.json();
      renderModels(data);
      if ((data.items || []).some(x => ["downloading","extracting"].includes(x.state))) pollModels();
    }
  };

  window.downloadModels = async function (id) {
    const res = await fetch("/api/models/download" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ id }),
    });
    if (res.ok) renderModels((await res.json()).status);
    pollModels();
  };

  function pollModels() {
    if (_modelsPollId) clearInterval(_modelsPollId);
    _modelsPollId = setInterval(async () => {
      const r = await fetch("/api/models" + authQuery(), { headers: authHeaders() });
      if (!r.ok) { clearInterval(_modelsPollId); _modelsPollId = null; return; }
      const d = await r.json();
      renderModels(d);
      if (!(d.items || []).some((x) => x.state === "downloading" || x.state === "extracting")) {
        clearInterval(_modelsPollId);
        _modelsPollId = null;
      }
    }, 1200);
  };

  // -------- Modules & MCP Toggles --------
  function updateModuleStats() {
    const keys = ["agyDive", "agyPhone", "agyQuickTask", "agyConsole", "agyScout"];
    const modOn = keys.filter((k) => _modState.modules[k] !== false).length;
    const totalTools = (_modState.mcpTools || []).length || 52;
    const disSet = new Set(_modState.disabledMcpTools || []);
    const toolsOn = _modState.mcpTools?.length
      ? _modState.mcpTools.filter((x) => {
          const reqMod = x.requiredModule || null;
          const modOff = reqMod && _modState.modules[reqMod] === false;
          return !disSet.has(x.name) && !modOff;
        }).length
      : Math.max(0, totalTools - disSet.size);

    const setTxt = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    setTxt("navModBadge", `${modOn}/${keys.length}`);
    setTxt("kpiModsVal", `${modOn} / ${keys.length}`);
    setTxt("modCountBadge", `${modOn} / ${keys.length}`);
    setTxt("kpiMcpVal", `${toolsOn} / ${totalTools}`);
    setTxt("mcpCountBadge", `${toolsOn} / ${totalTools} MCP`);
    setTxt("mcpSubHint", `${toolsOn} / ${totalTools}`);
    const mb = document.getElementById("kpiModsBar");
    if (mb) mb.style.width = `${Math.round((modOn / keys.length) * 100)}%`;
    const tb = document.getElementById("kpiMcpBar");
    if (tb) tb.style.width = `${totalTools ? Math.round((toolsOn / totalTools) * 100) : 0}%`;
  }

  function syncSelectTargetOptions(selId, showDive, showQt) {
    const sel = document.getElementById(selId);
    if (!sel) return;
    Array.from(sel.options).forEach((opt) => {
      if (opt.value === "agydive") { opt.hidden = !showDive; opt.disabled = !showDive; }
      if (opt.value === "nevada_silent") { opt.hidden = !showQt; opt.disabled = !showQt; }
    });
    if ((sel.value === "agydive" && !showDive) || (sel.value === "nevada_silent" && !showQt)) {
      sel.value = "antigravity";
    }
  }

  function applyModulesUi(mods) {
    if (!mods) return;
    _modState.modules = { ..._modState.modules, ...mods };
    const scout = Boolean(_modState.modules.agyScout);
    document.querySelector('[data-tab="scout"]').style.display = scout ? "" : "none";
    if (!scout && document.getElementById("tab-scout").classList.contains("active")) window.switchTab("overview");
    const showDive = _modState.modules.agyDive !== false;
    const showQt = _modState.modules.agyQuickTask !== false;
    const showPhone = _modState.modules.agyPhone !== false;

    document.querySelectorAll('[data-tab="agydive"], [data-mode="agydive"]').forEach((el) => {
      el.style.display = showDive ? "" : "none";
    });
    document.querySelectorAll('[data-mode="nevada_silent"]').forEach((el) => {
      el.style.display = showQt ? "" : "none";
    });
    syncSelectTargetOptions("chatTarget", showDive, showQt);
    syncSelectTargetOptions("agentTestActor", showDive, showQt);

    const activeDiveTab = document.querySelector('.tab[data-tab="agydive"]')?.classList.contains("active");
    if (!showDive && activeDiveTab) window.switchTab("overview");

    const pausedBanner = document.getElementById("phonePausedBanner");
    if (pausedBanner) pausedBanner.style.display = showPhone ? "none" : "flex";

    updateModuleStats();
    updatePresence(statusData?.phones || [], lastQueueCount);
    renderModulesGrid();
    renderMcpTools();
    if (_lastModelsData) renderModels(_lastModelsData);
  }

  function renderModulesGrid() {
    const el = document.getElementById("modulesGrid");
    if (!el) return;
    const defs = [
      ["agyDive", "AgyDive", t("mod_agydive_desc")],
      ["agyPhone", "AgyPhone", t("mod_agyphone_desc")],
      ["agyQuickTask", "AgyQuickTask", t("mod_agyqt_desc")],
      ["agyConsole", "AgyConsole", t("mod_agyconsole_desc")],
      ["agyScout", "AgyScout", t("scout_desc")],
    ];
    el.innerHTML = defs.map(([k, title, desc]) => {
      const on = _modState.modules[k] !== false;
      const hint = k === "agyScout" ? esc(t("scout_privacy")) : "";
      return `<label class="mod-card${on ? " enabled" : ""}"${hint ? ` title="${hint}"` : ""}>` +
        `<span class="mod-icon" aria-hidden="true">${MOD_ICONS[k] || ""}</span>` +
        `<span class="mod-state">${esc(on ? t("mod_on") : t("mod_off"))}</span>` +
        `<input class="switch sm" type="checkbox" aria-label="${esc(title)}"` +
        `${hint ? ` aria-description="${hint}"` : ""} ${on ? "checked" : ""} onchange="toggleModule('${k}', this.checked)" />` +
        `<span class="mod-title-row"><strong>${esc(title)}</strong></span>` +
        `<span class="mod-desc">${esc(desc)}</span>` +
        `</label>`;
    }).join("");
  }

  window.renderMcpTools = function () {
    const el = document.getElementById("mcpToolsGrid");
    if (!el) return;
    const q = (document.getElementById("mcpSearch")?.value || "").trim().toLowerCase();
    const dis = new Set(_modState.disabledMcpTools || []);
    const filtered = (_modState.mcpTools || []).filter(
      (x) => !q || x.name.toLowerCase().includes(q) || x.group.toLowerCase().includes(q)
    );
    if (!filtered.length) {
      el.innerHTML = `<div class="muted small" style="padding:12px 0">${esc(t("empty_mcp"))}</div>`;
      return;
    }
    const groups = new Map();
    filtered.forEach((x) => {
      const g = x.group || "Other";
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(x);
    });
    el.innerHTML = Array.from(groups.entries()).map(([g, items]) => {
      const isEffOn = (i) => {
        const rm = i.requiredModule || null;
        return !dis.has(i.name) && !(rm && _modState.modules[rm] === false);
      };
      const onCount = items.filter(isEffOn).length;
      const cards = items.map((x) => {
        const reqMod = x.requiredModule || null;
        const blockedMod = reqMod && _modState.modules[reqMod] === false ? reqMod : null;
        const userOn = !dis.has(x.name);
        const effOn = userOn && !blockedMod;
        const lockChip = blockedMod
          ? ` <span class="badge" style="font-size:10px;border-color:rgba(245,158,11,.5);color:#fde68a">${esc(t("requires_mod"))}: ${esc(_modDisplayName(blockedMod))}</span>`
          : "";
        return `<label class="mcp-item${effOn ? "" : " disabled"}"${blockedMod ? ' style="opacity:.55"' : ""}>` +
          `<div><code title="${esc(x.name)}">${esc(x.name)}</code>${lockChip}</div>` +
          `<input class="switch sm" type="checkbox" ${effOn ? "checked" : ""} ${blockedMod ? "disabled" : ""} onchange="toggleMcpTool('${esc(x.name)}', this.checked)" />` +
          `</label>`;
      }).join("");
      return `<div>` +
        `<div class="mcp-group-head"><span>${esc(g)}</span><span>${onCount} / ${items.length}</span></div>` +
        `<div class="mcp-group-grid">${cards}</div>` +
        `</div>`;
    }).join("");
  };

  window.loadModules = async function () {
    const res = await fetch("/api/modules" + authQuery(), { headers: authHeaders() });
    if (!res.ok) return;
    const d = await res.json();
    _modState = d;
    applyModulesUi(d.modules);
    renderMcpTools();
  };

  window.toggleModule = async function (name, enabled) {
    const res = await fetch("/api/modules" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ modules: { [name]: !!enabled } }),
    });
    if (res.ok) {
      const d = await res.json();
      _modState.modules = d.modules;
      _modState.disabledMcpTools = d.disabledMcpTools;
      applyModulesUi(d.modules);
      showToast(`${name}: ${enabled ? t("mod_on") : t("mod_off")}`, enabled ? "ok" : "");
    }
  };

  window.toggleMcpTool = async function (name, enabled) {
    const dis = new Set(_modState.disabledMcpTools || []);
    if (enabled) dis.delete(name); else dis.add(name);
    const res = await fetch("/api/modules" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ disabledMcpTools: Array.from(dis) }),
    });
    if (res.ok) {
      const d = await res.json();
      _modState.disabledMcpTools = d.disabledMcpTools;
      updateModuleStats();
      renderMcpTools();
    }
  };

  window.setAllMcpTools = async function (enableAll) {
    const list = enableAll ? [] : (_modState.mcpTools || []).map((x) => x.name);
    const res = await fetch("/api/modules" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ disabledMcpTools: list }),
    });
    if (res.ok) {
      const d = await res.json();
      _modState.disabledMcpTools = d.disabledMcpTools;
      updateModuleStats();
      renderMcpTools();
      showToast(enableAll ? t("btn_all_on") : t("btn_all_off"), "ok");
    }
  };

  // -------- Modular System Prompt --------
  let _promptState = {
    promptEnabled: true,
    promptModules: {},
    promptSectionTexts: {},
    promptCustomText: "",
    sections: [],
    assembled: "",
  };
  const _openPromptEditors = new Set();

  function updatePromptBadge() {
    const secs = _promptState.sections || [];
    const onCount = secs.filter((s) => !s.blockedReason && _promptState.promptModules[s.id] !== false).length;
    const badge = document.getElementById("promptActiveBadge");
    if (badge) {
      badge.textContent = _promptState.promptEnabled ? `${onCount} / ${secs.length || 7}` : t("mod_off");
    }
  }

  function renderPromptSections() {
    const el = document.getElementById("promptSectionsList");
    if (!el) return;
    const master = document.getElementById("promptMasterToggle");
    if (master) master.checked = _promptState.promptEnabled !== false;
    const customEl = document.getElementById("promptCustomText");
    if (customEl && document.activeElement !== customEl) customEl.value = _promptState.promptCustomText || "";

    const secs = _promptState.sections || [];
    el.innerHTML = secs.map((s) => {
      const on = _promptState.promptModules[s.id] !== false;
      const title = uiLang === "en" ? s.titleEn : s.titleRu;
      const desc = uiLang === "en" ? s.descEn : s.descRu;
      const curText = (_promptState.promptSectionTexts[s.id] !== undefined) ? _promptState.promptSectionTexts[s.id] : s.text;
      const isCustom = Boolean(_promptState.promptSectionTexts[s.id] && _promptState.promptSectionTexts[s.id].trim() !== s.defaultText.trim());
      const open = _openPromptEditors.has(s.id);
      const blocked = s.blockedReason ? `<span class="badge" style="border-color:rgba(245,158,11,0.5);color:#fde68a">${esc(s.blockedReason)}</span>` : "";
      return `<div class="prompt-sec${on && _promptState.promptEnabled && !s.blockedReason ? " enabled" : " disabled"}">` +
        `<div class="prompt-sec-head">` +
          `<div class="prompt-sec-info">` +
            `<div class="prompt-sec-title"><strong>${esc(title)}</strong>${isCustom ? `<span class="badge">${esc(t("badge_custom"))}</span>` : ""}${blocked}</div>` +
            `<div class="prompt-sec-desc">${esc(desc)}</div>` +
          `</div>` +
          `<div class="row nowrap compact-row">` +
            `<button class="btn ghost small-btn" type="button" onclick="togglePromptEditor('${esc(s.id)}')">${esc(t("btn_edit_text"))}</button>` +
            `<input class="switch sm" type="checkbox" ${on ? "checked" : ""} onchange="togglePromptSection('${esc(s.id)}', this.checked)" />` +
          `</div>` +
        `</div>` +
        `<div class="prompt-sec-editor${open ? " open" : ""}" id="psec-ed-${esc(s.id)}">` +
          `<textarea oninput="onPromptSectionEdit('${esc(s.id)}', this.value)">${esc(curText)}</textarea>` +
          `<div class="row" style="justify-content:flex-end">` +
            `<button class="btn ghost small-btn" type="button" onclick="resetPromptSection('${esc(s.id)}')">${esc(t("btn_reset_sec"))}</button>` +
          `</div>` +
        `</div>` +
      `</div>`;
    }).join("");
    updatePromptBadge();
  }

  let customPromptEdited = false;
  const editedSections = new Map();
  window.loadPromptConfig = async function () {
    const res = await fetch("/api/prompt-config" + authQuery(), { headers: authHeaders() });
    if (!res.ok) return;
    const d = await res.json();
    _promptState = {
      promptEnabled: d.promptEnabled !== false,
      promptModules: { ...(d.promptModules || {}) },
      promptSectionTexts: { ...d.promptSectionTexts, ...Object.fromEntries(editedSections) },
      promptCustomText: customPromptEdited ? _promptState.promptCustomText : (d.promptCustomText || ""),
      sections: d.sections || [],
      assembled: d.assembled || "",
    };
    renderPromptSections();
    const prev = document.getElementById("promptPreviewBox");
    if (prev && prev.style.display !== "none") prev.textContent = _promptState.assembled || "—";
  };

  window.togglePromptEditor = function (sid) {
    if (_openPromptEditors.has(sid)) _openPromptEditors.delete(sid); else _openPromptEditors.add(sid);
    const box = document.getElementById(`psec-ed-${sid}`);
    if (box) box.classList.toggle("open", _openPromptEditors.has(sid));
  };

  window.togglePromptSection = function (sid, enabled) {
    _promptState.promptModules[sid] = Boolean(enabled);
    renderPromptSections();
    window.savePromptConfig(false);
  };

  window.onPromptSectionEdit = function (sid, value) {
    editedSections.set(sid, value);
    _promptState.promptSectionTexts[sid] = value;
  };

  window.resetPromptSection = async function (sid) {
    const resetting = editedSections.get(sid);
    const res = await fetch("/api/prompt-config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ resetSection: sid }),
    });
    if (res.ok) {
      const d = await res.json();
      _promptState.sections = d.sections || [];
      if (editedSections.get(sid) === resetting) editedSections.delete(sid);
      _promptState.promptSectionTexts = { ...d.promptSectionTexts, ...Object.fromEntries(editedSections) };
      _promptState.assembled = d.assembled || "";
      renderPromptSections();
      const prev = document.getElementById("promptPreviewBox");
      if (prev && prev.style.display !== "none") prev.textContent = _promptState.assembled || "—";
    }
  };

  window.togglePromptPreview = function () {
    const prev = document.getElementById("promptPreviewBox");
    if (!prev) return;
    const show = prev.style.display === "none";
    prev.style.display = show ? "block" : "none";
    if (show) prev.textContent = _promptState.assembled || "—";
  };

  window.savePromptConfig = async function (applyToGeminiMd) {
    const master = document.getElementById("promptMasterToggle");
    const customEl = document.getElementById("promptCustomText");
    _promptState.promptEnabled = master ? master.checked : true;
    _promptState.promptCustomText = customEl ? customEl.value : _promptState.promptCustomText;
    const res = await fetch("/api/prompt-config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        promptEnabled: _promptState.promptEnabled,
        promptModules: _promptState.promptModules,
        promptSectionTexts: _promptState.promptSectionTexts,
        promptCustomText: _promptState.promptCustomText,
        applyToGeminiMd: Boolean(applyToGeminiMd),
      }),
    });
    const stEl = document.getElementById("promptSyncStatus");
    if (!res.ok) {
      showToast(t("err_prefix"), "err");
      return;
    }
    const d = await res.json();
    _promptState.sections = d.sections || [];
    for (const [key, draft] of editedSections) {
      if (d.promptSectionTexts?.[key] === draft) editedSections.delete(key);
    }
    if (d.promptCustomText === _promptState.promptCustomText) customPromptEdited = false;
    _promptState.promptSectionTexts = { ...d.promptSectionTexts, ...Object.fromEntries(editedSections) };
    _promptState.assembled = d.assembled || "";
    renderPromptSections();
    const prev = document.getElementById("promptPreviewBox");
    if (prev && prev.style.display !== "none") prev.textContent = _promptState.assembled || "—";
    if (applyToGeminiMd) {
      const ok = d.geminiMdSynced?.ok !== false;
      const msg = ok ? `${t("prompt_synced")}: ${d.geminiMdSynced?.path || d.geminiMdPath}` : `${t("err_prefix")}: ${d.geminiMdSynced?.error || ""}`;
      if (stEl) stEl.textContent = msg;
      showToast(ok ? t("prompt_synced") : t("err_prefix"), ok ? "ok" : "err");
    } else {
      if (stEl) stEl.textContent = t("prompt_saved");
      showToast(t("prompt_saved"), "ok");
    }
  };

  // -------- GitHub Auto-Updater --------
  window.loadUpdateMeta = function () {
    const repoEl = document.getElementById("updRepoInput");
    const tokEl = document.getElementById("updTokenInput");
    const curEl = document.getElementById("updCurVer");
    if (curEl && statusData?.version) curEl.textContent = `v${statusData.version}`;
    if (repoEl && document.activeElement !== repoEl) {
      repoEl.value = statusData?.config?.updateRepo || "Jaraxit/project-agy";
    }
    if (tokEl && statusData?.config?.hasUpdateToken) {
      tokEl.placeholder = `${t("upd_tok_set")} (••••••••)`;
    }
  };

  window.saveUpdateConfig = async function () {
    const repo = (document.getElementById("updRepoInput")?.value || "").trim();
    const token = (document.getElementById("updTokenInput")?.value || "").trim();
    const res = await fetch("/api/update/config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ repo, token }),
    });
    const d = await res.json();
    if (!res.ok || !d.ok) {
      showToast(d.error || t("err_prefix"), "err");
      return;
    }
    if (statusData?.config) Object.assign(statusData.config, {updateRepo: d.repo || repo, hasUpdateToken: d.hasToken});
    const tokEl = document.getElementById("updTokenInput");
    if (tokEl) {
      tokEl.value = "";
      if (d.hasToken) tokEl.placeholder = `${t("upd_tok_set")} (${d.tokenMasked})`;
    }
    showToast(t("saved_ok"), "ok");
  };

  window.clearUpdateToken = async function () {
    const res = await fetch("/api/update/config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ clearToken: true }),
    });
    if (res.ok) {
      const tokEl = document.getElementById("updTokenInput");
      if (tokEl) { tokEl.value = ""; tokEl.placeholder = "ghp_... / github_pat_..."; }
      showToast(t("saved_ok"), "ok");
    }
  };

  window.dismissUpdateBanner = function () {
    const bn = document.getElementById("updateBanner");
    if (bn) bn.style.display = "none";
    try { sessionStorage.setItem("agy_upd_banner_dismissed", "1"); } catch {}
  };

  window.checkUpdates = async function (silent = false) {
    const stEl = document.getElementById("updStatusText");
    const notesEl = document.getElementById("updNotesBox");
    const btn = document.getElementById("updApplyBtn");
    const bn = document.getElementById("updateBanner");
    const bnTxt = document.getElementById("updateBannerText");
    if (!silent) {
      if (stEl) stEl.textContent = t("upd_checking");
      if (notesEl) notesEl.style.display = "none";
      if (btn) btn.style.display = "none";
    }
    try {
      const res = await fetch("/api/update/check" + authQuery(), { headers: authHeaders() });
      const d = await res.json();
      if (!d.ok) {
        if (!silent && stEl) stEl.textContent = `${t("err_prefix")}: ${d.error || "failed"}`;
        return;
      }
      if (d.updateAvailable) {
        if (stEl) stEl.textContent = `${t("upd_available")} v${d.latestVersion} (${d.method}, auth: ${d.authSource})`;
        if (notesEl && d.notes) { notesEl.textContent = d.notes; notesEl.style.display = "block"; }
        if (btn) btn.style.display = "inline-flex";
        let dismissed = false;
        try { dismissed = sessionStorage.getItem("agy_upd_banner_dismissed") === "1"; } catch {}
        if (bn && bnTxt && !dismissed) {
          bnTxt.textContent = t("upd_banner", d.latestVersion);
          bn.style.display = "flex";
        }
      } else {
        if (bn) bn.style.display = "none";
        if (!silent && stEl) stEl.textContent = `${t("upd_up_to_date")} (v${d.currentVersion} · ${d.repo} · auth: ${d.authSource})`;
      }
      if (silent) {
        try { localStorage.setItem("agy_upd_last_check", String(Date.now())); } catch {}
      }
    } catch {
      if (!silent && stEl) stEl.textContent = `${t("err_prefix")}: network`;
    }
  };

  async function waitForDaemonReload() {
    const start = Date.now();
    await new Promise((r) => setTimeout(r, 2500));
    while (Date.now() - start < 45000) {
      try {
        const r = await fetch("/health", { cache: "no-store" });
        if (r.ok) {
          window.location.reload();
          return;
        }
      } catch {}
      await new Promise((r) => setTimeout(r, 1500));
    }
    const stEl = document.getElementById("updStatusText");
    if (stEl) stEl.textContent = t("upd_restart_ready");
  }

  window.applyUpdate = async function () {
    if (!confirm(t("upd_confirm"))) return;
    const stEl = document.getElementById("updStatusText");
    const btn = document.getElementById("updApplyBtn");
    const bnBtn = document.getElementById("updateBannerBtn");
    if (stEl) stEl.textContent = t("upd_downloading");
    if (btn) btn.disabled = true;
    if (bnBtn) bnBtn.disabled = true;
    try {
      const res = await fetch("/api/update/apply" + authQuery(), {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ restart: true, syncDeps: true }),
      });
      const d = await res.json();
      if (!res.ok || !d.ok) {
        if (stEl) stEl.textContent = `${t("err_prefix")}: ${d.error || "failed"}`;
        showToast(d.error || t("err_prefix"), "err");
        if (btn) btn.disabled = false;
        if (bnBtn) bnBtn.disabled = false;
        return;
      }
      const extra = d.method === "zip" ? ` (${d.filesUpdated} files)` : "";
      if (d.restarting) {
        if (stEl) stEl.textContent = `${t("upd_done")}${extra} ${t("upd_restarting")}`;
        showToast(t("upd_restarting"), "ok");
        await waitForDaemonReload();
      } else {
        if (stEl) stEl.textContent = `${t("upd_done")}${extra}`;
        showToast(t("upd_done"), "ok");
        if (btn) btn.disabled = false;
        if (bnBtn) bnBtn.disabled = false;
      }
    } catch {
      if (stEl) stEl.textContent = `${t("err_prefix")}: network`;
      if (btn) btn.disabled = false;
      if (bnBtn) bnBtn.disabled = false;
    }
  };

  function maybeAutoCheckUpdates() {
    try {
      const last = Number(localStorage.getItem("agy_upd_last_check") || "0");
      if (Date.now() - last < 6 * 3600 * 1000) return;
    } catch {}
    setTimeout(() => { window.checkUpdates(true); }, 3500);
  }

  window.saveAutoGaming = async function () {
    const el = document.getElementById("cfgAutoGaming");
    if (!el) return;
    const res = await fetch("/api/config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ autoGamingMode: el.checked }),
    });
    if (res.ok) showToast(t("saved_ok"), "ok");
  };

  loadStatus();
  loadModules();
  loadPromptConfig();
  maybeAutoCheckUpdates();
})();
