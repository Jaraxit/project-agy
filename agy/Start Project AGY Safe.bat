@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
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
if not exist "%PYEXE%" exit /b 1

:loop
"%PYEXE%" "%~dp0project_agy.py" %*
set "RC=%ERRORLEVEL%"
rem Exit cleanly on code 0 (normal shutdown or mutex already running)
if "%RC%"=="0" exit /b 0
rem Brief backoff before restarting after unexpected crash
if not exist "data\logs" mkdir "data\logs"
echo [%date% %time%] Project AGY crashed (code %RC%), restarting in 5s...>>"data\logs\watchdog.log"
timeout /t 5 /nobreak >nul
goto :loop
