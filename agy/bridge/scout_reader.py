"""Strictly read-only omniscient reader for AgyScout.

Security contract:
- Every action in READ_ONLY_ACTIONS is strictly read-only: zero file writes,
  deletes, renames, moves, Registry writes, process kills, package installs,
  window moves, clipboard writes, or mutating commands.
- All outputs are bounded in size/time/count and surgically redacted so obvious
  credentials, API keys, passwords, Bearer tokens, and private key blocks are
  never sent to the model or stored in the audit log.
- Any modification requested by the user or suggested by AgyScout MUST go
  through explicit-approval delegation to Antigravity (never executed here).
"""

from __future__ import annotations

import hashlib
import html
import http.client
import ipaddress
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core import updater
from core.ssl_utils import get_ssl_context
from . import scout_scanners as scanners

try:
    import winreg  # type: ignore
except Exception:  # pragma: no cover
    winreg = None

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_TEXT_BYTES = 16_000
MAX_WEB_BYTES = 400_000
MAX_READ_REQUESTS_PER_ROUND = 6

# Surgical secret redaction — masks real credentials while keeping paths, UUIDs,
# commit SHAs, code identifiers, and readable config keys intact.
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----[\s\S]{0,8192}?-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----"
)
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:proj-|ant-)?[A-Za-z0-9_-]{18,}|AIza[0-9A-Za-z_-]{25,}|"
    r"xox[baprs]-[0-9A-Za-z-]{16,}|AKIA[0-9A-Z]{16})\b"
)
_KV_SECRET_RE = re.compile(
    r'(?im)(["\']?(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|'
    r'refresh[_-]?token|auth[_-]?token|client[_-]?secret|bot[_-]?token|'
    r'pairing[_-]?token|update[_-]?github[_-]?token|webhook[_-]?url|private[_-]?key|'
    r'cookie|set-cookie|authorization)["\']?'
    r'\s*[:=]\s*)("([^"\r\n]{4,})"|\'([^\'\r\n]{4,})\'|(?:Bearer\s+)?[^\s,;}\]]{4,})'
)
_BASIC_AUTH_URL_RE = re.compile(r"(?i)(https?://)([^/\s:@]+:[^/\s@]+@)")
_PARTIAL_PRIVKEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----(?:\r?\n[A-Za-z0-9+/= \t:-]{1,128}){0,96}"
)
_SENSITIVE_KEY_NAME_RE = re.compile(
    r"(?i)(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|cookie|credential|session[_-]?id|pairing|webhook)"
)
_BLOCKED_SENSITIVE_FILES = {
    "scout_connectors.json",
    "config.json",
    "keystore.properties",
    "cookies",
    "login data",
    "web data",
    "local state",
    "key4.db",
    "logins.json",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    ".netrc",
    "_netrc",
    "credentials.json",
}
_BLOCKED_SENSITIVE_EXTS = {".pem", ".key", ".pfx", ".p12", ".jks", ".keystore", ".kdbx"}
_BROWSER_SQLITE_BLOCKED = {"cookies", "login data", "web data", "history", "key4.db", "cookies.sqlite"}
_SENSITIVE_WINDOW_RE = re.compile(
    r"(?i)(?:1password|bitwarden|keepass|lastpass|dashlane|enpass|nordpass|proton\s*pass|"
    r"incognito|inprivate|private\s+browsing|инкогнито|приватное\s+окно|"
    r"metamask|phantom|ledger\s*live|trezor|paypal|banking|онлайн[\s-]?банк|"
    r"sign\s+in\b|log\s*in\b|password|парол)"
)
_SCREEN_ERROR_RE = re.compile(
    r"(?i)(?:\b(?:error|exception|traceback|failed|failure|crash|fatal|denied|timeout|"
    r"syntaxerror|typeerror|keyerror|valueerror|attributeerror|winerror|errno|bsod|"
    r"http\s*5\d\d|http\s*404|unhandled)\b|ошибка|сбой|не\s+удалось|отказано|вылет|исключение)"
)

_REG_HIVES = {
    "HKCU": lambda: winreg.HKEY_CURRENT_USER,
    "HKEY_CURRENT_USER": lambda: winreg.HKEY_CURRENT_USER,
    "HKLM": lambda: winreg.HKEY_LOCAL_MACHINE,
    "HKEY_LOCAL_MACHINE": lambda: winreg.HKEY_LOCAL_MACHINE,
    "HKCR": lambda: winreg.HKEY_CLASSES_ROOT,
    "HKEY_CLASSES_ROOT": lambda: winreg.HKEY_CLASSES_ROOT,
    "HKU": lambda: winreg.HKEY_USERS,
    "HKEY_USERS": lambda: winreg.HKEY_USERS,
    "HKCC": lambda: winreg.HKEY_CURRENT_CONFIG,
    "HKEY_CURRENT_CONFIG": lambda: winreg.HKEY_CURRENT_CONFIG,
}

_GIT_ALLOWED_SUBCOMMANDS = {"status", "log", "diff", "branch", "show", "rev-parse", "remote"}
_SQL_FORBIDDEN_RE = re.compile(
    r"(?i)\b(?:insert|update|delete|drop|alter|create|replace|attach|detach|vacuum|reindex|exec|grant|revoke)\b"
)
_NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

READ_ONLY_ACTIONS = (
    "fs_drives",
    "fs_list",
    "fs_stat",
    "fs_search",
    "fs_read",
    "archive_list",
    "diff_preview",
    "log_tail",
    "reg_read",
    "reg_search",
    "processes",
    "services",
    "scheduled_tasks",
    "startup_audit",
    "win_events",
    "winget_check",
    "installed_apps",
    "gpu_sensors",
    "power_status",
    "audio_list",
    "usb_devices",
    "net_diag",
    "windows_list",
    "ui_tree",
    "screen_ocr",
    "screen_capture",
    "clipboard_read",
    "env_vars",
    "git_read",
    "github_read",
    "web_read",
    "sqlite_read",
    "adb_read",
    "memory_read",
    "connectors_read",
    "agy_state",
)

READ_ACTIONS_PROMPT_SPEC = (
    "READ-ONLY TOOLS (return readRequests: [{\"action\": ..., ...}], up to 6 per round, max 2 follow-up rounds — strictly read-only, zero edits!):\n"
    "- fs_drives {}\n"
    "- fs_list {path, sort?:\"size\"|\"mtime\"|\"name\", limit?}\n"
    "- fs_stat {path, maxFiles?}\n"
    "- fs_search {path, pattern?, minSizeMb?, maxAgeDays?, limit?}\n"
    "- fs_read {path, startLine?, endLine?, maxChars?}\n"
    "- archive_list {path}\n"
    "- diff_preview {pathA, pathB, maxLines?}\n"
    "- log_tail {path, lines?, filter?}\n"
    "- reg_read {path (e.g. \"HKCU\\\\Software\\\\...\")}\n"
    "- reg_search {hive?:\"HKCU\"|\"HKLM\", subkey?, query, limit?}\n"
    "- processes {query?, port?, sort?:\"ram\"|\"cpu\"|\"pid\"}\n"
    "- services {query?, state?:\"Running\"|\"Stopped\", limit?}\n"
    "- scheduled_tasks {query?, limit?}\n"
    "- startup_audit {}\n"
    "- win_events {log?:\"Application\"|\"System\", level?:\"error\"|\"warning\", hours?, limit?}\n"
    "- winget_check {limit?}\n"
    "- installed_apps {query?, limit?}\n"
    "- gpu_sensors {}\n"
    "- power_status {}\n"
    "- audio_list {}\n"
    "- usb_devices {filterClass?}\n"
    "- net_diag {host?, port?, includePorts?}\n"
    "- windows_list {query?}\n"
    "- ui_tree {title?, maxItems?, interactiveOnly?}\n"
    "- screen_ocr {language?}\n"
    "- screen_capture {} (returns local OCR text + errorLines + saved JPEG filename; only when user enabled screenshots)\n"
    "- clipboard_read {query?, limit?}\n"
    "- env_vars {query?, includePath?}\n"
    "- git_read {path?, subcommand:\"status\"|\"log\"|\"diff\"|\"branch\"|\"show\"|\"rev-parse\"|\"remote\", limit?}\n"
    "- github_read {repo?, endpoint?:\"summary\"|\"tree\"|\"file\"|\"commits\"|\"issues\", path?, ref?}\n"
    "- web_read {url, maxChars?}\n"
    "- sqlite_read {path, table?, sql?, limit?}\n"
    "- adb_read {subaction?:\"devices\"|\"info\"|\"logcat\", filter?, serial?}\n"
    "- memory_read {query?}\n"
    "- connectors_read {}\n"
    "- agy_state {}\n"
    "Path shorthands: AppData, AppData/Local, AppData/Roaming, AppData/LocalLow, Desktop, Downloads, Documents, Videos, Temp, Home, ProjectAGY, or any absolute path (C:\\..., D:\\...).\n"
)


def redact_text(value: Any, limit: int = MAX_TEXT_BYTES) -> str:
    """Surgically redact secrets while preserving paths, UUIDs, SHAs, and code."""
    text = str(value if value is not None else "")
    if not text:
        return ""
    text = _PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    text = _PARTIAL_PRIVKEY_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    text = _KNOWN_TOKEN_RE.sub("[REDACTED_TOKEN]", text)
    text = _BASIC_AUTH_URL_RE.sub(r"\1[REDACTED]@", text)
    text = _KV_SECRET_RE.sub(r"\1[REDACTED]", text)
    if limit and len(text) > limit:
        return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"
    return text


def _redact_obj(obj: Any, *, str_limit: int = 800, _depth: int = 0) -> Any:
    """Recursively apply surgical secret redaction to arbitrary tool result structures."""
    if _depth > 8:
        return obj
    if isinstance(obj, str):
        return redact_text(obj, limit=str_limit)
    if isinstance(obj, list):
        return [_redact_obj(x, str_limit=str_limit, _depth=_depth + 1) for x in obj]
    if isinstance(obj, dict):
        return {k: _redact_obj(v, str_limit=str_limit, _depth=_depth + 1) for k, v in obj.items()}
    return obj


def _get_long_win_path(p: str) -> str:
    if os.name != "nt":
        return p
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32")
        k32.GetLongPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        k32.GetLongPathNameW.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(max(32768, len(p) + 256))
        n = k32.GetLongPathNameW(p, buf, len(buf))
        if n and n < len(buf):
            return buf.value
    except Exception:
        pass
    return p


def _is_blocked_sensitive_path(raw_path: str, resolved: Optional[Path] = None, *, block_browser_db: bool = False) -> tuple[bool, str]:
    raw_s = str(raw_path or "").strip()
    if os.name == "nt":
        # Reject NTFS Alternate Data Streams (':' after drive prefix)
        body = raw_s[2:] if re.match(r"^[A-Za-z]:", raw_s) else raw_s
        if ":" in body:
            return True, "Blocked NTFS alternate data stream path"
        tail = raw_s.replace("/", "\\").rstrip("\\").rsplit("\\", 1)[-1]
        if tail and (tail.endswith(".") or tail.endswith(" ")):
            return True, "Blocked trailing dot/space filename trick"
    target = resolved or resolve_path(raw_s)
    try:
        canon_str = str(target.resolve())
    except OSError:
        canon_str = str(target)
    canon_str = _get_long_win_path(canon_str)
    canon = Path(canon_str)
    name_l = canon.name.strip().rstrip(". ").lower()
    raw_name_l = target.name.strip().rstrip(". ").lower()
    for nm in (name_l, raw_name_l):
        if nm in _BLOCKED_SENSITIVE_FILES:
            return True, "Blocked sensitive config/secret file (use agy_state or connectors_read for masked summaries)"
        if block_browser_db and nm in _BROWSER_SQLITE_BLOCKED:
            return True, "Blocked sensitive browser database"
        suf = Path(nm).suffix.lower()
        if suf in _BLOCKED_SENSITIVE_EXTS:
            return True, "Blocked sensitive key/certificate file"
    return False, ""


def resolve_path(raw_path: str) -> Path:
    """Resolve user-friendly shorthands or any absolute/expanded path on disk."""
    p_str = str(raw_path or "").strip()
    if not p_str:
        return Path.home()
    # Never rewrite absolute POSIX/UNC paths starting with '/' or '\\' as shorthands.
    if not p_str.startswith(("/", "\\")):
        low = p_str.lower().replace("\\", "/").strip("/")
        home = Path.home()
        shorthands = {
            "home": home,
            "appdata": home / "AppData",
            "appdata/local": home / "AppData" / "Local",
            "appdata/roaming": home / "AppData" / "Roaming",
            "appdata/locallow": home / "AppData" / "LocalLow",
            "desktop": home / "Desktop",
            "downloads": home / "Downloads",
            "documents": home / "Documents",
            "pictures": home / "Pictures",
            "music": home / "Music",
            "videos": home / "Videos",
            "temp": Path(os.environ.get("TEMP") or (home / "AppData" / "Local" / "Temp")),
            "projectagy": PROJECT_ROOT,
            "project-agy": PROJECT_ROOT,
            "project_agy": PROJECT_ROOT,
        }
        if low in shorthands:
            return shorthands[low]
        for prefix, base in shorthands.items():
            if low.startswith(prefix + "/"):
                rel = p_str.replace("\\", "/").strip("/")[len(prefix) + 1 :]
                return base / rel
    return Path(os.path.expandvars(p_str)).expanduser()


def _mb(n: int) -> float:
    return round(n / (1024 * 1024), 2)


def _decode_bytes(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _parse_reg_path(raw: str) -> tuple[Any, str, str] | None:
    if winreg is None:
        return None
    cleaned = str(raw or "").strip().strip("\\")
    if not cleaned:
        return None
    hive_name, _, subkey = cleaned.partition("\\")
    factory = _REG_HIVES.get(hive_name.upper())
    if factory is None:
        return None
    return factory(), hive_name.upper(), subkey.strip("\\")


class _HTMLTextExtractor(HTMLParser):
    _SKIP_TAGS = ("script", "style", "noscript", "svg", "head", "template")

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self.parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP_TAGS:
            self._skip += 1
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip == 0 and data:
            txt = data.strip()
            if not txt:
                return
            if self.parts and self.parts[-1] != "\n" and txt[0] not in ",.;:!?)%]":
                self.parts.append(" ")
            self.parts.append(txt)

    def get_text(self) -> str:
        raw = html.unescape("".join(self.parts))
        lines = [" ".join(ln.split()) for ln in raw.splitlines()]
        return "\n".join(ln for ln in lines if ln)


def _resolve_public_ips(url: str, *, dns_timeout_s: float = 4.0) -> tuple[bool, str, List[str]]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, "Only public http/https URLs are allowed", []
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "ip6-localhost") or host.endswith(".local"):
        return False, "Localhost/private URLs blocked for web_read", []
    # Check literal IPs synchronously (no thread needed).
    try:
        lit = ipaddress.ip_address(host.strip("[]"))
        mapped = getattr(lit, "ipv4_mapped", None)
        if mapped is not None:
            lit = mapped
        if not lit.is_global:
            return False, f"Blocked non-public address ({lit})", []
        return True, "", [str(lit)]
    except ValueError:
        pass
    box: Dict[str, Any] = {}

    def _lookup() -> None:
        try:
            box["infos"] = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except OSError as exc:
            box["err"] = exc

    t = threading.Thread(target=_lookup, daemon=True, name="scout-dns")
    t.start()
    t.join(timeout=dns_timeout_s)
    if t.is_alive():
        return False, f"DNS lookup timed out ({host})", []
    if "err" in box:
        return False, f"DNS lookup failed: {box['err']}", []
    ips: List[str] = []
    for info in box.get("infos") or []:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        mapped = getattr(ip, "ipv4_mapped", None)
        if mapped is not None:
            ip = mapped
        # Block loopback, RFC1918, link-local, CGNAT/Tailscale (100.64.0.0/10), reserved, multicast.
        if not ip.is_global:
            return False, f"Blocked non-public address ({ip_str})", []
        if ip_str not in ips:
            ips.append(ip_str)
    if not ips:
        return False, "DNS returned no usable public address", []
    return True, "", ips


def _is_public_url(url: str) -> tuple[bool, str]:
    ok, why, _ips = _resolve_public_ips(url)
    return ok, why


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: Optional[int] = None, timeout: float = 12.0, **kwargs: Any) -> None:
        self._pinned_ips: List[str] = kwargs.pop("pinned_ips", [])
        super().__init__(host, port=port, timeout=timeout, **kwargs)

    def connect(self) -> None:
        if not self._pinned_ips:
            ok, why, ips = _resolve_public_ips(f"http://{self.host}:{self.port or 80}/")
            if not ok:
                raise urllib.error.URLError(why)
            self._pinned_ips = ips
        last_err: Optional[OSError] = None
        for ip_addr in self._pinned_ips:
            try:
                self.sock = socket.create_connection((ip_addr, self.port), self.timeout, self.source_address)
                return
            except OSError as exc:
                last_err = exc
        raise last_err or OSError("Failed to connect to pinned public IP")


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: Optional[int] = None, timeout: float = 12.0, context: Optional[ssl.SSLContext] = None, **kwargs: Any) -> None:
        self._pinned_ips: List[str] = kwargs.pop("pinned_ips", [])
        super().__init__(host, port=port, timeout=timeout, context=context, **kwargs)

    def connect(self) -> None:
        if not self._pinned_ips:
            ok, why, ips = _resolve_public_ips(f"https://{self.host}:{self.port or 443}/")
            if not ok:
                raise urllib.error.URLError(why)
            self._pinned_ips = ips
        last_err: Optional[OSError] = None
        raw_sock: Optional[socket.socket] = None
        for ip_addr in self._pinned_ips:
            try:
                raw_sock = socket.create_connection((ip_addr, self.port), self.timeout, self.source_address)
                break
            except OSError as exc:
                last_err = exc
        if raw_sock is None:
            raise last_err or OSError("Failed to connect to pinned public IP")
        try:
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=self.host)
        except Exception:
            raw_sock.close()
            raise


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> Any:
        ok, why, ips = _resolve_public_ips(req.full_url)
        if not ok:
            raise urllib.error.URLError(why)
        return self.do_open(lambda host, **kw: _PinnedHTTPConnection(host, pinned_ips=ips, **kw), req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, context: Optional[ssl.SSLContext] = None) -> None:
        super().__init__(context=context)

    def https_open(self, req: urllib.request.Request) -> Any:
        ok, why, ips = _resolve_public_ips(req.full_url)
        if not ok:
            raise urllib.error.URLError(why)
        return self.do_open(
            lambda host, **kw: _PinnedHTTPSConnection(host, pinned_ips=ips, **kw),
            req,
            context=self._context,
        )


class _SafePublicRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, max_hops: int = 5) -> None:
        super().__init__()
        self._hops = 0
        self._max_hops = max_hops

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > self._max_hops:
            raise urllib.error.URLError("Too many redirects")
        ok, why = _is_public_url(newurl)
        if not ok:
            raise urllib.error.URLError(f"Blocked redirect: {why}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_public_url(req: urllib.request.Request, *, timeout: float = 12.0, max_hops: int = 5) -> Any:
    """Open an HTTP(S) request pinned to validated public IPs across all redirect hops."""
    opener = urllib.request.build_opener(
        _PinnedHTTPHandler(),
        _PinnedHTTPSHandler(context=get_ssl_context()),
        _SafePublicRedirect(max_hops=max_hops),
    )
    return opener.open(req, timeout=timeout)


def _fs_drives() -> Dict[str, Any]:
    drives: List[Dict[str, Any]] = []
    if psutil is not None:
        seen: set[str] = set()
        for part in psutil.disk_partitions(all=False):
            mp = part.mountpoint
            if mp in seen or "cdrom" in part.opts.lower():
                continue
            seen.add(mp)
            try:
                du = psutil.disk_usage(mp)
                drives.append({
                    "drive": mp,
                    "fstype": part.fstype,
                    "freeGb": round(du.free / (1024 ** 3), 2),
                    "totalGb": round(du.total / (1024 ** 3), 2),
                    "usedPercent": round(float(du.percent), 1),
                })
            except OSError:
                continue
    else:
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{letter}:\\")
            if root.exists():
                try:
                    du = shutil.disk_usage(root)
                    drives.append({
                        "drive": str(root),
                        "freeGb": round(du.free / (1024 ** 3), 2),
                        "totalGb": round(du.total / (1024 ** 3), 2),
                        "usedPercent": round((du.used / du.total) * 100, 1) if du.total else 0.0,
                    })
                except OSError:
                    continue
    return {"ok": True, "drives": drives}


def _fs_list(req: Dict[str, Any]) -> Dict[str, Any]:
    target = resolve_path(str(req.get("path") or ""))
    if not target.exists():
        return {"ok": False, "path": str(target), "error": "Path does not exist"}
    if not target.is_dir():
        st = target.stat()
        return {"ok": True, "path": str(target), "isFile": True, "sizeBytes": st.st_size, "sizeMb": _mb(st.st_size)}
    sort_by = str(req.get("sort") or "name").lower()
    lim = max(1, min(120, int(req.get("limit") or 60)))
    entries: List[Dict[str, Any]] = []
    try:
        with os.scandir(target) as it:
            for e in it:
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                    st = e.stat(follow_symlinks=False)
                    entries.append({
                        "name": e.name,
                        "type": "dir" if is_dir else "file",
                        "sizeBytes": 0 if is_dir else st.st_size,
                        "sizeMb": 0.0 if is_dir else _mb(st.st_size),
                        "mtime": int(st.st_mtime),
                    })
                except OSError:
                    continue
    except OSError as exc:
        return {"ok": False, "path": str(target), "error": type(exc).__name__}
    if sort_by == "size":
        entries.sort(key=lambda x: (x["type"] == "dir", -x["sizeBytes"], x["name"].lower()))
    elif sort_by == "mtime":
        entries.sort(key=lambda x: -x["mtime"])
    else:
        entries.sort(key=lambda x: (x["type"] != "dir", x["name"].lower()))
    return {"ok": True, "path": str(target), "totalEntries": len(entries), "entries": entries[:lim]}


def _fs_stat(req: Dict[str, Any]) -> Dict[str, Any]:
    raw_p = str(req.get("path") or "")
    target = resolve_path(raw_p)
    if not target.exists():
        return {"ok": False, "path": str(target), "error": "Not found"}
    if target.is_file():
        st = target.stat()
        mime, _ = mimetypes.guess_type(target.name)
        return {
            "ok": True,
            "path": str(target),
            "type": "file",
            "sizeBytes": st.st_size,
            "sizeMb": _mb(st.st_size),
            "mtime": int(st.st_mtime),
            "mime": mime or "application/octet-stream",
        }
    max_files = max(1000, min(25000, int(req.get("maxFiles") or 8000)))
    return scanners.inspect_directory_breakdown(
        str(target),
        max_subfolders=15,
        max_files_per_child=max_files,
        budget_seconds=10.0,
    )


def _fs_search(req: Dict[str, Any]) -> Dict[str, Any]:
    root = resolve_path(str(req.get("path") or ""))
    if not root.exists() or not root.is_dir():
        return {"ok": False, "path": str(root), "error": "Directory not found"}
    pat = str(req.get("pattern") or "").strip().lower()
    pat_re = re.compile(re.escape(pat).replace(r"\*", ".*").replace(r"\?", ".") + r"\Z", re.I) if pat else None
    min_mb = float(req.get("minSizeMb") or 0.0)
    max_age_days = float(req.get("maxAgeDays") or 0.0)
    lim = max(1, min(80, int(req.get("limit") or 30)))
    deadline = time.monotonic() + 8.0
    now = time.time()
    hits: List[Dict[str, Any]] = []
    scanned = 0
    truncated = False
    stack: List[tuple[Path, int]] = [(root, 0)]
    while stack:
        if time.monotonic() > deadline or len(hits) >= lim or scanned >= 25000:
            truncated = True
            break
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    scanned += 1
                    if time.monotonic() > deadline or scanned >= 25000:
                        truncated = True
                        break
                    try:
                        if scanners.is_reparse_or_symlink(e):
                            continue
                        name_l = e.name.lower()
                        is_dir = e.is_dir(follow_symlinks=False)
                        if is_dir and depth < 6:
                            stack.append((Path(e.path), depth + 1))
                        if pat_re is not None and pat not in name_l and not pat_re.match(name_l):
                            continue
                        st = e.stat(follow_symlinks=False)
                        if min_mb > 0 and (is_dir or st.st_size < min_mb * 1024 * 1024):
                            continue
                        age_days = (now - st.st_mtime) / 86400.0
                        if max_age_days > 0 and age_days > max_age_days:
                            continue
                        hits.append({
                            "path": e.path,
                            "type": "dir" if is_dir else "file",
                            "sizeMb": 0.0 if is_dir else _mb(st.st_size),
                            "ageDays": round(max(0.0, age_days), 1),
                        })
                        if len(hits) >= lim:
                            truncated = True
                            break
                    except OSError:
                        continue
        except OSError:
            continue
    return {"ok": True, "root": str(root), "count": len(hits), "scanned": scanned, "truncated": truncated, "hits": hits}


def _fs_read(req: Dict[str, Any]) -> Dict[str, Any]:
    raw_p = str(req.get("path") or "")
    target = resolve_path(raw_p)
    if not target.exists() or not target.is_file():
        return {"ok": False, "path": str(target), "error": "File not found"}
    blocked, why = _is_blocked_sensitive_path(raw_p, target)
    if blocked:
        return {"ok": False, "path": str(target), "error": why}
    st = target.stat()
    max_chars = max(200, min(MAX_TEXT_BYTES, int(req.get("maxChars") or 10_000)))
    try:
        with open(target, "rb") as fh:
            probe = fh.read(min(st.st_size, 4096))
    except OSError as exc:
        return {"ok": False, "path": str(target), "error": type(exc).__name__}
    is_binary = b"\x00" in probe
    mime, _ = mimetypes.guess_type(target.name)
    if is_binary:
        try:
            with open(target, "rb") as fh:
                head = fh.read(min(st.st_size, 512_000))
        except OSError as exc:
            return {"ok": False, "path": str(target), "error": type(exc).__name__}
        sha = hashlib.sha256(head).hexdigest()
        return {
            "ok": True,
            "path": str(target),
            "binary": True,
            "sizeBytes": st.st_size,
            "mime": mime or "application/octet-stream",
            "headSha256": sha[:32],
            "note": "Binary file — returned metadata & hash instead of raw bytes.",
        }
    start = max(1, int(req.get("startLine") or 1))
    req_end = int(req.get("endLine")) if req.get("endLine") else (start + 199)
    req_end = max(start, min(start + 1000, req_end))
    # Read sequentially so files >512 KB work for arbitrary startLine/endLine; keep small context for redaction.
    ctx_pad = 12
    ctx_start = max(1, start - ctx_pad)
    ctx_end = req_end + ctx_pad
    buf_lines: List[tuple[int, str]] = []
    total_lines = 0
    enc = "utf-16" if probe.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    if enc == "utf-8-sig":
        try:
            probe.decode("utf-8-sig")
        except UnicodeDecodeError:
            enc = "cp1251"
    partial_read = False
    try:
        with open(target, "r", encoding=enc, errors="replace") as fh:
            for idx, ln in enumerate(fh, 1):
                total_lines = idx
                if ctx_start <= idx <= ctx_end:
                    buf_lines.append((idx, ln.rstrip("\r\n")))
                if idx > ctx_end and idx >= 200_000:
                    partial_read = True
                    break
    except OSError as exc:
        return {"ok": False, "path": str(target), "error": type(exc).__name__}
    if not buf_lines or start > total_lines:
        sliced = ""
        end = start
    else:
        combined = "\n".join(text for _, text in buf_lines)
        redacted_lines = redact_text(combined, limit=0).splitlines()
        rel_start = start - buf_lines[0][0]
        rel_end = min(len(redacted_lines), req_end - buf_lines[0][0] + 1)
        end = min(total_lines, req_end)
        sliced = "\n".join(
            f"{buf_lines[0][0] + i}: {redacted_lines[i]}"
            for i in range(max(0, rel_start), max(0, rel_end))
        )
    return {
        "ok": True,
        "path": str(target),
        "binary": False,
        "sizeBytes": st.st_size,
        "totalLines": total_lines,
        "startLine": start,
        "endLine": end,
        "partialRead": partial_read,
        "content": sliced[:max_chars] + (f"\n... [truncated {len(sliced) - max_chars} chars]" if len(sliced) > max_chars else ""),
    }


def _reg_read(req: Dict[str, Any]) -> Dict[str, Any]:
    parsed = _parse_reg_path(str(req.get("path") or ""))
    if parsed is None:
        return {"ok": False, "error": "Invalid Registry path (use HKCU\\..., HKLM\\..., HKCR\\..., HKU\\..., HKCC\\...)"}
    hive, hive_name, subkey = parsed
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as k:
            subkeys: List[str] = []
            i = 0
            while i < 100:
                try:
                    subkeys.append(winreg.EnumKey(k, i))
                    i += 1
                except OSError:
                    break
            values: List[Dict[str, Any]] = []
            j = 0
            while j < 80:
                try:
                    vname, vdata, vtype = winreg.EnumValue(k, j)
                    j += 1
                    if _SENSITIVE_KEY_NAME_RE.search(vname or ""):
                        shown: Any = "[REDACTED]"
                    elif isinstance(vdata, bytes):
                        shown = f"<bytes:{len(vdata)}>"
                    else:
                        shown = redact_text(vdata, limit=240)
                    values.append({"name": vname or "(Default)", "type": int(vtype), "value": shown})
                except OSError:
                    break
            return {
                "ok": True,
                "path": f"{hive_name}\\{subkey}" if subkey else hive_name,
                "subkeys": subkeys,
                "values": values,
            }
    except OSError as exc:
        return {"ok": False, "path": f"{hive_name}\\{subkey}", "error": type(exc).__name__}


def _reg_search(req: Dict[str, Any]) -> Dict[str, Any]:
    if winreg is None:
        return {"ok": False, "error": "Registry unavailable on this OS"}
    hive_name = str(req.get("hive") or "HKCU").upper()
    factory = _REG_HIVES.get(hive_name)
    if factory is None:
        return {"ok": False, "error": "hive must be HKCU/HKLM/HKCR/HKU/HKCC"}
    subkey = str(req.get("subkey") or "Software").strip("\\")
    query = str(req.get("query") or "").strip().lower()
    if not query:
        return {"ok": False, "error": "query is required"}
    lim = max(1, min(40, int(req.get("limit") or 20)))
    deadline = time.monotonic() + 5.0
    hits: List[Dict[str, str]] = []
    stack: List[tuple[str, int]] = [(subkey, 0)]
    visited = 0
    truncated = False
    while stack and len(hits) < lim and visited < 3000 and time.monotonic() < deadline:
        cur, depth = stack.pop()
        visited += 1
        try:
            with winreg.OpenKey(factory(), cur, 0, winreg.KEY_READ) as k:
                leaf = cur.rsplit("\\", 1)[-1]
                if cur.lower() != subkey.lower() and query in leaf.lower():
                    hits.append({"kind": "key", "path": f"{hive_name}\\{cur}"})
                if len(hits) >= lim:
                    truncated = True
                    break
                vi = 0
                while vi < 60 and len(hits) < lim:
                    try:
                        vn, _, _ = winreg.EnumValue(k, vi)
                        vi += 1
                        if query in (vn or "").lower():
                            masked_name = "[REDACTED]" if _SENSITIVE_KEY_NAME_RE.search(vn or "") else vn
                            hits.append({"kind": "value", "path": f"{hive_name}\\{cur}", "name": masked_name})
                    except OSError:
                        break
                if depth < 4:
                    ki = 0
                    while ki < 120:
                        try:
                            child = winreg.EnumKey(k, ki)
                            ki += 1
                            stack.append((f"{cur}\\{child}" if cur else child, depth + 1))
                        except OSError:
                            break
                    if ki >= 120:
                        truncated = True
        except OSError:
            continue
    if stack or visited >= 3000 or time.monotonic() >= deadline:
        truncated = True
    return {"ok": True, "visited": visited, "count": len(hits), "truncated": truncated, "hits": hits}


def _installed_apps(req: Dict[str, Any]) -> Dict[str, Any]:
    if winreg is None:
        return {"ok": False, "error": "Registry unavailable"}
    q = str(req.get("query") or "").strip().lower()
    lim = max(1, min(150, int(req.get("limit") or 60)))
    include_system = bool(req.get("includeSystem", False))
    rows: List[Dict[str, str]] = []
    seen: set[str] = set()
    for app in scanners.iter_uninstall_apps(include_system=include_system):
        name = app["name"]
        publisher = app["publisher"]
        if q and q not in name.lower() and q not in publisher.lower():
            continue
        sig = f"{app['scope']}:{name.lower()}"
        if sig in seen:
            continue
        seen.add(sig)
        rows.append({
            "scope": app["scope"],
            "name": name[:80],
            "version": app["version"][:28],
            "publisher": publisher[:48],
            "installLocation": app["installLocation"][:120],
        })
    rows.sort(key=lambda r: r["name"].lower())
    return {"ok": True, "count": len(rows), "apps": rows[:lim]}


def _services(req: Dict[str, Any]) -> Dict[str, Any]:
    from core.power_tools import _ps_lit, _run_ps_json
    q = _ps_lit(str(req.get("query") or "").strip().lower())
    st = _ps_lit(str(req.get("state") or "").strip().lower())
    lim = max(1, min(120, int(req.get("limit") or 50)))
    ps = rf"""
$q = {q}; $st = {st}
$rows = @(Get-Service | Where-Object {{
  ($q -eq '' -or $_.Name.ToLower().Contains($q) -or $_.DisplayName.ToLower().Contains($q)) -and
  ($st -eq '' -or ([string]$_.Status).ToLower() -eq $st)
}} | Select-Object -First {lim} | ForEach-Object {{
  [pscustomobject]@{{ name = [string]$_.Name; display = ([string]$_.DisplayName -replace '[\x00-\x1f\x7f]+',' '); status = [string]$_.Status; startType = [string]$_.StartType }}
}})
@{{ ok = $true; count = $rows.Count; services = $rows }} | ConvertTo-Json -Compress -Depth 4
"""
    raw = _run_ps_json(ps, timeout=10.0)
    if isinstance(raw, dict) and isinstance(raw.get("services"), dict):
        raw["services"] = [raw["services"]]
    return raw if isinstance(raw, dict) else {"ok": False, "error": "Failed to query services"}


def _scheduled_tasks(req: Dict[str, Any]) -> Dict[str, Any]:
    from core.power_tools import _ps_lit, _run_ps_json
    q = _ps_lit(str(req.get("query") or "").strip().lower())
    lim = max(1, min(100, int(req.get("limit") or 40)))
    ps = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$q = {q}
$rows = @(Get-ScheduledTask | Where-Object {{
  $_.TaskPath -notlike '\Microsoft\*' -and ($q -eq '' -or $_.TaskName.ToLower().Contains($q) -or $_.TaskPath.ToLower().Contains($q))
}} | Select-Object -First {lim} | ForEach-Object {{
  [pscustomobject]@{{ name = [string]$_.TaskName; path = [string]$_.TaskPath; state = [string]$_.State }}
}})
@{{ ok = $true; count = $rows.Count; tasks = $rows }} | ConvertTo-Json -Compress -Depth 4
"""
    raw = _run_ps_json(ps, timeout=10.0)
    if isinstance(raw, dict) and isinstance(raw.get("tasks"), dict):
        raw["tasks"] = [raw["tasks"]]
    return raw if isinstance(raw, dict) else {"ok": False, "error": "Failed to query scheduled tasks"}


def _windows_list(req: Dict[str, Any]) -> Dict[str, Any]:
    if os.name != "nt":
        return {"ok": False, "error": "Windows only"}
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    WNDENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.EnumWindows.argtypes = [WNDENUM, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    fg = int(user32.GetForegroundWindow() or 0)
    q = str(req.get("query") or "").strip().lower()
    rows: List[Dict[str, Any]] = []

    def _cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.strip()
        if not title or (q and q not in title.lower()):
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rc = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rc))
        rows.append({
            "hwnd": int(hwnd),
            "pid": int(pid.value),
            "title": title[:120],
            "active": int(hwnd) == fg,
            "rect": [int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)],
        })
        return True

    user32.EnumWindows(WNDENUM(_cb), 0)
    return {"ok": True, "count": len(rows), "windows": rows[:60]}


def _env_vars(req: Dict[str, Any]) -> Dict[str, Any]:
    q = str(req.get("query") or "").strip().lower()
    out: Dict[str, str] = {}
    for k, v in sorted(os.environ.items()):
        if q and q not in k.lower():
            continue
        if _SENSITIVE_KEY_NAME_RE.search(k):
            out[k] = "[REDACTED]"
        else:
            out[k] = redact_text(v, limit=240)
    res: Dict[str, Any] = {"ok": True, "count": len(out), "vars": out}
    if req.get("includePath"):
        res["pathEntries"] = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p][:50]
    return res


def _git_read(req: Dict[str, Any]) -> Dict[str, Any]:
    repo_dir = resolve_path(str(req.get("path") or str(PROJECT_ROOT)))
    if not repo_dir.exists() or not repo_dir.is_dir():
        return {"ok": False, "error": f"Directory not found: {repo_dir}"}
    sub = str(req.get("subcommand") or "status").strip().lower()
    if sub not in _GIT_ALLOWED_SUBCOMMANDS:
        return {"ok": False, "error": f"Read-only git_read allows only: {sorted(_GIT_ALLOWED_SUBCOMMANDS)}"}
    lim = max(1, min(50, int(req.get("limit") or 15)))
    safe_cfg = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "diff.external=", "-c", "core.pager=cat"]
    if sub == "status":
        args = ["git", *safe_cfg, "status", "-sb"]
    elif sub == "log":
        args = ["git", *safe_cfg, "log", f"-n{lim}", "--oneline", "--decorate"]
    elif sub == "diff":
        args = ["git", *safe_cfg, "diff", "--stat", "--no-ext-diff", "--no-textconv"]
    elif sub == "branch":
        args = ["git", *safe_cfg, "branch", "-vv"]
    elif sub == "show":
        ref = str(req.get("ref") or "HEAD").strip()
        if ref.startswith("-") or not re.match(r"^[A-Za-z0-9._/^~-]{1,64}$", ref):
            return {"ok": False, "error": "Invalid git ref"}
        args = ["git", *safe_cfg, "show", "--stat", "--no-ext-diff", "--no-textconv", "--end-of-options", ref]
    elif sub == "rev-parse":
        args = ["git", *safe_cfg, "rev-parse", "--short", "HEAD"]
    else:
        args = ["git", *safe_cfg, "remote", "-v"]
    try:
        git_env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
        p = subprocess.run(
            args, cwd=str(repo_dir), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=10, creationflags=_NO_WIN, env=git_env,
        )
    except Exception as exc:
        return {"ok": False, "error": f"git failed: {exc}"}
    return {
        "ok": p.returncode == 0,
        "repo": str(repo_dir),
        "subcommand": sub,
        "output": redact_text((p.stdout or p.stderr).strip(), limit=8000),
    }


def _github_read(req: Dict[str, Any], default_repo: str = "", default_token: str = "") -> Dict[str, Any]:
    import base64
    import json as _json

    slug = updater.validate_repo(str(req.get("repo") or default_repo or "").strip())
    endpoint = str(req.get("endpoint") or "summary").strip().lower()
    auth, _ = updater.resolve_github_token(default_token)
    headers = updater._github_headers(auth)
    ssl_ctx = get_ssl_context()

    def _get_json(api_path: str) -> Any:
        r = urllib.request.Request(f"https://api.github.com/repos/{slug}/{api_path}", headers=headers)
        with urllib.request.urlopen(r, timeout=12, context=ssl_ctx) as res:
            return _json.loads(res.read(2_000_000))

    try:
        if endpoint == "summary":
            info = _get_json("")
            return {
                "ok": True,
                "repo": slug,
                "private": bool(info.get("private")),
                "defaultBranch": info.get("default_branch"),
                "stars": info.get("stargazers_count"),
                "openIssues": info.get("open_issues_count"),
                "pushedAt": info.get("pushed_at"),
                "description": redact_text(info.get("description") or "", 300),
            }
        if endpoint == "commits":
            rows = _get_json("commits?per_page=10")
            return {
                "ok": True,
                "repo": slug,
                "commits": [
                    {"sha": r["sha"][:10], "date": r["commit"]["author"]["date"], "message": redact_text(r["commit"]["message"].splitlines()[0], 180)}
                    for r in rows
                ],
            }
        if endpoint == "issues":
            rows = _get_json("issues?state=all&sort=updated&per_page=12")
            return {
                "ok": True,
                "repo": slug,
                "items": [
                    {
                        "kind": "PR" if "pull_request" in r else "issue",
                        "number": r["number"],
                        "state": r["state"],
                        "title": redact_text(r["title"], 180),
                        "updatedAt": r["updated_at"],
                    }
                    for r in rows
                ],
            }
        def _safe_gh_path(raw_path: str) -> Optional[str]:
            p = str(raw_path or "").strip("/")
            if not p:
                return ""
            if "\\" in p or any(ord(ch) < 32 for ch in p):
                return None
            if any(seg in ("", ".", "..") for seg in p.split("/")):
                return None
            return p

        if endpoint == "tree":
            ref = str(req.get("ref") or "HEAD").strip()
            path = _safe_gh_path(str(req.get("path") or ""))
            if path is None:
                return {"ok": False, "error": "Invalid repository path"}
            api = f"contents/{urllib.parse.quote(path, safe='/')}" if path else "contents"
            if ref:
                api += f"?ref={urllib.parse.quote(ref, safe='')}"
            rows = _get_json(api)
            if isinstance(rows, dict):
                return {"ok": True, "repo": slug, "entry": {"name": rows.get("name"), "type": rows.get("type"), "size": rows.get("size")}}
            return {
                "ok": True,
                "repo": slug,
                "entries": [{"name": r.get("name"), "type": r.get("type"), "size": r.get("size")} for r in rows[:80]],
            }
        if endpoint == "file":
            path = _safe_gh_path(str(req.get("path") or ""))
            if path is None or not path:
                return {"ok": False, "error": "Valid path is required for endpoint='file'"}
            ref = str(req.get("ref") or "").strip()
            api = f"contents/{urllib.parse.quote(path, safe='/')}" + (f"?ref={urllib.parse.quote(ref, safe='')}" if ref else "")
            obj = _get_json(api)
            if obj.get("encoding") == "base64":
                raw = base64.b64decode(obj.get("content") or "")
                return {"ok": True, "repo": slug, "path": path, "size": obj.get("size"), "content": redact_text(_decode_bytes(raw), limit=10_000)}
            return {"ok": True, "repo": slug, "path": path, "size": obj.get("size"), "note": "Non-inline/large file"}
        return {"ok": False, "error": f"Unknown github_read endpoint: {endpoint}"}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "repo": slug, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "repo": slug, "error": type(exc).__name__}


def _web_read(req: Dict[str, Any]) -> Dict[str, Any]:
    url = str(req.get("url") or "").strip()
    ok, why = _is_public_url(url)
    if not ok:
        return {"ok": False, "url": url, "error": why}
    max_chars = max(200, min(MAX_TEXT_BYTES, int(req.get("maxChars") or 8000)))
    try:
        r = urllib.request.Request(url, headers={"User-Agent": "ProjectAGY-ScoutReader/2.4.5.2"})
        with open_public_url(r, timeout=12, max_hops=5) as res:
            final_url = str(res.geturl() or url)
            ctype = str(res.headers.get("Content-Type") or "").lower()
            raw = res.read(MAX_WEB_BYTES)
        text = _decode_bytes(raw)
        if "html" in ctype or text.lstrip().lower().startswith(("<!doctype html", "<html")):
            parser = _HTMLTextExtractor()
            parser.feed(text)
            text = parser.get_text()
        return {"ok": True, "url": final_url, "contentType": ctype[:80], "content": redact_text(text, limit=max_chars)}
    except Exception as exc:
        return {"ok": False, "url": url, "error": f"{type(exc).__name__}: {str(exc)[:140]}"}


def _strip_sql_literals(sql: str) -> str:
    return re.sub(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"", "''", sql)


def _sqlite_read(req: Dict[str, Any]) -> Dict[str, Any]:
    raw_p = str(req.get("path") or "")
    db_path = resolve_path(raw_p)
    if not db_path.exists() or not db_path.is_file():
        return {"ok": False, "path": str(db_path), "error": "SQLite file not found"}
    blocked, why = _is_blocked_sensitive_path(raw_p, db_path, block_browser_db=True)
    if blocked:
        return {"ok": False, "path": str(db_path), "error": why}
    lim = max(1, min(50, int(req.get("limit") or 20)))
    uri = f"file:{urllib.parse.quote(str(db_path.resolve()).replace(chr(92), '/'))}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=4.0)
        q_deadline = time.monotonic() + 4.0
        con.set_progress_handler(lambda: 1 if time.monotonic() > q_deadline else 0, 10_000)
        try:
            cur = con.cursor()
            sql = str(req.get("sql") or "").strip()
            table = str(req.get("table") or "").strip()
            if sql:
                stripped = _strip_sql_literals(sql.rstrip(";"))
                if ";" in stripped:
                    return {"ok": False, "error": "Multiple SQL statements blocked"}
                norm = sql.rstrip(";").strip()
                norm_stripped = stripped.strip()
                if not re.match(r"(?i)^(?:select|with|pragma\s+table_info)\b", norm_stripped) or _SQL_FORBIDDEN_RE.search(norm_stripped):
                    return {"ok": False, "error": "Only read-only SELECT/PRAGMA table_info allowed"}
                cur.execute(norm)
                cols = [d[0] for d in (cur.description or [])]
                rows = [
                    {cols[i]: ("[REDACTED]" if _SENSITIVE_KEY_NAME_RE.search(cols[i]) else redact_text(v, 200)) for i, v in enumerate(r)}
                    for r in cur.fetchmany(lim)
                ]
                return {"ok": True, "path": str(db_path), "columns": cols, "rows": rows}
            if table:
                if not re.match(r"^[A-Za-z0-9_]+$", table):
                    return {"ok": False, "error": "Invalid table name"}
                cur.execute(f"PRAGMA table_info([{table}])")
                schema = [{"name": r[1], "type": r[2]} for r in cur.fetchall()]
                cur.execute(f"SELECT * FROM [{table}] LIMIT ?", (lim,))
                cols = [d[0] for d in (cur.description or [])]
                rows = [
                    {cols[i]: ("[REDACTED]" if _SENSITIVE_KEY_NAME_RE.search(cols[i]) else redact_text(v, 200)) for i, v in enumerate(r)}
                    for r in cur.fetchall()
                ]
                return {"ok": True, "path": str(db_path), "table": table, "schema": schema, "rows": rows}
            cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name LIMIT 100")
            return {"ok": True, "path": str(db_path), "objects": [{"name": r[0], "type": r[1]} for r in cur.fetchall()]}
        finally:
            con.close()
    except Exception as exc:
        return {"ok": False, "path": str(db_path), "error": f"{type(exc).__name__}: {str(exc)[:140]}"}


def _foreground_window_title() -> str:
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        return str(buf.value or "").strip()
    except Exception:
        return ""


def _ocr_pil_image(img: Any, *, language: str = "auto") -> str:
    """Run Windows WinRT OCR directly on an already-captured PIL Image (avoids double screen grab)."""
    if os.name != "nt":
        return ""
    from core.power_tools import _ps_lit, _run_ps_json

    fd, tmp_raw = tempfile.mkstemp(prefix="agy_scout_ocr_", suffix=".png")
    os.close(fd)
    tmp_path = Path(tmp_raw)
    try:
        img.save(str(tmp_path), "PNG")
        p_lit = _ps_lit(str(tmp_path))
        lang_lit = _ps_lit((language or "auto").strip())
        script = f"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}})[0]
function Await($op, $type) {{
    $t = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait() | Out-Null
    return $t.Result
}}
$stream = $null
$decoder = $null
try {{
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync({p_lit})) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $langReq = {lang_lit}
    $engine = $null
    if ($langReq -and $langReq -ne 'auto') {{
        [void][Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($langReq))
    }}
    if (-not $engine) {{ $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }}
    if (-not $engine) {{
        $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
        if ($langs.Count -gt 0) {{ $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0]) }}
    }}
    if (-not $engine) {{ @{{ ok=$false; text='' }} | ConvertTo-Json -Compress; exit 0 }}
    $res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    @{{ ok=$true; text=[string]$res.Text }} | ConvertTo-Json -Compress
}} finally {{
    if ($stream) {{ $stream.Dispose() }}
}}
"""
        raw = _run_ps_json(script, timeout=15.0)
        return str(raw.get("text") or "") if isinstance(raw, dict) and raw.get("ok") else ""
    except Exception:
        return ""
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def capture_screen_observation(
    screens_dir: Path | None = None,
    *,
    prev_thumb: Any = None,
    force: bool = False,
    max_saved: int = 5,
    language: str = "auto",
) -> tuple[Dict[str, Any], Any]:
    """Opt-in read-only screen capture + change detection + local Windows WinRT OCR.

    Skips password managers, banking/crypto windows, and incognito/private tabs.
    """
    title = _foreground_window_title()
    safe_title = redact_text(title, limit=120)
    if title and _SENSITIVE_WINDOW_RE.search(title):
        return {
            "ok": True,
            "skipped": True,
            "reason": "sensitive_window",
            "window": "[redacted sensitive window]",
            "ts": int(time.time() * 1000),
        }, prev_thumb

    try:
        import numpy as np  # type: ignore
        from PIL import Image, ImageGrab  # type: ignore
    except Exception as exc:
        return {"ok": False, "error": f"PIL/numpy unavailable: {type(exc).__name__}"}, prev_thumb

    try:
        img = ImageGrab.grab()
    except Exception as exc:
        return {"ok": False, "error": f"Screen grab failed: {type(exc).__name__}"}, prev_thumb

    # Re-check active window right after capture to avoid TOCTOU switch onto password/private windows.
    after_title = _foreground_window_title()
    if after_title and _SENSITIVE_WINDOW_RE.search(after_title):
        return {
            "ok": True,
            "skipped": True,
            "reason": "sensitive_window",
            "window": "[redacted sensitive window]",
            "ts": int(time.time() * 1000),
        }, prev_thumb

    small = img.convert("L").resize((64, 36))
    thumb = np.asarray(small, dtype=np.float32)
    diff = 99.0
    if prev_thumb is not None and getattr(prev_thumb, "shape", None) == thumb.shape:
        diff = float(np.mean(np.abs(thumb - prev_thumb)))
        if not force and diff < 1.8:
            return {
                "ok": True,
                "skipped": True,
                "reason": "unchanged",
                "window": safe_title,
                "diff": round(diff, 2),
                "ts": int(time.time() * 1000),
            }, prev_thumb

    # Run free local Windows OCR directly on the captured frame (zero tokens, no second grab)
    ocr_text = _ocr_pil_image(img, language=language)

    # Final TOCTOU check before storing or returning any OCR/screenshot data
    final_title = _foreground_window_title()
    if final_title and _SENSITIVE_WINDOW_RE.search(final_title):
        return {
            "ok": True,
            "skipped": True,
            "reason": "sensitive_window",
            "window": "[redacted sensitive window]",
            "ts": int(time.time() * 1000),
        }, prev_thumb

    clean_ocr = redact_text(ocr_text, limit=1800)
    err_lines: List[str] = []
    for ln in clean_ocr.splitlines():
        s = " ".join(ln.split())
        if s and _SCREEN_ERROR_RE.search(s):
            err_lines.append(s[:160])
            if len(err_lines) >= 3:
                break

    image_file = ""
    if screens_dir is not None:
        try:
            screens_dir.mkdir(parents=True, exist_ok=True)
            ts_ms = int(time.time() * 1000)
            out_path = screens_dir / f"screen_{ts_ms}.jpg"
            w, h = img.size
            if w > 1280:
                nh = max(1, int(h * (1280.0 / w)))
                frame = img.convert("RGB").resize((1280, nh), Image.BILINEAR)
            else:
                frame = img.convert("RGB")
            frame.save(str(out_path), format="JPEG", quality=72)
            image_file = out_path.name
            dated: List[tuple[float, Path]] = []
            for p in screens_dir.glob("screen_*.jpg"):
                try:
                    dated.append((p.stat().st_mtime, p))
                except OSError:
                    continue
            dated.sort(key=lambda item: item[0])
            for _mt, old in dated[:-max(1, max_saved)]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except Exception:
            image_file = ""

    return {
        "ok": True,
        "skipped": False,
        "ts": int(time.time() * 1000),
        "window": safe_title,
        "diff": round(diff, 2),
        "hasError": bool(err_lines),
        "errorLines": err_lines,
        "ocr": clean_ocr,
        "imageFile": image_file,
    }, thumb


def execute_read_request(
    req: Dict[str, Any],
    *,
    default_repo: str = "",
    default_token: str = "",
    memory_store: Any = None,
    connector_store: Any = None,
    clipboard_history_store: Any = None,
    clipboard_get_fn: Optional[Callable[[], str]] = None,
    agy_state_fn: Optional[Callable[[], Dict[str, Any]]] = None,
    screenshots_enabled: bool = False,
    screens_dir: Path | None = None,
) -> Dict[str, Any]:
    """Execute one strictly read-only inspection request for AgyScout."""
    if not isinstance(req, dict):
        return {"ok": False, "error": "Invalid request object"}
    act = str(req.get("action") or "").strip().lower()
    if act not in READ_ONLY_ACTIONS:
        return {"ok": False, "action": act, "error": f"Read-only violation: action '{act}' is not allowed"}

    try:
        if act == "fs_drives":
            res = _fs_drives()
        elif act == "fs_list":
            res = _fs_list(req)
        elif act == "fs_stat":
            res = _fs_stat(req)
        elif act == "fs_search":
            res = _fs_search(req)
        elif act == "fs_read":
            res = _fs_read(req)
        elif act == "archive_list":
            raw_p = str(req.get("path") or "")
            target = resolve_path(raw_p)
            blocked, why = _is_blocked_sensitive_path(raw_p, target)
            if blocked:
                res = {"ok": False, "path": str(target), "error": why}
            else:
                from core.extra_tools import archive_helper
                res = _redact_obj(archive_helper("list", archive_path=str(target)))
        elif act == "diff_preview":
            raw_a = str(req.get("pathA") or req.get("path_a") or "")
            raw_b = str(req.get("pathB") or req.get("path_b") or "")
            target_a, target_b = resolve_path(raw_a), resolve_path(raw_b)
            ba, wa = _is_blocked_sensitive_path(raw_a, target_a)
            bb, wb = _is_blocked_sensitive_path(raw_b, target_b)
            if ba or bb:
                res = {"ok": False, "error": wa if ba else wb}
            else:
                from core.extra_tools import diff_preview
                res = _redact_obj(
                    diff_preview(
                        str(target_a),
                        str(target_b),
                        max_lines=max(10, min(300, int(req.get("maxLines") or 120))),
                    ),
                    str_limit=MAX_TEXT_BYTES,
                )
        elif act == "log_tail":
            raw_p = str(req.get("path") or "")
            target = resolve_path(raw_p)
            blocked, why = _is_blocked_sensitive_path(raw_p, target)
            if blocked:
                res = {"ok": False, "path": str(target), "error": why}
            else:
                from core.power_tools import log_watch
                res = _redact_obj(
                    log_watch(
                        str(target),
                        pattern=str(req.get("filter") or req.get("pattern") or ""),
                        tail_lines=max(5, min(200, int(req.get("lines") or req.get("tailLines") or 60))),
                    ),
                    str_limit=400,
                )
        elif act == "reg_read":
            res = _reg_read(req)
        elif act == "reg_search":
            res = _reg_search(req)
        elif act == "processes":
            from core.power_tools import check_processes
            s_by = str(req.get("sort") or "ram").lower()
            if s_by == "mem":
                s_by = "ram"
            res = check_processes(
                query=str(req.get("query") or ""),
                port=int(req.get("port") or 0),
                sort_by=s_by,
                limit=max(5, min(60, int(req.get("limit") or 25))),
            )
        elif act == "services":
            res = _services(req)
        elif act == "scheduled_tasks":
            res = _scheduled_tasks(req)
        elif act == "startup_audit":
            from core.extra_tools import startup_audit
            res = startup_audit("list")
        elif act == "win_events":
            from core.power_tools import win_events
            mins = int(req.get("minutes") or (int(req.get("hours") or 24) * 60))
            res = win_events(
                log_name=str(req.get("log") or "Application"),
                minutes=max(5, min(10080, mins)),
                level=str(req.get("level") or "error"),
                source=str(req.get("source") or ""),
                limit=max(1, min(40, int(req.get("limit") or 15))),
            )
        elif act == "winget_check":
            from core.extra_tools import winget_check
            res = winget_check(limit=max(1, min(60, int(req.get("limit") or 25))))
        elif act == "installed_apps":
            res = _installed_apps(req)
        elif act == "gpu_sensors":
            from core.extra_tools import gpu_sensors
            res = gpu_sensors()
        elif act == "power_status":
            from core.power_tools import power_ctl
            res = power_ctl("status")
        elif act == "audio_list":
            from core.extra_tools import audio_device_ctl
            res = audio_device_ctl("list")
        elif act == "usb_devices":
            from core.extra_tools import usb_devices
            res = usb_devices(filter_class=str(req.get("filterClass") or ""))
        elif act == "net_diag":
            from core.power_tools import net_diag
            res = net_diag(
                host=str(req.get("host") or ""),
                port=int(req.get("port") or 0),
                include_ports=bool(req.get("includePorts", True)),
            )
        elif act == "windows_list":
            res = _windows_list(req)
        elif act == "ui_tree":
            title = _foreground_window_title()
            req_title = str(req.get("title") or "")
            if (title and _SENSITIVE_WINDOW_RE.search(title)) or (req_title and _SENSITIVE_WINDOW_RE.search(req_title)):
                res = {"ok": True, "skipped": True, "reason": "sensitive_window", "items": []}
            else:
                from core.power_tools import ui_tree
                res = ui_tree(
                    window_title=req_title,
                    max_items=max(10, min(120, int(req.get("maxItems") or 60))),
                    interactive_only=bool(req.get("interactiveOnly", False)),
                )
                if isinstance(res, dict) and isinstance(res.get("items"), list):
                    for it in res["items"]:
                        if isinstance(it, dict):
                            for fk in ("name", "value"):
                                if fk in it and it[fk]:
                                    it[fk] = redact_text(it[fk], limit=200)
        elif act == "screen_ocr":
            title = _foreground_window_title()
            if title and _SENSITIVE_WINDOW_RE.search(title):
                res = {"ok": True, "skipped": True, "reason": "sensitive_window", "text": ""}
            else:
                from core.power_tools import pc_ocr
                res = pc_ocr(language=str(req.get("language") or "auto"))
                if isinstance(res, dict) and res.get("text"):
                    res["text"] = redact_text(res["text"], limit=6000)
        elif act == "screen_capture":
            if not screenshots_enabled:
                res = {"ok": False, "error": "Screenshots disabled by user (enable AgyHub → AgyScout → Screenshots)"}
            else:
                obs, _ = capture_screen_observation(
                    screens_dir=screens_dir,
                    force=True,
                    language=str(req.get("language") or "auto"),
                )
                res = obs
        elif act == "clipboard_read":
            out: Dict[str, Any] = {"ok": True}
            if clipboard_get_fn is not None:
                try:
                    out["current"] = redact_text(clipboard_get_fn(), limit=1500)
                except Exception:
                    out["current"] = ""
            if clipboard_history_store is not None:
                q = str(req.get("query") or "")
                hist = clipboard_history_store.handle("search" if q else "list", query=q)
                if isinstance(hist, dict):
                    raw_items = (hist.get("items") or [])[: max(1, min(30, int(req.get("limit") or 12)))]
                    out["history"] = [
                        {**it, "preview": redact_text(it.get("preview", ""), 160)} if isinstance(it, dict) else it
                        for it in raw_items
                    ]
            res = out
        elif act == "env_vars":
            res = _env_vars(req)
        elif act == "git_read":
            res = _git_read(req)
        elif act == "github_read":
            res = _github_read(req, default_repo=default_repo, default_token=default_token)
        elif act == "web_read":
            res = _web_read(req)
        elif act == "sqlite_read":
            res = _sqlite_read(req)
        elif act == "adb_read":
            from core.extra_tools import adb_quick
            sub = str(req.get("subaction") or "devices").strip().lower()
            if sub not in ("devices", "info", "logcat"):
                res = {"ok": False, "error": "Read-only adb_read allows only: devices, info, logcat"}
            else:
                res = adb_quick(action=sub, log_filter=str(req.get("filter") or ""), serial=str(req.get("serial") or ""))
        elif act == "memory_read":
            if memory_store is None:
                res = {"ok": False, "error": "Memory store unavailable"}
            else:
                q = str(req.get("query") or "").strip()
                res = memory_store.handle("search" if q else "list", query=q)
        elif act == "connectors_read":
            if connector_store is None:
                res = {"ok": False, "error": "Connector store unavailable"}
            else:
                res = {"ok": True, "connectors": connector_store.list_public()}
        elif act == "agy_state":
            res = {"ok": True, **(agy_state_fn() if agy_state_fn is not None else {})}
        else:
            res = {"ok": False, "error": f"Unhandled read action: {act}"}
    except Exception as exc:
        res = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    if isinstance(res, dict):
        res.setdefault("action", act)
        if act in ("services", "scheduled_tasks", "win_events", "adb_read", "memory_read", "agy_state"):
            res = _redact_obj(res, str_limit=4000)
        return res
    return {"ok": True, "action": act, "result": _redact_obj(res, str_limit=4000)}
