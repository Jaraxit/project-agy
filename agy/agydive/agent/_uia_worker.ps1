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
    [DllImport("user32.dll")]
    public static extern bool IsWindow(IntPtr hWnd);
    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
}
"@
Add-Type -TypeDefinition $win32Def -Language CSharp | Out-Null

$wokenHwnds = @{}
$mixedVal = [System.Windows.Automation.TextPattern]::MixedAttributeValue
$epStart  = [System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start
$epEnd    = [System.Windows.Automation.Text.TextPatternRangeEndpoint]::End
$unitChar = [System.Windows.Automation.Text.TextUnit]::Character

function Wake-Window([IntPtr]$hwnd) {
    if ($hwnd -eq [IntPtr]::Zero) { return }
    if ($wokenHwnds.Count -gt 64) {
        $dead = @()
        foreach ($k in $wokenHwnds.Keys) {
            $hVal = [IntPtr][int64]$wokenHwnds[$k]
            if (-not [AgyUiaWake]::IsWindow($hVal)) { $dead += $k }
        }
        foreach ($dk in $dead) { $wokenHwnds.Remove($dk) }
    }
    [uint32]$procId = 0
    [AgyUiaWake]::GetWindowThreadProcessId($hwnd, [ref]$procId) | Out-Null
    $key = "$($hwnd.ToInt64()):$procId"
    if (-not $wokenHwnds.ContainsKey($key)) {
        $wokenHwnds[$key] = $hwnd.ToInt64()
        $dummy = [IntPtr]::Zero
        [AgyUiaWake]::SendMessageTimeout($hwnd, 0x003D, [IntPtr]::Zero, [IntPtr](-4), 2, 120, [ref]$dummy) | Out-Null
    }
}

function NormRect($rect, [double]$sw, [double]$sh, [double]$ol = 0, [double]$ot = 0) {
    if ($rect.IsEmpty -or $sw -le 0 -or $sh -le 0) { return $null }
    $cx = [int][Math]::Round((($rect.Left + $rect.Width / 2.0 - $ol) / $sw) * 1000.0)
    $cy = [int][Math]::Round((($rect.Top  + $rect.Height / 2.0 - $ot) / $sh) * 1000.0)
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
    $ol = 0.0; if ($null -ne $req.ox) { $ol = [double]$req.ox }
    $ot = 0.0; if ($null -ne $req.oy) { $ot = [double]$req.oy }
    $maxText = [int]$req.maxText
    $maxRuns = [int]$req.maxRuns
    $maxToggles = [int]$req.maxToggles
    $isMinimal = [bool]$req.minimal

    $fg = [AgyUiaWake]::GetForegroundWindow()
    Wake-Window $fg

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
        rect = NormRect $el.Current.BoundingRectangle $sw $sh $ol $ot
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
            $out.textLen = ($docText -replace "\r", "").Length

            # Selection / caret details & formatting attributes (bounded to maxText)
            $selArr = $tp.GetSelection()
            if ($selArr -and $selArr.Length -gt 0) {
                $sel = $selArr[0]
                $pre = $doc.Clone()
                $pre.MoveEndpointByRange($epEnd, $sel, $epStart)
                $selStart = ([string]$pre.GetText($maxText + 1)).Length
                $selTxt = [string]$sel.GetText($maxText + 1)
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
            if ($docFn -eq $mixedVal) {
                $out.docFont = "mixed"
            } elseif ($null -ne $docFn -and [string]$docFn -ne "") {
                $out.docFont = CleanText ([string]$docFn) 32
            }
            if ($docFs -eq $mixedVal) {
                $out.docSize = "mixed"
            } elseif ($null -ne $docFs) {
                try { $out.docSize = [Math]::Round([double]$docFs, 1) } catch {}
            }

            $shouldWalkRuns = ((-not $isReadOnly) -or $ctName -eq "Edit") -and ($docFw -eq $mixedVal -or $docIt -eq $mixedVal)
            $walkLimit = [Math]::Min($maxRuns, $docText.Length)
            if ($shouldWalkRuns -and $walkLimit -gt 0) {
                $runSw = [System.Diagnostics.Stopwatch]::StartNew()
                $r = $doc.Clone()
                $r.MoveEndpointByRange($epEnd, $r, $epStart)
                $runs = @()
                $curB = $null
                $curI = $null
                $curBuf = ""
                $pos = 0
                $chunkSize = 12
                while ($pos -lt $walkLimit -and $runSw.ElapsedMilliseconds -lt 220) {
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
                    # Mixed chunk: subdivide cleanly one character/surrogate-pair at a time within time budget
                    $subCount = $step
                    for ($j = 0; $j -lt $subCount -and $pos -lt $walkLimit -and $runSw.ElapsedMilliseconds -lt 220; $j++) {
                        $moved1 = $r.MoveEndpointByUnit($epEnd, $unitChar, 1)
                        if ($moved1 -eq 0) { $pos = $walkLimit; break }
                        if ($r.CompareEndpoints($epEnd, $doc, $epEnd) -gt 0) { $pos = $walkLimit; break }
                        $chRaw = [string]$r.GetText(2)
                        if ([string]::IsNullOrEmpty($chRaw)) { $pos = $walkLimit; break }
                        if ($chRaw.Length -ge 2 -and [char]::IsHighSurrogate($chRaw[0]) -and [char]::IsLowSurrogate($chRaw[1])) {
                            $ch = $chRaw.Substring(0, 2)
                        } else {
                            $ch = $chRaw.Substring(0, 1)
                        }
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
                $out.runsTruncated = ($pos -lt $docText.Length)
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
        $tgSw = [System.Diagnostics.Stopwatch]::StartNew()
        $toggles = @()
        $seen = @{}
        $tgCond = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::IsTogglePatternAvailableProperty, $true
        )
        $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
        $node = $el
        for ($lvl = 0; $lvl -lt 3 -and $tgSw.ElapsedMilliseconds -lt 120; $lvl++) {
            $parent = $null
            try { $parent = $walker.GetParent($node) } catch { break }
            if ($null -eq $parent) { break }
            try { if ($parent.Current.ClassName -eq '#32769') { break } } catch { break }
            try {
                $found = $parent.FindAll([System.Windows.Automation.TreeScope]::Children, $tgCond)
                foreach ($f in $found) {
                    if ($tgSw.ElapsedMilliseconds -ge 120) { break }
                    $key = ($f.GetRuntimeId() -join '.')
                    if ($seen.ContainsKey($key)) { continue }
                    $seen[$key] = $true
                    $tp2 = $null
                    if ($f.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp2)) {
                        $st = ([System.Windows.Automation.TogglePattern]$tp2).Current.ToggleState.ToString()
                        $nm = CleanText ([string]$f.Current.Name) 28
                        $pos = NormRect $f.Current.BoundingRectangle $sw $sh $ol $ot
                        if ($nm -ne "" -and $null -ne $pos) {
                            $toggles += @{ name = $nm; state = $st; x = $pos[0]; y = $pos[1] }
                            if ($toggles.Count -ge $maxToggles) { break }
                        }
                    }
                }
            } catch {}
            if ($toggles.Count -ge $maxToggles -or $tgSw.ElapsedMilliseconds -ge 120) { break }
            try {
                $sibs = $parent.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
                $sibChecked = 0
                foreach ($sib in $sibs) {
                    if ($sibChecked -ge 6 -or $toggles.Count -ge $maxToggles -or $tgSw.ElapsedMilliseconds -ge 120) { break }
                    $sct = $sib.Current.ControlType.ProgrammaticName
                    if ($sct -eq 'ControlType.ToolBar' -or $sct -eq 'ControlType.Group' -or $sct -eq 'ControlType.Pane') {
                        $sibChecked++
                        $inner = $sib.FindAll([System.Windows.Automation.TreeScope]::Children, $tgCond)
                        foreach ($f in $inner) {
                            if ($tgSw.ElapsedMilliseconds -ge 120) { break }
                            $key = ($f.GetRuntimeId() -join '.')
                            if ($seen.ContainsKey($key)) { continue }
                            $seen[$key] = $true
                            $tp2 = $null
                            if ($f.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tp2)) {
                                $st = ([System.Windows.Automation.TogglePattern]$tp2).Current.ToggleState.ToString()
                                $nm = CleanText ([string]$f.Current.Name) 28
                                $pos = NormRect $f.Current.BoundingRectangle $sw $sh $ol $ot
                                if ($nm -ne "" -and $null -ne $pos) {
                                    $toggles += @{ name = $nm; state = $st; x = $pos[0]; y = $pos[1] }
                                    if ($toggles.Count -ge $maxToggles) { break }
                                }
                            }
                        }
                    }
                }
            } catch {}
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
                        $cpos = NormRect $cur.Current.BoundingRectangle $sw $sh $ol $ot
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
    $ol = 0.0; if ($null -ne $req.ox) { $ol = [double]$req.ox }
    $ot = 0.0; if ($null -ne $req.oy) { $ot = [double]$req.oy }
    $fg = [AgyUiaWake]::GetForegroundWindow()
    Wake-Window $fg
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
                    $nx = [int][Math]::Round(($cx - $ol) * 1000.0 / [Math]::Max(1.0, $sw))
                    $ny = [int][Math]::Round(($cy - $ot) * 1000.0 / [Math]::Max(1.0, $sh))
                    $hit = @{ ok = $true; found = $true; source = "uia"; name = (CleanText $nm 48); controlType = $cct; px = $cx; py = $cy; nx = $nx; ny = $ny }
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
function Await-Ocr($op, $type, [int]$timeoutMs = 3500) {
    $t = $script:ocrAsTask.MakeGenericMethod($type).Invoke($null, @($op))
    if (-not $t.Wait($timeoutMs)) {
        try { $op.Cancel() } catch {}
        throw "ocr_timeout"
    }
    return $t.Result
}
function Ocr-FindText($req) {
    $q = ([string]$req.query).Trim().ToLowerInvariant()
    $path = [string]$req.path
    $ox = [int]$req.ox
    $oy = [int]$req.oy
    $scrLeft = 0.0; if ($null -ne $req.scrLeft) { $scrLeft = [double]$req.scrLeft }
    $scrTop = 0.0; if ($null -ne $req.scrTop) { $scrTop = [double]$req.scrTop }
    $sw = [double]$req.w
    $sh = [double]$req.h
    if ($q -eq "" -or $path -eq "") { return @{ ok = $false; found = $false; error = "bad_args" } }
    if (-not (Ensure-Ocr)) { return @{ ok = $false; found = $false; error = "ocr_unavailable" } }
    $stream = $null
    $decoder = $null
    $bmp = $null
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
                    $nx = [int][Math]::Round(($cx - $scrLeft) * 1000.0 / [Math]::Max(1.0, $sw))
                    $ny = [int][Math]::Round(($cy - $scrTop) * 1000.0 / [Math]::Max(1.0, $sh))
                    return @{ ok = $true; found = $true; source = "ocr"; name = (CleanText $lt 48); px = $cx; py = $cy; nx = $nx; ny = $ny }
                }
            }
        }
        return @{ ok = $true; found = $false; source = "ocr" }
    } catch {
        return @{ ok = $false; found = $false; error = ($_.Exception.Message -replace "\r|\n", " ") }
    } finally {
        if ($bmp -is [System.IDisposable]) { $bmp.Dispose() }
        if ($decoder -is [System.IDisposable]) { $decoder.Dispose() }
        if ($stream -is [System.IDisposable]) { $stream.Dispose() }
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
