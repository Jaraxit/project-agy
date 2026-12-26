@echo off
setlocal
set "HUB_DIR=%~dp0"
set "AGY_ROOT=%HUB_DIR%.."
set "CFG_PATH=%AGY_ROOT%\data\config.json"
set "PORT=8765"
set "EDITION=agy"

if exist "%CFG_PATH%" (
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "try { $c = Get-Content -Raw -LiteralPath $env:CFG_PATH | ConvertFrom-Json; $p = $c.port; if ($p -is [int] -and $p -ge 1 -and $p -le 65535) { $p } else { 8765 } } catch { 8765 }"`) do (
        set "PORT=%%P"
    )
    for /f "usebackq delims=" %%E in (`powershell -NoProfile -Command "try { $e = [string](Get-Content -Raw -LiteralPath $env:CFG_PATH | ConvertFrom-Json).edition; if ($e -eq 'agystorm') { 'agystorm' } else { 'agy' } } catch { 'agy' }"`) do (
        set "EDITION=%%E"
    )
)
echo %PORT%| findstr /r "^[0-9][0-9]*$" >nul || set "PORT=8765"

set "LAUNCHER_VBS=%AGY_ROOT%\Start Project AGY.vbs"
if /I "%EDITION%"=="agystorm" (
    if exist "%AGY_ROOT%\Start Project AGYstorm.vbs" set "LAUNCHER_VBS=%AGY_ROOT%\Start Project AGYstorm.vbs"
)

powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri ('http://127.0.0.1:' + $env:PORT + '/health') -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 300) { exit 0 } else { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
    if exist "%LAUNCHER_VBS%" (
        powershell -NoProfile -Command "try { Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = ('wscript.exe \"' + $env:LAUNCHER_VBS + '\"'); CurrentDirectory = $env:AGY_ROOT } | Out-Null } catch { Start-Process wscript.exe -ArgumentList ('\"' + $env:LAUNCHER_VBS + '\"') -WorkingDirectory $env:AGY_ROOT }"
        for /L %%I in (1,1,12) do (
            powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri ('http://127.0.0.1:' + $env:PORT + '/health') -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 300) { exit 0 } else { exit 1 } } catch { exit 1 }"
            if not errorlevel 1 goto server_ready
            timeout /t 1 /nobreak >nul
        )
    )
)
:server_ready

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
