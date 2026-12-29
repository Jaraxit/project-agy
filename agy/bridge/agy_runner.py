"""Safe async runner for Antigravity CLI (``agy.exe --output-format stream-json``).

Fixes from AgyPhone v1 audit:
- Always drains stderr concurrently (prevents pipe deadlock).
- Honors ``agyMode`` properly (``auto``, ``accept-edits``, ``plan``).
- Never leaks internal tool labels like ``system_message`` into spoken status.
- Uses ``taskkill /T /F /PID`` on Windows so aborted tasks terminate cleanly.
- Uses fast voice model default (``gemini-helium-low``) for phone calls.
"""

from __future__ import annotations

import asyncio
import codecs
from collections import deque
import json
import logging
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

LOG = logging.getLogger(__name__)
_AGY_PATH_CACHE: dict[str, tuple[float, str]] = {}
_AGY_MODELS_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}
_CACHE_TTL_S = 30.0
_MAX_STDERR_BYTES = 64 * 1024
_MAX_WINDOWS_PROMPT_CHARS = 28_000

STEP_LABELS_RU: dict[str, str] = {
    "planner_response": "Думаю...",
    "agent_response": "Отвечаю...",
    "run_command": "Выполняю команду на ПК...",
    "view_file": "Читаю файлы...",
    "read_file": "Читаю файлы...",
    "write_to_file": "Записываю файл...",
    "write_file": "Записываю файл...",
    "replace_file_content": "Редактирую код...",
    "multi_replace_file_content": "Редактирую код...",
    "edit_file": "Редактирую код...",
    "search_web": "Ищу в интернете...",
    "grep_search": "Ищу по проекту...",
    "find_by_name": "Ищу файлы...",
    "list_dir": "Просматриваю папку...",
    "call_mcp_tool": "Вызываю инструмент...",
}

# Internal step keys that must NEVER be spoken or surfaced verbatim as step text
_INTERNAL_STEP_KEYS = {
    "user_input",
    "system_message",
    "hidden",
    "meta",
    "checkpoint",
    "thought",
    "internal",
}


def human_step_label(key: str) -> Optional[str]:
    if not key:
        return None
    low = key.strip().lower()
    if low in _INTERNAL_STEP_KEYS or low.startswith("system_"):
        return None
    if low in STEP_LABELS_RU:
        return STEP_LABELS_RU[low]
    if low.startswith("phone_"):
        return "Работаю с телефоном..."
    if low.startswith("pc_"):
        return "Управляю компьютером..."
    if low.startswith("agydive"):
        return "Запускаю AgyDive..."
    if low.startswith("nevada"):
        return "Передаю в Nevada..."
    return "Выполняю шаг..."


def clean_text_for_speech(text: str, max_chars: int = 700) -> str:
    if not text:
        return ""
    cleaned = str(text)
    cleaned = re.sub(r"```[\s\S]*?```", " Код я отправил в чат. ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", "ссылка в чате", cleaned)
    cleaned = re.sub(r"[*_~#>|&<]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cut = cleaned[: max_chars - 20]
        cut = re.sub(r"\s+\S*$", "", cut).strip()
        cleaned = f"{cut}. Подробности я написал в чате."
    return cleaned


def kill_process_tree(pid: int) -> None:
    if not pid or pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=6,
                check=False,
            )
            return
        except Exception:
            pass
    try:
        os.kill(pid, 15)
    except Exception:
        pass


def _kill_process_tree_async(pid: int) -> None:
    import threading
    threading.Thread(target=kill_process_tree, args=(pid,), daemon=True, name="agy-kill-tree").start()


def detect_agy_path(configured: str = "") -> str:
    key = str(configured or "")
    now = time.monotonic()
    cached = _AGY_PATH_CACHE.get(key)
    if cached and now - cached[0] < _CACHE_TTL_S:
        return cached[1]
    if key and Path(key).exists():
        resolved = key
    else:
        candidate = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
        if candidate.exists():
            resolved = str(candidate)
        else:
            import shutil

            found = shutil.which("agy")
            resolved = found if found else (key or "agy")
    _AGY_PATH_CACHE[key] = (now, resolved)
    return resolved


def list_agy_models(configured: str = "") -> list[dict[str, str]]:
    """Use the installed CLI's exact IDs for both ACP and --model (TTL-cached)."""
    key = str(configured or "")
    now = time.monotonic()
    cached = _AGY_MODELS_CACHE.get(key)
    if cached and now - cached[0] < _CACHE_TTL_S:
        return [dict(m) for m in cached[1]]
    result = subprocess.run([detect_agy_path(key), "models"], capture_output=True,
                            timeout=15, encoding="utf-8", errors="replace", check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    models = []
    for line in result.stdout.splitlines():
        ident, sep, label = line.strip().partition("\t")
        if not sep or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", ident):
            continue
        match = re.search(r"-(none|low|medium|high|xhigh|max)$", ident)
        models.append({"id": ident, "name": re.sub(r"\s*\((none|low|medium|high|xhigh|max)\)$",
                                                  "", label, flags=re.I) if match else label,
                       "effort": match[1] if match else ""})
    _AGY_MODELS_CACHE[key] = (now, models)
    return [dict(m) for m in models]


def build_agy_prompt(
    prompt: str,
    is_voice_call: bool,
    system_prompt_prefix: Optional[str] = None,
) -> str:
    if system_prompt_prefix is not None:
        prefix = system_prompt_prefix.strip()
        label = "Реплика пользователя:" if is_voice_call else "Сообщение пользователя:"
        return f"{prefix}\n\n{label} {prompt}" if prefix else prompt
    if is_voice_call:
        return (
            "[ГОЛОСОВОЙ ЗВОНОК С ТЕЛЕФОНА ПОЛЬЗОВАТЕЛЯ (Project AGY)] "
            "Отвечай естественно, живо и кратко, как по телефону (1–3 коротких предложения, без маркдауна и блоков кода).\n"
            "ПРАВИЛА:\n"
            "1. НИКОГДА не выдумывай, что действие выполнено, если инструмент его не подтвердил.\n"
            "2. Для управления ПК и UI сначала используй точные быстрые MCP-инструменты: "
            "ui_tree + ui_action (UI Automation, 0 токенов на картинки), pc_ocr (текст экрана/ошибок), "
            "screen_wait_change (ожидание загрузки без опроса скриншотами), system_diag, active_context, "
            "service_ctl, shared_memory, pc_checkpoint, pc_toast, push_notify, check-processes, win_events, net_diag, "
            "log_watch, clipboard_history, power_ctl, audio_device_ctl, startup_audit, winget_check, gpu_sensors, "
            "window_snap, archive_helper, qr_tool, diff_preview, usb_devices, adb_quick, pc_play_youtube, pc_media_control, "
            "pc_window_control, pc_app, pc_clipboard, pc_shell, pc_run_admin (через штатный UAC — не проси открывать админ PowerShell вручную!), "
            "а для проверки живого GUI/настроек без CLI — tester(action='run', goal=...) или agydive_task / nevada_command.\n"
            "3. Для звонков пользователю доступны: phone_status, phone_message, phone_ask, phone_call "
            "(continue_conversation=true для разговора без таймаута MCP!), phone_schedule_call, "
            "phone_background_task (ВСЕГДА вызывай, если обещаешь перезвонить, когда закончишь!).\n"
            "4. Регулярно вызывай check-limit() (в начале задачи, каждые 10–15 шагов, и после каждого действия при 5–15% 5h; ниже 5% — прекращай проверки и завершай).\n"
            "5. Если телефон оффлайн — передавай queue_if_offline=true и продублируй важное в phone_message.\n"
            f"Реплика пользователя: {prompt}"
        )
    return (
        "[СООБЩЕНИЕ С ТЕЛЕФОНА / ПАНЕЛИ (Project AGY)] "
        "Отвечай понятно, честно и лаконично. Всегда указывай, кто выполнил задачу (Antigravity / Nevada / AgyDive / AgyDive (tester)).\n"
        "АКТИВНО ИСПОЛЬЗУЙ MCP-ИНСТРУМЕНТЫ (52 шт., не ленись и не отправляй пользователя делать руками!):\n"
        "- Проверка живого GUI/веб-UI/настроек без CLI → tester(action='run', goal=..., keep_open=true) + read_file(screenshot_path) + tester(action='stop');\n"
        "- UI Automation (быстрее скриншотов!) → ui_tree + ui_action; чтение ошибок с экрана → pc_ocr; ожидание изменений → screen_wait_change;\n"
        "- Админ-команды (через штатный UAC) → pc_run_admin; фоновые процессы → service_ctl; диагностика → system_diag / check-processes / win_events / net_diag / gpu_sensors;\n"
        "- Логи, файлы и окружение → log_watch / diff_preview / archive_helper / qr_tool / startup_audit / winget_check / audio_device_ctl / power_ctl / window_snap / usb_devices / adb_quick;\n"
        "- Память, буфер и откат → shared_memory (проверяй до лишних вопросов!), clipboard_history, pc_checkpoint; уведомления → pc_toast / push_notify;\n"
        "- Контроль квоты → check-limit (в начале задачи и каждые 10–15 шагов; при 5–15% 5h — после каждого действия; при <5% — стоп проверок);\n"
        "- Связь с пользователем → phone_call / phone_schedule_call / phone_background_task / phone_message / phone_ask.\n"
        f"Сообщение пользователя: {prompt}"
    )


@dataclass
class AgyResult:
    text: str
    conversation_id: str
    denied_actions: list[dict[str, Any]]
    exit_code: int


class AgyJob:
    def __init__(self, task: "asyncio.Task[AgyResult]", abort_fn: Callable[[], None]) -> None:
        self._task = task
        self._abort_fn = abort_fn
        self.aborted = False

    @property
    def task(self) -> "asyncio.Task[AgyResult]":
        return self._task

    def abort(self) -> None:
        if self.aborted:
            return
        self.aborted = True
        self._abort_fn()

    async def wait(self) -> AgyResult:
        return await self._task


def run_agy_prompt(
    *,
    prompt: str,
    agy_path: str,
    model: str,
    agy_mode: str = "accept-edits",
    allow_pc_commands: bool = True,
    workspace_dir: str = "",
    is_voice_call: bool = False,
    conversation_id: str = "",
    system_prompt_prefix: Optional[str] = None,
    timeout_seconds: float = 180.0,
    sandbox: bool = False,
    on_delta: Optional[Callable[[str, str], None]] = None,
    on_status: Optional[Callable[[str, str], None]] = None,
    on_conversation_id: Optional[Callable[[str], None]] = None,
) -> AgyJob:
    exe = detect_agy_path(agy_path)
    chosen_model = model or "gemini-helium-low"
    mode = (agy_mode or "accept-edits").strip().lower()

    args = [
        exe,
        "--output-format",
        "stream-json",
        "--model",
        chosen_model,
    ]
    if sandbox:
        args.extend(["--sandbox", "--mode", "plan"])
    elif allow_pc_commands:
        args.append("--dangerously-skip-permissions")
    elif mode in ("accept-edits", "plan"):
        args.extend(["--mode", mode])
    else:
        # Never bypass permissions when allow_pc_commands=False (even if agyMode is "auto")
        args.extend(["--mode", "accept-edits"])

    if conversation_id:
        args.extend(["--conversation", conversation_id])

    full_prompt = build_agy_prompt(prompt, is_voice_call=is_voice_call, system_prompt_prefix=system_prompt_prefix)
    if os.name == "nt" and len(full_prompt) > _MAX_WINDOWS_PROMPT_CHARS:
        LOG.warning("Truncating agy --print prompt from %d to %d chars to stay within Windows CreateProcess limit",
                    len(full_prompt), _MAX_WINDOWS_PROMPT_CHARS)
        marker = "\n... [prompt truncated for Windows CLI length limit]"
        full_prompt = full_prompt[: _MAX_WINDOWS_PROMPT_CHARS - len(marker)] + marker
    args.extend(["--print", full_prompt])

    cwd = workspace_dir if workspace_dir and Path(workspace_dir).exists() else os.getcwd()
    state: dict[str, Any] = {"proc": None, "aborted": False}

    def _abort() -> None:
        state["aborted"] = True
        proc = state.get("proc")
        if proc is not None and proc.returncode is None:
            _kill_process_tree_async(proc.pid)

    def _safe_cb(cb: Optional[Callable[..., Any]], *cb_args: Any) -> None:
        if cb is None:
            return
        try:
            cb(*cb_args)
        except Exception:
            LOG.debug("run_agy_prompt callback failed", exc_info=True)

    async def _runner() -> AgyResult:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=cwd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=creationflags,
            )
        except Exception as exc:
            raise RuntimeError(f"Не удалось запустить agy: {exc}") from exc

        state["proc"] = proc
        if state["aborted"]:
            await asyncio.to_thread(kill_process_tree, proc.pid)
            raise asyncio.CancelledError

        stderr_buf: deque[str] = deque()
        stderr_len = 0

        async def _drain_stderr() -> None:
            nonlocal stderr_len
            assert proc.stderr is not None
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            try:
                while True:
                    chunk = await proc.stderr.read(4096)
                    if not chunk:
                        tail = decoder.decode(b"", final=True)
                        if tail:
                            stderr_buf.append(tail)
                            stderr_len += len(tail)
                        break
                    text_chunk = decoder.decode(chunk, final=False)
                    if text_chunk:
                        stderr_buf.append(text_chunk)
                        stderr_len += len(text_chunk)
                        while stderr_len > _MAX_STDERR_BYTES and stderr_buf:
                            popped = stderr_buf.popleft()
                            stderr_len -= len(popped)
            except Exception:
                pass

        stderr_task = asyncio.create_task(_drain_stderr())

        accumulated_parts: list[str] = []
        final_response = ""
        resolved_conv = conversation_id or ""
        denied_actions: list[dict[str, Any]] = []

        def _process_line(raw_line: str) -> None:
            nonlocal final_response, resolved_conv, denied_actions
            line = raw_line.strip()
            if not line or not line.startswith("{"):
                return
            try:
                evt = json.loads(line)
            except Exception:
                return

            cid = evt.get("conversation_id")
            if cid and cid != resolved_conv:
                resolved_conv = cid
                _safe_cb(on_conversation_id, resolved_conv)

            if evt.get("event") == "step_update" and isinstance(evt.get("step_update"), dict):
                su = evt["step_update"]
                scid = su.get("conversation_id")
                if scid and scid != resolved_conv:
                    resolved_conv = scid
                    _safe_cb(on_conversation_id, resolved_conv)
                key = su.get("tool_name") or su.get("step_type") or ""
                label = human_step_label(str(key))
                if label:
                    _safe_cb(on_status, label, str(key))
                delta = su.get("text_delta")
                if delta:
                    accumulated_parts.append(str(delta))
                    if on_delta is not None:
                        _safe_cb(on_delta, str(delta), "".join(accumulated_parts))

            elif evt.get("event") == "result" and isinstance(evt.get("result"), dict):
                res = evt["result"]
                rcid = res.get("conversation_id")
                if rcid and rcid != resolved_conv:
                    resolved_conv = rcid
                    _safe_cb(on_conversation_id, resolved_conv)
                if isinstance(res.get("response"), str):
                    final_response = res["response"].strip()
                if isinstance(res.get("denied_actions"), list):
                    denied_actions = res["denied_actions"]

        async def _read_stdout() -> None:
            assert proc.stdout is not None
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            pending = ""
            while True:
                chunk = await proc.stdout.read(65536)
                if not chunk:
                    pending += decoder.decode(b"", final=True)
                    if pending:
                        _process_line(pending)
                    break
                pending += decoder.decode(chunk, final=False)
                while "\n" in pending:
                    line, pending = pending.split("\n", 1)
                    _process_line(line)

        try:
            await asyncio.wait_for(_read_stdout(), timeout=timeout_seconds)
            rc = await asyncio.wait_for(proc.wait(), timeout=10.0)
        except asyncio.CancelledError:
            state["aborted"] = True
            if proc.returncode is None:
                await asyncio.to_thread(kill_process_tree, proc.pid)
            raise
        except asyncio.TimeoutError:
            state["aborted"] = True
            if proc.returncode is None:
                await asyncio.to_thread(kill_process_tree, proc.pid)
            raise TimeoutError(f"Превышен таймаут ожидания agy ({int(timeout_seconds)} сек).")
        finally:
            if proc.returncode is None:
                try:
                    await asyncio.to_thread(kill_process_tree, proc.pid)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=3.0)
                except Exception:
                    pass
            if not stderr_task.done():
                stderr_task.cancel()
            try:
                await stderr_task
            except (asyncio.CancelledError, Exception):
                pass

        if state["aborted"]:
            raise asyncio.CancelledError("Запрос отменён")

        text = (final_response or "".join(accumulated_parts)).strip()
        if not text:
            if denied_actions:
                names = ", ".join(str(a.get("display_name") or a.get("action") or "?") for a in denied_actions)
                text = (
                    f"Чтобы я мог выполнять действия на ПК ({names}), включи "
                    "разрешение команд на ПК в панели управления Project AGY."
                )
            elif rc != 0:
                err_tail = "".join(stderr_buf)[-350:]
                raise RuntimeError(f"agy завершился с кодом {rc}: {err_tail}")
            else:
                text = "Готово."

        return AgyResult(
            text=text,
            conversation_id=resolved_conv,
            denied_actions=denied_actions,
            exit_code=rc,
        )

    task = asyncio.create_task(_runner())
    return AgyJob(task=task, abort_fn=_abort)
