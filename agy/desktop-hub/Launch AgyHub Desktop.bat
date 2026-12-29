@echo off
setlocal
set "HUB_DIR=%~dp0"
set "AGY_ROOT=%HUB_DIR%.."
set "CFG_PATH=%AGY_ROOT%\data\config.json"
set "PORT=8765"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; $port=8765; $ed='agy'; if (Test-Path -LiteralPath $env:CFG_PATH) { try { $c = Get-Content -Raw -LiteralPath $env:CFG_PATH | ConvertFrom-Json; if ($c.port -is [int] -and $c.port -ge 1 -and $c.port -le 65535) { $port = $c.port }; if ([string]$c.edition -eq 'agystorm') { $ed = 'agystorm' } } catch {} }; $health = 'http://127.0.0.1:' + $port + '/health'; function Test-Hub { try { $r = Invoke-WebRequest -Uri $health -UseBasicParsing -TimeoutSec 2; return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 300) } catch { return $false } }; if (-not (Test-Hub)) { $vbs = Join-Path $env:AGY_ROOT 'Start Project AGY.vbs'; if ($ed -eq 'agystorm') { $sv = Join-Path $env:AGY_ROOT 'Start Project AGYstorm.vbs'; if (Test-Path -LiteralPath $sv) { $vbs = $sv } }; if (Test-Path -LiteralPath $vbs) { try { Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = ('wscript.exe \"' + $vbs + '\"'); CurrentDirectory = $env:AGY_ROOT } | Out-Null } catch { Start-Process wscript.exe -ArgumentList ('\"' + $vbs + '\"') -WorkingDirectory $env:AGY_ROOT }; for ($i=0; $i -lt 12; $i++) { if (Test-Hub) { break }; Start-Sleep -Milliseconds 1000 } } }; Write-Output $port"`) do (
    set "PORT=%%P"
)
echo %PORT%| findstr /r "^[0-9][0-9]*$" >nul || set "PORT=8765"

if exist "%HUB_DIR%node_modules\electron\dist\electron.exe" (
    start "" "%HUB_DIR%node_modules\electron\dist\electron.exe" "%HUB_DIR%."
    exit /b 0
)

if exist "%HUB_DIR%node_modules\.bin\electron.cmd" (
    start "" /MIN /D "%HUB_DIR%" cmd /c ""%HUB_DIR%node_modules\.bin\electron.cmd" ."
    exit /b 0
)

if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "--app=http://127.0.0.1:%PORT%/" "--window-size=1280,820"
    exit /b 0
)

if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
    start "" "%ProgramFiles%\Google\Chrome\Application\chrome.exe" "--app=http://127.0.0.1:%PORT%/" "--window-size=1280,820"
    exit /b 0
)

start "" "http://127.0.0.1:%PORT%/"
exit /b 0
