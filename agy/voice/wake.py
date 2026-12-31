"""Smart wake-word detector with fuzzy matching, context guard, and clean command extraction.

Fixes all false-positive and stripping bugs observed in legacy `nevada.log`:
- Rejects casual homophones / negations: "не вода", "не воды", "ни вода", "не вадо весит",
  "ливана", "левада", "невода", "не надо", "неважно".
- Rejects quoted / reported / geographic mid-sentence mentions:
  "И ты, короче, говоришь: «Невада».", "Вчера я был в штате Невада".
- Requires one of:
  1. Phrase/clause start ("Невада, открой YouTube", "Ладно. Невада, выключи звук")
  2. Explicit attention prefix ("Эй, Невада, ...", "Слушай, Невада ...", "Окей Невада ...")
  3. Short standalone utterance ("Невада.", "Ну Невада")
  4. Short trailing address ("Открой YouTube, Невада.")
- Cleanly strips the EXACT matched wake span (plus any leading attention prefix) with zero
  `idx < 15` bug, returning the command cleanly whether it came after OR before the wake word.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import threading
from typing import Iterable

from .audio_utils import repair_mixed_cyrillic_latin

_TOKEN_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9]+(?:-[a-zA-Zа-яА-ЯёЁ0-9]+)?")
_SENTENCE_SPLIT_RE = re.compile(r"[.!?]+")

# Default actor -> canonical trigger variants (normalized lowercase, ё -> е)
DEFAULT_ACTOR_TRIGGERS: dict[str, tuple[str, ...]] = {
    "nevada": (
        "невада", "невадо", "неваду", "неваде", "невады",
        "нивада", "неведа", "небада",
        "nevada",
    ),
    "antigravity": (
        "antigravity", "антигравити", "anti gravity", "анти гравити",
        "антигревити", "энтегравити",
    ),
    "agydive": (
        "agydive", "агидайв", "аги дайв", "агидайф", "аги дайф",
        "аджидайв", "аджи дайв", "аджидайф", "аджи дайф",
        "эджидайв", "эджи дайв", "эйджидайв", "эйджи дайв",
        "эйджидайф", "эйджи дайф", "эй джи дайв", "эгидайв", "эги дайв",
        "айджи дайв", "айги дайв", "айдидайв", "агидаев", "аггидайв",
        "агидай", "эгидай", "эр джидаев", "р джидаев",
        "эрджидаев", "рджидаев", "эрджидайв", "рджидайв", "эр джидайв",
        "rgdive", "rg dive", "argydive", "argy dive", "ergedive",
        "agy dive", "ayr g-dive", "ayr g dive",
    ),
}

# Fuzzy matching targets (edit distance <= 1 for single tokens >= 5 chars)
_FUZZY_TARGETS: dict[str, tuple[str, ...]] = {
    "nevada": ("невада", "nevada"),
    "antigravity": ("antigravity", "антигравити"),
    "agydive": ("agydive", "агидайв", "rgdive"),
}

# Explicit false-positive words/phrases from Russian speech & real nevada.log
BLOCKED_SINGLE_TOKENS: frozenset[str] = frozenset({
    "ливана", "ливане", "ливану", "ливан", "левада", "леваду", "леваде",
    "невода", "неводы", "неводу", "невод", "неважно", "навага", "некуда",
    "награда", "награду", "награде", "народа", "народу", "недавно", "неделя",
    "недели", "неделю", "надо", "вода", "воды", "воду", "воде", "вада", "вадо",
    "ваду", "вады",
})

BLOCKED_BIGRAMS: frozenset[tuple[str, str]] = frozenset({
    ("не", "вода"), ("ни", "вода"), ("не", "воды"), ("ни", "воды"),
    ("не", "воду"), ("не", "воде"), ("не", "вада"), ("не", "вадо"),
    ("не", "ваду"), ("не", "вады"), ("не", "надо"), ("не", "важно"),
    ("не", "веда"), ("не", "ведо"), ("не", "давай"), ("ни", "давай"),
    ("не", "дава"), ("не", "давайте"),
})

# Compact Russian phonetic skeleton for Nevada ('невада' -> 'нвд', 'нивадо'/'небата'/'невана' guarded!)
_NEVADA_PHONETIC_TRANS = str.maketrans({
    "о": "а", "у": "а", "е": "а", "и": "а", "ы": "а", "э": "а", "ю": "а", "я": "а",
    "б": "в", "ф": "в",
    "т": "д",
})
_NEVADA_SKELETON = "навада"  # exact vowel-collapsed skeleton of 'невада'


def _nevada_phonetic_match(norm_tok: str) -> bool:
    """Bounded exact-skeleton phonetic match for Russian ASR corruptions of 'невада' ('небадо', 'нивата').

    Strictly rejects homophones and common Russian words ('невода', 'ливана', 'левада',
    'навага', 'награда', 'недавно', 'недавай', 'невера', 'неверю', 'неволя', 'невида', 'невидим').
    """
    if len(norm_tok) < 5 or len(norm_tok) > 7:
        return False
    if norm_tok in BLOCKED_SINGLE_TOKENS:
        return False
    if any(bad in norm_tok for bad in ("вод", "лив", "лев", "дав", "наг", "над", "нед", "нар", "нав", "вид", "вол", "вер")):
        return False
    if not norm_tok.startswith("н"):
        return False
    skel = norm_tok.translate(_NEVADA_PHONETIC_TRANS)
    return skel == _NEVADA_SKELETON

# Attention prefixes permitted directly before a wake word
EXPLICIT_PREFIXES: frozenset[str] = frozenset({
    "эй", "слушай", "окей", "ок", "привет", "давай", "ну", "так", "ладно",
    "hey", "ok", "okay", "hi", "hello", "yo",
})

# Immediate preceding word that marks a mention/negation/location instead of addressing the AI
PRECEDING_BLOCKERS: frozenset[str] = frozenset({
    "не", "ни", "в", "во", "из", "до", "от", "под", "над", "при", "про",
    "об", "обо", "о", "для", "без", "на", "по", "к", "ко", "со", "с", "у",
    "за", "через", "штат", "штате", "штата", "штату", "штатом", "город",
    "городе", "слово", "словом", "типа", "это", "или", "либо", "вместо",
    "кроме", "in", "from", "of", "about", "state", "word", "not", "no",
})

# Reporting verbs earlier in the same clause (within 4 tokens) mark quoted/indirect mentions
REPORTING_VERBS: frozenset[str] = frozenset({
    "говоришь", "говорю", "говорит", "говорил", "говорила", "говорили",
    "сказал", "сказала", "сказали", "скажешь", "скажет", "сказать",
    "называется", "назывался", "называлась", "назвал", "назвала", "зовут",
    "звучит", "пишется", "читается", "упомянул", "упоминал", "цитирую",
    "said", "says", "saying", "called", "named", "mention", "mentioned",
})

# Quotes used around mentioned words in transcripts
_QUOTE_SPAN_RE = re.compile(r"[«\"„“”]([^»\"„“”]+)[»\"„“”]")


def _norm_token(tok: str) -> str:
    return tok.lower().replace("ё", "е").strip()


def _levenshtein(a: str, b: str, max_dist: int = 2) -> int:
    if a == b:
        return 0
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        row_min = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            val = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]


@dataclass(slots=True)
class WakeResult:
    matched: bool
    actor: str = ""
    wake_word: str = ""
    command: str = ""
    raw_text: str = ""
    score: float = 0.0
    reason: str = ""
    span: tuple[int, int] | None = None  # char span in repaired raw_text


@dataclass(slots=True)
class _Token:
    raw: str
    norm: str
    start: int
    end: int
    clause_idx: int


_DEFAULT_ASSISTANT_NAMES: frozenset[str] = frozenset({"nevada", "невада", ""})


def is_default_assistant_name(name: str | None) -> bool:
    """Return True when ``name`` refers to the default ``Nevada`` / ``Невада`` name."""
    norm = _norm_token(name or "").strip()
    return norm in _DEFAULT_ASSISTANT_NAMES


def build_name_variants(name: str) -> list[str]:
    """Generate normalized exact & common Russian case variants for a custom assistant name."""
    cleaned = " ".join(str(name or "").strip().split())
    if not cleaned:
        return []
    low = cleaned.lower().replace("ё", "е")
    variants: list[str] = [low]
    toks = low.split()
    if len(toks) == 1 and re.fullmatch(r"[а-я]{3,}", low):
        if low.endswith("ия"):
            stem = low[:-2]
            variants.extend([stem + "ию", stem + "ии", stem + "ией", stem + "ие"])
        elif low.endswith("а"):
            stem = low[:-1]
            variants.extend([stem + "у", stem + "ы", stem + "е", stem + "о", stem + "ой"])
        elif low.endswith("я"):
            stem = low[:-1]
            variants.extend([stem + "ю", stem + "и", stem + "е", stem + "ей"])
        elif low.endswith("ь"):
            stem = low[:-1]
            variants.extend([stem + "я", stem + "ю", stem + "е", stem + "и"])
        else:
            variants.extend([low + "а", low + "у", low + "е", low + "ом"])
    out: list[str] = []
    seen: set[str] = set()
    for v in variants:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


class WakeWordDetector:
    """Context-guarded wake-word detector and command extractor for Project AGY."""

    def __init__(
        self,
        *,
        enabled_actors: Iterable[str] | None = None,
        extra_wake_words: dict[str, Iterable[str]] | None = None,
        personal_vocab: object | None = None,
        allow_fuzzy: bool = True,
        max_trailing_prefix_tokens: int = 6,
        assistant_name: str = "Nevada",
    ) -> None:
        self.allow_fuzzy = bool(allow_fuzzy)
        self.max_trailing_prefix_tokens = max(1, int(max_trailing_prefix_tokens))
        actors = set(enabled_actors) if enabled_actors is not None else set(DEFAULT_ACTOR_TRIGGERS.keys())
        self.enabled_actors: set[str] = {a.lower().strip() for a in actors}
        self._extra_wake_words = extra_wake_words
        self._personal_vocab = personal_vocab
        self._assistant_name: str = " ".join(str(assistant_name or "Nevada").strip().split())[:32] or "Nevada"
        self._use_default_nevada: bool = is_default_assistant_name(self._assistant_name)
        self._fuzzy_nevada_targets: tuple[str, ...] = _FUZZY_TARGETS["nevada"]
        self._vocab_rev: int = -1
        self._triggers: list[tuple[tuple[str, ...], str, str]] = []
        self._lock = threading.RLock()
        self._rebuild_triggers()

    @property
    def assistant_name(self) -> str:
        with self._lock:
            return self._assistant_name

    def is_default_assistant_name(self) -> bool:
        with self._lock:
            return self._use_default_nevada

    def set_assistant_name(self, name: str | None) -> str:
        """Hot-swap the assistant wake name (keeps actor ID ``'nevada'``)."""
        cleaned = " ".join(str(name or "").strip().split())[:32] or "Nevada"
        with self._lock:
            if cleaned == self._assistant_name:
                return self._assistant_name
            self._assistant_name = cleaned
            self._use_default_nevada = is_default_assistant_name(cleaned)
            self._rebuild_triggers()
            return self._assistant_name

    def _rebuild_triggers(self) -> None:
        with self._lock:
            source_map: dict[str, list[str]] = {}
            fuzzy_targets = self._fuzzy_nevada_targets
            for actor, words in DEFAULT_ACTOR_TRIGGERS.items():
                if actor not in self.enabled_actors:
                    continue
                if actor == "nevada" and not self._use_default_nevada:
                    source_map["nevada"] = build_name_variants(self._assistant_name)
                    base_norm = tuple(_norm_token(m.group(0)) for m in _TOKEN_RE.finditer(self._assistant_name))
                    if len(base_norm) == 1 and len(base_norm[0]) >= 5:
                        fuzzy_targets = (base_norm[0],)
                    else:
                        fuzzy_targets = ()
                else:
                    source_map[actor] = list(words)
                    if actor == "nevada":
                        fuzzy_targets = _FUZZY_TARGETS["nevada"]
            if self._extra_wake_words:
                for actor, words in self._extra_wake_words.items():
                    key = actor.lower().strip()
                    if key not in source_map:
                        source_map[key] = []
                        self.enabled_actors.add(key)
                    source_map[key].extend(words)

            if self._personal_vocab is not None and "nevada" in self.enabled_actors:
                try:
                    vdata = self._personal_vocab.list_vocab()  # type: ignore[attr-defined]
                    aliases = vdata.get("wake_aliases", []) if isinstance(vdata, dict) else []
                    if aliases:
                        source_map.setdefault("nevada", []).extend(aliases)
                    self._vocab_rev = int(vdata.get("revision", -1)) if isinstance(vdata, dict) else -1
                except Exception:
                    pass

            triggers: list[tuple[tuple[str, ...], str, str]] = []
            seen: set[tuple[str, ...]] = set()
            for actor, words in source_map.items():
                for w in words:
                    norm_toks = tuple(_norm_token(m.group(0)) for m in _TOKEN_RE.finditer(w))
                    if not norm_toks or norm_toks in seen:
                        continue
                    if len(norm_toks) == 2 and norm_toks in BLOCKED_BIGRAMS:
                        continue
                    if len(norm_toks) == 1 and norm_toks[0] in BLOCKED_SINGLE_TOKENS:
                        continue
                    seen.add(norm_toks)
                    triggers.append((norm_toks, actor, w))

            # Prefer longer multi-word triggers first
            triggers.sort(key=lambda item: len(item[0]), reverse=True)
            self._fuzzy_nevada_targets = fuzzy_targets
            self._triggers = triggers

    def _sync_personal_vocab(self) -> None:
        if self._personal_vocab is None:
            return
        try:
            rev = int(self._personal_vocab.revision)  # type: ignore[attr-defined]
        except Exception:
            return
        with self._lock:
            if rev != self._vocab_rev:
                self._rebuild_triggers()

    def _snapshot_state(self) -> tuple[list[tuple[tuple[str, ...], str, str]], bool, tuple[str, ...], set[str]]:
        self._sync_personal_vocab()
        with self._lock:
            return (
                list(self._triggers),
                self._use_default_nevada,
                self._fuzzy_nevada_targets,
                set(self.enabled_actors),
            )

    @staticmethod
    def _tokenize_with_clauses(text: str) -> list[_Token]:
        tokens: list[_Token] = []
        clause_idx = 0
        pos = 0
        for m in _SENTENCE_SPLIT_RE.finditer(text):
            seg_end = m.start()
            for tm in _TOKEN_RE.finditer(text, pos, seg_end):
                tokens.append(_Token(tm.group(0), _norm_token(tm.group(0)), tm.start(), tm.end(), clause_idx))
            pos = m.end()
            if tokens and tokens[-1].clause_idx == clause_idx:
                clause_idx += 1
        for tm in _TOKEN_RE.finditer(text, pos, len(text)):
            tokens.append(_Token(tm.group(0), _norm_token(tm.group(0)), tm.start(), tm.end(), clause_idx))
        return tokens

    @staticmethod
    def _quoted_ranges(text: str) -> list[tuple[int, int]]:
        return [(m.start(), m.end()) for m in _QUOTE_SPAN_RE.finditer(text)]

    @staticmethod
    def _is_inside_quotes(span: tuple[int, int], quote_ranges: list[tuple[int, int]]) -> bool:
        s, e = span
        for qs, qe in quote_ranges:
            if s >= qs and e <= qe:
                return True
        return False

    def _find_match_in_tokens(
        self,
        tokens: list[_Token],
        triggers: list[tuple[tuple[str, ...], str, str]],
        use_default_nevada: bool,
        fuzzy_nevada_targets: tuple[str, ...],
        enabled_actors: set[str],
    ) -> list[tuple[int, int, str, str, float]]:
        """Return candidate matches as (start_idx, end_idx, actor, wake_word, score)."""
        n = len(tokens)
        candidates: list[tuple[int, int, str, str, float]] = []
        consumed: set[int] = set()

        # Pass 1: exact trigger phrases (longest first)
        for trig_toks, actor, label in triggers:
            tlen = len(trig_toks)
            if tlen > n:
                continue
            for i in range(n - tlen + 1):
                if any(k in consumed for k in range(i, i + tlen)):
                    continue
                # Do not span across sentence boundaries for multi-word triggers
                if tlen > 1 and len({tokens[k].clause_idx for k in range(i, i + tlen)}) > 1:
                    continue
                if tuple(tokens[k].norm for k in range(i, i + tlen)) == trig_toks:
                    # Extra guard against "не вода" style adjacent bigrams even if one token matched
                    if i > 0 and (tokens[i - 1].norm, tokens[i].norm) in BLOCKED_BIGRAMS:
                        continue
                    candidates.append((i, i + tlen, actor, label, 1.0))
                    consumed.update(range(i, i + tlen))

        # Pass 2: fuzzy single-token match (distance <= 1, length >= 5, excluding blocklist)
        if self.allow_fuzzy:
            for i, tok in enumerate(tokens):
                if i in consumed or len(tok.norm) < 5:
                    continue
                if tok.norm in BLOCKED_SINGLE_TOKENS:
                    continue
                if i > 0 and tokens[i - 1].norm in ("не", "ни"):
                    # "не вадо", "не вода", "ни вада", etc.
                    continue
                best: tuple[int, str, str] | None = None
                for actor in sorted(enabled_actors):
                    targets = fuzzy_nevada_targets if actor == "nevada" else _FUZZY_TARGETS.get(actor, ())
                    for target in targets:
                        if abs(len(tok.norm) - len(target)) > 1:
                            continue
                        dist = _levenshtein(tok.norm, target, max_dist=1)
                        if dist == 1:
                            # Guard against accidental homophones sharing stem with 'невод'/'вода'
                            if actor == "nevada" and use_default_nevada and ("вод" in tok.norm or "лив" in tok.norm or "лев" in tok.norm):
                                continue
                            # Guard short ASCII token 'rgdive' against unrelated words
                            if target == "rgdive" and len(tok.norm) < 6:
                                continue
                            if best is None or dist < best[0]:
                                best = (dist, actor, tok.raw)
                if best is None and "nevada" in enabled_actors and use_default_nevada and _nevada_phonetic_match(tok.norm):
                    best = (1, "nevada", tok.raw)
                if best is not None:
                    candidates.append((i, i + 1, best[1], best[2], 0.85))
                    consumed.add(i)

        candidates.sort(key=lambda item: item[0])
        return candidates

    @staticmethod
    def _clean_edge_punct(s: str) -> str:
        return s.strip(" \t\r\n,.;:!?-—…«»\"'")

    def _extract_command(
        self,
        text: str,
        tokens: list[_Token],
        start_idx: int,
        end_idx: int,
        clause_start_idx: int,
        clause_end_idx: int,
        prefix_start_idx: int,
    ) -> str:
        """Strip exact matched wake span (and leading attention prefix) cleanly."""
        # Prefer everything AFTER the wake word across the remainder of the text
        after_raw = text[tokens[end_idx - 1].end :]
        after = self._clean_edge_punct(after_raw)
        if after:
            return after

        # If nothing follows wake, check text BEFORE wake inside the SAME clause
        if prefix_start_idx > clause_start_idx:
            before_start = tokens[clause_start_idx].start
            before_end = tokens[prefix_start_idx].start
            before = self._clean_edge_punct(text[before_start:before_end])
            if before:
                return before

        return ""

    def detect(self, text: str) -> WakeResult:
        """Evaluate whether `text` contains a valid wake trigger and extract any command."""
        if not text or not text.strip():
            return WakeResult(matched=False, raw_text=text or "", reason="empty")
        triggers, use_default_nevada, fuzzy_targets, enabled_actors = self._snapshot_state()

        repaired = repair_mixed_cyrillic_latin(text.strip())
        tokens = self._tokenize_with_clauses(repaired)
        if not tokens:
            return WakeResult(matched=False, raw_text=repaired, reason="no_tokens")

        # Fast-reject explicit multi-word false-positive phrases when no real wake word appears
        quote_ranges = self._quoted_ranges(repaired)
        candidates = self._find_match_in_tokens(tokens, triggers, use_default_nevada, fuzzy_targets, enabled_actors)
        if not candidates:
            # Handle rare ASR token gluing at start of utterance (e.g. "Невадастоп." -> "невада" + "стоп")
            _glued_bad_suffixes = ("ский", "ская", "ское", "ские", "ских", "скому", "скую", "ском", "ски")
            _leading_fillers = ("эй", "ну", "так", "слушай", "окей", "ок", "hey", "ok", "okay", "yo")
            start_positions = [0]
            if len(tokens) > 1 and tokens[0].norm in _leading_fillers:
                start_positions.append(1)
            for idx in start_positions:
                tok = tokens[idx]
                if idx > 0 and tokens[idx - 1].norm in ("не", "ни"):
                    continue
                for trig_toks, actor, label in triggers:
                    if len(trig_toks) != 1:
                        continue
                    alias = trig_toks[0]
                    if len(alias) < 5 or len(tok.norm) <= len(alias) + 1:
                        continue
                    if not tok.norm.startswith(alias):
                        continue
                    rem = tok.norm[len(alias):]
                    if len(rem) < 2 or not rem.isalpha() or rem in _glued_bad_suffixes:
                        continue
                    split_at = tok.start + len(alias)
                    if not self._is_inside_quotes((tok.start, split_at), quote_ranges):
                        cmd = self._clean_edge_punct(repaired[split_at:])
                        return WakeResult(
                            matched=True,
                            actor=actor,
                            wake_word=label,
                            command=cmd,
                            score=0.92,
                            raw_text=repaired,
                            reason="glued_prefix_match",
                        )
            # Diagnose if a blocked bigram was present (helpful for telemetry/testing)
            for i in range(len(tokens) - 1):
                if (tokens[i].norm, tokens[i + 1].norm) in BLOCKED_BIGRAMS:
                    return WakeResult(matched=False, raw_text=repaired, reason="blocked_false_positive")
            return WakeResult(matched=False, raw_text=repaired, reason="no_match")

        last_reject = "context_rejected"
        for s_idx, e_idx, actor, wake_word, score in candidates:
            char_span = (tokens[s_idx].start, tokens[e_idx - 1].end)
            clause_id = tokens[s_idx].clause_idx

            # Determine bounds of the current sentence/clause
            c_start = s_idx
            while c_start > 0 and tokens[c_start - 1].clause_idx == clause_id:
                c_start -= 1
            c_end = e_idx
            while c_end < len(tokens) and tokens[c_end].clause_idx == clause_id:
                c_end += 1

            # 1) Reject quoted / reported wake word ("говоришь: «Невада»")
            if self._is_inside_quotes(char_span, quote_ranges):
                last_reject = "inside_quotes"
                continue

            # 2) Reject immediate negation/preposition/meta blocker inside same clause
            if s_idx > c_start:
                prev_tok = tokens[s_idx - 1].norm
                if prev_tok in PRECEDING_BLOCKERS:
                    last_reject = f"preceded_by_blocker:{prev_tok}"
                    continue

            # 3) Reject reporting verbs earlier in the same clause (within 4 tokens)
            win_start = max(c_start, s_idx - 4)
            rep_hit = next((t.norm for t in tokens[win_start:s_idx] if t.norm in REPORTING_VERBS), None)
            if rep_hit is not None:
                last_reject = f"reporting_context:{rep_hit}"
                continue

            # 4) Reject if preceded directly by colon (e.g. "говоришь: Невада", "имя: Невада")
            if s_idx > c_start:
                between = repaired[tokens[s_idx - 1].end : tokens[s_idx].start]
                if ":" in between:
                    last_reject = "after_colon_mention"
                    continue

            # Check prefix tokens before wake inside this clause
            before_clause_toks = [t.norm for t in tokens[c_start:s_idx]]
            all_prefix = bool(before_clause_toks) and all(t in EXPLICIT_PREFIXES for t in before_clause_toks)
            is_clause_start = s_idx == c_start
            is_explicit_prefix = all_prefix and len(before_clause_toks) <= 2
            is_short_standalone = (c_end - c_start) <= 2 and s_idx == c_end - 1 and (
                not before_clause_toks or before_clause_toks[0] in EXPLICIT_PREFIXES
            )
            is_short_trailing = (
                e_idx == c_end
                and 1 <= len(before_clause_toks) <= self.max_trailing_prefix_tokens
                and c_end == len(tokens)
            )

            # Reject mid-clause mentions (neither start, nor explicit prefix, nor standalone, nor short trailing)
            if not (is_clause_start or is_explicit_prefix or is_short_standalone or is_short_trailing):
                last_reject = "mid_sentence_mention"
                continue

            # Reject fuzzy/phonetic slips for standalone & trailing wake triggers (prevents casual chatter false wakes!)
            if (is_short_standalone or is_short_trailing) and not (is_clause_start or is_explicit_prefix):
                if score < 1.0:
                    last_reject = "fuzzy_standalone_or_trailing_rejected"
                    continue
            if is_clause_start and c_end == c_start + 1 and score < 1.0:
                last_reject = "fuzzy_standalone_rejected"
                continue

            # Determine where prefix-to-strip starts
            prefix_start = c_start if is_explicit_prefix else s_idx
            command = self._extract_command(repaired, tokens, s_idx, e_idx, c_start, c_end, prefix_start)

            reason = (
                "clause_start"
                if is_clause_start
                else "explicit_prefix"
                if is_explicit_prefix
                else "standalone"
                if is_short_standalone
                else "short_trailing"
            )
            return WakeResult(
                matched=True,
                actor=actor,
                wake_word=wake_word,
                command=command,
                raw_text=repaired,
                score=score,
                reason=reason,
                span=char_span,
            )

        return WakeResult(matched=False, raw_text=repaired, reason=last_reject)

_DETECTOR_CACHE_LOCK = threading.Lock()
_DETECTOR_CACHE: dict[tuple[str, tuple[str, ...]], WakeWordDetector] = {}
_DEFAULT_NEVADA_DETECTOR: WakeWordDetector | None = None


def _get_nevada_detector(
    *,
    extra_aliases: Iterable[str] | None = None,
    personal_vocab: object | None = None,
    assistant_name: str = "Nevada",
) -> WakeWordDetector:
    global _DEFAULT_NEVADA_DETECTOR
    use_default = is_default_assistant_name(assistant_name)
    norm_aliases = tuple(sorted({_norm_token(str(a)) for a in (extra_aliases or ()) if str(a).strip()}))
    if personal_vocab is not None:
        extra_map = {"nevada": list(extra_aliases)} if extra_aliases is not None else None
        return WakeWordDetector(
            enabled_actors=("nevada",),
            extra_wake_words=extra_map,
            personal_vocab=personal_vocab,
            assistant_name=assistant_name,
        )
    with _DETECTOR_CACHE_LOCK:
        if use_default and not norm_aliases:
            if _DEFAULT_NEVADA_DETECTOR is None:
                try:
                    from .personal_vocab import get_personal_vocab

                    vocab = get_personal_vocab()
                except Exception:
                    vocab = None
                _DEFAULT_NEVADA_DETECTOR = WakeWordDetector(enabled_actors=("nevada",), personal_vocab=vocab)
            return _DEFAULT_NEVADA_DETECTOR
        cache_key = (" ".join(str(assistant_name or "Nevada").strip().split())[:32].lower() or "nevada", norm_aliases)
        det = _DETECTOR_CACHE.get(cache_key)
        if det is None:
            try:
                from .personal_vocab import get_personal_vocab

                vocab = get_personal_vocab()
            except Exception:
                vocab = None
            extra_map = {"nevada": list(extra_aliases)} if extra_aliases is not None else None
            det = WakeWordDetector(
                enabled_actors=("nevada",),
                extra_wake_words=extra_map,
                personal_vocab=vocab,
                assistant_name=assistant_name,
            )
            if len(_DETECTOR_CACHE) >= 32:
                _DETECTOR_CACHE.pop(next(iter(_DETECTOR_CACHE)), None)
            _DETECTOR_CACHE[cache_key] = det
        return det


def match_nevada_interrupt(
    text: str,
    *,
    extra_aliases: Iterable[str] | None = None,
    personal_vocab: object | None = None,
    assistant_name: str = "Nevada",
) -> tuple[bool, str]:
    """Check whether `text` addresses the assistant (bare or with trailing command) for AgyDive interrupt."""
    if not text or not text.strip():
        return False, ""
    det = _get_nevada_detector(
        extra_aliases=extra_aliases,
        personal_vocab=personal_vocab,
        assistant_name=assistant_name,
    )
    res = det.detect(text)
    if not res.matched or res.actor != "nevada":
        return False, ""
    return True, res.command


_REPETITION_FILLERS: frozenset[str] = frozenset({
    "эй", "ну", "так", "слушай", "окей", "ок", "hey", "ok", "okay", "yo",
})


def count_nevada_repetitions(
    text: str,
    *,
    extra_aliases: Iterable[str] | None = None,
    personal_vocab: object | None = None,
    assistant_name: str = "Nevada",
) -> int:
    """Count consecutive assistant wake calls when the ENTIRE utterance contains only wake calls."""
    if not text or not text.strip():
        return 0
    det = _get_nevada_detector(
        extra_aliases=extra_aliases,
        personal_vocab=personal_vocab,
        assistant_name=assistant_name,
    )
    triggers, use_default_nevada, fuzzy_targets, _ = det._snapshot_state()

    repaired = repair_mixed_cyrillic_latin(text.strip())
    tokens = det._tokenize_with_clauses(repaired)
    if not tokens:
        return 0

    nevada_phrases = [trig for trig, actor, _ in triggers if actor == "nevada"]
    i = 0
    count = 0
    n = len(tokens)
    while i < n:
        # 1) Exact trigger phrase match (longest first; supports multi-word wake aliases)
        matched_len = 0
        for trig in nevada_phrases:
            tlen = len(trig)
            if i + tlen <= n and tuple(tokens[k].norm for k in range(i, i + tlen)) == trig:
                if i > 0 and (tokens[i - 1].norm, tokens[i].norm) in BLOCKED_BIGRAMS:
                    continue
                matched_len = tlen
                break
        if matched_len > 0:
            count += 1
            i += matched_len
            continue

        tok_norm = tokens[i].norm
        # 2) Ignore explicit attention fillers
        if tok_norm in _REPETITION_FILLERS:
            i += 1
            continue

        # 3) Blocked homophones/negations immediately invalidate the utterance
        if tok_norm in BLOCKED_SINGLE_TOKENS:
            return 0
        if i > 0 and tokens[i - 1].norm in ("не", "ни"):
            return 0

        # 4) Bounded fuzzy / phonetic match for assistant ASR corruptions
        if (
            len(tok_norm) >= 5
            and (not use_default_nevada or not any(bad in tok_norm for bad in ("вод", "лив", "лев")))
            and (
                any(_levenshtein(tok_norm, t, max_dist=1) <= 1 for t in fuzzy_targets)
                or (use_default_nevada and _nevada_phonetic_match(tok_norm))
            )
        ):
            count += 1
            i += 1
            continue

        # Any other word (e.g. command verb, "не", "вода") -> NOT a pure Nevada repetition
        return 0

    return count
