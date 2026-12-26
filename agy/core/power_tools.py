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
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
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


def _ps_lit(value: str) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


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
    img = ImageGrab.grab(bbox=bbox, all_screens=False).convert("L")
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
        ImageGrab.grab(bbox=bbox, all_screens=False).save(str(tmp_path), "PNG")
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
    if ($stream) {{ $stream.Dispose() }}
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
            script = f"Stop-Process -Id {p} -Force -ErrorAction SilentlyContinue; @{{ ok = $true; stoppedPid = {p} }} | ConvertTo-Json -Compress"
            return _run_ps_json(script, timeout=8.0)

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
                try:
                    from core.ssl_utils import get_ssl_context

                    with urllib.request.urlopen(url.strip(), timeout=3, context=get_ssl_context()) as resp:
                        out["http"] = {"ok": 200 <= resp.status < 400, "status": int(resp.status)}
                except Exception as exc:
                    out["http"] = {"ok": False, "error": str(exc)[:180]}
            return out

        if act == "wait_health":
            if not url.strip():
                return {"ok": False, "error": "url is required"}
            to_s = max(1.0, min(120.0, float(timeout_seconds)))
            t0 = time.monotonic()
            last_err = ""
            while (time.monotonic() - t0) < to_s:
                try:
                    from core.ssl_utils import get_ssl_context

                    with urllib.request.urlopen(url.strip(), timeout=2, context=get_ssl_context()) as resp:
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
            raw_lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
            return {"ok": True, "path": str(fp), "totalLines": len(raw_lines), "lines": raw_lines[-n:]}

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
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def system_diag(include_ports: bool = True, top_n: int = 8) -> Dict[str, Any]:
    """One-shot PC diagnostics: RAM, CPU, GPU, disks, top processes, and listening TCP ports."""
    mem = _MEMORYSTATUSEX()
    mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))

    disks = []
    for letter in "CDEFGH":
        root = f"{letter}:\\"
        if os.path.exists(root):
            try:
                du = shutil.disk_usage(root)
                disks.append({
                    "drive": root,
                    "freeGB": round(du.free / (1024 ** 3), 1),
                    "totalGB": round(du.total / (1024 ** 3), 1),
                })
            except Exception:
                pass

    gpu = None
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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
                capture_output=True, text=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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
                        if (port, pid_val) not in seen and port in (80, 443, 3000, 5037, 5173, 7799, 8000, 8080, 8765):
                            seen.add((port, pid_val))
                            ports.append({"port": port, "pid": pid_val, "addr": cols[1]})
                    except Exception:
                        pass
            ports.sort(key=lambda x: x["port"])
        except Exception:
            pass

    return {
        "ok": True,
        "cpuCores": os.cpu_count() or 0,
        "cpuLoadPct": cpu_pct,
        "ram": {
            "usedPct": int(mem.dwMemoryLoad),
            "totalGB": round(mem.ullTotalPhys / (1024 ** 3), 2),
            "freeGB": round(mem.ullAvailPhys / (1024 ** 3), 2),
        },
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
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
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
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def _save(self, data: Dict[str, Dict[str, Any]]) -> None:
        import secrets
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tid = threading.get_ident()
        tmp = self.path.with_suffix(f"{self.path.suffix}.{os.getpid()}.{tid}.{secrets.token_hex(4)}.tmp")
        encoded = json.dumps(data, ensure_ascii=False, indent=2)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(encoded)
            f.flush()
            os.fsync(f.fileno())
        last_err: Exception | None = None
        for attempt in range(5):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.02 * (attempt + 1))
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        if last_err is not None:
            raise last_err

    def handle(self, action: str = "list", key: str = "", value: str = "", tags: str = "", query: str = "") -> Dict[str, Any]:
        act = (action or "list").strip().lower()
        k = key.strip()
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
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w, h = rect.right - rect.left, rect.bottom - rect.top
            if w > 80 and h > 60:
                res.append({"hwnd": int(hwnd), "title": buf.value[:100], "x": int(rect.left), "y": int(rect.top), "w": int(w), "h": int(h)})
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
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
        act = (action or "list").strip().lower()
        with self._lock:
            self.root_dir.mkdir(parents=True, exist_ok=True)
            if act == "list":
                items = sorted([p.name for p in self.root_dir.iterdir() if p.is_dir()])
                return {"ok": True, "checkpoints": items}
            if act == "delete":
                sn, d = self._cp_dir(name)
                if d.exists():
                    shutil.rmtree(d)
                    return {"ok": True, "deleted": True, "name": sn}
                return {"ok": True, "deleted": False, "name": sn}
            if act == "save":
                sn, d = self._cp_dir(name)
                if d.exists():
                    shutil.rmtree(d)
                d.mkdir(parents=True, exist_ok=True)
                files_meta: List[Dict[str, str]] = []
                for idx, raw_p in enumerate(paths or []):
                    fp = Path(raw_p).expanduser()
                    if fp.is_file() and fp.stat().st_size <= 5 * 1024 * 1024:
                        bak = d / f"file_{idx}_{fp.name}"
                        shutil.copy2(fp, bak)
                        files_meta.append({"orig": str(fp.resolve()), "backup": bak.name})
                meta = {
                    "name": sn,
                    "createdAt": int(time.time()),
                    "windows": self._snapshot_windows() if include_windows else [],
                    "clipboard": (clipboard_get_fn() if (include_clipboard and clipboard_get_fn) else None),
                    "files": files_meta,
                }
                (d / "checkpoint.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                return {"ok": True, "name": sn, "windows": len(meta["windows"]), "files": len(files_meta), "clipboardSaved": meta["clipboard"] is not None}
            if act == "restore":
                sn, d = self._cp_dir(name)
                mf = d / "checkpoint.json"
                if not mf.exists():
                    return {"ok": False, "error": f"Checkpoint not found: {sn}"}
                meta = json.loads(mf.read_text(encoding="utf-8"))
                restored_files = 0
                for fm in meta.get("files") or []:
                    bak = (d / str(fm.get("backup") or "")).resolve()
                    if bak.is_relative_to(d) and bak.is_file():
                        orig_p = Path(fm["orig"])
                        orig_p.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(bak, orig_p)
                        restored_files += 1
                restored_wins = 0
                user32 = ctypes.windll.user32
                for w in meta.get("windows") or []:
                    hwnd = int(w.get("hwnd") or 0)
                    if hwnd and user32.IsWindow(hwnd):
                        user32.MoveWindow(hwnd, int(w["x"]), int(w["y"]), int(w["w"]), int(w["h"]), True)
                        restored_wins += 1
                clip_restored = False
                if meta.get("clipboard") is not None and clipboard_set_fn is not None:
                    clipboard_set_fn(str(meta["clipboard"]))
                    clip_restored = True
                return {"ok": True, "name": sn, "restoredFiles": restored_files, "restoredWindows": restored_wins, "restoredClipboard": clip_restored}
            return {"ok": False, "error": f"Unknown checkpoint action: {act}"}
