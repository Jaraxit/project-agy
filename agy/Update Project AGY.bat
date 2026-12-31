@echo off
chcp 65001 >nul
title Project AGY Updater
cd /d "%~dp0"
echo.
echo   === Project AGY Self-Updater ===
echo.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" project_agy.py --update
) else (
    python project_agy.py --update
)
set RC=%ERRORLEVEL%
echo.
if %RC% NEQ 0 (
    echo   [!] Update exited with code %RC%.
) else (
    echo   [OK] Done.
)
pause
exit /b %RC%
