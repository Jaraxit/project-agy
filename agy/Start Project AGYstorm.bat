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
"%PYEXE%" "%~dp0project_agy.py" --edition agystorm %*
