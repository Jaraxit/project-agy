/**
 * Fast diff computation & Antigravity transcript step classifier.
 * Pure JS, zero dependencies.
 */

const MAX_DIFF_DISPLAY_LINES = 240;
const MAX_WRITE_DISPLAY_LINES = 260;
const MAX_MATRIX_CELLS = 90_000;
const MAX_LINE_CHARS = 320;
const MAX_PREVIEW_LINES = 3;

const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;
const SUBAGENT_ID_RE = /conversation(?:_?id|Id)["']?\s*[:=]\s*["']?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i;
const EXIT_CODE_RE = /Command exited with code\s+(-?\d+)/i;
const WAIT_CMD_RE = /\b(ffmpeg|gradle|gradlew|sdkmanager|pip\s+install|npm\s+install|yarn\s+install|pnpm\s+install|cargo\s+build|docker\s+build|curl|wget|download|render|compile|sleep|start-sleep|wait-process|gh\s+run\s+watch|emulator)\b/i;
const BG_TASK_RE = /running as a background task/i;
const QUOTA_RE = /RESOURCE_EXHAUSTED|quota|\b429\b|exhausted your capacity|rate.?limit/i;

const STRUCTURED_ARG_KEYS = new Set(['Edits', 'ReplacementChunks', 'edits', 'replacementChunks']);

/**
 * Unboxes Antigravity's JSON-encoded tool arg values in transcript_full.jsonl.
 * - For structured array/object keys (`Edits`, `ReplacementChunks`), parses JSON arrays/objects.
 * - For string fields (`Content`, `Target`, `Replacement`, `Path`, etc.), only unwraps outer
 *   JSON string quotes so raw JSON file contents like `{"name": "x"}` are never turned into
 *   `[object Object]`.
 */
export function unboxArg(val, key = '') {
  if (typeof val !== 'string') return val;
  const t = val.trim();
  if (!t) return val;
  const first = t[0];
  const last = t[t.length - 1];

  if (first === '"' && last === '"') {
    try {
      const parsed = JSON.parse(t);
      return typeof parsed === 'string' ? parsed : val;
    } catch {
      return val;
    }
  }

  if (STRUCTURED_ARG_KEYS.has(key)) {
    if ((first === '[' && last === ']') || (first === '{' && last === '}')) {
      try { return JSON.parse(t); } catch { return val; }
    }
    return val;
  }

  if (key === '') {
    // Legacy/unit-call behavior without key name: unwrap strings, arrays, objects, booleans, numbers.
    if (
      (first === '{' && last === '}') ||
      (first === '[' && last === ']') ||
      t === 'true' || t === 'false' || t === 'null' ||
      /^-?\d+(?:\.\d+)?$/.test(t)
    ) {
      try { return JSON.parse(t); } catch { return val; }
    }
    return val;
  }

  if (t === 'true') return true;
  if (t === 'false') return false;
  if (/^-?\d+(?:\.\d+)?$/.test(t)) return Number(t);
  return val;
}

export function unboxArgs(argsObj) {
  if (!argsObj || typeof argsObj !== 'object') return {};
  const out = {};
  for (const [k, v] of Object.entries(argsObj)) {
    out[k] = unboxArg(v, k);
  }
  return out;
}

export function splitLines(text) {
  if (text === null || text === undefined) return [];
  const s = String(text);
  if (!s.length) return [];
  const lines = s.split(/\r?\n/);
  if (lines.length > 1 && lines[lines.length - 1] === '') {
    lines.pop();
  }
  return lines;
}

function clampLine(s, max = MAX_LINE_CHARS) {
  const str = String(s ?? '');
  return str.length > max ? str.slice(0, max) + '…' : str;
}

export function shortPath(rawPath) {
  if (!rawPath) return '';
  const p = String(rawPath).replace(/\\/g, '/').replace(/\/+$/, '');
  const parts = p.split('/').filter(Boolean);
  if (parts.length <= 2) return parts.join('/');
  return parts.slice(-2).join('/');
}

export function fileExt(rawPath) {
  if (!rawPath) return '';
  const base = String(rawPath).replace(/\\/g, '/').split('/').pop() || '';
  const idx = base.lastIndexOf('.');
  if (idx <= 0 || idx === base.length - 1) return '';
  return base.slice(idx + 1).toLowerCase();
}

export function toFileUri(rawPath) {
  if (!rawPath || typeof rawPath !== 'string') return '';
  const norm = rawPath.replace(/\\/g, '/');
  if (/^[A-Za-z]:\//.test(norm)) {
    const encoded = norm
      .split('/')
      .map((seg, i) => (i === 0 ? seg : encodeURIComponent(seg)))
      .join('/');
    return `file:///${encoded}`;
  }
  if (norm.startsWith('/')) {
    return `file://${norm.split('/').map((seg) => encodeURIComponent(seg)).join('/')}`;
  }
  return '';
}

/**
 * Computes a compact unified diff array: [{ k: '+'|'-'|' '|'~', ln, text }].
 * Uses fast prefix/suffix trimming + LCS DP for normal hunks, falling back to
 * clean hunk-replace for gigantic rewrites so parsing never stalls.
 */
export function computeLineDiff(oldText, newText, { context = 2, maxDisplay = MAX_DIFF_DISPLAY_LINES } = {}) {
  const a = splitLines(oldText);
  const b = splitLines(newText);

  let prefix = 0;
  const minLen = Math.min(a.length, b.length);
  while (prefix < minLen && a[prefix] === b[prefix]) prefix++;

  let suffix = 0;
  while (
    suffix < minLen - prefix &&
    a[a.length - 1 - suffix] === b[b.length - 1 - suffix]
  ) {
    suffix++;
  }

  const aMid = a.slice(prefix, a.length - suffix);
  const bMid = b.slice(prefix, b.length - suffix);

  if (!aMid.length && !bMid.length) {
    return { added: 0, removed: 0, lines: [], truncated: 0 };
  }

  const ops = [];
  // Leading context lines (up to `context`).
  const preStart = Math.max(0, prefix - context);
  if (preStart > 0) ops.push({ k: '~', ln: null, text: `··· ${preStart} unchanged` });
  for (let i = preStart; i < prefix; i++) {
    ops.push({ k: ' ', ln: i + 1, text: a[i] });
  }

  let added = 0;
  let removed = 0;

  if (aMid.length === 0) {
    for (let j = 0; j < bMid.length; j++) {
      ops.push({ k: '+', ln: prefix + j + 1, text: bMid[j] });
    }
    added = bMid.length;
  } else if (bMid.length === 0) {
    for (let i = 0; i < aMid.length; i++) {
      ops.push({ k: '-', ln: prefix + i + 1, text: aMid[i] });
    }
    removed = aMid.length;
  } else if (aMid.length * bMid.length <= MAX_MATRIX_CELLS) {
    // Classic LCS DP over middle slice (flattened Uint32Array for speed & low GC).
    const m = aMid.length;
    const n = bMid.length;
    const w = n + 1;
    const dp = new Uint32Array((m + 1) * w);
    for (let i = m - 1; i >= 0; i--) {
      const row = i * w;
      const next = row + w;
      const ai = aMid[i];
      for (let j = n - 1; j >= 0; j--) {
        if (ai === bMid[j]) {
          dp[row + j] = dp[next + j + 1] + 1;
        } else {
          const down = dp[next + j];
          const right = dp[row + j + 1];
          dp[row + j] = down >= right ? down : right;
        }
      }
    }

    const midOps = [];
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (aMid[i] === bMid[j]) {
        midOps.push({ k: ' ', ln: prefix + j + 1, text: bMid[j] });
        i++;
        j++;
      } else if (dp[(i + 1) * w + j] >= dp[i * w + j + 1]) {
        midOps.push({ k: '-', ln: prefix + i + 1, text: aMid[i] });
        removed++;
        i++;
      } else {
        midOps.push({ k: '+', ln: prefix + j + 1, text: bMid[j] });
        added++;
        j++;
      }
    }
    while (i < m) {
      midOps.push({ k: '-', ln: prefix + i + 1, text: aMid[i] });
      removed++;
      i++;
    }
    while (j < n) {
      midOps.push({ k: '+', ln: prefix + j + 1, text: bMid[j] });
      added++;
      j++;
    }

    // Collapse long unchanged runs inside midOps to `context` lines.
    const keep = new Uint8Array(midOps.length);
    for (let idx = 0; idx < midOps.length; idx++) {
      if (midOps[idx].k !== ' ') {
        const lo = Math.max(0, idx - context);
        const hi = Math.min(midOps.length - 1, idx + context);
        for (let k = lo; k <= hi; k++) keep[k] = 1;
      }
    }
    let skipped = 0;
    for (let idx = 0; idx < midOps.length; idx++) {
      if (keep[idx]) {
        if (skipped > 0) {
          ops.push({ k: '~', ln: null, text: `··· ${skipped} unchanged` });
          skipped = 0;
        }
        ops.push(midOps[idx]);
      } else {
        skipped++;
      }
    }
    if (skipped > 0) ops.push({ k: '~', ln: null, text: `··· ${skipped} unchanged` });
  } else {
    // Large rewrite: emit clean removed-then-added block with accurate totals.
    for (let i = 0; i < aMid.length; i++) {
      ops.push({ k: '-', ln: prefix + i + 1, text: aMid[i] });
    }
    for (let j = 0; j < bMid.length; j++) {
      ops.push({ k: '+', ln: prefix + j + 1, text: bMid[j] });
    }
    removed = aMid.length;
    added = bMid.length;
  }

  // Trailing context lines (up to `context`).
  const sufStart = a.length - suffix;
  const sufTake = Math.min(suffix, context);
  for (let i = 0; i < sufTake; i++) {
    ops.push({ k: ' ', ln: prefix + bMid.length + i + 1, text: a[sufStart + i] });
  }

  let truncated = 0;
  let outLines = ops;
  if (ops.length > maxDisplay) {
    truncated = ops.length - maxDisplay;
    outLines = ops.slice(0, maxDisplay);
  }
  const clamped = outLines.map((l) => ({ k: l.k, ln: l.ln, text: clampLine(l.text) }));
  return { added, removed, lines: clamped, truncated };
}

function parseTs(val) {
  if (!val) return 0;
  const t = Date.parse(val);
  return Number.isFinite(t) ? t : 0;
}

function firstThinkingLine(thinking) {
  if (!thinking || typeof thinking !== 'string') return '';
  for (const raw of thinking.split(/\r?\n/)) {
    const line = raw.trim().replace(/^#+\s*/, '').replace(/^\*+|\*+$/g, '').trim();
    if (line) return clampLine(line, 150);
  }
  return '';
}

function extractCommandPreview(content) {
  if (!content || typeof content !== 'string') return { exitCode: null, preview: [], failed: false };
  const exitMatch = EXIT_CODE_RE.exec(content);
  const exitCode = exitMatch ? Number(exitMatch[1]) : null;
  const marker = 'Command output:';
  const idx = content.indexOf(marker);
  const body = idx >= 0 ? content.slice(idx + marker.length) : content;
  const lines = body
    .split(/\r?\n/)
    .map((l) => l.trimEnd())
    .filter((l) => l.trim().length > 0 && !/^Command exited with code/i.test(l.trim()));
  const tail = lines.slice(-MAX_PREVIEW_LINES).map((l) => clampLine(l, 140));
  return { exitCode, preview: tail, failed: exitCode !== null && exitCode !== 0 };
}

function compactModel(model) {
  if (!model || typeof model !== 'string') return '';
  return model
    .replace(/^gemini-/i, '')
    .replace(/-preview$/i, '')
    .slice(0, 22);
}

/**
 * Classifies one parsed JSONL step from transcript_full.jsonl / transcript.jsonl.
 * Mutates `ctx` (pendingTools queue, counters, subagents list, tok/s tracker).
 * Returns `{ events: [...], patches: [...] }`.
 */
export function processStep(step, ctx) {
  const events = [];
  const patches = [];
  if (!step || typeof step !== 'object') return { events, patches };

  const type = String(step.type || '');
  const ts = parseTs(step.created_at) || Date.now();
  const stepIdx = typeof step.step_index === 'number' ? step.step_index : null;
  if (stepIdx !== null && stepIdx >= ctx.steps) ctx.steps = stepIdx + 1;
  ctx.lastStepAt = Math.max(ctx.lastStepAt, ts);
  ctx.lastStepType = type;
  ctx.lastStepStatus = String(step.status || '');

  if (type === 'USER_INPUT') {
    ctx.pendingTools.length = 0;
    const raw = String(step.content || '').replace(/<\/?[A-Z_]+>/g, ' ').replace(/\s+/g, ' ').trim();
    if (raw) {
      const text = clampLine(raw, 130);
      events.push({
        kind: 'user',
        ts,
        text,
      });
      if (Array.isArray(ctx.recentDialog)) {
        ctx.recentDialog.push({ ts, role: 'user', text: clampLine(raw, 220) });
        if (ctx.recentDialog.length > 8) ctx.recentDialog.shift();
      }
    }
    ctx.state = 'thinking';
    return { events, patches };
  }

  if (type === 'ERROR_MESSAGE') {
    const raw = String(step.content || step.error || 'Error').replace(/\s+/g, ' ').trim();
    ctx.errors += 1;
    ctx.state = QUOTA_RE.test(raw) ? 'quota' : 'error';
    events.push({
      kind: 'error',
      ts,
      text: clampLine(raw, 180),
      isQuota: QUOTA_RE.test(raw),
    });
    return { events, patches };
  }

  if (type === 'PLANNER_RESPONSE') {
    const outTok = Number(step.output_tokens) || 0;
    if (outTok > 0) {
      ctx.tokens += outTok;
      // Estimate tok/s from gap since previous step (clamped to realistic window).
      const prevTs = ctx.prevPlannerEndTs || 0;
      const dtSec = prevTs > 0 && ts > prevTs ? (ts - prevTs) / 1000 : 0;
      if (dtSec >= 0.4 && dtSec <= 45) {
        const inst = Math.min(2500, Math.round(outTok / dtSec));
        ctx.tokPerSec = ctx.tokPerSec > 0 ? Math.round(ctx.tokPerSec * 0.45 + inst * 0.55) : inst;
      }
      ctx.prevPlannerEndTs = ts;
    }
    if (step.model) ctx.model = compactModel(step.model);

    const thinkLine = firstThinkingLine(step.thinking);
    const calls = Array.isArray(step.tool_calls) ? step.tool_calls : [];

    if (thinkLine) {
      events.push({
        kind: 'think',
        ts,
        text: thinkLine,
        tokens: outTok || 0,
      });
      ctx.lastThinking = thinkLine;
      if (Array.isArray(ctx.recentThoughts)) {
        ctx.recentThoughts.push({ ts, text: thinkLine });
        if (ctx.recentThoughts.length > 4) ctx.recentThoughts.shift();
      }
    }

    if (!calls.length) {
      ctx.pendingTools.length = 0;
      const reply = String(step.content || '').replace(/\s+/g, ' ').trim();
      if (reply) {
        events.push({
          kind: 'reply',
          ts,
          text: clampLine(reply, 150),
          tokens: outTok || 0,
        });
        if (Array.isArray(ctx.recentDialog)) {
          ctx.recentDialog.push({ ts, role: 'agent', text: clampLine(reply, 220) });
          if (ctx.recentDialog.length > 8) ctx.recentDialog.shift();
        }
      }
      ctx.state = 'waiting';
      return { events, patches };
    }

    let nextState = 'thinking';
    for (const call of calls) {
      const name = String(call?.name || '').toLowerCase();
      const args = unboxArgs(call?.args);
      const pending = { name, seq: null, kind: 'tool', role: '' };

      if (name === 'write_file' || name === 'write_to_file') {
        const filePath = String(args.Path ?? args.path ?? args.TargetFile ?? '');
        const content = String(args.Content ?? args.content ?? args.CodeContent ?? '');
        const isAppend = args.Append === true || args.append === true;
        const allLines = splitLines(content);
        const display = allLines.slice(0, MAX_WRITE_DISPLAY_LINES).map((text, idx) => ({
          k: '+',
          ln: idx + 1,
          text: clampLine(text),
        }));
        const truncated = Math.max(0, allLines.length - display.length);
        ctx.writes += 1;
        ctx.added += allLines.length;
        ctx.recentLines.push({ ts, count: allLines.length });
        nextState = 'writing';
        pending.kind = 'write';
        events.push({
          kind: 'write',
          ts,
          file: filePath,
          shortFile: shortPath(filePath),
          fileUri: toFileUri(filePath),
          ext: fileExt(filePath),
          append: isAppend,
          added: allLines.length,
          removed: 0,
          lines: display,
          truncated,
          status: 'active',
        });
        ctx.pendingTools.push(pending);
      } else if (
        name === 'edit_file' ||
        name === 'replace_file_content' ||
        name === 'multi_replace_file_content'
      ) {
        const filePath = String(args.Path ?? args.path ?? args.TargetFile ?? '');
        const rawEdits = Array.isArray(args.Edits)
          ? args.Edits
          : Array.isArray(args.ReplacementChunks)
            ? args.ReplacementChunks
            : null;
        const hunks = rawEdits && rawEdits.length
          ? rawEdits.map((e) => ({
              target: String(e?.Target ?? e?.TargetContent ?? e?.target ?? ''),
              replacement: String(e?.Replacement ?? e?.ReplacementContent ?? e?.replacement ?? ''),
            }))
          : [
              {
                target: String(args.Target ?? args.TargetContent ?? args.target ?? ''),
                replacement: String(args.Replacement ?? args.ReplacementContent ?? args.replacement ?? ''),
              },
            ];

        let totalAdded = 0;
        let totalRemoved = 0;
        let totalTruncated = 0;
        const merged = [];
        const perHunkCap = Math.max(60, Math.floor(MAX_DIFF_DISPLAY_LINES / Math.max(1, hunks.length)));
        hunks.forEach((h, hIdx) => {
          if (hIdx > 0) merged.push({ k: '~', ln: null, text: `@@ hunk ${hIdx + 1} @@` });
          const d = computeLineDiff(h.target, h.replacement, { context: 2, maxDisplay: perHunkCap });
          totalAdded += d.added;
          totalRemoved += d.removed;
          totalTruncated += d.truncated;
          merged.push(...d.lines);
        });

        ctx.edits += 1;
        ctx.added += totalAdded;
        ctx.removed += totalRemoved;
        ctx.recentLines.push({ ts, count: totalAdded + totalRemoved });
        nextState = 'editing';
        pending.kind = 'edit';
        events.push({
          kind: 'edit',
          ts,
          file: filePath,
          shortFile: shortPath(filePath),
          fileUri: toFileUri(filePath),
          ext: fileExt(filePath),
          hunkCount: hunks.length,
          added: totalAdded,
          removed: totalRemoved,
          lines: merged,
          truncated: totalTruncated,
          status: 'active',
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'run_command') {
        const cmd = String(args.CommandLine ?? args.commandLine ?? '');
        const summary = String(args.toolSummary ?? '');
        const isWaitCmd = WAIT_CMD_RE.test(cmd) || WAIT_CMD_RE.test(summary);
        ctx.cmds += 1;
        nextState = isWaitCmd ? 'waiting_task' : 'cmd';
        pending.kind = 'cmd';
        pending.isWaitCmd = isWaitCmd;
        pending.summary = summary || cmd;
        events.push({
          kind: 'cmd',
          ts,
          cmd: clampLine(cmd.replace(/\s+/g, ' ').trim(), 220),
          summary: clampLine(summary, 90),
          status: 'running',
          exitCode: null,
          preview: [],
          isWaitCmd,
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'schedule') {
        const dur = args.DurationSeconds ?? args.durationSeconds;
        const cron = args.CronExpression ?? args.cronExpression;
        const prompt = clampLine(String(args.Prompt ?? args.prompt ?? '').replace(/\s+/g, ' ').trim(), 100);
        const waitType = cron ? 'cron' : 'timer';
        const label = cron ? `cron ${cron}` : `timer ${dur ? dur + 's' : ''}`.trim();
        ctx.waits = (ctx.waits || 0) + 1;
        nextState = 'waiting_task';
        pending.kind = 'wait';
        events.push({
          kind: 'wait',
          ts,
          waitType,
          label,
          text: prompt ? `${label} — ${prompt}` : label,
          status: 'waiting',
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'manage_task') {
        const act = String(args.Action ?? args.action ?? 'status').toLowerCase();
        const tid = String(args.TaskId ?? args.taskId ?? '').split('/').pop() || '';
        ctx.waits = (ctx.waits || 0) + 1;
        nextState = 'waiting_task';
        pending.kind = 'wait';
        events.push({
          kind: 'wait',
          ts,
          waitType: 'task',
          label: `task ${act}`,
          text: tid ? `task ${act} (${tid})` : `background task ${act}`,
          status: 'waiting',
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'read_file' || name === 'view_file') {
        const filePath = String(args.Path ?? args.path ?? args.AbsolutePath ?? '');
        const sLine = args.StartLine ?? args.startLine;
        const eLine = args.EndLine ?? args.endLine;
        const range = sLine || eLine ? `L${sLine || 1}-${eLine || 'EOF'}` : '';
        ctx.reads += 1;
        if (nextState === 'thinking') nextState = 'reading';
        pending.kind = 'read';
        events.push({
          kind: 'read',
          ts,
          file: filePath,
          shortFile: shortPath(filePath),
          fileUri: toFileUri(filePath),
          ext: fileExt(filePath),
          range,
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'invoke_subagent') {
        const role = String(args.Role ?? args.TypeName ?? 'subagent');
        pending.kind = 'subagent';
        pending.role = role;
        events.push({
          kind: 'subagent',
          ts,
          role: clampLine(role, 40),
          typeName: String(args.TypeName ?? ''),
          status: 'spawning',
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'swarm') {
        const action = String(args.action ?? '');
        const target = String(args.name ?? args.title ?? '');
        const brief = clampLine(String(args.brief ?? '').replace(/\s+/g, ' ').trim(), 100);
        pending.kind = 'swarm';
        events.push({
          kind: 'swarm',
          ts,
          action,
          target,
          summary: brief,
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'swarm_wait') {
        ctx.waits = (ctx.waits || 0) + 1;
        nextState = 'waiting_task';
        pending.kind = 'swarm_wait';
        events.push({
          kind: 'wait',
          ts,
          waitType: 'swarm',
          label: 'swarm_wait',
          text: 'waiting for @mentions…',
          status: 'waiting',
        });
        ctx.pendingTools.push(pending);
      } else if (name === 'update_focus') {
        const focus = clampLine(String(args.focus ?? ''), 90);
        pending.kind = 'focus';
        if (focus) {
          events.push({ kind: 'focus', ts, text: focus });
        }
        ctx.pendingTools.push(pending);
      } else {
        const msgSummary = name === 'send_message'
          ? clampLine(String(args.Message ?? args.message ?? '').replace(/\s+/g, ' ').trim(), 180)
          : clampLine(String(args.query ?? args.Recipient ?? args.Url ?? args.Path ?? ''), 90);
        if (name === 'send_message' && msgSummary && Array.isArray(ctx.recentDialog)) {
          const to = String(args.Recipient ?? '').slice(0, 8);
          ctx.recentDialog.push({ ts, role: 'agent', text: clampLine(`→ ${to ? to + ': ' : ''}${msgSummary}`, 220) });
          if (ctx.recentDialog.length > 8) ctx.recentDialog.shift();
        }
        pending.kind = 'tool';
        events.push({
          kind: 'tool',
          ts,
          tool: name || 'tool',
          summary: msgSummary,
        });
        ctx.pendingTools.push(pending);
      }
    }

    ctx.state = nextState;
    return { events, patches };
  }

  if (type === 'GENERIC') {
    const pending = ctx.pendingTools.shift();
    if (!pending) return { events, patches };

    const content = String(step.content ?? '');
    const isErr = String(step.status || '').toUpperCase() === 'ERROR' || Boolean(step.error);

    if (pending.kind === 'swarm_wait' && !isErr && !ctx.pendingTools.length) {
      ctx.state = 'waiting';
      if (pending.seq !== null) {
        patches.push({ seq: pending.seq, status: 'done' });
      }
    }

    if (pending.kind === 'wait' && pending.seq !== null) {
      patches.push({ seq: pending.seq, status: isErr ? 'error' : 'done', failed: isErr });
      if (isErr) ctx.errors += 1;
    }

    if (pending.kind === 'cmd') {
      if (BG_TASK_RE.test(content)) {
        const sum = clampLine(String(pending.summary || 'background task').replace(/\s+/g, ' ').trim(), 110);
        ctx.waits = (ctx.waits || 0) + 1;
        ctx.state = 'waiting_task';
        events.push({
          kind: 'wait',
          ts,
          waitType: pending.isWaitCmd ? 'render' : 'task',
          label: pending.isWaitCmd ? 'background' : 'async task',
          text: `waiting: ${sum}`,
          status: 'waiting',
        });
      }
      if (pending.seq !== null) {
        const parsed = extractCommandPreview(content);
        const patch = {
          seq: pending.seq,
          status: isErr || parsed.failed ? 'error' : (BG_TASK_RE.test(content) ? 'running' : 'done'),
          exitCode: parsed.exitCode,
          preview: parsed.preview,
          failed: isErr || parsed.failed,
        };
        patches.push(patch);
        if (isErr || parsed.failed) ctx.errors += 1;
      }
    } else if ((pending.kind === 'write' || pending.kind === 'edit') && pending.seq !== null) {
      patches.push({
        seq: pending.seq,
        status: isErr ? 'error' : 'done',
        failed: isErr,
      });
      if (isErr) ctx.errors += 1;
    } else if (pending.kind === 'subagent') {
      const match = SUBAGENT_ID_RE.exec(content) || UUID_RE.exec(content);
      if (match) {
        const subId = match[1] || match[0];
        if (!ctx.subagents.some((s) => s.conversationId === subId)) {
          ctx.subagents.push({
            conversationId: subId,
            role: pending.role || 'subagent',
            addedAt: ts,
          });
        }
        if (pending.seq !== null) {
          patches.push({ seq: pending.seq, status: 'done', subagentId: subId });
        }
      }
    }

    return { events, patches };
  }

  return { events, patches };
}
