@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"

set "PYEXE=%~dp0.venv\Scripts\python.exe"
if exist "%PYEXE%" goto :found
if exist "%~dp0.venv\" goto :agy_python_missing
if exist "%~dp0.agy-venv" goto :agy_python_missing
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
if not exist "%PYEXE%" (
    echo [ERROR] Python executable not found!
    pause
    exit /b 1
)

echo Starting Project AGY...
"%PYEXE%" "%~dp0project_agy.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo [ERROR] Project AGY exited with code %RC%.
    pause
)
exit /b %RC%

:agy_python_missing
echo Project AGY virtual environment is missing or incomplete. Run Setup to repair it.
exit /b 1
