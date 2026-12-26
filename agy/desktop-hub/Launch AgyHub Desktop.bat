@echo off
setlocal
set "HUB_DIR=%~dp0"
set "CFG_PATH=%HUB_DIR%..\data\config.json"
set "PORT=8765"

if exist "%CFG_PATH%" (
    for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "try { $p = (Get-Content -Raw -LiteralPath $env:CFG_PATH | ConvertFrom-Json).port; if ($p -is [int] -and $p -ge 1 -and $p -le 65535) { $p } else { 8765 } } catch { 8765 }"`) do (
        set "PORT=%%P"
    )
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
