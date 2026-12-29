"""Nevada extras: voice timers, clipboard inspector, safety gate, history, easter eggs."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
import datetime
import logging
import random
import re
import threading
import time
import uuid
from typing import Any, Callable

from .desktop_bridge import run_powershell

log = logging.getLogger("project_agy.nevada.extras")

# ---------------------------------------------------------------------------
# Safety gate for PowerShell commands
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    needs_confirm: bool = False
    reason: str = ""
    category: str = ""


_DESTRUCTIVE_SEGMENT_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "power",
        "выключение/перезагрузка компьютера",
        re.compile(
            r"\b(?:Stop-Computer|Restart-Computer|shutdown(?:\.exe)?\s+[/-][srhlp]\b|rundll32.*SetSuspendState)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "disk",
        "форматирование или изменение дисков/загрузчика",
        re.compile(
            r"\b(?:Format-Volume|Clear-Disk|Initialize-Disk|Remove-Partition|diskpart|bcdedit|cipher\s+/w)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "registry",
        "удаление системных веток реестра",
        re.compile(
            r"\breg(?:\.exe)?\s+delete\s+(?:HKLM|HKEY_LOCAL_MACHINE)\b"
            r"|\b(?:Remove-Item(?:Property)?|ri|rp|del|erase|rm)\b.*(?:HKLM:|HKEY_LOCAL_MACHINE)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "delete_recursive",
        "рекурсивное удаление файлов",
        re.compile(
            r"\b(?:Remove-Item|ri|del|erase|rm)\b.*?\s-(?:r|rec\w*)\b"
            r"|\brm\s+-[a-z]*r"
            r"|\b(?:rd|rmdir)\s+/s\b"
            r"|\bdel\s+.*?/s\b"
            r"|\[(?:System\.)?IO\.Directory\]::Delete\b"
            r"|\brobocopy(?:\.exe)?\b.*?/mir\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "critical_kill",
        "завершение критического процесса",
        re.compile(
            r"\b(?:Stop-Process|spps|kill|taskkill(?:\.exe)?)\b.*?\b(?:csrss|wininit|lsass|smss|services|svchost|dwm|explorer|pythonw?|agy)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "encoded_exec",
        "выполнение закодированной или динамической команды",
        re.compile(
            r"\b(?:Invoke-Expression|iex)\b"
            r"|\b(?:powershell|pwsh)(?:\.exe)?\b.*?\s-(?:e|ec|enc|encodedcommand)\b"
            r"|\[(?:System\.)?Convert\]::FromBase64String\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
)


def _split_ps_statements(script: str) -> list[str]:
    """Split a PowerShell script on unquoted `;`, newlines, or `|` (joining backtick continuations)."""
    joined = re.sub(r"`\r?\n", " ", script)
    segments: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(joined)
    while i < n:
        ch = joined[i]
        if quote is not None:
            buf.append(ch)
            if quote == "'" and ch == "'":
                if i + 1 < n and joined[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "`" and i + 1 < n:
                buf.append(joined[i + 1])
                i += 2
                continue
            elif quote == '"' and ch == '"':
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "\u2018", "\u2019", "\u201a", "\u201b"):
            quote = "'" if ch != '"' else '"'
            buf.append(ch)
        elif ch in (";", "\n", "\r", "|"):
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf.clear()
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments


def check_command_safety(ps_script: str) -> SafetyDecision:
    """Block destructive PowerShell commands until user explicitly confirms."""
    text = (ps_script or "").strip()
    if not text:
        return SafetyDecision(allowed=False, needs_confirm=False, reason="Пустая команда.")
    # Inspect both raw and backtick-stripped segments to catch obfuscation without cross-statement false positives.
    candidates: list[str] = []
    for variant in (text, text.replace("`", "")):
        for seg in _split_ps_statements(variant):
            if seg not in candidates:
                candidates.append(seg)
    for seg in candidates:
        for category, label, pattern in _DESTRUCTIVE_SEGMENT_PATTERNS:
            if pattern.search(seg):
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
_WORD_NUMBERS.update(
    одну=1,
    одна=1,
    две=2,
    двадцать=20,
    тридцать=30,
    сорок=40,
    пятьдесят=50,
    шестьдесят=60,
    семьдесят=70,
    восемьдесят=80,
    девяносто=90,
    сто=100,
    полтора=1.5,
    полторы=1.5,
)
_WORD_RE = re.compile(r"\b(?:" + "|".join(_WORD_NUMBERS) + r")\b", re.I)
_TIMER_SHORTHAND_SECONDS = {
    "полчаса": 1800,
    "полминуты": 30,
    "час": 3600,
    "минуту": 60,
    "минута": 60,
    "секунду": 1,
    "секунда": 1,
}
_TIMER_SHORTHAND_RE = re.compile(r"(полчаса|полминуты|час|минут[уа]|секунд[уа])\b", re.I)
_TIMER_NEXT_TOKEN_RE = re.compile(
    r"\b(?:полчаса|полминуты|час|минут[уа]|секунд[уа])\b|" + _DUR_PART_RE.pattern + r"|" + _WORD_RE.pattern,
    re.I,
)
_TIMER_GAP_RE = re.compile(r"[\s,]*(?:и\s+)?", re.I)
_TIMER_ONES_RE = re.compile(r"\s+(\w+)\b", re.I)
_TIMER_PREFIX_STRIP_RE = re.compile(r"\b(?:через|на)\s*$", re.I)
_TIMER_NEG_RE = re.compile(r"\bне\s+(?:\w+\s+){0,3}$", re.I)
_TIMER_CLAUSE_BREAK_RE = re.compile(r"[,;:.!?]")
_TIMER_CALL_RE = re.compile(
    r"\b(?:(?:позвони|набери)\s+мне|с(?:о)?\s+звонком|и\s+(?:позвони|набери)(?!\s+(?!мне\b)\w+))\b",
    re.I,
)
_TIMER_LABEL_LEAD_RE = re.compile(
    r"^(?:чтобы|про|о\s+том\s+что(?:бы)?|(?:и\s+)?(?:позвони|набери)\s+мне|с(?:о)?\s+звонком|(?:и\s+)?(?:позвони|набери)(?!\s+\w+))\b\s*",
    re.I,
)
_TIMER_LABEL_CALL_RE = re.compile(
    r"\b(?:и\s+)?(?:(?:позвони|набери)\s+мне|с(?:о)?\s+звонком|и\s+(?:позвони|набери)(?!\s+\w+))\b",
    re.I,
)


def parse_timer_command(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    trigger = _TIMER_TRIGGER_RE.search(raw)
    if not trigger:
        return None
    clause_before = _TIMER_CLAUSE_BREAK_RE.split(raw[:trigger.start()])[-1]
    if _TIMER_NEG_RE.search(clause_before):
        return None
    if trigger.start() and raw[trigger.start() - 1] in '«„"“':
        return None
    tail = raw[trigger.end():]
    # Normalize only the duration, retaining source offsets for the label.
    parts = []
    pos = 0
    prefix = ""
    while pos < len(tail):
        match = _TIMER_NEXT_TOKEN_RE.search(tail, pos)
        if not match:
            break
        start = match.start()
        gap = tail[pos:start]
        if parts and not _TIMER_GAP_RE.fullmatch(gap):
            break
        unit = tail[start:].lower()
        shorthand = _TIMER_SHORTHAND_RE.match(unit)
        if shorthand:
            seconds = _TIMER_SHORTHAND_SECONDS[shorthand[0]]
            end = start + shorthand.end()
        else:
            word = _WORD_RE.match(unit)
            idx = 0
            if word:
                number = _WORD_NUMBERS[word[0]]
                idx = word.end()
                ones = _TIMER_ONES_RE.match(unit[idx:])
                if number >= 20 and ones and 0 < _WORD_NUMBERS.get(ones[1], 0) < 10:
                    number += _WORD_NUMBERS[ones[1]]
                    idx += ones.end()
                unit = str(number) + unit[idx:]
            m = _DUR_PART_RE.match(unit)
            if not m:
                if parts:
                    break
                pos = match.end()
                continue
            end = start + m.end() + (idx - len(m[1]) if word else 0)
            factor = 3600 if m[2].startswith(("ч", "h")) else 60 if m[2].startswith(("мин", "min")) else 1
            seconds = float(m[1].replace(",", ".")) * factor
        if not parts:
            prefix = _TIMER_PREFIX_STRIP_RE.sub("", tail[:start]).strip(" ,:—")
        parts.append(seconds)
        pos = end
    total_int = round(sum(parts))
    if total_int <= 0:
        return None
    label = " ".join(x for x in (prefix, tail[pos:].strip(" ,.!?:;-–—")) if x)
    call_on_done = bool(_TIMER_CALL_RE.search(label) or _TIMER_CALL_RE.search(prefix))
    label = _TIMER_LABEL_LEAD_RE.sub("", label).strip()
    if call_on_done:
        label = _TIMER_LABEL_CALL_RE.sub(" ", label)
        label = re.sub(r"\s+", " ", label).strip(" ,.!?:;-–—")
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
        now_wall = time.time()
        now_mono = time.monotonic()
        entry = {
            "id": tid,
            "label": (label or "Таймер").strip(),
            "duration_s": dur,
            "created_at": now_wall,
            "fire_at": now_wall + dur,
            "_created_mono": now_mono,
            "_fire_mono": now_mono + dur,
            "call_on_done": bool(call_on_done),
        }
        with self._lock:
            self._timers[tid] = entry
        self.start()
        self._wake.set()
        return self._snapshot_entry(entry, now_mono)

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
                        best = max(matches, key=lambda k: self._timers[k]["_created_mono"])
                        self._timers.pop(best, None)
                        removed = True
                    else:
                        removed = False
            else:
                last_key = max(self._timers.keys(), key=lambda k: self._timers[k]["_created_mono"])
                self._timers.pop(last_key, None)
                removed = True
        if removed:
            self._wake.set()
        return removed

    def list_timers(self) -> list[dict[str, Any]]:
        now_mono = time.monotonic()
        with self._lock:
            items = [self._snapshot_entry(e, now_mono) for e in self._timers.values()]
        items.sort(key=lambda x: x["remaining_s"])
        return items

    @staticmethod
    def _snapshot_entry(entry: dict[str, Any], now_mono: float) -> dict[str, Any]:
        out = {k: v for k, v in entry.items() if not k.startswith("_")}
        out["remaining_s"] = round(max(0.0, entry["_fire_mono"] - now_mono), 2)
        return out

    def _loop(self) -> None:
        while not self._stop.is_set():
            expired: list[dict[str, Any]] = []
            wait_s = 60.0
            now_mono = time.monotonic()
            with self._lock:
                due_ids = [k for k, v in self._timers.items() if v["_fire_mono"] <= now_mono]
                for k in due_ids:
                    expired.append(self._snapshot_entry(self._timers.pop(k), now_mono))
                if self._timers:
                    next_due = min(v["_fire_mono"] for v in self._timers.values())
                    wait_s = max(0.05, min(60.0, next_due - now_mono))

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

        for attempt in range(5):
            try:
                win32clipboard.OpenClipboard()
                try:
                    if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                        return str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or "")
                    return ""
                finally:
                    win32clipboard.CloseClipboard()
            except Exception as exc:
                if attempt == 4:
                    log.debug("get_clipboard via pywin32 failed after retries: %s", exc)
                time.sleep(0.03)
    except ImportError:
        pass

    res = run_powershell("Get-Clipboard -Raw", timeout_s=5.0, show_window=False)
    return res.stdout.rstrip("\r\n") if res.returncode == 0 else ""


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

    def count(self) -> int:
        with self._lock:
            return len(self._items)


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
