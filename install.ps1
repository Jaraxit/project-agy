#Requires -Version 5.1
<#
.SYNOPSIS
    Project AGY / AGYstorm v2.4.6.1 - Official Windows Console Installer.
.DESCRIPTION
    One-line install:
        irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
.EXAMPLE
    .\install.ps1 -Edition agy -Silent
    .\install.ps1 -Edition agystorm -InstallDir "D:\Apps\Project AGY" -NoModels
    .\install.ps1 -Gui
    .\install.ps1 -Uninstall -Silent
#>
[CmdletBinding()]
param(
    [ValidateSet('agy', 'agystorm')]
    [string]$Edition = 'agy',
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Project AGY'),
    [string]$Modules = 'default',
    [string]$Models = 'tinyasr,silero',
    [switch]$NoModels,
    [switch]$NoMcp,
    [switch]$NoShortcuts,
    [switch]$Autostart,
    [switch]$Gui,
    [switch]$Silent,
    [switch]$Uninstall,
    [switch]$SkipVenv,
    [string]$SourceDir = '',
    [string]$Version = 'latest',
    [string]$Repo = 'Jaraxit/project-agy'
)

$ErrorActionPreference = 'Stop'
$InstallerVersion = '2.4.6.1'
$AllModules = @('agyQuickTask', 'agyDive', 'agyPhone', 'agyConsole', 'agyScout')

function Write-Step([string]$Text) {
    Write-Host "[*] $Text" -ForegroundColor Cyan
}

function Write-Ok([string]$Text) {
    Write-Host "[OK] $Text" -ForegroundColor Green
}

function Write-Warn([string]$Text) {
    Write-Host "[!] $Text" -ForegroundColor Yellow
}

function Write-Err([string]$Text) {
    Write-Host "[ERROR] $Text" -ForegroundColor Red
}

function Show-Banner {
    Write-Host ""
    Write-Host "  ======================================================" -ForegroundColor DarkRed
    Write-Host "    Project AGY / AGYstorm Installer  v$InstallerVersion" -ForegroundColor White
    Write-Host "    Modular Windows AI Ecosystem  |  github.com/$Repo" -ForegroundColor Gray
    Write-Host "  ======================================================" -ForegroundColor DarkRed
    Write-Host ""
}

function Launch-GuiInstaller {
    $scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
    $localGui = Join-Path $scriptRoot 'installer\ProjectAGY-Setup.ps1'
    if (Test-Path $localGui) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File $localGui
        exit $LASTEXITCODE
    }
    $tmpGui = Join-Path $env:TEMP "ProjectAGY-Setup-$InstallerVersion.ps1"
    $guiUrl = "https://raw.githubusercontent.com/$Repo/main/installer/ProjectAGY-Setup.ps1"
    Write-Step "Downloading GUI Setup Wizard from GitHub..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $guiUrl -OutFile $tmpGui -UseBasicParsing
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File $tmpGui
    exit $LASTEXITCODE
}

function Remove-Shortcuts {
    $startMenuDir = Join-Path ([Environment]::GetFolderPath('Programs')) 'Project AGY'
    if (Test-Path $startMenuDir) {
        Remove-Item $startMenuDir -Recurse -Force -ErrorAction SilentlyContinue
        Write-Ok "Removed Start Menu shortcuts"
    }
    $desktop = [Environment]::GetFolderPath('Desktop')
    foreach ($name in @('Project AGY.lnk', 'Project AGYstorm.lnk', 'AgyHub.lnk')) {
        $p = Join-Path $desktop $name
        if (Test-Path $p) {
            Remove-Item $p -Force -ErrorAction SilentlyContinue
            Write-Ok "Removed Desktop shortcut: $name"
        }
    }
    $startup = [Environment]::GetFolderPath('Startup')
    foreach ($name in @('Project AGY.lnk', 'Project AGYstorm.lnk')) {
        $p = Join-Path $startup $name
        if (Test-Path $p) {
            Remove-Item $p -Force -ErrorAction SilentlyContinue
            Write-Ok "Removed Startup shortcut: $name"
        }
    }
}

function Invoke-Uninstall {
    Write-Step "Uninstalling Project AGY from '$InstallDir'..."
    Remove-Shortcuts
    if (-not (Test-Path $InstallDir)) {
        Write-Ok "Install directory does not exist; nothing else to remove."
        return
    }
    $removeDir = $Silent
    if (-not $Silent) {
        $ans = Read-Host "Delete install folder '$InstallDir' (includes data/ and models/)? [y/N]"
        $removeDir = ($ans -match '^(y|yes|д|да)$')
    }
    if ($removeDir) {
        Remove-Item $InstallDir -Recurse -Force
        Write-Ok "Removed '$InstallDir'"
    } else {
        Write-Warn "Kept '$InstallDir' (shortcuts removed)."
    }
}

function Find-Python3 {
    $candidates = @(
        @('py', '-3.12'),
        @('py', '-3.13'),
        @('py', '-3.11'),
        @('py', '-3.10'),
        @('python'),
        @('python3')
    )
    foreach ($c in $candidates) {
        $exe = $c[0]
        $extra = if ($c.Count -gt 1) { $c[1..($c.Count - 1)] } else { @() }
        if (Get-Command $exe -ErrorAction SilentlyContinue) {
            try {
                $verOut = & $exe @extra -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}|{sys.executable}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $verOut) {
                    $parts = ($verOut.Trim() -split '\|', 2)
                    $ver = [version]$parts[0]
                    if ($ver.Major -eq 3 -and $ver.Minor -ge 10 -and $ver.Minor -le 13) {
                        return $parts[1]
                    }
                }
            } catch {}
        }
    }
    $pyRoots = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python'),
        'C:\Program Files'
    )
    foreach ($root in $pyRoots) {
        if (-not (Test-Path $root)) { continue }
        $dirs = Get-ChildItem $root -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending
        foreach ($d in $dirs) {
            $exePath = Join-Path $d.FullName 'python.exe'
            if (Test-Path $exePath) {
                try {
                    $verOut = & $exePath -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                    if ($LASTEXITCODE -eq 0 -and $verOut) {
                        $ver = [version]$verOut.Trim()
                        if ($ver.Major -eq 3 -and $ver.Minor -ge 10 -and $ver.Minor -le 13) {
                            return $exePath
                        }
                    }
                } catch {}
            }
        }
    }
    return $null
}

function Ensure-Python {
    $py = Find-Python3
    if ($py) {
        Write-Ok "Python found: $py"
        return $py
    }
    Write-Warn "Python 3.10-3.13 not found."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Step "Installing Python 3.12 via winget..."
        & winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
        $py = Find-Python3
        if ($py) {
            Write-Ok "Python installed: $py"
            return $py
        }
    }
    throw "Python 3.10-3.13 is required. Install Python 3.12 from https://www.python.org/downloads/ and re-run this installer."
}

function Resolve-ModuleSet([string]$Spec) {
    $result = @{}
    foreach ($m in $AllModules) { $result[$m] = $false }
    if ([string]::IsNullOrWhiteSpace($Spec) -or $Spec.Trim().ToLower() -eq 'default') {
        foreach ($m in $AllModules) { $result[$m] = ($m -ne 'agyScout') }
        return $result
    }
    if ($Spec.Trim().ToLower() -eq 'all') {
        foreach ($m in $AllModules) { $result[$m] = $true }
        return $result
    }
    foreach ($tok in ($Spec -split ',')) {
        $name = $tok.Trim()
        foreach ($m in $AllModules) {
            if ($m.ToLower() -eq $name.ToLower()) {
                $result[$m] = $true
            }
        }
    }
    return $result
}

function Copy-TreePreservingUserData([string]$SrcDir, [string]$DstDir) {
    $protectedTop = @('data', 'models', '.venv', '.git', '__pycache__')
    if (-not (Test-Path $DstDir)) {
        New-Item -ItemType Directory -Force -Path $DstDir | Out-Null
    }
    $items = Get-ChildItem -Path $SrcDir -Force
    foreach ($item in $items) {
        if ($protectedTop -contains $item.Name.ToLower()) { continue }
        $target = Join-Path $DstDir $item.Name
        if ($item.PSIsContainer) {
            Copy-Item -Path $item.FullName -Destination $target -Recurse -Force
        } else {
            Copy-Item -Path $item.FullName -Destination $target -Force
        }
    }
}

function Download-ReleasePayload([string]$TmpRoot) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $headers = @{ 'User-Agent' = "ProjectAGY-Installer/$InstallerVersion" }
    $zipUrl = "https://github.com/$Repo/archive/refs/heads/main.zip"
    if ($Version -and $Version.ToLower() -ne 'main') {
        try {
            $apiUrl = if ($Version.ToLower() -eq 'latest') {
                "https://api.github.com/repos/$Repo/releases/latest"
            } else {
                "https://api.github.com/repos/$Repo/releases/tags/$Version"
            }
            Write-Step "Fetching release metadata ($apiUrl)..."
            $rel = Invoke-RestMethod -Uri $apiUrl -Headers $headers -TimeoutSec 20
            if ($rel -and $rel.zipball_url) {
                $zipUrl = $rel.zipball_url
                Write-Ok "Selected release: $($rel.tag_name)"
            }
        } catch {
            Write-Warn "Could not query GitHub releases API ($($_.Exception.Message)); falling back to main branch archive."
        }
    }
    $zipPath = Join-Path $TmpRoot 'project-agy.zip'
    Write-Step "Downloading package..."
    Invoke-WebRequest -Uri $zipUrl -Headers $headers -OutFile $zipPath -UseBasicParsing
    $extractDir = Join-Path $TmpRoot 'extracted'
    Write-Step "Extracting archive..."
    Expand-Archive -Path $zipPath -DestinationPath $extractDir -Force
    $top = Get-ChildItem -Path $extractDir -Directory | Select-Object -First 1
    if (-not $top) { throw "Downloaded archive appears empty." }
    return $top.FullName
}

function Install-AgyConsolePlugin([string]$RepoRoot) {
    $src = Join-Path $RepoRoot 'agy-console'
    if (-not (Test-Path $src)) {
        Write-Warn "agy-console source not found in payload; skipping plugin install."
        return
    }
    $dst = Join-Path $env:USERPROFILE '.gemini\config\plugins\pulse-console'
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item -Path (Join-Path $src '*') -Destination $dst -Recurse -Force
    Write-Ok "Installed AgyConsole plugin to $dst"
}

function Register-McpServer([string]$TargetDir) {
    $mcpCfgPath = Join-Path $env:USERPROFILE '.gemini\antigravity\mcp_config.json'
    $mcpScript = Join-Path $TargetDir 'mcp\project_agy_mcp.py'
    if (-not (Test-Path $mcpScript)) {
        Write-Warn "MCP server script not found at $mcpScript; skipping MCP registration."
        return
    }
    $venvPy = Join-Path $TargetDir '.venv\Scripts\python.exe'
    $pyExe = if (Test-Path $venvPy) { $venvPy } else { 'python' }
    $cfgDir = Split-Path -Parent $mcpCfgPath
    if (-not (Test-Path $cfgDir)) {
        New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
    }
    $rootObj = @{}
    if (Test-Path $mcpCfgPath) {
        Copy-Item $mcpCfgPath "$mcpCfgPath.bak" -Force
        try {
            $raw = Get-Content $mcpCfgPath -Raw -Encoding UTF8
            if ($raw.Trim()) {
                $parsed = $raw | ConvertFrom-Json
                $parsed.PSObject.Properties | ForEach-Object { $rootObj[$_.Name] = $_.Value }
            }
        } catch {
            Write-Warn "Existing mcp_config.json could not be parsed; backed up to .bak and recreating."
            $rootObj = @{}
        }
    }
    $servers = @{}
    if ($rootObj.ContainsKey('mcpServers') -and $rootObj['mcpServers']) {
        $rootObj['mcpServers'].PSObject.Properties | ForEach-Object { $servers[$_.Name] = $_.Value }
    }
    $servers['agy-phone'] = @{
        command = $pyExe
        args    = @($mcpScript)
        env     = @{
            PYTHONUTF8       = '1'
            PYTHONPATH       = $TargetDir
        }
    }
    $rootObj['mcpServers'] = $servers
    $json = $rootObj | ConvertTo-Json -Depth 10
    [System.IO.File]::WriteAllText($mcpCfgPath, $json, (New-Object System.Text.UTF8Encoding($false)))
    Write-Ok "Registered 52-tool MCP server in $mcpCfgPath"
}

function Create-Shortcut([string]$LnkPath, [string]$TargetPath, [string]$Arguments, [string]$WorkDir, [string]$IconPath, [string]$Desc) {
    $ws = New-Object -ComObject WScript.Shell
    $sc = $ws.CreateShortcut($LnkPath)
    $sc.TargetPath = $TargetPath
    if ($Arguments) { $sc.Arguments = $Arguments }
    $sc.WorkingDirectory = $WorkDir
    if ($IconPath -and (Test-Path $IconPath)) { $sc.IconLocation = $IconPath }
    if ($Desc) { $sc.Description = $Desc }
    $sc.Save()
}

function Create-AppShortcuts([string]$TargetDir, [string]$Ed, [bool]$AddAutostart) {
    $isStorm = ($Ed -eq 'agystorm')
    $appName = if ($isStorm) { 'Project AGYstorm' } else { 'Project AGY' }
    $startVbs = Join-Path $TargetDir $(if ($isStorm) { 'Start Project AGYstorm.vbs' } else { 'Start Project AGY.vbs' })
    $stopBat = Join-Path $TargetDir $(if ($isStorm) { 'Stop Project AGYstorm.bat' } else { 'Stop Project AGY.bat' })
    $updBat = Join-Path $TargetDir 'Update Project AGY.bat'
    $icon = Join-Path $TargetDir $(if ($isStorm) { 'desktop-hub\icon-storm.png' } else { 'desktop-hub\icon.png' })

    $startMenuDir = Join-Path ([Environment]::GetFolderPath('Programs')) 'Project AGY'
    New-Item -ItemType Directory -Force -Path $startMenuDir | Out-Null
    Create-Shortcut (Join-Path $startMenuDir "$appName.lnk") 'wscript.exe' "`"$startVbs`"" $TargetDir $icon "$appName v$InstallerVersion"
    Create-Shortcut (Join-Path $startMenuDir 'AgyHub.lnk') 'http://127.0.0.1:8765/' '' $TargetDir $icon 'Open AgyHub Control Panel'
    if (Test-Path $updBat) {
        Create-Shortcut (Join-Path $startMenuDir 'Update Project AGY.lnk') $updBat '' $TargetDir $icon 'Update Project AGY from GitHub'
    }
    if (Test-Path $stopBat) {
        Create-Shortcut (Join-Path $startMenuDir "Stop $appName.lnk") $stopBat '' $TargetDir $icon "Stop $appName"
    }

    $desktop = [Environment]::GetFolderPath('Desktop')
    Create-Shortcut (Join-Path $desktop "$appName.lnk") 'wscript.exe' "`"$startVbs`"" $TargetDir $icon "$appName v$InstallerVersion"
    Write-Ok "Created Start Menu and Desktop shortcuts"

    if ($AddAutostart) {
        $startup = [Environment]::GetFolderPath('Startup')
        Create-Shortcut (Join-Path $startup "$appName.lnk") 'wscript.exe' "`"$startVbs`"" $TargetDir $icon "Auto-start $appName"
        Write-Ok "Enabled Windows autostart"
    }
}

# ==================== MAIN ====================
Show-Banner

if ($Gui) {
    Launch-GuiInstaller
}

if ($Uninstall) {
    Invoke-Uninstall
    exit 0
}

# Interactive prompts when invoked without -Silent
if (-not $Silent -and [Environment]::UserInteractive) {
    Write-Host "Choose edition:" -ForegroundColor White
    Write-Host "  [1] Project AGY      (full, GPU/CPU adaptive, red #E61C1D)"
    Write-Host "  [2] Project AGYstorm (CPU-only, low-RAM laptops, violet #7A14FF)"
    $edChoice = Read-Host "Edition [1]"
    if ($edChoice -eq '2') { $Edition = 'agystorm' }

    $dirIn = Read-Host "Install folder [$InstallDir]"
    if (-not [string]::IsNullOrWhiteSpace($dirIn)) { $InstallDir = $dirIn.Trim().Trim('"') }

    if (-not $NoModels) {
        $mdlIn = Read-Host "Download TinyASR (~38 MB) + TTS models now? [Y/n]"
        if ($mdlIn -match '^(n|no|н|нет)$') { $NoModels = $true }
    }
    if (-not $NoMcp) {
        $mcpIn = Read-Host "Register 52-tool Antigravity MCP server? [Y/n]"
        if ($mcpIn -match '^(n|no|н|нет)$') { $NoMcp = $true }
    }
    if (-not $NoShortcuts) {
        $scIn = Read-Host "Create Desktop & Start Menu shortcuts? [Y/n]"
        if ($scIn -match '^(n|no|н|нет)$') { $NoShortcuts = $true }
    }
    Write-Host ""
}

$moduleMap = Resolve-ModuleSet $Modules
$tmpWork = Join-Path $env:TEMP ("project_agy_install_" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $tmpWork | Out-Null

try {
    $pyExe = $null
    if (-not $SkipVenv) {
        $pyExe = Ensure-Python
    }

    if (-not [string]::IsNullOrWhiteSpace($SourceDir)) {
        if (-not (Test-Path $SourceDir)) { throw "SourceDir not found: $SourceDir" }
        $payloadRoot = (Resolve-Path $SourceDir).Path
        Write-Step "Using local source directory: $payloadRoot"
    } else {
        $payloadRoot = Download-ReleasePayload $tmpWork
    }

    $agySrc = if (Test-Path (Join-Path $payloadRoot 'agy\project_agy.py')) {
        Join-Path $payloadRoot 'agy'
    } elseif (Test-Path (Join-Path $payloadRoot 'project_agy.py')) {
        $payloadRoot
    } else {
        throw "Could not locate project_agy.py inside $payloadRoot"
    }

    Write-Step "Copying Project AGY files to '$InstallDir' (preserving data/ and models/)..."
    Copy-TreePreservingUserData $agySrc $InstallDir
    Write-Ok "Core files installed"

    # Also copy standalone GUI installer & launchers for convenient future repair/reinstall
    $instSrc = Join-Path $payloadRoot 'installer'
    if (Test-Path $instSrc) {
        Copy-Item -Path $instSrc -Destination (Join-Path $InstallDir 'installer') -Recurse -Force
    }
    foreach ($helper in @('install.ps1', 'Install Project AGY.bat')) {
        $hp = Join-Path $payloadRoot $helper
        if (Test-Path $hp) {
            Copy-Item -Path $hp -Destination (Join-Path $InstallDir $helper) -Force
        }
    }

    # Bootstrap clean data/config.json ONLY if missing (never overwrite user settings!)
    $dataDir = Join-Path $InstallDir 'data'
    $cfgPath = Join-Path $dataDir 'config.json'
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir 'models') | Out-Null
    if (-not (Test-Path $cfgPath)) {
        $isStorm = ($Edition -eq 'agystorm')
        $cfgObj = @{
            edition      = $Edition
            theme        = $Edition
            sttEngine    = 'tinyasr'
            wakeEngine   = 'tinyasr'
            wakeEnabled  = $true
            ttsProvider  = if ($isStorm) { 'local_piper' } else { 'silero' }
            voiceName    = if ($isStorm) { 'ru_RU-irina-medium' } else { 'baya' }
            lowSpec      = $isStorm
            cpuOnly      = $isStorm
            disableXhigh = $isStorm
            modules      = $moduleMap
            updateRepo   = $Repo
        }
        $cfgJson = $cfgObj | ConvertTo-Json -Depth 6
        [System.IO.File]::WriteAllText($cfgPath, $cfgJson, (New-Object System.Text.UTF8Encoding($false)))
        Write-Ok "Created default config.json (edition=$Edition, sttEngine=tinyasr, wakeEnabled=true)"
    } else {
        Write-Ok "Preserved existing data/config.json"
    }

    # Virtualenv & Python dependencies
    $venvDir = Join-Path $InstallDir '.venv'
    $venvPy = Join-Path $venvDir 'Scripts\python.exe'
    if (-not $SkipVenv) {
        if (-not (Test-Path $venvPy)) {
            Write-Step "Creating Python virtual environment (.venv)..."
            & $pyExe -m venv $venvDir
            if ($LASTEXITCODE -ne 0) { throw "Failed creating virtual environment." }
        }
        $reqFile = if ($Edition -eq 'agystorm') { 'requirements-storm.txt' } else { 'requirements.txt' }
        $reqPath = Join-Path $InstallDir $reqFile
        if (Test-Path $reqPath) {
            Write-Step "Installing Python dependencies ($reqFile)..."
            & $venvPy -m pip install --upgrade pip --quiet --disable-pip-version-check
            & $venvPy -m pip install -r $reqPath --disable-pip-version-check
            if ($LASTEXITCODE -ne 0) { throw "pip install failed for $reqFile" }
            Write-Ok "Dependencies installed"
        }
    } else {
        Write-Warn "Skipped virtualenv & pip install (-SkipVenv)"
    }

    # Speech models
    if (-not $NoModels -and -not $SkipVenv -and $Models.Trim().ToLower() -ne 'none') {
        $wantList = @()
        $tokens = ($Models -split ',') | ForEach-Object { $_.Trim().ToLower() }
        if ($tokens -contains 'tinyasr') { $wantList += @('tinyasr_en_ru_uk', 'tinyasr_tinylid', 'silero_vad_v5') }
        if ($tokens -contains 'silero') {
            if ($Edition -eq 'agystorm') { $wantList += 'ru_RU-irina-medium' } else { $wantList += 'silero_v5_ru' }
        }
        if ($tokens -contains 'piper') { $wantList += 'ru_RU-irina-medium' }
        $wantList = $wantList | Select-Object -Unique
        if ($wantList.Count -gt 0) {
            Write-Step ("Downloading speech models: " + ($wantList -join ', ') + "...")
            $pyIds = ($wantList | ForEach-Object { "'$_'" }) -join ','
            $dlScript = "import sys; sys.path.insert(0, r'$InstallDir'); from core.models_downloader import ModelDownloader, MODEL_CATALOG; dl = ModelDownloader(r'$InstallDir\models'); ids = [$pyIds]; [print('  ->', m) or dl._run_download(m, MODEL_CATALOG[m]) for m in ids if m in MODEL_CATALOG]"
            & $venvPy -c $dlScript
            if ($LASTEXITCODE -eq 0) {
                Write-Ok "Speech models ready"
            } else {
                Write-Warn "Some speech models could not be downloaded now; you can install them anytime in AgyHub -> Settings."
            }
        }
    }

    # AgyConsole sidecar plugin
    if ($moduleMap['agyConsole']) {
        Install-AgyConsolePlugin $payloadRoot
    }

    # Antigravity MCP registration
    if (-not $NoMcp) {
        Register-McpServer $InstallDir
    }

    # Shortcuts
    if (-not $NoShortcuts) {
        Create-AppShortcuts $InstallDir $Edition ([bool]$Autostart)
    }

    Write-Host ""
    Write-Ok "Project AGY v$InstallerVersion ($Edition) installed successfully!"
    Write-Host "  Folder:  $InstallDir" -ForegroundColor Gray
    Write-Host "  AgyHub:  http://127.0.0.1:8765/" -ForegroundColor Gray
    Write-Host "  Update:  $InstallDir\Update Project AGY.bat" -ForegroundColor Gray
    Write-Host ""
} catch {
    Write-Err $_.Exception.Message
    exit 1
} finally {
    if (Test-Path $tmpWork) {
        Remove-Item $tmpWork -Recurse -Force -ErrorAction SilentlyContinue
    }
}
