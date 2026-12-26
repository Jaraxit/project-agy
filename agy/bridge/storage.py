"""Persistent atomic JSON storage for history, tasks, offline queue, and APK nonces."""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


def _now_ms() -> int:
    return int(time.time() * 1000)


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{secrets.token_hex(4)}.tmp")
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
    except Exception:
        pass
    if last_err is not None:
        raise last_err


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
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
        self._lock = threading.RLock()
        self._apk_nonces: Dict[str, float] = {}  # nonce -> expires_at epoch seconds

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
        msg: Dict[str, Any] = {
            "id": make_id("msg"),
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
        if screenshot_b64:
            msg["screenshotBase64"] = screenshot_b64
        if extra:
            msg.update(extra)
        with self._lock:
            self.history["messages"].append(msg)
            self.history["messages"] = self.history["messages"][-self.MAX_MESSAGES :]
            self._save_history_locked()
        return msg

    def add_call_summary(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self.history["calls"].append(entry)
            self.history["calls"] = self.history["calls"][-self.MAX_CALLS :]
            self._save_history_locked()
        return entry

    def get_history(self, limit: int = 50) -> Dict[str, List[Dict[str, Any]]]:
        lim = max(1, min(int(limit or 50), self.MAX_MESSAGES))
        with self._lock:
            return {
                "messages": list(self.history["messages"][-lim:]),
                "calls": list(self.history["calls"][-min(lim, self.MAX_CALLS) :]),
            }

    def clear_history(self) -> None:
        with self._lock:
            self.history["messages"] = []
            self.history["calls"] = []
            self._save_history_locked()

    def _save_history_locked(self) -> None:
        _atomic_write_json(self.history_path, self.history)

    # -------- Pending Queue (HTTP fallback polling & offline replay) --------

    def enqueue_pending(self, item: Dict[str, Any]) -> Dict[str, Any]:
        record = {
            "id": item.get("id") or make_id("pq"),
            "createdAt": _now_ms(),
            "acked": False,
            **item,
        }
        with self._lock:
            # Avoid exact duplicate callIds queued twice
            if record.get("type") == "incoming_call" and record.get("callId"):
                self.tasks["pending_queue"] = [
                    x
                    for x in self.tasks["pending_queue"]
                    if not (x.get("type") == "incoming_call" and x.get("callId") == record["callId"])
                ]
            self.tasks["pending_queue"].append(record)
            self.tasks["pending_queue"] = self.tasks["pending_queue"][-self.MAX_PENDING :]
            self._save_tasks_locked()
        return record

    def get_pending(self, *, only_type: Optional[str] = None, max_age_s: float = 3600.0) -> List[Dict[str, Any]]:
        cutoff_ms = _now_ms() - int(max_age_s * 1000)
        with self._lock:
            items = [
                dict(x)
                for x in self.tasks["pending_queue"]
                if not x.get("acked")
                and x.get("createdAt", 0) >= cutoff_ms
                and (not only_type or x.get("type") == only_type)
            ]
        return items

    def ack_pending(self, ids: List[str]) -> int:
        id_set = {str(x) for x in ids if x}
        if not id_set:
            return 0
        acked_count = 0
        with self._lock:
            kept: List[Dict[str, Any]] = []
            for x in self.tasks["pending_queue"]:
                if str(x.get("id")) in id_set or str(x.get("callId", "")) in id_set:
                    acked_count += 1
                    continue
                kept.append(x)
            if acked_count:
                self.tasks["pending_queue"] = kept
                self._save_tasks_locked()
        return acked_count

    # -------- Scheduled Calls & Background Tasks --------

    def upsert_scheduled_call(self, record: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            sid = record["scheduleId"]
            self.tasks["scheduled_calls"] = [
                x for x in self.tasks["scheduled_calls"] if x.get("scheduleId") != sid
            ]
            self.tasks["scheduled_calls"].append(record)
            self._save_tasks_locked()
        return record

    def remove_scheduled_call(self, schedule_id: str) -> bool:
        with self._lock:
            before = len(self.tasks["scheduled_calls"])
            self.tasks["scheduled_calls"] = [
                x for x in self.tasks["scheduled_calls"] if x.get("scheduleId") != schedule_id
            ]
            changed = len(self.tasks["scheduled_calls"]) != before
            if changed:
                self._save_tasks_locked()
        return changed

    def list_scheduled_calls(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self.tasks["scheduled_calls"]]

    def upsert_background_task(self, record: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            jid = record["jobId"]
            self.tasks["background_tasks"] = [
                x for x in self.tasks["background_tasks"] if x.get("jobId") != jid
            ]
            self.tasks["background_tasks"].append(record)
            self.tasks["background_tasks"] = self.tasks["background_tasks"][-50:]
            self._save_tasks_locked()
        return record

    def list_background_tasks(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self.tasks["background_tasks"]]

    def save_timers(self, timers: List[Dict[str, Any]]) -> None:
        with self._lock:
            self.tasks["timers"] = list(timers)
            self._save_tasks_locked()

    def load_timers(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self.tasks["timers"]]

    def _save_tasks_locked(self) -> None:
        _atomic_write_json(self.tasks_path, self.tasks)

    # -------- Short-lived QR APK download nonces --------

    def create_apk_nonce(self, ttl_seconds: float = 120.0) -> str:
        now = time.time()
        nonce = secrets.token_urlsafe(18)
        with self._lock:
            # Prune expired nonces
            self._apk_nonces = {k: exp for k, exp in self._apk_nonces.items() if exp > now}
            self._apk_nonces[nonce] = now + max(10.0, ttl_seconds)
        return nonce

    def verify_apk_nonce(self, nonce: str) -> bool:
        if not nonce:
            return False
        now = time.time()
        with self._lock:
            self._apk_nonces = {k: exp for k, exp in self._apk_nonces.items() if exp > now}
            exp = self._apk_nonces.get(nonce)
            return bool(exp and exp > now)
