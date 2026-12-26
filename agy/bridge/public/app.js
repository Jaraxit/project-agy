(() => {
  const params = new URLSearchParams(location.search);
  const urlToken = params.get("token") || "";
  const isWebPhoneMode = params.get("mode") === "phone";

  const I18N = {
    ru: {
      ready_sub: "Готов к командам",
      phone_offline: "Оффлайн",
      phone_online: "Онлайн: ",
      btn_call: "📞 Звонок",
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
      mc_agy: "Код и задачи",
      mc_qt: "Тихие задачи на ПК",
      mc_dive: "Управление экраном",
      chat_title: "Чат",
      btn_new: "Новый",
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
      tgl_gaming_sub: "GigaAM на CPU (0 VRAM)",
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
      default_test_phrase: "Привет! Project AGY на связи.",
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
      btn_dl_core: "Скачать базу",
      btn_dl_en: "+ Англ. голоса",
      mdl_ok: "Установлена",
      mdl_dl: "Скачать",
      tunnel_title: "Внешний доступ (Cloudflare)",
      tunnel_off: "Выключен (только дома / VPN)",
      tunnel_starting: "Запускаю туннель...",
      tunnel_downloading: "Скачиваю cloudflared...",
      btn_tunnel_on: "Включить",
      btn_tunnel_off: "Выкл",
    },
    en: {
      ready_sub: "Ready for commands",
      phone_offline: "Offline",
      phone_online: "Online: ",
      btn_call: "📞 Call",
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
      mc_agy: "Code & tasks",
      mc_qt: "Quiet PC tasks",
      mc_dive: "Screen control",
      chat_title: "Chat",
      btn_new: "New",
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
      tgl_gaming_sub: "GigaAM on CPU (0 VRAM)",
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
      default_test_phrase: "Hello! Project AGY is online.",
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
      btn_dl_core: "Download core",
      btn_dl_en: "+ EN voices",
      mdl_ok: "Installed",
      mdl_dl: "Download",
      tunnel_title: "Remote access (Cloudflare)",
      tunnel_off: "Off (LAN / VPN only)",
      tunnel_starting: "Starting tunnel...",
      tunnel_downloading: "Downloading cloudflared...",
      btn_tunnel_on: "Enable",
      btn_tunnel_off: "Off",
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

  const ACTOR_META = {
    antigravity: { icon: "⚡", label: "ANTIGRAVITY", bodyAttr: "antigravity" },
    nevada: { icon: "🎙", label: "NEVADA", bodyAttr: "nevada" },
    nevada_silent: { icon: "⚡", label: "AGYQUICKTASK", bodyAttr: "nevada_silent" },
    agydive: { icon: "🪂", label: "AGYDIVE", bodyAttr: "agydive" },
  };

  function t(key, ...args) {
    const dict = I18N[uiLang] || I18N.ru;
    const val = dict[key] ?? I18N.ru[key] ?? key;
    return typeof val === "function" ? val(...args) : val;
  }

  function applyTranslations() {
    document.documentElement.lang = uiLang;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = t(k);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const k = el.getAttribute("data-i18n-placeholder");
      if (k) el.placeholder = t(k);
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
      updatePresence(statusData.phones, statusData.pendingQueueCount);
      renderTimers(statusData.timers || []);
      applyAssistantNameUi(statusData.config?.assistantName || "Nevada");
    }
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
      } catch {}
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
    if (!u || !urlToken || u.includes("token=")) return u;
    return u + (u.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(urlToken);
  }

  window.switchTab = function (id) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === id));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${id}`));
    if (id === "agydive") { refreshScreenshot(); loadTimelapses(); }
    if (id === "settings") { loadVocab(); loadModels(); }
    if (id === "system") { refreshHealth(); loadTimers(); loadLogs(); }
    if (id === "phone") { refreshQr(); loadTunnel(); }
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

  function updateIdentityBanner(id) {
    if (!id) return;
    const actor = String(id.actor || "antigravity").toLowerCase();
    const silent = Boolean(id.silent);
    const key = actor === "nevada" && silent ? "nevada_silent" : (ACTOR_META[actor] ? actor : "antigravity");
    const meta = ACTOR_META[key];
    document.body.dataset.actor = meta.bodyAttr;
    document.getElementById("actorIcon").textContent = meta.icon;
    document.getElementById("actorBadge").textContent = meta.label;
    document.getElementById("chainLabel").textContent = id.chain_label || meta.label;
    document.getElementById("actorTask").textContent = id.task
      ? `${id.task}${id.total_steps ? ` (${id.step || 0}/${id.total_steps})` : ""}`
      : t("ready_sub");
  }

  function updatePresence(phones, queueCount) {
    const dot = document.getElementById("phoneDot");
    const txt = document.getElementById("phoneText");
    if (phones && phones.length > 0) {
      dot.classList.add("online");
      txt.textContent = t("phone_online") + phones.map((p) => p.deviceName).join(", ");
    } else {
      dot.classList.remove("online");
      txt.textContent = t("phone_offline");
    }
    if (typeof queueCount === "number") {
      const badge = document.getElementById("statusSummary");
      if (badge) badge.textContent = t("queue_lbl", queueCount);
    }
  }

  function appendMessage(msg) {
    const box = document.getElementById("chatBox");
    const div = document.createElement("div");
    div.className = "msg " + (msg.role === "user" ? "user" : "agent");
    const locale = uiLang === "en" ? "en-US" : "ru-RU";
    const time = new Date(msg.ts || Date.now()).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
    const imgHtml = msg.screenshotBase64
      ? `<img class="thumb" src="data:image/jpeg;base64,${msg.screenshotBase64}" alt="screen" />`
      : "";
    let attachHtml = "";
    if (msg.attachmentUrl) {
      const aUrl = esc(withTokenUrl(msg.attachmentUrl));
      attachHtml = String(msg.mediaType || "").includes("gif") || String(msg.attachmentUrl).toLowerCase().endsWith(".gif")
        ? `<img class="thumb" src="${aUrl}" alt="timelapse" />`
        : `<video class="thumb" controls muted playsinline preload="metadata" src="${aUrl}" style="max-width:100%;border-radius:8px;margin-top:8px"></video>`;
    }
    const shownText = (msg.role === "user" && (msg.fromVoice || msg.masked)) ? t("voice_msg") : msg.text;
    div.innerHTML = `<div class="msg-meta">${esc(msg.chain_label || msg.sender || msg.role)} · ${time}</div><div>${esc(shownText)}</div>${imgHtml}${attachHtml}`;
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  }

  function pushTimeline(elId, title, detail = "") {
    const el = document.getElementById(elId);
    if (!el) return;
    const item = document.createElement("div");
    item.className = "tl-item";
    const locale = uiLang === "en" ? "en-US" : "ru-RU";
    const tm = new Date().toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    item.innerHTML = `<div><strong>${esc(title)}</strong>${detail ? `<div class="muted small">${esc(detail)}</div>` : ""}</div><small>${tm}</small>`;
    el.prepend(item);
    while (el.children.length > 35) el.removeChild(el.lastChild);
  }

  function renderCallHistory(calls) {
    const el = document.getElementById("callHistoryList");
    if (!el) return;
    el.innerHTML = "";
    const locale = uiLang === "en" ? "en-US" : "ru-RU";
    (calls || []).slice().reverse().forEach((c) => {
      const div = document.createElement("div");
      div.className = "tl-item";
      const tm = new Date(c.startedAt || Date.now()).toLocaleString(locale, { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
      const act = c.actor === "nevada" ? "AGYQUICKTASK" : String(c.actor || "antigravity").toUpperCase();
      div.innerHTML = `<div><strong>${esc(act)} · ${esc(c.status)}</strong><div class="muted small">${esc(c.reason || "")}</div></div><small>${tm}</small>`;
      el.appendChild(div);
    });
  }

  function renderTimers(timers) {
    const el = document.getElementById("timersList");
    if (!el) return;
    el.innerHTML = "";
    if (!timers || !timers.length) {
      el.innerHTML = `<div class="muted small">${esc(t("no_timers"))}</div>`;
      return;
    }
    timers.forEach((tm) => {
      const div = document.createElement("div");
      div.className = "tl-item";
      const tid = tm.timerId || tm.id;
      const due = Number(tm.dueAt ?? tm.fire_at ?? 0);
      const remRaw = tm.remainingSeconds ?? tm.remaining_s;
      const rem = remRaw != null ? Math.max(0, Math.round(Number(remRaw))) : Math.max(0, Math.round(due - Date.now() / 1000));
      const willCall = Boolean(tm.callOnDone ?? tm.call_on_done);
      div.innerHTML = `<div><strong>${esc(tm.label || t("sec_timers"))}</strong><div class="muted small">${esc(t("left_s"))}: ${rem}s ${willCall ? `· 📞 ${esc(t("will_call"))}` : ""}</div></div><button class="btn danger small-btn" onclick="deleteTimer('${esc(tid)}')">✕</button>`;
      el.appendChild(div);
    });
  }

  function applyConfigToUi(cfg, voices, voiceHealth) {
    if (!cfg) return;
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
    document.getElementById("cfgWake").checked = Boolean(cfg.wakeEnabled);
    document.getElementById("cfgAllowPc").checked = Boolean(cfg.allowPcCommands);
    document.getElementById("cfgAgyMode").value = cfg.agyMode || "accept-edits";
    document.getElementById("cfgDiveMode").value = cfg.agydiveMode || "auto";
    document.getElementById("cfgVoiceModel").value = cfg.voiceModel || "";
    document.getElementById("cfgChatModel").value = cfg.chatModel || "";
    document.getElementById("cfgPublicUrl").value = cfg.publicUrl || "";
    document.getElementById("cfgStt").value = cfg.sttEngine || "smart";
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
      document.getElementById("sttBadge").textContent = `STT: ${voiceHealth.sttReady ? "OK" : "OFF"} · TTS: ${voiceHealth.ttsReady ? "OK" : "OFF"}`;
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
    await refreshQr();
    connectWs();
  }

  window.refreshQr = async function () {
    const host = document.getElementById("hostSelect").value || "";
    const res = await fetch("/api/qr" + authQuery(host ? { host } : {}), { headers: authHeaders() });
    if (!res.ok) return;
    const d = await res.json();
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
      try { old.close(); } catch {}
    }
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const tok = urlToken || statusData?.pairingToken || "";
    const ctype = isWebPhoneMode ? "webphone" : "dashboard";
    const sock = new WebSocket(`${proto}//${location.host}/ws?token=${encodeURIComponent(tok)}&client=${ctype}&device=ControlCenter`);
    ws = sock;

    sock.onmessage = (ev) => {
      const d = JSON.parse(ev.data);
      if (d.type === "welcome") {
        document.getElementById("chatBox").innerHTML = "";
        (d.history || []).forEach(appendMessage);
        renderCallHistory(d.calls || []);
        renderTimers(d.timers || []);
        if (d.identity) updateIdentityBanner(d.identity);
        if (d.serverInfo) applyConfigToUi(d.serverInfo, d.serverInfo.availableVoices);
        if (d.commentator) applyCommentatorToUi(d.commentator);
      } else if (d.type === "commentator_updated") {
        applyCommentatorToUi(d.commentator);
      } else if (d.type === "agydive_timelapse") {
        renderTimelapsePreview(d);
        pushTimeline("diveStepsList", t("tl_ready"), `${d.steps || 0} · ${d.durationS || 0}s`);
      } else if (d.type === "presence") {
        updatePresence(d.phones, d.pendingQueueCount);
        if (d.identity) updateIdentityBanner(d.identity);
      } else if (d.type === "identity_updated") {
        updateIdentityBanner(d.identity);
        pushTimeline("overviewTimeline", d.identity?.chain_label || d.identity?.actor || "", d.identity?.task || "");
      } else if (d.type === "settings_updated") {
        applyConfigToUi(d.serverInfo, d.serverInfo?.availableVoices);
      } else if (d.type === "timers_updated") {
        renderTimers(d.timers || []);
      } else if (d.type === "tunnel_updated") {
        renderTunnel(d.tunnel);
        refreshQr();
      } else if (d.type === "pending_queue_updated") {
        const badge = document.getElementById("statusSummary");
        if (badge) badge.textContent = t("queue_lbl", d.count ?? 0);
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
          box.appendChild(streamBubble);
        }
        streamBubble.textContent = d.fullText;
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
        currentCallId = d.callId;
        showCallBanner(`${t("call_incoming")} (${(d.actor || "antigravity").toUpperCase()})`, d.reason || d.openingMessage, d.type === "incoming_call", false);
      } else if (d.type === "call_connected") {
        currentCallId = d.callId;
        showCallBanner(`${t("call_active")} (${(d.actor || "antigravity").toUpperCase()})`, t("call_listen_hint"), false, true);
      } else if (d.type === "call_status") {
        document.getElementById("callBannerSub").textContent = d.status || "";
      } else if (d.type === "call_audio") {
        playCallAudio(d);
      } else if (d.type === "call_ended") {
        currentCallId = null;
        document.getElementById("callBanner").classList.remove("visible");
      } else if (d.type === "ping") {
        ws.send(JSON.stringify({ type: "pong" }));
      }
    };
    sock.onclose = () => {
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
    const finish = () => {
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
        wakeEnabled: document.getElementById("cfgWake").checked,
      }),
    });
  };

  window.saveSettings = async function () {
    const savedName = (document.getElementById("cfgAssistantName")?.value || "Nevada").trim() || "Nevada";
    await fetch("/api/config" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        nevadaSilent: document.getElementById("cfgSilent").checked,
        gamingMode: document.getElementById("cfgGaming").checked,
        wakeEnabled: document.getElementById("cfgWake").checked,
        allowPcCommands: document.getElementById("cfgAllowPc").checked,
        agyMode: document.getElementById("cfgAgyMode").value,
        agydiveMode: document.getElementById("cfgDiveMode").value,
        voiceModel: document.getElementById("cfgVoiceModel").value,
        chatModel: document.getElementById("cfgChatModel").value,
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
    applyAssistantNameUi(savedName);
    document.getElementById("ttsTestStatus").textContent = t("saved_ok");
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

  window.startWebCall = function () {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "call_start", target: document.getElementById("chatTarget").value }));
    }
  };

  window.acceptWebCall = function () {
    if (ws && currentCallId) ws.send(JSON.stringify({ type: "call_accept", callId: currentCallId }));
  };

  window.interruptWebCall = function () {
    try { audioEl.pause(); } catch {}
    if (ws && currentCallId) ws.send(JSON.stringify({ type: "call_interrupt", callId: currentCallId }));
    triggerWebListen();
  };

  window.hangupCall = function () {
    try { audioEl.pause(); } catch {}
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
    if (recognition) try { recognition.stop(); } catch {}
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
    try { recognition.start(); } catch {}
  };

  window.testCallPhone = async function () {
    const res = await fetch("/api/agent/call" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        reason: "Project AGY",
        openingMessage: document.getElementById("agentTestText").value.trim(),
        actor: document.getElementById("agentTestActor").value,
        continueConversation: true,
        queueIfOffline: true,
      }),
    });
    const d = await res.json();
    pushTimeline("overviewTimeline", "Call", d.status || d.message || "");
  };

  window.testMessagePhone = async function () {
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
    pushTimeline("overviewTimeline", "Message", d.queued ? t("queued_offline") : t("delivered"));
  };

  window.previewVoice = async function () {
    const inp = document.getElementById("ttsTestInput");
    const prev = inp.value;
    inp.value = `${t("default_test_phrase")} (${document.getElementById("cfgVoice").value})`;
    await window.testTts();
    inp.value = prev;
  };

  window.copyLanUrl = async function () {
    const url = lastBaseUrl || location.origin;
    try {
      await navigator.clipboard.writeText(url);
      pushTimeline("overviewTimeline", t("copied"), url);
    } catch {
      prompt("URL:", url);
    }
  };

  window.panicStop = async function () {
    await fetch("/api/panic-stop" + authQuery(), { method: "POST", headers: authHeaders() });
    pushTimeline("overviewTimeline", t("stopped"));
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
    if (!d.ok) pushTimeline("diveStepsList", t("err_prefix"), d.error || "failed");
  };

  window.cancelDive = async function () {
    await fetch("/api/agydive/cancel" + authQuery(), { method: "POST", headers: authHeaders() });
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
    await fetch("/api/timers" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        label: document.getElementById("timerLabel").value.trim() || t("sec_timers"),
        seconds: Number(document.getElementById("timerSec").value) || 60,
        callOnDone: document.getElementById("timerCall").checked,
      }),
    });
    loadTimers();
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
      pushTimeline("overviewTimeline", t("tgl_commentator"), el.checked ? t("comm_on") : t("comm_off"));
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
    }
  };

  window.vocabAddWord = async function () {
    const inp = document.getElementById("vocabWord");
    if (!inp.value.trim()) return;
    await window.vocabOp("add_word", { word: inp.value.trim() });
    inp.value = "";
  };

  window.vocabAddWake = async function () {
    const inp = document.getElementById("vocabWake");
    if (!inp.value.trim()) return;
    await window.vocabOp("add_wake", { alias: inp.value.trim() });
    inp.value = "";
  };

  window.vocabLearnCorrection = async function () {
    const w = document.getElementById("vocabWrong");
    const r = document.getElementById("vocabRight");
    if (!w.value.trim() || !r.value.trim()) return;
    await window.vocabOp("learn_correction", { wrong: w.value.trim(), right: r.value.trim() });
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

  window.startTunnel = async function () {
    await fetch("/api/tunnel/start" + authQuery(), { method: "POST", headers: authHeaders() });
    loadTunnel();
    const poll = setInterval(async () => {
      const res = await fetch("/api/tunnel" + authQuery(), { headers: authHeaders() });
      if (!res.ok) { clearInterval(poll); return; }
      const st = await res.json();
      renderTunnel(st);
      if (st.running || st.state === "error" || st.state === "stopped") {
        clearInterval(poll);
        if (st.running) refreshQr();
      }
    }, 1500);
  };

  window.stopTunnel = async function () {
    await fetch("/api/tunnel/stop" + authQuery(), { method: "POST", headers: authHeaders() });
    loadTunnel();
    refreshQr();
  };

  function renderModels(d) {
    const el = document.getElementById("modelsList");
    if (!el || !d) return;
    el.innerHTML = "";
    (d.items || []).forEach((it) => {
      const row = document.createElement("div");
      row.className = "tl-item";
      const right = it.installed
        ? `<span class="badge">${esc(t("mdl_ok"))}</span>`
        : it.state === "downloading" || it.state === "extracting"
        ? `<span class="badge">${Math.round((it.progress || 0) * 100)}%</span>`
        : `<button class="btn ghost small-btn" type="button" onclick="downloadModels('${esc(it.id)}')">${esc(t("mdl_dl"))}</button>`;
      row.innerHTML = `<div><strong>${esc(it.label)}</strong>${it.error ? `<div class="muted small">${esc(it.error)}</div>` : ""}</div>${right}`;
      el.appendChild(row);
    });
  }

  window.loadModels = async function () {
    const res = await fetch("/api/models" + authQuery(), { headers: authHeaders() });
    if (res.ok) renderModels(await res.json());
  };

  window.downloadModels = async function (id) {
    const res = await fetch("/api/models/download" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ id }),
    });
    if (res.ok) renderModels((await res.json()).status);
    const poll = setInterval(async () => {
      const r = await fetch("/api/models" + authQuery(), { headers: authHeaders() });
      if (!r.ok) { clearInterval(poll); return; }
      const d = await r.json();
      renderModels(d);
      if (!(d.items || []).some((x) => x.state === "downloading" || x.state === "extracting")) clearInterval(poll);
    }, 1200);
  };

  loadStatus();
})();
