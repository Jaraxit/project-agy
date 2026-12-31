@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"

set "PYEXE=%~dp0.venv\Scripts\python.exe"
if exist "%PYEXE%" goto :agy_python_ready
if exist "%~dp0.venv\" goto :agy_python_missing
if exist "%~dp0.agy-venv" goto :agy_python_missing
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
:agy_python_ready

if not defined PYEXE exit /b 1
if not exist "%PYEXE%" exit /b 1

set /a "CRASHES=0"
set /a "DELAY=5"
set /a "MAX_CRASHES=10"
set "LOGFILE=data\logs\watchdog.log"

:loop
if /i "%PYEXE:~-6%"=="py.exe" (
    "%PYEXE%" -3 "%~dp0project_agy.py" %*
) else (
    "%PYEXE%" "%~dp0project_agy.py" %*
)
set "RC=%ERRORLEVEL%"
rem Exit cleanly on code 0 (normal shutdown or mutex already running)
if "%RC%"=="0" exit /b 0
set /a "CRASHES+=1"
if not exist "data\logs" mkdir "data\logs"
rem Rotate watchdog.log once it exceeds ~1 MB
if exist "%LOGFILE%" (
    for %%F in ("%LOGFILE%") do if %%~zF GTR 1048576 move /y "%LOGFILE%" "%LOGFILE%.old" >nul 2>&1
)
if !CRASHES! GEQ !MAX_CRASHES! (
    echo [%date% %time%] Project AGY crashed !CRASHES! times ^(last code %RC%^), stopping watchdog.>>"%LOGFILE%"
    exit /b %RC%
)
echo [%date% %time%] Project AGY crashed ^(code %RC%, attempt !CRASHES!/!MAX_CRASHES!^), restarting in !DELAY!s...>>"%LOGFILE%"
timeout /t !DELAY! /nobreak >nul
set /a "DELAY=DELAY*2"
if !DELAY! GTR 60 set /a "DELAY=60"
goto :loop

:agy_python_missing
echo Project AGY virtual environment is missing or incomplete. Run Setup to repair it.
exit /b 1
