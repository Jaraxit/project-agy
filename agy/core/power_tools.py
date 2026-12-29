"""Windows-native power tools shared by Antigravity (MCP), AgyDive, and AgyQuickTask.

Zero heavy extra dependencies: uses built-in Windows UI Automation, WinRT OCR,
WinRT silent Toast notifications, WMI detached process creation, Win32 memory/window APIs,
PIL/numpy screen change detection, and a local UTF-8 JSON shared memory store.
"""

from __future__ import annotations

import base64
import ctypes
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

try:
    import numpy as np
    from PIL import ImageGrab
except Exception:  # pragma: no cover
    np = None
    ImageGrab = None


def _run_ps_json(script: str, timeout: float = 15.0) -> Any:
    """Run UTF-8 PowerShell script and parse JSON output cleanly."""
    utf8_prefix = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "$OutputEncoding = [Console]::OutputEncoding;\n"
    )
    enc = base64.b64encode((utf8_prefix + script).encode("utf-16-le")).decode("ascii")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=creationflags,
    )
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 and not out:
        raise RuntimeError((proc.stderr or f"PowerShell exit {proc.returncode}").strip()[:400])
    if not out:
        return {}
    return json.loads(out)


_PS_SINGLE_QUOTES_RE = re.compile(r"['\u2018\u2019\u201a\u201b]")


def _ps_lit(value: str) -> str:
    """Quote a value as a PowerShell 5.1 single-quoted literal, escaping ASCII and Unicode quote delimiters."""
    escaped = _PS_SINGLE_QUOTES_RE.sub(lambda m: m.group(0) * 2, str(value or ""))
    return "'" + escaped + "'"


_USER32_WIN: Any = None
_KERNEL32_WIN: Any = None
if os.name == "nt":
    _USER32_WIN = ctypes.WinDLL("user32", use_last_error=True)
    _WNDENUMPROC_TYPE = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    _USER32_WIN.GetForegroundWindow.argtypes = []
    _USER32_WIN.GetForegroundWindow.restype = wintypes.HWND
    _USER32_WIN.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _USER32_WIN.GetWindowTextLengthW.restype = ctypes.c_int
    _USER32_WIN.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _USER32_WIN.GetWindowTextW.restype = ctypes.c_int
    _USER32_WIN.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _USER32_WIN.GetWindowThreadProcessId.restype = wintypes.DWORD
    _USER32_WIN.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _USER32_WIN.GetWindowRect.restype = wintypes.BOOL
    _USER32_WIN.IsWindowVisible.argtypes = [wintypes.HWND]
    _USER32_WIN.IsWindowVisible.restype = wintypes.BOOL
    _USER32_WIN.IsIconic.argtypes = [wintypes.HWND]
    _USER32_WIN.IsIconic.restype = wintypes.BOOL
    _USER32_WIN.IsWindow.argtypes = [wintypes.HWND]
    _USER32_WIN.IsWindow.restype = wintypes.BOOL
    _USER32_WIN.MoveWindow.argtypes = [
        wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL
    ]
    _USER32_WIN.MoveWindow.restype = wintypes.BOOL
    _USER32_WIN.EnumWindows.argtypes = [_WNDENUMPROC_TYPE, wintypes.LPARAM]
    _USER32_WIN.EnumWindows.restype = wintypes.BOOL

    _KERNEL32_WIN = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32_WIN.GetLogicalDrives.argtypes = []
    _KERNEL32_WIN.GetLogicalDrives.restype = wintypes.DWORD
    _KERNEL32_WIN.SetThreadExecutionState.argtypes = [wintypes.DWORD]
    _KERNEL32_WIN.SetThreadExecutionState.restype = wintypes.DWORD


# ---------------------------------------------------------------------------
# 1. Windows UI Automation (ui_tree + ui_action)
# ---------------------------------------------------------------------------

def ui_tree(
    window_title: str = "",
    max_items: int = 60,
    interactive_only: bool = True,
    timeout_seconds: float = 12.0,
) -> Dict[str, Any]:
    """Inspect real Windows UI Automation control tree (exact names + click coordinates)."""
    cap = max(5, min(200, int(max_items)))
    only_int = "$true" if interactive_only else "$false"
    wt_lit = _ps_lit(window_title)
    script = f"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace W32 -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();'
$root = [System.Windows.Automation.AutomationElement]::RootElement
$target = $null
$q = {wt_lit}
if ($q) {{
    $wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($w in $wins) {{
        if ($w.Current.Name -and $w.Current.Name.ToLower().Contains($q.ToLower())) {{ $target = $w; break }}
    }}
}}
if (-not $target) {{
    $fg = [W32.Win]::GetForegroundWindow()
    if ($fg -ne [IntPtr]::Zero) {{
        try {{ $target = [System.Windows.Automation.AutomationElement]::FromHandle($fg) }} catch {{}}
    }}
}}
if (-not $target) {{
    @{{ ok=$false; error='No matching window found'; items=@() }} | ConvertTo-Json -Depth 4 -Compress
    exit 0
}}
$intTypes = @('Button','CheckBox','RadioButton','ComboBox','Edit','Hyperlink','ListItem','MenuItem','TabItem','TreeItem','Slider','Spinner','SplitButton')
$onlyInt = {only_int}
$all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$items = New-Object System.Collections.Generic.List[object]
foreach ($el in $all) {{
    if ($items.Count -ge {cap}) {{ break }}
    try {{
        $c = $el.Current
        if ($c.IsOffscreen) {{ continue }}
        $ct = $c.ControlType.ProgrammaticName -replace '^ControlType\\.',''
        if ($onlyInt -and ($intTypes -notcontains $ct)) {{ continue }}
        $r = $c.BoundingRectangle
        if ([double]::IsInfinity($r.Left) -or $r.Width -lt 2 -or $r.Height -lt 2) {{ continue }}
        $name = ($c.Name -replace '\\s+',' ').Trim()
        $aid = ($c.AutomationId -replace '\\s+',' ').Trim()
        if (-not $name -and -not $aid -and $ct -ne 'Edit') {{ continue }}
        $val = ''
        $vp = $null
        if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp)) {{
            $val = [string]$vp.Current.Value
            if ($val.Length -gt 80) {{ $val = $val.Substring(0,80) }}
        }}
        $tog = $null
        $tp = $null
        if ($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp)) {{
            $tog = [string]$tp.Current.ToggleState
        }}
        $items.Add(@{{
            name = $name
            type = $ct
            automationId = $aid
            value = $val
            toggleState = $tog
            enabled = [bool]$c.IsEnabled
            rect = @([int]$r.Left, [int]$r.Top, [int]($r.Left+$r.Width), [int]($r.Top+$r.Height))
            cx = [int]($r.Left + $r.Width/2)
            cy = [int]($r.Top + $r.Height/2)
        }})
    }} catch {{}}
}}
@{{ ok=$true; window=$target.Current.Name; pid=$target.Current.ProcessId; count=$items.Count; items=$items }} | ConvertTo-Json -Depth 5 -Compress
"""
    try:
        res = _run_ps_json(script, timeout=max(4.0, float(timeout_seconds)))
        return res if isinstance(res, dict) else {"ok": False, "error": "Invalid UIA response"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def ui_action(
    action: str = "click",
    name: str = "",
    automation_id: str = "",
    control_type: str = "",
    window_title: str = "",
    value: str = "",
    mouse_click_fn: Optional[Callable[[int, int], Any]] = None,
) -> Dict[str, Any]:
    """Perform exact UI Automation action (click/invoke, toggle, set_value, focus)."""
    if not (str(name or "").strip() or str(automation_id or "").strip() or str(control_type or "").strip()):
        return {"ok": False, "error": "At least one selector (name, automation_id, or control_type) is required"}
    act = (action or "click").strip().lower()
    wt_lit = _ps_lit(window_title)
    nm_lit = _ps_lit(name)
    aid_lit = _ps_lit(automation_id)
    ct_lit = _ps_lit(control_type)
    val_lit = _ps_lit(value)
    act_lit = _ps_lit(act)
    script = f"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace W32 -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();'
$root = [System.Windows.Automation.AutomationElement]::RootElement
$target = $null
$q = {wt_lit}
if ($q) {{
    $wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($w in $wins) {{
        if ($w.Current.Name -and $w.Current.Name.ToLower().Contains($q.ToLower())) {{ $target = $w; break }}
    }}
}}
if (-not $target) {{
    $fg = [W32.Win]::GetForegroundWindow()
    if ($fg -ne [IntPtr]::Zero) {{ try {{ $target = [System.Windows.Automation.AutomationElement]::FromHandle($fg) }} catch {{}} }}
}}
if (-not $target) {{
    @{{ ok=$false; error='No matching window found' }} | ConvertTo-Json -Compress; exit 0
}}
$wantName = {nm_lit}.ToLower()
$wantAid = {aid_lit}.ToLower()
$wantCt = {ct_lit}.ToLower()
$found = $null
$all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
foreach ($el in $all) {{
    try {{
        $c = $el.Current
        if ($c.IsOffscreen) {{ continue }}
        $ct = ($c.ControlType.ProgrammaticName -replace '^ControlType\\.','').ToLower()
        $nm = ($c.Name -replace '\\s+',' ').Trim().ToLower()
        $id = ($c.AutomationId -replace '\\s+',' ').Trim().ToLower()
        if ($wantAid -and $id -ne $wantAid) {{ continue }}
        if ($wantCt -and $ct -ne $wantCt) {{ continue }}
        if ($wantName -and (-not $nm.Contains($wantName))) {{ continue }}
        $found = $el; break
    }} catch {{}}
}}
if (-not $found) {{
    @{{ ok=$false; error='UI element not found'; window=$target.Current.Name }} | ConvertTo-Json -Compress; exit 0
}}
$r = $found.Current.BoundingRectangle
$cx = [int]($r.Left + $r.Width/2)
$cy = [int]($r.Top + $r.Height/2)
$act = {act_lit}
$did = ''
$needClick = $false
if ($act -eq 'focus') {{
    $found.SetFocus(); $did = 'focused'
}} elseif ($act -eq 'set_value') {{
    $vp = $null
    if ($found.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp)) {{
        $vp.SetValue({val_lit}); $did = 'value_set'
    }} else {{
        @{{ ok=$false; error='Element does not support ValuePattern'; cx=$cx; cy=$cy }} | ConvertTo-Json -Compress; exit 0
    }}
}} elseif ($act -eq 'toggle') {{
    $tp = $null
    if ($found.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp)) {{
        $tp.Toggle(); $did = 'toggled:' + [string]$tp.Current.ToggleState
    }} else {{ $needClick = $true; $did = 'fallback_click' }}
}} else {{
    $ip = $null
    $sp = $null
    $tp = $null
    if ($found.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$ip)) {{
        $ip.Invoke(); $did = 'invoked'
    }} elseif ($found.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$sp)) {{
        $sp.Select(); $did = 'selected'
    }} elseif ($found.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp)) {{
        $tp.Toggle(); $did = 'toggled:' + [string]$tp.Current.ToggleState
    }} else {{
        $needClick = $true; $did = 'fallback_click'
    }}
}}
@{{ ok=$true; action=$did; needClick=$needClick; name=$found.Current.Name; cx=$cx; cy=$cy; window=$target.Current.Name }} | ConvertTo-Json -Compress
"""
    try:
        res = _run_ps_json(script, timeout=12.0)
        if isinstance(res, dict) and res.get("ok") and res.get("needClick") and mouse_click_fn is not None:
            mouse_click_fn(int(res["cx"]), int(res["cy"]))
            res["action"] = "mouse_clicked"
        return res if isinstance(res, dict) else {"ok": False, "error": "Invalid UIA action response"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# 2. screen_wait_change + pc_ocr (Windows WinRT OCR, RU + EN)
# ---------------------------------------------------------------------------

def _grab_region_array(region: Optional[Sequence[int]] = None):
    bbox = None
    if region and len(region) == 4:
        x0, y0, x1, y1 = [int(v) for v in region]
        if x1 > x0 and y1 > y0:
            bbox = (x0, y0, x1, y1)
    img = ImageGrab.grab(bbox=bbox, all_screens=True).convert("L")
    img.thumbnail((320, 180))
    return np.asarray(img, dtype=np.float32) / 255.0


def screen_wait_change(
    region: Optional[Sequence[int]] = None,
    threshold: float = 0.015,
    timeout_seconds: float = 15.0,
    poll_interval: float = 0.25,
) -> Dict[str, Any]:
    """Block locally (zero LLM tokens) until the screen or region visibly changes."""
    if ImageGrab is None or np is None:
        return {"ok": False, "error": "PIL/numpy unavailable"}
    thr = max(0.001, min(0.5, float(threshold)))
    to_s = max(0.5, min(120.0, float(timeout_seconds)))
    poll = max(0.1, min(2.0, float(poll_interval)))

    t0 = time.monotonic()
    try:
        base = _grab_region_array(region)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    max_diff = 0.0
    while (time.monotonic() - t0) < to_s:
        time.sleep(poll)
        try:
            cur = _grab_region_array(region)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if cur.shape != base.shape:
            return {"ok": True, "changed": True, "diff": 1.0, "elapsed_s": round(time.monotonic() - t0, 2)}
        diff = float(np.mean(np.abs(cur - base)))
        if diff > max_diff:
            max_diff = diff
        if diff >= thr:
            return {
                "ok": True,
                "changed": True,
                "diff": round(diff, 4),
                "threshold": thr,
                "elapsed_s": round(time.monotonic() - t0, 2),
                "region": list(region) if region else None,
            }
    return {
        "ok": True,
        "changed": False,
        "diff": round(max_diff, 4),
        "threshold": thr,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "region": list(region) if region else None,
    }


def pc_ocr(region: Optional[Sequence[int]] = None, language: str = "auto") -> Dict[str, Any]:
    """Run built-in Windows WinRT OCR on screen or region (zero LLM tokens, RU + EN)."""
    if ImageGrab is None:
        return {"ok": False, "error": "PIL unavailable"}
    bbox = None
    off_x, off_y = 0, 0
    if region and len(region) == 4:
        x0, y0, x1, y1 = [int(v) for v in region]
        if x1 > x0 and y1 > y0:
            bbox = (x0, y0, x1, y1)
            off_x, off_y = x0, y0
    fd, tmp_raw = tempfile.mkstemp(prefix="agy_ocr_", suffix=".png")
    os.close(fd)
    tmp_path = Path(tmp_raw)
    try:
        ImageGrab.grab(bbox=bbox, all_screens=True).save(str(tmp_path), "PNG")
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
$bmp = $null
try {{
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync({p_lit})) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $langReq = {lang_lit}
    $engine = $null
    if ($langReq -and $langReq -ne 'auto') {{
        [void][Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
        $l = [Windows.Globalization.Language]::new($langReq)
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($l)
    }}
    if (-not $engine) {{
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }}
    if (-not $engine) {{
        $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
        if ($langs.Count -gt 0) {{ $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0]) }}
    }}
    if (-not $engine) {{
        @{{ ok=$false; error='No Windows OCR language pack installed' }} | ConvertTo-Json -Compress; exit 0
    }}
    $res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    $lines = New-Object System.Collections.Generic.List[object]
    foreach ($ln in $res.Lines) {{
        if ($ln.Words.Count -eq 0) {{ continue }}
        $minX = 999999; $minY = 999999; $maxX = 0; $maxY = 0
        foreach ($w in $ln.Words) {{
            $b = $w.BoundingRect
            if ($b.X -lt $minX) {{ $minX = $b.X }}
            if ($b.Y -lt $minY) {{ $minY = $b.Y }}
            if (($b.X+$b.Width) -gt $maxX) {{ $maxX = $b.X+$b.Width }}
            if (($b.Y+$b.Height) -gt $maxY) {{ $maxY = $b.Y+$b.Height }}
        }}
        $lines.Add(@{{
            text = $ln.Text
            rect = @([int]($minX + {off_x}), [int]($minY + {off_y}), [int]($maxX + {off_x}), [int]($maxY + {off_y}))
        }})
    }}
    @{{ ok=$true; language=$engine.RecognizerLanguage.LanguageTag; text=$res.Text; lineCount=$lines.Count; lines=$lines }} | ConvertTo-Json -Depth 4 -Compress
}} finally {{
    if ($bmp) {{ try {{ $bmp.Dispose() }} catch {{}} }}
    if ($decoder -and ($decoder -is [System.IDisposable])) {{ try {{ $decoder.Dispose() }} catch {{}} }}
    if ($stream) {{ try {{ $stream.Dispose() }} catch {{}} }}
}}
"""
        res = _run_ps_json(script, timeout=15.0)
        return res if isinstance(res, dict) else {"ok": False, "error": "Invalid OCR output"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 3. service_ctl (detached start outside Job Objects, stop, health, tail_log)
# ---------------------------------------------------------------------------

def service_ctl(
    action: str = "status",
    command: str = "",
    cwd: str = "",
    pid: int = 0,
    url: str = "",
    log_path: str = "",
    lines: int = 40,
    timeout_seconds: float = 25.0,
) -> Dict[str, Any]:
    """Manage detached background processes & health checks outside command Job Objects."""
    act = (action or "status").strip().lower()
    try:
        if act == "start_detached":
            if not command.strip():
                return {"ok": False, "error": "command is required"}
            work_dir = cwd.strip() or str(Path.home())
            script = (
                f"$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
                f"-Arguments @{{ CommandLine = {_ps_lit(command)}; CurrentDirectory = {_ps_lit(work_dir)} }}; "
                f"@{{ ok = ($r.ReturnValue -eq 0); returnValue = [int]$r.ReturnValue; pid = [int]$r.ProcessId }} | ConvertTo-Json -Compress"
            )
            return _run_ps_json(script, timeout=10.0)

        if act == "stop":
            p = int(pid or 0)
            if p <= 0:
                return {"ok": False, "error": "valid pid is required"}
            script = (
                f"$pr = Get-Process -Id {p} -ErrorAction SilentlyContinue; "
                f"if (-not $pr) {{ @{{ ok = $false; stoppedPid = {p}; error = 'Process not found' }} | ConvertTo-Json -Compress; exit 0 }}; "
                f"try {{ Stop-Process -Id {p} -Force -ErrorAction Stop }} catch {{ @{{ ok = $false; stoppedPid = {p}; error = [string]$_.Exception.Message }} | ConvertTo-Json -Compress; exit 0 }}; "
                f"try {{ [void]$pr.WaitForExit(3000) }} catch {{}}; "
                f"$still = Get-Process -Id {p} -ErrorAction SilentlyContinue; "
                f"if ($still) {{ @{{ ok = $false; stoppedPid = {p}; error = 'Process still running after stop' }} | ConvertTo-Json -Compress }} "
                f"else {{ @{{ ok = $true; stoppedPid = {p} }} | ConvertTo-Json -Compress }}"
            )
            return _run_ps_json(script, timeout=10.0)

        if act == "status":
            out: Dict[str, Any] = {"ok": True}
            if int(pid or 0) > 0:
                res = _run_ps_json(
                    f"$pr = Get-Process -Id {int(pid)} -ErrorAction SilentlyContinue; "
                    f"@{{ alive = ($null -ne $pr); name = if ($pr) {{ $pr.ProcessName }} else {{ '' }}; pid = {int(pid)} }} | ConvertTo-Json -Compress",
                    timeout=6.0,
                )
                out["process"] = res
            if url.strip():
                u = url.strip()
                scheme = urllib.parse.urlparse(u).scheme.lower()
                if scheme not in ("http", "https"):
                    out["http"] = {"ok": False, "error": f"Unsupported URL scheme: {scheme!r} (only http/https allowed)"}
                else:
                    try:
                        from core.ssl_utils import get_ssl_context

                        with urllib.request.urlopen(u, timeout=3, context=get_ssl_context()) as resp:
                            out["http"] = {"ok": 200 <= resp.status < 400, "status": int(resp.status)}
                    except Exception as exc:
                        out["http"] = {"ok": False, "error": str(exc)[:180]}
            return out

        if act == "wait_health":
            u = url.strip()
            if not u:
                return {"ok": False, "error": "url is required"}
            scheme = urllib.parse.urlparse(u).scheme.lower()
            if scheme not in ("http", "https"):
                return {"ok": False, "error": f"Unsupported URL scheme: {scheme!r} (only http/https allowed)"}
            to_s = max(1.0, min(120.0, float(timeout_seconds)))
            t0 = time.monotonic()
            last_err = ""
            while (time.monotonic() - t0) < to_s:
                try:
                    from core.ssl_utils import get_ssl_context

                    with urllib.request.urlopen(u, timeout=2, context=get_ssl_context()) as resp:
                        if 200 <= resp.status < 400:
                            return {"ok": True, "ready": True, "status": int(resp.status), "elapsed_s": round(time.monotonic() - t0, 2)}
                except Exception as exc:
                    last_err = str(exc)[:160]
                time.sleep(0.5)
            return {"ok": True, "ready": False, "error": last_err, "elapsed_s": round(time.monotonic() - t0, 2)}

        if act == "tail_log":
            fp = Path(log_path).expanduser()
            if not fp.exists() or not fp.is_file():
                return {"ok": False, "error": f"Log file not found: {fp}"}
            n = max(1, min(200, int(lines)))
            with open(fp, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                sz = fh.tell()
                chunk = min(sz, max(128 * 1024, n * 512))
                fh.seek(max(0, sz - chunk))
                data = fh.read()
                truncated = sz > chunk
            raw_lines = data.decode("utf-8", errors="replace").splitlines()
            if truncated and len(raw_lines) > 1:
                raw_lines = raw_lines[1:]
            return {
                "ok": True,
                "path": str(fp),
                "sizeBytes": sz,
                "lines": raw_lines[-n:],
            }

        return {"ok": False, "error": f"Unknown service_ctl action: {act}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# 4. system_diag (CPU, RAM, GPU, disks, ports, top processes)
# ---------------------------------------------------------------------------

class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


if _KERNEL32_WIN is not None:
    _KERNEL32_WIN.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MEMORYSTATUSEX)]
    _KERNEL32_WIN.GlobalMemoryStatusEx.restype = wintypes.BOOL


def system_diag(include_ports: bool = True, top_n: int = 8) -> Dict[str, Any]:
    """One-shot PC diagnostics: RAM, CPU, GPU, disks, top processes, and listening TCP ports."""
    ram_info: Dict[str, Any] | None = None
    if _KERNEL32_WIN is not None:
        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if _KERNEL32_WIN.GlobalMemoryStatusEx(ctypes.byref(mem)):
            ram_info = {
                "usedPct": int(mem.dwMemoryLoad),
                "totalGB": round(mem.ullTotalPhys / (1024 ** 3), 2),
                "freeGB": round(mem.ullAvailPhys / (1024 ** 3), 2),
            }

    disks = []
    if _KERNEL32_WIN is not None:
        bitmask = int(_KERNEL32_WIN.GetLogicalDrives())
        drive_letters = [chr(ord("A") + i) for i in range(26) if bitmask & (1 << i)]
    else:
        drive_letters = list("CDEFGH")
    for letter in drive_letters:
        root = f"{letter}:\\"
        if os.path.exists(root):
            try:
                du = shutil.disk_usage(root)
                disks.append({
                    "drive": root,
                    "freeGB": round(du.free / (1024 ** 3), 1),
                    "totalGB": round(du.total / (1024 ** 3), 1),
                })
            except OSError:
                pass

    gpu = None
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if r.returncode == 0 and r.stdout.strip():
            parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 4:
                gpu = {"name": parts[0], "vramUsedMB": int(parts[1]), "vramTotalMB": int(parts[2]), "utilPct": int(parts[3])}
    except Exception:
        pass

    top_procs: List[Dict[str, Any]] = []
    ports: List[Dict[str, Any]] = []
    try:
        tn = max(1, min(20, int(top_n)))
        data = _run_ps_json(
            f"[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
            f"$p = Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First {tn} | ForEach-Object {{ @{{ pid=$_.Id; name=$_.ProcessName; ramMB=[math]::Round($_.WorkingSet64/1MB,1) }} }};"
            f"$cpu = [int](Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average;"
            f"@{{ cpuPct=$cpu; top=$p }} | ConvertTo-Json -Depth 3 -Compress",
            timeout=6.0,
        )
        cpu_pct = data.get("cpuPct")
        top_procs = data.get("top") or []
        if isinstance(top_procs, dict):
            top_procs = [top_procs]
    except Exception:
        cpu_pct = None

    if include_ports:
        try:
            r = subprocess.run(
                ["netstat", "-ano", "-p", "TCP"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            seen: set[tuple[int, int]] = set()
            for line in (r.stdout or "").splitlines():
                if "LISTENING" not in line:
                    continue
                cols = line.split()
                if len(cols) >= 5 and ":" in cols[1]:
                    try:
                        port = int(cols[1].rsplit(":", 1)[1])
                        pid_val = int(cols[4])
                        if (port, pid_val) not in seen:
                            seen.add((port, pid_val))
                            ports.append({"port": port, "pid": pid_val, "addr": cols[1]})
                    except ValueError:
                        pass
            ports.sort(key=lambda x: x["port"])
            ports = ports[:40]
        except Exception:
            pass

    return {
        "ok": True,
        "cpuCores": os.cpu_count() or 0,
        "cpuLoadPct": cpu_pct,
        "ram": ram_info,
        "gpu": gpu,
        "disks": disks,
        "topProcesses": top_procs,
        "listeningPorts": ports,
    }


# ---------------------------------------------------------------------------
# 6. active_context (foreground window, clipboard summary, recent Downloads)
# ---------------------------------------------------------------------------

def active_context(clipboard_get_fn: Optional[Callable[[], str]] = None) -> Dict[str, Any]:
    """Return structured context of what's currently in front of the user."""
    fg_info: Dict[str, Any] = {}
    try:
        if _USER32_WIN is not None:
            hwnd = _USER32_WIN.GetForegroundWindow()
            if hwnd:
                length = _USER32_WIN.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(length + 1)
                _USER32_WIN.GetWindowTextW(hwnd, buf, length + 1)
                pid = wintypes.DWORD(0)
                _USER32_WIN.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                rect = wintypes.RECT()
                _USER32_WIN.GetWindowRect(hwnd, ctypes.byref(rect))
                fg_info = {
                    "hwnd": int(hwnd),
                    "pid": int(pid.value),
                    "title": buf.value,
                    "rect": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
                }
    except Exception:
        pass

    clip_text = ""
    if clipboard_get_fn is not None:
        try:
            clip_text = str(clipboard_get_fn() or "")
        except Exception:
            clip_text = ""
    clip_kind = "empty"
    if clip_text:
        t = clip_text.strip()
        if re.match(r"^https?://", t, re.I):
            clip_kind = "url"
        elif re.match(r"^[A-Za-z]:\\", t) and len(t) < 260:
            clip_kind = "path"
        else:
            clip_kind = "text"

    recent_dl: List[Dict[str, Any]] = []
    dl_dir = Path.home() / "Downloads"
    if dl_dir.is_dir():
        try:
            files = [p for p in dl_dir.iterdir() if p.is_file()]
            files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for p in files[:5]:
                st = p.stat()
                recent_dl.append({
                    "name": p.name,
                    "path": str(p),
                    "sizeMB": round(st.st_size / (1024 * 1024), 2),
                    "modifiedTs": int(st.st_mtime),
                })
        except Exception:
            pass

    return {
        "ok": True,
        "foreground": fg_info,
        "clipboard": {"kind": clip_kind, "length": len(clip_text), "preview": clip_text[:300]},
        "recentDownloads": recent_dl,
    }


# ---------------------------------------------------------------------------
# 7. pc_toast (silent native Windows 10/11 Toast notification)
# ---------------------------------------------------------------------------

def pc_toast(title: str, message: str, app_id: str = "Project AGY") -> Dict[str, Any]:
    """Show a silent native Windows Toast notification (0 dB audio)."""
    t_xml = html.escape(str(title or "Project AGY")[:120])
    m_xml = html.escape(str(message or "")[:240])
    xml = (
        f"<toast><visual><binding template='ToastGeneric'>"
        f"<text>{t_xml}</text><text>{m_xml}</text>"
        f"</binding></visual><audio silent='true'/></toast>"
    )
    script = f"""
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml({_ps_lit(xml)})
$toast = [Windows.UI.Notifications.ToastNotification]::new($x)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier({_ps_lit(app_id)}).Show($toast)
@{{ ok = $true }} | ConvertTo-Json -Compress
"""
    try:
        res = _run_ps_json(script, timeout=8.0)
        return res if isinstance(res, dict) else {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# 9. shared_memory (persistent JSON store for Antigravity, AgyQuickTask, AgyDive)
# ---------------------------------------------------------------------------

class SharedMemoryStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._lock_path = self.path.with_suffix(self.path.suffix + ".lock")

    def _file_lock(self):
        """Best-effort cross-process lock context (msvcrt on Windows, no-op fallback)."""
        import contextlib

        @contextlib.contextmanager
        def _ctx():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fh = None
            locked = False
            try:
                fh = open(self._lock_path, "a+b")
                if os.name == "nt":
                    import msvcrt
                    deadline = time.monotonic() + 3.0
                    while time.monotonic() < deadline:
                        try:
                            fh.seek(0)
                            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                            locked = True
                            break
                        except OSError:
                            time.sleep(0.015)
                    if not locked:
                        raise TimeoutError("SharedMemoryStore lock timed out")
                yield
            finally:
                if fh is not None:
                    if locked and os.name == "nt":
                        try:
                            import msvcrt
                            fh.seek(0)
                            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                        except OSError:
                            pass
                    try:
                        fh.close()
                    except OSError:
                        pass

        return _ctx()

    def _load(self) -> Dict[str, Dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            quarantine = self.path.with_suffix(f"{self.path.suffix}.corrupt.{int(time.time())}")
            try:
                os.replace(self.path, quarantine)
            except OSError:
                pass
            raise ValueError(f"Corrupt shared_memory JSON quarantined to {quarantine.name}: {exc}") from exc
        if not isinstance(raw, dict):
            quarantine = self.path.with_suffix(f"{self.path.suffix}.corrupt.{int(time.time())}")
            try:
                os.replace(self.path, quarantine)
            except OSError:
                pass
            raise ValueError(f"Invalid shared_memory root (expected dict), quarantined to {quarantine.name}")
        return raw

    def _save(self, data: Dict[str, Dict[str, Any]]) -> None:
        import secrets
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tid = threading.get_ident()
        tmp = self.path.with_suffix(f"{self.path.suffix}.{os.getpid()}.{tid}.{secrets.token_hex(4)}.tmp")
        encoded = json.dumps(data, ensure_ascii=False, indent=2)
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(encoded)
                f.flush()
                os.fsync(f.fileno())
            last_err: Exception | None = None
            for attempt in range(5):
                try:
                    os.replace(tmp, self.path)
                    last_err = None
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(0.02 * (attempt + 1))
            if last_err is not None:
                raise last_err
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def handle(self, action: str = "list", key: str = "", value: str = "", tags: str = "", query: str = "") -> Dict[str, Any]:
        act = (action or "list").strip().lower()
        k = key.strip()
        try:
            with self._lock, self._file_lock():
                data = self._load()
                if act == "set":
                    if not k:
                        return {"ok": False, "error": "key is required"}
                    if len(data) >= 500 and k not in data:
                        oldest = min(data.items(), key=lambda kv: kv[1].get("updatedAt", 0))[0]
                        data.pop(oldest, None)
                    tag_list = [t.strip().lower() for t in str(tags or "").split(",") if t.strip()]
                    data[k] = {"value": str(value), "tags": tag_list, "updatedAt": int(time.time())}
                    self._save(data)
                    return {"ok": True, "key": k, "count": len(data)}
                if act == "get":
                    entry = data.get(k)
                    return {"ok": True, "found": entry is not None, "key": k, "entry": entry}
                if act == "delete":
                    removed = data.pop(k, None) is not None
                    if removed:
                        self._save(data)
                    return {"ok": True, "deleted": removed, "key": k}
                if act == "search":
                    q = (query or k).strip().lower()
                    hits = []
                    for ek, ev in data.items():
                        blob = f"{ek} {ev.get('value','')} {' '.join(ev.get('tags',[]))}".lower()
                        if not q or q in blob:
                            hits.append({"key": ek, **ev})
                    hits.sort(key=lambda x: x.get("updatedAt", 0), reverse=True)
                    return {"ok": True, "count": len(hits), "items": hits[:50]}
                items = [{"key": ek, **ev} for ek, ev in data.items()]
                items.sort(key=lambda x: x.get("updatedAt", 0), reverse=True)
                return {"ok": True, "count": len(items), "items": items[:100]}
        except TimeoutError as exc:
            return {"ok": False, "error": str(exc)}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# 10. pc_checkpoint (snapshot / restore clipboard, window layout, config files)
# ---------------------------------------------------------------------------

class CheckpointManager:
    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self._lock = threading.RLock()

    def _safe_name(self, name: str) -> str:
        clean = re.sub(r"[^A-Za-z0-9_.\-]", "_", str(name or "").strip()).strip(".")[:60]
        if not clean or clean in (".", "..") or ".." in clean:
            return f"cp_{int(time.time())}"
        return clean

    def _cp_dir(self, name: str) -> tuple[str, Path]:
        sn = self._safe_name(name)
        root_r = self.root_dir.resolve()
        d = (root_r / sn).resolve()
        if d.parent != root_r:
            raise ValueError(f"Unsafe checkpoint name: {name!r}")
        return sn, d

    def _snapshot_windows(self) -> List[Dict[str, Any]]:
        res: List[Dict[str, Any]] = []
        if _USER32_WIN is None:
            return res
        user32 = _USER32_WIN

        def _cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w, h = rect.right - rect.left, rect.bottom - rect.top
            if w > 80 and h > 60:
                res.append({
                    "hwnd": int(hwnd),
                    "pid": int(pid.value),
                    "title": buf.value[:100],
                    "x": int(rect.left),
                    "y": int(rect.top),
                    "w": int(w),
                    "h": int(h),
                })
            return True

        user32.EnumWindows(_WNDENUMPROC_TYPE(_cb), 0)
        return res[:40]

    def handle(
        self,
        action: str = "list",
        name: str = "",
        paths: Optional[Sequence[str]] = None,
        include_windows: bool = True,
        include_clipboard: bool = True,
        clipboard_get_fn: Optional[Callable[[], str]] = None,
        clipboard_set_fn: Optional[Callable[[str], Any]] = None,
    ) -> Dict[str, Any]:
        import secrets

        act = (action or "list").strip().lower()
        if act == "list":
            with self._lock:
                self.root_dir.mkdir(parents=True, exist_ok=True)
                items = sorted([p.name for p in self.root_dir.iterdir() if p.is_dir() and not p.name.startswith(".tmp_")])
            return {"ok": True, "checkpoints": items}
        if act == "delete":
            with self._lock:
                self.root_dir.mkdir(parents=True, exist_ok=True)
                sn, d = self._cp_dir(name)
                if d.exists():
                    shutil.rmtree(d)
                    return {"ok": True, "deleted": True, "name": sn}
                return {"ok": True, "deleted": False, "name": sn}
        if act == "save":
            self.root_dir.mkdir(parents=True, exist_ok=True)
            sn, d = self._cp_dir(name)
            stage_d = self.root_dir.resolve() / f".tmp_{sn}_{os.getpid()}_{secrets.token_hex(4)}"
            try:
                stage_d.mkdir(parents=True, exist_ok=True)
                files_meta: List[Dict[str, str]] = []
                for idx, raw_p in enumerate(paths or []):
                    fp = Path(raw_p).expanduser()
                    if fp.is_file() and fp.stat().st_size <= 5 * 1024 * 1024:
                        bak = stage_d / f"file_{idx}_{fp.name}"
                        shutil.copy2(fp, bak)
                        files_meta.append({"orig": str(fp.resolve()), "backup": bak.name})
                meta = {
                    "name": sn,
                    "createdAt": int(time.time()),
                    "windows": self._snapshot_windows() if include_windows else [],
                    "clipboard": (clipboard_get_fn() if (include_clipboard and clipboard_get_fn) else None),
                    "files": files_meta,
                }
                (stage_d / "checkpoint.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                old_d = self.root_dir.resolve() / f".old_{sn}_{os.getpid()}_{secrets.token_hex(4)}"
                with self._lock:
                    moved_old = False
                    if d.exists():
                        os.replace(d, old_d)
                        moved_old = True
                    try:
                        os.replace(stage_d, d)
                    except Exception:
                        if moved_old and old_d.exists() and not d.exists():
                            os.replace(old_d, d)
                        raise
                if old_d.exists():
                    shutil.rmtree(old_d, ignore_errors=True)
                return {"ok": True, "name": sn, "windows": len(meta["windows"]), "files": len(files_meta), "clipboardSaved": meta["clipboard"] is not None}
            finally:
                if stage_d.exists():
                    shutil.rmtree(stage_d, ignore_errors=True)
        if act == "restore":
            with self._lock:
                self.root_dir.mkdir(parents=True, exist_ok=True)
                sn, d = self._cp_dir(name)
                mf = d / "checkpoint.json"
                if not mf.exists():
                    return {"ok": False, "error": f"Checkpoint not found: {sn}"}
                meta = json.loads(mf.read_text(encoding="utf-8-sig"))
                restore_pairs: List[tuple[Path, Path]] = []
                for fm in meta.get("files") or []:
                    bak = (d / str(fm.get("backup") or "")).resolve()
                    if bak.is_relative_to(d) and bak.is_file():
                        restore_pairs.append((bak, Path(fm["orig"])))
            restored_files = 0
            for bak, orig_p in restore_pairs:
                orig_p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bak, orig_p)
                restored_files += 1
            restored_wins = 0
            if _USER32_WIN is not None:
                user32 = _USER32_WIN
                for w in meta.get("windows") or []:
                    hwnd = int(w.get("hwnd") or 0)
                    if not hwnd or not user32.IsWindow(hwnd):
                        continue
                    saved_pid = int(w.get("pid") or 0)
                    if saved_pid:
                        cur_pid = wintypes.DWORD(0)
                        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(cur_pid))
                        if int(cur_pid.value) != saved_pid:
                            continue
                    saved_title = str(w.get("title") or "").strip()
                    if saved_title:
                        tlen = user32.GetWindowTextLengthW(hwnd)
                        buf = ctypes.create_unicode_buffer(max(1, tlen + 1))
                        user32.GetWindowTextW(hwnd, buf, max(1, tlen + 1))
                        cur_title = buf.value[:100].strip()
                        if saved_pid == 0 and cur_title != saved_title:
                            continue
                    if user32.MoveWindow(hwnd, int(w["x"]), int(w["y"]), int(w["w"]), int(w["h"]), True):
                        restored_wins += 1
            clip_restored = False
            if meta.get("clipboard") is not None and clipboard_set_fn is not None:
                clipboard_set_fn(str(meta["clipboard"]))
                clip_restored = True
            return {"ok": True, "name": sn, "restoredFiles": restored_files, "restoredWindows": restored_wins, "restoredClipboard": clip_restored}
        return {"ok": False, "error": f"Unknown checkpoint action: {act}"}


# ---------------------------------------------------------------------------
# 11. check_processes (read-only running process inspector + port/duplicate detection)
# ---------------------------------------------------------------------------

def _redact_cmdline(text: str, max_len: int = 220) -> str:
    s = " ".join(str(text or "").split())
    s = re.sub(r"(?i)(--?(?:token|password|secret|api[-_]?key|key)[=\s]+)\S+", r"\1[redacted]", s)
    s = re.sub(r"(?i)\b(?:gh[pousr]_|github_pat_|sk-)[\w-]+", "[redacted]", s)
    return s[:max_len]


def check_processes(
    query: str = "",
    pid: int = 0,
    port: int = 0,
    sort_by: str = "ram",
    limit: int = 25,
    include_cmdline: bool = False,
    detect_duplicates: bool = True,
) -> Dict[str, Any]:
    """Read-only Windows process inspector with optional port owner lookup & duplicate detection."""
    lim = max(1, min(100, int(limit or 25)))
    q = str(query or "").strip().lower()
    want_pid = int(pid or 0)
    want_port = int(port or 0)
    sort_key = str(sort_by or "ram").strip().lower()
    if sort_key not in ("ram", "cpu", "name", "pid"):
        sort_key = "ram"

    ps = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$portPid = 0
if ({want_port} -gt 0) {{
  $conn = Get-NetTCPConnection -LocalPort {want_port} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($conn) {{ $portPid = [int]$conn.OwningProcess }}
}}
$procMap = @{{}}
Get-Process | ForEach-Object {{ $procMap[[int]$_.Id] = $_ }}
$rows = New-Object System.Collections.Generic.List[object]
Get-CimInstance Win32_Process | ForEach-Object {{
  $id = [int]$_.ProcessId
  $gp = $procMap[$id]
  $wsMb = if ($_.WorkingSetSize) {{ [math]::Round([double]$_.WorkingSetSize / 1MB, 1) }} else {{ 0.0 }}
  $cpuS = if ($gp -and $null -ne $gp.CPU) {{ [math]::Round([double]$gp.CPU, 2) }} else {{ 0.0 }}
  $resp = if ($gp) {{ [bool]$gp.Responding }} else {{ $true }}
  $title = if ($gp -and $gp.MainWindowTitle) {{ [string]$gp.MainWindowTitle }} else {{ '' }}
  $cl = if ({' $true ' if include_cmdline or detect_duplicates else ' $false '}) {{
    (([string]$_.CommandLine) -replace '[\x00-\x1f\x7f]+', ' ')
  }} else {{ '' }}
  if ($cl.Length -gt 2048) {{ $cl = $cl.Substring(0, 2048) }}
  if ($title.Length -gt 100) {{ $title = ($title -replace '[\x00-\x1f\x7f]+', ' ').Substring(0, 100) }}
  $rows.Add([pscustomobject]@{{
    pid = $id
    parentPid = [int]$_.ParentProcessId
    name = [string]$_.Name
    ramMb = $wsMb
    cpuSec = $cpuS
    threads = [int]$_.ThreadCount
    responding = $resp
    windowTitle = $title
    cmdline = $cl
  }})
}}
@{{ portPid = $portPid; totalCount = $rows.Count; items = $rows }} | ConvertTo-Json -Compress -Depth 4
"""
    try:
        raw = _run_ps_json(ps, timeout=15.0)
    except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError) as exc:
        return {"ok": False, "error": f"Failed to inspect processes: {exc}"}
    if not isinstance(raw, dict):
        return {"ok": False, "error": "Failed to inspect processes"}
    items = raw.get("items") or []
    if isinstance(items, dict):
        items = [items]
    port_pid = int(raw.get("portPid") or 0)

    # Filter
    filtered: List[tuple[Dict[str, Any], str]] = []
    for it in items:
        ipid = int(it.get("pid") or 0)
        nm = str(it.get("name") or "")
        cl = str(it.get("cmdline") or "")
        if want_port > 0 and (port_pid <= 0 or ipid != port_pid):
            continue
        if want_pid > 0 and ipid != want_pid:
            continue
        if q and (q not in nm.lower() and q not in cl.lower() and q not in str(it.get("windowTitle") or "").lower()):
            continue
        rec: Dict[str, Any] = {
            "pid": ipid,
            "parentPid": int(it.get("parentPid") or 0),
            "name": nm,
            "ramMb": float(it.get("ramMb") or 0.0),
            "cpuSec": float(it.get("cpuSec") or 0.0),
            "threads": int(it.get("threads") or 0),
            "responding": bool(it.get("responding", True)),
        }
        wt = str(it.get("windowTitle") or "").strip()
        if wt:
            rec["windowTitle"] = wt[:80]
        if include_cmdline and cl:
            rec["cmdline"] = _redact_cmdline(cl)
        filtered.append((rec, cl))

    # Duplicate script/app & not-responding diagnostics
    duplicates: List[Dict[str, Any]] = []
    not_responding: List[Dict[str, Any]] = []
    if detect_duplicates:
        by_sig: Dict[str, List[int]] = {}
        for rec, cl in filtered:
            if not rec["responding"]:
                not_responding.append({"pid": rec["pid"], "name": rec["name"], "windowTitle": rec.get("windowTitle", "")})
            if rec["name"].lower() in ("python.exe", "pythonw.exe", "node.exe", "electron.exe") and cl:
                sig = f"{rec['name'].lower()}|{_redact_cmdline(cl, max_len=2048)}"
                by_sig.setdefault(sig, []).append(rec["pid"])
        for sig, pids in by_sig.items():
            if len(pids) > 1:
                duplicates.append({"count": len(pids), "pids": pids[:10], "signature": sig[:220]})

    key_fn = {
        "ram": lambda pair: pair[0]["ramMb"],
        "cpu": lambda pair: pair[0]["cpuSec"],
        "name": lambda pair: pair[0]["name"].lower(),
        "pid": lambda pair: pair[0]["pid"],
    }[sort_key]
    filtered.sort(key=key_fn, reverse=(sort_key in ("ram", "cpu")))
    total_ram = round(sum(pair[0]["ramMb"] for pair in filtered), 1)

    out: Dict[str, Any] = {
        "ok": True,
        "totalSystemProcesses": int(raw.get("totalCount") or 0),
        "matchedCount": len(filtered),
        "matchedRamMb": total_ram,
        "processes": [pair[0] for pair in filtered[:lim]],
    }
    if want_port > 0:
        out["port"] = want_port
        out["portOwnerPid"] = port_pid or None
    if detect_duplicates:
        out["notResponding"] = not_responding[:10]
        out["duplicates"] = duplicates[:10]
    return out


# ---------------------------------------------------------------------------
# 12. win_events (read-only Windows Event Log errors & warnings)
# ---------------------------------------------------------------------------

def win_events(
    log_name: str = "Application",
    minutes: int = 60,
    level: str = "error",
    source: str = "",
    limit: int = 20,
) -> Dict[str, Any]:
    """Read recent Windows Event Log entries safely (read-only)."""
    ln = str(log_name or "Application").strip()
    if ln.lower() not in ("application", "system", "setup"):
        ln = "Application"
    mins = max(1, min(10080, int(minutes or 60)))
    lim = max(1, min(50, int(limit or 20)))
    lvl_map = {"critical": "@(1)", "error": "@(1,2)", "warning": "@(1,2,3)", "all": "@(1,2,3,4)"}
    lvl_ps = lvl_map.get(str(level or "error").strip().lower(), "@(1,2)")
    src_lit = _ps_lit(str(source or "").strip().lower())
    ps = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$since = (Get-Date).AddMinutes(-{mins})
$src = {src_lit}
$out = New-Object System.Collections.Generic.List[object]
$events = Get-WinEvent -FilterHashtable @{{ LogName = '{ln}'; Level = {lvl_ps}; StartTime = $since }} -ErrorAction SilentlyContinue
foreach ($e in $events) {{
  $prov = [string]$e.ProviderName
  if ($src -ne '' -and (-not $prov.ToLower().Contains($src))) {{ continue }}
  $msg = (([string]$e.Message) -replace '[\x00-\x1f\x7f]+', ' ').Trim()
  if ($msg.Length -gt 240) {{ $msg = $msg.Substring(0, 240) }}
  $out.Add([pscustomobject]@{{
    time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
    level = [string]$e.LevelDisplayName
    id = [int]$e.Id
    source = $prov
    message = $msg
  }})
  if ($out.Count -ge {lim}) {{ break }}
}}
@{{ ok = $true; logName = '{ln}'; minutes = {mins}; count = $out.Count; events = $out }} | ConvertTo-Json -Compress -Depth 4
"""
    try:
        raw = _run_ps_json(ps, timeout=15.0)
    except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError) as exc:
        return {"ok": False, "error": f"Failed to read Windows Event Log: {exc}"}
    if not isinstance(raw, dict):
        return {"ok": False, "error": "Failed to read Windows Event Log"}
    evs = raw.get("events")
    if isinstance(evs, dict):
        raw["events"] = [evs]
    elif evs is None:
        raw["events"] = []
    return raw


# ---------------------------------------------------------------------------
# 13. net_diag (1-call network, DNS, VPN, gateway, reachability & port scan)
# ---------------------------------------------------------------------------

def net_diag(host: str = "", port: int = 0, include_ports: bool = True) -> Dict[str, Any]:
    """One-call read-only network diagnostics (IPs, gateway, VPN adapters, DNS, TCP check, listening ports)."""
    import socket

    target = str(host or "").strip()
    check_port = int(port or 0)
    ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -ne '127.0.0.1' -and $_.PrefixOrigin -ne 'WellKnown' } | ForEach-Object {
  [pscustomobject]@{ iface = [string]$_.InterfaceAlias; ip = [string]$_.IPAddress; prefix = [int]$_.PrefixLength }
})
$gw = @(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 3 | ForEach-Object {
  [pscustomobject]@{ iface = [string]$_.InterfaceAlias; nextHop = [string]$_.NextHop; metric = [int]$_.RouteMetric }
})
$vpn = @(Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' -and ($_.Name -match 'VPN|WireGuard|Tailscale|ZeroTier|TAP|TUN|WARP|Radmin|Hamachi|Clash|sing-box' -or $_.InterfaceDescription -match 'VPN|WireGuard|TAP|TUN|Tailscale|ZeroTier|Wintun') } | ForEach-Object {
  [pscustomobject]@{ name = [string]$_.Name; desc = ([string]$_.InterfaceDescription -replace '[\x00-\x1f\x7f]+', ' ') }
})
$dns = @(Get-DnsClientServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.ServerAddresses.Count -gt 0 } | Select-Object -First 4 | ForEach-Object {
  [pscustomobject]@{ iface = [string]$_.InterfaceAlias; servers = @($_.ServerAddresses | Select-Object -First 3) }
})
$ports = @()
$totalPorts = 0
if (""" + ("$true" if include_ports else "$false") + r""") {
  $pMap = @{}
  Get-Process | ForEach-Object { $pMap[[int]$_.Id] = [string]$_.Name }
  $seenPorts = @{}
  $allPorts = New-Object System.Collections.Generic.List[object]
  Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Sort-Object LocalPort, LocalAddress, OwningProcess | ForEach-Object {
    $k = "$($_.LocalPort)|$($_.LocalAddress)|$($_.OwningProcess)"
    if (-not $seenPorts.ContainsKey($k)) {
      $seenPorts[$k] = $true
      $allPorts.Add([pscustomobject]@{ port = [int]$_.LocalPort; addr = [string]$_.LocalAddress; pid = [int]$_.OwningProcess; proc = $pMap[[int]$_.OwningProcess] })
    }
  }
  $totalPorts = $allPorts.Count
  $ports = @($allPorts | Select-Object -First 40)
}
@{ ips = $ips; gateways = $gw; vpnAdapters = $vpn; dns = $dns; totalListeningPorts = $totalPorts; listeningPorts = $ports } | ConvertTo-Json -Compress -Depth 4
"""
    try:
        info = _run_ps_json(ps, timeout=12.0)
    except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError) as exc:
        return {"ok": False, "error": f"Network diagnostics failed: {exc}"}
    if not isinstance(info, dict):
        info = {}
    for k in ("ips", "gateways", "vpnAdapters", "dns", "listeningPorts"):
        v = info.get(k)
        if isinstance(v, dict):
            info[k] = [v]
        elif v is None:
            info[k] = []

    proxy_set = {
        k: True
        for k, v in os.environ.items()
        if k.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY") and v
    }
    dns_probe_host = target or "github.com"
    dns_res: Dict[str, Any] = {"host": dns_probe_host}
    t0 = time.monotonic()
    try:
        resolved = socket.gethostbyname_ex(dns_probe_host)[2]
        dns_res.update({"ok": True, "ips": resolved[:4], "ms": int((time.monotonic() - t0) * 1000)})
    except Exception as exc:
        dns_res.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    tcp_check: Optional[Dict[str, Any]] = None
    if target and check_port > 0:
        t1 = time.monotonic()
        try:
            with socket.create_connection((target, check_port), timeout=4.0):
                tcp_check = {"host": target, "port": check_port, "ok": True, "ms": int((time.monotonic() - t1) * 1000)}
        except Exception as exc:
            tcp_check = {"host": target, "port": check_port, "ok": False, "error": f"{type(exc).__name__}: {exc}"}

    return {
        "ok": True,
        **info,
        "proxyEnvSet": proxy_set,
        "dnsCheck": dns_res,
        **({"tcpCheck": tcp_check} if tcp_check is not None else {}),
    }


# ---------------------------------------------------------------------------
# 14. log_watch (tail or wait until pattern matches in a log file)
# ---------------------------------------------------------------------------

def log_watch(
    path: str,
    pattern: str = "",
    tail_lines: int = 40,
    timeout_seconds: float = 0.0,
    regex: bool = False,
) -> Dict[str, Any]:
    """Read tail of a log file, or wait locally until a substring/regex matches (no agent polling)."""
    fp = Path(str(path or "")).expanduser()
    if not fp.is_file():
        return {"ok": False, "error": f"Log file not found: {fp}"}
    tl = max(1, min(200, int(tail_lines or 40)))
    pat = str(pattern or "")
    timeout_s = max(0.0, min(120.0, float(timeout_seconds or 0.0)))

    def _read_tail() -> List[str]:
        with open(fp, "rb") as f:
            f.seek(0, os.SEEK_END)
            sz = f.tell()
            chunk = min(sz, 128 * 1024)
            f.seek(max(0, sz - chunk))
            data = f.read().decode("utf-8", errors="replace")
        return data.splitlines()[-tl:]

    try:
        compiled = re.compile(pat, re.I) if (pat and regex) else None
    except re.error as exc:
        return {"ok": False, "error": f"Invalid regex pattern: {exc}"}

    def _matches(line: str) -> bool:
        if not pat:
            return False
        if compiled is not None:
            return bool(compiled.search(line))
        return pat.lower() in line.lower()

    if not pat or timeout_s <= 0.0:
        lines = _read_tail()
        hits = [ln[:240] for ln in lines if _matches(ln)] if pat else []
        return {
            "ok": True,
            "path": str(fp),
            "sizeBytes": fp.stat().st_size,
            "matched": bool(hits) if pat else False,
            "matches": hits[-20:],
            "tail": [ln[:240] for ln in lines],
        }

    # Watch appended bytes until match or timeout (complete lines only, flush on timeout)
    start = time.monotonic()
    previous = fp.stat()
    pos = previous.st_size
    pending = b""
    while time.monotonic() - start < timeout_s:
        try:
            current = fp.stat()
            cur_sz = current.st_size
            if not os.path.samestat(previous, current) or cur_sz < pos:
                pos = 0
                pending = b""
            previous = current
            if cur_sz > pos:
                with open(fp, "rb") as f:
                    f.seek(pos)
                    new_data = f.read(min(cur_sz - pos, 256 * 1024))
                    pos = f.tell()
                chunk = pending + new_data
                if b"\n" in chunk:
                    complete, pending = chunk.rsplit(b"\n", 1)
                    pending = pending[-262144:]
                    for ln in complete.decode("utf-8", errors="replace").splitlines():
                        if _matches(ln):
                            return {
                                "ok": True,
                                "path": str(fp),
                                "matched": True,
                                "elapsedS": round(time.monotonic() - start, 2),
                                "matchLine": ln[:300],
                                "tail": [x[:240] for x in _read_tail()[-15:]],
                            }
                else:
                    pending = chunk[-262144:]
        except OSError:
            pass
        time.sleep(0.35)
    if pending:
        ln = pending.decode("utf-8", errors="replace").rstrip("\r\n")
        if _matches(ln):
            return {
                "ok": True,
                "path": str(fp),
                "matched": True,
                "elapsedS": round(time.monotonic() - start, 2),
                "matchLine": ln[:300],
                "tail": [x[:240] for x in _read_tail()[-15:]],
            }
    return {
        "ok": True,
        "path": str(fp),
        "matched": False,
        "timedOut": True,
        "elapsedS": round(time.monotonic() - start, 2),
        "tail": [x[:240] for x in _read_tail()[-15:]],
    }


# ---------------------------------------------------------------------------
# 15. clipboard_history (local ring buffer, skips obvious secrets)
# ---------------------------------------------------------------------------

class ClipboardHistoryStore:
    def __init__(self, path: Path, max_items: int = 20) -> None:
        self.path = Path(path)
        self.max_items = max_items
        self._lock = threading.RLock()

    def _load(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
            return list(raw) if isinstance(raw, list) else []
        except Exception:
            return []

    def _save(self, items: List[Dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
            last_err: Exception | None = None
            for attempt in range(4):
                try:
                    os.replace(tmp, self.path)
                    last_err = None
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(0.02 * (attempt + 1))
            if last_err is not None:
                raise last_err
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _is_sensitive(text: str) -> bool:
        return bool(
            re.search(
                r"(?i)(?:"
                r"\b(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-|AKIA)[A-Za-z0-9_-]{12,}"
                r"|AIza[0-9A-Za-z_-]{20,}"
                r"|Bearer\s+\S+"
                r"|-----BEGIN\s+[A-Z0-9 ]*PRIVATE\s+KEY-----"
                r"|://[^/\s:@]+:[^/\s@]+@"
                r"|(?:password|token|secret|api[_-]?key)\s*[:=]\s*\S+"
                r")",
                text,
            )
        )

    def record(self, text: str) -> bool:
        clean = str(text or "")
        if not clean.strip() or self._is_sensitive(clean):
            return False
        with self._lock:
            items = [it for it in self._load() if it.get("text") != clean]
            items.insert(0, {"ts": int(time.time()), "len": len(clean), "text": clean[:4000]})
            self._save(items[: self.max_items])
        return True

    def handle(
        self,
        action: str = "list",
        index: int = 0,
        query: str = "",
        clipboard_get_fn: Optional[Callable[[], str]] = None,
        clipboard_set_fn: Optional[Callable[[str], Any]] = None,
    ) -> Dict[str, Any]:
        act = str(action or "list").strip().lower()
        if act == "capture":
            if clipboard_get_fn is None:
                return {"ok": False, "error": "Clipboard getter unavailable"}
            cur = clipboard_get_fn()
            saved = self.record(cur)
            return {"ok": True, "captured": saved, "skippedSensitive": bool(cur.strip() and not saved), "length": len(cur)}
        with self._lock:
            items = self._load()
            if act == "clear":
                self._save([])
                return {"ok": True, "cleared": True}
            if act == "search":
                q = str(query or "").strip().lower()
                hits = [{"index": i, "ts": it["ts"], "len": it["len"], "preview": it["text"][:160]}
                        for i, it in enumerate(items) if not q or q in it.get("text", "").lower()]
                return {"ok": True, "count": len(hits), "items": hits}
            if act in ("get", "restore"):
                idx = int(index or 0)
                if idx < 0 or idx >= len(items):
                    return {"ok": False, "error": f"Index {idx} out of range (0..{max(0, len(items) - 1)})"}
                val = str(items[idx].get("text") or "")
                if act == "restore" and clipboard_set_fn is not None:
                    result = clipboard_set_fn(val)
                    if result is False or (isinstance(result, dict) and not result.get("ok")):
                        return {"ok": False, "error": "Clipboard write failed"}
                    return {"ok": True, "restored": True, "index": idx, "length": len(val), "preview": val[:160]}
                return {"ok": True, "index": idx, "ts": items[idx]["ts"], "text": val}
            return {
                "ok": True,
                "count": len(items),
                "items": [{"index": i, "ts": it["ts"], "len": it["len"], "preview": it["text"][:160]} for i, it in enumerate(items)],
            }


# ---------------------------------------------------------------------------
# 16. power_ctl (power plan, display info, brightness, keep-awake)
# ---------------------------------------------------------------------------

_POWER_PLANS = {
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
}
_KEEP_AWAKE_STATE: Dict[str, Any] = {
    "active": False,
    "until": 0.0,
    "display": False,
    "lock": threading.Lock(),
    "wake": threading.Event(),
    "thread": None,
}


def _keep_awake_apply(on: bool, display: bool = False) -> None:
    if os.name != "nt" or _KERNEL32_WIN is None:
        return
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    ES_DISPLAY_REQUIRED = 0x00000002
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0) | (ES_DISPLAY_REQUIRED if (on and display) else 0)
    _KERNEL32_WIN.SetThreadExecutionState(wintypes.DWORD(flags))


def _keep_awake_worker() -> None:
    """Dedicated single thread owning SetThreadExecutionState (per-thread Win32 API)."""
    applied = (False, False)
    while True:
        with _KEEP_AWAKE_STATE["lock"]:
            active = bool(_KEEP_AWAKE_STATE["active"])
            until = float(_KEEP_AWAKE_STATE["until"])
            disp = bool(_KEEP_AWAKE_STATE["display"])
            if active and until > 0 and time.time() >= until:
                _KEEP_AWAKE_STATE["active"] = False
                _KEEP_AWAKE_STATE["until"] = 0.0
                active = False
                disp = False
                until = 0.0
            desired = (active, disp)
            wait_s: Optional[float] = max(0.05, until - time.time()) if (active and until > 0) else None
        if desired != applied:
            try:
                _keep_awake_apply(desired[0], display=desired[1])
                applied = desired
            except Exception:
                pass
        _KEEP_AWAKE_STATE["wake"].wait(timeout=wait_s)
        _KEEP_AWAKE_STATE["wake"].clear()


def _ensure_keep_awake_thread() -> None:
    with _KEEP_AWAKE_STATE["lock"]:
        t = _KEEP_AWAKE_STATE["thread"]
        if t is None or not t.is_alive():
            t = threading.Thread(target=_keep_awake_worker, name="agy-keep-awake", daemon=True)
            _KEEP_AWAKE_STATE["thread"] = t
            t.start()


def power_ctl(
    action: str = "status",
    plan: str = "",
    brightness: int = -1,
    minutes: int = 0,
    keep_display: bool = False,
) -> Dict[str, Any]:
    """Read/control Windows power plan, display resolution/refresh, brightness, and keep-awake."""
    act = str(action or "status").strip().lower()
    if act == "status":
        ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ap = (powercfg /getactivescheme) -join ' '
$bat = Get-CimInstance Win32_Battery | Select-Object -First 1 EstimatedChargeRemaining, BatteryStatus
$mon = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  [pscustomobject]@{ name = ([string]$_.Name -replace '[\x00-\x1f\x7f]+', ' '); w = [int]$_.CurrentHorizontalResolution; h = [int]$_.CurrentVerticalResolution; hz = [int]$_.CurrentRefreshRate }
})
$br = Get-CimInstance -Namespace root\WMI -ClassName WmiMonitorBrightness | Select-Object -First 1 CurrentBrightness
@{ activeScheme = ([string]$ap).Trim(); battery = if ($bat) { @{ percent = [int]$bat.EstimatedChargeRemaining; status = [int]$bat.BatteryStatus } } else { $null }; brightness = if ($br) { [int]$br.CurrentBrightness } else { $null }; displays = $mon } | ConvertTo-Json -Compress -Depth 4
"""
        try:
            info = _run_ps_json(ps, timeout=10.0)
        except (subprocess.TimeoutExpired, OSError, RuntimeError, ValueError) as exc:
            return {"ok": False, "error": f"Power status query failed: {exc}"}
        if not isinstance(info, dict):
            info = {}
        raw_scheme = str(info.get("activeScheme") or "")
        m_guid = re.search(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", raw_scheme)
        if m_guid:
            guid = m_guid.group(0).lower()
            plan_key = next((k for k, v in _POWER_PLANS.items() if v.lower() == guid), "custom")
            plan_labels = {
                "balanced": "Balanced",
                "high": "High performance",
                "saver": "Power saver",
                "custom": "Custom",
            }
            info["schemeGuid"] = guid
            info["planKey"] = plan_key
            info["activeScheme"] = f"{plan_labels[plan_key]} ({guid})"
        with _KEEP_AWAKE_STATE["lock"]:
            rem = max(0, int(_KEEP_AWAKE_STATE["until"] - time.time())) if _KEEP_AWAKE_STATE["active"] and _KEEP_AWAKE_STATE["until"] > 0 else 0
            ka = bool(_KEEP_AWAKE_STATE["active"])
        return {"ok": True, "keepAwake": ka, "keepAwakeRemainingSec": rem, **info}

    if act == "set_plan":
        key = str(plan or "").strip().lower()
        guid = _POWER_PLANS.get(key)
        if not guid:
            return {"ok": False, "error": "plan must be one of: balanced, high, saver"}
        proc = subprocess.run(
            ["powercfg", "/setactive", guid],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return {"ok": proc.returncode == 0, "plan": key, "stderr": (proc.stderr or "").strip()[:200]}

    if act == "keep_awake_on":
        _ensure_keep_awake_thread()
        mins = max(0, min(720, int(minutes or 0)))
        with _KEEP_AWAKE_STATE["lock"]:
            _KEEP_AWAKE_STATE["active"] = True
            _KEEP_AWAKE_STATE["display"] = bool(keep_display)
            _KEEP_AWAKE_STATE["until"] = (time.time() + mins * 60) if mins > 0 else 0.0
        _KEEP_AWAKE_STATE["wake"].set()
        return {"ok": True, "keepAwake": True, "minutes": mins, "keepDisplay": bool(keep_display)}

    if act == "keep_awake_off":
        _ensure_keep_awake_thread()
        with _KEEP_AWAKE_STATE["lock"]:
            _KEEP_AWAKE_STATE["active"] = False
            _KEEP_AWAKE_STATE["display"] = False
            _KEEP_AWAKE_STATE["until"] = 0.0
        _KEEP_AWAKE_STATE["wake"].set()
        return {"ok": True, "keepAwake": False}

    if act == "set_brightness":
        val = int(brightness)
        if not (0 <= val <= 100):
            return {"ok": False, "error": "brightness must be 0..100"}
        ps = rf"""
$m = Get-WmiObject -Namespace root\WMI -Class WmiMonitorBrightnessMethods -ErrorAction Stop
$m.WmiSetBrightness(1, {val}) | Out-Null
@{{ ok = $true; brightness = {val} }} | ConvertTo-Json -Compress
"""
        try:
            return _run_ps_json(ps, timeout=8.0)
        except Exception as exc:
            return {"ok": False, "error": f"Brightness control unavailable on this display: {exc}"}

    return {"ok": False, "error": f"Unknown power_ctl action: {act}"}
