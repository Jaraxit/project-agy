"""Extra modular Windows MCP tools for Project AGY (52-tool suite).

Implements:
- audio_device_ctl: list/switch default playback & recording devices (zero-dep CoreAudio / PnP).
- startup_audit: inspect Run, Startup folder & logon tasks + reversible enable/disable via StartupApproved.
- winget_check: read-only check for outdated installed apps via winget.
- gpu_sensors: NVIDIA GPU thermals/utilization/VRAM/fan/power/processes + WMI thermal fallback.
- window_snap: snap windows to left/right/top/bottom/center/maximize or move across monitors.
- archive_helper: safe list/create/extract for ZIP (zip-slip protected) and tar/7z read/extract.
- qr_tool: generate QR PNG and decode QR from image (when decoder library is installed).
- diff_preview: compare two files (unified diff) or two directories (SHA-256 summary).
- usb_devices: list present USB/Bluetooth/audio/camera/Android devices.
- adb_quick: Android ADB helper (devices, screenshot, install APK, filtered logcat, battery/model info).
"""

from __future__ import annotations

import base64
import ctypes
import difflib
import hashlib
import os
import re
import shutil
import subprocess
import time
import zipfile
import uuid
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, List, Optional

from .power_tools import _ps_lit, _run_ps_json


_USER32_SNAP: Any = None
if os.name == "nt":
    _USER32_SNAP = ctypes.WinDLL("user32", use_last_error=True)
    _MONENUM_TYPE = ctypes.WINFUNCTYPE(
        ctypes.c_bool, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )
    _WNDENUM_SNAP_TYPE = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    _USER32_SNAP.EnumDisplayMonitors.argtypes = [
        wintypes.HDC, ctypes.POINTER(wintypes.RECT), _MONENUM_TYPE, wintypes.LPARAM
    ]
    _USER32_SNAP.EnumDisplayMonitors.restype = wintypes.BOOL
    _USER32_SNAP.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    _USER32_SNAP.GetMonitorInfoW.restype = wintypes.BOOL
    _USER32_SNAP.GetSystemMetrics.argtypes = [ctypes.c_int]
    _USER32_SNAP.GetSystemMetrics.restype = ctypes.c_int
    _USER32_SNAP.EnumWindows.argtypes = [_WNDENUM_SNAP_TYPE, wintypes.LPARAM]
    _USER32_SNAP.EnumWindows.restype = wintypes.BOOL
    _USER32_SNAP.IsWindowVisible.argtypes = [wintypes.HWND]
    _USER32_SNAP.IsWindowVisible.restype = wintypes.BOOL
    _USER32_SNAP.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _USER32_SNAP.GetWindowTextLengthW.restype = ctypes.c_int
    _USER32_SNAP.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _USER32_SNAP.GetWindowTextW.restype = ctypes.c_int
    _USER32_SNAP.GetForegroundWindow.argtypes = []
    _USER32_SNAP.GetForegroundWindow.restype = wintypes.HWND
    _USER32_SNAP.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _USER32_SNAP.ShowWindow.restype = wintypes.BOOL
    _USER32_SNAP.MoveWindow.argtypes = [
        wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL
    ]
    _USER32_SNAP.MoveWindow.restype = wintypes.BOOL
    _USER32_SNAP.SetForegroundWindow.argtypes = [wintypes.HWND]
    _USER32_SNAP.SetForegroundWindow.restype = wintypes.BOOL

_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_MAX_EXTRACT_ENTRIES = 5000
_MAX_EXTRACT_FILE_BYTES = 256 * 1024 * 1024
_MAX_EXTRACT_TOTAL_BYTES = 512 * 1024 * 1024
_MAX_DIFF_FILE_BYTES = 10 * 1024 * 1024


def _no_win() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------
# 1. audio_device_ctl
# ---------------------------------------------------------------------------

def audio_device_ctl(action: str = "list", device_name: str = "", role: str = "output") -> Dict[str, Any]:
    """List Windows audio endpoints and switch default playback/recording device (best-effort)."""
    act = str(action or "list").strip().lower()
    if act == "list":
        ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$devs = @(Get-CimInstance Win32_SoundDevice | ForEach-Object {
  [pscustomobject]@{ name = ([string]$_.Name -replace '[\x00-\x1f\x7f]+', ' '); status = [string]$_.Status; manufacturer = [string]$_.Manufacturer }
})
$eps = @(Get-PnpDevice -Class AudioEndpoint -PresentOnly -ErrorAction SilentlyContinue | ForEach-Object {
  [pscustomobject]@{ name = ([string]$_.FriendlyName -replace '[\x00-\x1f\x7f]+', ' '); id = [string]$_.InstanceId; status = [string]$_.Status }
})
$hasCmdlets = [bool](Get-Module -ListAvailable -Name AudioDeviceCmdlets)
@{ ok = $true; hasAudioDeviceCmdlets = $hasCmdlets; soundDevices = $devs; endpoints = $eps } | ConvertTo-Json -Compress -Depth 4
"""
        raw = _run_ps_json(ps, timeout=12.0)
        if not isinstance(raw, dict):
            return {"ok": False, "error": "Failed to enumerate audio devices"}
        for k in ("soundDevices", "endpoints"):
            if isinstance(raw.get(k), dict):
                raw[k] = [raw[k]]
            elif raw.get(k) is None:
                raw[k] = []
        return raw

    if act == "set_default":
        target = str(device_name or "").strip()
        if not target:
            return {"ok": False, "error": "device_name is required"}
        lit = _ps_lit(target.lower())
        is_in = str(role or "output").strip().lower() in ("input", "mic", "recording", "capture")
        flow = 1 if is_in else 0
        # Use AudioDeviceCmdlets if installed, else zero-dep IPolicyConfig COM interop
        ps = rf"""
$ErrorActionPreference = 'Stop'
$want = {lit}
if (Get-Module -ListAvailable -Name AudioDeviceCmdlets) {{
  Import-Module AudioDeviceCmdlets
  $kind = {' "Recording" ' if is_in else ' "Playback" '}
  $dev = Get-AudioDevice -List | Where-Object {{ $_.Type -eq $kind -and $_.Name.ToLower().Contains($want) }} | Select-Object -First 1
  if (-not $dev) {{ @{{ ok = $false; error = "Audio device not found: $want" }} | ConvertTo-Json -Compress; exit 0 }}
  Set-AudioDevice -Index $dev.Index | Out-Null
  @{{ ok = $true; switched = [string]$dev.Name; method = 'AudioDeviceCmdlets' }} | ConvertTo-Json -Compress
  exit 0
}}
Add-Type -Language CSharp -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
[Guid("F8679F50-850A-41CF-9C72-430F290290C8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPolicyConfig {{
    int GetMixFormat(string a, IntPtr b);
    int GetDeviceFormat(string a, bool b, IntPtr c);
    int ResetDeviceFormat(string a);
    int SetDeviceFormat(string a, IntPtr b, IntPtr c);
    int GetProcessingPeriod(string a, bool b, IntPtr c, IntPtr d);
    int SetProcessingPeriod(string a, IntPtr b);
    int GetShareMode(string a, IntPtr b);
    int SetShareMode(string a, IntPtr b);
    int GetPropertyValue(string a, bool b, IntPtr c, IntPtr d);
    int SetPropertyValue(string a, bool b, IntPtr c, IntPtr d);
    int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string wszDeviceId, int eRole);
    int SetEndpointVisibility(string a, bool b);
}}
[ComImport, Guid("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9")]
class PolicyConfigClient {{}}
public static class AudioSwitcher {{
    public static int Switch(string id) {{
        var client = (IPolicyConfig)(new PolicyConfigClient());
        int r1 = client.SetDefaultEndpoint(id, 0);
        int r2 = client.SetDefaultEndpoint(id, 1);
        int r3 = client.SetDefaultEndpoint(id, 2);
        return (r1 == 0 && r2 == 0 && r3 == 0) ? 0 : (r1 != 0 ? r1 : r2);
    }}
}}
"@
$ep = Get-PnpDevice -Class AudioEndpoint -PresentOnly | Where-Object {{ $_.InstanceId -like "*{{0.0.{flow}.00000000}}.*" -and $_.FriendlyName.ToLower().Contains($want) }} | Select-Object -First 1
if (-not $ep) {{ @{{ ok = $false; error = "Audio endpoint not found: $want" }} | ConvertTo-Json -Compress; exit 0 }}
$mm = [regex]::Match($ep.InstanceId, '\{{0\.0\.[01]\.00000000\}}\.(\{{[0-9a-fA-F\-]+\}})')
if (-not $mm.Success) {{ @{{ ok = $false; error = "Cannot extract MMDevice ID" }} | ConvertTo-Json -Compress; exit 0 }}
$devId = "{{0.0.{flow}.00000000}}." + $mm.Groups[1].Value
$hr = [AudioSwitcher]::Switch($devId)
@{{ ok = ($hr -eq 0); switched = [string]$ep.FriendlyName; hr = $hr; method = 'IPolicyConfig' }} | ConvertTo-Json -Compress
"""
        try:
            return _run_ps_json(ps, timeout=15.0)
        except Exception as exc:
            return {"ok": False, "error": f"Audio switch failed: {exc}"}

    return {"ok": False, "error": f"Unknown audio_device_ctl action: {act}"}


# ---------------------------------------------------------------------------
# 2. startup_audit (reversible enable/disable via StartupApproved)
# ---------------------------------------------------------------------------

def startup_audit(action: str = "list", name: str = "", scope: str = "HKCU") -> Dict[str, Any]:
    """List Windows autostart items and reversibly enable/disable HKCU/HKLM Run entries via StartupApproved."""
    act = str(action or "list").strip().lower()
    if act == "list":
        ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$items = New-Object System.Collections.Generic.List[object]
function Get-ApprovedState($hivePath, $valName) {
  $b = (Get-ItemProperty -Path $hivePath -Name $valName -ErrorAction SilentlyContinue).$valName
  if ($null -eq $b -or $b.Length -lt 1) { return $true }
  return (($b[0] -band 1) -eq 0)
}
foreach ($pair in @(
  @{ scope='HKCU'; path='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'; app='HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run' },
  @{ scope='HKLM'; path='HKLM:\Software\Microsoft\Windows\CurrentVersion\Run'; app='HKLM:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run' }
)) {
  $props = Get-ItemProperty -Path $pair.path -ErrorAction SilentlyContinue
  if ($props) {
    foreach ($p in $props.PSObject.Properties) {
      if ($p.Name -like 'PS*') { continue }
      $cmd = (([string]$p.Value) -replace '[\x00-\x1f\x7f]+', ' ')
      if ($cmd.Length -gt 140) { $cmd = $cmd.Substring(0, 140) }
      $items.Add([pscustomobject]@{ scope = $pair.scope; name = $p.Name; enabled = (Get-ApprovedState $pair.app $p.Name); command = $cmd })
    }
  }
}
foreach ($sf in @([Environment]::GetFolderPath('Startup'), [Environment]::GetFolderPath('CommonStartup'))) {
  if ($sf -and (Test-Path $sf)) {
    Get-ChildItem $sf -File -ErrorAction SilentlyContinue | ForEach-Object {
      $items.Add([pscustomobject]@{ scope = 'StartupFolder'; name = $_.Name; enabled = $true; command = $_.FullName })
    }
  }
}
$tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.State -ne 'Disabled' -and ($_.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' }) } | Select-Object -First 15 | ForEach-Object {
  [pscustomobject]@{ scope = 'LogonTask'; name = [string]$_.TaskName; path = [string]$_.TaskPath; enabled = $true }
})
@{ ok = $true; count = $items.Count; items = $items; logonTasks = $tasks } | ConvertTo-Json -Compress -Depth 4
"""
        raw = _run_ps_json(ps, timeout=15.0)
        if not isinstance(raw, dict):
            return {"ok": False, "error": "Failed to audit startup items"}
        for k in ("items", "logonTasks"):
            if isinstance(raw.get(k), dict):
                raw[k] = [raw[k]]
            elif raw.get(k) is None:
                raw[k] = []
        return raw

    if act in ("enable", "disable"):
        nm = str(name or "").strip()
        if not nm:
            return {"ok": False, "error": "name is required"}
        sc = "HKLM" if str(scope or "").upper() == "HKLM" else "HKCU"
        run_path = rf"{sc}:\Software\Microsoft\Windows\CurrentVersion\Run"
        app_path = rf"{sc}:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
        b0 = 2 if act == "enable" else 3
        ps = rf"""
$ErrorActionPreference = 'Stop'
$rp = {_ps_lit(run_path)}
$nm = {_ps_lit(nm)}
$runProps = Get-ItemProperty -Path $rp -ErrorAction SilentlyContinue
if ($null -eq $runProps -or -not ($runProps.PSObject.Properties.Name -contains $nm)) {{
  @{{ ok = $false; error = "Run registry entry not found under {sc}: $nm (StartupFolder/LogonTask entries are read-only)" }} | ConvertTo-Json -Compress
  exit 0
}}
$p = {_ps_lit(app_path)}
if (-not (Test-Path $p)) {{ New-Item -Path $p -Force | Out-Null }}
$bytes = [byte[]]({b0},0,0,0,0,0,0,0,0,0,0,0)
New-ItemProperty -Path $p -Name $nm -PropertyType Binary -Value $bytes -Force | Out-Null
@{{ ok = $true; scope = '{sc}'; name = $nm; enabled = {'$true' if act == 'enable' else '$false'} }} | ConvertTo-Json -Compress
"""
        try:
            return _run_ps_json(ps, timeout=8.0)
        except Exception as exc:
            return {"ok": False, "error": f"Failed to toggle startup item (HKLM may need admin): {exc}"}

    return {"ok": False, "error": f"Unknown startup_audit action: {act}"}


# ---------------------------------------------------------------------------
# 3. winget_check (read-only outdated apps)
# ---------------------------------------------------------------------------

def winget_check(limit: int = 25) -> Dict[str, Any]:
    """Read-only list of outdated apps via winget upgrade."""
    wg = shutil.which("winget")
    if not wg:
        return {"ok": False, "error": "winget not found on PATH"}
    try:
        proc = subprocess.run(
            [wg, "upgrade", "--accept-source-agreements", "--disable-interactivity"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30, creationflags=_no_win(),
        )
    except Exception as exc:
        return {"ok": False, "error": f"winget failed: {exc}"}
    if proc.returncode != 0:
        return {"ok": False, "error": f"winget exit {proc.returncode}: {(proc.stderr or proc.stdout or '').strip()[:200]}"}
    try:
        cap = max(1, min(100, int(limit or 25)))
    except (TypeError, ValueError):
        cap = 25
    lines = (proc.stdout or "").splitlines()
    rows: List[Dict[str, str]] = []
    started = False
    header = ""
    columns = []
    for ln in lines:
        s = ln.strip()
        if not started:
            if s.startswith("---") and len(s) >= 20:
                started = True
                h_stripped = header.rstrip()
                columns = [0] + [m.end() for m in re.finditer(r"\s{2,}", h_stripped)] if h_stripped else []
            else:
                header = ln
            continue
        if not s or "upgrades available" in s.lower() or "обновлений доступно" in s.lower() or "no installed package" in s.lower():
            continue
        parts = re.split(r"\s{2,}", s)
        if len(columns) >= 4 and len(ln) > columns[3] and all(i == 0 or ln[i - 1].isspace() for i in columns[1:4]):
            parts = [ln[i:j].strip() for i, j in zip(columns, columns[1:] + [len(ln)])]
        elif len(parts) >= 4 and parts[-1].lower() in ("winget", "msstore"):
            fields = s.rsplit(None, 4)
            if len(fields) == 5:
                parts = fields
        if len(parts) >= 4:
            rows.append({
                "name": parts[0][:70],
                "id": parts[1][:64],
                "current": parts[2][:24],
                "available": parts[3][:24],
            })
        if len(rows) >= cap:
            break
    return {"ok": True, "count": len(rows), "upgrades": rows}


# ---------------------------------------------------------------------------
# 4. gpu_sensors (nvidia-smi + WMI fallback)
# ---------------------------------------------------------------------------

def gpu_sensors() -> Dict[str, Any]:
    """GPU temperature, utilization, VRAM, fan, power & top VRAM processes."""
    nvsmi = shutil.which("nvidia-smi")
    if nvsmi:
        try:
            q = subprocess.run(
                [nvsmi, "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,fan.speed,power.draw,clocks.gr",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=8, creationflags=_no_win(),
            )
            if q.returncode == 0 and (q.stdout or "").strip():
                gpus = []
                for ln in (q.stdout or "").splitlines():
                    parts = [p.strip() for p in ln.split(",")]
                    if len(parts) >= 8:
                        gpus.append({
                            "name": parts[0],
                            "tempC": parts[1],
                            "utilPercent": parts[2],
                            "vramUsedMb": parts[3],
                            "vramTotalMb": parts[4],
                            "fanPercent": parts[5],
                            "powerW": parts[6],
                            "clockMhz": parts[7],
                        })
                p = subprocess.run(
                    [nvsmi, "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=8, creationflags=_no_win(),
                )
                procs = []
                for ln in (p.stdout or "").splitlines():
                    parts = [x.strip() for x in ln.split(",")]
                    if len(parts) >= 3:
                        procs.append({"pid": parts[0], "name": Path(parts[1]).name, "vramMb": parts[2]})
                return {"ok": True, "provider": "nvidia-smi", "gpus": gpus, "vramProcesses": procs[:15]}
        except Exception:
            pass
    ps = r"""
$g = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  [pscustomobject]@{ name = ([string]$_.Name -replace '[\x00-\x1f\x7f]+', ' '); vramMb = if ($_.AdapterRAM) { [math]::Round([double]$_.AdapterRAM / 1MB, 0) } else { $null }; driver = [string]$_.DriverVersion }
})
$t = @(Get-CimInstance -Namespace root\WMI -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | ForEach-Object {
  [math]::Round(($_.CurrentTemperature / 10.0) - 273.15, 1)
})
@{ ok = $true; provider = 'wmi'; gpus = $g; thermalZonesC = $t } | ConvertTo-Json -Compress -Depth 4
"""
    try:
        return _run_ps_json(ps, timeout=10.0)
    except Exception as exc:
        return {"ok": False, "error": f"GPU sensor probe failed: {exc}"}


# ---------------------------------------------------------------------------
# 5. window_snap (layouts & multi-monitor placement)
# ---------------------------------------------------------------------------

def window_snap(layout: str = "left", title: str = "", monitor: int = 0) -> Dict[str, Any]:
    """Snap active or title-matched window to left/right/top/bottom/center/maximize on monitor N (0-indexed)."""
    if os.name != "nt" or _USER32_SNAP is None:
        return {"ok": False, "error": "Windows only"}
    user32 = _USER32_SNAP
    lay = str(layout or "left").strip().lower()
    want = str(title or "").strip().lower()

    mons: List[tuple[int, int, int, int]] = []

    def _mcb(hmon, _hdc, rc, _lp):
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcWork
        else:
            r = rc.contents
        mons.append((int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)))
        return True

    user32.EnumDisplayMonitors(None, None, _MONENUM_TYPE(_mcb), 0)
    if not mons:
        mons.append((0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)))
    mi = max(0, min(len(mons) - 1, int(monitor or 0)))
    mx, my, mw, mh = mons[mi]

    # Find target hwnd
    hwnd = 0
    matched_title = ""
    if want:
        found: List[tuple[int, str]] = []

        def _wcb(h, _lp):
            if not user32.IsWindowVisible(h):
                return True
            n = user32.GetWindowTextLengthW(h)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, buf, n + 1)
            if want in buf.value.lower():
                found.append((int(h), buf.value))
            return True

        user32.EnumWindows(_WNDENUM_SNAP_TYPE(_wcb), 0)
        if not found:
            return {"ok": False, "error": f"No visible window matching '{title}'"}
        hwnd, matched_title = found[0]
    else:
        raw_hwnd = user32.GetForegroundWindow()
        hwnd = int(raw_hwnd or 0)
        if hwnd:
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                matched_title = buf.value
    if not hwnd:
        return {"ok": False, "error": "No target window found"}

    SW_RESTORE, SW_MAXIMIZE = 9, 3
    if lay == "maximize":
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.MoveWindow(hwnd, mx, my, mw, mh, True)
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
        return {"ok": True, "window": matched_title[:80], "layout": lay, "monitor": mi}
    user32.ShowWindow(hwnd, SW_RESTORE)
    if lay == "left":
        rect = (mx, my, mw // 2, mh)
    elif lay == "right":
        rect = (mx + mw // 2, my, mw // 2, mh)
    elif lay == "top":
        rect = (mx, my, mw, mh // 2)
    elif lay == "bottom":
        rect = (mx, my + mh // 2, mw, mh // 2)
    elif lay == "center":
        w, h = int(mw * 0.72), int(mh * 0.78)
        rect = (mx + (mw - w) // 2, my + (mh - h) // 2, w, h)
    else:
        return {"ok": False, "error": "layout must be: left, right, top, bottom, center, maximize"}
    user32.MoveWindow(hwnd, rect[0], rect[1], rect[2], rect[3], True)
    user32.SetForegroundWindow(hwnd)
    return {"ok": True, "window": matched_title[:80], "layout": lay, "monitor": mi, "rect": list(rect)}


# ---------------------------------------------------------------------------
# 6. archive_helper (safe ZIP + tar/7z list/extract)
# ---------------------------------------------------------------------------

def archive_helper(action: str = "list", archive_path: str = "", target_path: str = "") -> Dict[str, Any]:
    """List, create (zip), or safely extract (zip-slip protected) archives."""
    act = str(action or "list").strip().lower()
    ap = Path(str(archive_path or "")).expanduser()
    if act == "list":
        if not ap.is_file():
            return {"ok": False, "error": f"Archive not found: {ap}"}
        if zipfile.is_zipfile(ap):
            with zipfile.ZipFile(ap, "r") as zf:
                entries = [{"name": info.filename, "size": info.file_size} for info in zf.infolist()[:120]]
                return {"ok": True, "format": "zip", "count": len(zf.infolist()), "entries": entries}
        tar_exe = shutil.which("tar")
        if tar_exe:
            try:
                proc = subprocess.run(
                    [tar_exe, "-tf", "--", str(ap)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=15, creationflags=_no_win(),
                )
            except (subprocess.TimeoutExpired, OSError) as exc:
                return {"ok": False, "error": f"tar list failed: {exc}"}
            if proc.returncode == 0:
                names = [x for x in proc.stdout.splitlines() if x.strip()]
                return {"ok": True, "format": "tar", "count": len(names), "entries": [{"name": n} for n in names[:120]]}
        return {"ok": False, "error": "Unsupported archive format or missing extractor"}

    if act == "create":
        if not str(archive_path or "").strip() or not str(target_path or "").strip():
            return {"ok": False, "error": "Both archive_path and target_path are required"}
        src = Path(str(target_path)).expanduser()
        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}
        ap_res = ap.resolve()
        ap.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with zipfile.ZipFile(ap, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if src.is_file():
                zf.write(src, arcname=src.name)
                count = 1
            else:
                for p in src.rglob("*"):
                    if p.is_file() and p.resolve() != ap_res:
                        zf.write(p, arcname=p.relative_to(src))
                        count += 1
        return {"ok": True, "archive": str(ap), "files": count, "sizeBytes": ap.stat().st_size}

    if act == "extract":
        if not ap.is_file():
            return {"ok": False, "error": f"Archive not found: {ap}"}
        dest = Path(str(target_path or ap.with_suffix(""))).expanduser().resolve()
        dest.mkdir(parents=True, exist_ok=True)
        if zipfile.is_zipfile(ap):
            with zipfile.ZipFile(ap, "r") as zf:
                infos = zf.infolist()
                if len(infos) > _MAX_EXTRACT_ENTRIES:
                    return {"ok": False, "error": f"Archive exceeds max entry limit ({len(infos)} > {_MAX_EXTRACT_ENTRIES})"}
                for info in infos:
                    name = info.filename.replace("\\", "/")
                    if not name or name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ":" in name:
                        return {"ok": False, "error": f"Blocked unsafe path in archive: {info.filename}"}
                    mode = (info.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        return {"ok": False, "error": f"Blocked symlink entry in archive: {info.filename}"}
                    for part in name.split("/"):
                        if part and part.split(".", 1)[0].upper() in _WIN_RESERVED_NAMES:
                            return {"ok": False, "error": f"Blocked reserved Windows name in archive: {info.filename}"}
                    out_p = (dest / name).resolve()
                    if out_p != dest and not out_p.is_relative_to(dest):
                        return {"ok": False, "error": f"Blocked unsafe path in archive: {info.filename}"}
                total_written = 0
                extracted = 0
                for info in infos:
                    name = info.filename.replace("\\", "/")
                    out_p = (dest / name).resolve()
                    if info.is_dir():
                        out_p.mkdir(parents=True, exist_ok=True)
                    else:
                        out_p.parent.mkdir(parents=True, exist_ok=True)
                        file_written = 0
                        with zf.open(info, "r") as src, open(out_p, "wb") as dst:
                            while True:
                                chunk = src.read(65536)
                                if not chunk:
                                    break
                                file_written += len(chunk)
                                total_written += len(chunk)
                                if file_written > _MAX_EXTRACT_FILE_BYTES:
                                    dst.close()
                                    out_p.unlink(missing_ok=True)
                                    return {"ok": False, "error": f"Archive entry exceeds size cap: {info.filename}"}
                                if total_written > _MAX_EXTRACT_TOTAL_BYTES:
                                    dst.close()
                                    out_p.unlink(missing_ok=True)
                                    return {"ok": False, "error": "Archive exceeds total extracted size cap"}
                                dst.write(chunk)
                        extracted += 1
                return {"ok": True, "format": "zip", "dest": str(dest), "files": extracted}
        return {"ok": False, "error": "Safe extract supports .zip archives"}

    return {"ok": False, "error": f"Unknown archive_helper action: {act}"}


# ---------------------------------------------------------------------------
# 7. qr_tool (generate PNG + decode image if backend installed)
# ---------------------------------------------------------------------------

def qr_tool(action: str = "generate", data: str = "", image_path: str = "", output_path: str = "") -> Dict[str, Any]:
    """Generate a QR code PNG or decode a QR code from an image."""
    act = str(action or "generate").strip().lower()
    if act == "generate":
        payload = str(data or "").strip()
        if not payload:
            return {"ok": False, "error": "data is required"}
        want_svg = bool(output_path) and str(output_path).lower().endswith(".svg")
        # 1. Reuse built-in pure-Python QR encoder (bridge.qr) — zero extra pip installs.
        try:
            from bridge.qr import qr_to_data_url, qr_to_svg  # type: ignore

            if want_svg:
                svg = qr_to_svg(payload, border=3, box_size=6)
                out = Path(output_path).expanduser()
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(svg, encoding="utf-8")
                return {
                    "ok": True,
                    "path": str(out),
                    "format": "svg",
                    "backend": "bridge.qr",
                    "sizeBytes": out.stat().st_size,
                }
            data_url = qr_to_data_url(payload, border=3, width=320)
            if data_url.startswith("data:image/png;base64,"):
                raw_bytes = base64.b64decode(data_url.split(",", 1)[1])
                out = Path(output_path).expanduser() if output_path else (Path.cwd() / f"qr_{uuid.uuid4().hex}.png")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(raw_bytes)
                return {
                    "ok": True,
                    "path": str(out),
                    "format": "png",
                    "backend": "bridge.qr",
                    "sizeBytes": len(raw_bytes),
                }
            if data_url.startswith("data:image/svg+xml;base64,"):
                raw_bytes = base64.b64decode(data_url.split(",", 1)[1])
                if output_path and str(output_path).lower().endswith(".png"):
                    try:
                        import qrcode  # type: ignore
                        out_png = Path(output_path).expanduser()
                        out_png.parent.mkdir(parents=True, exist_ok=True)
                        qrcode.make(payload).save(str(out_png))
                        return {
                            "ok": True,
                            "path": str(out_png),
                            "format": "png",
                            "backend": "qrcode",
                            "sizeBytes": out_png.stat().st_size,
                        }
                    except ImportError:
                        out = Path(output_path).expanduser().with_suffix(".svg")
                elif output_path:
                    out = Path(output_path).expanduser()
                else:
                    out = Path.cwd() / f"qr_{uuid.uuid4().hex}.svg"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(raw_bytes)
                return {
                    "ok": True,
                    "path": str(out),
                    "format": "svg",
                    "backend": "bridge.qr",
                    "sizeBytes": len(raw_bytes),
                }
        except Exception as bridge_err:
            # 2. Optional fallback to external qrcode package if payload exceeds built-in QR cap.
            try:
                import qrcode  # type: ignore
            except ImportError:
                return {"ok": False, "error": f"Built-in QR generator failed: {bridge_err}"}
            out = Path(output_path).expanduser() if output_path else (Path.cwd() / f"qr_{uuid.uuid4().hex}.png")
            out.parent.mkdir(parents=True, exist_ok=True)
            img = qrcode.make(payload)
            img.save(str(out))
            return {
                "ok": True,
                "path": str(out),
                "format": "png",
                "backend": "qrcode",
                "sizeBytes": out.stat().st_size,
            }
        return {"ok": False, "error": "Unexpected QR output format"}
    if act == "decode":
        ip = Path(str(image_path or "")).expanduser()
        if not ip.is_file():
            return {"ok": False, "error": f"Image not found: {ip}"}
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore
            raw_img = np.fromfile(str(ip), dtype=np.uint8)
            mat = cv2.imdecode(raw_img, cv2.IMREAD_COLOR)
            if mat is None:
                return {"ok": False, "error": f"Unable to decode image: {ip}"}
            det = cv2.QRCodeDetector()
            val, _, _ = det.detectAndDecode(mat)
            return {"ok": True, "decoded": bool(val), "data": val, "backend": "opencv"}
        except ImportError:
            pass
        try:
            from PIL import Image  # type: ignore
            from pyzbar.pyzbar import decode as zdec  # type: ignore
            with Image.open(ip) as img:
                res = zdec(img)
            if not res:
                return {"ok": True, "decoded": False, "data": "", "backend": "pyzbar"}
            return {"ok": True, "decoded": True, "data": res[0].data.decode("utf-8", errors="replace"), "backend": "pyzbar"}
        except ImportError:
            return {"ok": False, "error": "No QR decoder installed (install opencv-python or pyzbar)"}
    return {"ok": False, "error": f"Unknown qr_tool action: {act}"}


# ---------------------------------------------------------------------------
# 8. diff_preview (compare two files or directories)
# ---------------------------------------------------------------------------

def diff_preview(path_a: str, path_b: str, max_lines: int = 120) -> Dict[str, Any]:
    """Compare two files (unified diff) or two directories (SHA-256 summary)."""
    if not str(path_a or "").strip() or not str(path_b or "").strip():
        return {"ok": False, "error": "Both path_a and path_b are required"}
    pa = Path(str(path_a)).expanduser()
    pb = Path(str(path_b)).expanduser()
    if not pa.exists() or not pb.exists():
        return {"ok": False, "error": "Both path_a and path_b must exist"}
    if pa.is_file() and pb.is_file():
        if pa.stat().st_size > _MAX_DIFF_FILE_BYTES or pb.stat().st_size > _MAX_DIFF_FILE_BYTES:
            return {"ok": False, "error": f"File too large for diff_preview (max {_MAX_DIFF_FILE_BYTES // (1024 * 1024)} MB)"}
        left, right = pa.read_bytes(), pb.read_bytes()
        if b"\x00" in left[:8192] or b"\x00" in right[:8192]:
            return {"ok": True, "kind": "binary", "identical": left == right, "diffLines": 0, "diff": "", "truncated": False}

        def _decode_text(raw: bytes) -> str:
            try:
                return raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                return raw.decode("cp1251")

        def lines(raw: bytes) -> List[str]:
            return [
                s.rstrip("\r\n") + (" [no final newline]" if not s.endswith(("\n", "\r")) else
                    " [CRLF]" if s.endswith("\r\n") else " [CR]" if s.endswith("\r") else "")
                for s in _decode_text(raw).splitlines(keepends=True)
            ]

        try:
            la, lb = lines(left), lines(right)
        except UnicodeDecodeError:
            return {"ok": True, "kind": "binary", "identical": left == right, "diffLines": 0, "diff": "", "truncated": False}
        diff = list(difflib.unified_diff(la, lb, fromfile=str(pa), tofile=str(pb), lineterm=""))
        lim = max(10, min(500, int(max_lines or 120)))
        return {"ok": True, "kind": "file", "identical": left == right, "diffLines": len(diff), "truncated": len(diff) > lim, "diff": "\n".join(diff[:lim])}
    if pa.is_dir() and pb.is_dir():
        def _hash_file(fp: Path) -> str:
            h = hashlib.sha256()
            with open(fp, "rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.hexdigest()[:16]

        incomplete = []

        def _walk_sizes(root: Path) -> Dict[str, tuple[Path, int]]:
            out: Dict[str, tuple[Path, int]] = {}
            for p in root.rglob("*"):
                if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
                    rel = p.relative_to(root).as_posix()
                    try:
                        out[rel] = (p, int(p.stat().st_size))
                    except OSError:
                        incomplete.append(rel)
            return out

        sa, sb = _walk_sizes(pa), _walk_sizes(pb)
        only_a = sorted(set(sa) - set(sb))
        only_b = sorted(set(sb) - set(sa))
        common = set(sa) & set(sb)
        changed: List[str] = []
        same = 0
        for rel in sorted(common):
            path_a_f, sz_a = sa[rel]
            path_b_f, sz_b = sb[rel]
            if sz_a != sz_b:
                changed.append(rel)
                continue
            try:
                if _hash_file(path_a_f) == _hash_file(path_b_f):
                    same += 1
                else:
                    changed.append(rel)
            except OSError:
                incomplete.append(rel)
        if incomplete:
            return {"ok": False, "error": "Incomplete comparison", "unreadable": incomplete[:40]}
        return {
            "ok": True, "kind": "dir", "identical": not (only_a or only_b or changed),
            "sameCount": same, "onlyA": only_a[:40], "onlyB": only_b[:40], "different": changed[:40],
        }
    return {"ok": False, "error": "Cannot compare file with directory"}


# ---------------------------------------------------------------------------
# 9. usb_devices (USB / Bluetooth / camera / phone peripherals)
# ---------------------------------------------------------------------------

def usb_devices(filter_class: str = "") -> Dict[str, Any]:
    """List present USB, Bluetooth, camera, HID/gamepad, and Android devices."""
    fc = _ps_lit(str(filter_class or "").strip().lower())
    ps = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$fc = {fc}
$classes = @('USB','Bluetooth','Camera','Image','MEDIA','AndroidUsbDeviceClass','WPD')
$rows = @(Get-PnpDevice -PresentOnly | Where-Object {{ $classes -contains $_.Class }} | ForEach-Object {{
  $c = [string]$_.Class
  if ($fc -ne '' -and (-not $c.ToLower().Contains($fc)) -and (-not ([string]$_.FriendlyName).ToLower().Contains($fc))) {{ return }}
  [pscustomobject]@{{ class = $c; name = ([string]$_.FriendlyName -replace '[\x00-\x1f\x7f]+', ' '); status = [string]$_.Status }}
}} | Select-Object -First 80)
@{{ ok = $true; count = $rows.Count; devices = $rows }} | ConvertTo-Json -Compress -Depth 4
"""
    try:
        raw = _run_ps_json(ps, timeout=12.0)
    except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError) as exc:
        return {"ok": False, "error": f"Failed to list USB/Bluetooth devices: {exc}"}
    if not isinstance(raw, dict):
        return {"ok": False, "error": "Failed to list USB/Bluetooth devices"}
    if isinstance(raw.get("devices"), dict):
        raw["devices"] = [raw["devices"]]
    elif raw.get("devices") is None:
        raw["devices"] = []
    return raw


# ---------------------------------------------------------------------------
# 10. adb_quick (Android ADB helper)
# ---------------------------------------------------------------------------

def _find_adb() -> Optional[str]:
    found = shutil.which("adb")
    if found:
        return found
    sdk = Path(os.environ.get("ANDROID_HOME") or (Path.home() / "AppData" / "Local" / "Android" / "Sdk"))
    cand = sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
    return str(cand) if cand.is_file() else None


def adb_quick(action: str = "devices", apk_path: str = "", output_path: str = "", log_filter: str = "", serial: str = "") -> Dict[str, Any]:
    """Quick Android ADB helper: devices, screenshot, install, logcat, info."""
    adb = _find_adb()
    if not adb:
        return {"ok": False, "error": "adb not found (install Android platform-tools or set ANDROID_HOME)"}
    base = [adb] + (["-s", serial] if serial else [])
    act = str(action or "devices").strip().lower()
    try:
        if act == "devices":
            p = subprocess.run([adb, "devices", "-l"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, creationflags=_no_win())
            devs = [ln.strip() for ln in p.stdout.splitlines()[1:] if ln.strip()]
            return {"ok": p.returncode == 0, "adb": adb, "devices": devs}
        if act == "info":
            m = subprocess.run(base + ["shell", "getprop ro.product.model; getprop ro.build.version.release; dumpsys battery | grep -E 'level|status'"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, creationflags=_no_win())
            return {"ok": m.returncode == 0, "output": (m.stdout or m.stderr).strip()[:500]}
        if act == "screenshot":
            out = Path(output_path).expanduser() if output_path else (Path.cwd() / f"adb_screen_{int(time.time())}.png")
            out.parent.mkdir(parents=True, exist_ok=True)
            p = subprocess.run(base + ["exec-out", "screencap", "-p"], capture_output=True, timeout=15, creationflags=_no_win())
            if p.returncode != 0 or not p.stdout:
                return {"ok": False, "error": (p.stderr or b"screencap failed").decode("utf-8", errors="replace")[:200]}
            out.write_bytes(p.stdout)
            return {"ok": True, "path": str(out), "sizeBytes": len(p.stdout)}
        if act == "install":
            ap = Path(str(apk_path or "")).expanduser()
            if not ap.is_file():
                return {"ok": False, "error": f"APK not found: {ap}"}
            p = subprocess.run(base + ["install", "-r", str(ap)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=_no_win())
            return {"ok": p.returncode == 0, "output": (p.stdout + "\n" + p.stderr).strip()[:500]}
        if act == "logcat":
            p = subprocess.run(base + ["logcat", "-d", "-t", "150", "*:E"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, creationflags=_no_win())
            lines = p.stdout.splitlines()
            flt = str(log_filter or "").strip().lower()
            if flt:
                lines = [ln for ln in lines if flt in ln.lower()]
            return {"ok": p.returncode == 0, "count": len(lines), "lines": [ln[:220] for ln in lines[-40:]]}
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "error": f"ADB command failed: {exc}"}
    return {"ok": False, "error": f"Unknown adb_quick action: {act}"}
