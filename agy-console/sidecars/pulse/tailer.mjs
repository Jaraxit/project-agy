/**
 * Incremental O(delta) byte-offset JSONL transcript tailer.
 * Prefers `transcript_full.jsonl` (untruncated args for full code diffs),
 * falling back to `transcript.jsonl`. Strictly read-only.
 */
import { closeSync, fstatSync, openSync, readSync, statSync } from 'node:fs';
import { processStep } from './diff.mjs';

const ANCHOR_BYTES = 64;
const COLD_START_BYTES = 512 * 1024;
const MAX_EVENTS_PER_CONV = 140;
const MAX_PATCH_HISTORY = 32;
const MAX_CACHE_CONVS = 64;
const SPEED_WINDOW_MS = 6000;
const IDLE_TIMEOUT_MS = 180_000;

const cache = new Map(); // convId -> ConvEntry

function statOf(path) {
  try {
    const s = statSync(path);
    return { ok: true, size: s.size, mtime: s.mtimeMs, ino: s.ino };
  } catch {
    return { ok: false, size: -1, mtime: 0, ino: 0 };
  }
}

function readExact(fd, length, position) {
  if (length <= 0) return Buffer.alloc(0);
  const buf = Buffer.allocUnsafe(length);
  let got = 0;
  while (got < length) {
    const n = readSync(fd, buf, got, length - got, position + got);
    if (n <= 0) return null;
    got += n;
  }
  return buf;
}

function createConvEntry(path) {
  return {
    path,
    ino: 0,
    size: 0,
    mtime: 0,
    readOffset: 0,
    headAnchor: Buffer.alloc(0),
    tailAnchor: Buffer.alloc(0),
    rem: Buffer.alloc(0),
    totalSeq: 0,
    patchRev: 0,
    events: [],          // ring buffer up to MAX_EVENTS_PER_CONV
    eventBySeq: new Map(),
    patches: [],         // [{ rev, seq, ... }]
    resetCount: 0,
    ctx: {
      steps: 0,
      added: 0,
      removed: 0,
      writes: 0,
      edits: 0,
      cmds: 0,
      reads: 0,
      waits: 0,
      errors: 0,
      tokens: 0,
      tokPerSec: 0,
      prevPlannerEndTs: 0,
      lastStepAt: 0,
      lastStepType: '',
      lastStepStatus: '',
      lastThinking: '',
      recentThoughts: [],
      recentDialog: [],
      model: '',
      state: 'waiting',
      pendingTools: [],
      subagents: [],
      recentLines: [], // [{ ts, count }]
    },
  };
}

function nextTailAnchor(prev, slice, completeLen) {
  if (completeLen >= ANCHOR_BYTES) {
    return Buffer.from(slice.subarray(completeLen - ANCHOR_BYTES, completeLen));
  }
  const combined = Buffer.concat([prev, slice.subarray(0, completeLen)]);
  return Buffer.from(combined.subarray(Math.max(0, combined.length - ANCHOR_BYTES)));
}

function nextHeadAnchor(prev, slice, completeLen) {
  if (prev.length >= ANCHOR_BYTES || completeLen <= 0) return prev;
  const combined = Buffer.concat([prev, slice.subarray(0, completeLen)]);
  return Buffer.from(combined.subarray(0, Math.min(ANCHOR_BYTES, combined.length)));
}

function appendEvents(entry, events, patches) {
  // Pair newly pushed tool events back into pendingTools sequentially.
  const toolEvs = events.filter((e) =>
    e.kind === 'write' || e.kind === 'edit' || e.kind === 'cmd' ||
    e.kind === 'read' || e.kind === 'wait' || e.kind === 'subagent' || e.kind === 'swarm' || e.kind === 'tool'
  );
  const unassigned = entry.ctx.pendingTools.filter((p) => p.seq === null && p.kind !== 'focus');

  let tIdx = 0;
  for (const ev of events) {
    const seq = ++entry.totalSeq;
    ev.seq = seq;
    if (
      tIdx < toolEvs.length &&
      ev === toolEvs[tIdx] &&
      tIdx < unassigned.length
    ) {
      unassigned[tIdx].seq = seq;
      tIdx++;
    }
    entry.events.push(ev);
    entry.eventBySeq.set(seq, ev);
    if (entry.events.length > MAX_EVENTS_PER_CONV) {
      const dropped = entry.events.shift();
      if (dropped) entry.eventBySeq.delete(dropped.seq);
    }
  }

  for (const p of patches) {
    const target = entry.eventBySeq.get(p.seq);
    if (!target) continue;
    if (p.status !== undefined) target.status = p.status;
    if (p.exitCode !== undefined) target.exitCode = p.exitCode;
    if (p.preview !== undefined) target.preview = p.preview;
    if (p.failed !== undefined) target.failed = p.failed;
    if (p.subagentId !== undefined) target.subagentId = p.subagentId;
    const rev = ++entry.patchRev;
    entry.patches.push({ rev, ...p });
    if (entry.patches.length > MAX_PATCH_HISTORY) {
      entry.patches.shift();
    }
  }
}

function processBufferLines(entry, buf, dropFirstPartial = false) {
  let start = 0;
  if (dropFirstPartial) {
    const firstNl = buf.indexOf(0x0a);
    if (firstNl < 0) return;
    start = firstNl + 1;
  }
  while (start < buf.length) {
    const nl = buf.indexOf(0x0a, start);
    const end = nl < 0 ? buf.length : nl;
    if (end > start) {
      const line = buf.toString('utf-8', start, end).trim();
      if (line) {
        try {
          const step = JSON.parse(line);
          const { events, patches } = processStep(step, entry.ctx);
          if (events.length || patches.length) {
            appendEvents(entry, events, patches);
          }
        } catch {
          // Skip torn or malformed JSONL line gracefully.
        }
      }
    }
    start = end + 1;
  }
}

function readTranscriptFile(entry, path, st) {
  let fd = -1;
  try {
    fd = openSync(path, 'r');
    const fst = fstatSync(fd);
    const canAppend =
      entry.path === path &&
      entry.readOffset > 0 &&
      entry.ino === fst.ino &&
      fst.size >= entry.size &&
      entry.readOffset <= fst.size;

    if (canAppend) {
      if (entry.headAnchor.length > 0) {
        const head = readExact(fd, entry.headAnchor.length, 0);
        if (!head || !head.equals(entry.headAnchor)) {
          return readColdStart(entry, fd, path, fst);
        }
      }
      if (entry.tailAnchor.length > 0) {
        const tail = readExact(fd, entry.tailAnchor.length, entry.readOffset - entry.tailAnchor.length);
        if (!tail || !tail.equals(entry.tailAnchor)) {
          return readColdStart(entry, fd, path, fst);
        }
      }
      const deltaLen = fst.size - entry.readOffset;
      if (deltaLen === 0) {
        entry.mtime = fst.mtimeMs;
        return;
      }
      const slice = readExact(fd, deltaLen, entry.readOffset);
      if (!slice) return readColdStart(entry, fd, path, fst);
      if (entry.rem.length > 0 && (slice.length < entry.rem.length || !slice.subarray(0, entry.rem.length).equals(entry.rem))) {
        return readColdStart(entry, fd, path, fst);
      }
      const lastNl = slice.lastIndexOf(0x0a);
      if (lastNl >= 0) {
        const completeLen = lastNl + 1;
        const completeBuf = slice.subarray(0, completeLen);
        processBufferLines(entry, completeBuf, false);
        entry.readOffset += completeLen;
        entry.tailAnchor = nextTailAnchor(entry.tailAnchor, slice, completeLen);
        entry.headAnchor = nextHeadAnchor(entry.headAnchor, slice, completeLen);
      }
      entry.rem = Buffer.from(slice.subarray(lastNl + 1));
      entry.size = fst.size;
      entry.mtime = fst.mtimeMs;
      return;
    }

    return readColdStart(entry, fd, path, fst);
  } catch {
    // Ignore transient read error (file being rotated/locked).
  } finally {
    if (fd >= 0) {
      try {
        closeSync(fd);
      } catch (err) {
        if (err && err.code !== 'ENOENT' && err.code !== 'EBADF') {
          console.error(`[agy-console] tailer closeSync: ${err.message || err}`);
        }
      }
    }
  }
}

function readColdStart(entry, fd, path, fst) {
  const prevReset = entry.resetCount + 1;
  const fresh = createConvEntry(path);
  fresh.resetCount = prevReset;
  Object.assign(entry, fresh);

  const dropFirst = fst.size > COLD_START_BYTES;
  const startPos = dropFirst ? fst.size - COLD_START_BYTES : 0;
  const readLen = fst.size - startPos;
  const buf = readExact(fd, readLen, startPos);
  if (!buf) return;

  const lastNl = buf.lastIndexOf(0x0a);
  if (lastNl >= 0) {
    const completeLen = lastNl + 1;
    processBufferLines(entry, buf.subarray(0, completeLen), dropFirst);
    entry.readOffset = startPos + completeLen;
    entry.tailAnchor = nextTailAnchor(Buffer.alloc(0), buf, completeLen);
    if (startPos === 0) {
      entry.headAnchor = Buffer.from(buf.subarray(0, Math.min(ANCHOR_BYTES, completeLen)));
    } else {
      entry.headAnchor = readExact(fd, Math.min(ANCHOR_BYTES, fst.size), 0) || Buffer.alloc(0);
    }
  } else {
    entry.readOffset = startPos;
  }
  entry.rem = Buffer.from(buf.subarray(lastNl + 1));
  entry.size = fst.size;
  entry.mtime = fst.mtimeMs;
  entry.ino = fst.ino;
}

function pickTranscriptInfo(fullPath, compactPath) {
  if (fullPath) {
    const st = statOf(fullPath);
    if (st.ok) return { path: fullPath, st };
  }
  if (compactPath) {
    const st = statOf(compactPath);
    if (st.ok) return { path: compactPath, st };
  }
  return null;
}

export function pickTranscriptPath(fullPath, compactPath) {
  const info = pickTranscriptInfo(fullPath, compactPath);
  return info ? info.path : null;
}

function touch(key, val) {
  cache.delete(key);
  cache.set(key, val);
  if (cache.size > MAX_CACHE_CONVS) {
    cache.delete(cache.keys().next().value);
  }
}

export function readConversation(convId, fullPath, compactPath, { sinceSeq = 0, sincePatchRev = 0, maxInitial = 60 } = {}) {
  const picked = pickTranscriptInfo(fullPath, compactPath);
  if (!picked) {
    return {
      exists: false,
      totalSeq: 0,
      patchRev: 0,
      reset: false,
      events: [],
      patches: [],
      stats: emptyStats(),
      subagents: [],
    };
  }
  const { path: chosen, st } = picked;

  let entry = cache.get(convId);
  if (!entry) {
    entry = createConvEntry(chosen);
    touch(convId, entry);
  } else {
    touch(convId, entry);
  }

  if (st.ok && (entry.path !== chosen || entry.size !== st.size || entry.mtime !== st.mtime || entry.ino !== st.ino)) {
    readTranscriptFile(entry, chosen, st);
  }

  // Prune rolling speed window.
  const now = Date.now();
  const cutoff = now - SPEED_WINDOW_MS;
  while (entry.ctx.recentLines.length && entry.ctx.recentLines[0].ts < cutoff) {
    entry.ctx.recentLines.shift();
  }
  const winLines = entry.ctx.recentLines.reduce((acc, r) => acc + r.count, 0);
  const linesPerSec = Number((winLines / (SPEED_WINDOW_MS / 1000)).toFixed(1));

  // If transcript hasn't been touched recently and wasn't waiting/killed, calm down visual state.
  let effectiveState = entry.ctx.state;
  const lastTouch = Math.max(entry.mtime || 0, entry.ctx.lastStepAt || 0);
  if (
    effectiveState !== 'waiting' &&
    effectiveState !== 'waiting_task' &&
    effectiveState !== 'error' &&
    effectiveState !== 'quota' &&
    lastTouch > 0 &&
    now - lastTouch > IDLE_TIMEOUT_MS
  ) {
    effectiveState = 'waiting';
  }
  if (effectiveState === 'waiting_task' && lastTouch > 0 && now - lastTouch > 600_000) {
    effectiveState = 'waiting';
  }

  // Determine whether client cursor is still valid or needs a fresh tail snapshot.
  const isReset = sinceSeq > entry.totalSeq;
  let events;
  if (sinceSeq <= 0 || isReset) {
    events = entry.events.slice(-maxInitial);
  } else {
    events = entry.events.filter((e) => e.seq > sinceSeq);
  }

  const patches = isReset
    ? []
    : entry.patches.filter((p) => p.rev > sincePatchRev && p.seq <= sinceSeq);

  return {
    exists: true,
    totalSeq: entry.totalSeq,
    patchRev: entry.patchRev,
    reset: isReset,
    events,
    patches,
    subagents: entry.ctx.subagents,
    stats: {
      steps: entry.ctx.steps,
      added: entry.ctx.added,
      removed: entry.ctx.removed,
      writes: entry.ctx.writes,
      edits: entry.ctx.edits,
      cmds: entry.ctx.cmds,
      reads: entry.ctx.reads,
      waits: entry.ctx.waits || 0,
      errors: entry.ctx.errors,
      tokens: entry.ctx.tokens,
      tokPerSec: effectiveState === 'waiting' ? 0 : entry.ctx.tokPerSec,
      linesPerSec,
      model: entry.ctx.model,
      state: effectiveState,
      lastEventAt: lastTouch,
      lastThinking: entry.ctx.lastThinking,
      recentThoughts: entry.ctx.recentThoughts,
      recentDialog: entry.ctx.recentDialog,
    },
  };
}

function emptyStats() {
  return {
    steps: 0,
    added: 0,
    removed: 0,
    writes: 0,
    edits: 0,
    cmds: 0,
    reads: 0,
    waits: 0,
    errors: 0,
    tokens: 0,
    tokPerSec: 0,
    linesPerSec: 0,
    model: '',
    state: 'waiting',
    lastEventAt: 0,
    lastThinking: '',
    recentThoughts: [],
    recentDialog: [],
  };
}
