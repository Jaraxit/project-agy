@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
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
if not defined PYEXE (
    echo Python 3.12+ not found.
    exit /b 1
)
if not exist "%PYEXE%" (
    echo Python executable missing: %PYEXE%
    exit /b 1
)
if /i "%PYEXE:~-6%"=="py.exe" (
    "%PYEXE%" -3 "%~dp0project_agy.py" --edition agystorm %*
) else (
    "%PYEXE%" "%~dp0project_agy.py" --edition agystorm %*
)
