"""Forgiving incremental line-streaming parser for AgyDive's compact action DSL.

Parses lines IMMEDIATELY as streamed deltas arrive (never waits for the full reply),
supports live partial `SAY` streaming directly into the floating cursor bubble,
handles markdown fences/bullets/whitespace/Russian Unicode gracefully, and maps
0..1000 normalized (or JPEG pixel) coordinates to exact physical screen pixels.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Literal

from .events import DslAction, DslVerb

_VALID_BUTTONS: frozenset[str] = frozenset({"left", "right", "double", "triple", "middle"})

_BUTTON_ALIASES: dict[str, str] = {
    "left": "left", "l": "left", "lmb": "left", "lclick": "left", "left_click": "left", "left-click": "left",
    "right": "right", "r": "right", "rmb": "right", "rclick": "right", "right_click": "right", "right-click": "right",
    "middle": "middle", "mid": "middle", "m": "middle", "mmb": "middle", "mclick": "middle",
    "middle_click": "middle", "middle-click": "middle", "wheel": "middle",
    "double": "double", "dbl": "double", "dblclick": "double", "double_click": "double",
    "double-click": "double", "dclick": "double", "2": "double", "2x": "double", "x2": "double",
    "triple": "triple", "tclick": "triple", "triple_click": "triple", "triple-click": "triple",
    "3": "triple", "3x": "triple", "x3": "triple",
}

_KNOWN_VERBS: frozenset[str] = frozenset(
    {
        "SAY",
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
        "SCROLL_TO",
        "CLICK_TEXT",
        "TREE",
        "WEB_SEARCH",
        "READ_PAGE",
        "TYPE",
        "KEY",
        "ZOOM",
        "WAIT",
        "WATCH",
        "VOL",
        "LAUNCH",
        "FOCUS",
        "ASK",
        "DONE",
    }
)

# Unambiguous tool/DSL verb aliases (avoid common English prose words like OPEN/RUN/WRITE/PRESS).
_VERB_ALIASES: dict[str, tuple[str, str | None]] = {
    "DBLCLICK": ("DCLICK", "double"),
    "DOUBLECLICK": ("DCLICK", "double"),
    "DOUBLE_CLICK": ("DCLICK", "double"),
    "DOUBLE-CLICK": ("DCLICK", "double"),
    "LDBLCLICK": ("DCLICK", "double"),
    "TRIPLECLICK": ("TCLICK", "triple"),
    "TRIPLE_CLICK": ("TCLICK", "triple"),
    "TRIPLE-CLICK": ("TCLICK", "triple"),
    "RIGHTCLICK": ("RCLICK", "right"),
    "RIGHT_CLICK": ("RCLICK", "right"),
    "RIGHT-CLICK": ("RCLICK", "right"),
    "R_CLICK": ("RCLICK", "right"),
    "MCLICK": ("CLICK", "middle"),
    "M_CLICK": ("CLICK", "middle"),
    "MIDDLECLICK": ("CLICK", "middle"),
    "MIDDLE_CLICK": ("CLICK", "middle"),
    "MIDDLE-CLICK": ("CLICK", "middle"),
    "LCLICK": ("CLICK", "left"),
    "LEFTCLICK": ("CLICK", "left"),
    "LEFT_CLICK": ("CLICK", "left"),
    "LEFT-CLICK": ("CLICK", "left"),
    "HOTKEY": ("KEY", None),
    "KEYPRESS": ("KEY", None),
    "KEY_PRESS": ("KEY", None),
    "KEY-PRESS": ("KEY", None),
    "TYPETEXT": ("TYPE", None),
    "TYPE_TEXT": ("TYPE", None),
    "TYPE-TEXT": ("TYPE", None),
    "MOUSEMOVE": ("MOVE", None),
    "MOUSE_MOVE": ("MOVE", None),
}

_ALL_VERB_TOKENS: frozenset[str] = _KNOWN_VERBS | frozenset(_VERB_ALIASES.keys())

_VERB_RE = re.compile(
    r"^\s*(?:[-*•]\s+|\d+[.)]\s+)?(?:correction:\s*)?([A-Za-z][A-Za-z0-9_-]*)(?:(?::\s*|\s+)(.*))?$",
    re.IGNORECASE,
)
_SAY_PREFIX_RE = re.compile(r"^\s*(?:[-*•]\s+)?SAY(?::\s+|\s+)(.*)$", re.IGNORECASE | re.DOTALL)
_FENCE_RE = re.compile(r"^\s*```")
_NUM_RE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
_WAIT_UNIT_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(ms|мс|s|sec|сек)?$", re.IGNORECASE)
_KEY_REPEAT_RE = re.compile(r"^(.+?)\s*\*\s*(\d+)$")
_VOL_RE = re.compile(r"^(?:up|down|mute|unmute|toggle|[+-]?\d+%?)$", re.IGNORECASE)
_KV_PREFIX_RE = re.compile(r"^(?:x|y|x1|y1|x2|y2|cx|cy|r|dx|dy|ms)\s*=\s*", re.IGNORECASE)
_INLINE_PIPE_VERB_RE = re.compile(
    r"^\s*(?:[-*•]\s+)?(" + "|".join(re.escape(v) for v in sorted(_ALL_VERB_TOKENS, key=len, reverse=True)) + r")(?::\s+|\s|$)",
    re.IGNORECASE,
)


def _tokenize_coord_args(rest: str) -> list[str]:
    """Split coordinate/button arguments tolerating `(500, 500)`, `500,50`, and `x=500 y=500`."""
    cleaned = rest.replace("(", " ").replace(")", " ").replace(";", " ").replace(",", " ")
    out: list[str] = []
    for chunk in cleaned.split():
        tok = _KV_PREFIX_RE.sub("", chunk.strip()).rstrip(",;:")
        if tok:
            out.append(tok)
    return out


_RAW_PAYLOAD_VERBS: frozenset[str] = frozenset(
    {"TYPE", "TYPE_TEXT", "TYPETEXT", "TYPE-TEXT", "LAUNCH", "WEB_SEARCH", "READ_PAGE", "CLICK_TEXT", "SCROLL_TO", "TREE"}
)
_INLINE_DELIM_RE = re.compile(r"[|;]")


def _strip_matching_outer_quotes(text: str) -> str:
    """Strip a single matching outer quote pair only if unescaped quote does not close earlier."""
    if len(text) < 2 or text[0] not in ('"', "'") or text[-1] != text[0]:
        return text
    q = text[0]
    escaped = False
    for i in range(1, len(text) - 1):
        ch = text[i]
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == q:
            return text
    return text[1:-1]


def _split_inline_pipe_segments(line: str) -> list[str]:
    """Split echoed inline `|` or `;` DSL lines (e.g. `KEY ctrl+b; DCLICK 330 407`) into individual lines.

    Once ANY segment starts with a raw-payload verb (`TYPE`, `LAUNCH`, `WEB_SEARCH`,
    `CLICK_TEXT`, `SCROLL_TO`), stops splitting for the rest of the line so literal
    delimiters inside payloads remain completely intact. Also keeps `;` inside `SAY`/`ASK`.
    """
    stripped = line.strip()
    if not stripped or ("|" not in stripped and ";" not in stripped):
        return [line]

    segments: list[str] = []
    cur_start = 0
    pos = 0
    n = len(line)
    while pos < n:
        m_del = _INLINE_DELIM_RE.search(line, pos)
        if m_del is None:
            segments.append(line[cur_start:])
            break
        del_idx = m_del.start()
        delim = m_del.group(0)
        cur_seg = line[cur_start:del_idx]
        mc = _VERB_RE.match(cur_seg.strip())
        ct = mc.group(1).upper() if mc else ""
        # Once a raw-payload verb begins, NEVER split the remainder of this line.
        if ct in _RAW_PAYLOAD_VERBS:
            segments.append(line[cur_start:])
            break
        if delim == ";" and ct in ("SAY", "ASK"):
            pos = del_idx + 1
            continue
        rhs = line[del_idx + 1 :]
        if _INLINE_PIPE_VERB_RE.match(rhs):
            segments.append(cur_seg)
            cur_start = del_idx + 1
            pos = cur_start
        else:
            pos = del_idx + 1
    else:
        segments.append(line[cur_start:])

    return [s for s in segments if s.strip() and not (_is_meta_leak_line(s) and s.strip().upper().rstrip(".") != "DONE")]


def _parse_int(token: str) -> int | None:
    s = token.strip().rstrip(",;:")
    if not _NUM_RE.match(s):
        return None
    try:
        return int(round(float(s.replace(",", "."))))
    except ValueError:
        return None


def _clamp_norm(val: int) -> int:
    return max(0, min(1000, val))


def _clamp_coord(val: int, coord_mode: Literal["norm", "pixel"]) -> int:
    if coord_mode == "norm":
        return _clamp_norm(val)
    return max(0, val)


def _normalize_key_combo(combo: str) -> str:
    cleaned = combo.strip().strip("`").strip()
    if len(cleaned) > 2:
        cleaned = _strip_matching_outer_quotes(cleaned)
    cleaned = cleaned.replace(" ", "")
    while len(cleaned) > 1 and cleaned[-1] in "}]>;," and cleaned[-2] != "+":
        cleaned = cleaned[:-1]
    if not cleaned:
        return ""
    if cleaned == "+":
        return "plus"
    aliases = {
        "cmd": "win",
        "super": "win",
        "meta": "win",
        "windows": "win",
        "winleft": "win",
        "winright": "win",
        "lwin": "win",
        "rwin": "win",
        "control": "ctrl",
        "lctrl": "ctrl",
        "rctrl": "ctrl",
        "lalt": "alt",
        "ralt": "alt",
        "lshift": "shift",
        "rshift": "shift",
        "menu": "alt",
        "return": "enter",
        "escape": "esc",
        "back": "backspace",
        "bksp": "backspace",
        "spacebar": "space",
        "arrowup": "up",
        "arrowdown": "down",
        "arrowleft": "left",
        "arrowright": "right",
        "del": "delete",
        "pgup": "pageup",
        "pgdn": "pagedown",
    }
    raw_parts = cleaned.split("+")
    parts: list[str] = []
    i = 0
    while i < len(raw_parts):
        p = raw_parts[i]
        if p == "":
            # `ctrl++` splits as ['ctrl', '', '']; `++` splits as ['', '', ''].
            if i + 1 < len(raw_parts) and raw_parts[i + 1] == "":
                parts.append("plus")
                i += 2
                continue
            i += 1
            continue
        parts.append(p)
        i += 1
    normed = [aliases.get(p.lower(), p.lower()) for p in parts]
    return "+".join(normed)


_META_LEAK_RE = re.compile(
    r"(?:user\s+action\s+interrupted|user['’]s\s+final\s+request"
    r"|no,\s*just\s+`?[A-Z]{2,}|let['’]s\s+output\s+only|output\s+only\s+dsl"
    r"|^\s*(?:system|assistant|planner|thought)\s*:|^\s*done\.?\s*$)",
    re.IGNORECASE,
)


def _is_meta_leak_line(line: str) -> bool:
    if re.match(r"^\s*(?:TYPE|TYPE_TEXT|TYPETEXT|TYPE-TEXT)\s+", line, re.I):
        return False
    return bool(_META_LEAK_RE.search(line))


def parse_dsl_line(
    raw_line: str,
    *,
    turn_id: int = 0,
    coord_mode: Literal["norm", "pixel"] = "norm",
    allow_prose_as_say: bool = True,
) -> DslAction | None:
    """Parse a single completed line into a typed DslAction (or None for noise/fences)."""
    line = raw_line.strip()
    if not line:
        return None
    if _FENCE_RE.match(line):
        return None
    if line.startswith(("#", "//", "---", "===")):
        return None
    # Guard against model self-correction commentary + backticked DSL leaks (e.g. v4 S2 [07])
    if _is_meta_leak_line(line) and line.upper().rstrip(".") != "DONE":
        return None
    if line.startswith("`") and line.endswith("`") and len(line) > 2:
        # Unwrap lone backticked DSL line only if it contains a valid verb
        inner = line.strip("`").strip()
        m_in = _VERB_RE.match(inner)
        if m_in and m_in.group(1).upper() in _ALL_VERB_TOKENS:
            line = inner
        else:
            return None

    if line.upper().rstrip(".") == "DONE":
        return DslAction(verb="DONE", text="", raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    m = _VERB_RE.match(line)
    if not m:
        if allow_prose_as_say and len(line) <= 140 and not _is_meta_leak_line(line):
            return DslAction(verb="SAY", text=line[:120], raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)
        return None

    raw_verb = m.group(1).upper()
    rest = (m.group(2) or "").strip()
    alias_btn: str | None = None

    if raw_verb in _VERB_ALIASES:
        verb_upper, alias_btn = _VERB_ALIASES[raw_verb]
    elif raw_verb in _KNOWN_VERBS:
        verb_upper = raw_verb
    else:
        if allow_prose_as_say and len(line) <= 140 and not _is_meta_leak_line(line):
            # Avoid turning lone markdown labels like "dsl" or "text" inside fences into SAY.
            if line.lower() in {"dsl", "text", "plaintext", "output", "response", "json"}:
                return None
            return DslAction(verb="SAY", text=line[:120], raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)
        return None

    verb: DslVerb = verb_upper  # type: ignore[assignment]

    if verb == "SAY":
        if not rest:
            return None
        return DslAction(verb="SAY", text=rest, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "DONE":
        return DslAction(verb="DONE", text=rest, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "ASK":
        return DslAction(
            verb="ASK",
            text=rest or "Подтвердить действие?",
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb == "TYPE":
        # Preserve intentional leading/trailing content inside quotes or raw UTF-8 text.
        m_raw = re.match(
            r"^\s*(?:[-*•]\s+|\d+[.)]\s+)?(?:TYPE|TYPETEXT|TYPE_TEXT|TYPE-TEXT)(?::\s+|\s+)(.*)$",
            raw_line,
            re.IGNORECASE,
        )
        payload = m_raw.group(1).rstrip("\r\n") if m_raw else rest
        payload = _strip_matching_outer_quotes(payload)
        if not payload:
            return None
        return DslAction(verb="TYPE", text=payload, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "KEY":
        repeat_n = 1
        raw_key = rest.strip()
        m_rep = _KEY_REPEAT_RE.match(raw_key)
        if m_rep:
            raw_key = m_rep.group(1).strip()
            repeat_n = max(1, min(60, int(m_rep.group(2))))
        combo = _normalize_key_combo(raw_key)
        if not combo:
            return None
        return DslAction(
            verb="KEY",
            text=combo,
            delta=repeat_n,
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb == "LAUNCH":
        if not rest:
            return None
        return DslAction(verb="LAUNCH", text=rest, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "FOCUS":
        if not rest:
            return None
        return DslAction(verb="FOCUS", text=rest, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "VOL":
        tok = rest.split()[0].lower() if rest else ""
        if not tok or not _VOL_RE.match(tok):
            return None
        return DslAction(verb="VOL", text=tok.rstrip("%"), raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "WAIT":
        ms: int | None = None
        if not rest:
            ms = 150
        else:
            tok = re.sub(r"(?<=\d)\s+(?=(?:ms|мс|s|sec|сек)\b)", "", rest, flags=re.I).split()[0].rstrip(",;:")
            m_w = _WAIT_UNIT_RE.match(tok)
            if m_w:
                val = float(m_w.group(1).replace(",", "."))
                unit = (m_w.group(2) or "").lower()
                if unit in ("s", "sec", "сек"):
                    val *= 1000.0
                ms = int(round(val))
        if ms is None:
            return None
        ms = max(0, min(2000, ms))
        return DslAction(verb="WAIT", delta=ms, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "WATCH":
        # WATCH [seconds] — bare number is seconds (default 5s), clamped to 0.5..120s stored as ms.
        ms_watch: int | None = None
        if not rest:
            ms_watch = 5000
        else:
            tok = re.sub(r"(?<=\d)\s+(?=(?:ms|мс|s|sec|сек)\b)", "", rest, flags=re.I).split()[0].rstrip(",;:")
            m_wt = _WAIT_UNIT_RE.match(tok)
            if m_wt:
                val = float(m_wt.group(1).replace(",", "."))
                unit = (m_wt.group(2) or "").lower()
                if unit in ("ms", "мс"):
                    ms_watch = int(round(val))
                else:
                    ms_watch = int(round(val * 1000.0))
        if ms_watch is None:
            ms_watch = 5000
        ms_watch = max(500, min(120000, ms_watch))
        return DslAction(verb="WATCH", delta=ms_watch, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    parts = _tokenize_coord_args(rest)

    if verb in ("MOVE", "ZOOM"):
        if len(parts) < 2:
            return None
        x = _parse_int(parts[0])
        y = _parse_int(parts[1])
        if x is None or y is None:
            return None
        return DslAction(
            verb=verb,
            x=_clamp_coord(x, coord_mode),
            y=_clamp_coord(y, coord_mode),
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb == "POINT":
        if len(parts) < 2:
            return None
        x = _parse_int(parts[0])
        y = _parse_int(parts[1])
        if x is None or y is None:
            return None
        coords = re.match(r"^\s*\(?\s*(?:x=)?[-+]?\d+(?:\.\d+)?[\s,;]+(?:y=)?[-+]?\d+(?:\.\d+)?\)?(?:\s+|$)", rest, re.I)
        label = rest[coords.end():].strip() if coords else " ".join(parts[2:]).strip()
        return DslAction(
            verb="POINT",
            x=_clamp_coord(x, coord_mode),
            y=_clamp_coord(y, coord_mode),
            text=label,
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb == "CLICK_TEXT":
        txt = _strip_matching_outer_quotes(rest.strip()).strip()
        if not txt:
            return None
        return DslAction(verb="CLICK_TEXT", text=txt, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb in ("SCROLL_TO", "TREE"):
        if not rest.strip():
            return None
        m_xy = re.match(
            r"^\s*\(?\s*(?:x\s*=\s*)?([+-]?\d+(?:[.,]\d+)?)[\s,;]+(?:y\s*=\s*)?([+-]?\d+(?:[.,]\d+)?)\)?\s+(.+)$",
            rest,
            re.I,
        )
        if m_xy:
            sx_raw = _parse_int(m_xy.group(1))
            sy_raw = _parse_int(m_xy.group(2))
            if sx_raw is not None and sy_raw is not None:
                sx = _clamp_coord(sx_raw, coord_mode)
                sy = _clamp_coord(sy_raw, coord_mode)
                txt = _strip_matching_outer_quotes(m_xy.group(3).strip()).strip()
                if not txt:
                    return None
                if verb == "TREE":
                    labels = [s.strip() for s in re.split(r"[/\\>→]", txt)]
                    if len(labels) > 8 or any(not s or s in (".", "..") or len(s) > 80 for s in labels):
                        return None
                    if (sx, sy) != (sx_raw, sy_raw):
                        return None
                    txt = "/".join(labels)
                return DslAction(
                    verb=verb, x=sx, y=sy, text=txt, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode
                )
        if verb == "TREE":
            return None
        txt = _strip_matching_outer_quotes(rest.strip()).strip()
        if not txt:
            return None
        return DslAction(verb="SCROLL_TO", text=txt, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "WEB_SEARCH":
        txt = _strip_matching_outer_quotes(rest.strip()).strip()
        if not txt:
            return None
        return DslAction(verb="WEB_SEARCH", text=txt, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb == "READ_PAGE":
        txt = _strip_matching_outer_quotes(rest.strip()).strip()
        return DslAction(verb="READ_PAGE", text=txt, raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)

    if verb in ("CLICK", "DCLICK", "TCLICK", "RCLICK"):
        if len(parts) < 2:
            return None
        x = _parse_int(parts[0])
        y = _parse_int(parts[1])
        if x is None or y is None:
            return None
        default_btn: Literal["left", "right", "double", "triple", "middle"] = (
            "double"
            if verb == "DCLICK"
            else "triple"
            if verb == "TCLICK"
            else "right"
            if verb == "RCLICK"
            else (alias_btn if alias_btn in _VALID_BUTTONS else "left")  # type: ignore[assignment]
        )
        btn = default_btn
        eff_verb: DslVerb = verb
        if len(parts) >= 3:
            cand = parts[2].lower().rstrip(",;:")
            mapped_btn = _BUTTON_ALIASES.get(cand)
            if mapped_btn in _VALID_BUTTONS:
                btn = mapped_btn  # type: ignore[assignment]
                if btn == "double":
                    eff_verb = "DCLICK"
                elif btn == "triple":
                    eff_verb = "TCLICK"
                elif btn == "right":
                    eff_verb = "RCLICK"
        return DslAction(
            verb=eff_verb,
            x=_clamp_coord(x, coord_mode),
            y=_clamp_coord(y, coord_mode),
            button=btn,
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb in ("DRAG", "BOX"):
        if len(parts) < 4:
            return None
        coords = [_parse_int(p) for p in parts[:4]]
        if any(c is None for c in coords):
            return None
        x1, y1, x2, y2 = (_clamp_coord(c, coord_mode) for c in coords if c is not None)
        if verb == "BOX":
            lx1, lx2 = (x1, x2) if x1 <= x2 else (x2, x1)
            ly1, ly2 = (y1, y2) if y1 <= y2 else (y2, y1)
            box_coords = re.match(
                r"^\s*\(?\s*(?:x1?\s*=\s*)?[-+]?\d+(?:[.,]\d+)?[\s,;]+"
                r"(?:y1?\s*=\s*)?[-+]?\d+(?:[.,]\d+)?\)?[\s,;]+"
                r"\(?\s*(?:x2?\s*=\s*)?[-+]?\d+(?:[.,]\d+)?[\s,;]+"
                r"(?:y2?\s*=\s*)?[-+]?\d+(?:[.,]\d+)?\)?(?:\s+|$)",
                rest,
                re.I,
            )
            label = rest[box_coords.end():].strip() if box_coords else " ".join(parts[4:]).strip()
            return DslAction(
                verb="BOX",
                x=lx1,
                y=ly1,
                x2=lx2,
                y2=ly2,
                text=label,
                raw_line=raw_line,
                turn_id=turn_id,
                coord_mode=coord_mode,
            )
        return DslAction(
            verb="DRAG",
            x=x1,
            y=y1,
            x2=x2,
            y2=y2,
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb in ("CIRCLE", "INFINITY"):
        if len(parts) < 3:
            return None
        cx = _parse_int(parts[0])
        cy = _parse_int(parts[1])
        r = _parse_int(parts[2])
        if cx is None or cy is None or r is None:
            return None
        mode_tok = parts[3].lower().rstrip(",;:") if len(parts) >= 4 else ""
        if verb == "CIRCLE":
            hold = False if mode_tok == "move" else True
        else:
            hold = True if mode_tok == "drag" else False
        return DslAction(
            verb=verb,
            x=_clamp_coord(cx, coord_mode),
            y=_clamp_coord(cy, coord_mode),
            radius=max(1, min(500, r)) if coord_mode == "norm" else max(1, r),
            hold=hold,
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb == "PATH":
        hold = True
        toks = list(parts)
        if toks and toks[-1].lower().rstrip(",;:") == "move":
            hold = False
            toks.pop()
        elif toks and toks[-1].lower().rstrip(",;:") == "drag":
            hold = True
            toks.pop()
        nums = [_parse_int(t) for t in toks]
        # Need at least 2 points (4 numbers), drop dangling odd coord if any
        if len(nums) < 4 or any(n is None for n in nums[: (len(nums) // 2) * 2]):
            return None
        pair_count = min(64, len(nums) // 2)
        pts = tuple(
            (_clamp_coord(nums[i * 2], coord_mode), _clamp_coord(nums[i * 2 + 1], coord_mode))  # type: ignore[arg-type]
            for i in range(pair_count)
        )
        return DslAction(
            verb="PATH",
            x=pts[0][0],
            y=pts[0][1],
            x2=pts[-1][0],
            y2=pts[-1][1],
            hold=hold,
            points=pts,
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    if verb == "SCROLL":
        if not parts:
            return None
        def _parse_dir_delta(dir_tok: str, mag_tok: str | None = None) -> int | None:
            d_low = dir_tok.lower()
            if d_low in ("down", "вниз"):
                mag = _parse_int(mag_tok) if mag_tok else 3
                return -abs(mag) if mag is not None else None
            if d_low in ("up", "вверх"):
                mag = _parse_int(mag_tok) if mag_tok else 3
                return abs(mag) if mag is not None else None
            return None

        if len(parts) == 1:
            dy = _parse_dir_delta(parts[0])
            if dy is None:
                dy = _parse_int(parts[0])
            if dy is None:
                return None
            return DslAction(verb="SCROLL", delta=max(-120, min(120, dy)), raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)
        if len(parts) == 2:
            dy_dir = _parse_dir_delta(parts[0], parts[1])
            if dy_dir is not None:
                return DslAction(verb="SCROLL", delta=max(-120, min(120, dy_dir)), raw_line=raw_line, turn_id=turn_id, coord_mode=coord_mode)
            x = _parse_int(parts[0])
            y = _parse_int(parts[1])
            if x is None or y is None:
                return None
            return DslAction(
                verb="SCROLL",
                x=_clamp_coord(x, coord_mode),
                y=_clamp_coord(y, coord_mode),
                delta=-3,
                raw_line=raw_line,
                turn_id=turn_id,
                coord_mode=coord_mode,
            )
        x = _parse_int(parts[0])
        y = _parse_int(parts[1])
        dy = _parse_dir_delta(parts[2], parts[3] if len(parts) >= 4 else None)
        if dy is None:
            dy = _parse_int(parts[2])
        if x is None or y is None or dy is None:
            return None
        return DslAction(
            verb="SCROLL",
            x=_clamp_coord(x, coord_mode),
            y=_clamp_coord(y, coord_mode),
            delta=max(-120, min(120, dy)),
            raw_line=raw_line,
            turn_id=turn_id,
            coord_mode=coord_mode,
        )

    return None


class StreamingDSLParser:
    """Incremental chunk-by-chunk parser emitting actions immediately on newline.

    Also streams partial `SAY` text via `on_say_delta(delta, full_text)` before
    the newline arrives so the floating Russian bubble appears right at TTFT.
    """

    def __init__(
        self,
        *,
        turn_id: int = 0,
        coord_mode: Literal["norm", "pixel"] = "norm",
        on_action: Callable[[DslAction], None] | None = None,
        on_say_delta: Callable[[str, str], None] | None = None,
        allow_prose_as_say: bool = True,
    ) -> None:
        self.turn_id = turn_id
        self.coord_mode: Literal["norm", "pixel"] = coord_mode
        self.on_action = on_action
        self.on_say_delta = on_say_delta
        self.allow_prose_as_say = allow_prose_as_say

        self._buffer = ""
        self._emitted_say_len = 0
        self._saw_non_say_action = False
        self.actions: list[DslAction] = []

    def reset(self, *, turn_id: int | None = None) -> None:
        if turn_id is not None:
            self.turn_id = turn_id
        self._buffer = ""
        self._emitted_say_len = 0
        self._saw_non_say_action = False
        self.actions.clear()

    def feed(self, chunk: str) -> list[DslAction]:
        """Feed a streamed text chunk and return any actions completed by this chunk."""
        if not chunk:
            return []
        self._buffer += chunk
        emitted: list[DslAction] = []

        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.rstrip("\r")
            emitted.extend(self._process_completed_line(line))
            self._emitted_say_len = 0

        # Live partial SAY streaming before newline arrives
        if self._buffer and not _FENCE_RE.match(self._buffer.strip()):
            self._maybe_emit_say_partial(self._buffer)

        return emitted

    def flush(self) -> list[DslAction]:
        """Parse any trailing partial line remaining at stream end."""
        if not self._buffer:
            return []
        line = self._buffer.rstrip("\r")
        self._buffer = ""
        emitted = self._process_completed_line(line)
        self._emitted_say_len = 0
        return emitted

    def _maybe_emit_say_partial(self, partial_line: str) -> None:
        if not self.on_say_delta:
            return
        m = _SAY_PREFIX_RE.match(partial_line)
        if not m:
            return
        say_text = m.group(1).rstrip("\r")
        # Hide inline `| ...` tail while streaming so `| DONE` / `| DO` never flashes in bubble
        if "|" in say_text:
            say_text = say_text.split("|", 1)[0].rstrip()
        if len(say_text) > self._emitted_say_len:
            delta = say_text[self._emitted_say_len :]
            self._emitted_say_len = len(say_text)
            self.on_say_delta(delta, say_text)

    def _process_completed_line(self, line: str) -> list[DslAction]:
        if _FENCE_RE.match(line):
            return []
        out: list[DslAction] = []
        for seg in _split_inline_pipe_segments(line):
            # Drop stray trailing prose after an action was already emitted on this turn (#87)
            eff_allow_prose = self.allow_prose_as_say and not self._saw_non_say_action
            action = parse_dsl_line(
                seg,
                turn_id=self.turn_id,
                coord_mode=self.coord_mode,
                allow_prose_as_say=eff_allow_prose,
            )
            if action is None:
                continue
            if action.verb != "SAY":
                self._saw_non_say_action = True
            if action.verb == "SAY" and self.on_say_delta:
                if len(action.text) > self._emitted_say_len:
                    delta = action.text[self._emitted_say_len :]
                    self._emitted_say_len = len(action.text)
                    self.on_say_delta(delta, action.text)
                self._emitted_say_len = 0
            self.actions.append(action)
            if self.on_action:
                self.on_action(action)
            out.append(action)
        return out


def resolve_point_to_screen(
    x: int,
    y: int,
    frame: Any,
    coord_mode: Literal["norm", "pixel"] = "norm",
    *,
    clamp: bool = True,
) -> tuple[int, int]:
    """Convert a normalized (0..1000) or JPEG-pixel point to physical screen pixels."""
    if coord_mode == "pixel":
        if clamp:
            px = max(0, min(int(frame.width) - 1, int(x)))
            py = max(0, min(int(frame.height) - 1, int(y)))
        else:
            px = int(x)
            py = int(y)
        sx, sy = frame.image_to_screen(px, py)
    else:
        nx = _clamp_norm(int(x)) if clamp else int(x)
        ny = _clamp_norm(int(y)) if clamp else int(y)
        sx, sy = frame.norm_to_screen(nx, ny)
    return clamp_to_frame_bounds(sx, sy, frame) if clamp else (int(sx), int(sy))


def clamp_to_frame_bounds(sx: int, sy: int, frame: Any) -> tuple[int, int]:
    """Clamp physical screen coordinates strictly inside the CaptureFrame screen rectangle."""
    min_x = int(frame.orig_left)
    min_y = int(frame.orig_top)
    max_x = min_x + max(1, int(frame.orig_width)) - 1
    max_y = min_y + max(1, int(frame.orig_height)) - 1
    return (max(min_x, min(max_x, int(sx))), max(min_y, min(max_y, int(sy))))


def validate_screen_coords(sx: int, sy: int, frame: Any) -> bool:
    """Return True if physical screen coordinates lie within the CaptureFrame bounds."""
    min_x = int(frame.orig_left)
    min_y = int(frame.orig_top)
    max_x = min_x + max(1, int(frame.orig_width)) - 1
    max_y = min_y + max(1, int(frame.orig_height)) - 1
    return min_x <= sx <= max_x and min_y <= sy <= max_y


def resolve_action_coords(
    action: DslAction,
    frame: Any,
    *,
    clamp: bool = True,
) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Resolve primary `(x, y)` and optional secondary `(x2, y2)` into physical screen pixels."""
    p1 = (
        resolve_point_to_screen(action.x, action.y, frame, action.coord_mode, clamp=clamp)
        if action.x is not None and action.y is not None
        else None
    )
    p2 = (
        resolve_point_to_screen(action.x2, action.y2, frame, action.coord_mode, clamp=clamp)
        if action.x2 is not None and action.y2 is not None
        else None
    )
    return (p1, p2)
