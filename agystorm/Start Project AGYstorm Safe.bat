@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PROJECT_AGY_EDITION=agystorm
set PROJECT_AGY_THEME=agystorm
set PROJECT_AGY_CPU_ONLY=1
set PROJECT_AGY_LOW_SPEC=1
set PROJECT_AGY_DISABLE_XHIGH=1
python.exe "%~dp0project_agy.py" --no-overlay %*
pause
