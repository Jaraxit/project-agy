"""Persistent `agy acp --stdio` client and Antigravity delegator for Nevada.

Fixes all Nevada v1 subprocess bugs:
- Always drains `stderr` on a dedicated daemon thread (zero pipe deadlocks).
- Enforces per-turn timeouts on all RPC calls and prompts.
- Recovers from EOF / live `agy.exe` self-update mid-request (Dec 5 crash fix)
  by restarting once, re-injecting the system prompt, and retrying the request.
- Smoothly rotates sessions every 24 turns.
- Auto-restores primary model in `finally:` after fallback model usage.
- Kills subprocess trees cleanly on Windows (`taskkill /T /F /PID`).
- Uses `%LOCALAPPDATA%\\project-agy\\nevada-cwd` (no stale OneDrive Desktop).
- Redacts secrets/tokens from all logs and error strings.
"""

from __future__ import annotations

from collections import deque
import base64
from dataclasses import dataclass, replace
import json
import logging
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

from .desktop_bridge import CREATE_NO_WINDOW, kill_process_tree

log = logging.getLogger("project_agy.nevada.acp")

_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]+|AIza[0-9A-Za-z\-_]{20,}|(?:token|key|secret|csrf|password)[=:]\s*[\"']?[A-Za-z0-9._\-]{8,})",
    re.IGNORECASE,
)


def sanitize_log_text(text: str, max_len: int = 240) -> str:
    """Redact potential credentials from logs/errors."""
    clean = _SECRET_RE.sub("<REDACTED>", str(text or ""))
    clean = clean.replace("\r", " ").replace("\n", " ").strip()
    return clean[:max_len]


def default_agy_exe() -> str:
    candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
    if candidate.exists():
        return str(candidate)
    return shutil.which("agy") or str(candidate)


def default_nevada_cwd() -> str:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    cwd = Path(base) / "project-agy" / "nevada-cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    return str(cwd)


def _extract_chunk_text(params: dict[str, Any]) -> str | None:
    update = params.get("update")
    if not isinstance(update, dict):
        update = params
    kind = str(
        update.get("sessionUpdate")
        or update.get("session_update")
        or update.get("kind")
        or ""
    ).lower()
    if kind not in ("agent_message_chunk", "message_chunk", "agent_message", "text_chunk"):
        return None
    content = update.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if content.get("type") in (None, "text") and isinstance(content.get("text"), str):
            return content["text"]
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") in (None, "text") and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        if parts:
            return "".join(parts)
    if isinstance(update.get("text"), str):
        return update["text"]
    return None


@dataclass(frozen=True)
class AcpTurnResult:
    """Result & timing metrics for one Nevada ACP turn."""

    text: str
    ttft_ms: float
    total_ms: float
    model: str
    ok: bool = True
    cancelled: bool = False
    restarted: bool = False
    rotated: bool = False
    error: str | None = None


_MAX_PENDING_RESPONSES = 64
_MAX_OUTBOUND_REPLIES = 64


class NevadaAcpClient:
    """Persistent warm JSON-RPC 2.0 client over `agy acp --stdio`."""

    def __init__(
        self,
        *,
        agy_path: str | None = None,
        model: str = "gemini-helium-low",
        fallback_model: str = "gemini-helium-xhigh",
        cwd: str | None = None,
        rotate_every_turns: int = 24,
        default_timeout_s: float = 25.0,
        eof_retry_delay_s: float = 0.6,
        extra_env: dict[str, str] | None = None,
        on_status: Callable[[str], None] | None = None,
        popen_factory: Callable[..., Any] | None = None,
        command: list[str] | None = None,
    ) -> None:
        self.agy_path = agy_path or default_agy_exe()
        self.model = model
        self.fallback_model = fallback_model
        self.cwd = cwd or default_nevada_cwd()
        self.rotate_every_turns = max(1, int(rotate_every_turns))
        self.default_timeout_s = float(default_timeout_s)
        self.eof_retry_delay_s = max(0.0, float(eof_retry_delay_s))
        self.extra_env = dict(extra_env) if extra_env else None
        self.on_status = on_status
        self._popen_factory = popen_factory or subprocess.Popen
        self._command = list(command) if command else None

        self._lock = threading.RLock()
        self._ask_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._cond = threading.Condition(self._lock)

        self._proc: Any = None
        self._reader_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self._writer_thread: threading.Thread | None = None
        self._reply_queue: queue.Queue[dict[str, Any] | None] | None = None
        self._stderr_tail: deque[str] = deque(maxlen=24)

        self._next_id = 1
        self._responses: dict[int, dict[str, Any]] = {}
        self._eof = False
        self._closing = False

        self._session_id: str | None = None
        self._current_model: str | None = None
        self._turns_in_session = 0
        self._supports_image: bool | None = None
        self.needs_system_prompt = True
        self._rotate_pending = False

        self._active_on_chunk: Callable[[str], None] | None = None
        self._active_cancelled = False
        self._active_session_id: str | None = None
        self._active_chunks: list[str] = []
        self._active_first_chunk_ts: float | None = None

        self.total_turns = 0
        self.restart_count = 0
        self.rotation_count = 0
        self.last_ttft_ms = 0.0
        self.last_total_ms = 0.0
        self.last_error: str | None = None

    @property
    def is_alive(self) -> bool:
        with self._lock:
            proc = self._proc
            eof = self._eof
        return proc is not None and not eof and proc.poll() is None

    @property
    def session_id(self) -> str | None:
        with self._lock:
            return self._session_id

    @property
    def current_model(self) -> str | None:
        with self._lock:
            return self._current_model

    @property
    def stderr_tail(self) -> list[str]:
        with self._lock:
            return list(self._stderr_tail)

    def start(self) -> None:
        """Spawn ACP subprocess, initialize JSON-RPC, open session, and select primary model."""
        with self._lock:
            if self._closing:
                raise RuntimeError("ACP client is closing")
            proc = self._proc
            if proc is not None and not self._eof and proc.poll() is None and self._session_id:
                return
            old_proc, old_q = self._detach_proc_locked()
        self._kill_proc(old_proc, old_q)
        with self._lock:
            if self._closing:
                raise RuntimeError("ACP client is closing")
            self._spawn_locked()
        try:
            self._handshake()
        except Exception:
            with self._lock:
                bad_proc, bad_q = self._detach_proc_locked()
            self._kill_proc(bad_proc, bad_q)
            raise

    def _ensure_cwd(self) -> str:
        p = Path(self.cwd)
        p.mkdir(parents=True, exist_ok=True)
        return str(p)

    def _spawn_locked(self) -> None:
        work_cwd = self._ensure_cwd()
        self._responses.clear()
        self._eof = False
        self._session_id = None
        self._current_model = None
        self._turns_in_session = 0
        self.needs_system_prompt = True
        self._stderr_tail.clear()

        env = os.environ.copy()
        if self.extra_env:
            env.update(self.extra_env)

        cmd = self._command or [self.agy_path, "acp", "--stdio"]
        self._proc = self._popen_factory(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=work_cwd,
            env=env,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        proc = self._proc
        reply_q: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=_MAX_OUTBOUND_REPLIES)
        self._reply_queue = reply_q
        self._reader_thread = threading.Thread(
            target=self._reader_loop, args=(proc,), name="nevada-acp-stdout", daemon=True
        )
        self._stderr_thread = threading.Thread(
            target=self._stderr_loop, args=(proc,), name="nevada-acp-stderr", daemon=True
        )
        self._writer_thread = threading.Thread(
            target=self._writer_loop, args=(proc, reply_q), name="nevada-acp-writer", daemon=True
        )
        self._reader_thread.start()
        self._stderr_thread.start()
        self._writer_thread.start()

    def _handshake(self) -> None:
        init_res = self._rpc_call(
            "initialize",
            {"protocolVersion": 1, "clientCapabilities": {}},
            timeout_s=15.0,
        )
        caps = init_res.get("agentCapabilities", {}) if isinstance(init_res, dict) else {}
        pcaps = caps.get("promptCapabilities", {}) if isinstance(caps, dict) else {}
        if isinstance(pcaps, dict) and "image" in pcaps:
            with self._lock:
                self._supports_image = bool(pcaps.get("image"))
        self._create_session(select_model=self.model)

    def _create_session(self, *, select_model: str | None = None) -> str:
        work_cwd = self._ensure_cwd()
        res = self._rpc_call(
            "session/new",
            {"cwd": work_cwd, "mcpServers": []},
            timeout_s=15.0,
        )
        sid = res.get("sessionId")
        if not sid:
            raise RuntimeError("ACP session/new returned no sessionId")
        with self._lock:
            self._session_id = str(sid)
            self._current_model = None
            self._turns_in_session = 0
            self.needs_system_prompt = True

        target = select_model or self.model
        if target:
            self._apply_model_with_fallback(target)
        return str(sid)

    def _apply_model_with_fallback(self, model_id: str) -> None:
        try:
            self.set_model(model_id)
        except Exception as exc:
            self.last_error = sanitize_log_text(str(exc))
            if self.fallback_model and model_id != self.fallback_model:
                self.set_model(self.fallback_model)
            else:
                raise

    def set_model(self, model_id: str) -> None:
        with self._lock:
            sid = self._session_id
            if not sid:
                raise RuntimeError("ACP session is not initialized")
            if self._current_model == model_id:
                return
        self._rpc_call("session/set_model", {"sessionId": sid, "modelId": model_id}, timeout_s=8.0)
        with self._lock:
            self._current_model = model_id

    def rotate_session(self, *, select_model: str | None = None) -> None:
        with self._lock:
            old_sid = self._session_id
        if old_sid and self.is_alive:
            try:
                self._rpc_call("session/close", {"sessionId": old_sid}, timeout_s=4.0)
            except Exception:
                pass
        self._create_session(select_model=select_model or self.model)
        with self._lock:
            self.rotation_count += 1
            self._rotate_pending = False

    def request_session_reset(self) -> None:
        """Schedule a clean ACP session rotation before the next turn (e.g. name change)."""
        with self._lock:
            self._rotate_pending = True
            self.needs_system_prompt = True

    def cancel(self) -> None:
        with self._lock:
            self._active_cancelled = True
            sid = self._active_session_id or self._session_id
            self._cond.notify_all()
        if sid and self.is_alive:
            try:
                self._send_json(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/cancel",
                        "params": {"sessionId": sid},
                    }
                )
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            self._closing = True
            sid = self._session_id
            self._active_cancelled = True
            self._cond.notify_all()
        if sid and self.is_alive:
            try:
                self._send_json(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/close",
                        "params": {"sessionId": sid},
                    }
                )
            except Exception:
                pass
        with self._lock:
            proc, reply_q = self._detach_proc_locked()
        self._kill_proc(proc, reply_q)

    def _detach_proc_locked(self) -> tuple[Any, queue.Queue[dict[str, Any] | None] | None]:
        proc = self._proc
        reply_q = self._reply_queue
        self._proc = None
        self._reply_queue = None
        self._eof = True
        self._responses.clear()
        self._cond.notify_all()
        return proc, reply_q

    @staticmethod
    def _stop_reply_queue(reply_q: queue.Queue[dict[str, Any] | None] | None) -> None:
        if reply_q is None:
            return
        try:
            reply_q.put_nowait(None)
        except queue.Full:
            try:
                reply_q.get_nowait()
            except queue.Empty:
                pass
            try:
                reply_q.put_nowait(None)
            except queue.Full:
                pass

    def _kill_proc(self, proc: Any, reply_q: queue.Queue[dict[str, Any] | None] | None = None) -> None:
        self._stop_reply_queue(reply_q)
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                kill_process_tree(getattr(proc, "pid", 0))
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        for stream_name in ("stdout", "stderr"):
            stream = getattr(proc, stream_name, None)
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    def ask(
        self,
        prompt_text: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        image_bytes: bytes | None = None,
        image_mime: str = "image/jpeg",
        on_chunk: Callable[[str], None] | None = None,
        abort_event: threading.Event | None = None,
        timeout_s: float | None = None,
        allow_rotate: bool = True,
    ) -> AcpTurnResult:
        """Send one prompt with EOF/self-update retry, timeout, rotation, and model restore."""
        while not self._ask_lock.acquire(timeout=0.1):
            if abort_event is not None and abort_event.is_set():
                return AcpTurnResult(
                    text="",
                    ttft_ms=0.0,
                    total_ms=0.0,
                    model=model or self.model,
                    ok=False,
                    cancelled=True,
                )
        try:
            return self._ask_serialized(
                prompt_text,
                system_prompt=system_prompt,
                model=model,
                image_bytes=image_bytes,
                image_mime=image_mime,
                on_chunk=on_chunk,
                abort_event=abort_event,
                timeout_s=timeout_s,
                allow_rotate=allow_rotate,
            )
        finally:
            self._ask_lock.release()

    def _ask_serialized(
        self,
        prompt_text: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        image_bytes: bytes | None = None,
        image_mime: str = "image/jpeg",
        on_chunk: Callable[[str], None] | None = None,
        abort_event: threading.Event | None = None,
        timeout_s: float | None = None,
        allow_rotate: bool = True,
    ) -> AcpTurnResult:
        timeout = self.default_timeout_s if timeout_s is None else float(timeout_s)
        restarted = False
        rotated = False

        if abort_event is not None and abort_event.is_set():
            return AcpTurnResult(
                text="",
                ttft_ms=0.0,
                total_ms=0.0,
                model=model or self.model,
                ok=False,
                cancelled=True,
            )

        try:
            with self._lock:
                self._closing = False
                force_rotate = bool(self._rotate_pending)
                has_session = bool(self._session_id)
                turns = self._turns_in_session
            if not self.is_alive or not has_session:
                if self.on_status:
                    self.on_status("Подключаюсь к модели…")
                self.start()
                restarted = True
                with self._lock:
                    self._rotate_pending = False
            elif force_rotate or (allow_rotate and turns >= self.rotate_every_turns):
                self.rotate_session(select_model=model or self.model)
                rotated = True
        except Exception as exc:
            msg = sanitize_log_text(str(exc))
            self.last_error = msg
            return AcpTurnResult(
                text="",
                ttft_ms=0.0,
                total_ms=0.0,
                model=model or self.model,
                ok=False,
                error=msg,
            )

        def _with_system() -> tuple[str, bool]:
            with self._lock:
                need_sys = self.needs_system_prompt
            if not need_sys or not system_prompt.strip():
                return (prompt_text, False)
            return (f"{system_prompt.strip()}\n\n{prompt_text}", True)

        target_model = model or self.model
        attempt_models = [target_model]
        if self.fallback_model and self.fallback_model != target_model:
            attempt_models.append(self.fallback_model)

        last_exc: Exception | None = None
        did_eof_restart = False

        for attempt_idx, use_model in enumerate(attempt_models):
            if abort_event is not None and abort_event.is_set():
                return AcpTurnResult(
                    text="",
                    ttft_ms=0.0,
                    total_ms=0.0,
                    model=use_model,
                    ok=False,
                    cancelled=True,
                    restarted=restarted,
                    rotated=rotated,
                )

            try:
                with self._lock:
                    has_session = bool(self._session_id)
                    cur_model = self._current_model
                if not self.is_alive or not has_session:
                    self.start()
                    restarted = True
                    with self._lock:
                        cur_model = self._current_model
                if cur_model != use_model:
                    self.set_model(use_model)

                eff_prompt, sent_sys = _with_system()
                try:
                    turn_res = self._run_single_prompt(
                        eff_prompt,
                        use_model=use_model,
                        image_bytes=image_bytes,
                        image_mime=image_mime,
                        on_chunk=on_chunk,
                        abort_event=abort_event,
                        timeout_s=timeout,
                        restarted=restarted,
                        rotated=rotated,
                        included_system_prompt=sent_sys,
                    )
                    # Escalate once from primary to fallback if primary returned empty text without cancellation.
                    if (
                        attempt_idx == 0
                        and len(attempt_models) > 1
                        and turn_res.ok
                        and not turn_res.cancelled
                        and not turn_res.text.strip()
                    ):
                        log.info(
                            "Nevada ACP %s returned empty output; escalating once to %s",
                            use_model,
                            attempt_models[1],
                        )
                        last_exc = RuntimeError(f"{use_model} returned empty output")
                        continue
                    return turn_res
                finally:
                    restore_model = self.model if (model is not None and model != self.model) else target_model
                    with self._lock:
                        need_restore = bool(
                            (attempt_idx > 0 or (model is not None and model != self.model))
                            and self._session_id
                            and self._current_model != restore_model
                        )
                    if need_restore and self.is_alive:
                        try:
                            self.set_model(restore_model)
                        except Exception:
                            pass
            except Exception as exc:
                last_exc = exc
                self.last_error = sanitize_log_text(str(exc))
                if abort_event is not None and abort_event.is_set():
                    return AcpTurnResult(
                        text="",
                        ttft_ms=0.0,
                        total_ms=0.0,
                        model=use_model,
                        ok=False,
                        cancelled=True,
                        restarted=restarted,
                        rotated=rotated,
                    )

                is_eof_or_pipe = isinstance(exc, (BrokenPipeError, EOFError, OSError)) or (
                    "eof" in str(exc).lower() or "not running" in str(exc).lower()
                )
                is_timeout = isinstance(exc, TimeoutError)

                # Restart once on EOF (e.g., live agy.exe self-update) or timeout, then retry SAME model!
                if (is_eof_or_pipe or is_timeout) and not did_eof_restart:
                    did_eof_restart = True
                    restarted = True
                    rotated = True
                    with self._lock:
                        self.restart_count += 1
                    if self.on_status:
                        self.on_status("Перезапускаю ACP после сбоя…")
                    log.warning("Nevada ACP %s; restarting once and retrying (%s)", type(exc).__name__, self.last_error)
                    try:
                        self.close()
                        with self._lock:
                            self._closing = False
                        if is_eof_or_pipe and self.eof_retry_delay_s > 0:
                            time.sleep(self.eof_retry_delay_s)
                        self.start()
                        self._apply_model_with_fallback(use_model)
                        eff_prompt, sent_sys = _with_system()
                        with self._lock:
                            retry_model = self._current_model or use_model
                        try:
                            return self._run_single_prompt(
                                eff_prompt,
                                use_model=retry_model,
                                image_bytes=image_bytes,
                                image_mime=image_mime,
                                on_chunk=on_chunk,
                                abort_event=abort_event,
                                timeout_s=timeout,
                                restarted=True,
                                rotated=True,
                                included_system_prompt=sent_sys,
                            )
                        finally:
                            restore_model = self.model if (model is not None and model != self.model) else target_model
                            with self._lock:
                                need_restore = bool(
                                    (attempt_idx > 0 or (model is not None and model != self.model))
                                    and self._session_id
                                    and self._current_model != restore_model
                                )
                            if need_restore and self.is_alive:
                                try:
                                    self.set_model(restore_model)
                                except Exception:
                                    pass
                    except Exception as retry_exc:
                        last_exc = retry_exc
                        self.last_error = sanitize_log_text(str(retry_exc))
                        if isinstance(retry_exc, TimeoutError):
                            # Don't leave a wedged process around before trying fallback model.
                            with self._lock:
                                bad_proc, bad_q = self._detach_proc_locked()
                            self._kill_proc(bad_proc, bad_q)

        return AcpTurnResult(
            text="",
            ttft_ms=0.0,
            total_ms=0.0,
            model=attempt_models[-1],
            ok=False,
            restarted=restarted,
            rotated=rotated,
            error=sanitize_log_text(str(last_exc or "ACP prompt failed")),
        )

    def _run_single_prompt(
        self,
        prompt_text: str,
        *,
        use_model: str,
        image_bytes: bytes | None = None,
        image_mime: str = "image/jpeg",
        on_chunk: Callable[[str], None] | None,
        abort_event: threading.Event | None,
        timeout_s: float,
        restarted: bool,
        rotated: bool,
        included_system_prompt: bool,
    ) -> AcpTurnResult:
        with self._lock:
            sid = self._session_id
            if not sid:
                raise RuntimeError("No active ACP session")
            supports_img = self._supports_image
            req_id = self._alloc_id()
            self._active_on_chunk = on_chunk
            self._active_cancelled = False
            self._active_session_id = sid
            self._active_chunks = []
            self._active_first_chunk_ts = None

        content: list[dict[str, Any]] = []
        if image_bytes:
            if supports_img is False:
                raise RuntimeError("ACP server does not advertise promptCapabilities.image")
            content.append(
                {
                    "type": "image",
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                    "mimeType": image_mime,
                }
            )
        content.append({"type": "text", "text": prompt_text})

        t0 = time.perf_counter()
        cancelled_sent = False
        send_cancel_rpc = False
        try:
            self._send_json(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "session/prompt",
                    "params": {
                        "sessionId": sid,
                        "prompt": content,
                    },
                }
            )
            deadline = t0 + timeout_s
            resp: dict[str, Any] | None = None
            with self._lock:
                while True:
                    if req_id in self._responses:
                        resp = self._responses.pop(req_id)
                        break
                    if self._eof:
                        tail = " | ".join(self._stderr_tail)
                        raise EOFError(f"ACP EOF during prompt ({sanitize_log_text(tail)})")
                    if self._active_cancelled and not cancelled_sent:
                        cancelled_sent = True
                        break
                    if abort_event is not None and abort_event.is_set() and not cancelled_sent:
                        cancelled_sent = True
                        send_cancel_rpc = True
                        self._active_cancelled = True
                        break
                    rem = deadline - time.perf_counter()
                    if rem <= 0:
                        self._responses.pop(req_id, None)
                        raise TimeoutError(f"ACP prompt timed out after {timeout_s:.1f}s")
                    self._cond.wait(timeout=min(0.05, rem))

            if cancelled_sent:
                if send_cancel_rpc:
                    self.cancel()
                grace = time.perf_counter() + 1.5
                with self._lock:
                    while req_id not in self._responses and not self._eof:
                        rem = grace - time.perf_counter()
                        if rem <= 0:
                            break
                        self._cond.wait(timeout=min(0.05, rem))
                    self._responses.pop(req_id, None)

            t_end = time.perf_counter()
            with self._lock:
                raw_text = "".join(self._active_chunks)
                first_ts = self._active_first_chunk_ts
                was_cancelled = self._active_cancelled or cancelled_sent

            if resp is not None and "error" in resp and not was_cancelled:
                err = resp["error"]
                msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                raise RuntimeError(f"ACP error: {sanitize_log_text(msg)}")

            with self._lock:
                if not was_cancelled:
                    self._turns_in_session += 1
                    if included_system_prompt:
                        self.needs_system_prompt = False
                    self.total_turns += 1

            total_ms = (t_end - t0) * 1000.0
            ttft_ms = (first_ts - t0) * 1000.0 if first_ts is not None else total_ms
            self.last_ttft_ms = ttft_ms
            self.last_total_ms = total_ms
            return AcpTurnResult(
                text=raw_text.strip(),
                ttft_ms=ttft_ms,
                total_ms=total_ms,
                model=use_model,
                ok=not was_cancelled,
                cancelled=was_cancelled,
                restarted=restarted,
                rotated=rotated,
            )
        finally:
            with self._lock:
                self._active_on_chunk = None
                self._active_session_id = None
                self._active_chunks = []
                self._active_first_chunk_ts = None

    def _alloc_id(self) -> int:
        with self._lock:
            rid = self._next_id
            self._next_id += 1
            return rid

    def _send_json(self, payload: dict[str, Any], *, expected_proc: Any = None) -> None:
        with self._lock:
            proc = self._proc
            if expected_proc is not None and proc is not expected_proc:
                raise BrokenPipeError("ACP process replaced")
            stdin = getattr(proc, "stdin", None) if proc is not None else None
            eof = self._eof
        if proc is None or stdin is None or eof or proc.poll() is not None:
            raise BrokenPipeError("ACP process is not running")
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with self._write_lock:
            try:
                stdin.write(line)
                stdin.flush()
            except ValueError as exc:
                raise BrokenPipeError("ACP stdin closed") from exc

    def _writer_loop(self, proc: Any, reply_q: queue.Queue[dict[str, Any] | None]) -> None:
        while True:
            item = reply_q.get()
            if item is None:
                break
            try:
                self._send_json(item, expected_proc=proc)
            except Exception:
                break

    def _rpc_call(self, method: str, params: dict[str, Any], *, timeout_s: float = 15.0) -> dict[str, Any]:
        req_id = self._alloc_id()
        self._send_json({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        deadline = time.perf_counter() + timeout_s
        with self._lock:
            try:
                while req_id not in self._responses:
                    if self._eof:
                        tail = " | ".join(self._stderr_tail)
                        raise EOFError(f"ACP EOF waiting for {method} ({sanitize_log_text(tail)})")
                    rem = deadline - time.perf_counter()
                    if rem <= 0:
                        raise TimeoutError(f"ACP {method} timed out after {timeout_s:.1f}s")
                    self._cond.wait(timeout=min(0.05, rem))
                resp = self._responses.pop(req_id)
            except BaseException:
                self._responses.pop(req_id, None)
                raise
        if "error" in resp:
            err = resp["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            raise RuntimeError(f"ACP {method} error: {sanitize_log_text(msg)}")
        result = resp.get("result")
        return result if isinstance(result, dict) else {}

    def _reader_loop(self, proc: Any) -> None:
        stdout = getattr(proc, "stdout", None)
        if stdout is None:
            return
        try:
            for raw_line in stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict):
                    self._handle_message(msg)
        except Exception:
            pass
        finally:
            with self._lock:
                if self._proc is proc:
                    self._eof = True
                    reply_q = self._reply_queue
                    self._cond.notify_all()
                else:
                    reply_q = None
            self._stop_reply_queue(reply_q)

    def _stderr_loop(self, proc: Any) -> None:
        stderr = getattr(proc, "stderr", None)
        if stderr is None:
            return
        try:
            for raw_line in stderr:
                s = sanitize_log_text(raw_line)
                if s:
                    with self._lock:
                        self._stderr_tail.append(s)
        except Exception:
            pass

    def _handle_message(self, msg: dict[str, Any]) -> None:
        if "method" in msg and "id" in msg:
            req_id = msg["id"]
            method = str(msg.get("method", ""))
            if method == "session/request_permission":
                reply = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"outcome": {"outcome": "cancelled"}},
                }
            else:
                reply = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": "Unsupported client method"},
                }
            with self._lock:
                reply_q = self._reply_queue
            if reply_q is not None:
                try:
                    reply_q.put_nowait(reply)
                except queue.Full:
                    log.warning("Nevada ACP reply queue full; dropping reply for method=%s", method)
            return

        if msg.get("method") == "session/update":
            params = msg.get("params")
            if isinstance(params, dict):
                delta = _extract_chunk_text(params)
                if delta:
                    cb: Callable[[str], None] | None = None
                    with self._lock:
                        if not self._active_cancelled:
                            if self._active_first_chunk_ts is None:
                                self._active_first_chunk_ts = time.perf_counter()
                            self._active_chunks.append(delta)
                            cb = self._active_on_chunk
                    if cb is not None:
                        try:
                            cb(delta)
                        except Exception:
                            pass
            return

        if "id" in msg and msg["id"] is not None:
            try:
                rid = int(msg["id"])
            except (TypeError, ValueError):
                return
            with self._lock:
                if rid not in self._responses and len(self._responses) >= _MAX_PENDING_RESPONSES:
                    oldest_key = next(iter(self._responses))
                    self._responses.pop(oldest_key, None)
                self._responses[rid] = msg
                self._cond.notify_all()


@dataclass(frozen=True)
class DelegationResult:
    """Result returned by `AntigravityDelegator.run(...)`."""

    ok: bool
    response: str
    conversation_id: str | None = None
    duration_ms: float = 0.0
    error: str | None = None


class AntigravityDelegator:
    """One-shot escalation helper to full Antigravity (`agy -p ... --output-format stream-json`).

    Always drains `stderr`, enforces timeout, supports cancellation, and kills
    the subprocess tree cleanly on Windows.
    """

    def __init__(
        self,
        *,
        agy_path: str | None = None,
        model: str = "gemini-helium-low",
        fallback_model: str = "gemini-helium-xhigh",
        conversation_id: str | None = None,
        timeout_s: float = 120.0,
        cwd: str | None = None,
        extra_env: dict[str, str] | None = None,
        popen_factory: Callable[..., Any] | None = None,
        command_prefix: list[str] | None = None,
    ) -> None:
        self.agy_path = agy_path or default_agy_exe()
        self.model = model
        self.fallback_model = fallback_model
        self.conversation_id = conversation_id
        self.timeout_s = float(timeout_s)
        self.cwd = cwd or str(Path.home())
        self.extra_env = dict(extra_env) if extra_env else None
        self._popen_factory = popen_factory or subprocess.Popen
        self._command_prefix = list(command_prefix) if command_prefix else None

        self._lock = threading.Lock()
        self._active_proc: Any = None
        self._cancelled = False

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            kill_process_tree(getattr(proc, "pid", 0))

    def run(
        self,
        task_text: str,
        *,
        conversation_id: str | None = None,
        model: str | None = None,
        mode: str = "auto",
        timeout_s: float | None = None,
        on_progress: Callable[[str], None] | None = None,
        abort_event: threading.Event | None = None,
    ) -> DelegationResult:
        timeout = self.timeout_s if timeout_s is None else float(timeout_s)
        cid = conversation_id or self.conversation_id
        use_model = model or self.model
        with self._lock:
            self._cancelled = False

        res = self._run_once(
            task_text,
            cid=cid,
            use_model=use_model,
            mode=mode,
            timeout=timeout,
            on_progress=on_progress,
            abort_event=abort_event,
        )
        with self._lock:
            was_cancelled = self._cancelled
        if was_cancelled and res.error != "cancelled":
            res = replace(res, ok=False, error="cancelled")
        # Escalate once to fallback_model only on genuine failure (never after cancel or exit 0 empty).
        if (
            model is None
            and self.fallback_model
            and self.fallback_model != use_model
            and not was_cancelled
            and not (abort_event is not None and abort_event.is_set())
            and (res.error != "cancelled")
            and (not res.ok)
        ):
            log.info(
                "AntigravityDelegator %s failed/empty (%s); escalating once to %s",
                use_model,
                res.error or "empty",
                self.fallback_model,
            )
            res = self._run_once(
                task_text,
                cid=res.conversation_id or cid,
                use_model=self.fallback_model,
                mode=mode,
                timeout=timeout,
                on_progress=on_progress,
                abort_event=abort_event,
            )
        return res

    def _run_once(
        self,
        task_text: str,
        *,
        cid: str | None,
        use_model: str,
        mode: str,
        timeout: float,
        on_progress: Callable[[str], None] | None,
        abort_event: threading.Event | None,
    ) -> DelegationResult:
        t0 = time.perf_counter()

        if self._command_prefix:
            cmd = [*self._command_prefix, task_text]
        else:
            cmd = [
                self.agy_path,
                "-p",
                task_text,
                "--output-format",
                "stream-json",
                "--model",
                use_model,
            ]
            if cid:
                cmd.extend(["--conversation", cid])
            if mode == "plan":
                cmd.extend(["--permission-mode", "plan"])
            elif mode == "accept-edits":
                cmd.extend(["--permission-mode", "accept-edits"])

        env = os.environ.copy()
        if self.extra_env:
            env.update(self.extra_env)

        stderr_lock = threading.Lock()
        stdout_lock = threading.Lock()
        stderr_tail: deque[str] = deque(maxlen=24)
        response_parts: list[str] = []
        final_response: str | None = None
        new_cid = cid

        try:
            proc = self._popen_factory(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=self.cwd,
                env=env,
                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except Exception as exc:
            return DelegationResult(
                ok=False,
                response="",
                conversation_id=cid,
                duration_ms=(time.perf_counter() - t0) * 1000.0,
                error=sanitize_log_text(str(exc)),
            )

        with self._lock:
            self._active_proc = proc
            already_cancelled = self._cancelled
        if already_cancelled:
            kill_process_tree(getattr(proc, "pid", 0))

        def _drain_stderr() -> None:
            if proc.stderr is None:
                return
            try:
                for line in proc.stderr:
                    s = sanitize_log_text(line)
                    if s:
                        with stderr_lock:
                            stderr_tail.append(s)
            except Exception:
                pass

        stderr_thread = threading.Thread(target=_drain_stderr, name="nevada-delegator-stderr", daemon=True)
        stderr_thread.start()

        deadline = t0 + timeout
        timed_out = False
        cancelled = already_cancelled
        result_event = threading.Event()

        def _read_stdout() -> None:
            nonlocal final_response, new_cid
            if proc.stdout is None:
                result_event.set()
                return
            try:
                for raw_line in proc.stdout:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        evt = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(evt, dict):
                        continue
                    evt_cid = evt.get("conversation_id") or evt.get("conversationId")
                    if evt_cid:
                        with stdout_lock:
                            new_cid = str(evt_cid)
                    etype = evt.get("event") or evt.get("type")
                    if etype == "result":
                        res = evt.get("result") or {}
                        if isinstance(res, dict):
                            txt = str(res.get("response") or res.get("text") or "").strip()
                            rcid = res.get("conversation_id") or res.get("conversationId")
                            with stdout_lock:
                                if txt:
                                    final_response = txt
                                if rcid:
                                    new_cid = str(rcid)
                    elif etype in ("assistant", "delta", "message"):
                        msg = evt.get("message") or evt.get("delta") or {}
                        if isinstance(msg, dict):
                            chunk = str(msg.get("content") or msg.get("text") or "")
                            if chunk:
                                with stdout_lock:
                                    response_parts.append(chunk)
                                if on_progress:
                                    try:
                                        on_progress(chunk)
                                    except Exception:
                                        pass
            except Exception:
                pass
            finally:
                result_event.set()

        stdout_thread = threading.Thread(target=_read_stdout, name="nevada-delegator-stdout", daemon=True)
        stdout_thread.start()

        try:
            while not result_event.is_set() and not cancelled:
                if abort_event is not None and abort_event.is_set():
                    cancelled = True
                    kill_process_tree(getattr(proc, "pid", 0))
                    break
                if time.perf_counter() >= deadline:
                    timed_out = True
                    kill_process_tree(getattr(proc, "pid", 0))
                    break
                result_event.wait(timeout=0.1)

            stdout_thread.join(timeout=2.0)
            stderr_thread.join(timeout=1.5)
            try:
                exit_code = proc.wait(timeout=2.0)
            except Exception:
                kill_process_tree(getattr(proc, "pid", 0))
                exit_code = -1

            with stdout_lock:
                cur_cid = new_cid
                text = (final_response if final_response is not None else "".join(response_parts)).strip()
            if cur_cid:
                self.conversation_id = cur_cid

            dur = (time.perf_counter() - t0) * 1000.0
            if cancelled:
                return DelegationResult(ok=False, response=text, conversation_id=cur_cid, duration_ms=dur, error="cancelled")
            if timed_out:
                return DelegationResult(
                    ok=False,
                    response=text,
                    conversation_id=cur_cid,
                    duration_ms=dur,
                    error=f"Antigravity timed out after {timeout:.0f}s",
                )
            if exit_code not in (0, None):
                with stderr_lock:
                    tail = " | ".join(stderr_tail)
                return DelegationResult(
                    ok=False,
                    response=text,
                    conversation_id=cur_cid,
                    duration_ms=dur,
                    error=f"Antigravity exited with code {exit_code}: {sanitize_log_text(tail)}",
                )
            return DelegationResult(ok=True, response=text, conversation_id=cur_cid, duration_ms=dur)
        finally:
            with self._lock:
                self._active_proc = None
            for stream_name in ("stdout", "stderr"):
                stream = getattr(proc, stream_name, None)
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
