/**
 * Shared read-only backend logic for Pulse Console.
 * Used by both `main.mjs` (Antigravity sidecar) and `standalone.mjs` (detached browser mode).
 */
import { existsSync, readFileSync, readdirSync, realpathSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, isAbsolute, join, resolve as resolvePath, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readConversation } from './tailer.mjs';
import { scanBackgroundTasks } from './tasks.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));

const ID_RE = /^[0-9a-f-]{8,}$/i;
const V1_REALM_RE = /^[A-Za-z0-9_-]{1,64}$/;
const V1_ACTOR_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}(?:@[A-Za-z0-9][A-Za-z0-9_.-]{0,63})?$/;
const V1_LEAF_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;
const V2_HINT_RE = /^[A-Za-z0-9_-]{1,255}$/;
const ROLE_WORKER_RE = /^(?:narrator|monitor)(?:-\d+)?$/;

const ROSTER_SCAN_TTL_MS = 2500;
const RECENT_SCAN_TTL_MS = 2000;
const APP_DATA_CACHE_TTL_MS = 5000;
const BUILD_VER_CACHE_TTL_MS = 2000;
const PAGE_SIZE = 12;
const MAX_BOARD_LINES = 16;

function logWarn(ctx, err) {
  if (!err || err.code === 'ENOENT' || err.code === 'ENOTDIR') return;
  console.error(`[agy-console] ${ctx}: ${err.message || err}`);
}

let appDataCache = { at: 0, key: '', dirs: [] };
let buildVerCache = { at: 0, version: '0' };
const staticAssetCache = new Map(); // file -> { mtimeMs, size, body }

const STATIC_FILES = new Map([
  ['/', ['index.html', 'text/html; charset=utf-8']],
  ['/index.html', ['index.html', 'text/html; charset=utf-8']],
  ['/styles.css', ['styles.css', 'text/css; charset=utf-8']],
  ['/app.js', ['app.js', 'application/javascript; charset=utf-8']],
]);

function isQualifiedId(id) {
  if (typeof id !== 'string' || id.includes('..')) return false;
  const parts = id.split('/');
  if (parts[0] === 'v1' && parts.length === 4) {
    return V1_REALM_RE.test(parts[1]) && V1_ACTOR_RE.test(parts[2]) && V1_LEAF_RE.test(parts[3]);
  }
  if (parts[0] === 'v2' && parts.length === 5) {
    return V1_REALM_RE.test(parts[1]) && V1_ACTOR_RE.test(parts[2]) && V2_HINT_RE.test(parts[3]) && V1_LEAF_RE.test(parts[4]);
  }
  return false;
}

export function isValidId(id) {
  return typeof id === 'string' && (ID_RE.test(id) || isQualifiedId(id));
}

function safeReaddir(dir) {
  try { return readdirSync(dir); } catch { return []; }
}

function readJsonSafe(filePath, maxBytes = 256 * 1024) {
  try {
    const s = statSync(filePath);
    if (!s.isFile() || s.size > maxBytes) return null;
    return JSON.parse(readFileSync(filePath, 'utf-8'));
  } catch {
    return null;
  }
}

function readBoardTail(filePath, limit = MAX_BOARD_LINES) {
  try {
    const s = statSync(filePath);
    if (!s.isFile() || s.size === 0) return { head: 0, recent: [] };
    const text = readFileSync(filePath, 'utf-8');
    const lines = text.split(/\r?\n/).filter((l) => l.trim());
    const parsed = [];
    for (let i = Math.max(0, lines.length - limit - 4); i < lines.length; i++) {
      try {
        const m = JSON.parse(lines[i]);
        if (m && typeof m === 'object' && m.seq !== undefined) {
          parsed.push({
            seq: Number(m.seq) || 0,
            agent: String(m.agent || ''),
            text: String(m.text || '').replace(/\s+/g, ' ').trim().slice(0, 140),
            time: String(m.time || ''),
          });
        }
      } catch (err) {
        logWarn('readBoardTail JSON parse', err);
      }
    }
    const recent = parsed.slice(-limit);
    const head = recent.length ? recent[recent.length - 1].seq : 0;
    return { head, recent };
  } catch (err) {
    logWarn('readBoardTail', err);
    return { head: 0, recent: [] };
  }
}

function sidecarAppDataDir() {
  const raw = process.env.ANTIGRAVITY_SIDECAR_APP_DATA_DIR;
  if (!raw) return null;
  if (raw.trim() !== raw || /[\0,;]/.test(raw) || !isAbsolute(raw)) return '';
  const rest = /^[A-Za-z]:[\\/]/.test(raw) ? raw.slice(2) : raw;
  return rest.includes(':') ? '' : resolvePath(raw);
}

export function resolveAppDataDirs() {
  const envKey = [
    process.env.ANTIGRAVITY_SIDECAR_APP_DATA_DIR || '',
    process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR || '',
    process.env.ANTIGRAVITY_APP_DATA_DIR || '',
  ].join('\0');
  const now = Date.now();
  if (appDataCache.key === envKey && now - appDataCache.at < APP_DATA_CACHE_TTL_MS) {
    return appDataCache.dirs;
  }

  let dirs = [];
  const explicit = sidecarAppDataDir();
  if (explicit !== null) {
    dirs = explicit && existsSync(join(explicit, 'brain')) ? [explicit] : [];
  } else {
    const dataDir = process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR;
    let resolvedFromDataDir = false;
    if (dataDir) {
      for (let d = dataDir; d !== dirname(d); d = dirname(d)) {
        if (basename(d) !== 'sidecar_data') continue;
        const appData = dirname(d);
        dirs = existsSync(join(appData, 'brain')) ? [appData] : [];
        resolvedFromDataDir = true;
        break;
      }
    }
    if (!resolvedFromDataDir) {
      const envDir = process.env.ANTIGRAVITY_APP_DATA_DIR;
      if (envDir && existsSync(join(envDir, 'brain'))) {
        dirs = [resolvePath(envDir)];
      } else {
        const root = join(homedir(), '.gemini');
        const preferred = join(root, 'antigravity');
        if (existsSync(join(preferred, 'brain'))) dirs.push(preferred);
        for (const name of safeReaddir(root).sort()) {
          const cand = join(root, name);
          if (cand !== preferred && existsSync(join(cand, 'brain'))) dirs.push(cand);
        }
      }
    }
  }
  appDataCache = { at: now, key: envKey, dirs };
  return dirs;
}

function brainDirOf(appData, convId, ...rel) {
  if (!appData || !isValidId(convId)) return null;
  const root = resolvePath(appData, 'brain');
  const target = resolvePath(root, ...convId.split('/'));
  const prefix = root.endsWith(sep) ? root : root + sep;
  if (!target.startsWith(prefix)) return null;
  const finalPath = join(target, ...rel);
  try {
    const realRoot = realpathSync(root);
    const realPrefix = realRoot.endsWith(sep) ? realRoot : realRoot + sep;
    if (existsSync(finalPath) && !realpathSync(finalPath).startsWith(realPrefix)) {
      return null;
    }
  } catch {
    return null;
  }
  return finalPath;
}

function findConvAppData(appDataDirs, convId) {
  if (!isValidId(convId)) return null;
  for (const dir of appDataDirs) {
    const p = brainDirOf(dir, convId);
    if (p && existsSync(p)) return dir;
  }
  return appDataDirs[0] || null;
}

function isRoleWorker(name, member) {
  const r = typeof member?.role === 'string' ? member.role : '';
  if (r && r !== 'worker' && r !== 'coordinator') return true;
  return ROLE_WORKER_RE.test(String(name || ''));
}

// Roster index cache (maps worker convId -> { appData, swarmId, memberName })
let rosterCache = { at: 0, swarms: new Map(), byMember: new Map() };

function scanSwarms(appDataDirs, force = false) {
  const now = Date.now();
  if (!force && now - rosterCache.at < ROSTER_SCAN_TTL_MS) return rosterCache;
  const swarms = new Map();
  const byMember = new Map();

  for (const appData of appDataDirs) {
    const brain = join(appData, 'brain');
    for (const id of safeReaddir(brain)) {
      if (!ID_RE.test(id)) continue;
      const membersPath = join(brain, id, '.system_generated', 'swarm', 'members.json');
      if (!existsSync(membersPath)) continue;
      const roster = readJsonSafe(membersPath);
      if (!roster || typeof roster !== 'object' || !roster.members) continue;
      swarms.set(id, { appData, swarmId: id, roster });
      for (const [name, m] of Object.entries(roster.members)) {
        const cid = m?.conversation_id;
        if (cid && isValidId(cid)) {
          byMember.set(cid, { appData, swarmId: id, memberName: name });
        }
      }
    }
  }
  rosterCache = { at: now, swarms, byMember };
  return rosterCache;
}

function resolveSwarmFor(appDataDirs, convId) {
  if (!isValidId(convId)) return null;
  const appData = findConvAppData(appDataDirs, convId);
  if (appData) {
    const direct = brainDirOf(appData, convId, '.system_generated', 'swarm', 'members.json');
    if (direct && existsSync(direct)) {
      const roster = readJsonSafe(direct);
      if (roster && roster.members) {
        return { appData, swarmId: convId, roster, selfName: 'coordinator' };
      }
    }
  }
  let idx = scanSwarms(appDataDirs, false);
  let hit = idx.byMember.get(convId);
  if (!hit && !idx.swarms.has(convId)) {
    idx = scanSwarms(appDataDirs, true);
    hit = idx.byMember.get(convId);
  }
  if (hit) {
    const s = idx.swarms.get(hit.swarmId);
    if (s) {
      return { appData: s.appData, swarmId: s.swarmId, roster: s.roster, selfName: hit.memberName };
    }
  }
  return null;
}

let recentCache = { at: 0, items: [] };
const subagentIndexCache = new Map(); // convId -> { size, mtime, items: [{ conversationId, role, typeName, addedAt }] }

const SUB_ID_RE = /conversation(?:_?id|Id)["']?\s*[:=]\s*["']?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i;

function unquoteArg(val) {
  let s = String(val ?? '').trim();
  if (s.startsWith('"') && s.endsWith('"') && s.length >= 2) {
    try { s = JSON.parse(s); } catch { s = s.slice(1, -1); }
  }
  return String(s).trim();
}

/**
 * Scan compact `transcript.jsonl` (cached by size/mtime) to discover ALL `invoke_subagent`
 * subagents across the entire conversation history — even past the 512 KB cold-start window
 * and even when the conversation previously ran a native Swarm.
 */
function scanTranscriptSubagents(appData, convId) {
  const compactLog = brainDirOf(appData, convId, '.system_generated', 'logs', 'transcript.jsonl');
  if (!compactLog) return [];
  let st;
  try {
    st = statSync(compactLog);
    if (!st.isFile() || st.size === 0) return [];
  } catch (err) {
    logWarn('scanTranscriptSubagents stat', err);
    return [];
  }
  const prev = subagentIndexCache.get(convId);
  if (prev && prev.size === st.size && prev.mtime === st.mtimeMs) return prev.items;

  const byId = new Map();
  const pendingRoles = [];
  try {
    const raw = readFileSync(compactLog, 'utf-8');
    const lines = raw.split(/\r?\n/);
    for (const line of lines) {
      if (!line) continue;
      if (line.includes('"name":"invoke_subagent"') || line.includes('"name": "invoke_subagent"')) {
        try {
          const step = JSON.parse(line);
          const calls = step.tool_calls || step.toolCalls || [];
          for (const tc of calls) {
            if ((tc.name || tc.tool_name) === 'invoke_subagent') {
              const args = tc.args || tc.arguments || {};
              const role = unquoteArg(args.Role || args.TypeName || 'subagent').slice(0, 60);
              const typeName = unquoteArg(args.TypeName || '').slice(0, 32);
              pendingRoles.push({ role: role || 'subagent', typeName });
            }
          }
        } catch (err) {
          logWarn('scanTranscriptSubagents invoke_subagent parse', err);
        }
      } else if (line.includes('Created the following subagent')) {
        try {
          const step = JSON.parse(line);
          const content = String(step.content || '');
          const m = SUB_ID_RE.exec(content);
          if (m && m[1] !== convId && !byId.has(m[1])) {
            const sid = m[1];
            const meta = pendingRoles.shift() || { role: `sub-${sid.slice(0, 6)}`, typeName: 'subagent' };
            const addedAt = step.created_at ? Date.parse(step.created_at) : 0;
            byId.set(sid, {
              conversationId: sid,
              role: meta.role,
              typeName: meta.typeName,
              addedAt: Number.isFinite(addedAt) ? addedAt : 0,
            });
          }
        } catch (err) {
          logWarn('scanTranscriptSubagents subagent-created parse', err);
        }
      }
    }
  } catch (err) {
    logWarn('scanTranscriptSubagents read', err);
  }
  const items = Array.from(byId.values());
  subagentIndexCache.set(convId, { size: st.size, mtime: st.mtimeMs, items });
  return items;
}

function mergeSubagents(appData, convId, paneSubagents) {
  const map = new Map();
  for (const s of scanTranscriptSubagents(appData, convId)) {
    if (s.conversationId && isValidId(s.conversationId)) map.set(s.conversationId, s);
  }
  for (const s of paneSubagents || []) {
    if (s.conversationId && isValidId(s.conversationId)) {
      const prev = map.get(s.conversationId);
      map.set(s.conversationId, prev ? { ...prev, ...s, role: s.role || prev.role } : s);
    }
  }
  return Array.from(map.values());
}

function scanRecentConversations(appDataDirs, limit = PAGE_SIZE) {
  const now = Date.now();
  if (now - recentCache.at < RECENT_SCAN_TTL_MS && recentCache.items.length) {
    return recentCache.items.slice(0, limit);
  }
  const found = [];
  for (const appData of appDataDirs) {
    const brain = join(appData, 'brain');
    for (const id of safeReaddir(brain)) {
      if (!ID_RE.test(id)) continue;
      const fullLog = join(brain, id, '.system_generated', 'logs', 'transcript_full.jsonl');
      const compactLog = join(brain, id, '.system_generated', 'logs', 'transcript.jsonl');
      let st = null;
      try {
        st = statSync(fullLog);
      } catch (err) {
        logWarn('scanRecentConversations fullLog', err);
        try {
          st = statSync(compactLog);
        } catch (err2) {
          logWarn('scanRecentConversations compactLog', err2);
          continue;
        }
      }
      found.push({ id, appData, mtime: st.mtimeMs });
    }
  }
  found.sort((a, b) => b.mtime - a.mtime);
  recentCache = { at: now, items: found.slice(0, 24) };
  return recentCache.items.slice(0, limit);
}

/**
 * Compact cursor format: `convId:seq:patchRev,convId2:seq2:patchRev2`
 */
function parseCursors(raw) {
  const map = new Map();
  if (!raw || typeof raw !== 'string') return map;
  for (const part of raw.split(',')) {
    const [id, seqStr, revStr] = part.split(':');
    if (!id || !isValidId(id)) continue;
    const seq = Number(seqStr) || 0;
    const rev = Number(revStr) || 0;
    map.set(id, { seq: Math.max(0, Math.floor(seq)), rev: Math.max(0, Math.floor(rev)) });
  }
  return map;
}

function buildPane(appData, meta, cursors, maxInitial) {
  const cid = meta.id;
  const fullLog = brainDirOf(appData, cid, '.system_generated', 'logs', 'transcript_full.jsonl');
  const compactLog = brainDirOf(appData, cid, '.system_generated', 'logs', 'transcript.jsonl');
  const cur = cursors.get(cid) || { seq: 0, rev: 0 };
  const data = readConversation(cid, fullLog, compactLog, {
    sinceSeq: cur.seq,
    sincePatchRev: cur.rev,
    maxInitial,
  });

  const isKilled = Boolean(meta.isKilled);
  const state = isKilled ? 'killed' : data.stats.state;

  return {
    id: cid,
    slot: meta.slot,
    name: meta.name,
    role: meta.role || 'agent',
    model: data.stats.model || meta.model || '',
    state,
    isSelf: Boolean(meta.isSelf),
    isKilled,
    isRoleWorker: Boolean(meta.isRoleWorker),
    exists: data.exists,
    added: data.stats.added,
    removed: data.stats.removed,
    writes: data.stats.writes,
    edits: data.stats.edits,
    cmds: data.stats.cmds,
    reads: data.stats.reads,
    errors: data.stats.errors,
    steps: data.stats.steps,
    tokens: data.stats.tokens,
    tokPerSec: isKilled ? 0 : data.stats.tokPerSec,
    linesPerSec: isKilled ? 0 : data.stats.linesPerSec,
    lastEventAt: data.stats.lastEventAt,
    lastThinking: data.stats.lastThinking,
    recentThoughts: data.stats.recentThoughts || [],
    recentDialog: data.stats.recentDialog || [],
    totalSeq: data.totalSeq,
    patchRev: data.patchRev,
    reset: data.reset,
    events: data.events,
    patches: data.patches,
    subagents: data.subagents,
  };
}

function rankSwarmMembers(membersObj, selfId, { hideKilled, includeRoles }) {
  const entries = Object.entries(membersObj || {}).map(([name, m]) => ({
    name,
    m,
    id: String(m?.conversation_id || ''),
    role: String(m?.role || (name === 'coordinator' ? 'coordinator' : 'worker')),
    model: String(m?.model || ''),
    isKilled: Boolean(m?.killed),
    isRoleWorker: isRoleWorker(name, m),
    isSelf: Boolean(selfId && m?.conversation_id === selfId),
  })).filter((e) => e.id && isValidId(e.id));

  let filtered = entries;
  if (hideKilled) filtered = filtered.filter((e) => !e.isKilled);
  if (!includeRoles) filtered = filtered.filter((e) => !e.isRoleWorker);

  // Order: task workers first (so the 6 slots showcase real coding workers), then coordinator, then roles, then killed.
  filtered.sort((a, b) => {
    const score = (x) => {
      if (x.isKilled) return 3;
      if (x.isRoleWorker) return 2;
      if (x.role === 'coordinator') return 1;
      return 0;
    };
    const d = score(a) - score(b);
    if (d !== 0) return d;
    return a.name.localeCompare(b.name, undefined, { numeric: true });
  });

  return { filtered, totalCount: entries.length, activeCount: entries.filter((e) => !e.isKilled).length };
}

export function getBuildVersion() {
  const now = Date.now();
  if (now - buildVerCache.at < BUILD_VER_CACHE_TTL_MS && buildVerCache.version !== '0') {
    return buildVerCache.version;
  }
  let maxMtime = 0;
  for (const [, [file]] of STATIC_FILES) {
    try {
      const m = statSync(join(__dirname, file)).mtimeMs;
      if (m > maxMtime) maxMtime = m;
    } catch (err) {
      logWarn(`getBuildVersion(${file})`, err);
    }
  }
  const version = String(Math.floor(maxMtime));
  buildVerCache = { at: now, version };
  return version;
}

export function getStaticAsset(pathname) {
  const entry = STATIC_FILES.get(pathname);
  if (!entry) return null;
  const [file, contentType] = entry;
  const fullPath = join(__dirname, file);
  try {
    const st = statSync(fullPath);
    const cached = staticAssetCache.get(file);
    let body;
    if (cached && cached.mtimeMs === st.mtimeMs && cached.size === st.size) {
      body = cached.body;
    } else {
      body = readFileSync(fullPath, 'utf-8');
      staticAssetCache.set(file, { mtimeMs: st.mtimeMs, size: st.size, body });
    }
    if (pathname === '/' || pathname === '/index.html') {
      const v = getBuildVersion();
      body = body
        .replace(/\/styles\.css(?:\?[^"']*)?/g, `/styles.css?v=${v}`)
        .replace(/\/app\.js(?:\?[^"']*)?/g, `/app.js?v=${v}`);
    }
    return { contentType, body };
  } catch (err) {
    logWarn(`getStaticAsset(${file})`, err);
    return null;
  }
}

export function handleHealth() {
  const appDataDirs = resolveAppDataDirs();
  return { ok: true, version: getBuildVersion(), appDataDirs };
}

export function handleStream(params, defaultConvId = '') {
  const appDataDirs = resolveAppDataDirs();
  const requestedConv = typeof params.conversationId === 'string' && params.conversationId
    ? params.conversationId
    : defaultConvId;
  if (requestedConv && !isValidId(requestedConv)) {
    return finalizeResponse({
      modeResolved: 'solo',
      convId: '',
      swarmInfo: null,
      panes: [],
      totalAvailable: 0,
      pageOffset: 0,
      appDataDirs,
    });
  }
  let convId = requestedConv;

  const rawMode = String(params.mode || 'active').toLowerCase();
  const modeReq = rawMode === 'swarm6' ? 'swarm12' : rawMode; // auto | active | solo | swarm12 | all
  const hideKilled = params.hideKilled !== '0' && params.hideKilled !== 'false';
  const includeRoles = params.includeRoles === '1' || params.includeRoles === 'true';
  const maxInitial = Math.max(10, Math.min(100, Number(params.maxEvents) || 45));
  const cursors = parseCursors(params.cursors);
  const pageOffset = Math.max(0, Number(params.offset) || 0);

  // If no conversationId was supplied (e.g. standalone browser mode), pick the newest active conversation.
  if (!convId && appDataDirs.length) {
    const newest = scanRecentConversations(appDataDirs, 1);
    if (newest.length) convId = newest[0].id;
  }

  let swarmInfo = null;
  let modeResolved = 'solo';
  let paneDefs = [];
  let totalAvailable = 0;

  if (modeReq === 'all') {
    modeResolved = 'all';
    const recents = scanRecentConversations(appDataDirs, PAGE_SIZE);
    paneDefs = recents.map((r, i) => ({
      id: r.id,
      appData: r.appData,
      slot: i,
      name: `chat-${r.id.slice(0, 6)}`,
      role: r.id === convId ? 'current' : 'session',
      isSelf: r.id === convId,
    }));
    totalAvailable = paneDefs.length;
  } else {
    const swarm = convId ? resolveSwarmFor(appDataDirs, convId) : null;
    const convAppData = convId ? findConvAppData(appDataDirs, convId) : null;
    const discoveredSubs = (convId && convAppData && modeReq !== 'solo')
      ? mergeSubagents(convAppData, convId, [])
      : [];

    // Check if there are recently active non-Swarm subagents (within last 10 min) so an old dead Swarm never hides them!
    let hasLiveSubagents = false;
    if (discoveredSubs.length > 0 && modeReq !== 'swarm' && modeReq !== 'swarm12') {
      const nowMs = Date.now();
      for (const s of discoveredSubs.slice(-24)) {
        const sApp = findConvAppData(appDataDirs, s.conversationId);
        const sLog = brainDirOf(sApp, s.conversationId, '.system_generated', 'logs', 'transcript.jsonl');
        if (!sLog) continue;
        try {
          if (nowMs - statSync(sLog).mtimeMs < 600_000) {
            hasLiveSubagents = true;
            break;
          }
        } catch (err) {
          logWarn('hasLiveSubagents stat', err);
        }
      }
    }

    if (swarm && modeReq !== 'solo' && !(hasLiveSubagents && (modeReq === 'auto' || modeReq === 'active'))) {
      const wantActive = modeReq === 'active';
      modeResolved = wantActive ? 'active' : 'swarm';
      const { filtered, totalCount, activeCount } = rankSwarmMembers(swarm.roster.members, convId, {
        hideKilled,
        includeRoles: wantActive ? false : includeRoles,
      });
      const boardPath = brainDirOf(swarm.appData, swarm.swarmId, '.system_generated', 'swarm', 'board.jsonl');
      const board = boardPath ? readBoardTail(boardPath, MAX_BOARD_LINES) : { head: 0, recent: [] };
      swarmInfo = {
        id: swarm.swarmId,
        title: String(swarm.roster.title || 'Native Swarm'),
        memberCount: totalCount,
        activeMembers: activeCount,
        boardHead: board.head,
        recentBoard: board.recent,
        selfName: swarm.selfName,
      };
      if (wantActive) {
        // Build all non-killed candidates (capped at 24), prioritize currently working then most recently active.
        const allDefs = filtered.slice(0, 24).map((m, i) => ({
          id: m.id,
          appData: swarm.appData,
          slot: i,
          name: m.name,
          role: m.role,
          model: m.model,
          isKilled: m.isKilled,
          isRoleWorker: m.isRoleWorker,
          isSelf: m.isSelf,
        }));
        const built = allDefs.map((def) => buildPane(def.appData, def, cursors, maxInitial));
        built.sort((a, b) => {
          const aAct = a.state !== 'waiting' && a.state !== 'killed' ? 1 : 0;
          const bAct = b.state !== 'waiting' && b.state !== 'killed' ? 1 : 0;
          if (aAct !== bAct) return bAct - aAct;
          return (b.lastEventAt || 0) - (a.lastEventAt || 0);
        });
        const top = built.slice(0, PAGE_SIZE);
        top.forEach((p, idx) => { p.slot = idx; });
        return finalizeResponse({
          modeResolved,
          convId,
          swarmInfo,
          panes: top,
          totalAvailable: built.length,
          pageOffset: 0,
          appDataDirs,
        });
      }
      totalAvailable = filtered.length;
      const slice = filtered.slice(pageOffset, pageOffset + PAGE_SIZE);
      paneDefs = slice.map((m, i) => ({
        id: m.id,
        appData: swarm.appData,
        slot: i,
        name: m.name,
        role: m.role,
        model: m.model,
        isKilled: m.isKilled,
        isRoleWorker: m.isRoleWorker,
        isSelf: m.isSelf,
      }));
    } else if (convId) {
      const appData = findConvAppData(appDataDirs, convId);
      const selfPane = buildPane(appData, {
        id: convId,
        slot: 0,
        name: swarm ? (swarm.selfName || 'agent') : `agent-${convId.slice(0, 6)}`,
        role: swarm ? 'coordinator' : 'agent',
        isSelf: true,
      }, cursors, maxInitial);

      if (modeReq === 'solo') {
        modeResolved = 'solo';
        return finalizeResponse({
          modeResolved,
          convId,
          swarmInfo: null,
          panes: [selfPane],
          totalAvailable: 1,
          pageOffset: 0,
          appDataDirs,
        });
      }

      const subList = mergeSubagents(appData, convId, selfPane.subagents || [])
        .map((s) => {
          const sApp = findConvAppData(appDataDirs, s.conversationId);
          const sLog = brainDirOf(sApp, s.conversationId, '.system_generated', 'logs', 'transcript.jsonl');
          let mtime = s.addedAt || 0;
          try { if (sLog) mtime = Math.max(mtime, statSync(sLog).mtimeMs); } catch (err) { logWarn('subList stat', err); }
          return { ...s, mtime };
        })
        .sort((a, b) => (b.mtime || 0) - (a.mtime || 0))
        .slice(0, PAGE_SIZE - 1);
      if (subList.length > 0) {
        modeResolved = modeReq === 'active' ? 'active' : 'subagents';
        const subPanes = subList.map((s, idx) =>
          buildPane(findConvAppData(appDataDirs, s.conversationId), {
            id: s.conversationId,
            slot: idx + 1,
            name: s.role || `sub-${idx + 1}`,
            role: s.typeName || 'subagent',
            isSelf: false,
          }, cursors, maxInitial)
        );
        const combined = [selfPane, ...subPanes].slice(0, PAGE_SIZE);
        if (modeReq === 'active') {
          combined.sort((a, b) => {
            const aAct = a.state !== 'waiting' && a.state !== 'killed' ? 1 : 0;
            const bAct = b.state !== 'waiting' && b.state !== 'killed' ? 1 : 0;
            if (aAct !== bAct) return bAct - aAct;
            return (b.lastEventAt || 0) - (a.lastEventAt || 0);
          });
          combined.forEach((p, idx) => { p.slot = idx; });
        }
        return finalizeResponse({
          modeResolved,
          convId,
          swarmInfo: null,
          panes: combined,
          totalAvailable: 1 + subList.length,
          pageOffset: 0,
          appDataDirs,
        });
      }

      modeResolved = modeReq === 'active' ? 'active' : (modeReq === 'swarm12' ? 'swarm12' : 'solo');
      return finalizeResponse({
        modeResolved,
        convId,
        swarmInfo: null,
        panes: [selfPane],
        totalAvailable: 1,
        pageOffset: 0,
        appDataDirs,
      });
    }
  }

  const panes = paneDefs.map((def) => buildPane(def.appData, def, cursors, maxInitial));
  return finalizeResponse({
    modeResolved,
    convId,
    swarmInfo,
    panes,
    totalAvailable,
    pageOffset,
    appDataDirs,
  });
}

function finalizeResponse({ modeResolved, convId, swarmInfo, panes, totalAvailable, pageOffset, appDataDirs }) {
  let bgTasks = [];
  if (convId && isValidId(convId)) {
    const dirs = appDataDirs || resolveAppDataDirs();
    const appData = findConvAppData(dirs, convId);
    const compactLog = brainDirOf(appData, convId, '.system_generated', 'logs', 'transcript.jsonl');
    const tasksDir = brainDirOf(appData, convId, '.system_generated', 'tasks');
    if (compactLog) bgTasks = scanBackgroundTasks(compactLog, tasksDir, convId);
  }
  let added = 0;
  let removed = 0;
  let tokPerSec = 0;
  let linesPerSec = 0;
  let activeCount = 0;

  for (const p of panes) {
    added += p.added || 0;
    removed += p.removed || 0;
    tokPerSec += p.tokPerSec || 0;
    linesPerSec += p.linesPerSec || 0;
    if (p.state !== 'waiting' && p.state !== 'killed') activeCount++;
  }

  return {
    ts: Date.now(),
    build: getBuildVersion(),
    conversationId: convId || null,
    modeResolved,
    swarm: swarmInfo,
    totalAvailable,
    pageOffset,
    panes,
    bgTasks,
    totals: {
      added,
      removed,
      tokPerSec: Math.round(tokPerSec),
      linesPerSec: Number(linesPerSec.toFixed(1)),
      activeCount,
      activeTasks: bgTasks.length,
      paneCount: panes.length,
    },
  };
}
