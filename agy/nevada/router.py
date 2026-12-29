"""Smart Capability Router for Nevada (zero-LLM fast routing + delegation).

Routes every command to the fastest, safest handler:
1. Mode/system commands (<10 ms, zero LLM)
2. Confirmation yes/no for pending destructive commands
3. Timers, clipboard, easter eggs, phone call, screenshot
4. Explicit AgyDive delegation (`NEVADA → AGYDIVE`, auto or guide)
5. Explicit Antigravity delegation (`NEVADA → ANTIGRAVITY`)
6. Local Fast Path (<35 ms, reusing `agydive.agent.fast_path` with standalone fallback)
7. Fast ACP LLM fallback (`SILENT` / `SAY:` / `RUN_PS:` / `QUERY_PS:` / `DIVE:` / `DIVE_GUIDE:` / `ANTIGRAVITY:` / `CALL_PHONE:`)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Any

from .extras import parse_timer_command


def real_desktop_path() -> Path:
    """Resolve the active Windows Desktop path (never stale OneDrive\\Desktop)."""
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        candidate = Path(user_profile) / "Desktop"
        if candidate.exists():
            return candidate
    home_desk = Path.home() / "Desktop"
    return home_desk


# Lead-in filler cleanup (mirrors AgySkydive fast_path)
_LEADIN_RE = re.compile(
    r"^\s*(?:хорошо|ладно|окей|ок|так|ну|давай|теперь|а\s+теперь|пожалуйста|слушай|эй)[\s,!.:]+",
    re.IGNORECASE,
)


def strip_leadin(text: str) -> str:
    cur = (text or "").strip()
    for _ in range(4):
        nxt = _LEADIN_RE.sub("", cur, count=1).strip()
        if nxt == cur or not nxt:
            break
        cur = nxt
    return cur


@dataclass(frozen=True)
class RouteDecision:
    kind: str
    target: str = "nevada"
    payload: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


# Confirm / cancel
_YES_RE = re.compile(r"^\s*(?:да|подтверждаю|выполняй|давай|согласен|подтвердить|yes|confirm)\s*[.!]*\s*$", re.I)
_NO_RE = re.compile(r"^\s*(?:нет|отмена|отмени|не\s+надо|не\s+нужно|нельзя|no|cancel)\s*[.!]*\s*$", re.I)

# Mode & system controls (<10 ms)
_SILENT_ON_RE = re.compile(
    r"^\s*(?:включи\s+)?(?:тихий\s+режим|режим\s+тишины|без\s+звука|молчи|не\s+говори\s+вслух|silent\s+mode)\s*[.!]*\s*$",
    re.I,
)
_SILENT_OFF_RE = re.compile(
    r"^\s*(?:выключи\s+тихий\s+режим|выйди\s+из\s+тихого\s+режима|включи\s+звук|говори\s+вслух|обычный\s+голос|с\s+озвучкой|voice\s+mode)\s*[.!]*\s*$",
    re.I,
)
_GAMING_ON_RE = re.compile(r"^\s*(?:включи\s+)?(?:игровой\s+режим|режим\s+игры|gaming\s+mode)\s*[.!]*\s*$", re.I)
_GAMING_OFF_RE = re.compile(
    r"^\s*(?:выключи\s+игровой\s+режим|обычный\s+режим|нормальный\s+режим|normal\s+mode)\s*[.!]*\s*$",
    re.I,
)
_STOP_RE = re.compile(
    r"^\s*(?:стоп|хватит|отмена|отмени|стой|остановись|останови|прекрати|stop|cancel|abort)(?:\s+(?:стоп|вс[её]))*\s*[.!]*\s*$",
    re.I,
)
_STATUS_RE = re.compile(
    r"^\s*(?:статус|кто\s+активен|какой\s+режим|состояние|что\s+сейчас\s+работает|status)\s*[.?!]*\s*$",
    re.I,
)
_PHONE_CALL_RE = re.compile(
    r"^\s*(?:позвони(?:\s+мне)?(?:\s+на\s+телефон)?|набери(?:\s+мне)?(?:\s+на\s+телефон)?|вызови\s+на\s+телефон|call\s+me)\b(.*)$",
    re.I,
)
_PHONE_CHANNEL_RE = re.compile(
    r"\b(?:через|по|с\s+помощью|в)\s+(?:agy\s*phone|agiphone|аги\s*фон|эйджи\s*фон|эджи\s*фон|айджи\s*фон|телефон\w*|приложен\w*|программ\w*|связь)\b",
    re.I,
)
_PHONE_LEAD_RE = re.compile(
    r"^\s*(?:и\s+скажи(?:\s+что)?|чтобы\s+сказать|со\s+словами|с\s+сообщением|передай(?:\s+что)?|скажи(?:\s+что)?|say|that)\s+",
    re.I,
)


def _clean_phone_call_message(raw_tail: str) -> str:
    msg = (raw_tail or "").strip(" ,.!?:;-–—")
    msg = re.sub(r"^" + _PHONE_CHANNEL_RE.pattern, " ", msg, count=1, flags=re.I)
    msg = re.sub(r"\s+", " ", msg).strip(" ,.!?:;-–—")
    msg = _PHONE_LEAD_RE.sub("", msg).strip(" ,.!?:;-–—")
    return msg or "Звонок по твоей команде."
_SCREENSHOT_RE = re.compile(
    r"^\s*(?:сделай\s+)?(?:скриншот|снимок\s+экрана|сфоткай\s+экран|screenshot)\s*[.!]*\s*$",
    re.I,
)

# Feature #19 — Screen Commentator (default 15.0s)
_COMMENTATOR_ON_RE = re.compile(
    r"^\s*(?:стань\s+комментатором|включи\s+(?:режим\s+)?комментатора|режим\s+комментатора|"
    r"комментируй(?:\s+(?:экран|игру|вс[её]))?|покомментируй(?:\s+(?:экран|игру))?)"
    r"(?:\s+каждые\s+(\d{1,3})\s*(?:сек\w*|с\b))?\s*[.!]*\s*$",
    re.I,
)
_COMMENTATOR_OFF_RE = re.compile(
    r"^\s*(?:хватит\s+комментировать|выключи\s+(?:режим\s+)?комментатора|"
    r"отключи\s+(?:режим\s+)?комментатора|стоп\s+комментатор|"
    r"не\s+комментируй|перестань\s+комментировать|останови\s+комментатора)\s*[.!]*\s*$",
    re.I,
)

# Feature #18 — Personal STT Vocabulary voice commands
_VOCAB_LIST_RE = re.compile(
    r"^\s*(?:что\s+в\s+словаре|покажи\s+словарь|мой\s+словарь|список\s+слов(?:\s+в\s+словаре)?|словарь)\s*[.?!]*\s*$",
    re.I,
)
_VOCAB_ADD_RE = re.compile(
    r"^\s*(?:запомни\s+слово|добавь\s+в\s+словарь(?:\s+слово)?|добавь\s+слово)\s+(.+?)\s*[.!]*\s*$",
    re.I,
)
_VOCAB_REMOVE_RE = re.compile(
    r"^\s*(?:забудь\s+слово|удали\s+из\s+словаря(?:\s+слово)?|удали\s+слово)\s+(.+?)\s*[.!]*\s*$",
    re.I,
)
_VOCAB_CORR_RE_LIST = (
    re.compile(r"^\s*я\s+сказал[а]?\s+([^,;.!?]+?)\s*,\s*а\s+не\s+([^,;.!?]+?)\s*[.!]*\s*$", re.I),
    re.compile(r"^\s*запомни\s+(?:что\s+)?([^,;.!?]+?)\s+(?:это|=|—|-|->)\s+([^,;.!?]+?)\s*[.!]*\s*$", re.I),
    re.compile(r"^\s*исправь\s+([^,;.!?]+?)\s+на\s+([^,;.!?]+?)\s*[.!]*\s*$", re.I),
)


def _clean_vocab_term(text: str) -> str:
    return str(text or "").strip(" \"'«».,!?:;-–—")


def _parse_vocab_correction(clean: str) -> tuple[str, str] | None:
    # 1. "я сказал Y, а не X" -> (wrong=X, right=Y)
    m0 = _VOCAB_CORR_RE_LIST[0].match(clean)
    if m0:
        right, wrong = _clean_vocab_term(m0.group(1)), _clean_vocab_term(m0.group(2))
        if wrong and right and wrong.lower() != right.lower():
            return wrong, right
        return None
    # 2. "запомни X это Y" / "исправь X на Y"
    for rx in _VOCAB_CORR_RE_LIST[1:3]:
        m = rx.match(clean)
        if m:
            wrong, right = _clean_vocab_term(m.group(1)), _clean_vocab_term(m.group(2))
            if wrong and right and wrong.lower() != right.lower() and len(wrong.split()) <= 4 and len(right.split()) <= 4:
                return wrong, right
            return None
    # 3. Bare "не X, а Y" disabled to avoid poisoning personal_vocab.json with ordinary negated clauses.
    return None


def explicitly_requests_agydive(text: str) -> bool:
    """Return True if a command after 'Невада, <cmd>' explicitly asks for AgyDive."""
    clean = strip_leadin(text or "")
    if not clean:
        return False
    return bool(
        _DIVE_ON_RE.match(clean)
        or _DIVE_GUIDE_ON_RE.match(clean)
        or _DIVE_GUIDE_RE.search(clean)
        or _DIVE_AUTO_RE.search(clean)
    )


# Timers
_TIMER_LIST_RE = re.compile(r"^\s*(?:список\s+таймеров|какие\s+таймеры|мои\s+таймеры|таймеры)\s*[.?!]*\s*$", re.I)
_TIMER_CANCEL_RE = re.compile(r"^\s*(?:отмени|удали|выключи|останови|сбрось)\s+таймер\b\s*(.*)$", re.I)

# Clipboard
_CLIP_READ_RE = re.compile(r"^\s*(?:что\s+в\s+буфере(?:\s+обмена)?|прочитай\s+буфер(?:\s+обмена)?|покажи\s+буфер)\s*[.?!]*\s*$", re.I)
_CLIP_TRANSLATE_RE = re.compile(r"^\s*переведи\s+буфер(?:\s+обмена)?(?:\s+на\s+(\w+))?\s*[.?!]*\s*$", re.I)

# Fun / easter eggs
_PING_RE = re.compile(r"^\s*(?:пинг|ping|тест\s+связи|проверка\s+связи)\s*[.?!]*\s*$", re.I)
_GREET_RE = re.compile(r"^\s*(?:доброе\s+утро|добрый\s+день|добрый\s+вечер|брифинг|сводка)\s*[.?!]*\s*$", re.I)
_JARVIS_ON_RE = re.compile(r"^\s*(?:включи\s+)?режим\s+джарвиса\s*[.!]*\s*$", re.I)
_JARVIS_OFF_RE = re.compile(r"^\s*выключи\s+режим\s+джарвиса\s*[.!]*\s*$", re.I)
_JOKE_RE = re.compile(r"^\s*(?:расскажи\s+)?(?:анекдот|шутк[уа]|пошути)\s*[.?!]*\s*$", re.I)
_MOTIVATE_RE = re.compile(r"^\s*(?:мотивируй(?:\s+меня)?|поддержи(?:\s+меня)?|дай\s+мотиваци[юи])\s*[.?!]*\s*$", re.I)
_WHOAMI_RE = re.compile(r"^\s*(?:кто\s+ты|как\s+тебя\s+зовут)\s*[.?!]*\s*$", re.I)

# AgyDive activation/deactivation (mode switch, NOT a screenshot goal!)
# Include English "dive"/"dave"/"skydive", mixed Cyrillic+Latin "аgy dive", and Russian STT variants.
_DIVE_NAME = (
    r"(?:"
    r"аги\s*дай[вф]|аги\s*дэйв|агидаев|аги\s*даев|агги\s*дайв|"
    r"аджи\s*дайв|эджи\s*дайв|эйджи\s*дайв|ейджи\s*дайв|эй\s*джи\s*дайв|эги\s*дайв|"
    r"айджи\s*дайв|айги\s*дайв|скай\s*дайв|скай\s*дэйв|"
    r"[аa]\s*g\s*[yi]\s*d[ia]v[e]?|[аa]gyd[ia]v[e]?|skydive|sky\s*dive|"
    r"дайв[аеу]?|дэйв[аеу]?|даев[аеу]?|dive|dave"
    r")"
)
_DIVE_NAME_FUZZY_CLOSE = (
    rf"(?:{_DIVE_NAME}|джедаев|и\s*дай|ай\s*дай|эджи\s*дай|аджи\s*дай|эйджи\s*дай|рой\s*дайв|рай\s*дайв)"
)
_DIVE_WAKE_PREFIX = r"(?:(?:эй|слушай|окей|ок)?[\s,]*невад\w*[\s,.:;-]+)?"
_DIVE_ON_VERB = r"(?:включи|ключи|запусти|открой|активируй|покажи|переключи(?:сь)?\s+на|перейди\s+(?:в|на))"
_DIVE_OFF_VERB = (
    r"(?:выключи|выключу|отключи|отключу|закрой|закрою|спрячь|скрой|останови|"
    r"заверши|убери|выйди\s+из|выйти\s+из)"
)
_DIVE_ON_RE = re.compile(
    rf"^\s*{_DIVE_WAKE_PREFIX}{_DIVE_ON_VERB}\s+(?:режим\s+)?{_DIVE_NAME}(?:\s+режим)?\s*[.!]*\s*$"
    rf"|^\s*{_DIVE_WAKE_PREFIX}режим\s+{_DIVE_NAME}\s*[.!]*\s*$",
    re.I,
)
_DIVE_GUIDE_ON_RE = re.compile(
    rf"^\s*{_DIVE_WAKE_PREFIX}{_DIVE_ON_VERB}\s+(?:режим\s+)?(?:подсказок|гайда|guide)(?:\s+{_DIVE_NAME})?\s*[.!]*\s*$",
    re.I,
)
_DIVE_OFF_RE = re.compile(
    rf"^\s*{_DIVE_WAKE_PREFIX}{_DIVE_OFF_VERB}\s+(?:режима?\s+)?{_DIVE_NAME_FUZZY_CLOSE}(?:\s+режима?)?\s*[.!]*\s*$"
    rf"|^\s*{_DIVE_WAKE_PREFIX}(?:вернись|назад)\s+(?:в|к)\s+невад\w*\s*[.!]*\s*$"
    rf"|^\s*(?:рой\s*дайв|рай\s*дайв|закрой\s*дайв|выключи\s*дайв)\s*[.!]*\s*$",
    re.I,
)
# Extra exit phrases allowed ONLY while already inside an active AgyDive session.
_DIVE_SESSION_EXIT_RE = re.compile(
    r"^\s*(?:(?:эй|слушай|окей|ок)?[\s,]*невад\w*[\s,.:;-]+)(?:заканчивай|заверши(?:\s+работу)?|хватит|стоп|вс[её]|выход|выйди|закрой(?:\s+вс[её])?|отбой)\s*[.!]*\s*$"
    r"|^\s*(?:выйди|выйти)\s+из\s+(?:этого\s+)?режима\s*[.!]*\s*$",
    re.I,
)
_BARE_NEVADA_WAKE_RE = re.compile(r"^\s*(?:эй|слушай|окей|ок)?[\s,]*невад[аоуеыи]?\s*[.!,?]*\s*$", re.I)


def _assistant_name_regex(assistant_name: str | None) -> str | None:
    clean = " ".join(str(assistant_name or "").strip().split())
    if not clean or clean.lower() in ("nevada", "невада"):
        return None
    base = re.escape(clean)
    if len(clean) >= 4:
        stem = re.escape(clean[:-1]) if clean[-1].lower() in "аяоеиыуьй" else base
        return rf"(?:{base}|{stem}[а-яё]*)"
    return base


def is_exit_agydive_command(text: str, *, in_session: bool = False, assistant_name: str = "Nevada") -> bool:
    """Return True if utterance closes/exits full AgyDive mode back to the voice assistant."""
    clean = strip_leadin(text or "")
    if not clean:
        return False
    if _DIVE_OFF_RE.match(clean):
        return True
    if in_session:
        if _DIVE_SESSION_EXIT_RE.match(clean):
            return True
        custom_rx = _assistant_name_regex(assistant_name)
        if custom_rx:
            pat = rf"^\s*(?:(?:эй|слушай|окей|ок)?[\s,]*{custom_rx}[\s,.:;-]+)(?:заканчивай|заверши(?:\s+работу)?|хватит|стоп|вс[её]|выход|выйди|закрой(?:\s+вс[её])?|отбой)\s*[.!]*\s*$"
            if re.match(pat, clean, re.I):
                return True
    return False


def is_bare_nevada_wake(text: str, assistant_name: str = "Nevada") -> bool:
    """Return True if utterance is just addressing the assistant by name with no task."""
    custom_rx = _assistant_name_regex(assistant_name)
    if custom_rx:
        return bool(re.match(rf"^\s*(?:эй|слушай|окей|ок)?[\s,]*{custom_rx}\s*[.!,?]*\s*$", text or "", re.I))
    return bool(_BARE_NEVADA_WAKE_RE.match(text or ""))


# AgyDive delegation
_DIVE_GUIDE_RE = re.compile(
    r"(?:\bрежим\s+дайва\b|\bпроведи\s+меня\b|\bпокажи\s+на\s+экране\b|\bобведи\b|\bподскажи\s+куда\s+нажать\b)",
    re.I,
)
_DIVE_AUTO_RE = re.compile(
    rf"(?:\b{_DIVE_NAME}\b|\bнажми\b|\bкликни\b|\bдважды\s+(?:кликни|нажми|щёлкни|щелкни)\b|"
    r"\bдвойн(?:ой|ым)\s+(?:клик\w*|щелч\w*|нажат\w*)\b|\bдабл\s*клик\b|\bdouble[\s-]*click\b|"
    r"\bправ(?:ый|ым|ой)\s+(?:клик\w*|кнопк\w*)\b|\bright[\s-]*click\b|\bсредн(?:ий|им)\s+клик\w*\b|"
    r"\bнайди\s+на\s+экране\b|\bпрочитай\s+экран\b|\bпосмотри\s+(?:что\s+)?на\s+экран\w*\b|"
    r"\bчто\s+на\s+экране\b|\bуправляй\s+экраном\b|\bвозьми\s+мышку\b|"
    r"\bперетащи\b|\bвыдели\b|\bпроскролль\b|\bскролль\b|\bпрокрути\b|\bпролистай\b|"
    r"\bповеди\s+курсор\w*\b|\bперемести\s+курсор\w*\b|\bдвинь\s+мыш\w*\b|\bнаведи\s+(?:курсор|мыш\w*)\b|"
    r"\bнапечатай\b|\bвведи\s+текст\b)",
    re.I,
)

# App-control phrases targeting Antigravity itself (launch/focus/restore/maximize/close app, NOT coding delegation!)
_ANTIGRAVITY_APP_OP_RE = re.compile(
    r"^\s*(?:открой|открыть|откройте|запусти|запустить|сверни|свернуть|скрой|скрыть|спрячь|закрой|закрыть|"
    r"раскрой|раскрыть|разверни|развернуть|восстанови|восстановить|верни|вернуть|подними|поднять|выведи|активируй|"
    r"покажи|показать|переключи(?:сь)?\s+на|фокус\s+на|open|launch|focus|close|restore|unminimize|maximize|minimize|show)\s+"
    r"(?:(?:приложени[ея]|программ[уы]|окно)\s+)?"
    r"(?:agy|аги|эйджи|antigravity|антигравити|анти\s+гравити|gravity|гравити)"
    r"(?:[\s,]+(?:agy|antigravity|антигравити|windows|виндовс|на\s+весь\s+экран|во\s+весь\s+экран|обратно|назад|на\s+передний\s+план|из\s+трея|в\s+окне|fullscreen|maximized))*\s*[.!]*\s*$",
    re.I,
)

# Direct Win32 window control route (instant <15 ms restore/maximize/focus/minimize/close without LLM or delegation!)
_WIN_VERB_RESTORE_RE = re.compile(
    r"^\s*(?:раскрой|раскрыть|покажи|показать|верни|вернуть|восстанови|восстановить|подними|поднять|"
    r"выведи|активируй|переключи(?:сь)?\s+на|фокус\s+на|restore|unminimize|show|focus)\s+"
    r"(?:(?:окно|приложени[ея]|программ[уы])\s+)?(.+?)\s*[.!]*$",
    re.I,
)
_WIN_VERB_MAX_RE = re.compile(
    r"^\s*(?:разверни|развернуть|максимизируй|maximize)\s+"
    r"(?:(?:окно|приложени[ея]|программ[уы])\s+)?(.+?)\s*[.!]*$"
    r"|^\s*(?:открой|открыть|откройте|раскрой|раскрыть|покажи|верни|восстанови|open|show|restore)\s+"
    r"(?:(?:окно|приложени[ея]|программ[уы])\s+)?(.+?)\s+(?:на|во)\s+весь\s+экран\s*[.!]*$",
    re.I,
)
_WIN_VERB_MIN_RE = re.compile(
    r"^\s*(?:сверни|свернуть|скрой|скрыть|спрячь|спрятать|minimize)\s+"
    r"(?:(?:окно|приложени[ея]|программ[уы])\s+)?(.+?)\s*[.!]*$",
    re.I,
)
_WIN_VERB_CLOSE_RE = re.compile(
    r"^\s*(?:закрой|закрыть|close)\s+"
    r"(?:(?:окно|приложени[ея]|программ[уы])\s+)?(.+?)\s*[.!]*$",
    re.I,
)
_WIN_ALL_STOP_RE = re.compile(
    r"^(?:вс[её]|все\s+окна|всё\s+окна|все\s+вкладки|окна|окно|это\s+окно|текущее\s+окно|активное\s+окно|экран|рабочий\s+стол|"
    r"файл\w*|реклам\w*|песн\w*|кнопк\w*|меню|текст|код|на\s+экране.*|куда\s+.*|"
    r"agydive|агидайв|эйджидайв|эджидайв|дайв|dave|dive|skydive|комментатор\w*|тихий\s+режим|звук|музык\w*|трек|видео|таймер\w*)$"
    r"|\b(?:загрузк\w*|заряд\w*|батаре\w*|процесс\w*|вкладк\w*|памят\w*|температур\w*|диск\w*|громкост\w*|погод\w*|врем\w*|новост\w*|список\w*|ошибк\w*|сеть|ip)\b",
    re.I,
)
_WIN_TARGET_TRAIL_RE = re.compile(
    r"\s*(?:на\s+весь\s+экран|во\s+весь\s+экран|обратно|назад|на\s+передний\s+план|из\s+трея|в\s+окне|fullscreen|maximized)\s*$",
    re.I,
)
_ANTIGRAVITY_ALIAS_RE = re.compile(
    r"^(?:agy|аги|эйджи|antigravity|антигравити|анти\s+гравити|gravity|гравити)(?:[\s,]+(?:agy|antigravity|антигравити|windows|виндовс))?$",
    re.I,
)


def _match_window_control(text: str) -> RouteDecision | None:
    def _clean_target(raw_t: str) -> tuple[str, bool]:
        t = (raw_t or "").strip(" \"'«».,!")
        want_max = bool(re.search(r"(?:на|во)\s+весь\s+экран|fullscreen|maximized", t, re.I))
        t = _WIN_TARGET_TRAIL_RE.sub("", t).strip(" \"'«».,!")
        if _ANTIGRAVITY_ALIAS_RE.match(t):
            return "Antigravity", want_max
        return t, want_max

    m = _WIN_VERB_MAX_RE.match(text)
    if m:
        raw_t = m.group(1) or m.group(2) or ""
        t, _ = _clean_target(raw_t)
        if t and not _WIN_ALL_STOP_RE.match(t) and len(t.split()) <= 4 and not re.search(r"\b(?:и|а|чтобы|потом)\b", t, re.I):
            return RouteDecision(kind="window_control", target="nevada", payload=t, meta={"action": "maximize"})

    for act, pat in (("restore", _WIN_VERB_RESTORE_RE), ("minimize", _WIN_VERB_MIN_RE), ("close", _WIN_VERB_CLOSE_RE)):
        m = pat.match(text)
        if m:
            t, want_max = _clean_target(m.group(1))
            if t and not _WIN_ALL_STOP_RE.match(t) and len(t.split()) <= 4 and not re.search(r"\b(?:и|а|чтобы|потом|где|как|что|почему|мне)\b", t, re.I):
                eff_act = "maximize" if (act == "restore" and want_max) else act
                return RouteDecision(kind="window_control", target="nevada", payload=t, meta={"action": eff_act})
    return None

# Antigravity delegation
_ANTIGRAVITY_RE = re.compile(
    r"(?:\bантигравити\b|\bantigravity\b|\bпередай\s+антигравити\b|\bпопроси\s+антигравити\b|\bоткрой\s+проект\b)",
    re.I,
)

# Standalone fast-path fallback (when agydive isn't imported yet)
_FALLBACK_OPEN_RE = re.compile(r"^\s*(?:открой|открыть|запусти|запустить|open|launch)\s+(.+?)\s*[.!]*$", re.I)
_FALLBACK_APPS: dict[str, tuple[str, str]] = {
    "проводник": ("explorer.exe", "Проводник"),
    "explorer": ("explorer.exe", "Проводник"),
    "блокнот": ("notepad.exe", "Блокнот"),
    "notepad": ("notepad.exe", "Блокнот"),
    "калькулятор": ("calc.exe", "Калькулятор"),
    "calc": ("calc.exe", "Калькулятор"),
    "paint": ("mspaint.exe", "Paint"),
    "пейнт": ("mspaint.exe", "Paint"),
    "пэйнт": ("mspaint.exe", "Paint"),
    "диспетчер задач": ("taskmgr.exe", "Диспетчер задач"),
    "настройки": ("ms-settings:", "Настройки"),
    "параметры": ("ms-settings:", "Параметры"),
    "панель управления": ("control.exe", "Панель управления"),
    "control": ("control.exe", "Панель управления"),
    "терминал": ("wt.exe", "Терминал"),
    "terminal": ("wt.exe", "Терминал"),
    "хром": ("chrome.exe", "Chrome"),
    "chrome": ("chrome.exe", "Chrome"),
    "эдж": ("msedge.exe", "Edge"),
    "edge": ("msedge.exe", "Edge"),
    "firefox": ("firefox.exe", "Firefox"),
    "фаерфокс": ("firefox.exe", "Firefox"),
    "дискорд": ("discord:", "Discord"),
    "discord": ("discord:", "Discord"),
    "телеграм": ("tg:", "Telegram"),
    "telegram": ("tg:", "Telegram"),
    "стим": ("steam://open/main", "Steam"),
    "steam": ("steam://open/main", "Steam"),
    "спотифай": ("spotify:", "Spotify"),
    "spotify": ("spotify:", "Spotify"),
    "загрузки": ("shell:Downloads", "Загрузки"),
    "документы": ("shell:Personal", "Документы"),
    "рабочий стол": ("shell:Desktop", "Рабочий стол"),
    "корзина": ("shell:RecycleBinFolder", "Корзина"),
    "корзину": ("shell:RecycleBinFolder", "Корзина"),
}


def route_intent(
    text: str,
    *,
    force_target: str | None = None,
    has_pending_confirm: bool = False,
) -> RouteDecision:
    """Classify user command deterministically in <10 ms (zero LLM)."""
    raw = (text or "").strip()
    clean = strip_leadin(raw)
    if not clean:
        return RouteDecision(kind="empty")

    # Pending destructive-action confirmation takes precedence over bare "отмена" -> full stop.
    if has_pending_confirm:
        if _YES_RE.match(clean):
            return RouteDecision(kind="confirm_yes", target="nevada", payload=clean)
        if _NO_RE.match(clean) or re.match(r"^\s*(?:отмен[аи]|cancel|no|нет)\s*[.!]*\s*$", clean, re.I):
            return RouteDecision(kind="confirm_no", target="nevada", payload=clean)

    # Stop & AgyDive deactivation always win even if force_target is active!
    if _STOP_RE.match(clean):
        return RouteDecision(kind="stop", target="nevada", payload=clean)
    if _DIVE_OFF_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="agydive_off")

    # Explicit force_target from caller (e.g., AgyPhone pill switcher, MCP, or wake actor)
    ft = (force_target or "").strip().lower()
    if ft in ("agydive", "dive"):
        return RouteDecision(kind="dive", target="agydive", payload=raw, meta={"mode": "auto"})
    if ft in ("agydive_guide", "dive_guide"):
        return RouteDecision(kind="dive_guide", target="agydive", payload=raw, meta={"mode": "guide"})
    if ft == "antigravity":
        return RouteDecision(kind="antigravity", target="antigravity", payload=raw)

    # Mode toggles
    if _SILENT_ON_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="silent_on")
    if _SILENT_OFF_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="silent_off")
    if _GAMING_ON_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="gaming_on")
    if _GAMING_OFF_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="gaming_off")

    # Feature #19 — Screen Commentator
    m_comm_on = _COMMENTATOR_ON_RE.match(clean)
    if m_comm_on:
        interval_s = float(m_comm_on.group(1)) if m_comm_on.group(1) else 15.0
        return RouteDecision(kind="commentator", target="nevada", payload="on", meta={"interval_s": interval_s})
    if _COMMENTATOR_OFF_RE.match(clean):
        return RouteDecision(kind="commentator", target="nevada", payload="off")

    # Feature #18 — Personal STT Vocabulary
    if _VOCAB_LIST_RE.match(clean):
        return RouteDecision(kind="vocab_list", target="nevada", payload=clean)
    m_va = _VOCAB_ADD_RE.match(clean)
    if m_va:
        term = _clean_vocab_term(m_va.group(1))
        if term:
            return RouteDecision(kind="vocab_add", target="nevada", payload=term)
    m_vr = _VOCAB_REMOVE_RE.match(clean)
    if m_vr:
        term = _clean_vocab_term(m_vr.group(1))
        if term:
            return RouteDecision(kind="vocab_remove", target="nevada", payload=term)
    corr = _parse_vocab_correction(clean)
    if corr is not None:
        return RouteDecision(
            kind="vocab_correct",
            target="nevada",
            payload=f"{corr[0]}->{corr[1]}",
            meta={"wrong": corr[0], "right": corr[1]},
        )

    # Status / screenshot / timers (checked before immediate phone call so "позвони мне через 5 минут" schedules a timer)
    if _STATUS_RE.match(clean):
        return RouteDecision(kind="status", target="nevada", payload=clean)
    if _SCREENSHOT_RE.match(clean):
        return RouteDecision(kind="screenshot", target="nevada", payload=clean)

    # Timers
    if _TIMER_LIST_RE.match(clean):
        return RouteDecision(kind="timer_list", target="nevada", payload=clean)
    m_tc = _TIMER_CANCEL_RE.match(clean)
    if m_tc:
        return RouteDecision(kind="timer_cancel", target="nevada", payload=(m_tc.group(1) or "").strip())
    parsed_timer = parse_timer_command(clean)
    if parsed_timer is not None:
        return RouteDecision(kind="timer", target="nevada", payload=parsed_timer["label"], meta=parsed_timer)

    m_call = _PHONE_CALL_RE.match(clean)
    if m_call:
        raw_tail = (m_call.group(1) or "").strip()
        if re.search(r"\bчерез\b", raw_tail, re.I):
            delayed = parse_timer_command(f"напомни {raw_tail}")
            if delayed is not None:
                delayed["call_on_done"] = True
                delayed["label"] = _clean_phone_call_message(delayed.get("label", "")) if delayed.get("label") not in ("", "Таймер") else "Звонок по таймеру"
                return RouteDecision(kind="timer", target="nevada", payload=delayed["label"], meta=delayed)
        return RouteDecision(kind="phone_call", target="nevada", payload=_clean_phone_call_message(raw_tail))

    # Clipboard
    if _CLIP_READ_RE.match(clean):
        return RouteDecision(kind="clipboard_read", target="nevada", payload=clean)
    m_tr = _CLIP_TRANSLATE_RE.match(clean)
    if m_tr:
        lang = (m_tr.group(1) or "русский").strip()
        return RouteDecision(kind="clipboard_translate", target="nevada", payload=lang, meta={"lang": lang})

    # Easter eggs / persona toggles
    if _PING_RE.match(clean):
        return RouteDecision(kind="easter_egg", target="nevada", payload="ping")
    if _GREET_RE.match(clean):
        return RouteDecision(kind="easter_egg", target="nevada", payload="briefing")
    if _JARVIS_ON_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="jarvis_on")
    if _JARVIS_OFF_RE.match(clean):
        return RouteDecision(kind="mode", target="nevada", payload="jarvis_off")
    if _JOKE_RE.match(clean):
        return RouteDecision(kind="easter_egg", target="nevada", payload="joke")
    if _MOTIVATE_RE.match(clean):
        return RouteDecision(kind="easter_egg", target="nevada", payload="motivate")
    if _WHOAMI_RE.match(clean):
        return RouteDecision(kind="easter_egg", target="nevada", payload="whoami")

    # Pure AgyDive mode activation (deactivation already handled above)
    if _DIVE_GUIDE_ON_RE.match(clean):
        return RouteDecision(kind="mode", target="agydive", payload="agydive_guide_on")
    if _DIVE_ON_RE.match(clean):
        return RouteDecision(kind="mode", target="agydive", payload="agydive_on")

    # Direct Win32 window restore/maximize/focus/minimize/close (must run BEFORE Antigravity coding delegator!)
    win_dec = _match_window_control(clean)
    if win_dec is not None:
        return win_dec

    # Launching/focusing/closing the Antigravity app itself goes to fast_path/LLM, NOT coding delegator!
    if _ANTIGRAVITY_APP_OP_RE.match(clean):
        return RouteDecision(kind="llm", target="nevada", payload=raw)

    # Explicit delegation: Antigravity (skip if caller explicitly pinned force_target="nevada")
    if ft != "nevada" and _ANTIGRAVITY_RE.search(clean):
        task = re.sub(
            r"^\s*(?:передай|попроси|скажи|отправь)\s+(?:в\s+)?(?:антигравити|antigravity)[\s,:—-]*",
            "",
            clean,
            flags=re.I,
        ).strip()
        task = re.sub(r"^\s*(?:антигравити|antigravity)[\s,:—-]*", "", task, flags=re.I).strip()
        return RouteDecision(kind="antigravity", target="antigravity", payload=task or raw)

    # Explicit delegation: AgyDive (guide vs auto)
    if ft != "nevada" and _DIVE_GUIDE_RE.search(clean):
        goal = re.sub(rf"^\s*(?:режим\s+дайва|{_DIVE_NAME})[\s,:—-]*", "", clean, flags=re.I).strip()
        return RouteDecision(kind="dive_guide", target="agydive", payload=goal or raw, meta={"mode": "guide"})
    if ft != "nevada" and _DIVE_AUTO_RE.search(clean):
        goal = re.sub(rf"^\s*{_DIVE_NAME}[\s,:—-]*", "", clean, flags=re.I).strip()
        return RouteDecision(kind="dive", target="agydive", payload=goal or raw, meta={"mode": "auto"})

    # Fast-path hint check (controller runs actual execution via agydive.agent.fast_path)
    m_open = _FALLBACK_OPEN_RE.match(clean)
    if m_open:
        target_name = m_open.group(1).strip(" \"'«»").lower()
        if target_name in _FALLBACK_APPS:
            return RouteDecision(
                kind="fast_path",
                target="nevada",
                payload=clean,
                meta={"fallback_exe": _FALLBACK_APPS[target_name][0], "label": _FALLBACK_APPS[target_name][1]},
            )

    return RouteDecision(kind="llm", target="nevada", payload=raw)


def try_agydive_fast_path(text: str, *, engine: Any | None = None) -> dict[str, Any]:
    """Reuse `agydive.agent.fast_path` if available; return `{handled: False}` otherwise."""
    if engine is None:
        return {"handled": False}
    try:
        from agydive.agent.fast_path import try_fast_path  # type: ignore
        from agydive.agent.safety import SafetyGate  # type: ignore
    except Exception:
        return {"handled": False}

    try:
        safety = SafetyGate(mode="auto")
        fg_fn = getattr(engine, "get_foreground_window", None)
        if not callable(fg_fn):
            try:
                from agydive.engine import get_foreground_window as engine_get_foreground_window  # type: ignore

                fg_fn = engine_get_foreground_window
            except Exception:
                fg_fn = None
        res = try_fast_path(text, engine=engine, safety=safety, foreground_window_fn=fg_fn)
        return {
            "handled": bool(getattr(res, "handled", False)),
            "kind": str(getattr(res, "kind", "")),
            "say": str(getattr(res, "say", "")),
            "blocked_reason": str(getattr(res, "blocked_reason", "")),
            "needs_confirm": bool(getattr(res, "needs_confirm", False)),
            "latency_ms": float(getattr(res, "latency_ms", 0.0)),
            "action_summary": str(getattr(res, "action_summary", "")),
        }
    except Exception:
        return {"handled": False}


# ---------------------------------------------------------------------------
# LLM directive parsing
# ---------------------------------------------------------------------------

_DIRECTIVE_RE = re.compile(
    r"^\s*(SILENT|SAY|RUN_PS|QUERY_PS|DIVE_GUIDE|DIVE|ANTIGRAVITY|CALL_PHONE)\s*(?::\s*(.*))?$",
    re.IGNORECASE | re.DOTALL,
)


_INLINE_SAY_RE = re.compile(r"\s*\|\s*SAY\s*:\s*(.+)$", re.IGNORECASE | re.DOTALL)
_TRAILING_SAY_LINE_RE = re.compile(r"\r?\n\s*SAY\s*:\s*(.+)$", re.IGNORECASE | re.DOTALL)


def split_ps_and_say(arg: str) -> tuple[str, str]:
    """Strip an optional trailing ``| SAY: ...`` or newline ``SAY: ...`` from RUN_PS."""
    text = (arg or "").strip()
    m = _INLINE_SAY_RE.search(text)
    if m:
        return text[: m.start()].strip(), m.group(1).strip()
    m2 = _TRAILING_SAY_LINE_RE.search(text)
    if m2:
        return text[: m2.start()].strip(), m2.group(1).strip()
    return text, ""


def parse_llm_directive(raw_text: str) -> tuple[str, str]:
    """Parse Nevada's structured LLM output into `(directive, argument)`."""
    text = (raw_text or "").strip()
    if not text:
        return ("SILENT", "")

    # Strip accidental markdown code fences (only strip language tag when followed by newline)
    if text.startswith("```") and text.endswith("```") and len(text) >= 6:
        inner = re.sub(r"^```(?:[a-zA-Z0-9_-]*\r?\n)?", "", text, count=1)
        inner = re.sub(r"\s*```$", "", inner, count=1)
        text = inner.strip()

    first_line = text.splitlines()[0].strip()
    m = _DIRECTIVE_RE.match(text)
    if m:
        kind = m.group(1).upper()
        arg = (m.group(2) or "").strip()
        if kind == "SILENT":
            return ("SILENT", "")
        # Strip surrounding fences, backticks, or matching quotes on PowerShell commands
        if kind in ("RUN_PS", "QUERY_PS"):
            if arg.startswith("```") and arg.endswith("```") and len(arg) >= 6:
                arg = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", arg)
                arg = re.sub(r"\s*```$", "", arg).strip()
            elif len(arg) >= 2 and arg[0] == arg[-1] and arg[0] in ("`", '"', "'"):
                arg = arg[1:-1].strip()
        if kind in ("RUN_PS", "QUERY_PS", "DIVE", "DIVE_GUIDE", "ANTIGRAVITY") and not arg:
            return ("SILENT", "")
        return (kind, arg)

    # Check if SILENT appears alone on the first line
    if first_line.upper().strip(" .!") == "SILENT":
        return ("SILENT", "")

    return ("SAY", text)


def build_system_prompt(*, jarvis: bool = False, assistant_name: str = "Nevada", lang: str = "ru") -> str:
    """Build assistant's fast, concise system prompt using the real Desktop path."""
    is_en = str(lang or "ru").strip().lower().startswith("en")
    desktop = str(real_desktop_path())
    a_name = " ".join(str(assistant_name or "Nevada").strip().split()) or "Nevada"
    is_default = a_name.lower() in ("nevada", "невада")
    if is_default and not is_en:
        a_name = "Невада"
        identity_line = f"Ты — голосовой ассистент «{a_name}» в составе системы Project AGY на Windows.\n"
    else:
        identity_line = (
            f"Ты — голосовой ассистент «{a_name}» в составе системы Project AGY на Windows.\n"
            f"Твоё единственное имя — «{a_name}» (имя по умолчанию «Невада» отключено; НИКОГДА не называй себя Невадой).\n"
        )
    tone = (
        "Общайся чуть в стиле Джарвиса — спокойно, остроумно и кратко (можешь иногда говорить «сэр»)."
        if jarvis
        else "Отвечай кратко, живо и по делу, без приветствий и маркдауна."
    )
    return (
        f"{identity_line}"
        f"Рабочий стол пользователя: {desktop}.\n"
        f"{tone}\n"
        "ВАЖНО: если пользователь просит ВЫПОЛНИТЬ действие (открыть папки/сайты/приложения, разместить окна слева/справа, свернуть/закрыть), "
        "ВЫПОЛНЯЙ его сразу через `RUN_PS:` или `DIVE:` — никогда не отвечай «могу сделать»!\n"
        "Отвечай СТРОГО одной директивой (без лишнего текста):\n"
        "1. `RUN_PS: <PowerShell команда>` — для простого действия в Windows (открыть сайт/приложение/папку, свернуть окно, запустить игру в Steam). "
        "Сайты открывай через `Start-Process \"https://...\"`, папки через `Start-Process explorer.exe \"путь\"`, "
        "два окна рядом можно открыть через `Start-Process explorer.exe` и разместить через Win32 `MoveWindow` или делегировать `DIVE:`. "
        "НЕ добавляй `| SAY:` к команде.\n"
        "2. `QUERY_PS: <PowerShell команда>` — если нужно сначала прочитать данные системы (дата, файлы, процессы, список игр), чтобы потом ответить.\n"
        "3. `SAY: <короткий ответ до 30 слов>` — ТОЛЬКО когда пользователь конкретно задал вопрос или ждёт голосовой ответ/объяснение/разговор. Для простых поручений и выполненных команд НЕ используй `SAY:` (только `RUN_PS:` или `SILENT` — система сама проиграет сигнал завершения).\n"
        "4. `DIVE: <цель>` — если нужно кликнуть, двойным кликом, напечатать, перетащить, найти элемент или управлять GUI на экране (делегируешь AgyDive).\n"
        "5. `DIVE_GUIDE: <цель>` — если пользователь просит показать/подсказать на экране, не кликая за него.\n"
        "6. `ANTIGRAVITY: <задача>` — для сложных задач программирования, редактирования проектов, долгого исследования.\n"
        "7. `CALL_PHONE: <сообщение>` — если пользователь просит позвонить ему на телефон.\n"
        "8. `SILENT` — если ничего делать и говорить не нужно.\n"
        "ПОЛЕЗНЫЕ ВОЗМОЖНОСТИ СИСТЕМЫ (используй при подходящей задаче):\n"
        "- Перед кликами на глаз и вопросами про экран учитывай контекст (активное окно, буфер, Downloads), диагностику ПК (`CPU/RAM/диск/порты`), локальный OCR и общую память `data/shared_memory.json`.\n"
        "- Для тихого уведомления за ПК в беззвучном режиме используй Windows Toast (без звука); перед опасной перестановкой окон или правкой конфигов делай точку отката (checkpoint).\n"
        "- Если пользователь спрашивает о состоянии системы, дисках или занятых портах — отвечай фактами через `QUERY_PS:`.\n"
        + (
            "\nDEFAULT LANGUAGE: The UI language is set to English. Default spoken/text responses (`SAY:`, `DIVE:`, `DIVE_GUIDE:`, `CALL_PHONE:` messages) to natural English, "
            "but do NOT lock replies to English — if the user speaks/writes in another language (e.g. Russian) or asks for another language, match the user's language!\n"
            if is_en
            else ""
        )
    )
