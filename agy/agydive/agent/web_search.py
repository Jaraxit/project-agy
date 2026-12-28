"""Lightweight read-only web search helper for AgyDive's `WEB_SEARCH` DSL verb.

Queries official public search feeds (Bing RSS, with Wikipedia JSON API fallback)
using Python stdlib only. Never bypasses CAPTCHAs, paywalls, or anti-bot challenges.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

_USER_AGENT = "ProjectAGY/2.4 (read-only search helper)"
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(?:script|style|noscript|svg|header|footer|nav)\b[^>]*>.*?</(?:script|style|noscript|svg|header|footer|nav)>", re.I | re.S)
_CHALLENGE_RE = re.compile(r"(?:just a moment|cf-challenge|captcha|verify you are human|access denied)", re.I)


def _extract_relevant_excerpt(html_text: str, query: str, *, max_chars: int = 420) -> str:
    """Extract a clean text snippet centered on the densest query-keyword match (never bypasses blocks)."""
    if not html_text or _CHALLENGE_RE.search(html_text[:8000]):
        return ""
    cleaned = _SCRIPT_STYLE_RE.sub(" ", html_text)
    plain = _strip_tags(cleaned)
    if len(plain) < 120:
        return ""
    words = [w.lower() for w in re.findall(r"[A-Za-zА-Яа-яЁё0-9]{3,}", query) if w.lower() not in {"the", "and", "for", "what", "today"}]
    if not words:
        return plain[:max_chars]
    low = plain.lower()
    # Pick the window with highest keyword hits (preferring answer/solution/result proximity if present).
    best_score = -1
    best_pos = 0
    for m in re.finditer(re.escape(words[0]), low):
        pos = max(0, m.start() - 120)
        win = low[pos : pos + max_chars]
        score = sum(1 for w in words if w in win)
        if score > best_score:
            best_score = score
            best_pos = pos
        if best_score >= len(words):
            break
    # Also check later occurrences of "answer is" / "solution is" / "result is" / "отв" when present.
    m_ans = re.search(r"\b(?:answer|solution)\s+(?:for\s+[^.:]{0,40}\s+)?is\s*[:\-]?\s*[\"']?[A-Za-z0-9]", low)
    if m_ans:
        ans_pos = max(0, m_ans.start() - 40)
        ans_win = low[ans_pos : ans_pos + max_chars]
        if sum(1 for w in words if w in ans_win) >= max(1, best_score - 1):
            best_pos = ans_pos
    snippet = plain[best_pos : best_pos + max_chars].strip()
    return snippet


def _fetch_top_excerpt(items: list[dict[str, str]], query: str, *, timeout_s: float = 2.5) -> str:
    for item in items[:2]:
        url = str(item.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            continue
        try:
            status, body = _fetch_text(url, timeout_s=timeout_s)
            if status != 200 or not body:
                continue
            excerpt = _extract_relevant_excerpt(body, query)
            if excerpt:
                return f"Выдержка ({item.get('title','')[:40]}): {excerpt}"
        except Exception:
            continue
    return ""


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", text or ""))).strip()


def _parse_bing_rss(xml_text: str, *, max_results: int = 5) -> list[dict[str, str]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, str]] = []
    for it in root.findall(".//item"):
        title = _strip_tags(it.findtext("title") or "")
        link = (it.findtext("link") or "").strip()
        desc = _strip_tags(it.findtext("description") or "")
        if title:
            items.append({"title": title[:120], "url": link[:180], "snippet": desc[:240]})
            if len(items) >= max_results:
                break
    return items


def _parse_wiki_json(json_text: str, *, max_results: int = 5) -> list[dict[str, str]]:
    data = json.loads(json_text)
    hits = (data.get("query") or {}).get("search") or []
    items: list[dict[str, str]] = []
    for hit in hits:
        title = _strip_tags(str(hit.get("title") or ""))
        snip = _strip_tags(str(hit.get("snippet") or ""))
        if title:
            slug = urllib.parse.quote(title.replace(" ", "_"))
            items.append(
                {
                    "title": title[:120],
                    "url": f"https://en.wikipedia.org/wiki/{slug}"[:180],
                    "snippet": snip[:240],
                }
            )
            if len(items) >= max_results:
                break
    return items


def _fetch_text(url: str, timeout_s: float) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html, application/rss+xml, application/xml, application/json;q=0.9",
            "Accept-Language": "en-US,en;q=0.8,ru;q=0.6",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=max(1.0, float(timeout_s))) as resp:
        status = int(getattr(resp, "status", 200))
        body = resp.read(200_000).decode("utf-8", errors="replace")
        return status, body


def web_search(
    query: str,
    *,
    max_results: int = 5,
    timeout_s: float = 4.0,
) -> dict[str, Any]:
    """Run a lightweight public web search via Bing RSS (fallback: Wikipedia API)."""
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "empty_query", "results": []}
    cap = max(1, min(8, int(max_results)))
    errors: list[str] = []

    bing_url = f"https://www.bing.com/search?q={urllib.parse.quote_plus(q)}&format=rss"
    try:
        status, body = _fetch_text(bing_url, timeout_s=timeout_s)
        if status == 200 and "<item>" in body:
            items = _parse_bing_rss(body, max_results=cap)
            if items:
                excerpt = _fetch_top_excerpt(items, q, timeout_s=min(2.5, float(timeout_s)))
                return {"ok": True, "source": "bing_rss", "query": q, "results": items, "excerpt": excerpt}
        else:
            errors.append(f"bing_http_{status}")
    except urllib.error.HTTPError as exc:
        errors.append(f"bing_http_{exc.code}")
    except Exception as exc:
        errors.append(f"bing:{str(exc)[:60]}")

    wiki_url = (
        "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
        f"&srlimit={cap}&srsearch={urllib.parse.quote_plus(q)}"
    )
    try:
        status, body = _fetch_text(wiki_url, timeout_s=timeout_s)
        if status == 200:
            items = _parse_wiki_json(body, max_results=cap)
            if items:
                return {"ok": True, "source": "wikipedia", "query": q, "results": items}
        else:
            errors.append(f"wiki_http_{status}")
    except Exception as exc:
        errors.append(f"wiki:{str(exc)[:60]}")

    return {"ok": False, "error": ", ".join(errors) or "no_results", "results": []}


def format_search_results(res: dict[str, Any], *, max_chars: int = 850) -> str:
    """Format search result dict into a compact prompt block for the next agent step."""
    if not res or not res.get("ok"):
        err = str((res or {}).get("error") or "unavailable")
        return f"WEB_SEARCH err ({err}) — при необходимости открой поиск в браузере."
    items = res.get("results") or []
    src = str(res.get("source") or "web")
    lines = [f"[WEB:{src}] «{res.get('query', '')}»:"]
    total = len(lines[0])
    excerpt = str(res.get("excerpt") or "").strip()
    if excerpt:
        ex_line = excerpt[:460]
        lines.append(ex_line)
        total += len(ex_line) + 1
    for i, item in enumerate(items, 1):
        title = str(item.get("title") or "").strip()
        snip = str(item.get("snippet") or "").strip()
        ln = f"{i}. {title}" + (f" — {snip}" if snip else "")
        if total + len(ln) + 1 > max_chars:
            rem = max(0, max_chars - total - 2)
            if rem > 20:
                lines.append(ln[:rem] + "…")
            break
        lines.append(ln)
        total += len(ln) + 1
    return "\n".join(lines)
