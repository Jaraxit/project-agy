/**
 * Read-only background task & live progress-bar scanner for AgyConsole.
 * Detects active `task-XXXX` background runs from `transcript.jsonl` + `.system_generated/tasks/*.log`
 * and extracts live progress from:
 *   1. `curl` progress lines (`%`, received, total, speed, ETA)
 *   2. `hf download` local folders (sums live `.incomplete` + finished files vs `.cache/huggingface/trees/*.json`)
 *   3. Generic `%` / `X/Y` output patterns
 *   4. Indeterminate fallback with elapsed time + last log line
 */
import { closeSync, existsSync, openSync, readdirSync, readFileSync, readSync, statSync } from 'node:fs';
import { join } from 'node:path';

const TASK_ID_START_RE = /running as a background task with task id:\s*[^\s/]+\/(task-\d+)/i;
const TASK_DESC_RE = /Task Description:\s*([\s\S]*)$/i;
const TASK_DONE_RE = /sender=[^\s/]+\/(task-\d+)\b[\s\S]*?\bfinished with result:/i;
const TASK_STOPPED_RE = /Task(?:\s+id)? "[^\s/]+\/(task-\d+)"[\s\S]*?\b(?:finished|killed|failed|cancell?ed|stopped)/i;
const CURL_LINE_RE = /^\s*(\d{1,3})\s+([0-9.]+[kMGTP]?)\s+(\d{1,3})\s+([0-9.]+[kMGTP]?)\s+\d+\s+[0-9.kMGTP]+\s+([0-9.]+[kMGTP]?)\s+\S+\s+([0-9:-]+)\s+([0-9:-]+)\s+([0-9:-]+)\s+([0-9.]+[kMGTP]?)\s*$/;
const PCT_RE = /\b(\d{1,3}(?:\.\d+)?)\s*%/;
const RATIO_RE = /\b(\d+)\s*\/\s*(\d+)\b/;

const transcriptCache = new Map(); // convId -> { size, mtime, active: Map<id, meta>, done: Set<id> }
const speedSamples = new Map();    // taskId -> { at, bytes, bps }
const hfTreeCache = new Map();     // treePath -> { size, mtime, files }
const tailTextCache = new Map();   // logPath -> { size, mtime, text }

function logWarn(ctx, err) {
  if (!err || err.code === 'ENOENT' || err.code === 'ENOTDIR' || err.code === 'EBADF') return;
  console.error(`[agy-console] tasks ${ctx}: ${err.message || err}`);
}

function parseHumanBytes(str) {
  const m = /^([0-9.]+)([kMGTP]?)$/i.exec(String(str || '').trim());
  if (!m) return null;
  const val = Number(m[1]);
  if (!Number.isFinite(val)) return null;
  const unit = m[2].toUpperCase();
  const mult = unit === 'K' ? 1024
    : unit === 'M' ? 1024 ** 2
    : unit === 'G' ? 1024 ** 3
    : unit === 'T' ? 1024 ** 4
    : unit === 'P' ? 1024 ** 5
    : 1;
  return val * mult;
}

function unquoteArg(val) {
  let s = String(val ?? '').trim();
  if (s.startsWith('"') && s.endsWith('"') && s.length >= 2) {
    try { s = JSON.parse(s); } catch { s = s.slice(1, -1); }
  }
  return String(s).trim();
}

function readTailText(filePath, maxBytes = 12 * 1024) {
  let fd = -1;
  try {
    const st = statSync(filePath);
    if (!st.isFile() || st.size === 0) return { text: '', size: 0, mtime: st.mtimeMs || 0 };
    const cached = tailTextCache.get(filePath);
    if (cached && cached.size === st.size && cached.mtime === (st.mtimeMs || 0)) {
      return cached;
    }
    const readLen = Math.min(st.size, maxBytes);
    const startPos = st.size - readLen;
    fd = openSync(filePath, 'r');
    const buf = Buffer.allocUnsafe(readLen);
    const n = readSync(fd, buf, 0, readLen, startPos);
    const info = { text: buf.subarray(0, n).toString('utf-8'), size: st.size, mtime: st.mtimeMs || 0 };
    tailTextCache.set(filePath, info);
    return info;
  } catch (err) {
    logWarn('readTailText', err);
    return { text: '', size: 0, mtime: 0 };
  } finally {
    if (fd >= 0) {
      try { closeSync(fd); } catch (err) { logWarn('readTailText closeSync', err); }
    }
  }
}

function scanTranscriptTasks(compactLog, convId) {
  if (!compactLog) return [];
  let st;
  try {
    st = statSync(compactLog);
    if (!st.isFile() || st.size === 0) return [];
  } catch (err) {
    logWarn('scanTranscriptTasks stat', err);
    return [];
  }
  const prev = transcriptCache.get(convId);
  if (prev && prev.size === st.size && prev.mtime === st.mtimeMs) {
    return prev.items;
  }

  const tasks = new Map();
  const done = new Set();
  const recentCmds = []; // queue of { summary, cmdLine } from run_command calls
  try {
    const lines = readFileSync(compactLog, 'utf-8').split(/\r?\n/);
    for (const line of lines) {
      if (!line) continue;
      if (line.includes('"name":"run_command"') || line.includes('"name": "run_command"')) {
        try {
          const step = JSON.parse(line);
          for (const tc of (step.tool_calls || step.toolCalls || [])) {
            if ((tc.name || tc.tool_name) === 'run_command') {
              const args = tc.args || tc.arguments || {};
              recentCmds.push({
                summary: unquoteArg(args.toolSummary || '').slice(0, 90),
                cmdLine: unquoteArg(args.CommandLine || ''),
              });
              if (recentCmds.length > 16) recentCmds.shift();
            }
          }
        } catch (err) {
          logWarn('scanTranscriptTasks run_command parse', err);
        }
      } else if (line.includes('running as a background task with task id:')) {
        try {
          const step = JSON.parse(line);
          if (step.source !== 'MODEL' || step.type !== 'GENERIC' || step.status !== 'RUNNING') continue;
          const content = String(step.content || '');
          const m = TASK_ID_START_RE.exec(content);
          if (m) {
            const tid = m[1];
            const descMatch = TASK_DESC_RE.exec(content);
            const desc = descMatch ? descMatch[1].trim() : '';
            const normDesc = desc.replace(/\s+/g, ' ').slice(0, 64);
            let title = '';
            let cmdLine = desc;
            for (let i = recentCmds.length - 1; i >= 0; i--) {
              const normCmd = recentCmds[i].cmdLine.replace(/\s+/g, ' ');
              if (!normDesc || normCmd.includes(normDesc.slice(0, 32))) {
                title = recentCmds[i].summary;
                cmdLine = recentCmds[i].cmdLine || desc;
                break;
              }
            }
            if (!title) {
              const firstLn = (desc.split(/\r?\n/)[0] || '').trim();
              title = firstLn.slice(0, 72) || tid;
            }
            const startedAt = step.created_at ? Date.parse(step.created_at) : 0;
            tasks.set(tid, {
              id: tid,
              title,
              cmdLine,
              startedAt: Number.isFinite(startedAt) ? startedAt : 0,
            });
          }
        } catch (err) {
          logWarn('scanTranscriptTasks task-start parse', err);
        }
      } else if (line.includes('finished with result:') || line.includes('was canceled') || line.includes('SYSTEM_MESSAGE')) {
        try {
          const step = JSON.parse(line);
          if (step.type !== 'SYSTEM_MESSAGE' && step.source !== 'SYSTEM') continue;
          const content = String(step.content || '');
          if (/All your (?:subagents and )?background tasks have been stopped due to server restart/i.test(content)) {
            for (const tid of tasks.keys()) done.add(tid);
            continue;
          }
          const mDone = TASK_DONE_RE.exec(content) || TASK_STOPPED_RE.exec(content);
          if (mDone) done.add(mDone[1]);
        } catch (err) {
          logWarn('scanTranscriptTasks task-done parse', err);
        }
      }
    }
  } catch (err) {
    logWarn('scanTranscriptTasks read', err);
  }

  const now = Date.now();
  // Only show tasks that are still unfinished and started within the last 6 hours (ignores dead pre-restart ghosts).
  const items = [];
  for (const [id, meta] of tasks.entries()) {
    if (done.has(id)) continue;
    if (meta.startedAt > 0 && now - meta.startedAt > 6 * 3600 * 1000) continue;
    items.push(meta);
  }
  transcriptCache.set(convId, { size: st.size, mtime: st.mtimeMs, items });
  return items;
}

function resolvePsVars(cmdLine, rawPath) {
  let out = String(rawPath || '').trim().replace(/^["']|["']$/g, '');
  const vars = new Map();
  const varRe = /\$([A-Za-z_][A-Za-z0-9_]*)\s*=\s*['"]([^'"]+)['"]/g;
  let vm;
  while ((vm = varRe.exec(cmdLine)) !== null) {
    vars.set(vm[1].toLowerCase(), vm[2]);
  }
  for (let i = 0; i < 4; i++) {
    out = out.replace(/\$([A-Za-z_][A-Za-z0-9_]*)/g, (full, name) => vars.get(name.toLowerCase()) || full);
  }
  return out;
}

function readHfTreeFiles(localDir) {
  const treesDir = join(localDir, '.cache', 'huggingface', 'trees');
  if (!existsSync(treesDir)) return null;
  let names;
  try { names = readdirSync(treesDir).filter((n) => n.endsWith('.json')); } catch { return null; }
  if (!names.length) return null;
  const treePath = join(treesDir, names[0]);
  try {
    const st = statSync(treePath);
    const prev = hfTreeCache.get(treePath);
    if (prev && prev.size === st.size && prev.mtime === st.mtimeMs) return prev.files;
    const json = JSON.parse(readFileSync(treePath, 'utf-8'));
    const files = json && typeof json.files === 'object' ? json.files : null;
    if (files) hfTreeCache.set(treePath, { size: st.size, mtime: st.mtimeMs, files });
    return files;
  } catch {
    return null;
  }
}

function sumFilesRecursive(dir) {
  let total = 0;
  const incompleteByHash = new Map(); // sha256 -> max size (avoids double-counting aborted restarts)
  const stack = [dir];
  let visited = 0;
  while (stack.length && visited < 400) {
    const cur = stack.pop();
    let ents;
    try { ents = readdirSync(cur, { withFileTypes: true }); } catch { continue; }
    for (const ent of ents) {
      visited++;
      const p = join(cur, ent.name);
      if (ent.isDirectory()) {
        if (ent.name === 'trees' || ent.name === 'xet') continue;
        stack.push(p);
      } else if (ent.isFile()) {
        const lower = ent.name.toLowerCase();
        if (lower.endsWith('.lock') || lower.endsWith('.metadata') || lower === '.gitignore' || lower === 'cachedir.tag') continue;
        let sz = 0;
        try { sz = statSync(p).size; } catch { continue; }
        if (lower.endsWith('.incomplete')) {
          const hm = /\.([0-9a-f]{64})\./i.exec(ent.name);
          const key = hm ? hm[1].toLowerCase() : p;
          const prev = incompleteByHash.get(key) || 0;
          if (sz > prev) incompleteByHash.set(key, sz);
        } else {
          total += sz;
        }
      }
    }
  }
  for (const sz of incompleteByHash.values()) total += sz;
  return total;
}

function parseHfProgress(taskMeta, now) {
  const cmd = taskMeta.cmdLine || '';
  if (!/\bhf\s+download\b/i.test(cmd)) return null;
  const dirM = /--local-dir\s+("[^"]+"|'[^']+'|\S+)/i.exec(cmd);
  if (!dirM) return null;
  const localDir = resolvePsVars(cmd, dirM[1]);
  if (!localDir || !existsSync(localDir)) return null;

  // Extract requested filenames from the `hf download <repo> <files...> --local-dir` command.
  const dlM = /\bhf\s+download\s+\S+([\s\S]*?)--local-dir/i.exec(cmd);
  const reqFiles = [];
  const seenFiles = new Set();
  if (dlM) {
    const cleaned = dlM[1].replace(/[`\\]\s*\r?\n/g, ' ').replace(/\\n/g, ' ').replace(/[`]/g, ' ');
    for (const tok of cleaned.split(/\s+/)) {
      const t = tok.replace(/^["']|["']$/g, '').replace(/\\/g, '/').trim();
      if (!t || t.startsWith('-') || seenFiles.has(t)) continue;
      if (/\.(?:gguf|safetensors|bin|onnx|pt|pth)$/i.test(t)) {
        seenFiles.add(t);
        reqFiles.push(t);
      }
    }
  }

  let totalBytes = 0;
  const treeFiles = readHfTreeFiles(localDir);
  if (treeFiles && reqFiles.length) {
    for (const rf of reqFiles) {
      const entry = treeFiles[rf];
      if (entry && Number.isFinite(Number(entry.size))) {
        totalBytes += Number(entry.size);
      }
    }
  }
  const currentBytes = sumFilesRecursive(localDir);
  // Use a rolling 25s sample window so bursty Xet/HF RAM-buffered flushes never collapse speed to 0 B/s.
  let entry = speedSamples.get(taskMeta.id);
  if (!entry || !Array.isArray(entry.samples)) {
    entry = { samples: [{ at: now, bytes: currentBytes }], bps: 0, baselineAt: now, baselineBytes: currentBytes };
    speedSamples.set(taskMeta.id, entry);
  } else {
    const last = entry.samples[entry.samples.length - 1];
    if (now - last.at >= 1000 || currentBytes !== last.bytes) {
      entry.samples.push({ at: now, bytes: currentBytes });
    }
    const cutoff = now - 25_000;
    while (entry.samples.length > 2 && entry.samples[0].at < cutoff) {
      entry.samples.shift();
    }
    const oldest = entry.samples[0];
    const dt = (now - oldest.at) / 1000;
    const db = currentBytes - oldest.bytes;
    if (dt >= 3 && db > 0) {
      entry.bps = db / dt;
    } else if (now - entry.baselineAt >= 3000 && currentBytes > entry.baselineBytes) {
      entry.bps = (currentBytes - entry.baselineBytes) / ((now - entry.baselineAt) / 1000);
    }
  }
  const speedBps = entry.bps > 0 ? entry.bps : 0;

  const pct = totalBytes > 0 ? Math.max(0, Math.min(99.9, (currentBytes / totalBytes) * 100)) : null;
  let eta = '';
  if (speedBps > 1024 && totalBytes > currentBytes) {
    eta = formatDuration((totalBytes - currentBytes) / speedBps);
  }
  return {
    kind: 'hf',
    pct,
    currentBytes,
    totalBytes: totalBytes || null,
    speedBps: speedBps > 0 ? speedBps : null,
    eta,
    detail: reqFiles.length ? `${reqFiles.length} file${reqFiles.length === 1 ? '' : 's'} (HF)` : 'HuggingFace download',
  };
}

function parseCurlProgress(logText) {
  if (!logText) return null;
  const parts = logText.split(/\r|\n/);
  for (let i = parts.length - 1; i >= Math.max(0, parts.length - 20); i--) {
    const line = parts[i].trim();
    const m = CURL_LINE_RE.exec(line);
    if (!m) continue;
    const pct = Number(m[1]);
    const totalBytes = parseHumanBytes(m[2]);
    const currentBytes = parseHumanBytes(m[4]);
    const speedBps = parseHumanBytes(m[9]) || parseHumanBytes(m[5]);
    const eta = m[8] && m[8] !== '--:--:--' ? m[8] : '';
    return {
      kind: 'curl',
      pct: Number.isFinite(pct) ? Math.max(0, Math.min(100, pct)) : null,
      currentBytes,
      totalBytes,
      speedBps,
      eta,
      detail: 'curl download',
    };
  }
  return null;
}

function parseGenericProgress(logText) {
  if (!logText) return { kind: 'run', pct: null, detail: '' };
  const lines = logText.split(/\r|\n/).map((l) => l.trim()).filter(Boolean);
  const lastLine = lines.length ? lines[lines.length - 1].slice(0, 120) : '';
  for (let i = lines.length - 1; i >= Math.max(0, lines.length - 10); i--) {
    const pm = PCT_RE.exec(lines[i]);
    if (pm) {
      const val = Number(pm[1]);
      if (val >= 0 && val <= 100) {
        return { kind: 'pct', pct: val, detail: lines[i].slice(0, 96) };
      }
    }
    const rm = RATIO_RE.exec(lines[i]);
    if (rm) {
      const a = Number(rm[1]);
      const b = Number(rm[2]);
      if (b > 0 && a <= b && b <= 100000) {
        return { kind: 'ratio', pct: (a / b) * 100, detail: `${a}/${b} · ${lines[i].slice(0, 72)}` };
      }
    }
  }
  return { kind: 'run', pct: null, detail: lastLine };
}

function formatDuration(sec) {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

export function scanBackgroundTasks(compactLog, tasksDir, convId) {
  if (!convId || !compactLog) return [];
  const active = scanTranscriptTasks(compactLog, convId);
  if (!active.length) return [];

  const now = Date.now();
  const activeIds = new Set(active.map((t) => t.id));
  for (const key of speedSamples.keys()) {
    if (!activeIds.has(key)) speedSamples.delete(key);
  }

  const out = [];
  const activeLogPaths = new Set();
  for (const meta of active) {
    const logPath = tasksDir ? join(tasksDir, `${meta.id}.log`) : '';
    if (logPath) activeLogPaths.add(logPath);
    const logInfo = logPath ? readTailText(logPath) : { text: '', size: 0, mtime: 0 };

    // Drop stale pre-restart tasks whose log hasn't moved and started > 45 min ago.
    const lastActivity = Math.max(meta.startedAt || 0, logInfo.mtime || 0);
    if (lastActivity > 0 && now - lastActivity > 45 * 60 * 1000) continue;

    const prog =
      parseHfProgress(meta, now) ||
      parseCurlProgress(logInfo.text) ||
      parseGenericProgress(logInfo.text);

    out.push({
      id: meta.id,
      title: meta.title || meta.id,
      kind: prog.kind,
      pct: prog.pct != null ? Number(prog.pct.toFixed(1)) : null,
      currentBytes: prog.currentBytes ?? null,
      totalBytes: prog.totalBytes ?? null,
      speedBps: prog.speedBps ?? null,
      eta: prog.eta || '',
      detail: prog.detail || '',
      elapsedMs: meta.startedAt > 0 ? Math.max(0, now - meta.startedAt) : 0,
      logMtime: logInfo.mtime || 0,
    });
  }
  for (const key of tailTextCache.keys()) {
    if (!activeLogPaths.has(key) && tailTextCache.size > 32) tailTextCache.delete(key);
  }
  return out;
}
