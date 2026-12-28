"""Persistent `agy acp --stdio` JSON-RPC 2.0 client with single-turn inline JPEG streaming.

Zero per-call CLI spawning, `mcpServers: []`, instant `session/set_model` switching,
live `agent_message_chunk` delta streaming, real `session/cancel` abort, silent
session rotation (30 turns / 12 images), auto-restart on crash/EOF, and strict secret hygiene.
"""

from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Any, Callable, Literal, Protocol

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]+|AIza[0-9A-Za-z\-_]{20,}|(?:token|key|secret|csrf)[=:]\s*[\"']?[A-Za-z0-9._\-]{8,})",
    re.IGNORECASE,
)


def sanitize_log_text(text: str, max_len: int = 240) -> str:
    """Redact potential tokens/keys from error or stderr strings before surfacing."""
    redacted = _SECRET_RE.sub("<REDACTED>", str(text or ""))
    redacted = redacted.replace("\r", " ").replace("\n", " ").strip()
    return redacted[:max_len]


@dataclass(frozen=True)
class BackendTurnResult:
    """Outcome and latency metrics for one streamed LLM turn."""

    raw_text: str
    ttft_ms: float
    total_ms: float
    model: str
    backend: Literal["acp", "stream_json", "gemini_direct"]
    cancelled: bool = False
    rotated: bool = False
    error: str | None = None


class VisionBackend(Protocol):
    """Unified streaming backend interface shared by ACP and direct Gemini clients."""

    name: Literal["acp", "stream_json", "gemini_direct"]
    needs_system_prompt: bool

    def start(self) -> None: ...

    def set_model(self, model_id: str) -> None: ...

    def prompt_stream(
        self,
        prompt_text: str,
        *,
        jpeg_bytes: bytes | None = None,
        mime_type: str = "image/jpeg",
        model: str | None = None,
        on_chunk: Callable[[str], None] | None = None,
        abort_event: threading.Event | None = None,
        timeout_s: float = 20.0,
    ) -> BackendTurnResult: ...

    def cancel(self) -> None: ...

    def close(self) -> None: ...


def _extract_chunk_text(params: dict[str, Any]) -> str | None:
    """Extract text delta from an ACP `session/update` notification payload."""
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


class AgyAcpClient:
    """Persistent warm JSON-RPC client speaking `agy acp --stdio`."""

    name: Literal["acp"] = "acp"

    def __init__(
        self,
        *,
        agy_path: str = "agy",
        model: str = "gemini-helium-low",
        fallback_model: str = "gemini-helium-xhigh",
        cwd: str | None = None,
        rotate_every_turns: int = 30,
        max_images_per_session: int = 12,
        default_timeout_s: float = 20.0,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.supports_system_prompt_provider = True
        self.agy_path = agy_path
        self.model = model
        self.fallback_model = fallback_model
        self.cwd = cwd
        self.rotate_every_turns = max(1, int(rotate_every_turns))
        self.max_images_per_session = max(1, int(max_images_per_session))
        self.default_timeout_s = float(default_timeout_s)
        self.on_status = on_status

        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._cond = threading.Condition(self._lock)

        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self._stderr_tail: deque[str] = deque(maxlen=12)

        self._next_id = 1
        self._responses: dict[int, dict[str, Any]] = {}
        self._eof = False
        self._closing = False

        self._session_id: str | None = None
        self._current_model: str | None = None
        self._available_models: list[str] = []
        self._supports_image = True

        self._turns_in_session = 0
        self._images_in_session = 0
        self.needs_system_prompt = True

        # Active streaming callback slot
        self._active_on_chunk: Callable[[str], None] | None = None
        self._active_cancelled = False
        self._active_session_id: str | None = None
        self._active_chunks: list[str] = []
        self._active_first_chunk_ts: float | None = None

        # Telemetry
        self.last_ttft_ms: float = 0.0
        self.last_total_ms: float = 0.0
        self.total_turns: int = 0
        self.last_error: str | None = None

    @property
    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None and not self._eof

    @property
    def supports_image(self) -> bool:
        return self._supports_image

    @property
    def available_models(self) -> list[str]:
        with self._lock:
            return list(self._available_models)

    @property
    def session_id(self) -> str | None:
        with self._lock:
            return self._session_id

    @property
    def current_model(self) -> str | None:
        with self._lock:
            return self._current_model

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Launch `agy acp --stdio`, initialize once, create empty-MCP session, select model."""
        with self._lock:
            if self.is_alive and self._session_id:
                return
            self._closing = False
            self._spawn_locked()
        self._handshake()

    def _ensure_cwd(self) -> str:
        if self.cwd:
            p = Path(self.cwd)
            p.mkdir(parents=True, exist_ok=True)
            return str(p)
        return os.getcwd()

    def _spawn_locked(self) -> None:
        self._terminate_locked()
        work_cwd = self._ensure_cwd()
        self._responses.clear()
        self._eof = False
        self._session_id = None
        self._current_model = None
        self._turns_in_session = 0
        self._images_in_session = 0
        self.needs_system_prompt = True
        self._stderr_tail.clear()

        import shutil

        resolved_agy = self.agy_path if os.path.isfile(self.agy_path) else shutil.which(self.agy_path)
        if not resolved_agy:
            raise FileNotFoundError(
                f"Не найден '{self.agy_path}' (Antigravity CLI). "
                "Установите его в PowerShell: "
                "irm https://antigravity.google/cli/install.ps1 | iex "
                "и затем выполните: agy login"
            )
        cmd = [resolved_agy, "acp", "--stdio"]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=work_cwd,
            creationflags=_CREATE_NO_WINDOW,
        )
        self._reader_thread = threading.Thread(
            target=self._reader_loop, args=(self._proc,), name="agy-acp-stdout", daemon=True
        )
        self._stderr_thread = threading.Thread(
            target=self._stderr_loop, args=(self._proc,), name="agy-acp-stderr", daemon=True
        )
        self._reader_thread.start()
        self._stderr_thread.start()

    def _handshake(self) -> None:
        init_res = self._rpc_call(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {},
            },
            timeout_s=15.0,
        )
        caps = init_res.get("agentCapabilities", {}) if isinstance(init_res, dict) else {}
        pcaps = caps.get("promptCapabilities", {}) if isinstance(caps, dict) else {}
        if isinstance(pcaps, dict) and "image" in pcaps:
            self._supports_image = bool(pcaps.get("image"))
        self._create_session(select_model=self.model)

    def _create_session(self, *, select_model: str | None = None) -> str:
        work_cwd = self._ensure_cwd()
        res = self._rpc_call(
            "session/new",
            {
                "cwd": work_cwd,
                "mcpServers": [],
            },
            timeout_s=15.0,
        )
        sid = res.get("sessionId")
        if not sid:
            raise RuntimeError("ACP session/new returned no sessionId")
        models_block = res.get("models", {})
        if isinstance(models_block, dict):
            avail = models_block.get("availableModels", [])
            if isinstance(avail, list):
                ids = [m.get("modelId") for m in avail if isinstance(m, dict) and isinstance(m.get("modelId"), str)]
                with self._lock:
                    self._available_models = ids
        with self._lock:
            self._session_id = str(sid)
            self._current_model = None
            self._turns_in_session = 0
            self._images_in_session = 0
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
        """Switch active session model (~1 ms) via `session/set_model`."""
        with self._lock:
            sid = self._session_id
            if not sid:
                raise RuntimeError("ACP session is not initialized")
            if self._current_model == model_id:
                return
        self._rpc_call(
            "session/set_model",
            {"sessionId": sid, "modelId": model_id},
            timeout_s=8.0,
        )
        with self._lock:
            self._current_model = model_id

    def rotate_session(self, *, select_model: str | None = None) -> None:
        """Silently replace the ACP session (~21-25 ms) to prevent image-history latency creep."""
        with self._lock:
            old_sid = self._session_id
        if old_sid and self.is_alive:
            try:
                self._rpc_call("session/close", {"sessionId": old_sid}, timeout_s=4.0)
            except Exception:
                pass
        self._create_session(select_model=select_model or self.model)

    def cancel(self) -> None:
        """Immediately send ACP `session/cancel` notification to abort active generation."""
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
        """Cleanly close the active session and terminate the ACP subprocess."""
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
                        "id": self._alloc_id(),
                        "method": "session/close",
                        "params": {"sessionId": sid},
                    }
                )
            except Exception:
                pass
        with self._lock:
            self._terminate_locked()

    def _terminate_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._eof = True
        self._cond.notify_all()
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
                proc.wait(timeout=2.5)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.5)
                except Exception:
                    pass
        try:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
        except Exception:
            pass

    # ── Prompt streaming ──────────────────────────────────────────────────────

    def prompt_stream(
        self,
        prompt_text: str,
        *,
        jpeg_bytes: bytes | None = None,
        mime_type: str = "image/jpeg",
        model: str | None = None,
        on_chunk: Callable[[str], None] | None = None,
        abort_event: threading.Event | None = None,
        timeout_s: float | None = None,
        allow_rotate: bool = True,
        system_prompt: str | None = None,
        system_prompt_provider: Callable[[], str] | None = None,
    ) -> BackendTurnResult:
        """Send prompt + optional inline base64 JPEG in ONE turn and stream chunks live.

        Rotation happens ONLY when `allow_rotate=True` (task boundary, never mid-task).
        Whenever `self.needs_system_prompt` is True (fresh start, rotation, or crash restart),
        the system prompt is ALWAYS prepended INSIDE this method before sending.
        """
        timeout = self.default_timeout_s if timeout_s is None else float(timeout_s)
        rotated = False

        if abort_event is not None and abort_event.is_set():
            return BackendTurnResult(
                raw_text="",
                ttft_ms=0.0,
                total_ms=0.0,
                model=model or self._current_model or self.model,
                backend="acp",
                cancelled=True,
            )

        # Ensure live process & session; rotate ONLY at task boundaries (`allow_rotate=True`).
        restarted = False
        if not self.is_alive or not self._session_id:
            if self.on_status:
                self.on_status("Переподключаюсь…")
            self.start()
            restarted = True
        elif allow_rotate and (
            self._turns_in_session >= self.rotate_every_turns
            or (jpeg_bytes is not None and self._images_in_session >= self.max_images_per_session)
        ):
            self.rotate_session(select_model=model or self.model)
            rotated = True

        def _effective_prompt() -> tuple[str, bool]:
            """Prepend system prompt right before send if session needs it."""
            if not self.needs_system_prompt:
                return (prompt_text, False)
            sys_txt = (system_prompt or "").strip()
            if not sys_txt and system_prompt_provider is not None:
                try:
                    sys_txt = (system_prompt_provider() or "").strip()
                except Exception:
                    sys_txt = ""
            if not sys_txt:
                return (prompt_text, False)
            if prompt_text.startswith(sys_txt[:40]):
                return (prompt_text, True)
            return (f"{sys_txt}\n{prompt_text}", True)

        target_model = model or self.model
        attempt_models = [target_model]
        if self.fallback_model and self.fallback_model != target_model:
            attempt_models.append(self.fallback_model)

        last_exc: Exception | None = None
        for attempt_idx, use_model in enumerate(attempt_models):
            if abort_event is not None and abort_event.is_set():
                return BackendTurnResult(
                    raw_text="",
                    ttft_ms=0.0,
                    total_ms=0.0,
                    model=use_model,
                    backend="acp",
                    cancelled=True,
                    rotated=rotated,
                )
            try:
                if not self.is_alive or not self._session_id:
                    if not restarted:
                        if self.on_status:
                            self.on_status("Переподключаюсь…")
                        self.start()
                        restarted = True
                if self._current_model != use_model:
                    self.set_model(use_model)

                eff_prompt, sent_sys = _effective_prompt()
                if attempt_idx > 0:
                    print(f"[ACP] retrying single call with fallback model={use_model!r} (will restore {self.model!r})", flush=True)
                try:
                    return self._run_single_prompt(
                        eff_prompt,
                        jpeg_bytes=jpeg_bytes,
                        mime_type=mime_type,
                        use_model=use_model,
                        on_chunk=on_chunk,
                        abort_event=abort_event,
                        timeout_s=timeout,
                        rotated=rotated,
                        included_system_prompt=sent_sys,
                    )
                finally:
                    # NEVER leave fallback_model stuck for future fresh turns (#87)!
                    if attempt_idx > 0 and self.is_alive and self._session_id and self.model and self._current_model != self.model:
                        try:
                            self.set_model(self.model)
                            print(f"[ACP] restored primary model={self.model!r} after fallback call", flush=True)
                        except Exception:
                            pass
            except Exception as exc:
                last_exc = exc
                self.last_error = sanitize_log_text(str(exc))
                if abort_event is not None and abort_event.is_set():
                    return BackendTurnResult(
                        raw_text="",
                        ttft_ms=0.0,
                        total_ms=0.0,
                        model=use_model,
                        backend="acp",
                        cancelled=True,
                        rotated=rotated,
                    )
                # Recover fast on TimeoutError by rotating the warm session (~53 ms) when process is alive;
                # fall back to full process restart (~2.8 s) on EOF/crash or failed rotation.
                should_restart = (not self.is_alive) or isinstance(exc, TimeoutError) or ("EOF" in str(exc))
                if not restarted and should_restart:
                    try:
                        recovered_fast = False
                        if isinstance(exc, TimeoutError) and self.is_alive and self._session_id:
                            try:
                                if self.on_status:
                                    self.on_status("Обновляю сессию ACP…")
                                self.rotate_session(select_model=use_model)
                                recovered_fast = True
                            except Exception:
                                recovered_fast = False
                        if not recovered_fast:
                            if self.on_status:
                                self.on_status("Перезапускаю ACP…")
                            self.close()
                            with self._lock:
                                self._closing = False
                            self.start()
                        restarted = True
                        rotated = True
                        if attempt_idx == 0 and use_model == self.model:
                            self.set_model(use_model)
                            eff_prompt, sent_sys = _effective_prompt()
                            return self._run_single_prompt(
                                eff_prompt,
                                jpeg_bytes=jpeg_bytes,
                                mime_type=mime_type,
                                use_model=use_model,
                                on_chunk=on_chunk,
                                abort_event=abort_event,
                                timeout_s=timeout,
                                rotated=rotated,
                                included_system_prompt=sent_sys,
                            )
                        if attempt_idx == len(attempt_models) - 1:
                            self.set_model(use_model)
                            eff_prompt, sent_sys = _effective_prompt()
                            return self._run_single_prompt(
                                eff_prompt,
                                jpeg_bytes=jpeg_bytes,
                                mime_type=mime_type,
                                use_model=use_model,
                                on_chunk=on_chunk,
                                abort_event=abort_event,
                                timeout_s=timeout,
                                rotated=rotated,
                                included_system_prompt=sent_sys,
                            )
                    except Exception as restart_exc:
                        last_exc = restart_exc
                        self.last_error = sanitize_log_text(str(restart_exc))

        err_msg = sanitize_log_text(str(last_exc or "ACP prompt failed"))
        return BackendTurnResult(
            raw_text="",
            ttft_ms=0.0,
            total_ms=0.0,
            model=attempt_models[-1],
            backend="acp",
            cancelled=False,
            rotated=rotated,
            error=err_msg,
        )

    def _run_single_prompt(
        self,
        prompt_text: str,
        *,
        jpeg_bytes: bytes | None,
        mime_type: str,
        use_model: str,
        on_chunk: Callable[[str], None] | None,
        abort_event: threading.Event | None,
        timeout_s: float,
        rotated: bool,
        included_system_prompt: bool = False,
    ) -> BackendTurnResult:
        content: list[dict[str, Any]] = []
        if jpeg_bytes is not None:
            if not self._supports_image:
                raise RuntimeError("ACP server does not advertise promptCapabilities.image")
            b64 = base64.b64encode(jpeg_bytes).decode("ascii")
            content.append({"type": "image", "data": b64, "mimeType": mime_type})
        content.append({"type": "text", "text": prompt_text})

        with self._lock:
            sid = self._session_id
            if not sid:
                raise RuntimeError("No active ACP session")
            req_id = self._alloc_id()
            self._active_on_chunk = on_chunk
            self._active_cancelled = False
            self._active_session_id = sid
            self._active_chunks = []
            self._active_first_chunk_ts = None

        t0 = time.perf_counter()
        cancelled_sent = False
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
                        raise RuntimeError(f"ACP EOF during prompt ({sanitize_log_text(tail)})")
                    if self._active_cancelled and not cancelled_sent:
                        cancelled_sent = True
                        break
                    if abort_event is not None and abort_event.is_set() and not cancelled_sent:
                        cancelled_sent = True
                        self._active_cancelled = True
                        # Send cancel outside lock below, then wait briefly for response
                        break
                    rem = deadline - time.perf_counter()
                    if rem <= 0:
                        cancelled_sent = True
                        self._active_cancelled = True
                        timed_out = True
                        break
                    self._cond.wait(timeout=min(0.05, rem))

            if cancelled_sent:
                self.cancel()
                # Drain prompt response briefly so session stays clean
                grace_deadline = time.perf_counter() + 1.5
                with self._lock:
                    while req_id not in self._responses and not self._eof:
                        rem = grace_deadline - time.perf_counter()
                        if rem <= 0:
                            break
                        self._cond.wait(timeout=min(0.05, rem))
                    self._responses.pop(req_id, None)
                if locals().get("timed_out", False):
                    raise TimeoutError(f"ACP prompt timed out after {timeout_s:.1f}s")

            t_end = time.perf_counter()
            with self._lock:
                raw_text = "".join(self._active_chunks)
                first_ts = self._active_first_chunk_ts
                was_cancelled = self._active_cancelled or cancelled_sent
                if not was_cancelled:
                    self._turns_in_session += 1
                    if jpeg_bytes is not None:
                        self._images_in_session += 1
                    if included_system_prompt:
                        self.needs_system_prompt = False
                    self.total_turns += 1

            if resp is not None and "error" in resp and not was_cancelled:
                err = resp["error"]
                msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                raise RuntimeError(f"ACP error: {sanitize_log_text(msg)}")

            total_ms = (t_end - t0) * 1000.0
            ttft_ms = (first_ts - t0) * 1000.0 if first_ts is not None else total_ms
            self.last_ttft_ms = ttft_ms
            self.last_total_ms = total_ms
            return BackendTurnResult(
                raw_text=raw_text,
                ttft_ms=ttft_ms,
                total_ms=total_ms,
                model=use_model,
                backend="acp",
                cancelled=was_cancelled,
                rotated=rotated,
            )
        finally:
            with self._lock:
                self._active_on_chunk = None
                self._active_session_id = None
                self._active_chunks = []
                self._active_first_chunk_ts = None

    # ── JSON-RPC plumbing ─────────────────────────────────────────────────────

    def _alloc_id(self) -> int:
        with self._lock:
            rid = self._next_id
            self._next_id += 1
            return rid

    def _send_json(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise RuntimeError("ACP process is not running")
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with self._write_lock:
            proc.stdin.write(line)
            proc.stdin.flush()

    def _rpc_call(self, method: str, params: dict[str, Any], *, timeout_s: float = 15.0) -> dict[str, Any]:
        req_id = self._alloc_id()
        self._send_json({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        deadline = time.perf_counter() + timeout_s
        with self._lock:
            while req_id not in self._responses:
                if self._eof:
                    tail = " | ".join(self._stderr_tail)
                    raise RuntimeError(f"ACP EOF waiting for {method} ({sanitize_log_text(tail)})")
                rem = deadline - time.perf_counter()
                if rem <= 0:
                    raise TimeoutError(f"ACP {method} timed out after {timeout_s:.1f}s")
                self._cond.wait(timeout=min(0.05, rem))
            resp = self._responses.pop(req_id)
        if "error" in resp:
            err = resp["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            raise RuntimeError(f"ACP {method} error: {sanitize_log_text(msg)}")
        result = resp.get("result")
        return result if isinstance(result, dict) else {}

    def _reader_loop(self, proc: subprocess.Popen[str]) -> None:
        stdout = proc.stdout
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
                if not isinstance(msg, dict):
                    continue
                self._handle_message(msg)
        except (OSError, ValueError):
            pass
        finally:
            with self._lock:
                if self._proc is proc:
                    self._eof = True
                    self._cond.notify_all()

    def _stderr_loop(self, proc: subprocess.Popen[str]) -> None:
        stderr = proc.stderr
        if stderr is None:
            return
        try:
            for raw_line in stderr:
                s = sanitize_log_text(raw_line)
                if s:
                    self._stderr_tail.append(s)
        except Exception:
            pass

    def _handle_message(self, msg: dict[str, Any]) -> None:
        # 1. Server-initiated request (e.g. session/request_permission) -> deny safely!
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
            try:
                self._send_json(reply)
            except Exception:
                pass
            return

        # 2. JSON-RPC notification (`session/update`)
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

        # 3. RPC response
        if "id" in msg and msg["id"] is not None:
            try:
                rid = int(msg["id"])
            except (TypeError, ValueError):
                return
            with self._lock:
                self._responses[rid] = msg
                if len(self._responses) > 64:
                    keep_keys = sorted(self._responses.keys())[-16:]
                    self._responses = {k: self._responses[k] for k in keep_keys}
                self._cond.notify_all()
