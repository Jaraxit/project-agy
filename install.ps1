#Requires -Version 5.1
<#
.SYNOPSIS
    Project AGY / AGYstorm v2.4.7.1 - Official Windows Console Installer.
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
    [switch]$NoAgyHubShortcut,
    [switch]$Autostart,
    [switch]$Gui,
    [switch]$Silent,
    [switch]$Uninstall,
    [switch]$SkipVenv,
    [string]$SourceDir = '',
    [string]$SetupLog = '',
    [string]$Version = 'latest',
    [string]$Repo = 'Jaraxit/project-agy'
)

$ErrorActionPreference = 'Stop'
if ($SetupLog) { Start-Transcript -LiteralPath $SetupLog -Append | Out-Null }
$InstallerVersion = '2.4.7.1'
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

# Only files copied by Setup are owned by Setup. Never recursively delete an install directory.
function Assert-NoRedirect([string]$Path) {
    $part = [IO.Path]::GetFullPath($Path)
    while ($part) {
        $entry = Get-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
        if ($entry -and ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Refusing redirected path: $part"
        }
        $part = [IO.Path]::GetDirectoryName($part)
    }
}

function Get-InstallRoot([string]$Path) {
    if ($Path -notmatch '^[A-Za-z]:[\\/]' -or $Path -match '[. ]([\\/]|$)') { throw 'Choose an absolute local installation path.' }
    $full = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    if ($full.Length -le 3 -or $full.Substring(2) -match '[:*?]') {
        throw 'Choose a dedicated subfolder for Project AGY.'
    }
    foreach ($special in @($env:USERPROFILE,$env:APPDATA,$env:LOCALAPPDATA,$env:ProgramFiles,
            $env:SystemRoot,$env:TEMP,[Environment]::GetFolderPath('Desktop'),
            [Environment]::GetFolderPath('MyDocuments'),[Environment]::GetFolderPath('UserProfile'))) {
        if ($special -and ($special -eq $full -or $special.StartsWith($full + '\', [StringComparison]::OrdinalIgnoreCase))) {
            throw "Not a dedicated installation directory: $full"
        }
    }
    Assert-NoRedirect $full
    return $full
}

function Get-ManagedPath([string]$Root, [string]$Name) {
    $name = $Name.Replace('/', '\')
    if (!$name -or $name -match '(^\\|[:*?]|(^|\\)\.{1,2}(\\|$)|[. ](\\|$))' -or
        $name -match '^(data|models|\.venv|\.git|\.agy-install\.json)(\\|$)') {
        throw "Invalid package path: $name"
    }
    $path = [IO.Path]::GetFullPath([IO.Path]::Combine($Root, $name))
    if (!$path.StartsWith($Root + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid package path.' }
    Assert-NoRedirect $path
    return $path
}

function Remove-OwnedShortcuts([string]$Root) {
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Project AGY'
    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in @($menu,[Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Startup'))) {
        if (!$folder) { continue }
        foreach ($name in @('Project AGY','Project AGYstorm','AgyHub','Stop Project AGY','Stop Project AGYstorm','Update Project AGY')) {
            $file = Join-Path $folder "$name.lnk"
            if (!(Test-Path -LiteralPath $file -PathType Leaf)) { continue }
            $link = $shell.CreateShortcut($file)
            if ($link.WorkingDirectory.TrimEnd('\') -eq $Root) {
                Remove-Item -LiteralPath $file -Force
            }
        }
    }
}

function Invoke-Uninstall {
    $marker = Join-Path $InstallDir '.agy-install.json'
    Assert-NoRedirect $marker
    if (!(Test-Path -LiteralPath $marker -PathType Leaf)) {
        throw 'No Project AGY install manifest here. Run the new installer once to register a legacy installation.'
    }
    $manifest = Get-Content -LiteralPath $marker -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.product -cne 'Jaraxit/project-agy' -or $manifest.root -ne $InstallDir -or
        $manifest.schema -ne 1 -or 'project_agy.py' -notin $manifest.files.path) {
        throw 'Installation identity or location does not match.'
    }
    # Preflight the complete plan before changing anything.
    $plan = foreach ($record in $manifest.files) {
        $target = Get-ManagedPath $InstallDir $record.path
        if ($record.sha256 -notmatch '^[0-9a-f]{64}$') { throw 'Invalid install manifest.' }
        if (Test-Path -LiteralPath $target -PathType Leaf) {
            if ((Get-FileSha256 $target) -eq $record.sha256) {
                $target
            } else { Write-Warn "Keeping modified file $target" }
        }
    }
    if (!$Silent -and (Read-Host "Remove managed files in '$InstallDir'? Settings, models and virtual environment will be kept [y/N]") -notmatch '^(y|yes|д|да)$') {
        return
    }
    $dirs = @{}
    foreach ($target in $plan) {
        Remove-Item -LiteralPath $target -Force
        $dir = [IO.Path]::GetDirectoryName($target)
        while ($dir -and $dir -ne $InstallDir) {
            $dirs[$dir] = $true
            $dir = [IO.Path]::GetDirectoryName($dir)
        }
    }
    foreach ($dir in ($dirs.Keys | Sort-Object Length -Descending)) {
        try { [IO.Directory]::Delete($dir, $false) } catch [IO.IOException] { } # Nonempty or in use.
    }
    if ($manifest.shortcuts) { Remove-OwnedShortcuts $InstallDir }
    Remove-Item -LiteralPath $marker -Force
    Write-Ok 'Removed managed application files. Kept user data, models, virtual environment and external integrations.'
}

function Copy-ManagedFile([string]$Source, [string]$Relative) {
    $target = Get-ManagedPath $InstallDir $Relative
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
    Copy-Item -LiteralPath $Source -Destination $target -Force
    $script:OwnedFiles[$Relative] = @{path=$Relative; sha256=(Get-FileSha256 $target)}
}

function Copy-TreePreservingUserData([string]$SrcDir, [string]$Prefix = '') {
    foreach ($item in (Get-ChildItem -LiteralPath $SrcDir -Force)) {
        if ($item.Name -in @('data','models','.venv','.git','__pycache__','node_modules','.agy-install.json','.agy-venv','AgyPhone.apk')) { continue }
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Invalid source entry: $($item.Name)" }
        $rel = $Prefix + $item.Name
        if ($item.PSIsContainer) {
            Copy-TreePreservingUserData $item.FullName ($rel + '\')
        } else {
            Copy-ManagedFile $item.FullName $rel
        }
    }
}

function Save-InstallManifest {
    $dest = Join-Path $InstallDir '.agy-install.json'
    Assert-NoRedirect $dest
    $owned = [ordered]@{
        schema=1; product='Jaraxit/project-agy'; root=$InstallDir
        shortcuts=(!$NoShortcuts); files=@($script:OwnedFiles.Values | Sort-Object path)
    }
    $temp = Join-Path $InstallDir ([IO.Path]::GetRandomFileName())
    [IO.File]::WriteAllText($temp, ($owned | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $temp -Destination $dest -Force
}

function Get-FileSha256([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    try {
        $sha = [Security.Cryptography.SHA256]::Create()
        try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
        finally { $sha.Dispose() }
    } finally { $stream.Dispose() }
}

function Assert-FileDigest([string]$File, [string]$Expected) {
    $hex = $Expected -replace '^sha256:', ''
    if ($hex -notmatch '^[0-9a-f]{64}$' -or (Get-FileSha256 $File) -ne $hex) {
        throw "SHA-256 mismatch or missing digest: $([IO.Path]::GetFileName($File))"
    }
}

function Install-PhoneApk([string]$Source) {
    $metaPath = Join-Path $Source 'apk_meta.json'
    if (!(Test-Path -LiteralPath $metaPath -PathType Leaf)) { Write-Warn 'No AgyPhone metadata in this version.'; return }
    $meta = Get-Content -LiteralPath $metaPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($meta.versionName -notmatch '^\d+(\.\d+){1,3}$') { throw 'Invalid AgyPhone version.' }
    $bundled = Join-Path $Source 'AgyPhone.apk'
    $existing = Join-Path $InstallDir 'AgyPhone.apk'
    if (Test-Path -LiteralPath $bundled -PathType Leaf) {
        Assert-FileDigest $bundled $meta.sha256
        Copy-ManagedFile $bundled 'AgyPhone.apk'
    } elseif ((Test-Path -LiteralPath $existing -PathType Leaf) -and (Get-FileSha256 $existing) -eq $meta.sha256) {
        Write-Ok 'AgyPhone APK already matches this release.'
    } else {
        $url = "https://github.com/$Repo/releases/download/v$($meta.versionName)/AgyPhone.apk"
        $download = Join-Path $tmpWork 'AgyPhone.apk'
        try {
            Invoke-WebRequest -Uri $url -UseBasicParsing -OutFile $download -TimeoutSec 90
        } catch {
            Write-Warn "AgyPhone download failed. Get the signed APK from $url"
            $script:Warnings = $true
            return
        }
        Assert-FileDigest $download $meta.sha256
        Copy-ManagedFile $download 'AgyPhone.apk'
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

function Download-ReleasePayload([string]$TmpRoot) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $headers = @{ 'User-Agent' = "ProjectAGY-Installer/$InstallerVersion" }
    $zipPath = Join-Path $TmpRoot 'project-agy.zip'
    $asset = $null
    if ($Version -eq 'main') {
        $zipUrl = "https://github.com/$Repo/archive/refs/heads/main.zip"
    } else {
        $selector = if ($Version -eq 'latest') { 'latest' } else { 'tags/' + [Uri]::EscapeDataString($Version) }
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/$selector" -Headers $headers -TimeoutSec 20
        if (!$rel.tag_name -or ($Version -ne 'latest' -and $rel.tag_name -cne $Version)) {
            throw "Could not resolve requested release '$Version'."
        }
        $script:SelectedTag = $rel.tag_name
        $expected = "Project-AGY-Windows-$($rel.tag_name.TrimStart('v')).zip"
        $asset = $rel.assets | Where-Object { $_.name -eq $expected } | Select-Object -First 1
        if ($asset) {
            $zipUrl = $asset.browser_download_url
        } else {
            Write-Warn 'No packaged Windows ZIP. Using the source archive for this exact tag without a release digest.'
            $zipUrl = $rel.zipball_url
        }
        Write-Ok "Selected release: $($rel.tag_name)"
    }
    Write-Step "Downloading package..."
    Invoke-WebRequest -Uri $zipUrl -Headers $headers -OutFile $zipPath -UseBasicParsing
    if ($asset) {
        Assert-FileDigest $zipPath $asset.digest
        Write-Ok 'Windows archive SHA-256 verified'
    }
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
    foreach ($item in (Get-ChildItem -LiteralPath $src -Force)) {
        Copy-Item -LiteralPath $item.FullName -Destination $dst -Recurse -Force
    }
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
            throw "Existing mcp_config.json is invalid. Original left untouched. Retry with -NoMcp."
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

function Create-Shortcut([string]$LnkPath, [string]$TargetPath, [string]$Arguments, [string]$WorkDir, [string]$IconPath, [string]$Desc, [int]$WindowStyle = 1) {
    $ws = New-Object -ComObject WScript.Shell
    $sc = $ws.CreateShortcut($LnkPath)
    $sc.TargetPath = $TargetPath
    if ($Arguments) { $sc.Arguments = $Arguments }
    $sc.WorkingDirectory = $WorkDir
    $sc.WindowStyle = $WindowStyle
    if ($IconPath -and (Test-Path $IconPath)) { $sc.IconLocation = "$IconPath,0" }
    if ($Desc) { $sc.Description = $Desc }
    $sc.Save()
}

function Create-AgyHubDesktopShortcut([string]$TargetDir, [string]$Ed) {
    $isStorm = ($Ed -eq 'agystorm')
    $hubDir = Join-Path $TargetDir 'desktop-hub'
    $hubBat = Join-Path $hubDir 'Launch AgyHub Desktop.bat'
    $hubIcon = if ($isStorm) { Join-Path $TargetDir 'assets\agystorm.ico' } else { Join-Path $hubDir 'icon.ico' }
    if (-not (Test-Path $hubIcon)) { $hubIcon = Join-Path $hubDir 'icon.ico' }
    $desktop = [Environment]::GetFolderPath('Desktop')
    if (Test-Path $hubBat) {
        Create-Shortcut (Join-Path $desktop 'AgyHub.lnk') $hubBat '' $hubDir $hubIcon 'AgyHub — Project AGY Desktop (Electron)' 7
        Write-Ok "Created AgyHub (Electron) Desktop shortcut"
    } else {
        Write-Warn "desktop-hub\Launch AgyHub Desktop.bat not found; skipped AgyHub Desktop shortcut."
    }
}

function Create-AppShortcuts([string]$TargetDir, [string]$Ed, [bool]$AddAutostart) {
    $isStorm = ($Ed -eq 'agystorm')
    $appName = if ($isStorm) { 'Project AGYstorm' } else { 'Project AGY' }
    $startVbs = Join-Path $TargetDir $(if ($isStorm) { 'Start Project AGYstorm.vbs' } else { 'Start Project AGY.vbs' })
    $stopBat = Join-Path $TargetDir $(if ($isStorm) { 'Stop Project AGYstorm.bat' } else { 'Stop Project AGY.bat' })
    $updBat = Join-Path $TargetDir 'Update Project AGY.bat'
    $icon = Join-Path $TargetDir $(if ($isStorm) { 'assets\agystorm.ico' } else { 'desktop-hub\icon.ico' })
    $hubBat = Join-Path $TargetDir 'desktop-hub\Launch AgyHub Desktop.bat'

    $startMenuDir = Join-Path ([Environment]::GetFolderPath('Programs')) 'Project AGY'
    New-Item -ItemType Directory -Force -Path $startMenuDir | Out-Null
    Create-Shortcut (Join-Path $startMenuDir "$appName.lnk") 'wscript.exe' "`"$startVbs`"" $TargetDir $icon "$appName v$InstallerVersion"
    if (Test-Path $hubBat) {
        Create-Shortcut (Join-Path $startMenuDir 'AgyHub.lnk') $hubBat '' (Join-Path $TargetDir 'desktop-hub') $icon 'AgyHub — Project AGY Desktop (Electron)' 7
    } else {
        Create-Shortcut (Join-Path $startMenuDir 'AgyHub.lnk') 'http://127.0.0.1:8765/' '' $TargetDir $icon 'Open AgyHub Control Panel'
    }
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

$InstallDir = Get-InstallRoot $InstallDir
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
    if (-not $NoAgyHubShortcut) {
        $hubIn = Read-Host "Create AgyHub (Electron) shortcut on Desktop? [Y/n]"
        if ($hubIn -match '^(n|no|н|нет)$') { $NoAgyHubShortcut = $true }
    }
    Write-Host ""
}

$InstallDir = Get-InstallRoot $InstallDir
if ($Repo -notmatch '^[\w.-]+/[\w.-]+$') { throw 'Invalid GitHub repository.' }
$script:OwnedFiles = @{}
$script:Warnings = $false
$script:SelectedTag = $null
$moduleMap = Resolve-ModuleSet $Modules
$tmpWork = Join-Path $env:TEMP ("project_agy_install_" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $tmpWork | Out-Null

try {
    $pyExe = $null
    if (-not $SkipVenv) {
        $pyExe = Ensure-Python
    }

    if (-not [string]::IsNullOrWhiteSpace($SourceDir)) {
        if (-not (Test-Path -LiteralPath $SourceDir)) { throw "SourceDir not found: $SourceDir" }
        $payloadRoot = (Resolve-Path -LiteralPath $SourceDir).Path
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

    $versionFile = Join-Path $agySrc 'core\__init__.py'
    $match = [regex]::Match([IO.File]::ReadAllText($versionFile), '(?m)^__version__\s*=\s*["'']([^"'']+)')
    $payloadVersion = $match.Groups[1].Value
    if (!$payloadVersion -or ($SelectedTag -and $SelectedTag.TrimStart('v') -ne $payloadVersion)) {
        throw 'Package version does not match the requested release.'
    }
    if ($InstallDir -eq $payloadRoot -or $InstallDir -eq $agySrc -or $InstallDir.StartsWith($agySrc + '\',[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose an installation folder outside the package.'
    }
    if ((Test-Path -LiteralPath $InstallDir) -and !(Test-Path -LiteralPath (Join-Path $InstallDir 'project_agy.py')) -and
        (Get-ChildItem -LiteralPath $InstallDir -Force | Select-Object -First 1)) {
        throw 'Use an empty folder or an existing Project AGY installation.'
    }
    if ($moduleMap['agyPhone'] -and (Test-Path -LiteralPath (Join-Path $agySrc 'AgyPhone.apk'))) {
        $apkMeta = Get-Content -LiteralPath (Join-Path $agySrc 'apk_meta.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        Assert-FileDigest (Join-Path $agySrc 'AgyPhone.apk') $apkMeta.sha256
    }
    foreach ($sub in @('data','data\config.json','models','.venv','.venv\Scripts\python.exe','.agy-install.json','.agy-venv','AgyPhone.apk')) {
        Assert-NoRedirect (Join-Path $InstallDir $sub)
    }
    [void][IO.Directory]::CreateDirectory($InstallDir)
    Write-Step "Copying Project AGY $payloadVersion to '$InstallDir' (preserving data/ and models/)..."
    Copy-TreePreservingUserData $agySrc
    $instSrc = Join-Path $payloadRoot 'installer'
    if (Test-Path -LiteralPath $instSrc) { Copy-TreePreservingUserData $instSrc 'installer\' }
    foreach ($helper in @('install.ps1','Install Project AGY.bat')) {
        $hp = Join-Path $payloadRoot $helper
        if (Test-Path -LiteralPath $hp) { Copy-ManagedFile $hp $helper }
    }
    if ($moduleMap['agyPhone']) { Install-PhoneApk $agySrc }
    Assert-FileDigest (Join-Path $InstallDir 'core\__init__.py') (Get-FileSha256 $versionFile)
    if (!$SkipVenv) {
        $venvFlag = Join-Path $tmpWork '.agy-venv'
        [IO.File]::WriteAllText($venvFlag, 'Use local Python')
        Copy-ManagedFile $venvFlag '.agy-venv'
    }
    Save-InstallManifest
    Write-Ok "Core files installed"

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
            $dlScript = @'
import sys
sys.path.insert(0, sys.argv[1])
from core.models_downloader import MODEL_CATALOG, ModelDownloader
from pathlib import Path
dl = ModelDownloader(Path(sys.argv[1]) / 'models')
failed = []
for mid in sys.argv[2:]:
    print('  ->', mid, flush=True)
    if mid in MODEL_CATALOG:
        dl._run_download(mid, MODEL_CATALOG[mid])
    item = next((v for v in dl.status()['items'] if v['id'] == mid), {})
    if not item.get('installed') or item.get('state') != 'done':
        failed.append(mid)
        print('  Failed:', mid, item.get('error', 'Unknown model'))
sys.exit(1 if failed else 0)
'@
            & $venvPy -c $dlScript $InstallDir @wantList
            if ($LASTEXITCODE -eq 0) {
                Write-Ok "Speech models ready"
            } else {
                $script:Warnings = $true
                Write-Warn "Retry the failed speech models in AgyHub Settings."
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
    if (-not $NoAgyHubShortcut) {
        Create-AgyHubDesktopShortcut $InstallDir $Edition
    }

    Write-Host ""
    if ($script:Warnings) {
        Write-Warn "Project AGY v$payloadVersion ($Edition) installed with warnings. See the failed downloads above."
    } else {
        Write-Ok "Project AGY v$payloadVersion ($Edition) installed successfully!"
    }
    Write-Host "  Folder:  $InstallDir" -ForegroundColor Gray
    Write-Host "  AgyHub:  http://127.0.0.1:8765/" -ForegroundColor Gray
    Write-Host "  Update:  $InstallDir\Update Project AGY.bat" -ForegroundColor Gray
    Write-Host ""
    if ($script:Warnings) { exit 2 }
} catch {
    Write-Err $_.Exception.Message
    exit 1
} finally {
    if (Test-Path $tmpWork) {
        Remove-Item -LiteralPath $tmpWork -Recurse -Force -ErrorAction SilentlyContinue
    }
}
