"""Modular, strictly read-only PC, storage, registry, environment, and opt-in news scanners for AgyScout.

Safety guarantees:
- Zero writes, deletions, or modifications anywhere on disk or in the Windows Registry.
- Bounded depth/entry budgets so scans stay fast and low-impact.
- External news/feed requests run ONLY for explicitly user-approved topics via HTTPS + certifi.
- No passwords, browser cookies, private file contents, tokens, or raw command lines are collected.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Iterable

from core.ssl_utils import get_ssl_context

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None

try:
    import winreg  # type: ignore
except Exception:  # pragma: no cover
    winreg = None

_EXE_PATH_RE = re.compile(r'^(?:"([^"]+\.(?:exe|com|bat|cmd|msi))"|([A-Za-z]:\\[^,"\r\n]*?\.(?:exe|com|bat|cmd|msi)))', re.I)
_IGNORE_PROC = {
    "", "system", "system idle process", "registry", "memory compression",
    "svchost.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
    "lsass.exe", "smss.exe", "dwm.exe", "fontdrvhost.exe", "conhost.exe",
    "runtimebroker.exe", "searchhost.exe", "sihost.exe", "taskhostw.exe",
    "dllhost.exe", "ctfmon.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
    "audiodg.exe", "wmiprvse.exe", "spoolsv.exe", "smartscreen.exe",
}
_SKIP_APP_PREFIXES = ("microsoft visual c++", "windows sdk", "update for ", "security update", "kb")


def _safe_redact(value: Any, limit: int = 160) -> str:
    text = " ".join(str(value or "").split())
    if re.search(r"(?i)парол|секрет|токен|\b(?:token|secret|password|api[_ -]?key|bearer|private key)\b|[A-Za-z0-9_=-]{36,}", text):
        return "[redacted]"
    return text[:limit]


def _extract_exe_path(raw: str) -> str:
    s = os.path.expandvars(str(raw or "").strip())
    if not s:
        return ""
    m = _EXE_PATH_RE.match(s)
    if m:
        return (m.group(1) or m.group(2) or "").strip()
    if "," in s:
        head = s.split(",", 1)[0].strip().strip('"')
        if re.match(r"^[A-Za-z]:\\", head):
            return head
    return ""


def _dir_size_bounded(root: Path, *, max_files: int = 4000, max_depth: int = 4, deadline: float = 0.0) -> tuple[int, int, bool]:
    """Return ``(bytes_total, file_count, truncated)`` without following symlinks."""
    total = 0
    count = 0
    truncated = False
    if not root.exists() or not root.is_dir():
        return 0, 0, False
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        cur, depth = stack.pop()
        if deadline and time.monotonic() > deadline:
            return total, count, True
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if count >= max_files or (deadline and time.monotonic() > deadline):
                        return total, count, True
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            count += 1
                        elif depth < max_depth and entry.is_dir(follow_symlinks=False):
                            stack.append((Path(entry.path), depth + 1))
                    except OSError:
                        continue
        except OSError:
            continue
    return total, count, truncated


def _mb(num_bytes: int) -> float:
    return round(num_bytes / (1024 * 1024), 1)


def scan_system_health() -> dict[str, Any]:
    """Fast read-only snapshot of CPU, RAM, fixed-disk usage, uptime, and heavy processes."""
    out: dict[str, Any] = {"ts": int(time.time()), "disks": [], "topProcesses": [], "alerts": []}
    if psutil is not None:
        try:
            out["cpuPercent"] = round(float(psutil.cpu_percent(interval=0.15)), 1)
            vm = psutil.virtual_memory()
            out["ramPercent"] = round(float(vm.percent), 1)
            out["ramUsedGb"] = round(vm.used / (1024 ** 3), 2)
            out["ramTotalGb"] = round(vm.total / (1024 ** 3), 2)
            out["uptimeHours"] = round((time.time() - psutil.boot_time()) / 3600.0, 1)
            if vm.percent >= 88.0:
                out["alerts"].append(f"High RAM usage ({vm.percent:.0f}%)")
        except Exception:
            pass
        seen_mounts: set[str] = set()
        try:
            for part in psutil.disk_partitions(all=False):
                if "cdrom" in part.opts.lower() or not part.fstype:
                    continue
                mp = part.mountpoint
                if mp in seen_mounts:
                    continue
                seen_mounts.add(mp)
                try:
                    du = psutil.disk_usage(mp)
                except OSError:
                    continue
                free_gb = round(du.free / (1024 ** 3), 1)
                total_gb = round(du.total / (1024 ** 3), 1)
                used_pct = round(float(du.percent), 1)
                out["disks"].append({"drive": mp, "freeGb": free_gb, "totalGb": total_gb, "usedPercent": used_pct})
                if du.total > 0 and (du.free / du.total < 0.12 or free_gb < 15.0):
                    out["alerts"].append(f"Low disk space on {mp} ({free_gb} GB free, {used_pct:.0f}% used)")
        except Exception:
            pass
        # Top processes aggregated by name (RAM MB only — no cmdline!)
        agg: dict[str, float] = {}
        try:
            for proc in psutil.process_iter(["name", "memory_info"]):
                try:
                    name = str(proc.info.get("name") or "")
                    if name.lower() in _IGNORE_PROC:
                        continue
                    mi = proc.info.get("memory_info")
                    if mi is not None:
                        agg[name] = agg.get(name, 0.0) + (mi.rss / (1024 * 1024))
                except Exception:
                    continue
        except Exception:
            pass
        out["topProcesses"] = [
            {"name": _safe_redact(k, 48), "ramMb": round(v, 1)}
            for k, v in sorted(agg.items(), key=lambda kv: kv[1], reverse=True)[:10]
        ]
    else:
        if sys.platform == "win32":
            try:
                import ctypes
                class _MEMSTAT(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]
                ms = _MEMSTAT()
                ms.dwLength = ctypes.sizeof(_MEMSTAT)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                    total_gb = ms.ullTotalPhys / (1024 ** 3)
                    used_gb = (ms.ullTotalPhys - ms.ullAvailPhys) / (1024 ** 3)
                    out["ramPercent"] = round(float(ms.dwMemoryLoad), 1)
                    out["ramUsedGb"] = round(used_gb, 2)
                    out["ramTotalGb"] = round(total_gb, 2)
                    if ms.dwMemoryLoad >= 88:
                        out["alerts"].append(f"High RAM usage ({ms.dwMemoryLoad}%)")
                class _FT(ctypes.Structure):
                    _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]
                def _ft_int(ft):
                    return (ft.high << 32) | ft.low
                i1, k1, u1, i2, k2, u2 = _FT(), _FT(), _FT(), _FT(), _FT(), _FT()
                g = ctypes.windll.kernel32.GetSystemTimes
                if g(ctypes.byref(i1), ctypes.byref(k1), ctypes.byref(u1)):
                    time.sleep(0.15)
                    if g(ctypes.byref(i2), ctypes.byref(k2), ctypes.byref(u2)):
                        di = _ft_int(i2) - _ft_int(i1)
                        dt = (_ft_int(k2) - _ft_int(k1)) + (_ft_int(u2) - _ft_int(u1))
                        if dt > 0:
                            out["cpuPercent"] = round(max(0.0, min(100.0, (dt - di) * 100.0 / dt)), 1)
            except Exception:
                pass
        root = Path(os.environ.get("SystemDrive", "C:") + "\\")
        try:
            du = shutil.disk_usage(root)
            free_gb = round(du.free / (1024 ** 3), 1)
            total_gb = round(du.total / (1024 ** 3), 1)
            used_pct = round((du.used / du.total) * 100, 1) if du.total else 0.0
            out["disks"].append({"drive": str(root), "freeGb": free_gb, "totalGb": total_gb, "usedPercent": used_pct})
            if du.total > 0 and (du.free / du.total < 0.12 or free_gb < 15.0):
                out["alerts"].append(f"Low disk space on {root} ({free_gb} GB free, {used_pct:.0f}% used)")
        except OSError:
            pass
    return out


def scan_storage_hotspots(*, home: Path | None = None, budget_seconds: float = 4.0) -> dict[str, Any]:
    """Read-only measurement of large common directories & oversized user files (never deletes)."""
    base_home = home or Path.home()
    local_app = Path(os.environ.get("LOCALAPPDATA") or (base_home / "AppData" / "Local"))
    temp_dir = Path(os.environ.get("TEMP") or (local_app / "Temp"))
    candidates = [
        ("temp", temp_dir),
        ("local_temp", local_app / "Temp"),
        ("crash_dumps", local_app / "CrashDumps"),
        ("pip_cache", local_app / "pip" / "Cache"),
        ("npm_cache", local_app / "npm-cache"),
        ("cache_dir", base_home / ".cache"),
        ("gradle_caches", base_home / ".gradle" / "caches"),
        ("downloads", base_home / "Downloads"),
    ]
    seen_real: set[str] = set()
    deadline = time.monotonic() + max(0.5, budget_seconds)
    hotspots: list[dict[str, Any]] = []
    total_reclaim_bytes = 0
    for label, path in candidates:
        try:
            real = str(path.resolve()).lower()
        except OSError:
            real = str(path).lower()
        if real in seen_real or not path.exists():
            continue
        seen_real.add(real)
        b, n, trunc = _dir_size_bounded(path, max_files=3500, max_depth=4, deadline=deadline)
        if b < 10 * 1024 * 1024:
            continue
        if label != "downloads":
            total_reclaim_bytes += b
        hotspots.append({
            "kind": label,
            "path": _safe_redact(str(path), 120),
            "sizeMb": _mb(b),
            "files": n,
            "truncated": trunc,
            "reviewOnly": label == "downloads",
        })
    hotspots.sort(key=lambda x: x["sizeMb"], reverse=True)

    # Large files (>250 MB) in Downloads / Desktop / Videos (top-level + 1 nested level, names only)
    large_files: list[dict[str, Any]] = []
    for folder in (base_home / "Downloads", base_home / "Desktop", base_home / "Videos"):
        if not folder.exists() or time.monotonic() > deadline:
            continue
        for sub_depth, cur in ((0, folder),):
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        if time.monotonic() > deadline:
                            break
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_file(follow_symlinks=False):
                                sz = entry.stat(follow_symlinks=False).st_size
                                if sz >= 250 * 1024 * 1024:
                                    large_files.append({
                                        "name": _safe_redact(entry.name, 90),
                                        "folder": folder.name,
                                        "sizeMb": _mb(sz),
                                        "ageDays": int(max(0.0, (time.time() - entry.stat(follow_symlinks=False).st_mtime) / 86400)),
                                    })
                        except OSError:
                            continue
            except OSError:
                continue
    large_files.sort(key=lambda x: x["sizeMb"], reverse=True)

    return {
        "ts": int(time.time()),
        "hotspots": hotspots[:10],
        "largeFiles": large_files[:10],
        "reclaimableCandidateMb": _mb(total_reclaim_bytes),
    }


def inspect_directory_breakdown(
    raw_path: str,
    *,
    max_subfolders: int = 12,
    max_files_per_child: int = 5000,
    budget_seconds: float = 10.0,
) -> dict[str, Any]:
    """Strictly read-only subfolder & largest-file breakdown for AgyScout self-inspection (zero contents read)."""
    p_str = str(raw_path or "").strip()
    if not p_str:
        return {"ok": False, "error": "empty path"}
    # Friendly shorthands relative to user home
    low = p_str.lower().strip("\\/")
    home = Path.home()
    shorthands = {
        "appdata": home / "AppData",
        "appdata/local": home / "AppData" / "Local",
        "appdata/roaming": home / "AppData" / "Roaming",
        "appdata/locallow": home / "AppData" / "LocalLow",
        "desktop": home / "Desktop",
        "downloads": home / "Downloads",
        "documents": home / "Documents",
        "videos": home / "Videos",
        "temp": Path(os.environ.get("TEMP") or (home / "AppData" / "Local" / "Temp")),
    }
    target = shorthands.get(low.replace("\\", "/")) or Path(os.path.expandvars(p_str)).expanduser()
    if not target.exists() or not target.is_dir():
        return {"ok": False, "path": _safe_redact(str(target), 120), "error": "Directory not found"}

    deadline = time.monotonic() + max(0.8, budget_seconds)
    subfolders: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                if time.monotonic() > deadline:
                    break
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        child_deadline = min(deadline, time.monotonic() + 2.5)
                        b, n, trunc = _dir_size_bounded(
                            Path(entry.path),
                            max_files=max_files_per_child,
                            max_depth=5,
                            deadline=child_deadline,
                        )
                        if b >= 20 * 1024 * 1024:
                            subfolders.append({
                                "name": _safe_redact(entry.name, 70),
                                "sizeMb": _mb(b),
                                "sizeGb": round(b / (1024 ** 3), 2),
                                "files": n,
                                "truncated": trunc,
                            })
                    elif entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        if st.st_size >= 50 * 1024 * 1024:
                            files.append({
                                "name": _safe_redact(entry.name, 90),
                                "sizeMb": _mb(st.st_size),
                                "ageDays": int(max(0.0, (time.time() - st.st_mtime) / 86400)),
                            })
                except OSError:
                    continue
    except OSError as exc:
        return {"ok": False, "path": _safe_redact(str(target), 120), "error": type(exc).__name__}

    subfolders.sort(key=lambda x: x["sizeMb"], reverse=True)
    files.sort(key=lambda x: x["sizeMb"], reverse=True)
    return {
        "ok": True,
        "path": _safe_redact(str(target), 120),
        "subfolders": subfolders[:max_subfolders],
        "largeFiles": files[:12],
    }


def _reg_str(key: Any, name: str) -> str:
    try:
        val, _ = winreg.QueryValueEx(key, name)
        return str(val or "").strip()
    except OSError:
        return ""


def scan_registry_and_startup() -> dict[str, Any]:
    """Strictly read-only Windows Registry audit: orphaned Uninstall entries & broken Startup entries."""
    out: dict[str, Any] = {
        "ts": int(time.time()),
        "supported": winreg is not None and sys.platform == "win32",
        "orphanedUninstall": [],
        "brokenStartup": [],
        "installedAppNames": [],
    }
    if not out["supported"]:
        return out

    uninstall_roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall", "HKCU"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM32"),
    ]
    seen_orphans: set[str] = set()
    app_names: list[str] = []
    seen_apps: set[str] = set()
    for hive, subkey, scope in uninstall_roots:
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as root_key:
                i = 0
                while i < 1500:
                    try:
                        child_name = winreg.EnumKey(root_key, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root_key, child_name, 0, winreg.KEY_READ) as app_key:
                            disp = _reg_str(app_key, "DisplayName")
                            if not disp:
                                continue
                            low = disp.lower()
                            if not any(low.startswith(p) for p in _SKIP_APP_PREFIXES) and low not in seen_apps:
                                seen_apps.add(low)
                                app_names.append(_safe_redact(disp, 64))
                            if _reg_str(app_key, "SystemComponent") == "1":
                                continue
                            install_loc = os.path.expandvars(_reg_str(app_key, "InstallLocation")).strip().strip('"')
                            icon_exe = _extract_exe_path(_reg_str(app_key, "DisplayIcon"))
                            uninst_exe = _extract_exe_path(_reg_str(app_key, "UninstallString"))
                            loc_missing = bool(install_loc and re.match(r"^[A-Za-z]:\\", install_loc) and not os.path.exists(install_loc))
                            exe_missing = bool(
                                uninst_exe
                                and "msiexec" not in uninst_exe.lower()
                                and "rundll32" not in uninst_exe.lower()
                                and not os.path.exists(uninst_exe)
                            )
                            icon_missing = bool(icon_exe and not os.path.exists(icon_exe) and loc_missing)
                            if (loc_missing and (exe_missing or icon_missing or not uninst_exe)) or exe_missing:
                                sig = f"{scope}:{disp.lower()}"
                                if sig not in seen_orphans:
                                    seen_orphans.add(sig)
                                    out["orphanedUninstall"].append({
                                        "scope": scope,
                                        "key": _safe_redact(child_name, 80),
                                        "name": _safe_redact(disp, 80),
                                        "version": _safe_redact(_reg_str(app_key, "DisplayVersion"), 24),
                                        "reason": "missing_install_dir" if loc_missing else "missing_uninstaller",
                                    })
                    except OSError:
                        continue
        except OSError:
            continue

    run_roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKCU"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKLM"),
    ]
    for hive, subkey, scope in run_roots:
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as run_key:
                i = 0
                while i < 200:
                    try:
                        val_name, val_data, _ = winreg.EnumValue(run_key, i)
                    except OSError:
                        break
                    i += 1
                    exe = _extract_exe_path(str(val_data or ""))
                    if exe and not os.path.exists(exe):
                        out["brokenStartup"].append({
                            "scope": scope,
                            "name": _safe_redact(val_name, 64),
                            "target": _safe_redact(Path(exe).name, 64),
                            "reason": "missing_target_exe",
                        })
        except OSError:
            continue

    out["orphanedUninstall"] = out["orphanedUninstall"][:20]
    out["brokenStartup"] = out["brokenStartup"][:15]
    out["installedAppNames"] = sorted(app_names)[:60]
    return out


def scan_environment_signals(*, home: Path | None = None) -> dict[str, Any]:
    """High-level non-sensitive signals so AgyScout can infer topics that matter to the user."""
    base_home = home or Path.home()
    projects: list[str] = []
    for base in (base_home / "Desktop", base_home / "Documents"):
        if not base.exists():
            continue
        try:
            with os.scandir(base) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."):
                            projects.append(_safe_redact(entry.name, 56))
                    except OSError:
                        continue
        except OSError:
            continue

    recent_dl: list[str] = []
    dl_dir = base_home / "Downloads"
    if dl_dir.exists():
        rows: list[tuple[float, str]] = []
        try:
            with os.scandir(dl_dir) as it:
                for entry in it:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            rows.append((entry.stat(follow_symlinks=False).st_mtime, entry.name))
                    except OSError:
                        continue
        except OSError:
            pass
        for _, name in sorted(rows, reverse=True)[:12]:
            # Strip query hashes/long tokens, keep extension/human stem
            recent_dl.append(_safe_redact(name, 72))

    return {
        "ts": int(time.time()),
        "workspaceFolders": sorted(set(projects))[:25],
        "recentDownloads": recent_dl,
    }


def _parse_rss_items(xml_bytes: bytes, limit: int = 4) -> list[dict[str, str]]:
    root = ET.fromstring(xml_bytes)
    items: list[dict[str, str]] = []
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        src_el = item.find("source")
        publisher = (src_el.text or "").strip() if src_el is not None else ""
        if not title:
            continue
        uid = hashlib.sha1(f"{title}|{link}".encode("utf-8", errors="ignore")).hexdigest()[:12]
        items.append({
            "id": uid,
            "title": _safe_redact(title, 180),
            "publisher": _safe_redact(publisher, 60),
            "publishedAt": pub_date[:40],
            "url": link if link.startswith(("https://", "http://")) else "",
        })
    return items


def fetch_topic_updates(
    topics: Iterable[dict[str, Any]],
    *,
    lang: str = "ru",
    max_topics: int = 6,
    items_per_topic: int = 4,
    urlopen_fn: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Fetch keyless RSS updates ONLY for topics explicitly approved by the user."""
    approved = [t for t in topics if str(t.get("status") or "").lower() == "approved" and str(t.get("query") or t.get("name") or "").strip()]
    if not approved:
        return []
    hl = "ru" if str(lang or "ru").lower().startswith("ru") else "en-US"
    gl = "RU" if hl == "ru" else "US"
    ceid = f"{gl}:{hl.split('-')[0]}"
    ssl_ctx = get_ssl_context()
    opener = urlopen_fn or urllib.request.urlopen
    results: list[dict[str, Any]] = []
    for topic in approved[:max_topics]:
        query = str(topic.get("query") or topic.get("name") or "").strip()[:100]
        url = (
            "https://news.google.com/rss/search?"
            + urllib.parse.urlencode({"q": query, "hl": hl, "gl": gl, "ceid": ceid})
        )
        req = urllib.request.Request(url, headers={"User-Agent": "ProjectAGY-Scout/2.4.0beta2"})
        try:
            with opener(req, timeout=10, context=ssl_ctx) as res:
                raw = res.read(1_000_000)
            items = _parse_rss_items(raw, limit=items_per_topic)
            results.append({
                "topicId": str(topic.get("id") or ""),
                "topicName": _safe_redact(topic.get("name") or query, 80),
                "query": query,
                "status": "ok",
                "items": items,
            })
        except Exception as exc:
            results.append({
                "topicId": str(topic.get("id") or ""),
                "topicName": _safe_redact(topic.get("name") or query, 80),
                "query": query,
                "status": f"error:{type(exc).__name__}",
                "items": [],
            })
    return results
