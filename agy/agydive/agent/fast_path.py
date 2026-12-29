"""Zero-LLM deterministic local fast path (<35 ms) for unambiguous Windows commands.

Handles instant stop/cancel, volume/media, desktop folders/shortcuts (via `engine`),
known app launches, and simple window actions while respecting `SafetyGate`.
Ambiguous, contextual, or multi-clause commands return `handled=False` so they fall
through cleanly to the LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Any, Callable

from ..engine import (
    clear_last_input_error,
    get_foreground_window as engine_get_foreground_window,
    hotkey as engine_hotkey,
    last_input_error,
    open_path_verified as engine_open_path_verified,
    resolve_desktop_item as engine_resolve_desktop_item,
    window_action as engine_window_action,
)

from .dsl import parse_dsl_line
from .safety import SafetyGate

try:
    from _ctypes import COMError as _COMError  # type: ignore[import-not-found]
    _FAST_PATH_ERRORS: tuple[type[BaseException], ...] = (OSError, RuntimeError, _COMError)
except Exception:
    _FAST_PATH_ERRORS = (OSError, RuntimeError)

# Stop/cancel phrases (including repeated STT variants like "стоп-стоп-сторон" / "стоп стоп!")
_STOP_RE = re.compile(
    r"^\s*(?:"
    r"(?:так[\s,]+)?(?:вс[её][\s,.!]+)?(?:стоп(?:[\s\-]+(?:стоп|сторон|хватит))*)"
    r"|хватит|отмена|отмени|стой|остановись|останови|прекрати|пауза"
    r"|stop(?:\s+stop)*|cancel|halt|abort|pause"
    r")\s*[.!]*\s*$",
    re.IGNORECASE,
)

# Phrases that refer to visual/spatial context or chain multiple actions -> send to LLM
_CONTEXT_OR_MULTI_RE = re.compile(
    r"(?:\bэт[уоиа]\b|\bэтот\b|\bэтой\b|\bсюда\b|\bтуда\b|\bздесь\b|\bтут\b|\bтам\b"
    r"|\bправее\b|\bлевее\b|\bвыше\b|\bниже\b|\bпобольше\b|\bпоменьше\b"
    r"|\bв\s+н[её]м\b|\bв\s+ней\b|\bе[её]\b|\bего\b|\bих\b"
    r"|\bи\s+перейд|\bи\s+найд|\bи\s+нажм|\bи\s+напиш|\bпотом\b|\bзатем\b"
    r"|\bгде\b|\bпокажи\b|\bкак\b|\bчто\b|\bпочему\b|\bнайд|\byoutube\b|\bютуб\b)",
    re.IGNORECASE,
)

# Volume / media regexes
_VOL_MUTE_RE = re.compile(r"^\s*(?:(?:выключи|отключи|убери)\s+звук|без\s+звука|мут|mute)\s*[.!]*$", re.I)
_VOL_UNMUTE_RE = re.compile(r"^\s*(?:(?:включи|верни)\s+звук|размут|unmute)\s*[.!]*$", re.I)
_VOL_SET_RE = re.compile(r"^\s*(?:поставь\s+|сделай\s+)?громкость\s+(?:на\s+)?(\d{1,3})\s*%?\s*[.!]*$", re.I)
_VOL_REL_RE = re.compile(
    r"^\s*(?:сделай\s+)?(потише|тише|убавь(?:\s+звук)?|погромче|громче|прибавь(?:\s+звук)?)"
    r"(?:\s+на\s+(\d{1,3})\s*(?:%|процент\w*)?)?\s*[.!]*$",
    re.I,
)
_MEDIA_NEXT_RE = re.compile(r"^\s*(?:следующий\s+трек|next\s+track|дальше\s+трек)\s*[.!]*$", re.I)
_MEDIA_PREV_RE = re.compile(r"^\s*(?:предыдущий\s+трек|prev(?:ious)?\s+track)\s*[.!]*$", re.I)
_MEDIA_PP_RE = re.compile(r"^\s*(?:плей[\s/]*пауза|play[\s/]*pause)\s*[.!]*$", re.I)

# Simple window actions
_WIN_DESKTOP_RE = re.compile(
    r"^\s*(?:(?:сверни|свернуть|скрой|скрыть|вскрой|спрячь|спрятать|убери|убрать)\s+(?:вс[её]|все\s+окна|все)"
    r"|скорей\s+(?:вс[её]|все\s+окна)"
    r"|покажи\s+рабочий\s+стол|на\s+рабочий\s+стол|рабочий\s+стол)\s*[.!]*$",
    re.I,
)
_WIN_MAX_RE = re.compile(r"^\s*(?:разверни(?:\s+окно|\s+на\s+весь\s+экран)?|на\s+весь\s+экран|maximize)\s*[.!]*$", re.I)
_WIN_MIN_RE = re.compile(r"^\s*(?:сверни\s+(?:это\s+)?окно|minimize)\s*[.!]*$", re.I)
_WIN_CLOSE_RE = re.compile(r"^\s*(?:закрой\s+окно|close\s+window)\s*[.!]*$", re.I)

# Open / launch intent
_OPEN_RE = re.compile(
    r"^\s*(?:открой|открыть|запусти|запустить|open|launch)\s+(.+?)\s*[.!]*$",
    re.IGNORECASE,
)

# Known Windows app aliases (Russian STT variants included!)
_APP_ALIASES: dict[str, tuple[str, str, str]] = {
    "проводник": ("explorer.exe", "", "Проводник"),
    "explorer": ("explorer.exe", "", "Проводник"),
    "paint": ("mspaint.exe", "", "Paint"),
    "mspaint": ("mspaint.exe", "", "Paint"),
    "mspaint.exe": ("mspaint.exe", "", "Paint"),
    "паинт": ("mspaint.exe", "", "Paint"),
    "пейнт": ("mspaint.exe", "", "Paint"),
    "пэйнт": ("mspaint.exe", "", "Paint"),
    "пейт": ("mspaint.exe", "", "Paint"),
    "рисовалка": ("mspaint.exe", "", "Paint"),
    "блокнот": ("notepad.exe", "", "Блокнот"),
    "notepad": ("notepad.exe", "", "Блокнот"),
    "калькулятор": ("calc.exe", "", "Калькулятор"),
    "calc": ("calc.exe", "", "Калькулятор"),
    "диспетчер": ("taskmgr.exe", "", "Диспетчер задач"),
    "диспетчер задач": ("taskmgr.exe", "", "Диспетчер задач"),
    "task manager": ("taskmgr.exe", "", "Диспетчер задач"),
    "настройки": ("ms-settings:", "", "Настройки"),
    "параметры": ("ms-settings:", "", "Параметры"),
    "settings": ("ms-settings:", "", "Настройки"),
    "chrome": ("chrome.exe", "", "Chrome"),
    "хром": ("chrome.exe", "", "Chrome"),
    "браузер": ("chrome.exe", "", "Браузер"),
    "загрузки": ("explorer.exe", "shell:Downloads", "Загрузки"),
    "downloads": ("explorer.exe", "shell:Downloads", "Загрузки"),
    "документы": ("explorer.exe", "shell:Personal", "Документы"),
    "documents": ("explorer.exe", "shell:Personal", "Документы"),
}

_STRIP_OPEN_PREFIX_RE = re.compile(r"^(?:папку|папка|каталог|ярлык|приложение|программу|folder|app)\s+", re.I)
_STRIP_DESKTOP_SUFFIX_RE = re.compile(r"\s+(?:на|с)\s+рабоч(?:ем|его)\s+стол[еа]?\s*$", re.I)
_LEADIN_FILLER_RE = re.compile(
    r"^\s*(?:хорошо|ладно|окей|ок|так|ну|давай|теперь|а\s+теперь|пожалуйста|можешь)[\s,!.:]+",
    re.IGNORECASE,
)


def _strip_leadin_fillers(text: str) -> str:
    cur = (text or "").strip()
    for _ in range(4):
        nxt = _LEADIN_FILLER_RE.sub("", cur, count=1).strip()
        if nxt == cur or not nxt:
            break
        cur = nxt
    return cur


@dataclass(frozen=True)
class FastPathResult:
    """Outcome of attempting the deterministic local fast path."""

    handled: bool
    kind: str = ""
    say: str = ""
    chip: str = "FAST"
    latency_ms: float = 0.0
    is_stop: bool = False
    blocked_reason: str = ""
    needs_confirm: bool = False
    confirm_action: Any = None
    confirm_risk: str = "medium"
    action_summary: str = ""


def is_stop_command(text: str) -> bool:
    """Return True for unambiguous stop/cancel phrases (incl. repeated STT variants)."""
    return bool(_STOP_RE.match((text or "").strip()))


def _clean_open_target(raw_target: str) -> tuple[str, bool]:
    t = raw_target.strip().strip("\"'«»")
    want_dir = bool(re.match(r"^(?:папку|папка|каталог|folder)\b", t, re.I))
    t = _STRIP_DESKTOP_SUFFIX_RE.sub("", t).strip()
    t = _STRIP_OPEN_PREFIX_RE.sub("", t).strip()
    t = t.strip("\"'«»").strip()
    return (t, want_dir)


def try_fast_path(
    text: str,
    *,
    engine: Any | None,
    safety: SafetyGate,
    resolve_desktop_fn: Callable[..., Any] | None = None,
    open_path_fn: Callable[..., dict[str, Any]] | None = None,
    window_action_fn: Callable[..., Any] | None = None,
    foreground_window_fn: Callable[[], Any] | None = None,
    hotkey_fn: Callable[..., Any] | None = None,
) -> FastPathResult:
    """Attempt to execute an unambiguous command locally in <35 ms (zero LLM call)."""
    t0 = time.perf_counter()
    clean = _strip_leadin_fillers(text)
    if not clean:
        return FastPathResult(handled=False)

    # 1. Instant stop / cancel (never blocked by mode)
    if is_stop_command(clean):
        return FastPathResult(
            handled=True,
            kind="stop",
            say="Остановлено.",
            chip="STOP",
            is_stop=True,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            action_summary="STOP",
        )

    # Helper to gate mutating actions through SafetyGate
    def _check(dsl_line: str):
        act = parse_dsl_line(dsl_line)
        if act is None:
            return (None, None)
        dec = safety.evaluate(act)
        return (act, dec)

    # 2. Volume & media controls (allow even if sentence starts with "сделай")
    audio = getattr(engine, "audio", None) if engine is not None else None
    if audio is not None:
        try:
            if _VOL_MUTE_RE.match(clean):
                _, dec = _check("VOL mute")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="vol", blocked_reason=dec.reason, chip="STOP")
                audio.set_mute(True)
                return FastPathResult(
                    handled=True, kind="vol", say="Звук выключен.", chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="VOL mute",
                )
            if _VOL_UNMUTE_RE.match(clean):
                _, dec = _check("VOL unmute")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="vol", blocked_reason=dec.reason, chip="STOP")
                audio.set_mute(False)
                return FastPathResult(
                    handled=True, kind="vol", say="Звук включён.", chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="VOL unmute",
                )
            m_set = _VOL_SET_RE.match(clean)
            if m_set:
                val = max(0, min(100, int(m_set.group(1))))
                _, dec = _check(f"VOL {val}")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="vol", blocked_reason=dec.reason, chip="STOP")
                audio.set_volume(val)
                return FastPathResult(
                    handled=True, kind="vol", say=f"Громкость {val}%.", chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary=f"VOL {val}",
                )
            m_rel = _VOL_REL_RE.match(clean)
            if m_rel:
                word = m_rel.group(1).lower()
                step = int(m_rel.group(2)) if m_rel.group(2) else 10
                delta = -step if word.startswith(("поти", "тиш", "убав")) else step
                _, dec = _check(f"VOL {delta:+d}")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="vol", blocked_reason=dec.reason, chip="STOP")
                audio.adjust_volume(delta)
                say = f"Тише на {abs(delta)}%." if delta < 0 else f"Громче на {abs(delta)}%."
                return FastPathResult(
                    handled=True, kind="vol", say=say, chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary=f"VOL {delta:+d}",
                )
            if _MEDIA_NEXT_RE.match(clean):
                _, dec = _check("KEY media_next")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="media", blocked_reason=dec.reason, chip="STOP")
                audio.media_key("next")
                return FastPathResult(
                    handled=True, kind="media", say="Следующий трек.", chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="MEDIA next",
                )
            if _MEDIA_PREV_RE.match(clean):
                _, dec = _check("KEY media_prev")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="media", blocked_reason=dec.reason, chip="STOP")
                audio.media_key("prev")
                return FastPathResult(
                    handled=True, kind="media", say="Предыдущий трек.", chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="MEDIA prev",
                )
            if _MEDIA_PP_RE.match(clean):
                _, dec = _check("KEY media_play_pause")
                if dec is not None and not dec.allowed:
                    return FastPathResult(handled=True, kind="media", blocked_reason=dec.reason, chip="STOP")
                audio.media_key("play_pause")
                return FastPathResult(
                    handled=True, kind="media", say="Плей/пауза.", chip="VOL",
                    latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="MEDIA play_pause",
                )
        except _FAST_PATH_ERRORS as exc:
            return FastPathResult(
                handled=True, kind="vol", blocked_reason=f"Аудиоустройство недоступно: {exc}", chip="STOP",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )

    # 3. Bail out to LLM on contextual pronouns, spatial directions, or multi-clause commands
    if _CONTEXT_OR_MULTI_RE.search(clean):
        return FastPathResult(handled=False)

    win_fn = window_action_fn or engine_window_action
    hk_fn = hotkey_fn or engine_hotkey

    # 4. Simple window commands
    if _WIN_DESKTOP_RE.match(clean):
        _, dec = _check("KEY win+m")
        if dec is not None and not dec.allowed:
            return FastPathResult(handled=True, kind="window", blocked_reason=dec.reason, chip="STOP")
        clear_last_input_error()
        try:
            res = hk_fn("win+m")
        except _FAST_PATH_ERRORS as exc:
            return FastPathResult(
                handled=True, kind="window", blocked_reason=f"Ошибка горячей клавиши: {exc}", chip="STOP",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
        inp_err = last_input_error()
        if res is False or inp_err is not None:
            msg = str(inp_err.get("message")) if isinstance(inp_err, dict) else "hotkey failed"
            return FastPathResult(
                handled=True, kind="window", blocked_reason=f"Не удалось свернуть окна: {msg}", chip="STOP",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
        return FastPathResult(
            handled=True, kind="window", say="Рабочий стол.", chip="HOTKEY",
            latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="KEY win+m",
        )
    if _WIN_MAX_RE.match(clean):
        _, dec = _check("KEY win+up")
        if dec is not None and not dec.allowed:
            return FastPathResult(handled=True, kind="window", blocked_reason=dec.reason, chip="STOP")
        try:
            fg = (foreground_window_fn or engine_get_foreground_window)()
            fg_hwnd = getattr(fg, "hwnd", 0) if fg is not None else 0
            fg_title = str(getattr(fg, "title", "") or "").strip()
            if not fg_hwnd or fg_title.lower() in ("program manager",):
                return FastPathResult(handled=False)
            res = win_fn("maximize", fg_hwnd)
        except _FAST_PATH_ERRORS:
            return FastPathResult(handled=False)
        ok = bool(res.get("ok", False)) if isinstance(res, dict) else bool(res)
        if not ok:
            return FastPathResult(handled=False)
        return FastPathResult(
            handled=True, kind="window", say="Развернул окно.", chip="FAST",
            latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary=f"WIN maximize {fg_hwnd}",
        )
    if _WIN_MIN_RE.match(clean):
        _, dec = _check("KEY win+down")
        if dec is not None and not dec.allowed:
            return FastPathResult(handled=True, kind="window", blocked_reason=dec.reason, chip="STOP")
        try:
            fg = (foreground_window_fn or engine_get_foreground_window)()
            fg_hwnd = getattr(fg, "hwnd", 0) if fg is not None else 0
            fg_title = str(getattr(fg, "title", "") or "").strip()
            if not fg_hwnd or fg_title.lower() in ("program manager",):
                return FastPathResult(handled=False)
            res = win_fn("minimize", fg_hwnd)
        except _FAST_PATH_ERRORS:
            return FastPathResult(handled=False)
        ok = bool(res.get("ok", False)) if isinstance(res, dict) else bool(res)
        if not ok:
            return FastPathResult(handled=False)
        return FastPathResult(
            handled=True, kind="window", say="Свернул окно.", chip="FAST",
            latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary=f"WIN minimize {fg_hwnd}",
        )
    if _WIN_CLOSE_RE.match(clean):
        act, dec = _check("KEY alt+f4")
        if dec is not None and not dec.allowed:
            return FastPathResult(
                handled=True,
                kind="window",
                blocked_reason=dec.reason,
                needs_confirm=bool(dec.needs_confirm),
                confirm_action=act if dec.needs_confirm else None,
                confirm_risk=str(dec.risk),
                chip="PAUSE" if dec.needs_confirm else "STOP",
            )
        clear_last_input_error()
        try:
            res = hk_fn("alt+f4")
        except _FAST_PATH_ERRORS as exc:
            return FastPathResult(
                handled=True, kind="window", blocked_reason=f"Ошибка закрытия окна: {exc}", chip="STOP",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
        inp_err = last_input_error()
        if res is False or inp_err is not None:
            msg = str(inp_err.get("message")) if isinstance(inp_err, dict) else "hotkey failed"
            return FastPathResult(
                handled=True, kind="window", blocked_reason=f"Не удалось закрыть окно: {msg}", chip="STOP",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
        return FastPathResult(
            handled=True, kind="window", say="Закрываю окно.", chip="HOTKEY",
            latency_ms=(time.perf_counter() - t0) * 1000.0, action_summary="KEY alt+f4",
        )

    # 5. Deterministic app & Desktop folder/shortcut opening
    m_open = _OPEN_RE.match(clean)
    if m_open:
        raw_target = m_open.group(1).strip()
        target_clean, want_dir = _clean_open_target(raw_target)
        if not target_clean or len(target_clean.split()) > 5:
            return FastPathResult(handled=False)

        key = target_clean.lower()
        open_fn = open_path_fn or engine_open_path_verified
        resolve_fn = resolve_desktop_fn or engine_resolve_desktop_item

        # 5a. Known app alias (only when user didn't specifically say "папку <name>")
        if not want_dir and key in _APP_ALIASES:
            exe, args, label = _APP_ALIASES[key]
            act, dec = _check(f"LAUNCH {exe}")
            if dec is not None and not dec.allowed:
                return FastPathResult(
                    handled=True, kind="launch", blocked_reason=dec.reason,
                    needs_confirm=bool(dec.needs_confirm),
                    confirm_action=act if dec.needs_confirm else None,
                    confirm_risk=str(dec.risk),
                    chip="STOP",
                )
            try:
                res = open_fn(exe, args, prefer_desktop=False)
            except _FAST_PATH_ERRORS:
                return FastPathResult(handled=False)
            ok = True if not isinstance(res, dict) else bool(res.get("ok", False))
            if not ok:
                return FastPathResult(handled=False)
            return FastPathResult(
                handled=True,
                kind="launch",
                say=f"Открываю {label}.",
                chip="LAUNCH",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                action_summary=f"LAUNCH {exe}",
            )

        # 5b. Desktop item / folder fuzzy resolution (<1 ms via engine!)
        try:
            item = resolve_fn(target_clean, prefer_dirs=want_dir)
        except _FAST_PATH_ERRORS:
            return FastPathResult(handled=False)
        if item is not None:
            act, dec = _check(f"LAUNCH {item.path}")
            if dec is not None and not dec.allowed:
                return FastPathResult(
                    handled=True, kind="launch", blocked_reason=dec.reason,
                    needs_confirm=bool(dec.needs_confirm),
                    confirm_action=act if dec.needs_confirm else None,
                    confirm_risk=str(dec.risk),
                    chip="STOP",
                )
            try:
                res = open_fn(item.path, "", prefer_desktop=False)
            except _FAST_PATH_ERRORS:
                return FastPathResult(handled=False)
            ok = True if not isinstance(res, dict) else bool(res.get("ok", False))
            if not ok:
                return FastPathResult(handled=False)
            return FastPathResult(
                handled=True,
                kind="launch",
                say=f"Открываю «{item.stem}».",
                chip="LAUNCH",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                action_summary=f"LAUNCH {item.name}",
            )

    return FastPathResult(handled=False)
