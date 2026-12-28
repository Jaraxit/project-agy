"""Persistent low-latency Windows UI Automation context reader for AgyDive.

Runs a single background PowerShell STA worker (loading UIAutomationClient once)
and answers compact JSON queries over stdin/stdout in ~10-40 ms without spawning
a new process per turn. Gracefully returns None on non-Windows hosts, timeouts,
password fields, or apps without UIA text support.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Any

# Hard safety caps so prompts stay fast and never bloat LLM context.
DEFAULT_MAX_TEXT_CHARS = 400
DEFAULT_MAX_RUNS_CHARS = 280
DEFAULT_MAX_TOGGLES = 8
DEFAULT_QUERY_TIMEOUT_S = 0.35
DEFAULT_FIRST_QUERY_TIMEOUT_S = 3.0
DEFAULT_COOLDOWN_S = 6.0

_PS_WORKER = r'''
$ErrorActionPreference = 'SilentlyContinue'
[Console]::InputEncoding  = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes

$win32Def = @"
using System;
using System.Runtime.InteropServices;
public static class AgyUiaWake {
    [DllImport("user32.dll", CharSet = CharSet.Auto)]
    public static extern IntPtr SendMessageTimeout(
        IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam,
        uint fuFlags, uint uTimeout, out IntPtr lpdwResult);
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();
}
"@
Add-Type -TypeDefinition $win32Def -Language CSharp | Out-Null

$wokenHwnds = @{}
$mixedVal = [System.Windows.Automation.TextPattern]::MixedAttributeValue
$epStart  = [System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start
$epEnd    = [System.Windows.Automation.Text.TextPatternRangeEndpoint]::End
$unitChar = [System.Windows.Automation.Text.TextUnit]::Character

function NormRect($rect, [double]$sw, [double]$sh) {
    if ($rect.IsEmpty -or $sw -le 0 -or $sh -le 0) { return $null }
    $cx = [int][Math]::Round((($rect.Left + $rect.Width / 2.0) / $sw) * 1000.0)
    $cy = [int][Math]::Round((($rect.Top  + $rect.Height / 2.0) / $sh) * 1000.0)
    if ($cx -lt 0 -or $cx -gt 1000 -or $cy -lt 0 -or $cy -gt 1000) { return $null }
    return @($cx, $cy)
}

function ColorHex($val) {
    if ($null -eq $val -or $val -eq $mixedVal) { return $null }
    try {
        $c = [int]$val
        $r = ($c -band 0xFF)
        $g = (($c -shr 8) -band 0xFF)
        $b = (($c -shr 16) -band 0xFF)
        return ("#{0:x2}{1:x2}{2:x2}" -f $r, $g, $b)
    } catch {
        return $null
    }
}

function CleanText([string]$s, [int]$limit) {
    if ([string]::IsNullOrEmpty($s)) { return "" }
    $c = $s -replace "\r\n|\r|\n", "↵"
    if ($c.Length -gt $limit) { return $c.Substring(0, $limit) }
    return $c
}

function Read-Snapshot($req) {
    $sw = [double]$req.w
    $sh = [double]$req.h
    $maxText = [int]$req.maxText
    $maxRuns = [int]$req.maxRuns
    $maxToggles = [int]$req.maxToggles
    $isMinimal = [bool]$req.minimal

    $fg = [AgyUiaWake]::GetForegroundWindow()
    if ($fg -ne [IntPtr]::Zero -and -not $wokenHwnds.ContainsKey($fg.ToInt64())) {
        # Polite one-time WM_GETOBJECT wake for Chromium/Electron lazy accessibility
        $wokenHwnds[$fg.ToInt64()] = $true
        $dummy = [IntPtr]::Zero
        [AgyUiaWake]::SendMessageTimeout($fg, 0x003D, [IntPtr]::Zero, [IntPtr](-4), 2, 120, [ref]$dummy) | Out-Null
    }

    $el = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($null -eq $el) {
        return @{ ok = $false; reason = "no_focus" }
    }

    $ctName = $el.Current.ControlType.ProgrammaticName -replace "^ControlType\.", ""
    $isPwd = [bool]$el.Current.IsPassword
    $out = [ordered]@{
        ok = $true
        controlType = $ctName
        name = CleanText ([string]$el.Current.Name) 64
        automationId = CleanText ([string]$el.Current.AutomationId) 40
        isPassword = $isPwd
        rect = NormRect $el.Current.BoundingRectangle $sw $sh
    }

    $tgObj = $null
    if ($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tgObj)) {
        $out.toggle = ([System.Windows.Automation.TogglePattern]$tgObj).Current.ToggleState.ToString()
    }

    if (-not $isPwd) {
        $tpObj = $null
        if ($el.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$tpObj)) {
            $tp = [System.Windows.Automation.TextPattern]$tpObj
            $doc = $tp.DocumentRange
            $isReadOnly = $false
            $roAttr = $doc.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
            if ($roAttr -ne $mixedVal -and $null -ne $roAttr) { $isReadOnly = [bool]$roAttr }
            $out.readOnly = $isReadOnly
            # Fast bail on read-only Chromium/Electron Document nodes to prevent huge DOM IPC stalls.
            if ($ctName -eq "Document" -and $isReadOnly) {
                return $out
            }
            if ($isMinimal) {
                $docText = [string]$doc.GetText($maxText + 1)
                if ($docText.Length -gt $maxText) { $docText = $docText.Substring(0, $maxText) }
                $out.text = $docText
                return $out
            }
            $docText = [string]$doc.GetText($maxText + 1)
            $truncated = $docText.Length -gt $maxText
            if ($truncated) { $docText = $docText.Substring(0, $maxText) }
            $out.text = $docText
            $out.textTruncated = $truncated
            $out.textLen = $docText.Length

            # Selection / caret details & formatting attributes (bounded to avoid IPC stalls)
            $selArr = $tp.GetSelection()
            if ($selArr -and $selArr.Length -gt 0) {
                $sel = $selArr[0]
                $pre = $doc.Clone()
                $pre.MoveEndpointByRange($epEnd, $sel, $epStart)
                $selStart = ([string]$pre.GetText($maxText + 1)).Length
                $selTxt = [string]$sel.GetText(64)
                $selEnd = $selStart + $selTxt.Length

                $fw = $sel.GetAttributeValue([System.Windows.Automation.TextPattern]::FontWeightAttribute)
                $it = $sel.GetAttributeValue([System.Windows.Automation.TextPattern]::IsItalicAttribute)
                $fn = $sel.GetAttributeValue([System.Windows.Automation.TextPattern]::FontNameAttribute)
                $fs = $sel.GetAttributeValue([System.Windows.Automation.TextPattern]::FontSizeAttribute)
                $fc = ColorHex ($sel.GetAttributeValue([System.Windows.Automation.TextPattern]::ForegroundColorAttribute))

                $selInfo = [ordered]@{
                    start = $selStart
                    end = $selEnd
                    text = CleanText $selTxt 32
                }
                if ($fw -ne $mixedVal -and $null -ne $fw) {
                    $selInfo.bold = ([int]$fw -ge 600)
                    $selInfo.weight = [int]$fw
                } elseif ($fw -eq $mixedVal) {
                    $selInfo.bold = "mixed"
                }
                if ($it -ne $mixedVal -and $null -ne $it) {
                    $selInfo.italic = [bool]$it
                } elseif ($it -eq $mixedVal) {
                    $selInfo.italic = "mixed"
                }
                if ($fn -ne $mixedVal -and $null -ne $fn -and [string]$fn -ne "") {
                    $selInfo.font = CleanText ([string]$fn) 32
                }
                if ($fs -ne $mixedVal -and $null -ne $fs) {
                    try { $selInfo.size = [Math]::Round([double]$fs, 1) } catch {}
                }
                if ($null -ne $fc) {
                    $selInfo.color = $fc
                }
                $out.selection = $selInfo
            }

            # Detect mixed bold/italic across document; step runs only when needed!
            $docFw = $doc.GetAttributeValue([System.Windows.Automation.TextPattern]::FontWeightAttribute)
            $docIt = $doc.GetAttributeValue([System.Windows.Automation.TextPattern]::IsItalicAttribute)
            $docFn = $doc.GetAttributeValue([System.Windows.Automation.TextPattern]::FontNameAttribute)
            $docFs = $doc.GetAttributeValue([System.Windows.Automation.TextPattern]::FontSizeAttribute)

            if ($docFw -ne $mixedVal -and $null -ne $docFw) { $out.docBold = ([int]$docFw -ge 600) }
            if ($docIt -ne $mixedVal -and $null -ne $docIt) { $out.docItalic = [bool]$docIt }
            if ($docFn -ne $mixedVal -and $null -ne $docFn -and [string]$docFn -ne "") { $out.docFont = CleanText ([string]$docFn) 32 }
            if ($docFs -ne $mixedVal -and $null -ne $docFs) { try { $out.docSize = [Math]::Round([double]$docFs, 1) } catch {} }

            $shouldWalkRuns = ((-not $isReadOnly) -or $ctName -eq "Edit") -and ($docFw -eq $mixedVal -or $docIt -eq $mixedVal)
            $walkLimit = [Math]::Min($maxRuns, $docText.Length)
            if ($shouldWalkRuns -and $walkLimit -gt 0) {
                $r = $doc.Clone()
                $r.MoveEndpointByRange($epEnd, $r, $epStart)
                $runs = @()
                $curB = $null
                $curI = $null
                $curBuf = ""
                $pos = 0
                $chunkSize = 8
                while ($pos -lt $walkLimit) {
                    $step = [Math]::Min($chunkSize, $walkLimit - $pos)
                    $chunkRange = $r.Clone()
                    $moved = $chunkRange.MoveEndpointByUnit($epEnd, $unitChar, $step)
                    if ($moved -eq 0) { break }
                    if ($chunkRange.CompareEndpoints($epEnd, $doc, $epEnd) -gt 0) {
                        $chunkRange.MoveEndpointByRange($epEnd, $doc, $epEnd)
                    }
                    $cw = $chunkRange.GetAttributeValue([System.Windows.Automation.TextPattern]::FontWeightAttribute)
                    $ci = $chunkRange.GetAttributeValue([System.Windows.Automation.TextPattern]::IsItalicAttribute)
                    if ($cw -ne $mixedVal -and $ci -ne $mixedVal) {
                        $seg = [string]$chunkRange.GetText($step + 2)
                        if ([string]::IsNullOrEmpty($seg)) { break }
                        $b = $false; if ($null -ne $cw) { $b = ([int]$cw -ge 600) }
                        $itFlag = $false; if ($null -ne $ci) { $itFlag = [bool]$ci }
                        if ($null -eq $curB) {
                            $curB = $b; $curI = $itFlag; $curBuf = $seg
                        } elseif ($b -eq $curB -and $itFlag -eq $curI) {
                            $curBuf += $seg
                        } else {
                            $runs += @{ t = $curBuf; b = $curB; i = $curI }
                            $curB = $b; $curI = $itFlag; $curBuf = $seg
                        }
                        $pos += $moved
                        $r.MoveEndpointByRange($epStart, $chunkRange, $epEnd)
                        $r.MoveEndpointByRange($epEnd, $r, $epStart)
                        continue
                    }
                    # Mixed chunk: subdivide cleanly one character at a time inside this window
                    $subCount = $step
                    for ($j = 0; $j -lt $subCount -and $pos -lt $walkLimit; $j++) {
                        $moved1 = $r.MoveEndpointByUnit($epEnd, $unitChar, 1)
                        if ($moved1 -eq 0) { $pos = $walkLimit; break }
                        if ($r.CompareEndpoints($epEnd, $doc, $epEnd) -gt 0) { $pos = $walkLimit; break }
                        $ch = [string]$r.GetText(1)
                        if ([string]::IsNullOrEmpty($ch)) { $pos = $walkLimit; break }
                        $cw1 = $r.GetAttributeValue([System.Windows.Automation.TextPattern]::FontWeightAttribute)
                        $ci1 = $r.GetAttributeValue([System.Windows.Automation.TextPattern]::IsItalicAttribute)
                        $b1 = $false; if ($cw1 -ne $mixedVal -and $null -ne $cw1) { $b1 = ([int]$cw1 -ge 600) }
                        $it1 = $false; if ($ci1 -ne $mixedVal -and $null -ne $ci1) { $it1 = [bool]$ci1 }
                        if ($null -eq $curB) {
                            $curB = $b1; $curI = $it1; $curBuf = $ch
                        } elseif ($b1 -eq $curB -and $it1 -eq $curI) {
                            $curBuf += $ch
                        } else {
                            $runs += @{ t = $curBuf; b = $curB; i = $curI }
                            $curB = $b1; $curI = $it1; $curBuf = $ch
                        }
                        $pos += 1
                        $r.MoveEndpointByRange($epStart, $r, $epEnd)
                    }
                }
                if ($curBuf.Length -gt 0) {
                    $runs += @{ t = $curBuf; b = $curB; i = $curI }
                }
                $out.runs = $runs
            }
        } else {
            $vpObj = $null
            if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vpObj)) {
                $val = [string]([System.Windows.Automation.ValuePattern]$vpObj).Current.Value
                $out.value = CleanText $val $maxText
            }
            if ($isMinimal) { return $out }
        }
    }

    if ($isMinimal) { return $out }
    # Walk up to 2 ancestor containers for nearby toolbar TogglePattern / Checkbox controls
    if ($maxToggles -gt 0) {
        $toggles = @()
        $seen = @{}
        $tgCond = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::IsTogglePatternAvailableProperty, $true
        )
        $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
        $node = $el
        for ($lvl = 0; $lvl -lt 3; $lvl++) {
            $parent = $walker.GetParent($node)
            if ($null -eq $parent) { break }
            # Skip desktop root
            if ($parent.Current.ClassName -eq '#32769') { break }
            $found = $parent.FindAll([System.Windows.Automation.TreeScope]::Children, $tgCond)
            foreach ($f in $found) {
                $key = ($f.GetRuntimeId() -join '.')
                if ($seen.ContainsKey($key)) { continue }
                $seen[$key] = $true
                $tp2 = $null
                if ($f.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp2)) {
                    $st = ([System.Windows.Automation.TogglePattern]$tp2).Current.ToggleState.ToString()
                    $nm = CleanText ([string]$f.Current.Name) 28
                    $pos = NormRect $f.Current.BoundingRectangle $sw $sh
                    if ($nm -ne "" -and $null -ne $pos) {
                        $toggles += @{ name = $nm; state = $st; x = $pos[0]; y = $pos[1] }
                        if ($toggles.Count -ge $maxToggles) { break }
                    }
                }
            }
            if ($toggles.Count -ge $maxToggles) { break }
            # Also peek one level inside immediate sibling toolbars (e.g. editor wrap -> toolbar -> B/I buttons)
            $sibs = $parent.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
            $sibChecked = 0
            foreach ($sib in $sibs) {
                if ($sibChecked -ge 6 -or $toggles.Count -ge $maxToggles) { break }
                $sct = $sib.Current.ControlType.ProgrammaticName
                if ($sct -eq 'ControlType.ToolBar' -or $sct -eq 'ControlType.Group' -or $sct -eq 'ControlType.Pane') {
                    $sibChecked++
                    $inner = $sib.FindAll([System.Windows.Automation.TreeScope]::Children, $tgCond)
                    foreach ($f in $inner) {
                        $key = ($f.GetRuntimeId() -join '.')
                        if ($seen.ContainsKey($key)) { continue }
                        $seen[$key] = $true
                        $tp2 = $null
                        if ($f.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp2)) {
                            $st = ([System.Windows.Automation.TogglePattern]$tp2).Current.ToggleState.ToString()
                            $nm = CleanText ([string]$f.Current.Name) 28
                            $pos = NormRect $f.Current.BoundingRectangle $sw $sh
                            if ($nm -ne "" -and $null -ne $pos) {
                                $toggles += @{ name = $nm; state = $st; x = $pos[0]; y = $pos[1] }
                                if ($toggles.Count -ge $maxToggles) { break }
                            }
                        }
                    }
                }
            }
            if ($toggles.Count -ge $maxToggles) { break }
            $node = $parent
        }
        if ($toggles.Count -gt 0) { $out.toggles = $toggles }
    }

    # Collect up to 5 compact nearby interactive controls ONLY outside text editors (keeps prompt lean).
    if ($ctName -ne "Group" -and $ctName -ne "Edit" -and $ctName -ne "Document") {
        $maxControls = 5
        $swTimer = [System.Diagnostics.Stopwatch]::StartNew()
        $controls = @()
        $seenCtl = @{}
        $wantTypes = @{
            "Button" = $true; "Edit" = $true; "ComboBox" = $true;
            "CheckBox" = $true; "RadioButton" = $true; "TabItem" = $true;
            "MenuItem" = $true; "Hyperlink" = $true
        }
        $walker2 = [System.Windows.Automation.TreeWalker]::ControlViewWalker
        $rootNode = $null
        if ($fg -ne [IntPtr]::Zero) {
            try { $rootNode = [System.Windows.Automation.AutomationElement]::FromHandle($fg) } catch {}
        }
        if ($null -eq $rootNode) { $rootNode = $el }
        $queueCtl = New-Object System.Collections.Generic.Queue[object]
        $queueCtl.Enqueue($rootNode)
        $visited = 0
        while ($queueCtl.Count -gt 0 -and $visited -lt 32 -and $controls.Count -lt $maxControls -and $swTimer.ElapsedMilliseconds -lt 35) {
            $cur = $queueCtl.Dequeue()
            $visited++
            try {
                if ($cur.Current.IsOffscreen) { continue }
                $cct = $cur.Current.ControlType.ProgrammaticName -replace "^ControlType\.", ""
                if ($wantTypes.ContainsKey($cct)) {
                    $cname = CleanText ([string]$cur.Current.Name) 22
                    if ($cname -ne "") {
                        $cpos = NormRect $cur.Current.BoundingRectangle $sw $sh
                        if ($null -ne $cpos) {
                            $ckey = "$cct|$cname|$($cpos[0])|$($cpos[1])"
                            if (-not $seenCtl.ContainsKey($ckey)) {
                                $seenCtl[$ckey] = $true
                                $controls += @{ type = $cct; name = $cname; x = $cpos[0]; y = $cpos[1] }
                            }
                        }
                    }
                }
                if ($cct -eq "Document") { continue }
                $child = $walker2.GetFirstChild($cur)
                $cadded = 0
                while ($null -ne $child -and $cadded -lt 10 -and $swTimer.ElapsedMilliseconds -lt 35) {
                    $queueCtl.Enqueue($child)
                    $child = $walker2.GetNextSibling($child)
                    $cadded++
                }
            } catch {}
        }
        if ($controls.Count -gt 0) { $out.controls = $controls }
    }
    return $out
}

function Find-ElementByText($req) {
    $q = ([string]$req.query).Trim().ToLowerInvariant()
    if ($q -eq "") { return @{ ok = $false; found = $false; reason = "empty_query" } }
    $sw = [double]$req.w
    $sh = [double]$req.h
    $fg = [AgyUiaWake]::GetForegroundWindow()
    if ($fg -ne [IntPtr]::Zero -and -not $wokenHwnds.ContainsKey($fg.ToInt64())) {
        $wokenHwnds[$fg.ToInt64()] = $true
        $dummy = [IntPtr]::Zero
        [AgyUiaWake]::SendMessageTimeout($fg, 0x003D, [IntPtr]::Zero, [IntPtr](-4), 2, 120, [ref]$dummy) | Out-Null
    }
    $root = $null
    if ($fg -ne [IntPtr]::Zero) {
        try { $root = [System.Windows.Automation.AutomationElement]::FromHandle($fg) } catch {}
    }
    if ($null -eq $root) { $root = [System.Windows.Automation.AutomationElement]::FocusedElement }
    if ($null -eq $root) { return @{ ok = $true; found = $false } }
    $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
    $queue = New-Object System.Collections.Generic.Queue[object]
    $queue.Enqueue($root)
    $swTimer = [System.Diagnostics.Stopwatch]::StartNew()
    $visited = 0
    $best = $null
    while ($queue.Count -gt 0 -and $visited -lt 140 -and $swTimer.ElapsedMilliseconds -lt 180) {
        $cur = $queue.Dequeue()
        $visited++
        try {
            if ($cur.Current.IsOffscreen -or $cur.Current.IsPassword) { continue }
            $nm = [string]$cur.Current.Name
            if ($nm -ne "" -and $nm.ToLowerInvariant().Contains($q)) {
                $rect = $cur.Current.BoundingRectangle
                if (-not $rect.IsEmpty -and $rect.Width -gt 2 -and $rect.Height -gt 2) {
                    $cx = [int][Math]::Round($rect.Left + $rect.Width / 2.0)
                    $cy = [int][Math]::Round($rect.Top + $rect.Height / 2.0)
                    $cct = $cur.Current.ControlType.ProgrammaticName -replace "^ControlType\.", ""
                    $isInteractive = @("Button","Hyperlink","MenuItem","TabItem","ListItem","CheckBox","RadioButton","Edit","ComboBox") -contains $cct
                    $hit = @{ ok = $true; found = $true; source = "uia"; name = (CleanText $nm 48); controlType = $cct; px = $cx; py = $cy; nx = [int][Math]::Round($cx * 1000.0 / [Math]::Max(1.0, $sw)); ny = [int][Math]::Round($cy * 1000.0 / [Math]::Max(1.0, $sh)) }
                    if ($isInteractive -or $nm.Trim().ToLowerInvariant() -eq $q) { return $hit }
                    if ($null -eq $best) { $best = $hit }
                }
            }
            $child = $walker.GetFirstChild($cur)
            $cadded = 0
            while ($null -ne $child -and $cadded -lt 25 -and $swTimer.ElapsedMilliseconds -lt 180) {
                $queue.Enqueue($child)
                $child = $walker.GetNextSibling($child)
                $cadded++
            }
        } catch {}
    }
    if ($null -ne $best) { return $best }
    return @{ ok = $true; found = $false; visited = $visited }
}

$script:ocrEngine = $null
$script:ocrAsTask = $null
function Ensure-Ocr {
    if ($null -ne $script:ocrEngine) { return $true }
    try {
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        [void][Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
        [void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
        [void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
        $script:ocrAsTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
        })[0]
        $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if (-not $eng) {
            $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
            if ($langs.Count -gt 0) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0]) }
        }
        $script:ocrEngine = $eng
        return ($null -ne $script:ocrEngine)
    } catch { return $false }
}
function Await-Ocr($op, $type) {
    $t = $script:ocrAsTask.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait() | Out-Null
    return $t.Result
}
function Ocr-FindText($req) {
    $q = ([string]$req.query).Trim().ToLowerInvariant()
    $path = [string]$req.path
    $ox = [int]$req.ox
    $oy = [int]$req.oy
    $sw = [double]$req.w
    $sh = [double]$req.h
    if ($q -eq "" -or $path -eq "") { return @{ ok = $false; found = $false; error = "bad_args" } }
    if (-not (Ensure-Ocr)) { return @{ ok = $false; found = $false; error = "ocr_unavailable" } }
    $stream = $null
    try {
        $file = Await-Ocr ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
        $stream = Await-Ocr ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await-Ocr ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await-Ocr ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await-Ocr ($script:ocrEngine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $qWords = @($q -split '\s+' | Where-Object { $_ -ne "" })
        foreach ($ln in $res.Lines) {
            $lt = [string]$ln.Text
            $ll = $lt.ToLowerInvariant()
            if ($ll.Contains($q)) {
                $minX = 999999; $minY = 999999; $maxX = 0; $maxY = 0
                $words = @($ln.Words)
                # Narrow bounding box to matching word slice when line has extra text.
                $matchedWords = @()
                if ($words.Count -gt 0 -and $qWords.Count -gt 0) {
                    for ($i = 0; $i -le ($words.Count - $qWords.Count); $i++) {
                        $sliceText = (($words[$i..($i + $qWords.Count - 1)] | ForEach-Object { $_.Text }) -join ' ').ToLowerInvariant()
                        if ($sliceText.Contains($q)) {
                            $matchedWords = $words[$i..($i + $qWords.Count - 1)]
                            break
                        }
                    }
                }
                $useWords = if ($matchedWords.Count -gt 0) { $matchedWords } else { $words }
                foreach ($w in $useWords) {
                    $b = $w.BoundingRect
                    if ($b.X -lt $minX) { $minX = $b.X }
                    if ($b.Y -lt $minY) { $minY = $b.Y }
                    if (($b.X + $b.Width) -gt $maxX) { $maxX = $b.X + $b.Width }
                    if (($b.Y + $b.Height) -gt $maxY) { $maxY = $b.Y + $b.Height }
                }
                if ($maxX -gt $minX -and $maxY -gt $minY) {
                    $cx = [int][Math]::Round((($minX + $maxX) / 2.0) + $ox)
                    $cy = [int][Math]::Round((($minY + $maxY) / 2.0) + $oy)
                    return @{ ok = $true; found = $true; source = "ocr"; name = (CleanText $lt 48); px = $cx; py = $cy; nx = [int][Math]::Round($cx * 1000.0 / [Math]::Max(1.0, $sw)); ny = [int][Math]::Round($cy * 1000.0 / [Math]::Max(1.0, $sh)) }
                }
            }
        }
        return @{ ok = $true; found = $false; source = "ocr" }
    } catch {
        return @{ ok = $false; found = $false; error = ($_.Exception.Message -replace "\r|\n", " ") }
    } finally {
        if ($stream) { $stream.Dispose() }
    }
}

[Console]::Out.WriteLine('{"ready":true}')
[Console]::Out.Flush()

while ($null -ne ($line = [Console]::In.ReadLine())) {
    $line = $line.Trim()
    if ($line -eq "") { continue }
    $reqId = $null
    try {
        $req = $line | ConvertFrom-Json
        $reqId = $req.id
        if ($req.cmd -eq "quit") { break }
        if ($req.cmd -eq "find_element") {
            $res = Find-ElementByText $req
        } elseif ($req.cmd -eq "ocr_find") {
            $res = Ocr-FindText $req
        } else {
            $res = Read-Snapshot $req
        }
        if ($null -ne $reqId) { $res.id = $reqId }
        [Console]::Out.WriteLine(($res | ConvertTo-Json -Compress -Depth 6))
    } catch {
        $msg = ($_.Exception.Message -replace "\r|\n", " ")
        $err = @{ ok = $false; error = $msg }
        if ($null -ne $reqId) { $err.id = $reqId }
        [Console]::Out.WriteLine(($err | ConvertTo-Json -Compress))
    }
    [Console]::Out.Flush()
}
'''


def _collapse_runs(runs: list[dict[str, Any]], *, max_chars: int = 300) -> str:
    """Format UIA bold/italic character runs into compact annotated markup."""
    parts: list[str] = []
    total = 0
    for run in runs:
        raw = str(run.get("t") or "")
        if not raw:
            continue
        is_b = bool(run.get("b"))
        is_i = bool(run.get("i"))
        safe = raw.replace("\r", "").replace("\n", "↵")
        if is_b and is_i:
            chunk = f"[BI]{safe}[/BI]"
        elif is_b:
            chunk = f"[B]{safe}[/B]"
        elif is_i:
            chunk = f"[I]{safe}[/I]"
        else:
            chunk = safe
        if total + len(chunk) > max_chars:
            remain = max(0, max_chars - total - 1)
            if remain > 0:
                parts.append(chunk[:remain] + "…")
            break
        parts.append(chunk)
        total += len(chunk)
    return "".join(parts)


def format_uia_snapshot(snap: dict[str, Any] | None, *, max_total_chars: int = 1200) -> str:
    """Render a UIA snapshot dict as a compact prompt block, or '' if nothing useful."""
    if not snap or not snap.get("ok"):
        return ""
    ct = str(snap.get("controlType") or "").strip()
    name = str(snap.get("name") or "").strip()
    head_bits: list[str] = []
    if ct:
        label = f'{ct} "{name}"' if name else ct
        head_bits.append(f"Фокус: {label}")
    if snap.get("isPassword"):
        head_bits.append("Текст: <password>")
    if snap.get("toggle"):
        head_bits.append(f"Toggle={snap['toggle']}")

    lines: list[str] = []
    if head_bits:
        lines.append("[UIA] " + " | ".join(head_bits))

    if not snap.get("isPassword"):
        runs = snap.get("runs")
        markup = _collapse_runs(runs, max_chars=360) if (isinstance(runs, list) and runs) else ""
        if "text" in snap:
            txt = str(snap.get("text") or "").replace("\r", "").replace("\n", "↵")
            suffix = "…" if snap.get("textTruncated") else ""
            tlen = int(snap.get("textLen") or len(txt))
            doc_attrs: list[str] = []
            if "docBold" in snap:
                doc_attrs.append("B=" + ("ON" if snap["docBold"] else "OFF"))
            if "docItalic" in snap:
                doc_attrs.append("I=" + ("ON" if snap["docItalic"] else "OFF"))
            if snap.get("docFont"):
                doc_attrs.append(str(snap["docFont"]))
            if snap.get("docSize") is not None:
                doc_attrs.append(f"{snap['docSize']}px")
            attr_str = f" ({', '.join(doc_attrs)})" if doc_attrs else ""
            if markup:
                lines.append(f"[UIA] Текст с разметкой({tlen}{suffix}){attr_str}: {markup}")
            else:
                sel_obj = snap.get("selection")
                if isinstance(sel_obj, dict) and isinstance(sel_obj.get("start"), int) and isinstance(sel_obj.get("end"), int):
                    raw = str(snap.get("text") or "").encode("utf-16-le", errors="surrogatepass")
                    def offset(n):
                        return len(raw[:max(0,n)*2].decode("utf-16-le", errors="ignore").replace("\r",""))
                    s0, s1 = offset(sel_obj["start"]), offset(sel_obj["end"])
                    if sel_obj["start"]*2 > len(raw):
                        marked = txt
                    elif s0 == s1:
                        marked = f"{txt[:s0]}⎸{txt[s0:]}"
                    else:
                        marked = f"{txt[:s0]}«{txt[s0:s1]}»{txt[s1:]}"
                    lines.append(f'[UIA] Текст({tlen}{suffix}){attr_str}: "{marked}"')
                else:
                    lines.append(f'[UIA] Текст({tlen}{suffix}){attr_str}: "{txt}"')
        elif "value" in snap and str(snap.get("value") or ""):
            val = str(snap.get("value") or "")
            lines.append(f'[UIA] Значение: "{val}"')

        sel = snap.get("selection")
        if isinstance(sel, dict):
            s0 = sel.get("start")
            s1 = sel.get("end")
            stxt = str(sel.get("text") or "")
            attrs: list[str] = []
            if "bold" in sel:
                bval = sel["bold"]
                attrs.append("B=mixed" if bval == "mixed" else ("B=ON" if bval else "B=OFF"))
            if "italic" in sel:
                ival = sel["italic"]
                attrs.append("I=mixed" if ival == "mixed" else ("I=ON" if ival else "I=OFF"))
            if sel.get("font"):
                attrs.append(f"font={sel['font']}")
            if sel.get("size") is not None:
                attrs.append(f"size={sel['size']}")
            if sel.get("color"):
                attrs.append(f"color={sel['color']}")
            rng = f"[{s0}..{s1}]" if s0 is not None and s1 is not None else ""
            if stxt or attrs:
                lines.append(f'[UIA] Выделение{rng}: "{stxt}" ' + " ".join(attrs))

    toggles = snap.get("toggles")
    if isinstance(toggles, list) and toggles:
        items: list[str] = []
        for t in toggles[:8]:
            nm = str(t.get("name") or "").strip()
            st = str(t.get("state") or "").upper()
            st_short = "ON" if st == "ON" else ("OFF" if st == "OFF" else st)
            if nm:
                items.append(f"{nm}={st_short}({t.get('x')},{t.get('y')})")
        if items:
            lines.append("[UIA] Переключатели: " + ", ".join(items))

    controls = snap.get("controls")
    if isinstance(controls, list) and controls:
        citems: list[str] = []
        for c in controls[:8]:
            ct_i = str(c.get("type") or "").strip()
            nm_i = str(c.get("name") or "").strip()
            if nm_i:
                citems.append(f'{ct_i} "{nm_i}"({c.get("x")},{c.get("y")})')
        if citems:
            lines.append("[UIA] Элементы: " + ", ".join(citems))

    # Avoid emitting a noisy block with nothing actionable (e.g., bare Pane with no text/toggle).
    if len(lines) == 1 and "Текст:" not in lines[0] and "Toggle=" not in lines[0]:
        if ct in ("Pane", "Window", "Document", "Custom", "Group", "Image"):
            return ""

    out = "\n".join(lines).strip()
    if len(out) > max_total_chars:
        out = out[: max_total_chars - 1] + "…"
    return out


class UiaContextReader:
    """Thread-safe persistent Windows UIA reader with bounded timeouts."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        max_text_chars: int = DEFAULT_MAX_TEXT_CHARS,
        max_runs_chars: int = DEFAULT_MAX_RUNS_CHARS,
        max_toggles: int = DEFAULT_MAX_TOGGLES,
        query_timeout_s: float = DEFAULT_QUERY_TIMEOUT_S,
        first_query_timeout_s: float = DEFAULT_FIRST_QUERY_TIMEOUT_S,
        cooldown_s: float = DEFAULT_COOLDOWN_S,
    ) -> None:
        self.enabled = bool(enabled) and sys.platform == "win32" and not os.environ.get("AGYDIVE_DISABLE_UIA")
        self.max_text_chars = max(40, int(max_text_chars))
        self.max_runs_chars = max(0, int(max_runs_chars))
        self.max_toggles = max(0, int(max_toggles))
        self.query_timeout_s = max(0.08, float(query_timeout_s))
        self.first_query_timeout_s = max(self.query_timeout_s, float(first_query_timeout_s))
        self.cooldown_s = max(0.0, float(cooldown_s))

        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._out_q: queue.Queue[str | None] = queue.Queue()
        self._ready = False
        self._stopped = False
        self._first_query_done = False
        self._req_seq = 0
        self._timeout_streak = 0
        self._cooldown_until = 0.0

    def start(self) -> bool:
        """Start the persistent PowerShell UIA worker if enabled."""
        if not self.enabled:
            return False
        with self._lock:
            if self._stopped:
                self._stopped = False
            if self._proc is not None and self._proc.poll() is None:
                return True
            return self._spawn_locked()

    def _spawn_locked(self) -> bool:
        self._ready = False
        while not self._out_q.empty():
            try:
                self._out_q.get_nowait()
            except queue.Empty:
                break
        ps_exe = "powershell.exe"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(
                [ps_exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-STA", "-Command", _PS_WORKER],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception:
            self._proc = None
            return False

        proc = self._proc

        def _pump() -> None:
            try:
                assert proc.stdout is not None
                for ln in proc.stdout:
                    self._out_q.put(ln)
            except Exception:
                pass
            finally:
                self._out_q.put(None)

        self._reader_thread = threading.Thread(target=_pump, name="agydive-uia-reader", daemon=True)
        self._reader_thread.start()
        return True

    def _wait_ready_locked(self, timeout_s: float) -> bool:
        if self._ready:
            return True
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            remain = max(0.01, deadline - time.monotonic())
            try:
                ln = self._out_q.get(timeout=remain)
            except queue.Empty:
                return False
            if ln is None:
                return False
            s = ln.strip()
            if '"ready":true' in s or '"ready": true' in s:
                self._ready = True
                return True
        return False

    def _send_cmd(
        self,
        payload_body: dict[str, Any],
        *,
        timeout_s: float | None = None,
        bypass_cooldown: bool = False,
    ) -> dict[str, Any] | None:
        if not self.enabled or self._stopped:
            return None
        with self._lock:
            now = time.monotonic()
            if not bypass_cooldown and self._cooldown_until > now:
                return None
            if self._proc is None or self._proc.poll() is not None:
                if not self._spawn_locked():
                    return None
            if not self._ready:
                if not self._wait_ready_locked(self.first_query_timeout_s):
                    self._kill_locked()
                    self._cooldown_until = time.monotonic() + self.cooldown_s
                    return None
            proc = self._proc
            if proc is None or proc.stdin is None:
                return None
            # Drain stale unread replies buffered while in cooldown.
            while True:
                try:
                    stale = self._out_q.get_nowait()
                except queue.Empty:
                    break
                if stale is None:
                    self._kill_locked()
                    return None
            self._req_seq += 1
            req_id = self._req_seq
            payload = {"id": req_id, **payload_body}
            try:
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
            except Exception:
                self._kill_locked()
                return None

            eff_timeout = (
                self.first_query_timeout_s
                if not self._first_query_done
                else (self.query_timeout_s if timeout_s is None else float(timeout_s))
            )
            self._first_query_done = True
            deadline = time.monotonic() + eff_timeout
            while True:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    self._timeout_streak += 1
                    self._cooldown_until = time.monotonic() + self.cooldown_s
                    # Only respawn PowerShell after repeated consecutive timeouts to avoid 1.5s kill/compile loops.
                    if self._timeout_streak >= 2:
                        self._kill_locked()
                        self._timeout_streak = 0
                    return None
                try:
                    ln = self._out_q.get(timeout=remain)
                except queue.Empty:
                    self._timeout_streak += 1
                    self._cooldown_until = time.monotonic() + self.cooldown_s
                    if self._timeout_streak >= 2:
                        self._kill_locked()
                        self._timeout_streak = 0
                    return None
                if ln is None:
                    self._kill_locked()
                    return None
                try:
                    data = json.loads(ln.strip())
                except Exception:
                    return None
                if not isinstance(data, dict):
                    return None
                resp_id = data.get("id")
                if resp_id is not None and resp_id != req_id:
                    continue
                self._timeout_streak = 0
                self._cooldown_until = 0.0
                return data

    def snapshot(self, screen_width: int, screen_height: int, *, minimal: bool = False) -> dict[str, Any] | None:
        """Query focused element text, formatting runs, toggle states, and nearby controls."""
        return self._send_cmd(
            {
                "cmd": "snap",
                "w": int(max(1, screen_width)),
                "h": int(max(1, screen_height)),
                "maxText": self.max_text_chars,
                "maxRuns": 0 if minimal else self.max_runs_chars,
                "maxToggles": 0 if minimal else self.max_toggles,
                "minimal": bool(minimal),
            }
        )

    def find_element_center(
        self,
        query: str,
        screen_width: int,
        screen_height: int,
    ) -> dict[str, Any] | None:
        """Locate a visible UI element matching `query` via warm bounded UIA scan."""
        q = (query or "").strip()
        if not q:
            return None
        res = self._send_cmd(
            {
                "cmd": "find_element",
                "query": q,
                "w": int(max(1, screen_width)),
                "h": int(max(1, screen_height)),
            },
            timeout_s=0.45,
            bypass_cooldown=True,
        )
        return res if (isinstance(res, dict) and res.get("ok") and res.get("found")) else None

    def ocr_find_text(
        self,
        query: str,
        screen_width: int,
        screen_height: int,
        *,
        region: tuple[int, int, int, int] | None = None,
    ) -> dict[str, Any] | None:
        """Locate visible screen text via warm cached Windows WinRT OCR (zero LLM tokens)."""
        q = (query or "").strip()
        if not q or not self.enabled or self._stopped:
            return None
        import tempfile
        try:
            from PIL import ImageGrab
        except Exception:
            return None
        bbox = None
        ox, oy = 0, 0
        if region is not None and len(region) == 4:
            x0, y0, x1, y1 = [int(v) for v in region]
            if x1 > x0 and y1 > y0:
                bbox = (x0, y0, x1, y1)
                ox, oy = x0, y0
        fd, tmp_raw = tempfile.mkstemp(prefix="agydive_ocr_", suffix=".png")
        os.close(fd)
        tmp_path = Path(tmp_raw)
        try:
            ImageGrab.grab(bbox=bbox, all_screens=False).save(str(tmp_path), "PNG")
            res = self._send_cmd(
                {
                    "cmd": "ocr_find",
                    "query": q,
                    "path": str(tmp_path),
                    "ox": ox,
                    "oy": oy,
                    "w": int(max(1, screen_width)),
                    "h": int(max(1, screen_height)),
                },
                timeout_s=4.0,
                bypass_cooldown=True,
            )
            return res if (isinstance(res, dict) and res.get("ok") and res.get("found")) else None
        except Exception:
            return None
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass

    def find_text_target(
        self,
        query: str,
        screen_width: int,
        screen_height: int,
        *,
        region: tuple[int, int, int, int] | None = None,
    ) -> dict[str, Any] | None:
        """Find text on screen via fast UIA first, falling back to warm WinRT OCR (optionally cropped)."""
        hit = self.find_element_center(query, screen_width, screen_height)
        if hit is not None:
            return hit
        return self.ocr_find_text(query, screen_width, screen_height, region=region)

    def snapshot_text(self, screen_width: int, screen_height: int) -> str:
        """Return compact formatted `[UIA]` prompt block, or '' if unavailable."""
        return format_uia_snapshot(self.snapshot(screen_width, screen_height))

    def _kill_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._ready = False
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=1.0)
            except Exception:
                pass

    def stop(self) -> None:
        """Terminate the background PowerShell UIA worker cleanly."""
        with self._lock:
            self._stopped = True
            proc = self._proc
            if proc is not None and proc.poll() is None and proc.stdin is not None:
                try:
                    proc.stdin.write('{"cmd":"quit"}\n')
                    proc.stdin.flush()
                    proc.wait(timeout=0.8)
                except Exception:
                    pass
            self._kill_locked()
