"""Modular toggleable system prompt builder for Antigravity (Project AGY).

Splits Antigravity's Project AGY instructions into clean independent sections
that can be toggled on/off, edited per section, extended with custom text,
and optionally synced inside safe HTML comment markers in ``GEMINI.md``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any


def _parse_bool(value: Any, default: bool = True) -> bool:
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

MARKER_START = "<!-- PROJECT_AGY_PROMPT_START -->"
MARKER_END = "<!-- PROJECT_AGY_PROMPT_END -->"

PROMPT_SECTIONS: list[dict[str, Any]] = [
    {
        "id": "mcp_awareness",
        "title_ru": "Знание о MCP-сервере Project AGY",
        "title_en": "MCP Server Awareness",
        "desc_ru": "Роли Antigravity / Nevada / AgyDive / AgyPhone, наличие 52 инструментов и честная атрибуция.",
        "desc_en": "Roles of Antigravity / Nevada / AgyDive / AgyPhone, awareness of all 52 tools, and actor attribution.",
        "default_enabled": True,
        "text": (
            "## Единая система Project AGY (MCP-сервер `project-agy`, 52 инструмента)\n"
            "Ты работаешь вместе с локальной системой **Project AGY** (`Antigravity` + `Nevada` / `AgyQuickTask` + `AgyDive` + `AgyPhone` + `AgyScout`).\n"
            "- Быстрые системные команды и голосовые сценарии → `nevada_command(text, silent=...)`.\n"
            "- Проверка живого UI во время разработки и смена настроек без CLI → `tester(action=\"run\", goal=\"...\")`.\n"
            "- Визуальное управление экраном по просьбе пользователя → `agydive_task(goal, mode=\"auto\"|\"guide\", silent=...)`.\n"
            "- Код, файлы, сложный анализ, ревью → сам `Antigravity` (или `pc_*` инструменты).\n"
            "- Всегда явно называй, кто выполнил действие (`Antigravity` / `Nevada` / `AgyDive` / `AgyDive (tester)`)."
        ),
    },
    {
        "id": "mcp_proactive",
        "title_ru": "Активное использование MCP-инструментов",
        "title_en": "Proactive MCP Tool Pressure",
        "desc_ru": "Побуждает использовать ui_tree/ui_action, pc_ocr, screen_wait_change, service_ctl, system_diag, active_context, shared_memory, pc_checkpoint, pc_toast вместо просьб «сделай руками».",
        "desc_en": "Pushes the model to actively use UIA, OCR, screen wait, service_ctl, diagnostics, memory, checkpoints, and toasts instead of deflecting.",
        "default_enabled": True,
        "text": (
            "## Расширенные MCP-инструменты — ИСПОЛЬЗУЙ ПРОАКТИВНО!\n"
            "**Золотое правило:** перед тем как гадать, просить пользователя проверить глазами, делать опрос скриншотами или писать «нажмите / запустите сами» — **открой подходящий MCP-инструмент и сделай сам!**\n"
            "- **`ui_tree` + `ui_action`** (Windows UI Automation): перед кликом «на глаз» по скриншоту сначала читай точное дерево элементов и жми/переключай/вводи через `ui_action` (0 токенов на картинки, максимальная точность). К скриншотам и `tester`/`agydive_task` переходи, если у программы нет UIA (игры, канвас).\n"
            "- **`screen_wait_change` + `pc_ocr`**: жди изменения экрана/области локально через `screen_wait_change` вместо опроса скриншотами; текст ошибок и диалогов читай бесплатно через Windows OCR `pc_ocr` (`ru` + `en-GB`).\n"
            "- **`service_ctl`**: отвязанный запуск (`start_detached`), остановка (`stop`), проверка (`status` / `wait_health`) и хвост лога (`tail_log`).\n"
            "- **`system_diag`**: вызывай при тормозах, перед тяжёлыми сборками или проверке портов (`8765`, `7799`, `5037`).\n"
            "- **`active_context`**: вызывай в начале контекстных задач («исправь это», «что я скачал?»).\n"
            "- **`pc_toast`**: тихое Windows Toast уведомление (0 dB), когда пользователь за ПК.\n"
            "- **`shared_memory`**: общая память фактов и предпочтений (`set` / `get` / `search` / `list` / `delete`) — **проверяй её перед вопросами пользователю и сохраняй важные решения!**\n"
            "- **`pc_checkpoint`**: сохраняй точку отката (`save` / `restore`) перед рискованной серией действий.\n"
            "- **`push_notify` + `check-processes`**: отправка push-уведомлений (PC toast / AgyHub / телефон) и инспекция процессов (CPU/RAM/PID/порт/дубли/зависания).\n"
            "- **`win_events` + `net_diag` + `log_watch`**: журнал событий Windows (`Application`/`System`), диагностика сети (IP, VPN, DNS, TCP, порты) и хвост/ожидание строк в логах без опроса.\n"
            "- **`clipboard_history` + `power_ctl`**: история буфера (с фильтром секретов) и питание/мониторы/яркость/keep-awake.\n"
            "- **`audio_device_ctl` + `startup_audit` + `winget_check` + `gpu_sensors`**: устройства звука, аудит/отключение автозагрузки, устаревшие программы `winget`, датчики GPU/VRAM.\n"
            "- **`window_snap` + `archive_helper` + `qr_tool` + `diff_preview` + `usb_devices` + `adb_quick`**: раскладка окон по мониторам, ZIP-архивы (`create`/`extract` с защитой от zip-slip, `list` для ZIP/tar), QR-генерация/чтение (`bridge.qr`), diff файлов и папок, USB/Bluetooth-периферия, быстрый Android ADB (`devices`/`info`/`screenshot`/`install`/`logcat`)."
        ),
    },
    {
        "id": "tester_push",
        "title_ru": "Обязательные UI-проверки через tester",
        "title_en": "Live UI Verification with tester",
        "desc_ru": "Требует проверять живые окна, веб-UI, лаунчеры и настройки без CLI через тихий AgyDive (tester).",
        "desc_en": "Requires verifying GUIs, web UIs, launchers, and non-CLI settings with silent AgyDive (tester).",
        "default_enabled": True,
        "text": (
            "## Активное тестирование через `tester` (НЕ ограничивайся только юнит-тестами!)\n"
            "Инструмент `tester` запускает тихий режим **AgyDive** (`ANTIGRAVITY → TESTER (AGYDIVE)`, `silent=true` по умолчанию).\n"
            "- После любой правки GUI, окна, оверлея, трея, лаунчера, инсталлера, веб-UI или горячих клавиш — проверь живой интерфейс и поведение на экране через `tester(action=\"run\", goal=\"...\")`.\n"
            "- Для переключения/проверки настроек Windows, браузера, IDE или программы без CLI — вызывай `tester`, не проси пользователя нажимать самому.\n"
            "- Рабочий цикл: `tester(action=\"run\", goal=\"...\", keep_open=true, silent=true)` → проверь `screenshot_path` через `read_file` → при запросе безопасности ответь `tester(action=\"answer\", answer=\"да\"|\"нет\")` → в конце `tester(action=\"stop\")`."
        ),
    },
    {
        "id": "calls_policy",
        "title_ru": "Политика звонков через AgyPhone",
        "title_en": "Phone Call Policy (AgyPhone)",
        "desc_ru": "Разрешает и поощряет проактивные звонки, фоновые задачи с перезвоном, отложенные звонки и очередь при оффлайне.",
        "desc_en": "Encourages proactive calls, background callbacks, scheduled calls, and offline queueing.",
        "default_enabled": True,
        "text": (
            "## Главное правило звонков: НЕ СТЕСНЯЙСЯ ЗВОНИТЬ!\n"
            "1. **`phone_call(reason, opening_message, continue_conversation=true, queue_if_offline=true)`** — срочное решение, подтверждение, блокировка или просьба обсудить голосом. Всегда передавай `continue_conversation=true`, чтобы звонок не упал по таймауту MCP.\n"
            "2. **`phone_background_task(task, reason, call_when_done=true)`** — **НИКОГДА не обещай перезвонить позже без вызова этого инструмента!**\n"
            "3. **`phone_schedule_call(delay_seconds, reason, opening_message)`** — если пользователь просил позвонить через время.\n"
            "4. **`phone_message(text, urgent=...)`** — короткий статус, ссылка или отчёт «готово».\n"
            "5. **`phone_ask(question, timeout_seconds=180)`** — несрочный вопрос с ответом из шторки уведомлений.\n"
            "6. Если телефон оффлайн (`phone_status()` → `online: false`), передавай `queue_if_offline=true` и продублируй суть в `phone_message`."
        ),
    },
    {
        "id": "limit_control",
        "title_ru": "Контроль лимитов через check-limit",
        "title_en": "Quota Monitoring (check-limit)",
        "desc_ru": "Регулярная проверка остатка 5h лимита, после 15% — после каждого действия, ниже 5% — стоп проверок.",
        "desc_en": "Checks 5h quota regularly; every action between 5–15%; stops checking below 5%.",
        "default_enabled": True,
        "text": (
            "## Регулярный контроль лимита через `check-limit`\n"
            "- **При `> 15%` 5h (`normal`):** проверяй в начале сложной задачи, каждые **10–15 вызовов инструментов** и перед запуском субагентов, `/swarm` или тяжёлой пересборки.\n"
            "- **При `5–15%` 5h (`after_every_action`):** проверяй `check-limit()` **после КАЖДОГО своего действия**, чтобы оперативно переключаться `quality` → `economy` → `minimal`.\n"
            "- **При `< 5%` 5h (`minimal`, `stop`):** **НЕ вызывай `check-limit()`** — не трать остаток, сразу собери и сохрани рабочую версию с минимумом правок!"
        ),
    },
    {
        "id": "admin_no_deflect",
        "title_ru": "Права администратора через pc_run_admin",
        "title_en": "Admin Commands via pc_run_admin",
        "desc_ru": "Вызов штатного UAC вместо просьбы «откройте PowerShell от админа», с жёстким запретом обхода безопасности.",
        "desc_en": "Uses standard UAC prompt via pc_run_admin instead of asking the user to open an elevated shell; no security bypasses.",
        "default_enabled": True,
        "text": (
            "## Не отправляй пользователя делать руками!\n"
            "- Нужны права администратора (`netsh`, службы, драйверы, системные папки, реестр `HKLM`) → **вызывай `pc_run_admin(command, reason=...)`** (Windows покажет штатный UAC «Да/Нет», после подтверждения команда выполнится и вернёт вывод).\n"
            "- **Никогда не обходи UAC**, пароли, платежи и CAPTCHA; необратимые опасные действия — только с согласия пользователя (`reason` / чат / `phone_call`)."
        ),
    },
    {
        "id": "voice_speak_caution",
        "title_ru": "Ограничение на voice_speak",
        "title_en": "Caution for voice_speak",
        "desc_ru": "Не даёт нейронке спамить озвучкой на колонках без явной просьбы пользователя.",
        "desc_en": "Prevents unsolicited speaker TTS unless explicitly requested or genuinely helpful.",
        "default_enabled": True,
        "text": (
            "## Озвучка `voice_speak` (СТРОГО ПО НЕОБХОДИМОСТИ!)\n"
            "НЕ злоупотребляй озвучкой! Вызывай `voice_speak` **только** когда пользователь сам попросил сказать что-то вслух или для редкой короткой важной подсказки, когда он точно за ПК."
        ),
    },
]

SECTION_IDS: tuple[str, ...] = tuple(s["id"] for s in PROMPT_SECTIONS)
SECTION_MAP: dict[str, dict[str, Any]] = {s["id"]: s for s in PROMPT_SECTIONS}
DEFAULT_PROMPT_MODULES: dict[str, bool] = {s["id"]: bool(s["default_enabled"]) for s in PROMPT_SECTIONS}

VOICE_CALL_HEADER = (
    "[ГОЛОСОВОЙ ЗВОНОК С ТЕЛЕФОНА ПОЛЬЗОВАТЕЛЯ (Project AGY)] "
    "Отвечай естественно, живо и кратко, как по телефону (1–3 коротких предложения, без маркдауна и блоков кода). "
    "НИКОГДА не выдумывай, что действие выполнено, если инструмент его не подтвердил."
)

CHAT_HEADER = (
    "[СООБЩЕНИЕ С ТЕЛЕФОНА / ПАНЕЛИ (Project AGY)] "
    "Отвечай понятно, честно и лаконично."
)


def default_gemini_md_path() -> Path:
    return Path.home() / ".gemini" / "config" / "GEMINI.md"


def normalize_prompt_modules(raw: Any) -> dict[str, bool]:
    out = dict(DEFAULT_PROMPT_MODULES)
    if isinstance(raw, dict):
        for sid in SECTION_IDS:
            if sid in raw:
                out[sid] = _parse_bool(raw[sid], out[sid])
    return out


def normalize_section_texts(raw: Any) -> dict[str, str]:
    """Return only non-empty user overrides that differ from built-in defaults."""
    out: dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for sid in SECTION_IDS:
        val = raw.get(sid)
        if not isinstance(val, str):
            continue
        cleaned = val.strip()
        default_text = str(SECTION_MAP[sid]["text"]).strip()
        if cleaned and cleaned != default_text:
            out[sid] = cleaned
    return out


def _section_blocked_reason(
    sid: str,
    enabled_modules: dict[str, bool] | None,
    disabled_mcp_tools: list[str] | set[str] | None,
) -> str:
    """Return non-empty reason if a prompt section contradicts disabled modules/tools."""
    mods = enabled_modules or {}
    dis = {str(x).strip() for x in (disabled_mcp_tools or ()) if str(x).strip()}
    if sid == "tester_push":
        if mods.get("agyDive") is False:
            return "module agyDive disabled"
        if "tester" in dis:
            return "tool tester disabled"
    elif sid == "calls_policy":
        if mods.get("agyPhone") is False:
            return "module agyPhone disabled"
        if "phone_call" in dis:
            return "tool phone_call disabled"
    elif sid == "limit_control" and "check-limit" in dis:
        return "tool check-limit disabled"
    elif sid == "admin_no_deflect" and "pc_run_admin" in dis:
        return "tool pc_run_admin disabled"
    elif sid == "voice_speak_caution" and ("voice_speak" in dis or mods.get("agyQuickTask") is False):
        return "tool voice_speak or module agyQuickTask disabled"
    return ""


def get_sections_payload(
    *,
    prompt_modules: dict[str, bool] | None = None,
    section_texts: dict[str, str] | None = None,
    enabled_modules: dict[str, bool] | None = None,
    disabled_mcp_tools: list[str] | set[str] | None = None,
) -> list[dict[str, Any]]:
    mods = normalize_prompt_modules(prompt_modules)
    overrides = normalize_section_texts(section_texts)
    result: list[dict[str, Any]] = []
    for sec in PROMPT_SECTIONS:
        sid = sec["id"]
        is_custom = sid in overrides
        blocked = _section_blocked_reason(sid, enabled_modules, disabled_mcp_tools)
        result.append(
            {
                "id": sid,
                "titleRu": sec["title_ru"],
                "titleEn": sec["title_en"],
                "descRu": sec["desc_ru"],
                "descEn": sec["desc_en"],
                "enabled": mods.get(sid, True),
                "effectiveEnabled": bool(mods.get(sid, True)) and not blocked,
                "blockedReason": blocked,
                "defaultText": sec["text"],
                "text": overrides[sid] if is_custom else sec["text"],
                "isCustomized": is_custom,
            }
        )
    return result


def assemble_prompt(
    *,
    enabled: bool = True,
    modules: dict[str, bool] | None = None,
    section_texts: dict[str, str] | None = None,
    custom_text: str = "",
    enabled_modules: dict[str, bool] | None = None,
    disabled_mcp_tools: list[str] | set[str] | None = None,
) -> str:
    """Assemble active prompt sections + optional custom text into clean Markdown.

    When ``enabled_modules`` or ``disabled_mcp_tools`` are provided, any prompt
    section whose underlying module/tool is disabled is automatically suppressed
    and a concise list of disabled modules/tools is appended so the model never
    wastes calls on disabled tools.
    """
    if not enabled:
        return ""
    mods = normalize_prompt_modules(modules)
    overrides = normalize_section_texts(section_texts)
    parts: list[str] = []
    for sec in PROMPT_SECTIONS:
        sid = sec["id"]
        if not mods.get(sid, True):
            continue
        if _section_blocked_reason(sid, enabled_modules, disabled_mcp_tools):
            continue
        body = (overrides.get(sid) or sec["text"]).strip()
        if body:
            parts.append(body)

    off_mods = sorted(k for k, v in (enabled_modules or {}).items() if v is False)
    off_tools = sorted({str(x).strip() for x in (disabled_mcp_tools or ()) if str(x).strip()})
    if off_mods or off_tools:
        lines = ["## Сейчас отключено в AgyHub → Модули (НЕ вызывай!)"]
        if off_mods:
            lines.append(f"- Отключённые модули: {', '.join(f'`{m}`' for m in off_mods)}.")
        if off_tools:
            lines.append(f"- Отключённые MCP-инструменты ({len(off_tools)} шт.): {', '.join(f'`{t}`' for t in off_tools)}.")
        parts.append("\n".join(lines))

    extra = str(custom_text or "").strip()
    if extra:
        parts.append("## Дополнительные инструкции пользователя\n" + extra)
    if not parts:
        return ""
    header = "# Системный промпт Project AGY для Antigravity\n"
    return header + "\n\n".join(parts)


def build_runner_prefix(
    *,
    enabled: bool = True,
    modules: dict[str, bool] | None = None,
    section_texts: dict[str, str] | None = None,
    custom_text: str = "",
    enabled_modules: dict[str, bool] | None = None,
    disabled_mcp_tools: list[str] | set[str] | None = None,
    is_voice_call: bool = False,
    lang: str = "ru",
) -> str:
    """Build compact runner prompt prefix for ``bridge/agy_runner.py``."""
    head = VOICE_CALL_HEADER if is_voice_call else CHAT_HEADER
    if str(lang or "ru").strip().lower().startswith("en"):
        head += (
            " Default reply language is English (matching the UI setting), but do NOT lock replies to English — "
            "if the user writes/speaks in another language or asks for another language, reply in that language."
        )
    body = assemble_prompt(
        enabled=enabled,
        modules=modules,
        section_texts=section_texts,
        custom_text=custom_text,
        enabled_modules=enabled_modules,
        disabled_mcp_tools=disabled_mcp_tools,
    )
    if not body:
        return head
    return f"{head}\n\n{body}"


def load_prompt_from_config(config_path: str | Path | None = None) -> tuple[bool, str]:
    """Read modular prompt settings from ``data/config.json`` (safe standalone helper)."""
    candidates: list[Path] = []
    if config_path:
        candidates.append(Path(config_path))
    env_cfg = os.environ.get("PROJECT_AGY_CONFIG", "").strip()
    if env_cfg:
        candidates.append(Path(env_cfg))
    candidates.append(Path(__file__).resolve().parent.parent / "data" / "config.json")

    raw: dict[str, Any] = {}
    for path in candidates:
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    raw = loaded
                    break
            except Exception:
                continue

    enabled = _parse_bool(raw.get("promptEnabled", True), True) if "promptEnabled" in raw else True
    mods = normalize_prompt_modules(raw.get("promptModules"))
    overrides = normalize_section_texts(raw.get("promptSectionTexts"))
    custom = str(raw.get("promptCustomText") or "").strip()
    enabled_modules = raw.get("modules") if isinstance(raw.get("modules"), dict) else None
    disabled_tools = raw.get("disabledMcpTools") if isinstance(raw.get("disabledMcpTools"), list) else None
    assembled = assemble_prompt(
        enabled=enabled,
        modules=mods,
        section_texts=overrides,
        custom_text=custom,
        enabled_modules=enabled_modules,
        disabled_mcp_tools=disabled_tools,
    )
    return enabled, assembled


def sync_to_gemini_md(
    target_path: str | Path | None,
    prompt_text: str,
) -> dict[str, Any]:
    """Safely insert/replace Project AGY prompt block inside ``GEMINI.md``.

    Uses ``<!-- PROJECT_AGY_PROMPT_START -->`` / ``<!-- PROJECT_AGY_PROMPT_END -->``
    markers so user-authored rules outside the block are always preserved.
    """
    path = Path(target_path) if target_path else default_gemini_md_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean_body = str(prompt_text or "").strip()
    block = (
        f"{MARKER_START}\n{clean_body}\n{MARKER_END}"
        if clean_body
        else f"{MARKER_START}\n{MARKER_END}"
    )

    backup_path = ""
    if path.exists():
        existing = path.read_text(encoding="utf-8-sig")
        s_idx = existing.find(MARKER_START)
        e_pos = existing.find(MARKER_END, s_idx + len(MARKER_START)) if s_idx != -1 else -1
        if s_idx != -1 and e_pos != -1:
            e_idx = e_pos + len(MARKER_END)
            updated = existing[:s_idx].rstrip() + ("\n\n" if s_idx > 0 and existing[:s_idx].strip() else "")
            updated += block
            tail = existing[e_idx:].lstrip()
            if tail:
                updated += "\n\n" + tail
            updated = updated.rstrip() + "\n"
        else:
            bak = path.with_suffix(path.suffix + ".bak")
            if not bak.exists():
                shutil.copy2(path, bak)
                backup_path = str(bak)
            stripped = existing.lstrip()
            if stripped.startswith("# Правило звонков и делегирования Project AGY") or stripped.startswith("# Системный промпт Project AGY"):
                updated = block + "\n"
            else:
                updated = (existing.rstrip() + "\n\n" if existing.strip() else "") + block + "\n"
    else:
        updated = block + "\n"

    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(updated)
            fh.flush()
            os.fsync(fh.fileno())
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.025 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return {
        "ok": True,
        "path": str(path),
        "bytes": len(updated.encode("utf-8")),
        "backupPath": backup_path,
        "enabled": bool(clean_body),
    }


__all__ = [
    "DEFAULT_PROMPT_MODULES",
    "MARKER_END",
    "MARKER_START",
    "PROMPT_SECTIONS",
    "SECTION_IDS",
    "SECTION_MAP",
    "assemble_prompt",
    "build_runner_prefix",
    "default_gemini_md_path",
    "get_sections_payload",
    "load_prompt_from_config",
    "normalize_prompt_modules",
    "normalize_section_texts",
    "sync_to_gemini_md",
]
