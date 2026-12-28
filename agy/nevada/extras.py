"""Nevada extras: voice timers, clipboard inspector, safety gate, history, easter eggs."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
import datetime
import random
import re
import threading
import time
import uuid
from typing import Any, Callable

from .desktop_bridge import run_powershell

# ---------------------------------------------------------------------------
# Safety gate for PowerShell commands
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    needs_confirm: bool = False
    reason: str = ""
    category: str = ""


_DESTRUCTIVE_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "power",
        "выключение/перезагрузка компьютера",
        re.compile(
            r"\b(?:Stop-Computer|Restart-Computer|shutdown(?:\.exe)?\s+/[srhl]|rundll32.*SetSuspendState)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "disk",
        "форматирование или изменение дисков/загрузчика",
        re.compile(
            r"\b(?:Format-Volume|Clear-Disk|Initialize-Disk|Remove-Partition|diskpart|bcdedit|cipher\s+/w)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "registry",
        "удаление системных веток реестра",
        re.compile(
            r"\breg(?:\.exe)?\s+delete\s+HKLM\b|\bRemove-Item(?:Property)?\s+.*HKLM:",
            re.IGNORECASE,
        ),
    ),
    (
        "delete_recursive",
        "рекурсивное удаление файлов",
        re.compile(
            r"(?:\b(?:Remove-Item|ri|del|erase)\b.*?\s-(?:r|rec\w*)\b|\brm\s+-[a-z]*r|\brd\s+/s|\brmdir\s+/s|\bdel\s+[^;\n]*/s)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "critical_kill",
        "завершение критического процесса",
        re.compile(
            r"\b(?:Stop-Process|taskkill)\b.*?\b(?:csrss|wininit|lsass|smss|services|svchost|dwm|explorer|pythonw?|agy)\b",
            re.IGNORECASE,
        ),
    ),
)


def check_command_safety(ps_script: str) -> SafetyDecision:
    """Block destructive PowerShell commands until user explicitly confirms."""
    text = (ps_script or "").strip()
    if not text:
        return SafetyDecision(allowed=False, needs_confirm=False, reason="Пустая команда.")
    for category, label, pattern in _DESTRUCTIVE_PATTERNS:
        if pattern.search(text):
            return SafetyDecision(
                allowed=False,
                needs_confirm=True,
                reason=f"Опасная операция ({label}). Скажи «да» для подтверждения или «нет» для отмены.",
                category=category,
            )
    return SafetyDecision(allowed=True)


# ---------------------------------------------------------------------------
# Voice Timers & Reminders
# ---------------------------------------------------------------------------

_TIMER_TRIGGER_RE = re.compile(
    r"(?:поставь\s+|заведи\s+|сделай\s+)?(?:таймер|будильник|напоминание|напомни(?:\s+мне)?|засеки)\b",
    re.IGNORECASE,
)
_DUR_PART_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(час(?:а|ов)?\b|ч(?:\.|\b)|минут[уы]?\b|мин(?:\.|\b)|секунд[уы]?\b|сек(?:\.|\b)|hours?\b|h\b|minutes?\b|min(?:\.|\b)|seconds?\b|sec(?:\.|\b)|s\b)",
    re.IGNORECASE,
)
_WORD_NUMBERS = dict(zip(
    "ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать".split(),
    range(20),
))
_WORD_NUMBERS.update(одну=1, одна=1, две=2, двадцать=20, тридцать=30, сорок=40,
                     пятьдесят=50, шестьдесят=60, полтора=1.5, полторы=1.5)
_WORD_RE = re.compile(r"\b(?:" + "|".join(_WORD_NUMBERS) + r")\b", re.I)


def parse_timer_command(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    trigger = _TIMER_TRIGGER_RE.search(raw)
    if not trigger or re.search(r"\bне\s+(?:\w+\s+)?$", raw[:trigger.start()], re.I):
        return None
    if trigger.start() and raw[trigger.start()-1] in '«„"“':
        return None
    tail = raw[trigger.end():]
    # Normalize only the duration, retaining source offsets for the label.
    parts = []
    pos = 0
    prefix = ""
    while pos < len(tail):
        match = re.search(r"\b(?:полчаса|полминуты|час|минуту)\b|" +
                          _DUR_PART_RE.pattern + r"|" + _WORD_RE.pattern, tail[pos:], re.I)
        if not match:
            break
        start = pos + match.start()
        gap = tail[pos:start]
        if parts and not re.fullmatch(r"[\s,]*(?:и\s+)?", gap, re.I):
            break
        unit = tail[start:].lower()
        shorthand = re.match(r"(полчаса|полминуты|час|минуту)\b", unit)
        if shorthand:
            seconds = {"полчаса":1800,"полминуты":30,"час":3600,"минуту":60}[shorthand[0]]
            end = start + shorthand.end()
        else:
            word = _WORD_RE.match(unit)
            if word:
                number = _WORD_NUMBERS[word[0]]
                idx = word.end()
                ones = re.match(r"\s+(\w+)\b", unit[idx:])
                if number >= 20 and ones and 0 < _WORD_NUMBERS.get(ones[1], 0) < 10:
                    number += _WORD_NUMBERS[ones[1]]
                    idx += ones.end()
                unit = str(number) + unit[idx:]
            m = _DUR_PART_RE.match(unit)
            if not m:
                if parts:
                    break
                pos = start + len(match[0])
                continue
            end = start + m.end() + (idx - len(m[1]) if word else 0)
            factor = 3600 if m[2].startswith(("ч","h")) else 60 if m[2].startswith(("мин","min")) else 1
            seconds = float(m[1].replace(",", ".")) * factor
        if not parts:
            prefix = re.sub(r"\b(?:через|на)\s*$", "", tail[:start], flags=re.I).strip(" ,:—")
        parts.append(seconds)
        pos = end
    total_int = round(sum(parts))
    if total_int <= 0:
        return None
    label = " ".join(x for x in (prefix, tail[pos:].strip(" ,.!?:;-–—")) if x)
    call_on_done = bool(re.search(r"\b(?:позвони|набери)(?:\s+мне)?\b", raw, re.I))
    label = re.sub(r"^(?:чтобы|про|о\s+том\s+что(?:бы)?|(?:и\s+)?позвони\s+мне)\b\s*", "", label, flags=re.I).strip()
    label = label or "Таймер"
    return {
        "seconds": total_int,
        "label": label,
        "call_on_done": call_on_done,
    }


def format_duration_ru(seconds: int | float) -> str:
    sec = max(0, int(round(seconds)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts: list[str] = []
    if h:
        parts.append(f"{h} ч")
    if m:
        parts.append(f"{m} мин")
    if s or not parts:
        parts.append(f"{s} с")
    return " ".join(parts)


class TimerManager:
    """Lightweight event-driven voice timer/reminder scheduler."""

    def __init__(self, on_expire: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.on_expire = on_expire
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._timers: dict[str, dict[str, Any]] = {}
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="nevada-timers", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            t = self._thread
            self._thread = None
        if t is not None and t.is_alive():
            t.join(timeout=2.0)

    def add_timer(self, seconds: float, label: str = "Таймер", call_on_done: bool = False) -> dict[str, Any]:
        dur = max(0.05, float(seconds))
        tid = uuid.uuid4().hex[:8]
        now = time.time()
        entry = {
            "id": tid,
            "label": (label or "Таймер").strip(),
            "duration_s": dur,
            "created_at": now,
            "fire_at": now + dur,
            "call_on_done": bool(call_on_done),
        }
        with self._lock:
            self._timers[tid] = entry
        self.start()
        self._wake.set()
        return self._snapshot_entry(entry, now)

    def cancel_timer(self, timer_id: str | None = None) -> bool:
        """Cancel a timer by id, label substring, or the latest timer if omitted."""
        with self._lock:
            if not self._timers:
                return False
            query = str(timer_id or "").strip()
            if query:
                if query in self._timers:
                    self._timers.pop(query, None)
                    removed = True
                else:
                    q_low = query.lower()
                    matches = [
                        k for k, v in self._timers.items()
                        if q_low in str(v.get("label", "")).lower()
                    ]
                    if matches:
                        best = max(matches, key=lambda k: self._timers[k]["created_at"])
                        self._timers.pop(best, None)
                        removed = True
                    else:
                        removed = False
            else:
                last_key = max(self._timers.keys(), key=lambda k: self._timers[k]["created_at"])
                self._timers.pop(last_key, None)
                removed = True
        if removed:
            self._wake.set()
        return removed

    def list_timers(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            items = [self._snapshot_entry(e, now) for e in self._timers.values()]
        items.sort(key=lambda x: x["fire_at"])
        return items

    @staticmethod
    def _snapshot_entry(entry: dict[str, Any], now: float) -> dict[str, Any]:
        out = dict(entry)
        out["remaining_s"] = round(max(0.0, entry["fire_at"] - now), 2)
        return out

    def _loop(self) -> None:
        while not self._stop.is_set():
            expired: list[dict[str, Any]] = []
            wait_s = 60.0
            now = time.time()
            with self._lock:
                due_ids = [k for k, v in self._timers.items() if v["fire_at"] <= now]
                for k in due_ids:
                    expired.append(self._snapshot_entry(self._timers.pop(k), now))
                if self._timers:
                    next_due = min(v["fire_at"] for v in self._timers.values())
                    wait_s = max(0.05, min(60.0, next_due - now))

            for entry in expired:
                if self.on_expire is not None:
                    try:
                        self.on_expire(entry)
                    except Exception:
                        pass

            self._wake.wait(timeout=wait_s)
            self._wake.clear()


# ---------------------------------------------------------------------------
# Clipboard Inspector
# ---------------------------------------------------------------------------

def get_clipboard() -> str:
    """Read Unicode text from Windows clipboard (pywin32 first, PowerShell fallback)."""
    try:
        import win32clipboard  # type: ignore
        import win32con  # type: ignore

        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                try:
                    if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                        return str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or "")
                    return ""
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.03)
    except ImportError:
        pass

    res = run_powershell("Get-Clipboard -Raw", timeout_s=5.0, show_window=False)
    return res.stdout if res.returncode == 0 else ""


def set_clipboard(text: str) -> bool:
    """Write Unicode text to Windows clipboard."""
    try:
        import win32clipboard  # type: ignore
        import win32con  # type: ignore

        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, str(text))
                    return True
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.03)
    except ImportError:
        pass

    escaped = str(text).replace("'", "''")
    res = run_powershell(f"Set-Clipboard -Value '{escaped}'", timeout_s=5.0, show_window=False)
    return res.returncode == 0


# ---------------------------------------------------------------------------
# Action History Ring Buffer
# ---------------------------------------------------------------------------

@dataclass
class HistoryEntry:
    id: str
    ts: float
    text: str
    reply: str
    actor: str
    parent: str | None
    silent: bool
    source: str
    action_type: str
    delegated_to: str | None
    ok: bool
    duration_ms: float


class ActionHistory:
    """Thread-safe 50-item ring buffer of recent Nevada actions for diagnostics/dashboard."""

    def __init__(self, maxlen: int = 50) -> None:
        self._lock = threading.Lock()
        self._items: deque[HistoryEntry] = deque(maxlen=maxlen)

    def record(
        self,
        *,
        text: str,
        reply: str,
        actor: str,
        parent: str | None,
        silent: bool,
        source: str,
        action_type: str,
        delegated_to: str | None,
        ok: bool,
        duration_ms: float,
    ) -> dict[str, Any]:
        entry = HistoryEntry(
            id=uuid.uuid4().hex[:8],
            ts=time.time(),
            text=str(text)[:300],
            reply=str(reply)[:500],
            actor=actor,
            parent=parent,
            silent=bool(silent),
            source=source,
            action_type=action_type,
            delegated_to=delegated_to,
            ok=bool(ok),
            duration_ms=round(float(duration_ms), 1),
        )
        with self._lock:
            self._items.append(entry)
        return asdict(entry)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._items)[-max(1, int(limit)):]
        return [asdict(i) for i in reversed(items)]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


# ---------------------------------------------------------------------------
# Fun Russian responses / easter eggs
# ---------------------------------------------------------------------------

_JOKES = (
    "Программист ставит на тумбочку два стакана: полный — на случай, если захочет пить, и пустой — на случай, если не захочет.",
    "В коде нет багов — есть неожиданные фичи с сильным характером.",
    "Объявление: чиню баги за еду. Ищу баги за две еды.",
    "Самая быстрая оптимизация — удалить код, который никто не вызывал.",
)

_MOTIVATIONS = (
    "Один маленький шаг сейчас сильнее идеального плана на потом. Погнали!",
    "Ты уже строишь собственный ИИ-комбайн — значит, и следующая задача по плечу.",
    "Фокус на одном шаге, таймер на 25 минут — и дело сдвинется.",
)


def build_briefing(*, silent: bool, gaming_mode: bool, phone_online: bool | None, timer_count: int, jarvis: bool) -> str:
    now = datetime.datetime.now()
    hour = now.hour
    if 5 <= hour < 12:
        greet = "Доброе утро, сэр." if jarvis else "Доброе утро!"
    elif 12 <= hour < 18:
        greet = "Добрый день, сэр." if jarvis else "Добрый день!"
    else:
        greet = "Добрый вечер, сэр." if jarvis else "Добрый вечер!"

    mode_str = "тихий режим" if silent else ("игровой режим" if gaming_mode else "обычный режим")
    phone_str = "телефон на связи" if phone_online else ("телефон не в сети" if phone_online is False else "телефон ожидается")
    timers_str = f"активных таймеров: {timer_count}" if timer_count else "таймеров нет"
    return f"{greet} Сейчас {now:%H:%M}, {mode_str}, {phone_str}, {timers_str}."


def easter_egg_reply(kind: str, *, jarvis: bool = False, assistant_name: str = "Nevada") -> str:
    if kind == "ping":
        return "Понг. Системы в норме, сэр." if jarvis else "Понг! На связи, всё летает."
    if kind == "joke":
        return random.choice(_JOKES)
    if kind == "motivate":
        return random.choice(_MOTIVATIONS)
    if kind == "whoami":
        a_name = " ".join(str(assistant_name or "Nevada").strip().split()) or "Nevada"
        if a_name.lower() == "nevada":
            a_name = "Невада"
        return (
            f"Я {a_name} — ваш быстрый голосовой ассистент. Могу позвать AgyDive для кликов по экрану или Antigravity для сложных задач."
        )
    return "На связи!"
