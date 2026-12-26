(() => {
  const params = new URLSearchParams(location.search);
  const urlToken = params.get("token") || "";
  const isWebPhoneMode = params.get("mode") === "phone";

  let ws = null;
  let statusData = null;
  let currentCallId = null;
  let currentUtteranceId = null;
  let streamBubble = null;
  let audioEl = new Audio();
  let recognition = null;

  const ACTOR_META = {
    antigravity: { icon: "⚡", label: "ANTIGRAVITY", bodyAttr: "antigravity" },
    nevada: { icon: "🎙️", label: "NEVADA", bodyAttr: "nevada" },
    nevada_silent: { icon: "🤫", label: "NEVADA ТИХО", bodyAttr: "nevada_silent" },
    agydive: { icon: "🪂", label: "AGYDIVE", bodyAttr: "agydive" },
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

  window.switchTab = function (id) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === id));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${id}`));
    if (id === "agydive") { refreshScreenshot(); loadTimelapses(); }
    if (id === "voice") loadVocab();
    if (id === "diag") { refreshHealth(); loadTimers(); loadLogs(); }
    if (id === "phone") refreshQr();
  };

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
    document.getElementById("actorState").textContent = id.state || "idle";
    const taskTxt = id.task
      ? `${id.task}${id.total_steps ? ` (${id.step || 0}/${id.total_steps})` : ""}`
      : "Готов к командам голосом, с телефона и из панели";
    document.getElementById("actorTask").textContent = taskTxt;
  }

  function updatePresence(phones, queueCount) {
    const dot = document.getElementById("phoneDot");
    const txt = document.getElementById("phoneText");
    if (phones && phones.length > 0) {
      dot.classList.add("online");
      txt.textContent = `Онлайн: ${phones.map((p) => p.deviceName).join(", ")}`;
    } else {
      dot.classList.remove("online");
      txt.textContent = "Телефон оффлайн";
    }
    if (typeof queueCount === "number") {
      document.getElementById("queueBadge").textContent = `Очередь: ${queueCount}`;
    }
  }

  function withTokenUrl(u) {
    if (!u || !urlToken || u.includes("token=")) return u;
    return u + (u.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(urlToken);
  }

  function appendMessage(msg) {
    const box = document.getElementById("chatBox");
    const div = document.createElement("div");
    div.className = "msg " + (msg.role === "user" ? "user" : "agent");
    const time = new Date(msg.ts || Date.now()).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    const imgHtml = msg.screenshotBase64
      ? `<img class="thumb" src="data:image/jpeg;base64,${msg.screenshotBase64}" alt="screenshot" />`
      : "";
    let attachHtml = "";
    if (msg.attachmentUrl) {
      const aUrl = esc(withTokenUrl(msg.attachmentUrl));
      if (String(msg.mediaType || "").includes("gif") || String(msg.attachmentUrl).toLowerCase().endsWith(".gif")) {
        attachHtml = `<img class="thumb" src="${aUrl}" alt="timelapse" />`;
      } else {
        attachHtml = `<video class="thumb" controls muted playsinline preload="metadata" src="${aUrl}" style="max-width:100%;border-radius:8px;margin-top:8px"></video>`;
      }
    }
    const isMaskedVoice = msg.role === "user" && (Boolean(msg.fromVoice) || Boolean(msg.masked));
    const shownText = isMaskedVoice ? "🎙️ Голосовое сообщение" : msg.text;
    div.innerHTML = `<div class="msg-meta">${esc(msg.chain_label || msg.sender || msg.role)} · ${time}</div><div>${esc(shownText)}</div>${imgHtml}${attachHtml}`;
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  }

  function pushTimeline(elId, title, detail = "") {
    const el = document.getElementById(elId);
    if (!el) return;
    const item = document.createElement("div");
    item.className = "tl-item";
    const t = new Date().toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    item.innerHTML = `<div><strong>${esc(title)}</strong>${detail ? `<div class="muted small">${esc(detail)}</div>` : ""}</div><small>${t}</small>`;
    el.prepend(item);
    while (el.children.length > 40) el.removeChild(el.lastChild);
  }

  function renderCallHistory(calls) {
    const el = document.getElementById("callHistoryList");
    if (!el) return;
    el.innerHTML = "";
    (calls || []).slice().reverse().forEach((c) => {
      const div = document.createElement("div");
      div.className = "tl-item";
      const t = new Date(c.startedAt || Date.now()).toLocaleString("ru-RU", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
      div.innerHTML = `<div><strong>${esc((c.actor || "antigravity").toUpperCase())} · ${esc(c.direction)} (${esc(c.status)})</strong><div class="muted small">${esc(c.reason || "")}</div></div><small>${t}</small>`;
      el.appendChild(div);
    });
  }

  let lastBaseUrl = "";
  let voiceVuDecay = null;

  function setMicVu(level) {
    const fill = document.getElementById("micVuFill");
    if (!fill) return;
    const pct = Math.max(0, Math.min(100, Math.round(Number(level || 0) * 100)));
    fill.style.width = `${pct}%`;
    if (voiceVuDecay) clearTimeout(voiceVuDecay);
    if (pct > 0) {
      voiceVuDecay = setTimeout(() => { fill.style.width = "0%"; }, 450);
    }
  }

  function renderTimers(timers) {
    document.getElementById("kpiTimers").textContent = String((timers || []).length);
    const el = document.getElementById("timersList");
    if (!el) return;
    el.innerHTML = "";
    if (!timers || !timers.length) {
      el.innerHTML = `<div class="muted small">Активных таймеров нет.</div>`;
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
      div.innerHTML = `<div><strong>${esc(tm.label || "Таймер")}</strong><div class="muted small">Осталось: ${rem}с ${willCall ? "· 📞 позвонит" : ""}</div></div><button class="btn danger small-btn" onclick="deleteTimer('${esc(tid)}')">✕</button>`;
      el.appendChild(div);
    });
  }

  function applyConfigToUi(cfg, voices, voiceHealth) {
    if (!cfg) return;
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
    document.getElementById("cfgTts").value = cfg.ttsProvider || "local_piper";
    document.getElementById("cfgRate").value = cfg.voiceRate || "+6%";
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
    document.getElementById("kpiStt").textContent = cfg.sttEngine || "—";
    document.getElementById("kpiTts").textContent = cfg.ttsProvider || "—";
    if (voiceHealth) {
      document.getElementById("sttBadge").textContent = `STT: ${voiceHealth.sttReady ? "OK" : "OFF"} · TTS: ${voiceHealth.ttsReady ? "OK" : "OFF"}`;
    }
  }

  async function loadStatus() {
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

    updateIdentityBanner(statusData.identity);
    updatePresence(statusData.phones, statusData.pendingQueueCount);
    applyConfigToUi(statusData.config, statusData.availableVoices, statusData.voice);
    applyCommentatorToUi(statusData.commentator);
    renderTimers(statusData.timers || []);
    document.getElementById("apkHint").textContent = statusData.apkReady
      ? `AgyPhone.apk (${(statusData.apkSizeBytes / 1024 / 1024).toFixed(1)} МБ), ссылка живёт 120с`
      : "APK ещё не собран";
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
    document.getElementById("pairManualText").textContent = `URL: ${d.baseUrl}\nТокен: ${statusData?.pairingToken || ""}`;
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
        pushTimeline("diveStepsList", "🎬 Таймлапс готов", `${d.steps || 0} шаг(ов) · ${d.durationS || 0}с`);
      } else if (d.type === "presence") {
        updatePresence(d.phones, d.pendingQueueCount);
        if (d.identity) updateIdentityBanner(d.identity);
      } else if (d.type === "identity_updated") {
        updateIdentityBanner(d.identity);
        pushTimeline("overviewTimeline", d.identity?.chain_label || d.identity?.actor || "identity", d.identity?.task || d.identity?.state || "");
      } else if (d.type === "settings_updated") {
        applyConfigToUi(d.serverInfo, d.serverInfo?.availableVoices);
      } else if (d.type === "timers_updated") {
        renderTimers(d.timers || []);
      } else if (d.type === "pending_queue_updated") {
        document.getElementById("queueBadge").textContent = `Очередь: ${d.count ?? 0}`;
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
        pushTimeline("diveStepsList", d.action || d.topic || "step", d.say || d.summary || "");
        pushTimeline("overviewTimeline", "AgyDive", d.say || d.action || "");
        if (d.screenshot_b64 || d.screenshotBase64) {
          document.getElementById("liveScreen").src = `data:image/jpeg;base64,${d.screenshot_b64 || d.screenshotBase64}`;
        }
      } else if (d.type === "voice_level") {
        setMicVu(d.level ?? d.value ?? 0);
      } else if (d.type === "event") {
        const topic = String(d.topic || "event");
        if (topic === "voice.partial") {
          pushTimeline("eventsList", "Голосовой ввод", "Слушаю…");
        } else if (topic === "voice.final") {
          pushTimeline("eventsList", "Голосовой ввод", "Голосовая команда принята");
        } else if (topic === "voice.wake") {
          pushTimeline("eventsList", "Активация", "Обнаружено ключевое слово");
        } else {
          pushTimeline("eventsList", topic, JSON.stringify(d.payload || {}).slice(0, 120));
        }
      } else if (d.type === "incoming_call" || d.type === "call_ringing") {
        currentCallId = d.callId;
        showCallBanner(`📞 Входящий звонок (${(d.actor || "antigravity").toUpperCase()})`, d.reason || d.openingMessage, d.type === "incoming_call", false);
      } else if (d.type === "call_connected") {
        currentCallId = d.callId;
        showCallBanner(`🔊 Звонок активен (${(d.actor || "antigravity").toUpperCase()})`, "Говори или нажми «Сказать»", false, true);
      } else if (d.type === "call_status") {
        document.getElementById("callBannerSub").textContent = d.status || "";
      } else if (d.type === "call_audio") {
        playCallAudio(d);
      } else if (d.type === "call_ended") {
        currentCallId = null;
        currentUtteranceId = null;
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

  function ackAudioDone(callId, uttId) {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: "call_audio_done", callId, utteranceId: uttId }));
    }
  }

  function playCallAudio(d) {
    currentCallId = d.callId;
    currentUtteranceId = d.utteranceId;
    document.getElementById("callBannerSub").textContent = d.text || "";
    const finish = () => {
      ackAudioDone(d.callId, d.utteranceId);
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
      u.lang = "ru-RU";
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
    if (mode === "nevada" || mode === "nevada_silent" || mode === "agydive" || mode === "antigravity") {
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
      }),
    });
    document.getElementById("ttsTestStatus").textContent = "Настройки сохранены!";
  };

  window.testTts = async function () {
    const st = document.getElementById("ttsTestStatus");
    st.textContent = "Синтезирую...";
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
      st.textContent = `OK (${d.ttsProvider || mime}): ${d.audioBytes} B за ${d.elapsedMs} мс`;
      audioEl.src = `data:${mime};base64,${d.audioBase64}`;
      audioEl.play().catch(() => {});
    } else {
      st.textContent = `Ошибка: ${d.error || "нет аудио"}`;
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
      const m = prompt("Введи реплику:");
      if (m && ws) ws.send(JSON.stringify({ type: "call_speech", callId: currentCallId, text: m }));
      return;
    }
    if (recognition) try { recognition.stop(); } catch {}
    recognition = new SR();
    recognition.lang = "ru-RU";
    recognition.onresult = (e) => {
      const t = e.results[0][0].transcript;
      if (t && ws) {
        ws.send(JSON.stringify({ type: "call_speech", callId: currentCallId, text: t }));
        document.getElementById("callBannerSub").textContent = "Голосовая реплика отправлена…";
      }
    };
    recognition.onerror = (e) => {
      document.getElementById("callBannerSub").textContent = `Ошибка микрофона: ${e.error || "unknown"}`;
    };
    try {
      recognition.start();
    } catch (e) {
      document.getElementById("callBannerSub").textContent = `Не удалось включить микрофон: ${e.message || e}`;
    }
  };

  window.testCallPhone = async function () {
    const res = await fetch("/api/agent/call" + authQuery(), {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        reason: "Тестовый звонок Project AGY",
        openingMessage: document.getElementById("agentTestText").value.trim(),
        actor: document.getElementById("agentTestActor").value,
        continueConversation: true,
        queueIfOffline: true,
      }),
    });
    const d = await res.json();
    pushTimeline("overviewTimeline", "Звонок на телефон", d.status || d.message || "");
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
    pushTimeline("overviewTimeline", "Сообщение на телефон", d.queued ? "В очереди (оффлайн)" : "Доставлено");
  };

  window.previewVoice = async function () {
    const inp = document.getElementById("ttsTestInput");
    const prev = inp.value;
    inp.value = `Привет! Проверка голоса ${document.getElementById("cfgVoice").value}.`;
    await window.testTts();
    inp.value = prev;
  };

  window.copyLanUrl = async function () {
    const url = lastBaseUrl || location.origin;
    try {
      await navigator.clipboard.writeText(url);
      pushTimeline("overviewTimeline", "📋 Скопировано", url);
    } catch {
      prompt("Скопируй URL:", url);
    }
  };

  window.testChain = async function () {
    const res = await fetch("/api/test-chain" + authQuery(), { method: "POST", headers: authHeaders() });
    const d = await res.json();
    pushTimeline("overviewTimeline", "🧪 Dry-run цепочка", d.message || "OK");
  };

  window.panicStop = async function () {
    await fetch("/api/panic-stop" + authQuery(), { method: "POST", headers: authHeaders() });
    pushTimeline("overviewTimeline", "🛑 PANIC STOP", "Активные задачи остановлены");
  };

  window.runDive = async function () {
    const goal = document.getElementById("diveGoal").value.trim();
    if (!goal) return;
    pushTimeline("diveStepsList", "Старт", goal);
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
    if (!d.ok) pushTimeline("diveStepsList", "Ошибка", d.error || "failed");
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
        label: document.getElementById("timerLabel").value.trim() || "Таймер",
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
      document.getElementById("logsTail").textContent = (d.lines || []).join("\n") || "Лог пока пуст.";
    }
  };

  window.loadLogs = async function () {
    const res = await fetch("/api/logs" + authQuery({ lines: "120" }), { headers: authHeaders() });
    if (res.ok) {
      const d = await res.json();
      document.getElementById("logsTail").textContent = (d.lines || []).join("\n") || "Лог пока пуст.";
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
      pushTimeline("overviewTimeline", "🎮 Комментатор", el.checked ? "Включён (15с)" : "Выключен");
    } else {
      el.checked = !el.checked;
    }
  };

  function renderTimelapsePreview(item) {
    const wrap = document.getElementById("latestTimelapseWrap");
    if (!wrap || !item || !item.url) return;
    const u = esc(withTokenUrl(item.url));
    if (String(item.mediaType || "").includes("gif") || String(item.url).toLowerCase().endsWith(".gif")) {
      wrap.innerHTML = `<img src="${u}" alt="timelapse" style="max-width:100%;border-radius:10px" />`;
    } else {
      wrap.innerHTML = `<video controls muted playsinline preload="metadata" src="${u}" style="max-width:100%;border-radius:10px"></video>`;
    }
  }

  window.loadTimelapses = async function () {
    const res = await fetch("/api/timelapses" + authQuery(), { headers: authHeaders() });
    if (!res.ok) return;
    const d = await res.json();
    const list = d.timelapses || [];
    if (list.length > 0) renderTimelapsePreview(list[0]);
  };

  function renderVocab(v) {
    const sum = document.getElementById("vocabSummary");
    const list = document.getElementById("vocabList");
    if (!sum || !list || !v) return;
    const hot = v.hotwords || [];
    const corr = v.corrections || {};
    const wakes = v.wake_aliases || [];
    sum.textContent = `Слов: ${hot.length} · Замен: ${Object.keys(corr).length} · Wake-алиасов: ${wakes.length}`;
    list.innerHTML = "";
    function addVocabRow(labelHtml, onDelete) {
      const div = document.createElement("div");
      div.className = "tl-item";
      const info = document.createElement("div");
      info.innerHTML = labelHtml;
      const btn = document.createElement("button");
      btn.className = "btn danger small-btn";
      btn.type = "button";
      btn.textContent = "✕";
      btn.onclick = onDelete;
      div.appendChild(info);
      div.appendChild(btn);
      list.appendChild(div);
    }
    hot.forEach((w) => addVocabRow(`<strong>${esc(w)}</strong> <span class="muted small">hotword</span>`, () => window.vocabOp("remove_word", { word: w })));
    wakes.forEach((a) => addVocabRow(`<strong>${esc(a)}</strong> <span class="muted small">wake</span>`, () => window.vocabOp("remove_wake", { alias: a })));
    Object.entries(corr).forEach(([wrong, right]) => addVocabRow(`<strong>${esc(wrong)}</strong> → ${esc(right)}`, () => window.vocabOp("remove_correction", { wrong })));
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
    const word = inp.value.trim();
    if (!word) return;
    await window.vocabOp("add_word", { word });
    inp.value = "";
  };

  window.vocabAddWake = async function () {
    const inp = document.getElementById("vocabWake");
    const alias = inp.value.trim();
    if (!alias) return;
    await window.vocabOp("add_wake", { alias });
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

  loadStatus();
})();
