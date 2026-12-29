"""Safety gate enforcing GUIDE/ACTION/AUTO modes, destructive checks, and emergency stop."""

from __future__ import annotations

from dataclasses import dataclass
import re
import threading
from typing import Any, Literal

from .dsl import validate_screen_coords
from .events import DslAction, Mode

RiskLevel = Literal["none", "low", "medium", "high"]

GUIDE_ALLOWED_VERBS: frozenset[str] = frozenset(
    {"SAY", "MOVE", "POINT", "BOX", "ZOOM", "WAIT", "WATCH", "WEB_SEARCH", "ASK", "DONE"}
)

NON_MUTATING_VERBS: frozenset[str] = frozenset(
    {"SAY", "MOVE", "POINT", "BOX", "ZOOM", "WAIT", "WATCH", "WEB_SEARCH", "READ_PAGE", "DONE"}
)

_KEY_ALIASES: dict[str, str] = {
    "control": "ctrl",
    "lctrl": "ctrl",
    "rctrl": "ctrl",
    "lalt": "alt",
    "ralt": "alt",
    "lshift": "shift",
    "rshift": "shift",
    "del": "delete",
    "cmd": "win",
    "meta": "win",
    "super": "win",
    "windows": "win",
    "winleft": "win",
    "winright": "win",
    "lwin": "win",
    "rwin": "win",
    "menu": "alt",
    "esc": "escape",
}


def _hotkey_tokens(combo: str) -> frozenset[str]:
    parts = (p.strip().lower() for p in combo.replace(" ", "").split("+"))
    return frozenset(_KEY_ALIASES.get(p, p) for p in parts if p)


DANGEROUS_HOTKEYS: tuple[tuple[frozenset[str], RiskLevel, str], ...] = (
    (frozenset({"alt", "f4"}), "high", "Закрытие активного окна (Alt+F4) может потерять несохранённые данные"),
    (frozenset({"ctrl", "alt", "delete"}), "high", "Системная комбинация Ctrl+Alt+Delete"),
    (frozenset({"shift", "delete"}), "high", "Безвозвратное удаление без корзины (Shift+Delete)"),
    (frozenset({"win", "r"}), "medium", "Открытие диалога «Выполнить» (Win+R)"),
    (frozenset({"win", "x"}), "medium", "Открытие системного меню (Win+X)"),
    (frozenset({"ctrl", "shift", "q"}), "medium", "Выход из приложения (Ctrl+Shift+Q)"),
    (frozenset({"ctrl", "q"}), "medium", "Выход из приложения (Ctrl+Q)"),
)

DESTRUCTIVE_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], RiskLevel, str], ...] = (
    (re.compile(r"\brm\s+(?:-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r|-r\s+-f|-f\s+-r)\b", re.I | re.S), "high", "Рекурсивное удаление файлов (rm -rf)"),
    (re.compile(r"\bformat(?:\.com)?\s+[a-z]:", re.I), "high", "Форматирование диска (format)"),
    (re.compile(r"\b(?:del|erase)\s+/[sfq]", re.I), "high", "Массовое удаление файлов (del/erase /s|/f|/q)"),
    (re.compile(r"\b(?:rd|rmdir)\s+/[sq]", re.I), "high", "Рекурсивное удаление папки (rd/rmdir)"),
    (re.compile(r"\b(?:remove-item|ri)\b.*?(?:-recurse|\s-r\b)", re.I | re.S), "high", "Рекурсивное удаление в PowerShell"),
    (re.compile(r"\bdiskpart\b|\bbcdedit\b|\breg\s+delete\b|\bcipher\s+/w\b", re.I), "high", "Опасная системная команда"),
    (re.compile(r"\b(?:drop|truncate)\s+(?:table|database)\b", re.I), "high", "Удаление данных БД (DROP/TRUNCATE)"),
    (re.compile(r"\bshutdown(?:\.exe)?\b|\breboot\b|\brestart-computer\b", re.I), "high", "Выключение или перезагрузка ПК"),
    (re.compile(r"\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b.*?\|\s*(?:sh|bash|iex|invoke-expression|powershell|pwsh)", re.I | re.S), "high", "Запуск скрипта из сети"),
)

RISKY_LAUNCH_PATTERNS: tuple[tuple[re.Pattern[str], RiskLevel, str], ...] = (
    (
        re.compile(
            r"(?:^|[\s\"'\\/])(?:cmd|powershell|pwsh|wt|regedit|diskpart|shutdown|bcdedit|msconfig|taskkill|netsh|sc|wmic|cscript|wscript|mshta|rundll32|python|pythonw|wsl|bash|schtasks|certutil|msiexec|bitsadmin|icacls|takeown)(?:\.exe)?(?=$|[\s\"'|;&])|\.(?:bat|ps1|vbs|cmd)(?=$|[\s\"'|;&])",
            re.I,
        ),
        "medium",
        "Запуск системной консоли, утилиты или скрипта",
    ),
)

RISKY_PROMPT_KEYWORDS: tuple[tuple[re.Pattern[str], RiskLevel, str], ...] = (
    (re.compile(r"удалить\s+навсегда|безвозвратн|permanently\s+delete|empty\s+recycle|очистить\s+корзин", re.I), "high", "Безвозвратное удаление"),
    (re.compile(r"\bоплат(?:ить|а)\b|\bперев(?:ести|еду|едём|едем|едёте|едите|од)\s+деньг|\bpay\s+now\b|\bplace\s+order\b|\bcheckout\b|\bwire\s+transfer\b", re.I), "high", "Платёжное или финансовое действие"),
    (re.compile(r"отправит(?:ь|е)\s+(?:письм|сообщени|мейл|email)|send\s+(?:email|message)", re.I), "medium", "Отправка сообщения или письма"),
    (re.compile(r"несохран|unsaved|discard\s+changes|не\s+сохраня", re.I), "high", "Риск потери несохранённой работы"),
)


@dataclass(frozen=True)
class SafetyDecision:
    """Result of evaluating a parsed DSL action against safety policy."""

    allowed: bool
    needs_confirm: bool = False
    risk: RiskLevel = "none"
    reason: str = ""


class SafetyGate:
    """Thread-safe safety gate checked before executing every DSL action."""

    def __init__(
        self,
        mode: Mode = "auto",
        *,
        emergency_stop_event: threading.Event | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._mode: Mode = mode
        self.emergency_stop_event = emergency_stop_event or threading.Event()

    @property
    def mode(self) -> Mode:
        with self._lock:
            return self._mode

    @mode.setter
    def mode(self, value: Mode) -> None:
        with self._lock:
            self._mode = value

    def trigger_emergency_stop(self) -> None:
        self.emergency_stop_event.set()

    def clear_emergency_stop(self) -> None:
        self.emergency_stop_event.clear()

    def evaluate(
        self,
        action: DslAction,
        *,
        frame: Any | None = None,
        screen_point: tuple[int, int] | None = None,
        screen_point2: tuple[int, int] | None = None,
        active_window_title: str = "",
        last_say: str = "",
        confirmed: bool = False,
    ) -> SafetyDecision:
        """Evaluate whether a DSL action may execute now."""
        verb = action.verb

        # Always permit DONE marker
        if verb == "DONE":
            return SafetyDecision(allowed=True, risk="none")

        # Emergency stop blocks everything except SAY/DONE (including ASK)
        if self.emergency_stop_event.is_set():
            if verb == "SAY":
                return SafetyDecision(allowed=True, risk="none")
            return SafetyDecision(
                allowed=False,
                needs_confirm=False,
                risk="high",
                reason="Экстренная остановка активна",
            )

        mode = self.mode

        if mode == "pause":
            if verb == "SAY":
                return SafetyDecision(allowed=True, risk="none")
            return SafetyDecision(
                allowed=False,
                needs_confirm=False,
                risk="low",
                reason="Режим паузы — действия приостановлены",
            )

        if verb == "ASK":
            return SafetyDecision(
                allowed=False,
                needs_confirm=True,
                risk="medium",
                reason=action.text or "Требуется подтверждение пользователя",
            )

        # Coordinate bounds sanity check (runs before GUIDE early return)
        if frame is not None and verb in (
            "MOVE",
            "POINT",
            "BOX",
            "CLICK",
            "DCLICK",
            "TCLICK",
            "RCLICK",
            "DRAG",
            "CIRCLE",
            "INFINITY",
            "PATH",
            "SCROLL",
            "ZOOM",
        ):
            if screen_point is not None and not validate_screen_coords(screen_point[0], screen_point[1], frame):
                return SafetyDecision(
                    allowed=False,
                    needs_confirm=False,
                    risk="low",
                    reason="Координаты вне границ экрана",
                )
            if screen_point2 is not None and not validate_screen_coords(screen_point2[0], screen_point2[1], frame):
                return SafetyDecision(
                    allowed=False,
                    needs_confirm=False,
                    risk="low",
                    reason="Конечные координаты вне границ экрана",
                )

        if mode == "guide":
            if verb in ("CIRCLE", "INFINITY", "PATH"):
                if action.hold:
                    return SafetyDecision(
                        allowed=False,
                        needs_confirm=False,
                        risk="low",
                        reason="Режим GUIDE запрещает рисование (drag); используй move",
                    )
                return SafetyDecision(allowed=True, risk="none")
            if verb not in GUIDE_ALLOWED_VERBS:
                return SafetyDecision(
                    allowed=False,
                    needs_confirm=False,
                    risk="low",
                    reason="Режим GUIDE запрещает клики и ввод",
                )

        # Non-mutating visual guidance is always safe
        if verb in NON_MUTATING_VERBS or (verb in ("CIRCLE", "INFINITY", "PATH") and not action.hold):
            return SafetyDecision(allowed=True, risk="none")

        if confirmed:
            return SafetyDecision(allowed=True, risk="low", reason="Подтверждено пользователем")

        # Action-specific destructive checks (ACTION & AUTO modes)
        if verb == "KEY":
            tokens = _hotkey_tokens(action.text)
            for combo_tokens, risk, reason in DANGEROUS_HOTKEYS:
                if (risk == "high" and combo_tokens.issubset(tokens)) or tokens == combo_tokens:
                    return SafetyDecision(allowed=False, needs_confirm=True, risk=risk, reason=reason)

        if verb in ("TYPE", "LAUNCH"):
            for pattern, risk, reason in DESTRUCTIVE_TEXT_PATTERNS:
                if pattern.search(action.text):
                    return SafetyDecision(allowed=False, needs_confirm=True, risk=risk, reason=reason)

        if verb == "LAUNCH":
            for pattern, risk, reason in RISKY_LAUNCH_PATTERNS:
                if pattern.search(action.text):
                    return SafetyDecision(allowed=False, needs_confirm=True, risk=risk, reason=reason)

        # Context-aware check on active window title + model SAY intent (+ target text for CLICK_TEXT/SCROLL_TO)
        is_risky_context_verb = verb in (
            "CLICK",
            "DCLICK",
            "TCLICK",
            "RCLICK",
            "CLICK_TEXT",
            "SCROLL_TO",
            "DRAG",
            "KEY",
            "TYPE",
            "LAUNCH",
        ) or (verb in ("CIRCLE", "INFINITY", "PATH") and action.hold)
        if is_risky_context_verb:
            extra_target = action.text if verb in ("CLICK_TEXT", "SCROLL_TO") else ""
            combined = f"{active_window_title} {last_say} {extra_target}"
            for pattern, risk, reason in RISKY_PROMPT_KEYWORDS:
                if pattern.search(combined):
                    return SafetyDecision(allowed=False, needs_confirm=True, risk=risk, reason=reason)

        return SafetyDecision(allowed=True, risk="low")
