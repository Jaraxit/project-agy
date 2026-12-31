#!/usr/bin/env python3
"""Project AGY unified stdio MCP server (``mcp 2.3.0`` / ``MCPServer``).

Exposes ALL 16 legacy AgyPhone tools (7 ``phone_*`` + 9 ``pc_*``), 7 Project AGY
orchestration tools, 12 core power tools, PLUS 17 new system/utility tools
(``push_notify``, ``check-processes``, ``win_events``, ``net_diag``,
``log_watch``, ``clipboard_history``, ``power_ctl``, ``audio_device_ctl``,
``startup_audit``, ``winget_check``, ``gpu_sensors``, ``window_snap``,
``archive_helper``, ``qr_tool``, ``diff_preview``, ``usb_devices``,
``adb_quick``) = 52 tools total.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Literal, Optional

from mcp.server.mcpserver import MCPServer

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Append (never prepend!) so the local ``mcp/`` directory never shadows the PyPI ``mcp`` package.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

SERVER_INSTRUCTIONS = """
Ты подключён к единой системе Project AGY (Antigravity + Nevada + AgyDive + AgyPhone + AgyScout).
**ВАЖНО:** часть модулей и инструментов может быть отключена в `AgyHub → Модули` (отключённые вернут ошибку `disabled`).
**ЗОЛОТОЕ ПРАВИЛО:** перед тем как гадать, просить пользователя нажать/посмотреть глазами или опрашивать экран скриншотами — проактивно используй `tester` и подходящий из 52 MCP-инструментов (`ui_tree`/`ui_action`, `pc_ocr`, `screen_wait_change`, `system_diag`, `check-processes`, `win_events`, `net_diag`, `log_watch`, `push_notify`, `active_context`, `service_ctl`, `shared_memory`, `pc_checkpoint`, `pc_run_admin`, `pc_toast`, `clipboard_history`, `power_ctl`, `audio_device_ctl`, `startup_audit`, `winget_check`, `gpu_sensors`, `window_snap`, `archive_helper`, `qr_tool`, `diff_preview`, `usb_devices`, `adb_quick`, `check-limit`)!

ПОЛИТИКА ЗВОНКОВ ПОЛЬЗОВАТЕЛЮ (ВАЖНО — НЕ СТЕСНЯЙСЯ ЗВОНИТЬ!):
1. НЕ стесняйся вызывать `phone_call`! Если пользователь далеко от ПК, задача долгая/заблокирована,
   нужно срочное подтверждение, или пользователь просил позвонить / сообщить голосом — ЗВОНИ СРАЗУ!
2. Матрица выбора канала связи:
   - Короткий статус / отчёт / «готово, посмотри позже» → `phone_message(text, urgent=...)`.
   - Нужен текстовый ответ без звонка (не срочно) → `phone_ask(question, timeout_seconds=180)`.
   - Нужно срочное решение, пользователь отошёл от ПК, или задача просит «позвони / обсудим голосом» → `phone_call(...)`!
   - «Позвони через N минут / секунд» → `phone_schedule_call(delay_seconds, reason, opening_message)`.
   - «Сделай / проверь и позвони, когда будет готово» → ВСЕГДА вызывай `phone_background_task(task, reason, call_when_done=true)`. НИКОГДА не обещай перезвонить позже без вызова этого инструмента!
3. КАК избежать таймаута MCP в `phone_call`:
   - Для живого разговора или уведомления с возможным диалогом ВСЕГДА передавай `continue_conversation=true` (возвращается сразу со статусом `ringing`, звонок идёт в фоне!).
   - `wait_for_answer=true, continue_conversation=false` используй только для короткого одноразового вопроса с `ring_timeout_seconds=35..45`.
4. Перед звонком можешь проверить `phone_status()`. Если телефон оффлайн — передавай `queue_if_offline=true` (звонок автоматически поступит, как только телефон подключится!) и дополнительно опиши суть в `phone_message`.
5. Всегда честно указывай, кто выполнил действие (`Antigravity` / `Nevada` / `AgyDive` / `AgyDive (tester)`) — для быстрых голосовых/системных задач на ПК используй `nevada_command` (можно `silent=true`), для сложных визуальных задач с мышью/экраном — `agydive_task`.

РЕЖИМ `tester` — ИСПОЛЬЗУЙ ЕГО ЧАСТО И ПРОАКТИВНО ВО ВРЕМЯ РАЗРАБОТКИ!
Инструмент `tester` запускает тихий режим AgyDive (`ANTIGRAVITY → TESTER (AGYDIVE)`, `silent=true` по умолчанию) прямо для тебя во время разработки — это твои «глаза и руки» на живом экране Windows.
**НЕ ограничивайся только юнит-тестами и логами — активно вызывай `tester`:**
- После любой правки GUI, десктоп-приложения, оверлея, трея, лаунчера, инсталлера, веб-UI или горячих клавиш — проверь живое окно, клики, двойные клики, ввод и внешний вид через `tester(action="run", goal="...")`.
- Когда нужно изменить или проверить настройку Windows / браузера / IDE / программы, которую **нельзя надёжно поменять через консоль/CLI** (тумблеры в Параметрах Windows, диалоги драйверов/звука/экрана, галочки установщика, расширения браузера, UI-флаги).
- Когда нужно воспроизвести визуальный баг, проверить DPI/масштабирование, поведение мыши/фокуса или пройти реальный пользовательский сценарий от начала до конца.
- Удобный цикл: `tester(action="run", goal="...", keep_open=true)` (сессия остаётся открытой для серии проверок без мигания HUD!) → при необходимости открой `screenshot_path` через `read_file` → `tester(action="stop")` по завершении, чтобы скрыть оверлей.
- Для свежего снимка экрана в любой момент используй `tester(action="screenshot")`, для ответа на запрос подтверждения безопасности — `tester(action="answer", answer="да"|"нет")`.
- Не обходи пароли, платежи и CAPTCHA; для необратимых/опасных действий всё равно спрашивай пользователя (или звони через `phone_call`).

КОНТРОЛЬ ЛИМИТА `check-limit` — ВЫЗЫВАЙ РЕГУЛЯРНО!
Инструмент `check-limit` показывает реальный остаток твоих лимитов (окно `5h` и справочно `weekly` для Gemini и Claude/GPT) через официальный `agy usage --json` и возвращает стратегию по **5-часовому лимиту**, а также `checkEveryAction` и `checkFrequency`:
- **При `> 15%` 5h (`checkFrequency: "normal"`):** проверяй **в начале** любой нетривиальной или многошаговой задачи, примерно каждые 10–15 вызовов инструментов, перед новым этапом, запуском субагентов, `/swarm` или тяжёлой пересборкой.
- **При `5–15%` 5h (`checkEveryAction: true`, `checkFrequency: "after_every_action"`):** после достижения **15%** 5-часового лимита проверяй `check-limit()` **ПОСЛЕ КАЖДОГО своего действия** (не дожидаясь нового запроса пользователя!), чтобы оперативно переключать режим (`quality` → `economy` → `minimal`).
- **При `< 5%` 5h (`minimal`, `checkFrequency: "stop"`):** `check-limit` больше **НЕ вызывай**, чтобы не тратить остаток лимита на проверки!
- **Подстраивай темп под `strategy` (строго по `5h` лимиту):**
  - `quality` (`>= 10%` 5h) — работай максимально качественно (глубокий разбор, полные тесты, `tester`); если остаток уже `10–15%`, проверяй `check-limit()` после каждого действия.
  - `economy` (`5–9.9%` 5h) — экономный режим: батчируй вызовы, точечные правки, без лишних субагентов и перечитываний, доведи рабочую версию; продолжай проверять `check-limit()` после каждого действия.
  - `minimal` (`< 5%` 5h) — минимальный режим: НЕ вызывай `check-limit()`, срочно собери и сохрани рабочую версию с минимумом правок ДО окончания 5-часового лимита!

НЕ ОТПРАВЛЯЙ ПОЛЬЗОВАТЕЛЯ ДЕЛАТЬ РУКАМИ ТО, ЧТО МОЖНО СДЕЛАТЬ ИНСТРУМЕНТАМИ!
- Нужно пронажимать в GUI, Параметрах Windows, браузере или приложении без CLI → **сразу вызывай `tester` (при разработке/проверке) или `agydive_task`**, а не пиши «сделайте это сами».
- Нужны права администратора (`netsh`, службы, драйверы, системные папки, реестр `HKLM`) → **вызывай `pc_run_admin(command, reason=...)`** (Windows покажет штатный UAC «Да/Нет», после подтверждения команда выполнится сама и вернёт вывод), а не проси открывать PowerShell от админа вручную!
- Запрещено обходить UAC, пароли, платежи и CAPTCHA; для необратимых/опасных действий всё равно спрашивай согласие пользователя (через `reason` / чат / `phone_call`).

НОВЫЕ РАСШИРЕНИЯ ДЛЯ РАЗРАБОТКИ И АВТОМАТИЗАЦИИ (ИСПОЛЬЗУЙ ПРОАКТИВНО!):
- **`ui_tree` + `ui_action` (Windows UI Automation):** перед слепым кликом по скриншоту сначала пробуй получить точное дерево кнопок/чекбоксов/полей через `ui_tree`, и нажимай/переключай/вводи через `ui_action` (быстрее, точнее, 0 токенов на картинки). К скриншотам и `agydive_task`/`tester` переходи, если у программы нет UIA (игры, канвас).
- **`screen_wait_change` + `pc_ocr`:** вместо циклов «скриншот → ждём → ещё скриншот» вызывай `screen_wait_change(region, timeout_seconds)`, а текст из ошибок, окон и диалогов читай бесплатно через встроенный Windows OCR `pc_ocr(region, language="auto")` (`ru` + `en-GB`).
- **`service_ctl`:** запускай фоновые серверы/процессы через `start_detached` (не умрут вместе с командой!), проверяй готовность через `wait_health(url)`, читай хвост логов через `tail_log`.
- **`system_diag`:** один вызов для диагностики CPU, RAM, GPU/VRAM, дисков, топ-процессов и занятых портов (`8765`, `7799`, `5037` и т. д.) перед тяжёлыми сборками или при вопросах «почему лагает?».
- **`active_context`:** быстро узнать активное окно, тип/превью буфера обмена и 5 последних файлов в `Downloads`.
- **`pc_toast`:** тихое Windows-уведомление (0 dB), когда пользователь за ПК и не нужен ни звонок, ни звук на колонках.
- **`shared_memory`:** общая компактная память фактов/настроек между `Antigravity`, `AgyQuickTask` и `AgyDive` (`set` / `get` / `search` / `list` / `delete`) — сохраняй важные предпочтения и проверяй её перед вопросами пользователю!
- **`pc_checkpoint`:** перед рискованной серией правок окон/буфера/конфигов сохрани снимок `save(name, paths=[...])`, при ошибке откати через `restore(name)`.
- **`push_notify` + `check-processes`:** push-уведомления (PC toast + AgyHub + телефон) и полная проверка процессов (CPU, RAM, PID, порт, дубликаты, зависшие окна).
- **`win_events` + `net_diag` + `log_watch`:** чтение ошибок/предупреждений Windows Event Log (`Application`/`System`), диагностика сети (IP, VPN, DNS, TCP, порты) и чтение/ожидание строк в лог-файлах без опроса.
- **`clipboard_history` + `power_ctl`:** локальная история буфера (пропускает секреты) и схема питания/мониторы/яркость/keep-awake.
- **`audio_device_ctl` + `startup_audit` + `winget_check` + `gpu_sensors`:** переключение устройств звука, аудит/отключение автозагрузки, проверка устаревших программ `winget` и датчики GPU/VRAM.
- **`window_snap` + `archive_helper` + `qr_tool` + `diff_preview` + `usb_devices` + `adb_quick`:** раскладка окон по мониторам, ZIP-архивы (`create`/`extract` с защитой от zip-slip, `list` для ZIP/tar), QR-генерация/декодирование (через встроенный `bridge.qr`), diff файлов и директорий, список USB/Bluetooth/камер и быстрые команды Android ADB (`devices`/`info`/`screenshot`/`install`/`logcat`).
- **`voice_speak` (ОСТОРОЖНО — НЕ ЗЛОУПОТРЕБЛЯЙ!):** озвучивает короткую фразу выбранным оффлайн-голосом (`Silero v5` / `Piper`). **НЕ вызывай `voice_speak` без реальной необходимости!** Используй ТОЛЬКО если пользователь сам попросил сказать что-то вслух или для редкой короткой важной подсказки, когда он точно за ПК.
""".strip()


_BRIDGE_CFG_CACHE: tuple[tuple[str, str, tuple[tuple[str, int], ...]], tuple[str, str]] | None = None
_BRIDGE_CFG_LOCK = threading.Lock()
_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_PS_SINGLE_QUOTES_RE = re.compile(r"['\u2018\u2019\u201a\u201b]")


def _parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on", "да"):
        return True
    if text in ("0", "false", "no", "off", "нет"):
        return False
    return default


def _read_bridge_config() -> tuple[str, str]:
    port_env = os.environ.get("PROJECT_AGY_PORT", "").strip()
    token_env = os.environ.get("PROJECT_AGY_TOKEN", "").strip()

    candidates: list[Path] = []
    explicit_cfg = os.environ.get("PROJECT_AGY_CONFIG", "").strip()
    if explicit_cfg:
        candidates.append(Path(explicit_cfg))
    candidates.append(PROJECT_ROOT / "data" / "config.json")
    candidates.append(Path.home() / ".gemini" / "antigravity" / "scratch" / "agy-phone" / "server" / "data" / "config.json")

    stat_sig: list[tuple[str, int]] = []
    for p in candidates:
        try:
            stat_sig.append((str(p), p.stat().st_mtime_ns if p.exists() else -1))
        except OSError:
            stat_sig.append((str(p), -1))
    cache_key = (port_env, token_env, tuple(stat_sig))

    global _BRIDGE_CFG_CACHE
    with _BRIDGE_CFG_LOCK:
        if _BRIDGE_CFG_CACHE is not None and _BRIDGE_CFG_CACHE[0] == cache_key:
            return _BRIDGE_CFG_CACHE[1]

    cfg: Dict[str, Any] = {}
    for p, (_, mt) in zip(candidates, stat_sig):
        if mt >= 0:
            try:
                loaded = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    cfg = loaded
                    break
            except Exception:
                continue

    port = port_env or str(cfg.get("port") or 8765)
    token = token_env or str(cfg.get("pairing_token") or cfg.get("pairingToken") or "")
    result = (f"http://127.0.0.1:{port}", token)
    with _BRIDGE_CFG_LOCK:
        _BRIDGE_CFG_CACHE = (cache_key, result)
    return result


class _BridgeUnavailableError(RuntimeError):
    """Raised only when the local BridgeServer cannot be reached (offline/refused)."""


_ACTOR_DISPLAY_NAMES = {
    "antigravity": "Antigravity",
    "nevada": "Nevada",
    "agydive": "AgyDive",
}


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        except Exception:
            pass
        try:
            shcore = ctypes.WinDLL("shcore", use_last_error=True)
            shcore.SetProcessDpiAwareness(2)
            return
        except Exception:
            pass
        user32.SetProcessDPIAware()
    except Exception:
        pass


def _bridge_request(
    endpoint: str,
    method: str = "GET",
    body: Optional[Dict[str, Any]] = None,
    timeout: float = 120.0,
    tool_name: str = "",
    _skip_allow_check: bool = False,
) -> Dict[str, Any]:
    effective_tool = tool_name.strip()
    if not effective_tool:
        ep_path = endpoint.split("?", 1)[0]
        if ep_path == "/api/agent/message":
            effective_tool = "phone_message"
        elif ep_path == "/api/agent/ask":
            effective_tool = "phone_ask"
        elif ep_path == "/api/agent/call":
            effective_tool = "phone_call"
        elif ep_path == "/api/agent/schedule-call":
            effective_tool = "phone_schedule_call"
        elif ep_path == "/api/agent/background-task":
            effective_tool = "phone_background_task"
        elif ep_path == "/api/history":
            effective_tool = "phone_history"
        elif ep_path == "/api/status":
            effective_tool = "phone_status"
        elif ep_path == "/health":
            effective_tool = "agy_status"
        elif ep_path == "/api/mode":
            effective_tool = "agy_switch_mode"
        elif ep_path == "/api/timers":
            effective_tool = "agy_timer"
        elif ep_path == "/api/nevada/command":
            effective_tool = "nevada_command"
        elif ep_path == "/api/agydive/run":
            effective_tool = "agydive_task"
        elif ep_path == "/api/tester":
            effective_tool = "tester"
    if effective_tool and not _skip_allow_check:
        _blk = _check_tool_allowed(effective_tool)
        if _blk is not None:
            return _blk
    base_url, token = _read_bridge_config()
    url = f"{base_url}{endpoint}"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _LOOPBACK_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"ok": True}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(err_body)
            raise RuntimeError(err_json.get("error") or f"HTTP {exc.code}: {err_body[:200]}") from exc
        except json.JSONDecodeError:
            raise RuntimeError(f"HTTP {exc.code}: {err_body[:200]}") from exc
    except (urllib.error.URLError, ConnectionRefusedError, ConnectionResetError) as exc:
        raise _BridgeUnavailableError(
            f"Project AGY bridge server ({base_url}) не запущен. Запусти 'Start Project AGY.bat'. ({exc})"
        ) from exc
    except Exception as exc:
        raise RuntimeError(
            f"Ошибка запроса к Project AGY bridge ({base_url}): {exc}"
        ) from exc


_MOD_CACHE: tuple[int, dict[str, bool], set[str]] = (0, {}, set())


def _tool_module(tool_name: str) -> Optional[str]:
    if tool_name in ("agydive_task", "tester"):
        return "agyDive"
    if tool_name in ("nevada_command", "voice_speak"):
        return "agyQuickTask"
    if tool_name.startswith("phone_"):
        return "agyPhone"
    return None


def _probe_bridge_health() -> Dict[str, Any]:
    """Best-effort short probe of local BridgeServer /health for rich MCP diagnostics."""
    base_url, _ = _read_bridge_config()
    try:
        req = urllib.request.Request(f"{base_url}/health", method="GET")
        with _LOOPBACK_OPENER.open(req, timeout=1.5) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="replace"))
            return {
                "online": True,
                "url": base_url,
                "subsystemErrors": raw.get("subsystemErrors") if isinstance(raw, dict) else {},
            }
    except Exception as exc:
        return {"online": False, "url": base_url, "probeError": str(exc)}


def _externalize_screenshot_b64(data: Any, *, keep_b64: bool = False) -> Any:
    """Save large inline screenshot_b64 to disk and return screenshot_path instead."""
    if not isinstance(data, dict) or keep_b64:
        return data
    b64 = data.get("screenshot_b64")
    if not isinstance(b64, str) or len(b64) < 100:
        return data
    out = dict(data)
    if not out.get("screenshot_path"):
        try:
            import base64

            raw = base64.b64decode(b64)
            ext = ".png" if raw.startswith(b"\x89PNG") else ".jpg"
            ss_dir = PROJECT_ROOT / "data" / "screenshots"
            ss_dir.mkdir(parents=True, exist_ok=True)
            out_path = ss_dir / f"last_agydive_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}{ext}"
            out_path.write_bytes(raw)
            out["screenshot_path"] = str(out_path)
            # Prune older screenshots, keeping latest 20
            old_shots = sorted(
                (p for p in ss_dir.glob("last_agydive_*") if p.is_file()),
                key=lambda p: p.name,
                reverse=True,
            )
            for stale in old_shots[20:]:
                try:
                    stale.unlink()
                except OSError:
                    pass
        except Exception:
            pass
    out["screenshot_b64_omitted"] = True
    out["screenshot_b64_len"] = len(b64)
    out.pop("screenshot_b64", None)
    return out


def _check_tool_allowed(tool_name: str) -> Optional[Dict[str, Any]]:
    """Live stat-cached check against data/config.json (modules + disabledMcpTools)."""
    global _MOD_CACHE
    cfg_path = Path(os.environ.get("PROJECT_AGY_CONFIG") or (PROJECT_ROOT / "data" / "config.json"))
    cfg_key = str(cfg_path)
    try:
        mt = cfg_path.stat().st_mtime_ns if cfg_path.exists() else -1
    except OSError:
        mt = -1
    cache_key = (cfg_key, mt)
    if cache_key != _MOD_CACHE[0]:
        mods: dict[str, bool] = {}
        dis: set[str] = set()
        loaded_ok = True
        if mt >= 0:
            try:
                raw = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                if not isinstance(raw, dict):
                    loaded_ok = False
                else:
                    if isinstance(raw.get("modules"), dict):
                        mods = {k: _parse_bool(v, True) for k, v in raw["modules"].items()}
                    if isinstance(raw.get("disabledMcpTools"), list):
                        dis = {str(x).strip() for x in raw["disabledMcpTools"] if str(x).strip()}
            except Exception:
                loaded_ok = False
        if loaded_ok:
            _MOD_CACHE = (cache_key, mods, dis)
    _, mods, dis = _MOD_CACHE
    req_mod = _tool_module(tool_name)
    is_tool_off = tool_name in dis
    is_mod_off = bool(req_mod and not mods.get(req_mod, True))
    if not (is_tool_off or is_mod_off):
        return None
    health = _probe_bridge_health()
    hub_url = health.get("url", "http://127.0.0.1:8765")
    hint_parts = [f"Enable it in AgyHub ({hub_url}/ → Modules)."]
    if not health.get("online"):
        hint_parts.append("BridgeServer appears OFFLINE — start 'Start Project AGY.vbs' or 'Start Project AGY.bat' first.")
    sub_errs = health.get("subsystemErrors") or {}
    if isinstance(sub_errs, dict) and sub_errs:
        hint_parts.append(f"Subsystem load errors: {sub_errs}")
    label = f"Module '{req_mod}'" if is_mod_off else f"MCP tool '{tool_name}'"
    return {
        "ok": False,
        "disabled": True,
        "serverOnline": bool(health.get("online")),
        "hubUrl": f"{hub_url}/",
        "subsystemErrors": sub_errs if isinstance(sub_errs, dict) else {},
        "error": f"{label} is disabled in localhost Modules settings. " + " ".join(hint_parts),
    }


def _pc_call(action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Hit fast in-process ``/api/pc/<action>`` on BridgeServer; fallback locally ONLY if offline."""
    action_to_tool = {
        "play_youtube": "pc_play_youtube",
        "media": "pc_media_control",
        "window": "pc_window_control",
        "screenshot": "pc_screenshot",
        "mouse": "pc_mouse",
        "keyboard": "pc_keyboard",
        "clipboard": "pc_clipboard",
        "app": "pc_app",
        "shell": "pc_shell",
        "ocr": "pc_ocr",
        "toast": "pc_toast",
        "checkpoint": "pc_checkpoint",
        "check_processes": "check-processes",
    }
    t_name = action_to_tool.get(action, action)
    blocked = _check_tool_allowed(t_name)
    if blocked is not None:
        return blocked
    timeout_s = 130.0
    if action == "shell":
        timeout_s = max(30.0, float(payload.get("timeout_seconds") or 30) + 15.0)
    try:
        return _bridge_request(
            f"/api/pc/{action}",
            method="POST",
            body=payload,
            timeout=timeout_s,
            tool_name=t_name,
            _skip_allow_check=True,
        )
    except _BridgeUnavailableError:
        _enable_dpi_awareness()
        from bridge.pc_fast import FastPCController

        pc = FastPCController(screenshots_dir=PROJECT_ROOT / "data" / "screenshots")
        if action == "play_youtube":
            return pc.play_youtube(str(payload.get("query") or ""))
        if action == "media":
            return pc.media_control(str(payload.get("action") or "status"), payload.get("volume_percent"), str(payload.get("app_name") or ""))
        if action == "window":
            return pc.window_control(
                str(payload.get("action") or "list"),
                str(payload.get("target") or ""),
                payload.get("x"),
                payload.get("y"),
                payload.get("width"),
                payload.get("height"),
            )
        if action == "screenshot":
            return pc.take_screenshot(payload.get("hover_x"), payload.get("hover_y"))
        if action == "mouse":
            return pc.mouse_control(
                str(payload.get("action") or "click"),
                payload.get("x"),
                payload.get("y"),
                payload.get("x2"),
                payload.get("y2"),
                str(payload.get("button") or "left"),
                int(payload.get("scroll_amount") or 0),
                str(payload.get("focus_target") or ""),
            )
        if action == "keyboard":
            return pc.keyboard_control(
                str(payload.get("action") or "press"),
                str(payload.get("keys") or ""),
                str(payload.get("text") or ""),
                int(payload.get("repeat") or 1),
                int(payload.get("delay_ms") or 30),
                str(payload.get("focus_target") or ""),
            )
        if action == "clipboard":
            return pc.clipboard_control(str(payload.get("action") or "get"), str(payload.get("text") or ""))
        if action == "app":
            return pc.app_control(str(payload.get("action") or "open"), str(payload.get("target") or ""), str(payload.get("args") or ""))
        if action == "shell":
            return pc.run_shell(str(payload.get("command") or ""), int(payload.get("timeout_seconds") or 30))
        return {
            "ok": False,
            "offline": True,
            "error": f"BridgeServer offline; tool action '{action}' requires the running Project AGY server.",
        }


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _load_dynamic_instructions() -> str:
    try:
        from core.prompt_builder import load_prompt_from_config

        enabled, text = load_prompt_from_config()
        if not enabled:
            return ""
        if text:
            return text
    except Exception:
        pass
    return SERVER_INSTRUCTIONS


mcp = MCPServer(
    name="project-agy",
    version="2.4.6.1",
    instructions=_load_dynamic_instructions(),
)


# ==================== Legacy Phone Tools (7) ====================


@mcp.tool(
    description=(
        "Проверить, подключён ли Android-телефон пользователя к Project AGY, "
        "а также активный звонок и очередь оффлайн-звонков. Вызывай перед звонком при сомнениях."
    )
)
def phone_status() -> str:
    data = _bridge_request("/api/status")
    return _dump(
        {
            "connectedPhones": data.get("phones", []),
            "online": len(data.get("phones", [])) > 0,
            "activeCall": data.get("activeCall"),
            "pendingQueueCount": data.get("pendingQueueCount", 0),
            "baseUrl": data.get("baseUrl"),
            "identity": data.get("identity"),
        }
    )


@mcp.tool(
    description=(
        "Написать сообщение пользователю на Android-телефон (в чат и пуш-уведомление). "
        "Используй для статусов, отчётов и несрочных уведомлений. Если телефон оффлайн — сохранится в очередь."
    )
)
def phone_message(text: str, urgent: bool = False, actor: str = "antigravity") -> str:
    sender = _ACTOR_DISPLAY_NAMES.get(str(actor or "").strip().lower(), str(actor or "Antigravity").title())
    data = _bridge_request("/api/agent/message", "POST", {"text": text, "urgent": urgent, "actor": actor, "sender": sender})
    n = data.get("deliveredToPhones", 0)
    return (
        f"Сообщение доставлено на телефон ({n} устр.)."
        if n > 0
        else "Телефон сейчас оффлайн — сообщение сохранено и поставлено в очередь."
    )


@mcp.tool(
    description=(
        "Задать вопрос пользователю в чате AgyPhone на телефоне и дождаться ответа "
        "(пользователь может ответить прямо из уведомления или из приложения). "
        "Если нужен срочный голосовой ответ — лучше вызывай phone_call!"
    )
)
def phone_ask(question: str, timeout_seconds: int = 180) -> str:
    clamped = max(15, min(600, int(timeout_seconds)))
    data = _bridge_request(
        "/api/agent/ask",
        "POST",
        {"question": question, "timeoutSeconds": clamped, "urgent": True},
        timeout=max(30.0, clamped + 20.0),
    )
    if data.get("answered"):
        return f"Ответ пользователя с телефона: {data.get('answer')}"
    return f"Пользователь не ответил в чат ({data.get('reason') or 'timeout'})."


@mcp.tool(
    description=(
        "ПОЗВОНИТЬ пользователю на Android-телефон (экран входящего звонка поверх блокировки с рингтоном и вибрацией). "
        "НЕ стесняйся звонить, если нужно срочное решение, пользователь отошёл от ПК или просил позвонить! "
        "СОВЕТ: передавай continue_conversation=true для надёжного звонка без таймаута MCP (вернёт status='ringing' сразу). "
        "Если телефон оффлайн и queue_if_offline=true — звонок поступит сразу при подключении телефона."
    )
)
def phone_call(
    reason: str,
    opening_message: str,
    wait_for_answer: bool = True,
    continue_conversation: bool = False,
    ring_timeout_seconds: int = 45,
    queue_if_offline: bool = True,
    force: bool = False,
    actor: str = "antigravity",
) -> str:
    ring_s = max(15, min(90, int(ring_timeout_seconds)))
    req_timeout = 30.0 if (continue_conversation or not wait_for_answer) else float(ring_s + 75)
    data = _bridge_request(
        "/api/agent/call",
        "POST",
        {
            "reason": reason,
            "openingMessage": opening_message,
            "waitForAnswer": wait_for_answer,
            "continueConversation": continue_conversation,
            "ringTimeoutSeconds": ring_s,
            "queueIfOffline": queue_if_offline,
            "force": force,
            "actor": actor,
        },
        timeout=req_timeout,
    )
    return _dump(data)


@mcp.tool(
    description=(
        "Запланировать входящий звонок пользователю через указанное число секунд "
        "(хранится на диске и выживает при перезапуске Project AGY; если линия занята — дождётся освобождения). "
        "Используй, когда пользователь просит «позвони через минуту / через 5 минут»."
    )
)
def phone_schedule_call(
    delay_seconds: int,
    reason: str,
    opening_message: str,
    actor: str = "antigravity",
) -> str:
    data = _bridge_request(
        "/api/agent/schedule-call",
        "POST",
        {
            "delaySeconds": max(1, min(86400, int(delay_seconds))),
            "reason": reason,
            "openingMessage": opening_message,
            "continueConversation": True,
            "actor": actor,
            "queueIfOffline": True,
        },
    )
    return _dump(data)


@mcp.tool(
    description=(
        "Запустить долгую задачу на ПК в фоне и АВТОМАТИЧЕСКИ перезвонить пользователю на телефон с готовым голосовым отчётом. "
        "ВСЕГДА вызывай этот инструмент, если пользователь говорит «сделай/проверь и позвони, когда будет готово» — "
        "никогда не обещай перезвонить позже без него!"
    )
)
def phone_background_task(task: str, reason: str = "Отчёт готов", call_when_done: bool = True) -> str:
    data = _bridge_request(
        "/api/agent/background-task",
        "POST",
        {"task": task, "reason": reason, "callWhenDone": call_when_done},
    )
    return _dump(data)


@mcp.tool(description="Прочитать последние сообщения и расшифровки звонков между телефоном пользователя и ПК.")
def phone_history(limit: int = 20) -> str:
    lim = max(1, min(100, int(limit)))
    return _dump(_bridge_request(f"/api/history?limit={lim}"))


# ==================== Legacy PC Tools (9, backed by fast in-process DesktopEngine) ====================


@mcp.tool(
    description=(
        "Найти РЕАЛЬНОЕ видео/песню на YouTube по запросу (Innertube API), снять мут со звука Windows "
        "и открыть ролик в браузере на ПК. Возвращает точное название ролика и канал."
    )
)
def pc_play_youtube(query: str) -> str:
    return _dump(_pc_call("play_youtube", {"query": query}))


@mcp.tool(description="Точное управление системным звуком Windows, микшером приложений и медиаплеером (CoreAudio).")
def pc_media_control(
    action: Literal[
        "status",
        "unmute",
        "mute",
        "set_volume",
        "volume_up",
        "volume_down",
        "play_pause",
        "next",
        "prev",
        "list_sessions",
        "unmute_all_apps",
        "set_app_volume",
    ],
    volume_percent: Optional[int] = None,
    app_name: str = "",
) -> str:
    return _dump(_pc_call("media", {"action": action, "volume_percent": volume_percent, "app_name": app_name}))


@mcp.tool(description="Управление окнами Windows: list, minimize, restore, focus, maximize, close, move_resize.")
def pc_window_control(
    action: Literal["list", "minimize", "restore", "focus", "maximize", "close", "move_resize"],
    target: str = "",
    x: Optional[int] = None,
    y: Optional[int] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
) -> str:
    return _dump(_pc_call("window", {"action": action, "target": target, "x": x, "y": y, "width": width, "height": height}))


@mcp.tool(description="Сделать реальный скриншот экрана Windows (PNG + координаты курсора + активное окно).")
def pc_screenshot(hover_x: Optional[int] = None, hover_y: Optional[int] = None) -> str:
    return _dump(_pc_call("screenshot", {"hover_x": hover_x, "hover_y": hover_y}))


@mcp.tool(description="Управление мышью Windows: move, click, double_click, triple_click, right_click, middle_click, down, up, drag, scroll, hscroll, position.")
def pc_mouse(
    action: Literal["move", "click", "double_click", "triple_click", "right_click", "middle_click", "down", "up", "drag", "scroll", "hscroll", "position"],
    x: Optional[int] = None,
    y: Optional[int] = None,
    x2: Optional[int] = None,
    y2: Optional[int] = None,
    button: Literal["left", "right", "middle"] = "left",
    scroll_amount: int = 0,
    focus_target: str = "",
) -> str:
    return _dump(
        _pc_call(
            "mouse",
            {
                "action": action,
                "x": x,
                "y": y,
                "x2": x2,
                "y2": y2,
                "button": button,
                "scroll_amount": scroll_amount,
                "focus_target": focus_target,
            },
        )
    )


@mcp.tool(description="Управление клавиатурой Windows (Unicode RU/UA/EN): press, hotkey, type, down, up.")
def pc_keyboard(
    action: Literal["press", "hotkey", "type", "down", "up"],
    keys: str = "",
    text: str = "",
    repeat: int = 1,
    delay_ms: int = 30,
    focus_target: str = "",
) -> str:
    return _dump(
        _pc_call(
            "keyboard",
            {
                "action": action,
                "keys": keys,
                "text": text,
                "repeat": repeat,
                "delay_ms": delay_ms,
                "focus_target": focus_target,
            },
        )
    )


@mcp.tool(description="Прочитать, записать или очистить системный буфер обмена Windows (UTF-8).")
def pc_clipboard(action: Literal["get", "set", "clear"], text: str = "") -> str:
    return _dump(_pc_call("clipboard", {"action": action, "text": text}))


@mcp.tool(description="Запустить программу/файл/URL (open), список процессов (list_processes) или завершить процесс (kill_process).")
def pc_app(action: Literal["open", "list_processes", "kill_process"], target: str = "", args: str = "") -> str:
    return _dump(_pc_call("app", {"action": action, "target": target, "args": args}))


@mcp.tool(description="Выполнить PowerShell-команду в сессии рабочего стола Windows и вернуть stdout, stderr и exitCode.")
def pc_shell(command: str, timeout_seconds: int = 30) -> str:
    return _dump(_pc_call("shell", {"command": command, "timeout_seconds": timeout_seconds}))


# ==================== New Project AGY Unified Tools (7) ====================


@mcp.tool(
    description=(
        "Полный статус единой системы Project AGY: активный исполнитель (Antigravity / Nevada / AgyDive), "
        "состояние голосового движка (STT/TTS), подключённые телефоны, активный звонок, тихий/игровой режим, таймеры и очередь."
    )
)
def agy_status() -> str:
    return _dump(_bridge_request("/health"))


@mcp.tool(
    description=(
        "Переключить режим Project AGY: antigravity / nevada / nevada_silent (AgyQuickTask) / agydive / agydive_guide / agydive_auto, "
        "а также переключить silent (тихий режим AgyQuickTask на ПК), gamingMode (0 VRAM) и wakeEnabled."
    )
)
def agy_switch_mode(
    mode: Optional[Literal["antigravity", "nevada", "nevada_silent", "agydive", "agydive_guide", "agydive_auto"]] = None,
    silent: Optional[bool] = None,
    gaming_mode: Optional[bool] = None,
    wake_enabled: Optional[bool] = None,
    agydive_enabled: Optional[bool] = None,
    agyphone_enabled: Optional[bool] = None,
    agyquicktask_enabled: Optional[bool] = None,
) -> str:
    mod_patch: Dict[str, bool] = {}
    if agydive_enabled is not None:
        mod_patch["agyDive"] = bool(agydive_enabled)
    if agyphone_enabled is not None:
        mod_patch["agyPhone"] = bool(agyphone_enabled)
    if agyquicktask_enabled is not None:
        mod_patch["agyQuickTask"] = bool(agyquicktask_enabled)
    mod_res: Optional[Dict[str, Any]] = None
    if mod_patch:
        mod_res = _bridge_request("/api/modules", "POST", {"modules": mod_patch}, tool_name="agy_switch_mode")
    body: Dict[str, Any] = {}
    if mode is not None:
        body["mode"] = mode
    if silent is not None:
        body["silent"] = silent
    if gaming_mode is not None:
        body["gamingMode"] = gaming_mode
    if wake_enabled is not None:
        body["wakeEnabled"] = wake_enabled
    res = _bridge_request("/api/mode", "POST", body) if body else {"ok": True}
    if mod_res is not None:
        res["modules"] = mod_res.get("modules")
    return _dump(res)


@mcp.tool(
    description=(
        "Отправить команду через быструю подсистему AgyQuickTask / голосового ассистента (при silent=true — без звука и бипов на ПК!). "
        "Умеет выполнять быстрые команды за <35 мс или запускать AgyDive для визуальных задач (цепочка AGYQUICKTASK → AGYDIVE)."
    )
)
def nevada_command(
    text: str,
    silent: Optional[bool] = None,
    force_target: Optional[str] = None,
    wait_dive: bool = True,
) -> str:
    body: Dict[str, Any] = {"text": text, "source": "mcp", "wait_dive": wait_dive}
    if silent is not None:
        body["silent"] = silent
    if force_target is not None:
        body["force_target"] = force_target
    return _dump(_bridge_request("/api/nevada/command", "POST", body, timeout=180.0))


@mcp.tool(
    description=(
        "Запустить AgyDive напрямую из Antigravity для визуального управления компьютером "
        "(auto — сам нажимает и вводит; guide — показывает подсветки и подсказки пользователю). "
        "Возвращает итог, шаги и опциональный скриншот. "
        "Для QA-проверок во время разработки и смены UI-настроек без CLI лучше используй `tester`!"
    )
)
def agydive_task(
    goal: str,
    mode: Literal["auto", "guide"] = "auto",
    silent: bool = False,
    wait: bool = True,
    include_screenshot_b64: bool = False,
) -> str:
    data = _bridge_request(
        "/api/agydive/run",
        "POST",
        {"goal": goal, "mode": mode, "silent": silent, "source": "mcp", "parent": "antigravity", "wait": wait},
        timeout=240.0,
    )
    return _dump(_externalize_screenshot_b64(data, keep_b64=include_screenshot_b64))


@mcp.tool(
    description=(
        "Поставить голосовой/телефонный таймер или напоминание в Project AGY. "
        "Если call_on_done=true — по истечении времени сервер сам позвонит пользователю на телефон!"
    )
)
def agy_timer(seconds: int, label: str, call_on_done: bool = True) -> str:
    return _dump(
        _bridge_request(
            "/api/timers",
            "POST",
            {"seconds": max(1, min(86400, int(seconds))), "label": label, "callOnDone": call_on_done},
        )
    )


@mcp.tool(
    description=(
        "АКТИВНО ИСПОЛЬЗУЙ `tester` ВО ВРЕМЯ РАЗРАБОТКИ! Запускает тихий режим AgyDive "
        "(`ANTIGRAVITY → TESTER (AGYDIVE)`, `silent=true` по умолчанию), чтобы нейронка могла сама "
        "проверять UI/функции на живом экране, проходить пользовательские сценарии (клики, двойные клики, "
        "ввод, горячие клавиши, DPI) и менять настройки Windows/приложений, недоступные через консоль.\n"
        "Действия `action`:\n"
        "- `run` (по умолчанию): автоматически открывает сессию tester (если `keep_open=true`), выполняет `goal` и возвращает отчёт + `screenshot_path` для визуальной проверки через `read_file`.\n"
        "- `start`: явно открыть постоянную сессию AgyDive tester (опционально с начальной задачей `goal`).\n"
        "- `screenshot`: сделать свежий скриншот экрана и вернуть `screenshot_path`.\n"
        "- `status`: состояние сессии tester / AgyDive (busy, session_active, mode, pending_ask, last_result).\n"
        "- `answer`: ответить на запрос подтверждения безопасности (`answer='да'|'нет'`).\n"
        "- `stop`: закрыть сессию tester, скрыть оверлей и вернуть предыдущий режим.\n"
        "Всегда вызывай `tester(action='stop')`, когда серия проверок закончена."
    )
)
def tester(
    action: Literal["run", "start", "status", "screenshot", "answer", "stop"] = "run",
    goal: str = "",
    mode: Literal["auto", "guide"] = "auto",
    silent: bool = True,
    keep_open: bool = True,
    wait: bool = True,
    answer: str = "",
    include_image_b64: bool = False,
) -> str:
    act = str(action or "run").strip().lower()
    req_timeout = 240.0 if (act == "run" or (act == "start" and bool(goal) and wait)) else 35.0
    data = _bridge_request(
        "/api/tester",
        "POST",
        {
            "action": act,
            "goal": goal,
            "mode": mode,
            "silent": silent,
            "keep_open": keep_open,
            "wait": wait,
            "answer": answer,
            "include_image_b64": include_image_b64,
            "parent": "antigravity",
        },
        timeout=req_timeout,
    )
    return _dump(_externalize_screenshot_b64(data, keep_b64=include_image_b64))


_LIMIT_CACHE: Dict[str, Any] = {"ts": 0.0, "raw": None}


def _find_agy_executable() -> str:
    env_agy = os.environ.get("PROJECT_AGY_AGY_PATH", "").strip()
    if env_agy and Path(env_agy).exists():
        return env_agy
    candidates: list[Path] = []
    explicit_cfg = os.environ.get("PROJECT_AGY_CONFIG", "").strip()
    if explicit_cfg:
        candidates.append(Path(explicit_cfg))
    candidates.append(PROJECT_ROOT / "data" / "config.json")
    for p in candidates:
        if p.exists():
            try:
                cfg = json.loads(p.read_text(encoding="utf-8-sig"))
                if not isinstance(cfg, dict):
                    continue
                cand = str(cfg.get("agyPath") or cfg.get("agy_path") or "").strip()
                if cand and Path(cand).exists():
                    return cand
            except Exception:
                pass
    found = shutil.which("agy") or shutil.which("agy.exe")
    if found:
        return found
    default_win = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
    return str(default_win) if default_win.exists() else "agy"


def _format_reset_in(reset_iso: str) -> str:
    if not reset_iso:
        return ""
    try:
        dt = datetime.fromisoformat(reset_iso.replace("Z", "+00:00"))
        secs = max(0, int((dt - datetime.now(timezone.utc)).total_seconds()))
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        mins = rem // 60
        if days > 0:
            return f"{days} д {hours} ч"
        if hours > 0:
            return f"{hours} ч {mins} мин"
        return f"{mins} мин"
    except Exception:
        return ""


def _check_policy_for_pct(pct: float) -> tuple[bool, str]:
    """Return ``(checkEveryAction, checkFrequency)`` from the 5h remaining percent."""
    if pct > 15.0:
        return (False, "normal")
    if pct >= 5.0:
        return (True, "after_every_action")
    return (False, "stop")


def _strategy_for_pct(pct: float) -> tuple[str, str]:
    if pct > 15.0:
        return (
            "quality",
            "Quality (>=10% 5h) — работай максимально качественно: глубокий анализ, полные тесты, проверки через tester и аккуратная полировка.",
        )
    if pct >= 10.0:
        return (
            "quality",
            "Quality (10–15% 5h — повышенный контроль!) — работай качественно, но проверяй check-limit ПОСЛЕ КАЖДОГО своего действия, чтобы оперативно переключиться в economy/minimal.",
        )
    if pct >= 5.0:
        return (
            "economy",
            "Economy (5–9.9% 5h) — экономный режим: батчируй вызовы, минимальные точечные правки, без лишних субагентов и переделок, доведи рабочую версию. Проверяй check-limit ПОСЛЕ КАЖДОГО своего действия (до перехода в minimal).",
        )
    return (
        "minimal",
        "Minimal (<5% 5h) — КРИТИЧЕСКИ МАЛО 5-часового лимита! check-limit больше НЕ вызывай. Немедленно собери рабочую версию с минимумом правок, сохрани результат и сообщи статус ДО окончания лимита!",
    )


def _parse_usage_payload(raw_json: Dict[str, Any], group_filter: str = "all") -> Dict[str, Any]:
    cmd = raw_json.get("command") or {}
    data = cmd.get("data") or {}
    raw_groups = data.get("groups") or []

    parsed_groups: Dict[str, Any] = {}
    gf = str(group_filter or "all").strip().lower()
    for g in raw_groups:
        gname = str(g.get("name") or "")
        key = "gemini" if "gemini" in gname.lower() else ("claude_gpt" if ("claude" in gname.lower() or "gpt" in gname.lower()) else gname.lower())
        if gf not in ("all", "") and gf != key:
            continue
        buckets_out: Dict[str, Any] = {}
        for b in g.get("buckets") or []:
            frac = float(b.get("remaining_fraction", 0.0))
            pct = round(max(0.0, min(100.0, frac * 100.0)), 1)
            win = str(b.get("window") or b.get("id") or "unknown")
            reset_iso = str(b.get("reset_time") or "")
            buckets_out[win] = {
                "id": b.get("id"),
                "name": b.get("name"),
                "remainingPercent": pct,
                "resetTime": reset_iso or None,
                "resetsIn": _format_reset_in(reset_iso) or None,
            }
        # Strategy strictly tracks the 5-hour bucket (fall back to weekly only if 5h is absent).
        b5 = buckets_out.get("5h")
        bw = buckets_out.get("weekly")
        eff_pct = b5["remainingPercent"] if b5 is not None else (bw["remainingPercent"] if bw is not None else 0.0)
        strat, rec = _strategy_for_pct(eff_pct)
        check_every, check_freq = _check_policy_for_pct(eff_pct)
        parsed_groups[key] = {
            "name": gname,
            "fiveHourPercent": b5["remainingPercent"] if b5 is not None else None,
            "weeklyPercent": bw["remainingPercent"] if bw is not None else None,
            "strategy": strat,
            "checkEveryAction": check_every,
            "checkFrequency": check_freq,
            "advice": rec,
            "buckets": buckets_out,
        }

    # Primary pacing signal: gemini group if present, else first available group
    primary = parsed_groups.get("gemini") or (next(iter(parsed_groups.values()), None))
    if primary is not None:
        overall_pct = primary["fiveHourPercent"] if primary["fiveHourPercent"] is not None else (primary["weeklyPercent"] or 0.0)
        overall_strategy = primary["strategy"]
        overall_check_every = primary["checkEveryAction"]
        overall_check_freq = primary["checkFrequency"]
        overall_advice = primary["advice"]
    else:
        overall_pct = 0.0
        overall_strategy, overall_advice = "unknown", "Не удалось распарсить квоты из agy usage --json."
        overall_check_every, overall_check_freq = False, "normal"

    return {
        "ok": bool(parsed_groups),
        "primaryGroup": "gemini" if "gemini" in parsed_groups else (next(iter(parsed_groups.keys()), None)),
        "window": "5h",
        "remainingPercent": overall_pct,
        "strategy": overall_strategy,
        "checkEveryAction": overall_check_every,
        "checkFrequency": overall_check_freq,
        "advice": overall_advice,
        "groups": parsed_groups,
    }


def _fetch_usage_json(force_refresh: bool = False, cache_ttl_s: float = 15.0) -> tuple[Dict[str, Any], bool]:
    now = time.monotonic()
    if not force_refresh and _LIMIT_CACHE["raw"] is not None:
        effective_ttl = cache_ttl_s
        try:
            cached_parsed = _parse_usage_payload(_LIMIT_CACHE["raw"])
            if cached_parsed.get("checkEveryAction"):
                effective_ttl = min(cache_ttl_s, 2.0)
        except Exception:
            pass
        if (now - _LIMIT_CACHE["ts"]) < effective_ttl:
            return _LIMIT_CACHE["raw"], True
    agy_exe = _find_agy_executable()
    kwargs: Dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 15,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run([agy_exe, "usage", "--json"], **kwargs)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:300]
        raise RuntimeError(f"agy usage --json exited with code {proc.returncode}: {err}")
    raw = json.loads((proc.stdout or "").strip())
    if not isinstance(raw, dict):
        raise RuntimeError("agy usage --json returned non-object JSON")
    _LIMIT_CACHE["ts"] = now
    _LIMIT_CACHE["raw"] = raw
    return raw, False


@mcp.tool(
    name="check-limit",
    description=(
        "РЕГУЛЯРНО ВЫЗЫВАЙ `check-limit`! Показывает оставшийся лимит аккаунта Antigravity "
        "(окно `5h` и справочно `weekly` для Gemini и Claude/GPT через официальный `agy usage --json`), "
        "стратегию строго по **5-часовому лимиту**, `checkEveryAction` и `checkFrequency`:\n"
        "- `quality` (>=10% 5h): работай максимально качественно (анализ, полные тесты, `tester`).\n"
        "- `economy` (5-9.9% 5h): экономно — батчируй вызовы, минимальные правки, доведи рабочую версию.\n"
        "- `minimal` (<5% 5h): НЕ вызывай `check-limit` дальше, срочно собери и сохрани рабочую версию ДО окончания 5-часового лимита!\n"
        "Частота проверок: при >15% — в начале сложной задачи, примерно каждые 10-15 шагов и перед субагентами / /swarm; "
        "при 5-15% (`checkEveryAction=true`) — ПОСЛЕ КАЖДОГО своего действия, чтобы оперативно менять режим; "
        "при <5% (`minimal`, `checkFrequency='stop'`) — прекращай проверки лимита."
    ),
)
def check_limit(
    group: Literal["all", "gemini", "claude_gpt"] = "all",
    force_refresh: bool = False,
) -> str:
    blocked = _check_tool_allowed("check-limit")
    if blocked is not None:
        return _dump(blocked)
    try:
        raw, cached = _fetch_usage_json(force_refresh=force_refresh)
        res = _parse_usage_payload(raw, group_filter=group)
        res["cached"] = cached
        return _dump(res)
    except Exception as exc:
        return _dump(
            {
                "ok": False,
                "error": str(exc),
                "strategy": "economy",
                "checkEveryAction": False,
                "checkFrequency": "normal",
                "advice": "Не удалось получить квоту через agy usage --json; продолжай аккуратно и экономь лишние шаги.",
            }
        )


def _real_windows_powershell() -> str:
    candidate = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    if Path(candidate).exists():
        return candidate
    return shutil.which("powershell.exe") or candidate


def _ps_quote(value: str) -> str:
    """Quote a value as a PowerShell 5.1 single-quoted literal, escaping ASCII and Unicode quote delimiters."""
    escaped = _PS_SINGLE_QUOTES_RE.sub(lambda m: m.group(0) * 2, str(value))
    return "'" + escaped + "'"


def _build_admin_ps_scripts(
    command: str,
    inner_path: Path,
    wrapper_path: Path,
    launcher_path: Path,
    stdout_path: Path,
    stderr_path: Path,
    code_path: Path,
    status_path: Path,
    real_ps: str,
) -> None:
    """Write UTF-8 BOM helper scripts for official ``Start-Process -Verb RunAs`` elevation."""
    inner_script = (
        "$utf8 = [System.Text.UTF8Encoding]::new($false)\r\n"
        "try { [Console]::InputEncoding = $utf8; [Console]::OutputEncoding = $utf8 } catch {}\r\n"
        "$OutputEncoding = $utf8\r\n"
        "$ErrorActionPreference = 'Continue'\r\n"
        "$global:LASTEXITCODE = 0\r\n"
        "$__agy_err_before = $Error.Count\r\n"
        "$__agy_ok = $true\r\n"
        "try {\r\n"
        f"{command}\r\n"
        "    $__agy_ok = $?\r\n"
        "} catch {\r\n"
        "    [Console]::Error.WriteLine([string]$_)\r\n"
        "    $__agy_ok = $false\r\n"
        "}\r\n"
        "if ($null -ne $global:LASTEXITCODE -and $global:LASTEXITCODE -ne 0) { exit [int]$global:LASTEXITCODE }\r\n"
        "if (-not $__agy_ok -or $Error.Count -gt $__agy_err_before) { exit 1 }\r\n"
        "exit 0\r\n"
    )
    wrapper_script = (
        "$utf8 = [System.Text.UTF8Encoding]::new($false)\r\n"
        "$psi = New-Object System.Diagnostics.ProcessStartInfo\r\n"
        f"$psi.FileName = {_ps_quote(real_ps)}\r\n"
        f"$psi.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"' + {_ps_quote(str(inner_path))} + '\"'\r\n"
        "$psi.UseShellExecute = $false\r\n"
        "$psi.CreateNoWindow = $true\r\n"
        "$psi.RedirectStandardOutput = $true\r\n"
        "$psi.RedirectStandardError = $true\r\n"
        "$psi.StandardOutputEncoding = $utf8\r\n"
        "$psi.StandardErrorEncoding = $utf8\r\n"
        "$proc = [System.Diagnostics.Process]::Start($psi)\r\n"
        "$outTask = $proc.StandardOutput.ReadToEndAsync()\r\n"
        "$errTask = $proc.StandardError.ReadToEndAsync()\r\n"
        "$proc.WaitForExit()\r\n"
        f"[System.IO.File]::WriteAllText({_ps_quote(str(stdout_path))}, $outTask.Result, $utf8)\r\n"
        f"[System.IO.File]::WriteAllText({_ps_quote(str(stderr_path))}, $errTask.Result, $utf8)\r\n"
        f"[System.IO.File]::WriteAllText({_ps_quote(str(code_path))}, [string]$proc.ExitCode, $utf8)\r\n"
        "exit $proc.ExitCode\r\n"
    )
    launcher_script = (
        "$utf8 = [System.Text.UTF8Encoding]::new($false)\r\n"
        "try { [Console]::OutputEncoding = $utf8 } catch {}\r\n"
        "try {\r\n"
        f"    $p = Start-Process -FilePath {_ps_quote(real_ps)} "
        f"-ArgumentList @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-WindowStyle','Hidden','-File',('\"' + {_ps_quote(str(wrapper_path))} + '\"')) "
        "-Verb RunAs -PassThru -Wait\r\n"
        "    if ($null -eq $p) {\r\n"
        f"        [System.IO.File]::WriteAllText({_ps_quote(str(status_path))}, 'cancelled', $utf8)\r\n"
        "        exit 1223\r\n"
        "    }\r\n"
        "    exit $p.ExitCode\r\n"
        "} catch {\r\n"
        "    $msg = [string]$_.Exception.Message\r\n"
        "    $nativeCode = $null\r\n"
        "    try { $nativeCode = $_.Exception.InnerException.NativeErrorCode } catch {}\r\n"
        "    if ($nativeCode -eq 1223 -or $msg -match '(?i)canceled by the user|cancelled by the user|операция была отменена пользователем') {\r\n"
        f"        [System.IO.File]::WriteAllText({_ps_quote(str(status_path))}, 'cancelled', $utf8)\r\n"
        "        exit 1223\r\n"
        "    }\r\n"
        f"    [System.IO.File]::WriteAllText({_ps_quote(str(status_path))}, $msg, $utf8)\r\n"
        "    exit 1\r\n"
        "}\r\n"
    )
    inner_path.write_text(inner_script, encoding="utf-8-sig")
    wrapper_path.write_text(wrapper_script, encoding="utf-8-sig")
    launcher_path.write_text(launcher_script, encoding="utf-8-sig")


def _restrict_dir_acl(path: Path) -> None:
    """Best-effort private ACL on temporary elevation staging directory (owner + SYSTEM + Admins)."""
    if sys.platform != "win32":
        return
    try:
        user = os.environ.get("USERNAME") or ""
        grants = ["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"]
        if user:
            grants.append(f"{user}:(OI)(CI)F")
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", *grants],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
    except Exception:
        pass


def _run_admin_command(command: str, reason: str = "", timeout_seconds: int = 60) -> Dict[str, Any]:
    """Execute a PowerShell command via documented Windows ``Start-Process -Verb RunAs`` UAC dialog."""
    import tempfile

    cmd = str(command or "").strip()
    if not cmd:
        return {"ok": False, "error": "command is required"}
    if sys.platform != "win32":
        return {"ok": False, "error": "pc_run_admin is only supported on Windows"}

    clamped = max(10, min(300, int(timeout_seconds)))
    real_ps = _real_windows_powershell()
    prefix = f"agy_admin_{uuid.uuid4().hex[:10]}_"
    tmp_dir = Path(tempfile.mkdtemp(prefix=prefix))
    _restrict_dir_acl(tmp_dir)
    inner_path = tmp_dir / f"{prefix}inner.ps1"
    wrapper_path = tmp_dir / f"{prefix}wrapper.ps1"
    launcher_path = tmp_dir / f"{prefix}launcher.ps1"
    stdout_path = tmp_dir / f"{prefix}out.txt"
    stderr_path = tmp_dir / f"{prefix}err.txt"
    code_path = tmp_dir / f"{prefix}code.txt"
    status_path = tmp_dir / f"{prefix}status.txt"
    timed_out = False

    try:
        _build_admin_ps_scripts(
            cmd,
            inner_path,
            wrapper_path,
            launcher_path,
            stdout_path,
            stderr_path,
            code_path,
            status_path,
            real_ps,
        )
        kwargs: Dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": clamped,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        }
        proc = subprocess.run(
            [real_ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(launcher_path)],
            **kwargs,
        )
        status_txt = status_path.read_text(encoding="utf-8", errors="replace").strip() if status_path.exists() else ""
        if proc.returncode == 1223 or status_txt == "cancelled":
            return {
                "ok": False,
                "cancelled": True,
                "reason": reason,
                "error": "Пользователь отменил запрос UAC.",
            }
        stdout = stdout_path.read_text(encoding="utf-8", errors="replace") if stdout_path.exists() else (proc.stdout or "")
        stderr = stderr_path.read_text(encoding="utf-8", errors="replace") if stderr_path.exists() else (proc.stderr or "")
        if code_path.exists():
            try:
                exit_code = int(code_path.read_text(encoding="utf-8", errors="replace").strip())
            except ValueError:
                exit_code = int(proc.returncode or 0)
        else:
            exit_code = int(proc.returncode or 0)
            if status_txt and not stderr:
                stderr = status_txt
        return {
            "ok": exit_code == 0,
            "exitCode": exit_code,
            "stdout": stdout.strip(),
            "stderr": stderr.strip(),
            "reason": reason,
        }
    except subprocess.TimeoutExpired:
        timed_out = True
        return {
            "ok": False,
            "timedOut": True,
            "reason": reason,
            "error": f"Превышено время ожидания ({clamped}с) — возможно, окно UAC осталось открытым.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "reason": reason,
            "error": str(exc),
        }
    finally:
        if not timed_out:
            shutil.rmtree(tmp_dir, ignore_errors=True)


@mcp.tool(
    description=(
        "Выполнить PowerShell-команду с правами администратора через штатный диалог Windows UAC "
        "(`Start-Process -Verb RunAs`). Используй вместо того, чтобы просить пользователя самому открывать "
        "PowerShell от администратора (`netsh`, службы, драйверы, системные папки, `HKLM`). "
        "НИКОГДА не обходи UAC! Перед вызовом всегда кратко объясни пользователю в `reason`, зачем нужны права админа, "
        "и не запускай разрушительные/непрошенные команды. При нажатии «Нет» вернёт `cancelled: true`."
    )
)
def pc_run_admin(command: str, reason: str = "", timeout_seconds: int = 60) -> str:
    blocked = _check_tool_allowed("pc_run_admin")
    if blocked is not None:
        return _dump(blocked)
    return _dump(_run_admin_command(command=command, reason=reason, timeout_seconds=timeout_seconds))


@mcp.tool(
    description=(
        "Прочитать дерево элементов интерфейса Windows UI Automation (кнопки, чекбоксы, поля ввода, вкладки) "
        "активного или указанного окна: точные имена, состояния Toggle/Value и координаты центров (cx, cy). "
        "Вызывай ПЕРЕД слепым кликом по скриншоту — быстрее, точнее и не тратит токены на картинки."
    )
)
def ui_tree(window_title: str = "", max_items: int = 60, interactive_only: bool = True) -> str:
    return _dump(_pc_call("ui_tree", {"window_title": window_title, "max_items": max_items, "interactive_only": interactive_only}))


@mcp.tool(
    description=(
        "Выполнить точное действие над элементом Windows UI Automation по имени, automation_id или control_type: "
        "click (Invoke/Select/Toggle + fallback клик), toggle, set_value, focus. Предпочтительнее слепых координат!"
    )
)
def ui_action(
    action: Literal["click", "toggle", "set_value", "focus"] = "click",
    name: str = "",
    automation_id: str = "",
    control_type: str = "",
    window_title: str = "",
    value: str = "",
) -> str:
    return _dump(
        _pc_call(
            "ui_action",
            {
                "action": action,
                "name": name,
                "automation_id": automation_id,
                "control_type": control_type,
                "window_title": window_title,
                "value": value,
            },
        )
    )


@mcp.tool(
    description=(
        "Локально (0 токенов LLM) дождаться визуального изменения всего экрана или области [x0,y0,x1,y1]: "
        "окончания загрузки, рендера, сборки, появления диалога или нового задания. "
        "Используй вместо многократного опроса скриншотами!"
    )
)
def screen_wait_change(
    region: Optional[list[int]] = None,
    threshold: float = 0.015,
    timeout_seconds: float = 15.0,
    poll_interval: float = 0.25,
) -> str:
    return _dump(
        _pc_call(
            "screen_wait_change",
            {
                "region": region,
                "threshold": threshold,
                "timeout_seconds": timeout_seconds,
                "poll_interval": poll_interval,
            },
        )
    )


@mcp.tool(
    description=(
        "Локальное распознавание текста с экрана или области [x0,y0,x1,y1] через встроенный Windows WinRT OCR "
        "(русский и английский, 0 токенов LLM). Возвращает полный текст и строки с координатами."
    )
)
def pc_ocr(region: Optional[list[int]] = None, language: str = "auto") -> str:
    return _dump(_pc_call("ocr", {"region": region, "language": language}))


@mcp.tool(
    description=(
        "Управление фоновыми процессами вне Job Object Windows: "
        "start_detached (сервер/демон не умрёт после команды), stop (по PID), status (PID и/или HTTP URL), "
        "wait_health (ждать готовности URL), tail_log (прочитать хвост лога)."
    )
)
def service_ctl(
    action: Literal["start_detached", "stop", "status", "wait_health", "tail_log"] = "status",
    command: str = "",
    cwd: str = "",
    pid: int = 0,
    url: str = "",
    log_path: str = "",
    lines: int = 40,
    timeout_seconds: float = 25.0,
) -> str:
    return _dump(
        _pc_call(
            "service_ctl",
            {
                "action": action,
                "command": command,
                "cwd": cwd,
                "pid": pid,
                "url": url,
                "log_path": log_path,
                "lines": lines,
                "timeout_seconds": timeout_seconds,
            },
        )
    )


@mcp.tool(
    description=(
        "Комплексная диагностика ПК за один вызов: CPU, RAM, GPU/VRAM, свободное место на дисках, "
        "топ процессов по памяти и занятые порты (8765, 7799, 5037 и др.)."
    )
)
def system_diag(include_ports: bool = True, top_n: int = 8) -> str:
    return _dump(_pc_call("system_diag", {"include_ports": include_ports, "top_n": top_n}))


@mcp.tool(
    description=(
        "Получить текущий контекст пользователя: заголовок/PID/координаты активного окна, "
        "тип и превью буфера обмена (url/path/text/empty), и 5 последних файлов из Downloads."
    )
)
def active_context() -> str:
    return _dump(_pc_call("active_context", {}))


@mcp.tool(
    description=(
        "Показать тихое нативное уведомление Windows Toast (без звука, 0 dB). "
        "Идеально для короткого статуса, когда пользователь сидит за ПК и не нужен ни звонок, ни озвучка."
    )
)
def pc_toast(title: str, message: str) -> str:
    return _dump(_pc_call("toast", {"title": title, "message": message}))


@mcp.tool(
    description=(
        "Озвучить короткую фразу выбранным оффлайн-голосом ПК (Silero v5 / Piper). "
        "НЕ злоупотребляй: вызывай ТОЛЬКО когда пользователь сам попросил сказать вслух "
        "или для редкой действительно важной короткой подсказки за ПК."
    )
)
def voice_speak(text: str, force: bool = False) -> str:
    return _dump(_pc_call("voice_speak", {"text": text, "force": force}))


@mcp.tool(
    description=(
        "Общая компактная память фактов и предпочтений для Antigravity, AgyQuickTask и AgyDive "
        "(data/shared_memory.json): set, get, search, list, delete."
    )
)
def shared_memory(
    action: Literal["set", "get", "search", "list", "delete"] = "list",
    key: str = "",
    value: str = "",
    tags: str = "",
    query: str = "",
) -> str:
    return _dump(_pc_call("shared_memory", {"action": action, "key": key, "value": value, "tags": tags, "query": query}))


@mcp.tool(
    description=(
        "Точка отката ПК перед рискованной серией действий: save (буфер обмена, расположение видимых окон и копии "
        "указанных файлов), restore (вернуть всё обратно), list, delete."
    )
)
def pc_checkpoint(
    action: Literal["save", "restore", "list", "delete"] = "list",
    name: str = "",
    paths: Optional[list[str]] = None,
    include_windows: bool = True,
    include_clipboard: bool = True,
) -> str:
    return _dump(
        _pc_call(
            "checkpoint",
            {
                "action": action,
                "name": name,
                "paths": paths,
                "include_windows": include_windows,
                "include_clipboard": include_clipboard,
            },
        )
    )


@mcp.tool(
    name="push_notify",
    description=(
        "Отправить push-уведомление по всем или выбранным каналам сразу: "
        "Windows Toast (pc), нативный Web Push в AgyHub (hub), Android-уведомление в AgyPhone (phone, с оффлайн-очередью), "
        "а также подключённые коннекторы Telegram и Discord (telegram, discord)."
    ),
)
def push_notify(
    message: str,
    title: str = "Project AGY",
    urgent: bool = False,
    channels: Optional[list[str]] = None,
    actor: str = "antigravity",
) -> str:
    return _dump(
        _pc_call(
            "push_notify",
            {
                "title": title,
                "message": message,
                "urgent": urgent,
                "channels": channels or ["all"],
                "actor": actor,
            },
        )
    )


@mcp.tool(
    name="check-processes",
    description=(
        "Проверить запущенные процессы Windows (read-only): фильтр по имени/команде (query), "
        "точному PID (pid) или владельцу слушающего TCP-порта (port, например 8765), сортировка "
        "(ram/cpu/name/pid), поиск зависших (responding=false) и дублирующихся python/node/electron процессов. "
        "Опционально include_cmdline=true (секреты автоматически редактируются)."
    ),
)
def check_processes(
    query: str = "",
    pid: int = 0,
    port: int = 0,
    sort_by: Literal["ram", "cpu", "name", "pid"] = "ram",
    limit: int = 25,
    include_cmdline: bool = False,
    detect_duplicates: bool = True,
) -> str:
    return _dump(
        _pc_call(
            "check_processes",
            {
                "query": query,
                "pid": pid,
                "port": port,
                "sort_by": sort_by,
                "limit": limit,
                "include_cmdline": include_cmdline,
                "detect_duplicates": detect_duplicates,
            },
        )
    )


@mcp.tool(
    description=(
        "Прочитать свежие ошибки и предупреждения из Журнала событий Windows (Application/System/Setup, read-only): "
        "краши программ, вылеты драйвера GPU, ошибки python/electron за последние N минут."
    )
)
def win_events(
    log_name: Literal["Application", "System", "Setup"] = "Application",
    minutes: int = 60,
    level: Literal["critical", "error", "warning", "all"] = "error",
    source: str = "",
    limit: int = 20,
) -> str:
    return _dump(_pc_call("win_events", {"log_name": log_name, "minutes": minutes, "level": level, "source": source, "limit": limit}))


@mcp.tool(
    description=(
        "Диагностика сети за 1 вызов (read-only): локальные IPv4, шлюзы, активные VPN-адаптеры, "
        "DNS-серверы и тест разрешения имени, прокси-переменные, слушающие порты и опциональная TCP-проверка host:port."
    )
)
def net_diag(host: str = "", port: int = 0, include_ports: bool = True) -> str:
    return _dump(_pc_call("net_diag", {"host": host, "port": port, "include_ports": include_ports}))


@mcp.tool(
    description=(
        "Хвост или локальное ожидание строки/regex в лог-файле (без поллинга со стороны модели): "
        "если pattern пуст или timeout_seconds=0 — сразу вернёт tail; иначе ждёт появления совпадения до timeout_seconds (макс. 120 с)."
    )
)
def log_watch(
    path: str,
    pattern: str = "",
    tail_lines: int = 40,
    timeout_seconds: float = 0.0,
    regex: bool = False,
) -> str:
    return _dump(_pc_call("log_watch", {"path": path, "pattern": pattern, "tail_lines": tail_lines, "timeout_seconds": timeout_seconds, "regex": regex}))


@mcp.tool(
    description=(
        "Локальная история буфера обмена (до 20 записей, автоматически пропускает токены/пароли): "
        "list, capture (сохранить текущий буфер), get, restore, search, clear."
    )
)
def clipboard_history(
    action: Literal["list", "capture", "get", "restore", "search", "clear"] = "list",
    index: int = 0,
    query: str = "",
) -> str:
    return _dump(_pc_call("clipboard_history", {"action": action, "index": index, "query": query}))


@mcp.tool(
    description=(
        "Управление питанием и экраном Windows: status (план питания, батарея, мониторы/Hz, яркость), "
        "set_plan (balanced/high/saver), keep_awake_on (не усыплять ПК на N минут при сборке/рендере), "
        "keep_awake_off, set_brightness (0..100, если дисплей поддерживает WMI)."
    )
)
def power_ctl(
    action: Literal["status", "set_plan", "keep_awake_on", "keep_awake_off", "set_brightness"] = "status",
    plan: str = "",
    brightness: int = -1,
    minutes: int = 0,
    keep_display: bool = False,
) -> str:
    return _dump(
        _pc_call(
            "power_ctl",
            {"action": action, "plan": plan, "brightness": brightness, "minutes": minutes, "keep_display": keep_display},
        )
    )


@mcp.tool(description="Список аудиоустройств Windows и переключение устройства вывода/микрофона по умолчанию (list, set_default).")
def audio_device_ctl(action: Literal["list", "set_default"] = "list", device_name: str = "", role: Literal["output", "input"] = "output") -> str:
    return _dump(_pc_call("audio_device_ctl", {"action": action, "device_name": device_name, "role": role}))


@mcp.tool(description="Аудит автозагрузки Windows (Run, Startup, LogonTask) и безопасное обратимое вкл/выкл через StartupApproved (list, enable, disable).")
def startup_audit(action: Literal["list", "enable", "disable"] = "list", name: str = "", scope: Literal["HKCU", "HKLM"] = "HKCU") -> str:
    return _dump(_pc_call("startup_audit", {"action": action, "name": name, "scope": scope}))


@mcp.tool(description="Read-only список устаревших программ на ПК через winget upgrade (без автообновления).")
def winget_check(limit: int = 25) -> str:
    return _dump(_pc_call("winget_check", {"limit": limit}))


@mcp.tool(description="Температура, загрузка, VRAM, кулер, питание GPU и топ VRAM-процессов (nvidia-smi / WMI).")
def gpu_sensors() -> str:
    return _dump(_pc_call("gpu_sensors", {}))


@mcp.tool(description="Раскладка и перенос окон между мониторами: left, right, top, bottom, center, maximize на монитор N.")
def window_snap(layout: Literal["left", "right", "top", "bottom", "center", "maximize"] = "left", title: str = "", monitor: int = 0) -> str:
    return _dump(_pc_call("window_snap", {"layout": layout, "title": title, "monitor": monitor}))


@mcp.tool(description="Архивы: list, create (zip) и безопасный extract (zip, защита от zip-slip).")
def archive_helper(action: Literal["list", "create", "extract"] = "list", archive_path: str = "", target_path: str = "") -> str:
    return _dump(_pc_call("archive_helper", {"action": action, "archive_path": archive_path, "target_path": target_path}))


@mcp.tool(description="Генерация QR-кода в PNG (generate) или чтение QR с картинки (decode).")
def qr_tool(action: Literal["generate", "decode"] = "generate", data: str = "", image_path: str = "", output_path: str = "") -> str:
    return _dump(_pc_call("qr_tool", {"action": action, "data": data, "image_path": image_path, "output_path": output_path}))


@mcp.tool(description="Сравнение двух файлов (unified diff) или двух папок (SHA-256 сводка: same/onlyA/onlyB/different).")
def diff_preview(path_a: str, path_b: str, max_lines: int = 120) -> str:
    return _dump(_pc_call("diff_preview", {"path_a": path_a, "path_b": path_b, "max_lines": max_lines}))


@mcp.tool(description="Список подключённых USB, Bluetooth, камер, аудио и Android-устройств (read-only).")
def usb_devices(filter_class: str = "") -> str:
    return _dump(_pc_call("usb_devices", {"filter_class": filter_class}))


@mcp.tool(description="Android ADB-помощник: devices, info (модель/Android/батарея), screenshot, install (APK), logcat (ошибки).")
def adb_quick(action: Literal["devices", "info", "screenshot", "install", "logcat"] = "devices", apk_path: str = "", output_path: str = "", log_filter: str = "", serial: str = "") -> str:
    return _dump(_pc_call("adb_quick", {"action": action, "apk_path": apk_path, "output_path": output_path, "log_filter": log_filter, "serial": serial}))


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
