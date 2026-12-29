(() => {
  'use strict';

  const POLL_MS = 300;
  const IDLE_POLL_MS = 900;
  const BACKLOG_MAX_QUEUE = 60;
  const BACKLOG_MAX_CHARS = 1500;
  const BACKLOG_KEEP_ANIM = 24;
  const PAGE_SIZE = 12;
  const ACTIVE_HOLD_MS = 6500;
  const EXIT_ANIM_MS = 260;
  const MAX_DOM_GRID = 180;
  const MAX_DOM_SOLO = 460;
  const SPARK_BUCKETS = 48; // 24s @ 500ms
  const THEMES = [
    { id: 'phosphor', label: 'PHOS' },
    { id: 'amber', label: 'AMBR' },
    { id: 'cyber', label: 'CYBR' },
    { id: 'host', label: 'HOST' },
  ];

  const KW_SET = new Set([
    'const','let','var','function','return','async','await','import','export','from','default',
    'if','else','elif','for','while','do','switch','case','break','continue','try','catch',
    'finally','throw','except','with','def','class','extends','new','this','self','super',
    'true','false','null','undefined','None','True','False','typeof','instanceof','in','of',
    'fn','pub','struct','impl','enum','match','mod','use','mut','ref','type','interface',
    'package','func','go','defer','chan','select','where','INSERT','UPDATE','DELETE','SELECT',
    'FROM','WHERE','CREATE','TABLE','INDEX','JOIN','AND','OR','NOT','AS','void','int','float',
    'string','bool','boolean','number','any','lambda','yield','pass','raise','assert',
  ]);

  const $ = (id) => document.getElementById(id);
  const stageEl = $('stage');
  const sparkCanvas = $('sparkline');
  const sparkCtx = sparkCanvas.getContext('2d');

  // Safe localStorage wrapper
  function loadPref(key, fallback) {
    try {
      const v = localStorage.getItem('pulse_console_' + key);
      return v === null ? fallback : v;
    } catch { return fallback; }
  }
  function savePref(key, val) {
    try { localStorage.setItem('pulse_console_' + key, String(val)); } catch {}
  }

  const rawSearch =
    (typeof window.__ANTIGRAVITY_SIDECAR_SEARCH__ === 'string' && window.__ANTIGRAVITY_SIDECAR_SEARCH__) ||
    location.search || '';
  const urlParams = new URLSearchParams(rawSearch);

  let savedMode = loadPref('mode', 'active');
  if (!loadPref('mode_default_act_v1', '')) {
    savedMode = 'active';
    savePref('mode', 'active');
    savePref('mode_default_act_v1', '1');
  }
  const SPEEDS = [0.3, 0.5, 1, 2, 4];
  const _savedSpeedIdx = SPEEDS.indexOf(Number(loadPref('speed', '1')));
  const state = {
    mode: savedMode === 'swarm6' ? 'swarm12' : savedMode, // active | auto | solo | swarm12 | all
    filter: loadPref('filter', 'all'),     // all | diff | cmd
    streamAnim: loadPref('stream', '1') === '1',
    speedIdx: _savedSpeedIdx >= 0 ? _savedSpeedIdx : SPEEDS.indexOf(1),
    crt: loadPref('crt', '1') === '1',
    sfx: false,
    paused: false,
    demo: false,
    themeIdx: Math.max(0, THEMES.findIndex((t) => t.id === loadPref('theme', 'phosphor'))),
    offset: 0,
    totalAvailable: 0,
    zoomId: null,
    modeResolved: 'solo',
    lastPollOk: false,
    inFlight: false,
    lastPollMs: 0,
    accentColor: '#22f58a',
    epoch: 0,
    pendingRepoll: false,
    buildVersion: '',
    lastBoardSeq: 0,
    recentBoard: [],
    boardIdx: 0,
    lastBoardRotate: 0,
    lastSnapshot: null,
    loungeVisible: false,
    loungeSig: '',
    lastActiveEval: 0,
    // Per-pane state keyed by conversation id
    panes: new Map(), // id -> PaneView
    standbyEls: [],
    // Live client velocity tracking (rolling buckets)
    buckets: new Array(SPARK_BUCKETS).fill(0),
    bucketTs: Math.floor(Date.now() / 500),
    lastTotAdd: 0,
    lastTotDel: 0,
    demoTimers: [],
    demoSeq: 0,
    demoBoardSeq: 0,
    audioCtx: null,
    lastTickAt: 0,
    rafId: 0,
  };

  // ---------- SFX (optional, synthesized Web Audio ticks) ----------
  function ensureAudio() {
    if (!state.sfx) return null;
    if (!state.audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) state.audioCtx = new AC();
    }
    if (state.audioCtx?.state === 'suspended') {
      state.audioCtx.resume().catch(() => {});
    }
    return state.audioCtx;
  }

  function playTick(kind = 'add') {
    if (!state.sfx) return;
    const nowMs = performance.now();
    if (nowMs - state.lastTickAt < 48) return;
    state.lastTickAt = nowMs;
    const ctx = ensureAudio();
    if (!ctx) return;
    const t = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    if (kind === 'add') {
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(760 + Math.random() * 240, t);
      gain.gain.setValueAtTime(0.022, t);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.032);
      osc.start(t);
      osc.stop(t + 0.035);
    } else if (kind === 'del') {
      osc.type = 'sine';
      osc.frequency.setValueAtTime(310 + Math.random() * 80, t);
      gain.gain.setValueAtTime(0.02, t);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.038);
      osc.start(t);
      osc.stop(t + 0.04);
    } else if (kind === 'cmd') {
      osc.type = 'square';
      osc.frequency.setValueAtTime(220, t);
      osc.frequency.exponentialRampToValueAtTime(420, t + 0.055);
      gain.gain.setValueAtTime(0.015, t);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.06);
      osc.start(t);
      osc.stop(t + 0.065);
    } else if (kind === 'err') {
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(160, t);
      gain.gain.setValueAtTime(0.026, t);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);
      osc.start(t);
      osc.stop(t + 0.15);
    }
  }

  // ---------- Safe syntax highlighter (pure DOM nodes, zero innerHTML) ----------
  function appendHighlightedCode(parent, text, ext) {
    if (!text) return;
    if (text.length > 220) {
      parent.textContent = text;
      return;
    }
    const isHashComment = ext === 'py' || ext === 'sh' || ext === 'ps1' || ext === 'yaml' || ext === 'yml' || ext === 'toml';
    const trimmed = text.trimStart();
    if (trimmed.startsWith('//') || (isHashComment && trimmed.startsWith('#')) || trimmed.startsWith('/*')) {
      const s = document.createElement('span');
      s.className = 't-com';
      s.textContent = text;
      parent.appendChild(s);
      return;
    }

    const tokenRe = /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\/\/.*$|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;
    let last = 0;
    let m;
    while ((m = tokenRe.exec(text)) !== null) {
      if (m.index > last) {
        parent.appendChild(document.createTextNode(text.slice(last, m.index)));
      }
      const tok = m[0];
      if (tok.startsWith('//')) {
        const s = document.createElement('span');
        s.className = 't-com';
        s.textContent = tok;
        parent.appendChild(s);
      } else if (tok[0] === '"' || tok[0] === "'" || tok[0] === '`') {
        const s = document.createElement('span');
        s.className = 't-str';
        s.textContent = tok;
        parent.appendChild(s);
      } else if (/^\d/.test(tok)) {
        const s = document.createElement('span');
        s.className = 't-num';
        s.textContent = tok;
        parent.appendChild(s);
      } else if (KW_SET.has(tok)) {
        const s = document.createElement('span');
        s.className = 't-kw';
        s.textContent = tok;
        parent.appendChild(s);
      } else {
        parent.appendChild(document.createTextNode(tok));
      }
      last = m.index + tok.length;
    }
    if (last < text.length) {
      parent.appendChild(document.createTextNode(text.slice(last)));
    }
  }

  // ---------- Velocity buckets & sparkline ----------
  function advanceBuckets() {
    const nowBucket = Math.floor(Date.now() / 500);
    const diff = nowBucket - state.bucketTs;
    if (diff <= 0) return;
    const shifts = Math.min(SPARK_BUCKETS, diff);
    for (let i = 0; i < shifts; i++) {
      state.buckets.shift();
      state.buckets.push(0);
    }
    state.bucketTs = nowBucket;
  }

  function recordLineBurst(count = 1) {
    advanceBuckets();
    state.buckets[state.buckets.length - 1] += count;
  }

  function currentClientLps() {
    advanceBuckets();
    // Last 10 buckets = 5 seconds window
    let sum = 0;
    for (let i = state.buckets.length - 10; i < state.buckets.length; i++) {
      sum += state.buckets[i] || 0;
    }
    return sum / 5;
  }

  function drawSparkline() {
    advanceBuckets();
    const w = sparkCanvas.width;
    const h = sparkCanvas.height;
    sparkCtx.clearRect(0, 0, w, h);

    const accent = state.accentColor || '#22f58a';
    const maxVal = Math.max(6, ...state.buckets);
    const stepX = w / (SPARK_BUCKETS - 1);

    // Baseline grid line
    sparkCtx.strokeStyle = 'rgba(255,255,255,0.06)';
    sparkCtx.lineWidth = 1;
    sparkCtx.beginPath();
    sparkCtx.moveTo(0, h - 2);
    sparkCtx.lineTo(w, h - 2);
    sparkCtx.stroke();

    // Area
    sparkCtx.beginPath();
    sparkCtx.moveTo(0, h);
    for (let i = 0; i < SPARK_BUCKETS; i++) {
      const y = h - 2 - (state.buckets[i] / maxVal) * (h - 5);
      sparkCtx.lineTo(i * stepX, y);
    }
    sparkCtx.lineTo(w, h);
    sparkCtx.closePath();
    sparkCtx.fillStyle = accent;
    sparkCtx.globalAlpha = 0.16;
    sparkCtx.fill();

    // Line
    sparkCtx.globalAlpha = 0.95;
    sparkCtx.strokeStyle = accent;
    sparkCtx.lineWidth = 1.4;
    sparkCtx.beginPath();
    for (let i = 0; i < SPARK_BUCKETS; i++) {
      const y = h - 2 - (state.buckets[i] / maxVal) * (h - 5);
      if (i === 0) sparkCtx.moveTo(0, y);
      else sparkCtx.lineTo(i * stepX, y);
    }
    sparkCtx.stroke();
    sparkCtx.globalAlpha = 1;
  }

  // ---------- Pane creation & management ----------
  function createPaneView(id) {
    const el = document.createElement('section');
    el.className = 'tile';
    el.dataset.paneId = id;

    const head = document.createElement('div');
    head.className = 'tile-head';
    head.title = 'Double-click to zoom';

    const led = document.createElement('span');
    led.className = 'tile-led waiting';

    const nameEl = document.createElement('span');
    nameEl.className = 'tile-name';

    const roleEl = document.createElement('span');
    roleEl.className = 'tile-role';

    const modelEl = document.createElement('span');
    modelEl.className = 'tile-model';

    const spacer = document.createElement('span');
    spacer.className = 'tile-spacer';

    const deltaEl = document.createElement('span');
    deltaEl.className = 'tile-delta';
    const dAdd = document.createElement('span');
    dAdd.className = 'p';
    dAdd.textContent = '+0';
    const dDel = document.createElement('span');
    dDel.className = 'm';
    dDel.textContent = '-0';
    deltaEl.append(dAdd, dDel);

    const stateTag = document.createElement('span');
    stateTag.className = 'tile-state-tag';

    const chatBtn = document.createElement('button');
    chatBtn.type = 'button';
    chatBtn.className = 'tile-btn';
    chatBtn.textContent = '↗';
    chatBtn.title = 'Open agent conversation';
    chatBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (!state.demo && window.sidecar?.ui?.toggleConversation) {
        window.sidecar.ui.toggleConversation(id);
      }
    });

    const zoomBtn = document.createElement('button');
    zoomBtn.type = 'button';
    zoomBtn.className = 'tile-btn';
    zoomBtn.textContent = '⤢';
    zoomBtn.title = 'Zoom pane (Esc to exit)';
    zoomBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleZoom(id);
    });

    head.addEventListener('dblclick', () => toggleZoom(id));
    head.append(led, nameEl, roleEl, modelEl, spacer, deltaEl, stateTag, chatBtn, zoomBtn);

    const sparkBar = document.createElement('div');
    sparkBar.className = 'tile-spark';

    const body = document.createElement('div');
    body.className = 'tile-body';

    const stream = document.createElement('div');
    stream.className = 'stream';

    const emptyHint = document.createElement('div');
    emptyHint.className = 'tile-empty';
    emptyHint.textContent = 'listening for tool calls & live code diffs…';

    const cursorRow = document.createElement('div');
    cursorRow.className = 'cursor-row';
    const cursorBlock = document.createElement('span');
    cursorBlock.className = 'cursor-block idle';
    const cursorLabel = document.createElement('span');
    cursorLabel.className = 'cursor-label';
    cursorRow.append(cursorBlock, cursorLabel);

    const tailBtn = document.createElement('button');
    tailBtn.type = 'button';
    tailBtn.className = 'tile-tail-btn hidden';
    tailBtn.textContent = '↓';
    tailBtn.title = 'Jump to live tail';

    body.append(emptyHint, stream, cursorRow);
    el.append(head, sparkBar, body, tailBtn);

    const view = {
      id,
      el,
      led,
      nameEl,
      roleEl,
      modelEl,
      dAdd,
      dDel,
      stateTag,
      chatBtn,
      zoomBtn,
      sparkBar,
      body,
      tailBtn,
      stream,
      emptyHint,
      cursorBlock,
      cursorLabel,
      seq: 0,
      patchRev: 0,
      initialized: false,
      stick: true,
      suppressScrollUntil: 0,
      lastScrollTop: 0,
      lastSparkScale: -1,
      appliedState: '',
      appliedLed: '',
      appliedTagCls: '',
      appliedTagText: '',
      appliedOrder: -1,
      queue: [],          // typewriter task queue
      activeTask: null,   // currently typing/deleting task
      cmdNodes: new Map(), // seq -> { block, exitEl, outEl }
      flashTimer: 0,
      flashRaf: 0,
      enterRaf: 0,
      recentEnergy: 0,
      lastState: 'waiting',
      lastActivityAt: 0,
      lastServerEventAt: 0,
      recentThoughts: [],
      recentDialog: [],
      metaName: '',
      metaRole: 'agent',
      metaAdded: 0,
      metaRemoved: 0,
      shown: true,
      exitTimer: 0,
    };

    tailBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      view.stick = true;
      tailBtn.classList.add('hidden');
      scrollToBottom(view);
    });

    body.addEventListener('scroll', () => {
      if (performance.now() < view.suppressScrollUntil) return;
      const dist = body.scrollHeight - body.scrollTop - body.clientHeight;
      view.lastScrollTop = body.scrollTop;
      const stickNow = dist < 48;
      if (stickNow !== view.stick) {
        view.stick = stickNow;
        tailBtn.classList.toggle('hidden', stickNow);
      }
    }, { passive: true });

    return view;
  }

  function scrollToBottom(view) {
    view.suppressScrollUntil = performance.now() + 120;
    const target = view.body.scrollHeight;
    view.body.scrollTop = target;
    view.lastScrollTop = view.body.scrollTop;
    view.tailBtn.classList.add('hidden');
  }

  function preserveScrollAround(fn) {
    const saved = [];
    for (const v of state.panes.values()) {
      saved.push([v, v.stick, v.body.scrollTop]);
      v.suppressScrollUntil = performance.now() + 150;
    }
    fn();
    for (const [v, wasStick, top] of saved) {
      if (wasStick) {
        v.body.scrollTop = v.body.scrollHeight;
      } else {
        v.body.scrollTop = top;
      }
      v.lastScrollTop = v.body.scrollTop;
    }
  }

  function createStandbyEl(slotNum) {
    const el = document.createElement('section');
    el.className = 'tile standby';
    const head = document.createElement('div');
    head.className = 'tile-head';
    const led = document.createElement('span');
    led.className = 'tile-led';
    const nm = document.createElement('span');
    nm.className = 'tile-name';
    nm.style.color = 'var(--fg-muted)';
    nm.textContent = `slot-0${slotNum}`;
    const sp = document.createElement('span');
    sp.className = 'tile-spacer';
    const tag = document.createElement('span');
    tag.className = 'tile-state-tag';
    tag.textContent = 'standby';
    head.append(led, nm, sp, tag);

    const body = document.createElement('div');
    body.className = 'standby-body';
    const cross = document.createElement('div');
    cross.className = 'standby-cross';
    const lbl = document.createElement('div');
    lbl.textContent = `awaiting worker #${slotNum}`;
    body.append(cross, lbl);
    el.append(head, body);
    return el;
  }

  function toggleZoom(id) {
    state.zoomId = state.zoomId === id ? null : id;
    syncZoomClasses();
  }

  function syncZoomClasses() {
    const hasZoom = Boolean(state.zoomId && state.panes.has(state.zoomId));
    const toScroll = [];
    stageEl.classList.toggle('has-zoom', hasZoom);
    for (const view of state.panes.values()) {
      const isZ = hasZoom && view.id === state.zoomId;
      view.el.classList.toggle('zoomed', isZ);
      view.zoomBtn.textContent = isZ ? '⤡' : '⤢';
      if (isZ && view.stick) toScroll.push(view);
    }
    for (const view of toScroll) {
      scrollToBottom(view);
    }
  }

  function flashTile(view, cls) {
    view.el.classList.remove('flash-add', 'flash-cmd', 'flash-read', 'flash-think', 'flash-wait', 'flash-err');
    if (view.flashRaf) cancelAnimationFrame(view.flashRaf);
    clearTimeout(view.flashTimer);
    view.flashRaf = requestAnimationFrame(() => {
      view.flashRaf = 0;
      view.el.classList.add(cls);
      view.flashTimer = setTimeout(() => {
        view.el.classList.remove(cls);
      }, 520);
    });
  }

  function trimStream(view) {
    const cap = state.modeResolved === 'solo' || state.zoomId === view.id ? MAX_DOM_SOLO : MAX_DOM_GRID;
    while (view.stream.childElementCount > cap) {
      const first = view.stream.firstElementChild;
      if (!first) break;
      if (first.dataset?.cmdSeq) {
        view.cmdNodes.delete(Number(first.dataset.cmdSeq));
      }
      view.stream.removeChild(first);
    }
  }

  function shouldShowEvent(ev) {
    if (state.filter === 'diff') {
      return ev.kind === 'write' || ev.kind === 'edit' || ev.kind === 'error';
    }
    if (state.filter === 'cmd') {
      return ev.kind === 'cmd' || ev.kind === 'error';
    }
    if (state.filter === 'think') {
      return ev.kind === 'think' || ev.kind === 'error';
    }
    if (state.filter === 'read') {
      return ev.kind === 'read' || ev.kind === 'error';
    }
    if (state.filter === 'wait') {
      return ev.kind === 'wait' || ev.kind === 'error';
    }
    return true;
  }

  function buildFileHeader(ev) {
    const row = document.createElement('div');
    row.className = 'ev-file';

    const badge = document.createElement('span');
    badge.className = `ev-kind ${ev.kind}`;
    badge.textContent = ev.kind === 'write' ? (ev.append ? 'APP' : 'NEW') : 'MOD';

    const fname = document.createElement('span');
    fname.className = 'ev-fname';
    fname.textContent = ev.shortFile || ev.file || 'file';
    fname.title = ev.file || '';
    if (ev.fileUri && !state.demo && window.sidecar?.ui?.toggleAuxPane) {
      fname.addEventListener('click', () => {
        window.sidecar.ui.toggleAuxPane({ tabType: 'fileView', uri: ev.fileUri });
      });
    }

    const meta = document.createElement('span');
    meta.className = 'ev-meta';
    if (ev.added > 0) {
      const p = document.createElement('span');
      p.className = 'p';
      p.textContent = `+${ev.added}`;
      meta.appendChild(p);
    }
    if (ev.removed > 0) {
      const m = document.createElement('span');
      m.className = 'm';
      m.textContent = `-${ev.removed}`;
      meta.appendChild(m);
    }

    row.append(badge, fname, meta);
    return row;
  }

  function buildDiffLineEl(line, ext, fresh) {
    const row = document.createElement('div');
    const cls = line.k === '+' ? 'add' : line.k === '-' ? 'del' : line.k === '~' ? 'sep' : 'ctx';
    row.className = fresh ? `dl ${cls} fresh` : `dl ${cls}`;

    const ln = document.createElement('span');
    ln.className = 'dl-ln';
    ln.textContent = line.ln != null ? String(line.ln) : '';

    const sig = document.createElement('span');
    sig.className = 'dl-sig';
    sig.textContent = line.k === '~' ? '' : line.k;

    const code = document.createElement('span');
    code.className = 'dl-code';
    if (line.k === '~') {
      code.textContent = line.text;
    } else {
      appendHighlightedCode(code, line.text, ext);
    }

    row.append(ln, sig, code);
    return row;
  }

  function appendEventImmediate(view, ev, animate) {
    if (!shouldShowEvent(ev)) return;
    view.emptyHint.classList.add('hidden');

    if (ev.kind === 'write' || ev.kind === 'edit') {
      const lines = Array.isArray(ev.lines) ? ev.lines : [];
      if (animate && state.streamAnim && (lines.length > 0 || view.queue.length > 0 || view.activeTask)) {
        view.queue.push({
          type: 'instant',
          kind: 'meta',
          chars: 0,
          run: () => {
            flashTile(view, 'flash-add');
            view.recentEnergy = Math.min(100, view.recentEnergy + 55);
            view.stream.appendChild(buildFileHeader(ev));
          },
        });
        for (const l of lines) {
          const textStr = String(l.text ?? '');
          const chars = Array.from(textStr);
          if (l.k === '-') {
            // Letter-by-letter BACKSPACE deletion (appears briefly in red, then gets eaten char-by-char and collapses!)
            view.queue.push({
              type: 'del',
              kind: 'del',
              line: l,
              ext: ev.ext,
              chars,
              pos: chars.length,
              holdMs: 130,
              acc: 0,
              row: null,
              codeEl: null,
            });
          } else if (l.k === '+') {
            // Letter-by-letter TYPEWRITER addition
            view.queue.push({
              type: 'type',
              kind: 'add',
              line: l,
              ext: ev.ext,
              chars,
              pos: 0,
              acc: 0,
              row: null,
              codeEl: null,
            });
          } else if (l.k === ' ') {
            // Fast subtle context type-in
            view.queue.push({
              type: 'type',
              kind: 'ctx',
              line: l,
              ext: ev.ext,
              chars,
              pos: 0,
              acc: 0,
              fast: true,
              row: null,
              codeEl: null,
            });
          } else {
            view.queue.push({
              type: 'instant',
              kind: 'sep',
              chars: 0,
              run: () => view.stream.appendChild(buildDiffLineEl(l, '', false)),
            });
          }
        }
        if (ev.truncated > 0) {
          view.queue.push({
            type: 'instant',
            kind: 'sep',
            chars: 0,
            run: () => view.stream.appendChild(buildDiffLineEl({ k: '~', ln: null, text: `… +${ev.truncated} more lines` }, '', false)),
          });
        }
        return;
      }

      if (animate) {
        flashTile(view, 'flash-add');
        view.recentEnergy = Math.min(100, view.recentEnergy + 55);
      }
      view.stream.appendChild(buildFileHeader(ev));
      for (const l of lines) {
        view.stream.appendChild(buildDiffLineEl(l, ev.ext, animate));
      }
      if (ev.truncated > 0) {
        view.stream.appendChild(buildDiffLineEl({ k: '~', ln: null, text: `… +${ev.truncated} more lines` }, '', false));
      }
      if (animate) {
        const ch = (ev.added || 0) + (ev.removed || 0);
        if (ch > 0) recordLineBurst(ch);
        playTick(ev.removed > ev.added ? 'del' : 'add');
      }
      trimStream(view);
      if (view.stick) scrollToBottom(view);
      return;
    }

    if (animate && state.streamAnim && (ev.kind === 'cmd' || ev.kind === 'think' || ev.kind === 'reply' || ev.kind === 'focus')) {
      const txtStr = String(
        ev.kind === 'cmd' ? (ev.cmd || ev.summary || 'command') :
        ev.kind === 'focus' ? `» ${ev.text || ''}` :
        (ev.text || '')
      );
      const chars = Array.from(txtStr);
      view.queue.push({
        type: 'evtype',
        kind: ev.kind,
        ev,
        chars,
        pos: 0,
        acc: 0,
        targetEl: null,
      });
      return;
    }

    if (animate && state.streamAnim && (view.queue.length > 0 || view.activeTask)) {
      view.queue.push({
        type: 'instant',
        kind: 'meta',
        chars: 0,
        run: () => appendNonDiffEvent(view, ev, true),
      });
      return;
    }
    appendNonDiffEvent(view, ev, animate);
  }

  function appendNonDiffEvent(view, ev, animate) {
    if (ev.kind === 'cmd') {
      const block = document.createElement('div');
      block.className = 'ev-cmd-block' + (ev.status === 'done' ? ' ok' : ev.status === 'error' ? ' fail' : '');
      block.dataset.cmdSeq = String(ev.seq);

      const line = document.createElement('div');
      line.className = 'ev-cmd-line';
      const pr = document.createElement('span');
      pr.className = 'prompt';
      pr.textContent = '$';
      const txt = document.createElement('span');
      txt.className = 'ev-cmd-txt';
      txt.textContent = ev.cmd || ev.summary || 'command';
      const exitEl = document.createElement('span');
      exitEl.className = 'ev-cmd-exit ' + (ev.status === 'done' ? 'ok' : ev.status === 'error' ? 'fail' : 'run');
      exitEl.textContent = ev.status === 'running' ? 'RUN' : (ev.exitCode !== null && ev.exitCode !== undefined ? `EX ${ev.exitCode}` : (ev.status === 'error' ? 'ERR' : 'OK'));
      line.append(pr, txt, exitEl);

      const outEl = document.createElement('div');
      outEl.className = 'ev-cmd-out' + (ev.preview?.length ? '' : ' hidden');
      outEl.textContent = (ev.preview || []).join('\n');

      block.append(line, outEl);
      view.stream.appendChild(block);
      view.cmdNodes.set(ev.seq, { block, exitEl, outEl });
      if (animate) {
        flashTile(view, 'flash-cmd');
        view.recentEnergy = Math.min(100, view.recentEnergy + 30);
        playTick('cmd');
      }
    } else if (ev.kind === 'read') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-read';
      const tag = document.createElement('span');
      tag.className = 'ev-kind read';
      tag.textContent = 'RD';
      const fn = document.createElement('span');
      fn.className = 'ev-fname';
      fn.textContent = ev.shortFile || ev.file || '';
      if (ev.fileUri && !state.demo && window.sidecar?.ui?.toggleAuxPane) {
        fn.addEventListener('click', () => {
          window.sidecar.ui.toggleAuxPane({ tabType: 'fileView', uri: ev.fileUri });
        });
      }
      row.append(tag, fn);
      if (ev.range) {
        const rg = document.createElement('span');
        rg.style.color = 'var(--fg-muted)';
        rg.textContent = ev.range;
        row.appendChild(rg);
      }
      view.stream.appendChild(row);
      if (animate) flashTile(view, 'flash-read');
    } else if (ev.kind === 'think') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-think';
      const tag = document.createElement('span');
      tag.className = 'ev-kind think';
      tag.textContent = 'THK';
      const g = document.createElement('span');
      g.className = 'glyph';
      g.textContent = '◌';
      const t = document.createElement('span');
      t.textContent = ev.text || 'thinking…';
      row.append(tag, g, t);
      view.stream.appendChild(row);
      if (animate) flashTile(view, 'flash-think');
    } else if (ev.kind === 'wait') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-wait' + (ev.status === 'done' ? ' done' : ev.status === 'error' ? ' fail' : '');
      row.dataset.cmdSeq = String(ev.seq);
      const tag = document.createElement('span');
      tag.className = 'ev-kind wait';
      tag.textContent = (ev.waitType === 'timer' || ev.waitType === 'cron') ? 'TMR' : 'WAIT';
      const g = document.createElement('span');
      g.className = 'glyph';
      g.textContent = '◷';
      const t = document.createElement('span');
      t.textContent = ev.text || ev.label || 'waiting…';
      const st = document.createElement('span');
      st.className = 'ev-wait-state';
      st.textContent = ev.status === 'done' ? 'DONE' : (ev.status === 'error' ? 'ERR' : 'WAIT');
      row.append(tag, g, t, st);
      view.stream.appendChild(row);
      view.cmdNodes.set(ev.seq, { block: row, exitEl: st, outEl: null, isWait: true });
      if (animate) flashTile(view, 'flash-wait');
    } else if (ev.kind === 'focus') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-focus';
      row.textContent = `» ${ev.text}`;
      view.stream.appendChild(row);
    } else if (ev.kind === 'user') {
      const row = document.createElement('div');
      row.className = 'ev-user';
      row.textContent = `> ${ev.text}`;
      view.stream.appendChild(row);
    } else if (ev.kind === 'reply') {
      const row = document.createElement('div');
      row.className = 'ev-reply';
      row.textContent = ev.text;
      view.stream.appendChild(row);
    } else if (ev.kind === 'swarm') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-swarm';
      const tag = document.createElement('span');
      tag.className = 'ev-kind swarm';
      tag.textContent = 'SWM';
      const t = document.createElement('span');
      t.textContent = `${ev.action} ${ev.target || ''} ${ev.summary || ''}`.trim();
      row.append(tag, t);
      view.stream.appendChild(row);
    } else if (ev.kind === 'subagent') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-swarm';
      const tag = document.createElement('span');
      tag.className = 'ev-kind swarm';
      tag.textContent = 'SUB';
      const t = document.createElement('span');
      t.textContent = `spawn ${ev.role || ev.typeName || 'subagent'}`;
      row.append(tag, t);
      view.stream.appendChild(row);
    } else if (ev.kind === 'error') {
      const row = document.createElement('div');
      row.className = 'ev-err';
      row.textContent = `! ${ev.text}`;
      view.stream.appendChild(row);
      if (animate) {
        flashTile(view, 'flash-err');
        playTick('err');
      }
    } else if (ev.kind === 'tool') {
      const row = document.createElement('div');
      row.className = 'ev-row ev-tool';
      row.textContent = `· ${ev.tool}${ev.summary ? ': ' + ev.summary : ''}`;
      view.stream.appendChild(row);
    }

    trimStream(view);
    if (view.stick) scrollToBottom(view);
  }

  function applyPatch(view, p) {
    const node = view.cmdNodes.get(p.seq);
    if (!node) return;
    if (node.isWait) {
      node.block.classList.remove('done', 'fail');
      if (p.status === 'error' || p.failed) {
        node.block.classList.add('fail');
        node.exitEl.textContent = 'ERR';
      } else if (p.status === 'done') {
        node.block.classList.add('done');
        node.exitEl.textContent = 'DONE';
      } else {
        node.exitEl.textContent = 'WAIT';
      }
      return;
    }
    node.block.classList.remove('ok', 'fail');
    node.exitEl.classList.remove('run', 'ok', 'fail');
    if (p.status === 'error' || p.failed) {
      node.block.classList.add('fail');
      node.exitEl.classList.add('fail');
      node.exitEl.textContent = p.exitCode !== null && p.exitCode !== undefined ? `EX ${p.exitCode}` : 'ERR';
      flashTile(view, 'flash-err');
      playTick('err');
    } else if (p.status === 'done') {
      node.block.classList.add('ok');
      node.exitEl.classList.add('ok');
      node.exitEl.textContent = p.exitCode !== null && p.exitCode !== undefined ? `EX ${p.exitCode}` : 'OK';
    }
    if (Array.isArray(p.preview) && p.preview.length) {
      node.outEl.textContent = p.preview.join('\n');
      node.outEl.classList.remove('hidden');
      if (view.stick) scrollToBottom(view);
    }
  }

  // ---------- 60fps Letter-by-Letter Typewriter & Backspace Loop ----------
  function queuedCharCount(view, cap = Infinity) {
    let total = view.activeTask ? (view.activeTask.type === 'del' ? view.activeTask.pos : (view.activeTask.chars.length - view.activeTask.pos)) : 0;
    const lim = Math.min(cap, view.queue.length);
    for (let i = 0; i < lim; i++) {
      const q = view.queue[i];
      total += Array.isArray(q.chars) ? q.chars.length : 0;
    }
    return total;
  }

  function flushBacklogIfNeeded(view) {
    if (view.queue.length <= BACKLOG_MAX_QUEUE && queuedCharCount(view) <= BACKLOG_MAX_CHARS) {
      return false;
    }
    let flushed = 0;
    while (
      view.queue.length > BACKLOG_KEEP_ANIM ||
      (view.queue.length > 0 && queuedCharCount(view) > BACKLOG_MAX_CHARS)
    ) {
      const q = view.queue.shift();
      flushed++;
      if (q.type === 'instant') {
        q.run();
      } else if (q.type === 'type') {
        view.stream.appendChild(buildDiffLineEl(q.line, q.ext, false));
        if (q.kind === 'add') recordLineBurst(1);
      } else if (q.type === 'del') {
        // Line is being removed anyway — skip animating deleted backlog
        recordLineBurst(1);
      } else if (q.type === 'evtype') {
        appendNonDiffEventNoScroll(view, q.ev);
      }
      if (view.queue.length <= BACKLOG_KEEP_ANIM && queuedCharCount(view) <= BACKLOG_MAX_CHARS) {
        break;
      }
    }
    if (flushed > 0) {
      trimStream(view);
      return true;
    }
    return false;
  }

  function appendNonDiffEventNoScroll(view, ev) {
    const prevStick = view.stick;
    view.stick = false;
    appendNonDiffEvent(view, ev, false);
    view.stick = prevStick;
  }

  function renderFinalHighlighted(codeEl, chars, ext) {
    const full = chars.join('');
    codeEl.replaceChildren();
    if (full) appendHighlightedCode(codeEl, full, ext);
  }

  function startTask(view, task) {
    if (task.type === 'instant') {
      task.run();
      return false; // already finished
    }
    if (task.type === 'type' || task.type === 'del') {
      const row = document.createElement('div');
      const cls = task.line.k === '+' ? 'add' : task.line.k === '-' ? 'del' : 'ctx';
      row.className = `dl ${cls} typing` + (task.type === 'type' && !task.chars.length ? ' typing-empty' : '');

      const ln = document.createElement('span');
      ln.className = 'dl-ln';
      ln.textContent = task.line.ln != null ? String(task.line.ln) : '';

      const sig = document.createElement('span');
      sig.className = 'dl-sig';
      sig.textContent = task.line.k;

      const codeEl = document.createElement('span');
      codeEl.className = 'dl-code';
      if (task.type === 'del') {
        renderFinalHighlighted(codeEl, task.chars, task.ext);
      }

      row.append(ln, sig, codeEl);
      view.stream.appendChild(row);
      task.row = row;
      task.codeEl = codeEl;
      return true;
    }
    if (task.type === 'evtype') {
      const ev = task.ev;
      if (ev.kind === 'cmd') {
        const block = document.createElement('div');
        block.className = 'ev-cmd-block' + (ev.status === 'done' ? ' ok' : ev.status === 'error' ? ' fail' : '');
        block.dataset.cmdSeq = String(ev.seq);

        const line = document.createElement('div');
        line.className = 'ev-cmd-line';
        const pr = document.createElement('span');
        pr.className = 'prompt';
        pr.textContent = '$';
        const txt = document.createElement('span');
        txt.className = 'ev-cmd-txt typing';
        const exitEl = document.createElement('span');
        exitEl.className = 'ev-cmd-exit ' + (ev.status === 'done' ? 'ok' : ev.status === 'error' ? 'fail' : 'run');
        exitEl.textContent = ev.status === 'running' ? 'RUN' : (ev.exitCode !== null && ev.exitCode !== undefined ? `EX ${ev.exitCode}` : (ev.status === 'error' ? 'ERR' : 'OK'));
        line.append(pr, txt, exitEl);

        const outEl = document.createElement('div');
        outEl.className = 'ev-cmd-out' + (ev.preview?.length ? '' : ' hidden');
        outEl.textContent = (ev.preview || []).join('\n');

        block.append(line, outEl);
        view.stream.appendChild(block);
        view.cmdNodes.set(ev.seq, { block, exitEl, outEl });
        task.targetEl = txt;
        flashTile(view, 'flash-cmd');
        view.recentEnergy = Math.min(100, view.recentEnergy + 30);
        return true;
      }
      const row = document.createElement('div');
      if (ev.kind === 'think') {
        row.className = 'ev-row ev-think';
        const g = document.createElement('span');
        g.className = 'glyph';
        g.textContent = '◌';
        const t = document.createElement('span');
        t.className = 'ev-type-target typing';
        row.append(g, t);
        task.targetEl = t;
      } else if (ev.kind === 'focus') {
        row.className = 'ev-row ev-focus ev-type-target typing';
        task.targetEl = row;
      } else {
        row.className = 'ev-reply ev-type-target typing';
        task.targetEl = row;
      }
      view.stream.appendChild(row);
      return true;
    }
    return false;
  }

  function stepViewTypewriter(view, dtSec) {
    let didWork = flushBacklogIfNeeded(view);
    let soundKind = null;
    const speedMult = SPEEDS[state.speedIdx] || 1;
    const backlog = queuedCharCount(view, 40);

    // Adaptive chars-per-second: human-crisp when idle, ramps smoothly on giant dumps!
    let baseCps = 95;
    if (backlog > 800) baseCps = 620;
    else if (backlog > 350) baseCps = 340;
    else if (backlog > 140) baseCps = 190;
    const cps = baseCps * speedMult;

    // Allow fractional per-frame budget so slow speeds (0.3x, 0.5x) accumulate smoothly across frames.
    let budget = dtSec * cps;
    let safety = 0;

    while (safety++ < 20 && budget > 0) {
      if (!view.activeTask) {
        if (!view.queue.length) break;
        const next = view.queue.shift();
        const needsFrames = startTask(view, next);
        didWork = true;
        if (needsFrames) {
          view.activeTask = next;
        } else {
          continue;
        }
      }

      const t = view.activeTask;
      didWork = true;
      // Only pause on fractional budget once we already have an active task
      if (budget <= 0) break;

      if (t.type === 'del') {
        if (t.holdMs > 0) {
          // Brief red hold so you read the line right before backspace eats it!
          t.holdMs -= dtSec * 1000 * speedMult;
          break;
        }
        const delRate = 1.45; // backspace feels snappier than typing
        t.acc += budget * delRate;
        const take = Math.floor(t.acc);
        if (take <= 0) break;
        t.acc -= take;
        budget -= take / delRate;
        t.pos = Math.max(0, t.pos - take);
        t.codeEl.textContent = t.chars.slice(0, t.pos).join('');
        soundKind = 'del';
        view.recentEnergy = Math.min(100, view.recentEnergy + 8);
        if (t.pos <= 0) {
          t.row.classList.remove('typing');
          t.row.style.maxHeight = '2.4em';
          t.row.classList.add('collapsing');
          const deadRow = t.row;
          setTimeout(() => {
            deadRow.remove();
            if (view.stick) scrollToBottom(view);
          }, 160);
          recordLineBurst(1);
          view.activeTask = null;
          // Brief breath before typing next line feels natural
          break;
        }
        break;
      }

      if (t.type === 'type') {
        const rate = t.fast ? 2.8 : (0.9 + Math.random() * 0.25);
        t.acc += budget * rate;
        const take = Math.floor(t.acc);
        if (take <= 0 && t.chars.length > 0) break;
        t.acc -= take;
        budget -= take / Math.max(0.5, rate);
        t.pos = Math.min(t.chars.length, t.pos + Math.max(take, t.chars.length === 0 ? 1 : 0));
        if (t.kind === 'add') {
          soundKind = 'add';
          view.recentEnergy = Math.min(100, view.recentEnergy + 6);
        }
        if (t.pos >= t.chars.length) {
          renderFinalHighlighted(t.codeEl, t.chars, t.ext);
          t.row.classList.remove('typing', 'typing-empty');
          if (t.kind === 'add') recordLineBurst(1);
          view.activeTask = null;
          if (t.chars.length > 0 && !t.fast && backlog < 300) break;
        } else {
          t.codeEl.textContent = t.chars.slice(0, t.pos).join('');
          break;
        }
      }

      if (t.type === 'evtype') {
        const rate = t.ev.kind === 'cmd' ? 1.5 : 2.2;
        t.acc += budget * rate;
        const take = Math.floor(t.acc);
        if (take <= 0 && t.chars.length > 0) break;
        t.acc -= take;
        budget -= take / rate;
        t.pos = Math.min(t.chars.length, t.pos + Math.max(take, t.chars.length === 0 ? 1 : 0));
        t.targetEl.textContent = t.chars.slice(0, t.pos).join('');
        if (t.ev.kind === 'cmd') soundKind = 'cmd';
        if (t.pos >= t.chars.length) {
          t.targetEl.classList.remove('typing');
          view.activeTask = null;
          if (t.ev.kind === 'cmd') break;
        } else {
          break;
        }
      }
    }

    if (soundKind) playTick(soundKind);
    return didWork;
  }

  let lastSparkDraw = 0;
  let lastFrameNow = performance.now();
  function tickFrame(now) {
    state.rafId = requestAnimationFrame(tickFrame);
    const dtSec = Math.min(0.06, Math.max(0.001, (now - lastFrameNow) / 1000));
    lastFrameNow = now;

    let anyQueued = false;
    const dirtyScrollViews = [];
    for (const view of state.panes.values()) {
      if (view.recentEnergy > 0.2) {
        view.recentEnergy *= 0.94;
        const scale = Math.min(1, view.recentEnergy / 100);
        const rounded = Math.round(scale * 100) / 100;
        if (rounded !== view.lastSparkScale) {
          view.lastSparkScale = rounded;
          view.sparkBar.style.transform = `scaleX(${rounded})`;
          view.sparkBar.style.opacity = String(Math.min(0.95, view.recentEnergy / 60).toFixed(2));
        }
      } else if (view.lastSparkScale !== 0) {
        view.recentEnergy = 0;
        view.lastSparkScale = 0;
        view.sparkBar.style.transform = 'scaleX(0)';
        view.sparkBar.style.opacity = '0';
      }

      const busy = Boolean(view.activeTask || view.queue.length);
      view.cursorBlock.classList.toggle('hidden', busy);

      if (!busy || state.paused) continue;
      anyQueued = true;
      const changed = stepViewTypewriter(view, dtSec);
      if (changed) {
        view.lastActivityAt = performance.now();
        trimStream(view);
        if (view.stick) dirtyScrollViews.push(view);
      }
    }
    // Batch all scrollTop = scrollHeight writes AFTER every pane's DOM writes
    for (const view of dirtyScrollViews) {
      scrollToBottom(view);
    }

    if (now - state.lastActiveEval >= 380 && state.lastSnapshot && (state.mode === 'active' || state.loungeVisible)) {
      state.lastActiveEval = now;
      reconcileActiveVisibility(state.lastSnapshot, now);
    }

    if (now - lastSparkDraw >= 220) {
      drawSparkline();
      const lpsEl = $('tot-lps');
      const lps = currentClientLps();
      lpsEl.textContent = `${lps.toFixed(1)} L/s`;
      lastSparkDraw = now;
    }

    // Rotate Swarm Board ticker nicely if multiple posts exist
    if (state.recentBoard.length > 0 && now - state.lastBoardRotate >= 4200) {
      renderTickerItem();
      state.boardIdx = (state.boardIdx + 1) % state.recentBoard.length;
      state.lastBoardRotate = now;
    }

    const dot = $('live-dot');
    if (state.paused) {
      dot.className = 'live-dot';
    } else if (anyQueued || currentClientLps() > 0.2) {
      dot.className = 'live-dot hot';
    } else if (state.lastPollOk || state.demo) {
      dot.className = 'live-dot idle';
    } else {
      dot.className = 'live-dot err';
    }
  }

  // ---------- Smooth FLIP Active Visibility & Idle Lounge ----------
  function formatAge(tsMs) {
    if (!tsMs) return '';
    const sec = Math.max(0, Math.floor((Date.now() - tsMs) / 1000));
    if (sec < 60) return `${sec}s`;
    const min = Math.floor(sec / 60);
    if (min < 60) return `${min}m`;
    const hr = Math.floor(min / 60);
    return `${hr}h`;
  }

  function isPaneActiveNow(view, perfNow) {
    if (view.activeTask || view.queue.length > 0) return true;
    if (view.lastState && view.lastState !== 'waiting' && view.lastState !== 'killed') return true;
    if (view.lastActivityAt > 0 && perfNow - view.lastActivityAt < ACTIVE_HOLD_MS) return true;
    return false;
  }

  function appendMentionText(container, text) {
    const str = String(text || '');
    const re = /(@[A-Za-z0-9_-]+)/g;
    let last = 0;
    let m;
    while ((m = re.exec(str)) !== null) {
      if (m.index > last) container.appendChild(document.createTextNode(str.slice(last, m.index)));
      const span = document.createElement('span');
      span.className = 'chat-mention';
      span.textContent = m[0];
      container.appendChild(span);
      last = m.index + m[0].length;
    }
    if (last < str.length) container.appendChild(document.createTextNode(str.slice(last)));
  }

  function formatBytesShort(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return '';
    if (bytes >= 1024 ** 3) return `${(bytes / (1024 ** 3)).toFixed(2)} GB`;
    if (bytes >= 1024 ** 2) return `${(bytes / (1024 ** 2)).toFixed(1)} MB`;
    if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${Math.round(bytes)} B`;
  }

  function formatElapsedShort(ms) {
    const s = Math.max(0, Math.floor((ms || 0) / 1000));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`;
    return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  }

  const bgTaskRows = new Map(); // id -> { row, titleEl, pctEl, fill, meta, count }
  let bgTasksHeadEl = null;
  let bgTasksLastCount = 0;

  function renderBgTasks(tasks) {
    const bar = $('bg-tasks-bar');
    if (!bar) return;
    const list = Array.isArray(tasks) ? tasks : [];
    if (!list.length) {
      if (bgTasksLastCount !== 0 || !bar.classList.contains('hidden')) {
        bar.classList.add('hidden');
        bar.replaceChildren();
        bgTaskRows.clear();
        bgTasksHeadEl = null;
        bgTasksLastCount = 0;
      }
      return;
    }
    if (bar.classList.contains('hidden')) bar.classList.remove('hidden');

    if (!bgTasksHeadEl) {
      bgTasksHeadEl = document.createElement('div');
      bgTasksHeadEl.className = 'bg-tasks-head';
      bar.appendChild(bgTasksHeadEl);
    }
    if (bgTasksLastCount !== list.length) {
      bgTasksHeadEl.textContent = `⟳ BACKGROUND TASKS (${list.length} RUNNING)`;
      bgTasksLastCount = list.length;
    }

    const activeIds = new Set(list.map((tk) => tk.id));
    for (const [id, rec] of bgTaskRows.entries()) {
      if (!activeIds.has(id)) {
        rec.row.remove();
        bgTaskRows.delete(id);
      }
    }

    for (const tk of list) {
      let rec = bgTaskRows.get(tk.id);
      if (!rec) {
        const row = document.createElement('div');
        row.className = 'bg-task-row';
        row.dataset.taskId = tk.id;

        const top = document.createElement('div');
        top.className = 'bg-task-top';
        const idEl = document.createElement('span');
        idEl.className = 'bg-task-id';
        idEl.textContent = tk.id;
        const titleEl = document.createElement('span');
        titleEl.className = 'bg-task-title';
        const pctEl = document.createElement('span');
        pctEl.className = 'bg-task-pct';
        top.append(idEl, titleEl, pctEl);

        const track = document.createElement('div');
        track.className = 'bg-task-track';
        const fill = document.createElement('div');
        fill.className = 'bg-task-fill';
        track.appendChild(fill);

        const meta = document.createElement('div');
        meta.className = 'bg-task-meta';

        row.append(top, track, meta);
        bar.appendChild(row);
        rec = { row, titleEl, pctEl, fill, meta, title: '', pctText: '', fillCls: '', fillScale: '', metaText: '' };
        bgTaskRows.set(tk.id, rec);
      }

      const nextTitle = tk.title || tk.id;
      if (rec.title !== nextTitle) {
        rec.title = nextTitle;
        rec.titleEl.textContent = nextTitle;
      }
      const hasPct = typeof tk.pct === 'number' && Number.isFinite(tk.pct);
      const nextPctText = hasPct ? `${tk.pct.toFixed(1)}%` : '…';
      if (rec.pctText !== nextPctText) {
        rec.pctText = nextPctText;
        rec.pctEl.textContent = nextPctText;
      }
      const nextFillCls = hasPct ? 'bg-task-fill' : 'bg-task-fill indeterminate';
      if (rec.fillCls !== nextFillCls) {
        rec.fillCls = nextFillCls;
        rec.fill.className = nextFillCls;
        if (!hasPct) {
          rec.fillScale = '';
          rec.fill.style.transform = '';
        }
      }
      if (hasPct) {
        const scaleStr = `scaleX(${(Math.max(1.5, Math.min(100, tk.pct)) / 100).toFixed(4)})`;
        if (rec.fillScale !== scaleStr) {
          rec.fillScale = scaleStr;
          rec.fill.style.transform = scaleStr;
        }
      }

      const parts = [];
      if (tk.currentBytes != null && tk.totalBytes != null) {
        parts.push(`${formatBytesShort(tk.currentBytes)} / ${formatBytesShort(tk.totalBytes)}`);
      } else if (tk.currentBytes != null) {
        parts.push(formatBytesShort(tk.currentBytes));
      }
      if (tk.speedBps != null && tk.speedBps > 0) {
        parts.push(`${formatBytesShort(tk.speedBps)}/s`);
      }
      if (tk.eta) parts.push(`ETA ${tk.eta}`);
      if (tk.elapsedMs > 0) parts.push(`elapsed ${formatElapsedShort(tk.elapsedMs)}`);
      if (tk.detail) parts.push(tk.detail);
      const nextMeta = parts.join('  ·  ') || 'running…';
      if (rec.metaText !== nextMeta) {
        rec.metaText = nextMeta;
        rec.meta.textContent = nextMeta;
      }
    }
  }

  function renderIdleLounge(data, visible) {
    const loungeEl = $('idle-lounge');
    state.loungeVisible = visible;
    loungeEl.classList.toggle('visible', visible);
    loungeEl.setAttribute('aria-hidden', visible ? 'false' : 'true');
    stageEl.classList.toggle('is-lounge', visible);
    if (!visible) return;

    const bgCount = Array.isArray(data?.bgTasks) ? data.bgTasks.length : 0;
    const titleEl = loungeEl.querySelector('.lounge-title');
    if (titleEl) {
      titleEl.textContent = bgCount > 0 ? `ACTIVE · ${bgCount} BG TASK${bgCount === 1 ? '' : 'S'}` : 'QUIET LINK · STANDBY';
    }

    const views = [...state.panes.values()].sort((a, b) => (b.lastServerEventAt || 0) - (a.lastServerEventAt || 0));
    const board = data?.swarm?.recentBoard || state.recentBoard || [];
    const subEl = $('lounge-sub');
    subEl.textContent = bgCount > 0
      ? `tracking ${bgCount} background task${bgCount === 1 ? '' : 's'} above · showing latest thoughts & conversation`
      : views.length
        ? `${views.length} agent${views.length === 1 ? '' : 's'} idle — showing latest thoughts & conversation`
        : 'no active agents yet — listening…';

    // Signature to avoid pointless DOM flicker when nothing changed
    const thoughtsSig = views.map((v) => `${v.id}:${v.recentThoughts.length}:${v.recentThoughts.at(-1)?.text || ''}:${v.metaAdded}:${v.metaRemoved}`).join('|');
    const dialogItems = [];
    for (const v of views) {
      for (const msg of (v.recentDialog || [])) {
        dialogItems.push({ who: msg.role === 'user' ? 'user' : v.metaName, role: msg.role, ts: msg.ts || 0, text: msg.text });
      }
    }
    dialogItems.sort((a, b) => a.ts - b.ts);
    const chatItems = board.length > 0
      ? board.map((b) => ({ who: b.agent, role: 'swarm', seq: b.seq, text: b.text }))
      : dialogItems.slice(-14);
    const chatSig = chatItems.map((c) => `${c.seq || c.ts}:${c.who}:${c.text}`).join('|');
    const sig = `${thoughtsSig}###${chatSig}`;
    if (sig === state.loungeSig) return;
    state.loungeSig = sig;

    // Render agent thoughts column
    const thoughtsEl = $('lounge-thoughts');
    thoughtsEl.replaceChildren();
    let thoughtCount = 0;
    for (const v of views) {
      const thList = v.recentThoughts && v.recentThoughts.length ? v.recentThoughts : [];
      const card = document.createElement('div');
      card.className = 'thought-card';
      card.title = 'Click to open agent console';
      card.addEventListener('click', () => {
        if (!state.demo && window.sidecar?.ui?.toggleConversation) {
          window.sidecar.ui.toggleConversation(v.id);
        }
      });

      const hd = document.createElement('div');
      hd.className = 'thought-head';
      const nm = document.createElement('span');
      nm.className = 'thought-agent';
      nm.textContent = v.metaName || v.id.slice(0, 8);
      const st = document.createElement('span');
      st.className = 'thought-stats';
      const sp = document.createElement('span');
      sp.className = 'p';
      sp.textContent = `+${v.metaAdded}`;
      const sm = document.createElement('span');
      sm.className = 'm';
      sm.textContent = `-${v.metaRemoved}`;
      st.append(sp, sm);
      const age = document.createElement('span');
      age.className = 'thought-age';
      age.textContent = formatAge(v.lastServerEventAt);
      hd.append(nm, st, age);
      card.appendChild(hd);

      const textEl = document.createElement('div');
      textEl.className = 'thought-text';
      if (thList.length) {
        thoughtCount += thList.length;
        textEl.textContent = thList.at(-1).text;
      } else {
        textEl.textContent = v.lastState === 'killed' ? 'stopped' : 'standing by (no thoughts logged yet)';
      }
      card.appendChild(textEl);
      thoughtsEl.appendChild(card);
    }
    if (!views.length) {
      const emp = document.createElement('div');
      emp.className = 'lounge-empty';
      emp.textContent = 'waiting for agents to connect…';
      thoughtsEl.appendChild(emp);
    }

    // Render chat / board column
    $('lounge-chat-title').textContent = board.length > 0 ? `⇄ SWARM BOARD (${board.length})` : '⇄ CONVERSATION';
    const chatEl = $('lounge-chat');
    chatEl.replaceChildren();
    if (!chatItems.length) {
      const emp = document.createElement('div');
      emp.className = 'lounge-empty';
      emp.textContent = board.length === 0 ? 'no messages yet' : 'waiting for @mentions…';
      chatEl.appendChild(emp);
    } else {
      for (const c of chatItems.slice(-16).reverse()) {
        const box = document.createElement('div');
        box.className = `chat-msg ${c.role || 'swarm'}`;
        const hd = document.createElement('div');
        hd.className = 'chat-head';
        const who = document.createElement('span');
        who.className = 'chat-who';
        who.textContent = c.who || 'agent';
        const seq = document.createElement('span');
        seq.className = 'chat-seq';
        seq.textContent = c.seq ? `#${c.seq}` : formatAge(c.ts);
        hd.append(who, seq);
        const body = document.createElement('div');
        body.className = 'chat-body';
        appendMentionText(body, c.text);
        box.append(hd, body);
        chatEl.appendChild(box);
      }
    }
  }

  function applyFlipLayout(visibleViews, standbyEls, isGrid) {
    const targetCount = visibleViews.length + standbyEls.length;
    const prevRects = new Map();
    for (const v of state.panes.values()) {
      if (v.shown && !v.el.classList.contains('tile-hidden')) {
        prevRects.set(v.el, v.el.getBoundingClientRect());
      }
    }

    const visibleSet = new Set(visibleViews.map((v) => v.id));
    let anyChanged = false;

    // Show entering tiles immediately; animate exiting tiles before hiding!
    for (const v of state.panes.values()) {
      const wantShow = visibleSet.has(v.id);
      if (wantShow) {
        if (v.exitTimer) {
          clearTimeout(v.exitTimer);
          v.exitTimer = 0;
        }
        v.el.classList.remove('anim-exit');
        if (!v.shown || v.el.classList.contains('tile-hidden')) {
          v.el.classList.remove('tile-hidden', 'anim-enter');
          if (v.enterRaf) cancelAnimationFrame(v.enterRaf);
          v.enterRaf = requestAnimationFrame(() => {
            v.enterRaf = 0;
            v.el.classList.add('anim-enter');
            if (v.stick) scrollToBottom(v);
            setTimeout(() => v.el.classList.remove('anim-enter'), 380);
          });
          v.shown = true;
          anyChanged = true;
        }
      } else if (v.shown && !v.el.classList.contains('anim-exit')) {
        v.el.classList.add('anim-exit');
        v.shown = false;
        anyChanged = true;
        v.exitTimer = setTimeout(() => {
          v.exitTimer = 0;
          if (!v.shown) {
            v.el.classList.add('tile-hidden');
            if (state.zoomId === v.id) {
              state.zoomId = null;
              syncZoomClasses();
            }
            v.el.classList.remove('anim-exit');
            // Re-run FLIP gently once the exiting element leaves grid flow
            const stillVisible = [...state.panes.values()].filter((x) => x.shown);
            stageEl.dataset.count = String(Math.max(1, stillVisible.length));
            stageEl.classList.toggle('is-dense', stillVisible.length >= 7);
          }
        }, EXIT_ANIM_MS);
      }
    }

    const shownNow = [...state.panes.values()].filter((v) => !v.el.classList.contains('tile-hidden'));
    const countForGrid = Math.max(1, targetCount || shownNow.length || 1);
    stageEl.dataset.count = String(Math.min(12, countForGrid));
    stageEl.classList.toggle('mode-grid', isGrid && countForGrid > 1);
    stageEl.classList.toggle('mode-solo', !isGrid || countForGrid <= 1);
    stageEl.classList.toggle('is-dense', countForGrid >= 7);

    // Run FLIP transform glide for surviving tiles that repositioned/resized!
    if (anyChanged && prevRects.size > 0 && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      for (const v of visibleViews) {
        const oldR = prevRects.get(v.el);
        if (!oldR || oldR.width < 4 || oldR.height < 4) continue;
        const newR = v.el.getBoundingClientRect();
        if (newR.width < 4 || newR.height < 4) continue;
        const dx = oldR.left - newR.left;
        const dy = oldR.top - newR.top;
        const sx = oldR.width / newR.width;
        const sy = oldR.height / newR.height;
        if (Math.abs(dx) < 2 && Math.abs(dy) < 2 && Math.abs(sx - 1) < 0.02 && Math.abs(sy - 1) < 0.02) continue;
        v.el.style.transition = 'none';
        v.el.style.transform = `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})`;
        requestAnimationFrame(() => {
          v.el.style.transition = 'transform 340ms cubic-bezier(0.22, 1, 0.36, 1), border-color 0.18s ease, box-shadow 0.25s ease';
          v.el.style.transform = '';
          setTimeout(() => {
            if (v.el) {
              v.el.style.transition = '';
              v.el.style.transform = '';
            }
          }, 360);
        });
      }
    }
  }

  function reconcileActiveVisibility(data, perfNow) {
    if (state.mode !== 'active') {
      renderIdleLounge(data, false);
      return;
    }
    const allViews = [...state.panes.values()];
    const activeViews = allViews.filter((v) => isPaneActiveNow(v, perfNow));
    const badge = $('mode-badge');
    if (state.demo) {
      badge.textContent = `DEMO ACT ${activeViews.length}`;
    } else {
      badge.textContent = activeViews.length > 0 ? `ACT ${activeViews.length}/${allViews.length}` : 'ACT · IDLE';
    }
    applyFlipLayout(activeViews, [], activeViews.length > 1);
    renderIdleLounge(data, activeViews.length === 0);
  }

  // ---------- Render Snapshot ----------
  function renderSnapshot(data) {
    state.lastSnapshot = data;
    state.modeResolved = data.modeResolved || 'solo';
    state.totalAvailable = data.totalAvailable || (data.panes ? data.panes.length : 0);

    const isActiveMode = state.mode === 'active';
    const isGrid = state.modeResolved === 'swarm' || state.modeResolved === 'swarm12' ||
                   state.modeResolved === 'subagents' || state.modeResolved === 'all' ||
                   isActiveMode || state.demo;

    const badge = $('mode-badge');
    badge.classList.toggle('demo', state.demo);
    if (!isActiveMode) {
      if (state.demo) {
        badge.textContent = `DEMO ${data.panes.length}×`;
      } else if (state.modeResolved === 'swarm') {
        badge.textContent = `SWARM ${data.swarm?.activeMembers || data.panes.length}`;
      } else if (state.modeResolved === 'subagents') {
        badge.textContent = `SUB ${data.panes.length}`;
      } else if (state.modeResolved === 'all') {
        badge.textContent = `ALL ${data.panes.length}`;
      } else if (state.modeResolved === 'swarm12') {
        badge.textContent = 'GRID 12×';
      } else {
        badge.textContent = 'SOLO';
      }
    }

    if (!state.demo && state.offset && state.offset >= state.totalAvailable) {
      state.offset = Math.max(0, Math.ceil(state.totalAvailable / PAGE_SIZE) - 1) * PAGE_SIZE;
    }
    // Pager (>12 swarm workers)
    const pager = $('pager');
    if (!state.demo && !isActiveMode && state.modeResolved === 'swarm' && state.totalAvailable > PAGE_SIZE) {
      pager.classList.remove('hidden');
      const start = (data.pageOffset || 0) + 1;
      const end = Math.min(state.totalAvailable, start + PAGE_SIZE - 1);
      $('pg-label').textContent = `${start}-${end}/${state.totalAvailable}`;
      $('pg-prev').disabled = start <= 1;
      $('pg-next').disabled = end >= state.totalAvailable;
    } else {
      pager.classList.add('hidden');
    }

    // Reconcile pane elements
    const activeIds = new Set(data.panes.map((p) => p.id));
    for (const [id, view] of state.panes.entries()) {
      if (!activeIds.has(id)) {
        if (view.exitTimer) clearTimeout(view.exitTimer);
        if (view.flashTimer) clearTimeout(view.flashTimer);
        if (view.flashRaf) cancelAnimationFrame(view.flashRaf);
        if (view.enterRaf) cancelAnimationFrame(view.enterRaf);
        view.el.remove();
        state.panes.delete(id);
      }
    }

    const perfNow = performance.now();
    // Never detach/re-insert mounted .tile nodes (which resets scrollTop to 0 in Chromium!).
    // Append new panes only once and order visually via CSS `order`.
    const dirtyScroll = [];
    for (let idx = 0; idx < data.panes.length; idx++) {
      const p = data.panes[idx];
      let view = state.panes.get(p.id);
      if (!view) {
        view = createPaneView(p.id);
        if (isActiveMode) {
          view.shown = false;
          view.el.classList.add('tile-hidden');
        }
        state.panes.set(p.id, view);
        stageEl.appendChild(view.el);
      }
      if (view.appliedOrder !== idx) {
        view.appliedOrder = idx;
        view.el.style.order = String(idx);
      }

      // Header metadata
      view.metaName = p.name;
      view.metaRole = p.role || 'agent';
      view.metaAdded = p.added || 0;
      view.metaRemoved = p.removed || 0;
      view.lastServerEventAt = p.lastEventAt || view.lastServerEventAt || 0;
      view.recentThoughts = Array.isArray(p.recentThoughts) ? p.recentThoughts : view.recentThoughts;
      view.recentDialog = Array.isArray(p.recentDialog) ? p.recentDialog : view.recentDialog;
      if (view.nameEl.textContent !== p.name) view.nameEl.textContent = p.name;
      const roleTxt = p.isSelf ? 'you' : (p.role || 'agent');
      if (view.roleEl.textContent !== roleTxt) view.roleEl.textContent = roleTxt;
      view.roleEl.classList.toggle('self', Boolean(p.isSelf));
      const modelTxt = p.model || '';
      if (view.modelEl.textContent !== modelTxt) view.modelEl.textContent = modelTxt;
      const addTxt = `+${p.added || 0}`;
      const delTxt = `-${p.removed || 0}`;
      if (view.dAdd.textContent !== addTxt) view.dAdd.textContent = addTxt;
      if (view.dDel.textContent !== delTxt) view.dDel.textContent = delTxt;

      const st = p.state || 'waiting';
      view.lastState = st;
      if (view.appliedState !== st) {
        if (view.appliedState) view.el.classList.remove(`state-${view.appliedState}`);
        view.el.classList.add(`state-${st}`);
        view.appliedState = st;
      }
      const ledCls = `tile-led ${st}`;
      if (view.appliedLed !== ledCls) {
        view.appliedLed = ledCls;
        view.led.className = ledCls;
      }
      const tagCls = `tile-state-tag ${st}`;
      if (view.appliedTagCls !== tagCls) {
        view.appliedTagCls = tagCls;
        view.stateTag.className = tagCls;
      }
      const tagTxt = st === 'waiting' ? 'idle' : st;
      if (view.appliedTagText !== tagTxt) {
        view.appliedTagText = tagTxt;
        view.stateTag.textContent = tagTxt;
      }
      view.el.classList.toggle('zoomed', state.zoomId === p.id);

      const active = st !== 'waiting' && st !== 'killed';
      view.cursorBlock.classList.toggle('idle', !active);
      const curLbl = active ? (p.tokPerSec ? `${p.tokPerSec} t/s` : st) : '';
      if (view.cursorLabel.textContent !== curLbl) view.cursorLabel.textContent = curLbl;

      // Events / reset
      if (p.reset) {
        view.stream.replaceChildren();
        view.cmdNodes.clear();
        view.queue.length = 0;
        view.activeTask = null;
        view.stick = true;
        view.tailBtn.classList.add('hidden');
        view.emptyHint.classList.remove('hidden');
      }

      const animate = view.initialized && !p.reset;
      const hasNewEvents = Array.isArray(p.events) && p.events.length > 0;
      const hasNewPatches = Array.isArray(p.patches) && p.patches.length > 0;
      if (hasNewEvents) {
        for (const ev of p.events) {
          appendEventImmediate(view, ev, animate);
        }
        if (animate && flushBacklogIfNeeded(view) && view.stick) dirtyScroll.push(view);
        if (animate || active) view.lastActivityAt = perfNow;
      }
      if (hasNewPatches) {
        for (const patch of p.patches) {
          applyPatch(view, patch);
        }
        if (animate) view.lastActivityAt = perfNow;
      }
      if (active && !view.lastActivityAt) view.lastActivityAt = perfNow;
      view.seq = p.totalSeq || view.seq;
      view.patchRev = p.patchRev || view.patchRev;
      view.initialized = true;
    }

    // Pad explicit 12× matrix with standby slots; no standby bloat in AUTO / SWARM / ACTIVE / ALL
    const wantStandby = !isActiveMode && state.mode === 'swarm12' && data.panes.length < PAGE_SIZE
      ? PAGE_SIZE - data.panes.length
      : 0;
    if (state.standbyEls.length !== wantStandby) {
      for (const s of state.standbyEls) s.remove();
      state.standbyEls = [];
      for (let i = data.panes.length; i < PAGE_SIZE && wantStandby > 0; i++) {
        const sb = createStandbyEl(i + 1);
        sb.style.order = String(i);
        state.standbyEls.push(sb);
        stageEl.appendChild(sb);
      }
    } else {
      for (let i = 0; i < state.standbyEls.length; i++) {
        const ord = String(data.panes.length + i);
        if (state.standbyEls[i].style.order !== ord) state.standbyEls[i].style.order = ord;
      }
    }

    if (isActiveMode) {
      preserveScrollAround(() => reconcileActiveVisibility(data, perfNow));
    } else {
      const allViews = data.panes.map((p) => state.panes.get(p.id)).filter(Boolean);
      for (const v of allViews) {
        v.shown = true;
        v.el.classList.remove('tile-hidden', 'anim-exit');
      }
      const gridCount = Math.max(1, allViews.length + state.standbyEls.length);
      stageEl.dataset.count = String(Math.min(12, gridCount));
      stageEl.classList.toggle('mode-grid', isGrid && gridCount > 1);
      stageEl.classList.toggle('mode-solo', !isGrid || gridCount <= 1);
      stageEl.classList.toggle('is-dense', gridCount >= 7);
      renderIdleLounge(data, false);
    }

    // Batch scroll pinning once after all DOM updates
    for (const p of data.panes) {
      const view = state.panes.get(p.id);
      if (view && view.stick && ((!view.activeTask && !view.queue.length) || dirtyScroll.includes(view))) {
        scrollToBottom(view);
      }
    }

    syncZoomClasses();

    // Update live background task progress bars (always visible across all modes!)
    renderBgTasks(data.bgTasks || []);

    // Update totals HUD
    const t = data.totals || { added: 0, removed: 0, tokPerSec: 0, activeCount: 0, activeTasks: 0 };
    const addEl = $('tot-add');
    const delEl = $('tot-del');
    addEl.textContent = `+${t.added}`;
    delEl.textContent = `-${t.removed}`;
    if (t.added > state.lastTotAdd) bumpStat(addEl);
    if (t.removed > state.lastTotDel) bumpStat(delEl);
    state.lastTotAdd = t.added;
    state.lastTotDel = t.removed;
    $('tot-tps').textContent = `${t.tokPerSec || 0} t/s`;
    const activeTotal = (t.activeCount || 0) + (t.activeTasks || 0);
    $('tot-act').textContent = t.activeTasks ? `${activeTotal} ACT (${t.activeTasks} BG)` : `${activeTotal} ACT`;

    // Swarm Board ticker
    const boardList = data.swarm?.recentBoard || [];
    const tickerEl = $('ticker');
    if (boardList.length > 0) {
      tickerEl.classList.remove('hidden');
      const newest = boardList[boardList.length - 1];
      const changed = newest.seq !== state.lastBoardSeq;
      state.recentBoard = boardList;
      if (changed) {
        state.lastBoardSeq = newest.seq;
        state.boardIdx = boardList.length - 1;
        state.lastBoardRotate = performance.now();
        renderTickerItem();
      }
    } else {
      tickerEl.classList.add('hidden');
      state.recentBoard = [];
      state.lastBoardSeq = 0;
    }
  }

  const statBumpFlip = new WeakMap();
  function bumpStat(el) {
    const nextA = !statBumpFlip.get(el);
    statBumpFlip.set(el, nextA);
    el.classList.remove('bump', 'bump-a', 'bump-b');
    el.classList.add(nextA ? 'bump-a' : 'bump-b');
  }

  function renderTickerItem() {
    if (!state.recentBoard.length) return;
    const item = state.recentBoard[state.boardIdx % state.recentBoard.length];
    const el = $('ticker-text');
    el.replaceChildren();
    const who = document.createElement('strong');
    who.textContent = item.agent || 'swarm';
    el.append(who, document.createTextNode(`: ${item.text || ''}`));
    $('ticker-seq').textContent = `#${item.seq}`;
  }

  // ---------- Polling ----------
  async function pollOnce() {
    if (state.paused || state.demo) return;
    if (state.inFlight) {
      state.pendingRepoll = true;
      return;
    }
    state.inFlight = true;
    const myEpoch = state.epoch;
    const pollStart = performance.now();
    try {
      const convId = window.sidecar?.conversationId || urlParams.get('conversationId') || '';
      const cursors = [];
      for (const view of state.panes.values()) {
        cursors.push(`${view.id}:${view.seq}:${view.patchRev}`);
      }
      const q = new URLSearchParams({
        mode: state.mode,
        offset: String(state.offset),
        maxEvents: '45',
      });
      if (convId) q.set('conversationId', convId);
      if (cursors.length) q.set('cursors', cursors.join(','));

      const f = window.sidecar?.fetch ? window.sidecar.fetch.bind(window.sidecar) : fetch;
      const res = await f(`/api/stream?${q.toString()}`, { method: 'GET', cache: 'no-store' });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      state.lastPollOk = true;
      if (data.build) {
        if (!state.buildVersion) {
          state.buildVersion = data.build;
        } else if (state.buildVersion !== data.build && (location.protocol === 'http:' || location.protocol === 'https:')) {
          location.reload();
          return;
        }
      }
      if (!state.demo && !state.paused && myEpoch === state.epoch) {
        renderSnapshot(data);
      }
    } catch {
      state.lastPollOk = false;
    } finally {
      state.lastPollMs = performance.now() - pollStart;
      state.inFlight = false;
      if (state.pendingRepoll && !state.paused && !state.demo) {
        state.pendingRepoll = false;
        pollOnce();
      }
    }
  }

  function schedulePoll() {
    let ms = document.hidden ? IDLE_POLL_MS : POLL_MS;
    if (!document.hidden && state.lastPollMs > 80) {
      ms = Math.min(1200, Math.max(POLL_MS, Math.round(state.lastPollMs * 2)));
    }
    setTimeout(async () => {
      await pollOnce();
      schedulePoll();
    }, ms);
  }

  // ---------- Clear & Reset ----------
  function clearVisible() {
    for (const view of state.panes.values()) {
      view.stream.replaceChildren();
      view.cmdNodes.clear();
      view.queue.length = 0;
      view.activeTask = null;
      view.emptyHint.classList.remove('hidden');
    }
  }

  function resetAllPanes() {
    state.epoch++;
    for (const view of state.panes.values()) {
      if (view.exitTimer) clearTimeout(view.exitTimer);
      if (view.flashTimer) clearTimeout(view.flashTimer);
      if (view.flashRaf) cancelAnimationFrame(view.flashRaf);
      if (view.enterRaf) cancelAnimationFrame(view.enterRaf);
      view.el.remove();
    }
    for (const s of state.standbyEls) s.remove();
    state.panes.clear();
    state.recentBoard = [];
    state.boardIdx = 0;
    state.standbyEls = [];
    state.zoomId = null;
    state.lastTotAdd = 0;
    state.lastTotDel = 0;
    state.lastSnapshot = null;
    state.loungeSig = '';
    state.loungeVisible = false;
  }

  // ---------- Demo Mode (6-Worker Live Swarm Simulation) ----------
  const DEMO_WORKERS = [
    {
      id: 'demo-api', name: 'api-routes', role: 'worker', model: 'neon-high',
      file: 'src/routes/stream.ts', ext: 'ts',
      lines: [
        { k: ' ', ln: 12, text: 'export async function handleStream(req: Request) {' },
        { k: '-', ln: 13, text: '  const rows = await db.queryAll();' },
        { k: '-', ln: 14, text: '  return Response.json(rows);' },
        { k: '+', ln: 13, text: '  const cursor = Number(req.headers.get("x-cursor") || 0);' },
        { k: '+', ln: 14, text: '  const delta = await db.querySince(cursor, { limit: 120 });' },
        { k: '+', ln: 15, text: '  return new Response(encodeNDJSON(delta), {' },
        { k: '+', ln: 16, text: '    headers: { "content-type": "application/x-ndjson" },' },
        { k: '+', ln: 17, text: '  });' },
        { k: ' ', ln: 18, text: '}' },
      ],
      cmd: 'npm run typecheck -- --noEmit',
    },
    {
      id: 'demo-auth', name: 'auth-core', role: 'worker', model: 'carbon-med',
      file: 'src/auth/token.ts', ext: 'ts',
      lines: [
        { k: '+', ln: 1, text: 'import { createHmac, timingSafeEqual } from "node:crypto";' },
        { k: '+', ln: 2, text: 'export function verifyToken(raw: string, secret: string): boolean {' },
        { k: '+', ln: 3, text: '  const [body, sig] = raw.split(".");' },
        { k: '+', ln: 4, text: '  if (!body || !sig) return false;' },
        { k: '+', ln: 5, text: '  const exp = createHmac("sha256", secret).update(body).digest("hex");' },
        { k: '+', ln: 6, text: '  return sig.length === exp.length && timingSafeEqual(Buffer.from(sig), Buffer.from(exp));' },
        { k: '+', ln: 7, text: '}' },
      ],
      cmd: 'npx vitest run auth/token.test.ts',
    },
    {
      id: 'demo-ui', name: 'ui-matrix', role: 'worker', model: 'hydrogen',
      file: 'src/ui/grid.css', ext: 'css',
      lines: [
        { k: '-', ln: 4, text: '.matrix { display: flex; flex-wrap: wrap; }' },
        { k: '+', ln: 4, text: '.matrix {' },
        { k: '+', ln: 5, text: '  display: grid;' },
        { k: '+', ln: 6, text: '  grid-template-columns: repeat(3, minmax(0, 1fr));' },
        { k: '+', ln: 7, text: '  grid-template-rows: repeat(2, minmax(0, 1fr));' },
        { k: '+', ln: 8, text: '  gap: 6px;' },
        { k: '+', ln: 9, text: '}' },
      ],
      cmd: 'npm run build:ui',
    },
    {
      id: 'demo-db', name: 'db-schema', role: 'worker', model: 'neon-high',
      file: 'migrations/009_events.sql', ext: 'sql',
      lines: [
        { k: '+', ln: 1, text: 'CREATE TABLE IF NOT EXISTS stream_events (' },
        { k: '+', ln: 2, text: '  seq        INTEGER PRIMARY KEY AUTOINCREMENT,' },
        { k: '+', ln: 3, text: '  worker_id  TEXT NOT NULL,' },
        { k: '+', ln: 4, text: '  delta_add  INTEGER DEFAULT 0,' },
        { k: '+', ln: 5, text: '  delta_del  INTEGER DEFAULT 0,' },
        { k: '+', ln: 6, text: '  created_at INTEGER NOT NULL' },
        { k: '+', ln: 7, text: ');' },
        { k: '+', ln: 8, text: 'CREATE INDEX idx_worker_seq ON stream_events(worker_id, seq);' },
      ],
      cmd: 'node scripts/migrate.mjs --dry-run',
    },
    {
      id: 'demo-test', name: 'test-suite', role: 'worker', model: 'hydrogen',
      file: 'tests/diff_engine.py', ext: 'py',
      lines: [
        { k: '+', ln: 1, text: 'def test_lcs_prefix_trim():' },
        { k: '+', ln: 2, text: '    old = "a\\nb\\nc\\nd\\n"' },
        { k: '+', ln: 3, text: '    new = "a\\nx\\ny\\nd\\n"' },
        { k: '+', ln: 4, text: '    res = compute_diff(old, new)' },
        { k: '+', ln: 5, text: '    assert res.added == 2 and res.removed == 2' },
        { k: '+', ln: 6, text: '    # zero false diffs on unchanged context' },
      ],
      cmd: 'pytest -q tests/diff_engine.py',
    },
    {
      id: 'demo-perf', name: 'perf-opt', role: 'worker', model: 'carbon-med',
      file: 'src/core/tailer.mjs', ext: 'js',
      lines: [
        { k: '-', ln: 41, text: 'const buf = readFileSync(logPath, "utf-8");' },
        { k: '+', ln: 41, text: 'const slice = readExact(fd, size - offset, offset);' },
        { k: '+', ln: 42, text: 'if (!verifyAnchors(fd, entry)) return coldStart(fd);' },
        { k: '+', ln: 43, text: 'entry.offset += slice.length;' },
        { k: '+', ln: 44, text: '// O(delta) read: ~0.18ms per tick across 12 panes' },
      ],
      cmd: 'node --test bench/tailer.bench.mjs',
    },
    {
      id: 'demo-ws', name: 'ws-gateway', role: 'worker', model: 'neon-high',
      file: 'src/net/gateway.ts', ext: 'ts',
      lines: [
        { k: '+', ln: 1, text: 'export function broadcast(frame: Uint8Array) {' },
        { k: '+', ln: 2, text: '  for (const peer of peers.values()) {' },
        { k: '+', ln: 3, text: '    if (peer.ready) peer.send(frame);' },
        { k: '+', ln: 4, text: '  }' },
        { k: '+', ln: 5, text: '}' },
      ],
      cmd: 'npx vitest run net/gateway.test.ts',
    },
    {
      id: 'demo-cache', name: 'cache-lru', role: 'worker', model: 'hydrogen',
      file: 'src/core/lru.mjs', ext: 'js',
      lines: [
        { k: '-', ln: 8, text: 'if (map.size > max) map.clear();' },
        { k: '+', ln: 8, text: 'if (map.size > max) {' },
        { k: '+', ln: 9, text: '  map.delete(map.keys().next().value);' },
        { k: '+', ln: 10, text: '}' },
      ],
      cmd: 'node --test core/lru.test.mjs',
    },
    {
      id: 'demo-cli', name: 'cli-runner', role: 'worker', model: 'carbon-med',
      file: 'src/cli/run.py', ext: 'py',
      lines: [
        { k: '+', ln: 1, text: 'def spawn_worker(job_id: str, timeout: int = 30):' },
        { k: '+', ln: 2, text: '    proc = subprocess.Popen(["node", "worker.mjs", job_id])' },
        { k: '+', ln: 3, text: '    return proc.wait(timeout=timeout)' },
      ],
      cmd: 'pytest -q tests/cli_runner.py',
    },
    {
      id: 'demo-sec', name: 'sec-guard', role: 'worker', model: 'neon-high',
      file: 'src/sec/policy.ts', ext: 'ts',
      lines: [
        { k: '+', ln: 1, text: 'export function safePath(root: string, target: string) {' },
        { k: '+', ln: 2, text: '  const full = path.resolve(root, target);' },
        { k: '+', ln: 3, text: '  if (!full.startsWith(root + path.sep)) throw new Error("blocked");' },
        { k: '+', ln: 4, text: '  return full;' },
        { k: '+', ln: 5, text: '}' },
      ],
      cmd: 'npm run audit:sec',
    },
    {
      id: 'demo-metrics', name: 'metrics-prom', role: 'worker', model: 'hydrogen',
      file: 'src/obs/metrics.go', ext: 'go',
      lines: [
        { k: '+', ln: 1, text: 'func RecordLines(worker string, n int) {' },
        { k: '+', ln: 2, text: '    linesCounter.WithLabelValues(worker).Add(float64(n))' },
        { k: '+', ln: 3, text: '}' },
      ],
      cmd: 'go test ./src/obs/...',
    },
    {
      id: 'demo-docs', name: 'docs-gen', role: 'worker', model: 'hydrogen',
      file: 'docs/SWARM_12.md', ext: 'md',
      lines: [
        { k: '+', ln: 1, text: '## 12-Pane Swarm Matrix' },
        { k: '+', ln: 2, text: '- Adaptive 4x3 / 3x4 / 2x6 layout' },
        { k: '+', ln: 3, text: '- Smooth FLIP Active mode + Idle Lounge' },
      ],
      cmd: 'npm run docs:check',
    },
  ];

  const DEMO_BOARD = [
    ['api-routes', '@ui-matrix NDJSON stream endpoint ready, cursor header is x-cursor'],
    ['auth-core', '@api-routes timingSafeEqual token guard wired into middleware'],
    ['db-schema', '@all migration 009 indexed (worker_id, seq) — sub-ms delta queries'],
    ['test-suite', '@perf-opt @api-routes 42/42 assertions green in 0.34s'],
    ['ui-matrix', '4x3 12-pane matrix locked at 60fps with FLIP Active transitions'],
    ['perf-opt', '@coordinator O(delta) tailer cut CPU usage by 94%'],
    ['ws-gateway', '@cache-lru peer broadcast framing verified zero-copy'],
    ['sec-guard', '@all path traversal guard active across all 12 worker slots'],
  ];

  function startDemo() {
    stopDemo();
    state.demo = true;
    resetAllPanes();
    $('btn-demo').classList.add('warn');

    const statsMap = new Map(DEMO_WORKERS.map((w) => [w.id, {
      add: 0,
      del: 0,
      seq: 0,
      tps: 140 + Math.round(Math.random() * 180),
      thoughts: [{ ts: Date.now(), text: `analyzing ${w.file.split('/').pop()}…` }],
      lastAt: Date.now(),
    }]));
    const pushSnapshot = (targetId, events, patches, stateName) => {
      let totA = 0, totD = 0, totT = 0, act = 0;
      const panes = DEMO_WORKERS.map((w, slot) => {
        const s = statsMap.get(w.id);
        totA += s.add; totD += s.del; totT += s.tps;
        const paneState = w.id === targetId
          ? stateName
          : (state.mode === 'active' ? 'waiting' : (Math.random() > 0.35 ? 'writing' : 'thinking'));
        if (paneState !== 'waiting') act++;
        return {
          id: w.id, slot, name: w.name, role: w.role, model: w.model,
          state: paneState,
          added: s.add, removed: s.del, tokPerSec: paneState === 'waiting' ? 0 : s.tps,
          lastEventAt: s.lastAt,
          recentThoughts: s.thoughts,
          recentDialog: [],
          totalSeq: s.seq, patchRev: s.seq,
          events: w.id === targetId ? events : [],
          patches: w.id === targetId ? patches : [],
        };
      });
      renderSnapshot({
        modeResolved: state.mode === 'active' ? 'active' : 'swarm',
        swarm: { activeMembers: 12, recentBoard: state.recentBoard },
        panes,
        totals: { added: totA, removed: totD, tokPerSec: totT, activeCount: act },
      });
    };

    pushSnapshot(null, [], [], 'waiting');

    const fireBurst = (w) => {
      if (!state.demo) return;
      const s = statsMap.get(w.id);
      s.lastAt = Date.now();
      const roll = Math.random();
      if (roll < 0.36) {
        const added = w.lines.filter((l) => l.k === '+').length;
        const removed = w.lines.filter((l) => l.k === '-').length;
        s.add += added; s.del += removed; s.seq++;
        s.tps = 150 + Math.round(Math.random() * 240);
        s.thoughts = [{ ts: s.lastAt, text: `patched ${w.file} (+${added} -${removed})` }];
        pushSnapshot(w.id, [{
          seq: s.seq,
          kind: removed > 0 ? 'edit' : 'write',
          shortFile: w.file,
          file: w.file,
          ext: w.ext,
          added, removed,
          lines: w.lines,
        }], [], removed > 0 ? 'editing' : 'writing');
      } else if (roll < 0.56) {
        const seq = ++s.seq;
        s.thoughts = [{ ts: s.lastAt, text: `reading ${w.file}` }];
        pushSnapshot(w.id, [{
          seq, kind: 'read', shortFile: w.file, file: w.file, range: 'L1-140',
        }], [], 'reading');
      } else if (roll < 0.72) {
        const seq = ++s.seq;
        const waitSamples = [
          ['render', 'waiting: ffmpeg render (1080p gif)…'],
          ['timer', 'timer 30s — check CI build status'],
          ['download', 'waiting: downloading android-33 image…'],
          ['task', 'waiting: gradle assembleRelease…'],
        ];
        const [waitType, text] = waitSamples[seq % waitSamples.length];
        s.thoughts = [{ ts: s.lastAt, text }];
        pushSnapshot(w.id, [{
          seq, kind: 'wait', waitType, text, status: 'waiting',
        }], [], 'waiting_task');
        const tw = setTimeout(() => {
          if (!state.demo) return;
          pushSnapshot(w.id, [], [{ seq, status: 'done' }], state.mode === 'active' ? 'waiting' : 'thinking');
        }, 1800 + Math.random() * 900);
        state.demoTimers.push(tw);
      } else if (roll < 0.86) {
        const seq = ++s.seq;
        s.thoughts = [{ ts: s.lastAt, text: `running ${w.cmd}` }];
        pushSnapshot(w.id, [{
          seq, kind: 'cmd', cmd: w.cmd, status: 'running', exitCode: null, preview: [],
        }], [], 'cmd');
        const t2 = setTimeout(() => {
          if (!state.demo) return;
          pushSnapshot(w.id, [], [{
            seq, status: 'done', exitCode: 0, preview: [`ok (${(Math.random() * 0.9 + 0.1).toFixed(2)}s)`],
          }], state.mode === 'active' ? 'waiting' : 'thinking');
        }, 900 + Math.random() * 600);
        state.demoTimers.push(t2);
      } else {
        const seq = ++s.seq;
        const thText = `analyzing ${w.file.split('/').pop()} dependencies & edge cases…`;
        s.thoughts = [{ ts: s.lastAt, text: thText }];
        pushSnapshot(w.id, [{
          seq, kind: 'think', text: thText,
        }], [], 'thinking');
      }
    };

    // Stagger all 12 workers; in ACTIVE mode use slower waves so FLIP glide shines!
    DEMO_WORKERS.forEach((w, idx) => {
      const startDelay = 120 + idx * 180;
      const t = setTimeout(() => {
        if (state.mode !== 'active' || idx < 4) fireBurst(w);
        const iv = setInterval(() => {
          if (state.paused) return;
          if (state.mode === 'active' && Math.random() > 0.35) return;
          fireBurst(w);
        }, 3800 + Math.random() * 2400);
        state.demoTimers.push(iv);
      }, startDelay);
      state.demoTimers.push(t);
    });

    const boardIv = setInterval(() => {
      if (!state.demo || state.paused) return;
      const [agent, text] = DEMO_BOARD[state.demoBoardSeq % DEMO_BOARD.length];
      state.demoBoardSeq++;
      const updated = [...state.recentBoard, { seq: state.demoBoardSeq, agent, text }].slice(-12);
      state.recentBoard = updated;
      state.lastBoardSeq = state.demoBoardSeq;
      state.boardIdx = updated.length - 1;
      state.lastBoardRotate = performance.now();
      $('ticker').classList.remove('hidden');
      renderTickerItem();
    }, 2600);
    state.demoTimers.push(boardIv);
  }

  function stopDemo() {
    for (const id of state.demoTimers) {
      clearTimeout(id);
      clearInterval(id);
    }
    state.demoTimers = [];
    if (state.demo) {
      state.demo = false;
      $('btn-demo').classList.remove('warn');
      resetAllPanes();
      state.recentBoard = [];
      state.lastBoardSeq = 0;
    }
  }

  // ---------- Controls & Themes ----------
  function applyTheme(idx) {
    state.themeIdx = ((idx % THEMES.length) + THEMES.length) % THEMES.length;
    const t = THEMES[state.themeIdx];
    document.documentElement.setAttribute('data-theme', t.id);
    $('btn-theme').textContent = t.label;
    savePref('theme', t.id);
    state.accentColor = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#22f58a';
    drawSparkline();
  }

  function applyCrt(on) {
    state.crt = on;
    document.body.classList.toggle('crt-on', on);
    $('btn-crt').classList.toggle('on', on);
    savePref('crt', on ? '1' : '0');
  }

  function syncModeButtons() {
    document.querySelectorAll('[data-mode]').forEach((b) => {
      b.classList.toggle('active', b.dataset.mode === state.mode);
    });
  }

  function syncFilterButtons() {
    document.querySelectorAll('[data-filter]').forEach((b) => {
      b.classList.toggle('active', b.dataset.filter === state.filter);
    });
  }

  document.querySelectorAll('[data-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const nextMode = btn.dataset.mode;
      const keepDemo = state.demo && (nextMode === 'active' || nextMode === 'swarm12' || nextMode === 'auto');
      state.mode = nextMode;
      state.offset = 0;
      savePref('mode', state.mode);
      syncModeButtons();
      if (keepDemo) {
        if (state.lastSnapshot) {
          reconcileActiveVisibility(state.lastSnapshot, performance.now());
          if (state.mode !== 'active') {
            const allViews = [...state.panes.values()];
            for (const v of allViews) {
              v.shown = true;
              v.el.classList.remove('tile-hidden', 'anim-exit');
            }
            stageEl.dataset.count = String(Math.max(1, allViews.length));
            stageEl.classList.toggle('mode-grid', allViews.length > 1);
            stageEl.classList.toggle('mode-solo', allViews.length <= 1);
            stageEl.classList.toggle('is-dense', allViews.length >= 7);
            $('mode-badge').textContent = `DEMO ${allViews.length}×`;
            renderIdleLounge(state.lastSnapshot, false);
          }
        }
        return;
      }
      stopDemo();
      resetAllPanes();
      renderIdleLounge(null, false);
      pollOnce();
    });
  });

  document.querySelectorAll('[data-filter]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.filter = btn.dataset.filter;
      savePref('filter', state.filter);
      syncFilterButtons();
      // Force clean reload under new filter
      if (!state.demo) {
        resetAllPanes();
        pollOnce();
      }
    });
  });

  $('btn-stream').addEventListener('click', () => {
    state.streamAnim = !state.streamAnim;
    $('btn-stream').classList.toggle('on', state.streamAnim);
    if (!state.streamAnim) {
      // Flush active typing immediately when switched to instant mode
      for (const view of state.panes.values()) {
        if (view.activeTask) {
          const t = view.activeTask;
          if (t.type === 'type') {
            renderFinalHighlighted(t.codeEl, t.chars, t.ext);
            t.row.classList.remove('typing', 'typing-empty');
          } else if (t.type === 'del') {
            t.row.remove();
          } else if (t.type === 'evtype' && t.targetEl) {
            t.targetEl.textContent = t.chars.join('');
            t.targetEl.classList.remove('typing');
          }
          view.activeTask = null;
        }
        while (view.queue.length) {
          const q = view.queue.shift();
          if (q.type === 'instant') q.run();
          else if (q.type === 'type') view.stream.appendChild(buildDiffLineEl(q.line, q.ext, false));
          else if (q.type === 'evtype') appendNonDiffEventNoScroll(view, q.ev);
        }
        trimStream(view);
        if (view.stick) scrollToBottom(view);
      }
    }
    savePref('stream', state.streamAnim ? '1' : '0');
  });

  function applySpeed() {
    $('btn-speed').textContent = `${SPEEDS[state.speedIdx]}×`;
    savePref('speed', SPEEDS[state.speedIdx]);
  }
  $('btn-speed').addEventListener('click', () => {
    state.speedIdx = (state.speedIdx + 1) % SPEEDS.length;
    applySpeed();
  });

  $('btn-demo').addEventListener('click', () => {
    if (state.demo) {
      stopDemo();
      pollOnce();
    } else {
      startDemo();
    }
  });

  $('btn-theme').addEventListener('click', () => applyTheme(state.themeIdx + 1));
  $('btn-crt').addEventListener('click', () => applyCrt(!state.crt));

  $('btn-sfx').addEventListener('click', () => {
    state.sfx = !state.sfx;
    $('btn-sfx').classList.toggle('on', state.sfx);
    if (state.sfx) {
      ensureAudio();
      playTick('add');
    }
  });

  $('btn-pause').addEventListener('click', () => {
    state.paused = !state.paused;
    $('btn-pause').classList.toggle('warn', state.paused);
    $('btn-pause').textContent = state.paused ? 'PLAY' : 'PAUSE';
  });

  $('btn-clear').addEventListener('click', clearVisible);

  $('btn-reload').addEventListener('click', () => {
    if (location.protocol === 'http:' || location.protocol === 'https:') {
      location.reload();
    } else {
      resetAllPanes();
      pollOnce();
    }
  });

  $('pg-prev').addEventListener('click', () => {
    state.offset = Math.max(0, state.offset - PAGE_SIZE);
    resetAllPanes();
    pollOnce();
  });
  $('pg-next').addEventListener('click', () => {
    if (state.offset + PAGE_SIZE < state.totalAvailable) {
      state.offset += PAGE_SIZE;
      resetAllPanes();
      pollOnce();
    }
  });

  window.addEventListener('keydown', (e) => {
    if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return;
    if (e.key === 'Escape' && state.zoomId) {
      state.zoomId = null;
      syncZoomClasses();
    } else if (e.key === 't' || e.key === 'T') {
      applyTheme(state.themeIdx + 1);
    } else if (e.key === ' ') {
      e.preventDefault();
      $('btn-pause').click();
    } else if (/^[1-90\-=]$/.test(e.key)) {
      const idx = e.key === '0' ? 9 : e.key === '-' ? 10 : e.key === '=' ? 11 : Number(e.key) - 1;
      const panesByElement = new Map([...state.panes].map(([id, view]) => [view.el, id]));
      const list = [...stageEl.children]
        .filter((el) => panesByElement.has(el) && !el.classList.contains('tile-hidden'))
        .sort((a, b) => (Number(a.style.order) || 0) - (Number(b.style.order) || 0))
        .map((el) => panesByElement.get(el));
      if (list[idx]) toggleZoom(list[idx]);
    }
  });

  // Init
  applyTheme(state.themeIdx);
  applyCrt(state.crt);
  applySpeed();
  $('btn-stream').classList.toggle('on', state.streamAnim);
  syncModeButtons();
  syncFilterButtons();

  state.rafId = requestAnimationFrame(tickFrame);
  pollOnce().then(schedulePoll);
})();
