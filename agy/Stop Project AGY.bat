@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYEXE="
for %%V in (Python315 Python314 Python313 Python312) do (
    if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\%%V\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\%%V\python.exe"
    if not defined PYEXE if exist "%ProgramFiles%\%%V\python.exe" set "PYEXE=%ProgramFiles%\%%V\python.exe"
)
if not defined PYEXE (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        echo %%I | findstr /i "WindowsApps" >nul
        if errorlevel 1 if not defined PYEXE set "PYEXE=%%I"
    )
)
if not defined PYEXE (
    for /f "delims=" %%I in ('where py 2^>nul') do (
        if not defined PYEXE set "PYEXE=%%I"
    )
)

if not exist "%~dp0data\runtime.json" (
    echo Project AGY is not running ^(no data\runtime.json^).
    exit /b 0
)

if not defined PYEXE (
    echo Python 3.12+ not found.
    exit /b 1
)
if not exist "%PYEXE%" (
    echo Python executable missing: %PYEXE%
    exit /b 1
)

if /i "%PYEXE:~-6%"=="py.exe" (
    "%PYEXE%" -3 -c "import os, sys; root=os.getcwd(); sys.path.insert(0, root); from core import state, config; r = state.stop_running_instance(config.paths.RUNTIME_PATH, timeout=6.0, verify_substring='project_agy'); print(r); sys.exit(0 if r.get('ok') else 1)"
) else (
    "%PYEXE%" -c "import os, sys; root=os.getcwd(); sys.path.insert(0, root); from core import state, config; r = state.stop_running_instance(config.paths.RUNTIME_PATH, timeout=6.0, verify_substring='project_agy'); print(r); sys.exit(0 if r.get('ok') else 1)"
)
exit /b %ERRORLEVEL%
