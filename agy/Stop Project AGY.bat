@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYEXE="
for %%V in (Python315 Python314 Python313 Python312) do (
    if exist "%LOCALAPPDATA%\Programs\Python\%%V\python.exe" (
        set "PYEXE=%LOCALAPPDATA%\Programs\Python\%%V\python.exe"
        goto :found
    )
)
for /f "delims=" %%I in ('where python 2^>nul') do (
    set "PYEXE=%%I"
    goto :found
)
:found

if not exist "%~dp0data\runtime.json" (
    echo Project AGY is not running ^(no data\runtime.json^).
    exit /b 0
)

"%PYEXE%" -c "import os, sys; root=os.getcwd(); sys.path.insert(0, root); from core import state, config; r = state.stop_running_instance(config.paths.RUNTIME_PATH, timeout=6.0, verify_substring='project_agy'); print(r); sys.exit(0 if r.get('ok') else 1)"
exit /b %ERRORLEVEL%
