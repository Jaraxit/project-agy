"""Modular, local, opt-in external connectors for AgyScout.

Supported connector types:
- ``rss``: Custom RSS 2.0 / Atom feeds (news sites, release feeds, blogs, YouTube/Reddit RSS) — read-only.
- ``ics``: iCalendar (.ics / iCal) URL returning upcoming events within 48 h — read-only.
- ``imap``: IMAP over SSL (headers only: From/Subject/Date, ``readonly=True``, never marks read) — read-only.
- ``telegram``: Telegram Bot API outbound push notification (to user's own chat_id).
- ``discord``: Discord Webhook outbound push notification (to user's private webhook URL).

Security guarantees:
- Config lives strictly locally in ``data/scout_connectors.json``.
- Secrets (IMAP password, bot token, webhook URL, full private ICS URL) are NEVER returned in clear
  by ``public_view()``, NEVER logged, and NEVER sent to any LLM context.
- Every connector is opt-in and disabled/empty by default.
"""

from __future__ import annotations

import copy
import email
import email.header
import hashlib
import imaplib
import ipaddress
import json
import logging
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from core.ssl_utils import get_ssl_context
from .storage import _atomic_write_json, _read_json

LOG = logging.getLogger(__name__)
CONNECTOR_TYPES = ("rss", "ics", "imap", "telegram", "discord")
MAX_CONNECTORS = 25
_MAX_RSS_BYTES = 1_000_000
_MAX_ICS_BYTES = 1_500_000
_XML_DANGEROUS_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_WINDOWS_TZ_TO_IANA: dict[str, str] = {
    "russian standard time": "Europe/Moscow",
    "fle standard time": "Europe/Kyiv",
    "e. europe standard time": "Europe/Chisinau",
    "belarus standard time": "Europe/Minsk",
    "central european standard time": "Europe/Berlin",
    "w. europe standard time": "Europe/Berlin",
    "romance standard time": "Europe/Paris",
    "gmt standard time": "Europe/London",
    "utc": "UTC",
    "eastern standard time": "America/New_York",
    "central standard time": "America/Chicago",
    "mountain standard time": "America/Denver",
    "pacific standard time": "America/Los_Angeles",
    "china standard time": "Asia/Shanghai",
    "tokyo standard time": "Asia/Tokyo",
    "india standard time": "Asia/Kolkata",
    "israel standard time": "Asia/Jerusalem",
    "turkey standard time": "Europe/Istanbul",
    "west asia standard time": "Asia/Tashkent",
    "central asia standard time": "Asia/Almaty",
}

try:
    import defusedxml.ElementTree as _defused_et  # type: ignore
except Exception:
    _defused_et = None


def safe_xml_fromstring(raw: bytes) -> ET.Element:
    """Parse external XML safely against entity-expansion / DTD attacks (works with or without defusedxml)."""
    if _defused_et is not None:
        return _defused_et.fromstring(raw)
    # Reject DTD/ENTITY declarations in ASCII/UTF-8 and UTF-16 encodings before invoking Expat.
    if _XML_DANGEROUS_RE.search(raw):
        raise ValueError("DTD/entity declarations are forbidden in external XML")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            decoded_u16 = raw.decode("utf-16")
            if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", decoded_u16, re.IGNORECASE):
                raise ValueError("DTD/entity declarations are forbidden in external XML")
        except UnicodeDecodeError:
            raise ValueError("Invalid UTF-16 XML payload")
    parser = ET.XMLParser()
    expat = getattr(parser, "parser", None)
    if expat is not None:
        def _forbid(*_args: Any, **_kwargs: Any) -> None:
            raise ValueError("DTD/entity declarations are forbidden in external XML")
        if hasattr(expat, "SetParamEntityParsing"):
            expat.SetParamEntityParsing(0)
        expat.StartDoctypeDeclHandler = _forbid
        expat.EntityDeclHandler = _forbid
        expat.UnparsedEntityDeclHandler = _forbid
        expat.ExternalEntityRefHandler = _forbid
    parser.feed(raw)
    return parser.close()


def _safe_text(value: Any, limit: int = 160) -> str:
    from .scout_reader import redact_text
    text = " ".join(str(value or "").split())
    return redact_text(text, limit=limit)


def _decode_mime_header(raw: str) -> str:
    if not raw:
        return ""
    parts = []
    for chunk, enc in email.header.decode_header(raw):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(enc or "utf-8", errors="replace"))
            except Exception:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return _safe_text("".join(parts), 180)


def _valid_http_url(url: str, *, require_public: bool = True) -> str:
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme not in ("https", "http") or not parsed.netloc or not parsed.hostname:
        raise ValueError("URL must start with https:// or http://")
    if require_public:
        host = parsed.hostname.strip().lower()
        if host in ("localhost", "ip6-localhost") or host.endswith(".local"):
            raise ValueError("Localhost/private URLs are forbidden")
        try:
            ip = ipaddress.ip_address(host.strip("[]"))
            mapped = getattr(ip, "ipv4_mapped", None)
            if mapped is not None:
                ip = mapped
            if not ip.is_global:
                raise ValueError(f"Non-public IP URL forbidden ({ip})")
        except ValueError as exc:
            if "forbidden" in str(exc).lower():
                raise
    return clean


def _parse_feed_bytes(raw: bytes, limit: int = 5) -> list[dict[str, str]]:
    """Parse both RSS 2.0 (<item>) and Atom (<entry>) feeds safely."""
    root = safe_xml_fromstring(raw)
    items: list[dict[str, str]] = []
    # RSS 2.0
    rss_items = root.findall(".//item")
    if rss_items:
        for it in rss_items[:limit]:
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub = (it.findtext("pubDate") or "").strip()
            if not title:
                continue
            identity = (it.findtext("guid") or "").strip() or f"{title}|{link}"
            uid = hashlib.sha1(identity.encode("utf-8", errors="ignore")).hexdigest()[:12]
            items.append({
                "id": uid,
                "title": _safe_text(title, 180),
                "date": pub[:40],
                "url": link if link.startswith(("https://", "http://")) else "",
            })
        return items
    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries = root.findall(".//a:entry", ns) or root.findall(".//{*}entry")
    skip_rels = {"self", "edit", "hub", "replies", "enclosure"}
    for ent in entries[:limit]:
        title_el = ent.find("a:title", ns)
        if title_el is None:
            title_el = ent.find("{*}title")
        if title_el is None:
            title_el = ent.find("title")
        title = ("".join(title_el.itertext()) if title_el is not None else "") or ""
        link = ""
        links = ent.findall("a:link", ns) or ent.findall("{*}link") or ent.findall("link")
        link_el = next((el for el in links if str(el.get("rel") or "alternate").lower() == "alternate"), None)
        if link_el is None:
            link_el = next((el for el in links if str(el.get("rel") or "").lower() not in skip_rels), None)
        if link_el is not None:
            link = str(link_el.attrib.get("href") or (link_el.text or "")).strip()
        pub_el = None
        for tag in ("a:updated", "{*}updated", "updated", "a:published", "{*}published", "published"):
            cand = ent.find(tag, ns) if tag.startswith("a:") else ent.find(tag)
            if cand is not None:
                pub_el = cand
                break
        pub = (pub_el.text if pub_el is not None else "") or ""
        title = title.strip()
        if not title:
            continue
        identity = (ent.findtext("a:id", namespaces=ns) or ent.findtext("{*}id") or ent.findtext("id") or "").strip() or f"{title}|{link}"
        uid = hashlib.sha1(identity.encode("utf-8", errors="ignore")).hexdigest()[:12]
        items.append({
            "id": uid,
            "title": _safe_text(title, 180),
            "date": pub[:40],
            "url": link if link.startswith(("https://", "http://")) else "",
        })
    return items


def _is_valid_discord_webhook(url: str) -> bool:
    try:
        p = urllib.parse.urlparse(str(url or "").strip())
    except ValueError:
        return False
    return (
        p.scheme == "https"
        and (p.hostname or "").lower() in ("discord.com", "discordapp.com")
        and p.path.startswith("/api/webhooks/")
    )


def _parse_ics_dt(val: str, tzid: str = "") -> datetime | None:
    s = str(val or "").strip()
    if not s:
        return None
    tz_obj = timezone.utc
    if tzid and not s.endswith("Z"):
        clean_tz = tzid.strip('"').strip()
        mapped_tz = _WINDOWS_TZ_TO_IANA.get(clean_tz.lower(), clean_tz)
        try:
            from zoneinfo import ZoneInfo
            tz_obj = ZoneInfo(mapped_tz)
        except Exception:
            LOG.warning("Unknown ICS TZID %r; falling back to UTC", clean_tz)
            tz_obj = timezone.utc
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            dt = datetime.strptime(s, fmt)
            if fmt.endswith("Z"):
                return dt.replace(tzinfo=timezone.utc)
            return dt.replace(tzinfo=tz_obj).astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _parse_ics_duration(raw: str) -> timedelta | None:
    m = re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", str(raw or "").strip().upper())
    if not m or not any(m.groups()):
        return None
    weeks, days, hours, mins, secs = (int(x or 0) for x in m.groups())
    return timedelta(weeks=weeks, days=days, hours=hours, minutes=mins, seconds=secs)


def _next_rrule_occurrence(dt: datetime, rrule: str, win_start: datetime, win_end: datetime) -> datetime | None:
    """Resolve simple DAILY/WEEKLY RRULE occurrences inside the window."""
    parts = dict(kv.split("=", 1) for kv in rrule.upper().split(";") if "=" in kv)
    freq = parts.get("FREQ", "")
    try:
        interval = max(1, int(parts.get("INTERVAL", "1")))
    except ValueError:
        interval = 1
    step = timedelta(days=interval) if freq == "DAILY" else (timedelta(weeks=interval) if freq == "WEEKLY" else None)
    if step is None:
        return None
    until_dt = _parse_ics_dt(parts["UNTIL"]) if parts.get("UNTIL") else None
    cur = dt
    if cur < win_start:
        delta_s = (win_start - cur).total_seconds()
        jumps = int(delta_s // step.total_seconds())
        cur = cur + step * jumps
    for _ in range(4):
        if until_dt and cur > until_dt:
            return None
        if win_start <= cur <= win_end:
            return cur
        if cur > win_end:
            return None
        cur += step
    return None


def _parse_ics_upcoming(raw_text: str, *, hours: int = 48, limit: int = 8) -> list[dict[str, str]]:
    """Lightweight read-only parser for upcoming/in-progress VEVENT items (skips nested VALARM)."""
    unfolded = re.sub(r"\r?\n[ \t]", "", raw_text)
    now_ref = datetime.now(timezone.utc)
    win_start = now_ref - timedelta(hours=1)
    cutoff = now_ref + timedelta(hours=hours)
    events: list[tuple[datetime, dict[str, str]]] = []
    in_ev = False
    in_alarm = False
    cur: dict[str, str] = {}
    dt_tz = ""
    end_tz = ""
    for raw_line in unfolded.splitlines():
        line = raw_line.strip()
        upper = line.upper()
        if upper == "BEGIN:VEVENT":
            in_ev = True
            in_alarm = False
            cur = {}
            dt_tz = ""
            end_tz = ""
        elif upper == "BEGIN:VALARM" and in_ev:
            in_alarm = True
        elif upper == "END:VALARM" and in_ev:
            in_alarm = False
        elif upper == "END:VEVENT" and in_ev:
            in_ev = False
            in_alarm = False
            dt = _parse_ics_dt(cur.get("DTSTART", ""), tzid=dt_tz)
            summary = _safe_text(cur.get("SUMMARY", ""), 140)
            if cur.get("STATUS", "").upper() == "CANCELLED" or not dt or not summary:
                continue
            dt_end = _parse_ics_dt(cur.get("DTEND", ""), tzid=end_tz) if cur.get("DTEND") else None
            if dt_end is None and cur.get("DURATION"):
                dur = _parse_ics_duration(cur["DURATION"])
                if dur is not None:
                    dt_end = dt + dur
            if dt < win_start and cur.get("RRULE"):
                occ = _next_rrule_occurrence(dt, cur["RRULE"], win_start, cutoff)
                if occ is not None:
                    dt = occ
            in_progress = bool(dt_end is not None and dt < now_ref <= dt_end)
            if (win_start <= dt <= cutoff) or in_progress:
                raw_uid = cur.get("UID", "").strip()
                identity = f"{raw_uid}|{dt.isoformat()}" if raw_uid else f"{summary}|{dt.isoformat()}"
                uid = hashlib.sha1(identity.encode("utf-8", errors="ignore")).hexdigest()[:12]
                events.append((dt, {
                    "id": uid,
                    "title": summary,
                    "start": dt.strftime("%Y-%m-%d %H:%M UTC"),
                    "location": _safe_text(cur.get("LOCATION", ""), 80),
                }))
        elif in_ev and not in_alarm and ":" in line:
            key, val = line.split(":", 1)
            base_key = key.split(";", 1)[0].upper()
            if base_key == "DTSTART":
                m_tz = re.search(r"(?:^|;)TZID=([^;:]+)", key, re.I)
                dt_tz = m_tz.group(1) if m_tz else ""
                cur[base_key] = val.strip()
            elif base_key == "DTEND":
                m_tz = re.search(r"(?:^|;)TZID=([^;:]+)", key, re.I)
                end_tz = m_tz.group(1) if m_tz else ""
                cur[base_key] = val.strip()
            elif base_key in ("DURATION", "RRULE", "UID"):
                cur[base_key] = val.strip()
            elif base_key in ("SUMMARY", "LOCATION", "STATUS"):
                cur[base_key] = re.sub(r"\\([\\,;nN])", lambda m: "\n" if m[1].lower() == "n" else m[1], val.strip())
    events.sort(key=lambda pair: pair[0])
    return [ev for _, ev in events[:limit]]


def _open_public_url(url: str, opener: Callable[..., Any], *, timeout: int = 10) -> Any:
    """Validate public target and redirect hops on real network fetches (preserve injected test openers)."""
    req = urllib.request.Request(url, headers={"User-Agent": "ProjectAGY-Scout/2.4.5.2"})
    if opener is urllib.request.urlopen:
        from .scout_reader import open_public_url
        return open_public_url(req, timeout=timeout, max_hops=5)
    return opener(req, timeout=timeout, context=get_ssl_context())


def _read_bounded_exact(res: Any, limit: int) -> bytes:
    raw = res.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Feed response exceeded {limit} bytes (truncated)")
    return raw


def _fetch_rss(cfg: dict[str, Any], opener: Callable[..., Any]) -> list[dict[str, str]]:
    url = _valid_http_url(cfg.get("url", ""))
    with _open_public_url(url, opener, timeout=10) as res:
        raw = _read_bounded_exact(res, _MAX_RSS_BYTES)
    return _parse_feed_bytes(raw, limit=5)


def _fetch_ics(cfg: dict[str, Any], opener: Callable[..., Any]) -> list[dict[str, str]]:
    url = _valid_http_url(cfg.get("url", ""))
    with _open_public_url(url, opener, timeout=10) as res:
        raw = _read_bounded_exact(res, _MAX_ICS_BYTES).decode("utf-8", errors="replace")
    return _parse_ics_upcoming(raw, hours=48, limit=8)


def _validate_imap_cfg(cfg: dict[str, Any]) -> tuple[str, int, str, str, str]:
    host = str(cfg.get("host") or "").strip()
    username = str(cfg.get("username") or "").strip()
    password = str(cfg.get("password") or "")
    mailbox = str(cfg.get("mailbox") or "INBOX").strip() or "INBOX"
    if not host or not username or not password:
        raise ValueError("IMAP host, username, and password are required")
    for label, val in (("host", host), ("username", username), ("mailbox", mailbox)):
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in val):
            raise ValueError(f"Invalid control character in IMAP {label}")
    port = int(cfg.get("port") or 993)
    if not (1 <= port <= 65535):
        raise ValueError("IMAP port must be between 1 and 65535")
    return host, port, username, password, mailbox


def _imap_quote_mailbox(name: str) -> str:
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _fetch_imap_headers(cfg: dict[str, Any], imap_cls: Any = None) -> list[dict[str, str]]:
    host, port, username, password, mailbox = _validate_imap_cfg(cfg)
    cls = imap_cls or imaplib.IMAP4_SSL
    if imap_cls is None:
        conn = cls(host, port, ssl_context=get_ssl_context(), timeout=15)
    else:
        conn = cls(host, port, ssl_context=get_ssl_context())
    try:
        conn.login(username, password)
        sel_target = mailbox if (imap_cls is not None and re.fullmatch(r"[A-Za-z0-9_.-]+", mailbox)) else _imap_quote_mailbox(mailbox)
        sel_typ, _ = conn.select(sel_target, readonly=True)
        if sel_typ != "OK":
            raise RuntimeError(f"IMAP select failed for {mailbox}")
        typ, data = conn.search(None, "UNSEEN")
        if typ != "OK":
            raise RuntimeError("IMAP search failed")
        if not data or not data[0]:
            return []
        ids = data[0].split()[-6:]
        items: list[dict[str, str]] = []
        for mid in reversed(ids):
            t2, msg_data = conn.fetch(mid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)])")
            if t2 != "OK" or not msg_data:
                raise RuntimeError("IMAP header fetch failed")
            raw_hdr = b""
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2:
                    raw_hdr = part[1]
                    break
            if not raw_hdr:
                continue
            parsed = email.message_from_bytes(raw_hdr)
            subj = _decode_mime_header(parsed.get("Subject", "(no subject)"))
            frm = _decode_mime_header(parsed.get("From", ""))
            dt = _safe_text(parsed.get("Date", ""), 40)
            msgid = str(parsed.get("Message-ID") or hashlib.sha256(raw_hdr).hexdigest())
            uid = hashlib.sha1(msgid.encode("utf-8", errors="ignore")).hexdigest()[:12]
            items.append({"id": uid, "title": subj, "from": frm, "date": dt})
        return items
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _push_telegram(cfg: dict[str, Any], text: str, opener: Callable[..., Any]) -> None:
    token = str(cfg.get("botToken") or "").strip()
    chat_id = str(cfg.get("chatId") or "").strip()
    if not token or not chat_id:
        raise ValueError("Telegram botToken and chatId required")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({"chat_id": chat_id, "text": f"AgyScout\n{text[:3500]}"}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with opener(req, timeout=10, context=get_ssl_context()) as res:
        res.read(1024)


def _push_discord(cfg: dict[str, Any], text: str, opener: Callable[..., Any]) -> None:
    url = _valid_http_url(cfg.get("webhookUrl", ""))
    if not _is_valid_discord_webhook(url):
        raise ValueError("Invalid Discord webhook URL")
    body = json.dumps({"content": f"**AgyScout**\n{text[:1900]}"}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "ProjectAGY-Scout/2.4.5.2"},
        method="POST",
    )
    with opener(req, timeout=10, context=get_ssl_context()) as res:
        res.read(1024)


def _mask_connector(rec: dict[str, Any]) -> dict[str, Any]:
    ctype = str(rec.get("type") or "")
    cfg = rec.get("config") or {}
    safe_cfg: dict[str, Any] = {}
    if ctype == "rss":
        u = str(cfg.get("url") or "")
        safe_cfg["urlSet"] = bool(u)
        safe_cfg["host"] = (urllib.parse.urlparse(u).hostname or "") if u else ""
    elif ctype == "ics":
        u = str(cfg.get("url") or "")
        safe_cfg["urlSet"] = bool(u)
        safe_cfg["host"] = (urllib.parse.urlparse(u).hostname or "") if u else ""
    elif ctype == "imap":
        safe_cfg["host"] = str(cfg.get("host") or "")
        safe_cfg["port"] = int(cfg.get("port") or 993)
        safe_cfg["username"] = str(cfg.get("username") or "")
        safe_cfg["mailbox"] = str(cfg.get("mailbox") or "INBOX")
        safe_cfg["passwordSet"] = bool(cfg.get("password"))
    elif ctype == "telegram":
        safe_cfg["chatId"] = str(cfg.get("chatId") or "")
        safe_cfg["botTokenSet"] = bool(cfg.get("botToken"))
    elif ctype == "discord":
        safe_cfg["webhookSet"] = bool(cfg.get("webhookUrl"))
    return {
        "id": rec.get("id", ""),
        "type": ctype,
        "name": rec.get("name", ""),
        "enabled": bool(rec.get("enabled", True)),
        "direction": "push" if ctype in ("telegram", "discord") else "read",
        "lastStatus": rec.get("lastStatus", "idle"),
        "lastCheck": int(rec.get("lastCheck") or 0),
        "config": safe_cfg,
    }


class ConnectorStore:
    """Thread-safe local store for AgyScout external connectors (secrets stay strictly on disk)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        raw = _read_json(self.path, {})
        self.items: list[dict[str, Any]] = list(raw.get("connectors") or []) if isinstance(raw, dict) else []

    def _save(self) -> None:
        _atomic_write_json(self.path, {"connectors": self.items})

    def list_public(self) -> list[dict[str, Any]]:
        with self._lock:
            return [_mask_connector(r) for r in self.items]

    def add(self, ctype: str, name: str, config: dict[str, Any], *, enabled: bool = True) -> dict[str, Any]:
        ct = str(ctype or "").strip().lower()
        if ct not in CONNECTOR_TYPES:
            raise ValueError(f"Unsupported connector type: {ct}")
        clean_name = _safe_text(name or ct.upper(), 60)
        clean_cfg = dict(config or {})
        if ct in ("rss", "ics"):
            clean_cfg["url"] = _valid_http_url(clean_cfg.get("url", ""))
        elif ct == "imap":
            host, port, username, _password, mailbox = _validate_imap_cfg(clean_cfg)
            clean_cfg["host"] = host
            clean_cfg["port"] = port
            clean_cfg["username"] = username
            clean_cfg["mailbox"] = mailbox
        elif ct == "telegram":
            if not clean_cfg.get("botToken") or not clean_cfg.get("chatId"):
                raise ValueError("Telegram botToken and chatId are required")
        elif ct == "discord":
            u = _valid_http_url(clean_cfg.get("webhookUrl", ""))
            if not _is_valid_discord_webhook(u):
                raise ValueError("Invalid Discord webhook URL")
            clean_cfg["webhookUrl"] = u
        with self._lock:
            if len(self.items) >= MAX_CONNECTORS:
                raise ValueError(f"Connector limit reached ({MAX_CONNECTORS})")
            rec = {
                "id": secrets.token_hex(4),
                "type": ct,
                "name": clean_name,
                "enabled": bool(enabled),
                "config": clean_cfg,
                "lastStatus": "idle",
                "lastCheck": 0,
                "lastSeenIds": [],
            }
            self.items.append(rec)
            self._save()
            return _mask_connector(rec)

    def toggle(self, cid: str, enabled: bool) -> dict[str, Any] | None:
        with self._lock:
            for r in self.items:
                if r.get("id") == cid:
                    r["enabled"] = bool(enabled)
                    self._save()
                    return _mask_connector(r)
        return None

    def delete(self, cid: str) -> bool:
        with self._lock:
            before = len(self.items)
            self.items = [r for r in self.items if r.get("id") != cid]
            if len(self.items) != before:
                self._save()
                return True
        return False

    def poll_readers(
        self,
        *,
        urlopen_fn: Callable[..., Any] | None = None,
        imap_cls: Any = None,
    ) -> list[dict[str, Any]]:
        """Poll all enabled read-only connectors (RSS/Atom, ICS, IMAP headers)."""
        opener = urlopen_fn or urllib.request.urlopen
        with self._lock:
            targets = [copy.deepcopy(r) for r in self.items if r.get("enabled") and r.get("type") in ("rss", "ics", "imap")]
        digest: list[dict[str, Any]] = []
        updates: list[tuple[str, str, list[dict[str, str]]]] = []
        for rec in targets:
            ct = rec["type"]
            cid = rec["id"]
            try:
                if ct == "rss":
                    rows = _fetch_rss(rec["config"], opener)
                elif ct == "ics":
                    rows = _fetch_ics(rec["config"], opener)
                else:
                    rows = _fetch_imap_headers(rec["config"], imap_cls=imap_cls)
                rows = list({row["id"]: row for row in rows}.values())
                seen = set(rec.get("lastSeenIds") or [])
                new_rows = [it for it in rows if it.get("id") not in seen]
                status = "ok"
            except Exception as exc:
                rows = []
                new_rows = []
                status = f"error:{type(exc).__name__}"
            updates.append((cid, status, new_rows))
            digest.append({
                "id": cid,
                "type": ct,
                "name": rec["name"],
                "status": status,
                "newCount": len(new_rows),
                "items": new_rows or rows[:5],
            })
        if updates:
            mutated = False
            now_ts = int(time.time())
            with self._lock:
                by_id = {orig.get("id"): orig for orig in self.items}
                for idx, (cid, status, new_rows) in enumerate(updates):
                    orig = by_id.get(cid)
                    if orig is None:
                        continue
                    orig["lastCheck"] = now_ts
                    orig["lastStatus"] = status
                    if status == "ok" and new_rows:
                        cur_list = list(orig.get("lastSeenIds") or [])
                        cur_seen = set(cur_list)
                        fresh = [x for x in new_rows if x.get("id") not in cur_seen]
                        if fresh:
                            orig["lastSeenIds"] = (cur_list + [x["id"] for x in fresh])[-80:]
                            digest[idx]["newCount"] = len(fresh)
                            digest[idx]["items"] = fresh
                    mutated = True
                if mutated:
                    self._save()
        return digest

    def broadcast_push(
        self,
        text: str,
        *,
        types: set[str] | None = None,
        urlopen_fn: Callable[..., Any] | None = None,
    ) -> list[dict[str, str]]:
        """Send outbound push via enabled Telegram / Discord connectors (optionally filtered by type)."""
        opener = urlopen_fn or urllib.request.urlopen
        allowed = {t.lower() for t in types} if types is not None else {"telegram", "discord"}
        with self._lock:
            targets = [copy.deepcopy(r) for r in self.items if r.get("enabled") and r.get("type") in allowed and r.get("type") in ("telegram", "discord")]
        results: list[dict[str, str]] = []
        for rec in targets:
            cid = rec["id"]
            ct = rec["type"]
            try:
                if ct == "telegram":
                    _push_telegram(rec["config"], text, opener)
                else:
                    _push_discord(rec["config"], text, opener)
                st = "ok"
            except Exception as exc:
                st = f"error:{type(exc).__name__}"
            results.append({"id": cid, "type": ct, "status": st})
        if results:
            mutated = False
            now_ts = int(time.time())
            with self._lock:
                by_id = {orig.get("id"): orig for orig in self.items}
                for item in results:
                    orig = by_id.get(item["id"])
                    if orig is None:
                        continue
                    orig["lastCheck"] = now_ts
                    orig["lastStatus"] = item["status"]
                    mutated = True
                if mutated:
                    self._save()
        return results
