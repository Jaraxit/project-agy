"""Persistent atomic JSON storage for history, tasks, offline queue, and APK nonces."""

from __future__ import annotations

import base64
import copy
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

LOG = logging.getLogger(__name__)
MAX_APK_NONCES = 256


def _now_ms() -> int:
    return int(time.time() * 1000)


def _atomic_write_json(path: Path, data: Any, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{secrets.token_hex(4)}.tmp")
    if compact:
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        encoded = json.dumps(data, ensure_ascii=False, indent=2)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(encoded)
        f.flush()
        os.fsync(f.fileno())
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.015 * (attempt + 1))
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    if last_err is not None:
        raise last_err


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        LOG.warning("Failed to read JSON %s (%s); quarantining file", path, exc)
        try:
            corrupt = path.with_suffix(path.suffix + f".corrupt.{int(time.time())}")
            os.replace(path, corrupt)
        except OSError:
            LOG.warning("Could not rename corrupt file %s", path)
        return default


def make_id(prefix: str = "id") -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


class BridgeStorage:
    """Thread-safe store for chat/call history, persistent scheduled tasks, and pending phone queue."""

    MAX_MESSAGES = 200
    MAX_CALLS = 50
    MAX_PENDING = 100

    def __init__(self, history_path: Path, tasks_path: Path) -> None:
        self.history_path = Path(history_path)
        self.tasks_path = Path(tasks_path)
        self._uploads_dir = self.history_path.parent / "uploads"
        self._lock = threading.RLock()
        self._io_lock = threading.Lock()
        self._apk_nonces: Dict[str, tuple[float, int]] = {}  # nonce -> (expires_at, uses_left)

        raw_hist = _read_json(self.history_path, {})
        self.history: Dict[str, List[Dict[str, Any]]] = {
            "messages": list(raw_hist.get("messages", []))[-self.MAX_MESSAGES :]
            if isinstance(raw_hist, dict)
            else [],
            "calls": list(raw_hist.get("calls", []))[-self.MAX_CALLS :]
            if isinstance(raw_hist, dict)
            else [],
        }

        raw_tasks = _read_json(self.tasks_path, {})
        if not isinstance(raw_tasks, dict):
            raw_tasks = {}
        self.tasks: Dict[str, List[Dict[str, Any]]] = {
            "scheduled_calls": list(raw_tasks.get("scheduled_calls", [])),
            "background_tasks": list(raw_tasks.get("background_tasks", []))[-50:],
            "pending_queue": list(raw_tasks.get("pending_queue", []))[-self.MAX_PENDING :],
            "timers": list(raw_tasks.get("timers", [])),
        }

    # -------- History --------

    def _offload_screenshot_b64(self, msg_id: str, screenshot_b64: str) -> Optional[Dict[str, str]]:
        """Persist inline screenshot base64 as a file in uploads/ to keep history.json small."""
        raw = str(screenshot_b64 or "").strip()
        if not raw:
            return None
        if "," in raw and raw.lower().startswith("data:"):
            raw = raw.split(",", 1)[1]
        if len(raw) > 12 * 1024 * 1024:
            return None
        try:
            blob = base64.b64decode(raw, validate=True)
        except Exception:
            return None
        if not blob:
            return None
        if blob[:8] == b"\x89PNG\r\n\x1a\n":
            ext, mtype = "png", "image/png"
        elif blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
            ext, mtype = "webp", "image/webp"
        elif blob[:6] in (b"GIF87a", b"GIF89a"):
            ext, mtype = "gif", "image/gif"
        else:
            ext, mtype = "jpg", "image/jpeg"
        try:
            self._uploads_dir.mkdir(parents=True, exist_ok=True)
            fname = f"hist_{msg_id}.{ext}"
            target = (self._uploads_dir.resolve() / fname).resolve()
            if target.parent != self._uploads_dir.resolve():
                return None
            target.write_bytes(blob)
            return {"attachmentUrl": f"/api/uploads/{fname}", "mediaType": mtype, "filename": fname}
        except OSError as exc:
            LOG.warning("Failed to offload screenshot %s: %s", msg_id, exc)
            return None

    def _write_snapshot(self, path: Path, snapshot: Any) -> None:
        with self._io_lock:
            _atomic_write_json(path, snapshot, compact=True)

    def add_message(
        self,
        *,
        role: str,
        text: str,
        sender: Optional[str] = None,
        urgent: bool = False,
        from_voice: bool = False,
        is_question: bool = False,
        actor: str = "antigravity",
        parent: Optional[str] = None,
        silent: bool = False,
        chain_label: Optional[str] = None,
        screenshot_b64: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        msg_id = make_id("msg")
        msg: Dict[str, Any] = {
            "id": msg_id,
            "role": role,
            "sender": sender or ("Вы" if role == "user" else actor.title()),
            "text": str(text or "").strip(),
            "ts": _now_ms(),
            "urgent": bool(urgent),
            "fromVoice": bool(from_voice),
            "isQuestion": bool(is_question),
            "actor": actor,
            "parent": parent,
            "silent": bool(silent),
        }
        if chain_label:
            msg["chain_label"] = chain_label
        if extra:
            msg.update(copy.deepcopy(extra))
        persisted = copy.deepcopy(msg)
        if screenshot_b64:
            # Keep screenshotBase64 on returned copy for live WS broadcast while persisting file URL on disk.
            msg["screenshotBase64"] = screenshot_b64
            meta = self._offload_screenshot_b64(msg_id, screenshot_b64)
            if meta is not None:
                persisted.setdefault("attachmentUrl", meta["attachmentUrl"])
                persisted.setdefault("mediaType", meta["mediaType"])
                persisted.setdefault("filename", meta["filename"])
                msg.setdefault("attachmentUrl", meta["attachmentUrl"])
                msg.setdefault("mediaType", meta["mediaType"])
                msg.setdefault("filename", meta["filename"])
            else:
                persisted["screenshotBase64"] = screenshot_b64
        with self._lock:
            self.history["messages"].append(persisted)
            self.history["messages"] = self.history["messages"][-self.MAX_MESSAGES :]
            snap = copy.deepcopy(self.history)
        self._write_snapshot(self.history_path, snap)
        return copy.deepcopy(msg)

    def add_call_summary(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        stored = copy.deepcopy(entry)
        with self._lock:
            self.history["calls"].append(stored)
            self.history["calls"] = self.history["calls"][-self.MAX_CALLS :]
            snap = copy.deepcopy(self.history)
        self._write_snapshot(self.history_path, snap)
        return copy.deepcopy(stored)

    def get_history(self, limit: int = 50) -> Dict[str, List[Dict[str, Any]]]:
        lim = max(1, min(int(limit or 50), self.MAX_MESSAGES))
        with self._lock:
            return {
                "messages": copy.deepcopy(self.history["messages"][-lim:]),
                "calls": copy.deepcopy(self.history["calls"][-min(lim, self.MAX_CALLS) :]),
            }

    def clear_history(self) -> None:
        with self._lock:
            self.history["messages"] = []
            self.history["calls"] = []
            snap = copy.deepcopy(self.history)
        self._write_snapshot(self.history_path, snap)

    # -------- Pending Queue (HTTP fallback polling & offline replay) --------

    def _prune_pending_locked(self, max_age_s: float = 3600.0) -> bool:
        cutoff_ms = _now_ms() - int(max_age_s * 1000)
        before = len(self.tasks["pending_queue"])
        self.tasks["pending_queue"] = [
            x
            for x in self.tasks["pending_queue"]
            if not x.get("acked") and x.get("createdAt", 0) >= cutoff_ms
        ]
        return len(self.tasks["pending_queue"]) != before

    def enqueue_pending(self, item: Dict[str, Any]) -> Dict[str, Any]:
        base = copy.deepcopy(item)
        item_id = base.get("id") or make_id("pq")
        record = {
            **base,
            "id": item_id,
            "createdAt": _now_ms(),
            "acked": False,
        }
        with self._lock:
            self._prune_pending_locked()
            # Avoid exact duplicate callIds queued twice
            if record.get("type") == "incoming_call" and record.get("callId"):
                self.tasks["pending_queue"] = [
                    x
                    for x in self.tasks["pending_queue"]
                    if not (x.get("type") == "incoming_call" and x.get("callId") == record["callId"])
                ]
            self.tasks["pending_queue"].append(record)
            self.tasks["pending_queue"] = self.tasks["pending_queue"][-self.MAX_PENDING :]
            snap = copy.deepcopy(self.tasks)
        self._write_snapshot(self.tasks_path, snap)
        return copy.deepcopy(record)

    def get_pending(self, *, only_type: Optional[str] = None, max_age_s: float = 3600.0) -> List[Dict[str, Any]]:
        cutoff_ms = _now_ms() - int(max_age_s * 1000)
        with self._lock:
            pruned = self._prune_pending_locked(max_age_s=max(3600.0, max_age_s))
            items = [
                copy.deepcopy(x)
                for x in self.tasks["pending_queue"]
                if not x.get("acked")
                and x.get("createdAt", 0) >= cutoff_ms
                and (not only_type or x.get("type") == only_type)
            ]
            snap = copy.deepcopy(self.tasks) if pruned else None
        if snap is not None:
            self._write_snapshot(self.tasks_path, snap)
        return items

    def ack_pending(self, ids: List[str], *, match_call_id: bool = False,
                    only_type: Optional[str] = None) -> int:
        id_set = {str(x) for x in ids if x}
        if not id_set:
            return 0
        acked_count = 0
        with self._lock:
            kept: List[Dict[str, Any]] = []
            for x in self.tasks["pending_queue"]:
                hit = str(x.get("id")) in id_set or (match_call_id and str(x.get("callId", "")) in id_set)
                if hit and not x.get("acked") and (only_type is None or x.get("type") == only_type):
                    x["acked"] = True
                    acked_count += 1
                    continue
                if not x.get("acked"):
                    kept.append(x)
            if acked_count:
                self.tasks["pending_queue"] = kept
                snap = copy.deepcopy(self.tasks)
            else:
                snap = None
        if snap is not None:
            self._write_snapshot(self.tasks_path, snap)
        return acked_count

    # -------- Scheduled Calls & Background Tasks --------

    def upsert_scheduled_call(self, record: Dict[str, Any]) -> Dict[str, Any]:
        stored = copy.deepcopy(record)
        with self._lock:
            sid = stored["scheduleId"]
            self.tasks["scheduled_calls"] = [
                x for x in self.tasks["scheduled_calls"] if x.get("scheduleId") != sid
            ]
            self.tasks["scheduled_calls"].append(stored)
            snap = copy.deepcopy(self.tasks)
        self._write_snapshot(self.tasks_path, snap)
        return copy.deepcopy(stored)

    def remove_scheduled_call(self, schedule_id: str) -> bool:
        with self._lock:
            before = len(self.tasks["scheduled_calls"])
            self.tasks["scheduled_calls"] = [
                x for x in self.tasks["scheduled_calls"] if x.get("scheduleId") != schedule_id
            ]
            changed = len(self.tasks["scheduled_calls"]) != before
            snap = copy.deepcopy(self.tasks) if changed else None
        if snap is not None:
            self._write_snapshot(self.tasks_path, snap)
        return changed

    def list_scheduled_calls(self) -> List[Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self.tasks["scheduled_calls"])

    def upsert_background_task(self, record: Dict[str, Any]) -> Dict[str, Any]:
        stored = copy.deepcopy(record)
        with self._lock:
            jid = stored["jobId"]
            self.tasks["background_tasks"] = [
                x for x in self.tasks["background_tasks"] if x.get("jobId") != jid
            ]
            self.tasks["background_tasks"].append(stored)
            self.tasks["background_tasks"] = self.tasks["background_tasks"][-50:]
            snap = copy.deepcopy(self.tasks)
        self._write_snapshot(self.tasks_path, snap)
        return copy.deepcopy(stored)

    def save_timers(self, timers: List[Dict[str, Any]]) -> None:
        with self._lock:
            self.tasks["timers"] = copy.deepcopy(list(timers))
            snap = copy.deepcopy(self.tasks)
        self._write_snapshot(self.tasks_path, snap)

    def load_timers(self) -> List[Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self.tasks["timers"])

    # -------- Short-lived QR APK download nonces --------

    def create_apk_nonce(self, ttl_seconds: float = 120.0, max_uses: int = 2) -> str:
        now = time.time()
        nonce = secrets.token_urlsafe(18)
        uses = max(1, int(max_uses or 1))
        with self._lock:
            self._apk_nonces = {k: v for k, v in self._apk_nonces.items() if v[0] > now and v[1] > 0}
            if len(self._apk_nonces) >= MAX_APK_NONCES:
                oldest = sorted(self._apk_nonces.items(), key=lambda kv: kv[1][0])
                for k, _ in oldest[: len(self._apk_nonces) - MAX_APK_NONCES + 1]:
                    self._apk_nonces.pop(k, None)
            self._apk_nonces[nonce] = (now + max(10.0, ttl_seconds), uses)
        return nonce

    def verify_apk_nonce(self, nonce: str) -> bool:
        if not nonce:
            return False
        now = time.time()
        with self._lock:
            self._apk_nonces = {k: v for k, v in self._apk_nonces.items() if v[0] > now and v[1] > 0}
            entry = self._apk_nonces.get(nonce)
            if not entry:
                return False
            exp, uses_left = entry
            if exp <= now or uses_left <= 0:
                self._apk_nonces.pop(nonce, None)
                return False
            if uses_left <= 1:
                self._apk_nonces.pop(nonce, None)
            else:
                self._apk_nonces[nonce] = (exp, uses_left - 1)
            return True
