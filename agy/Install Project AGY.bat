@echo off
title Project AGY Setup v2.4.7.3
cd /d "%~dp0"
if exist "installer\ProjectAGY-Setup.ps1" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\ProjectAGY-Setup.ps1" %*
) else if exist "..\installer\ProjectAGY-Setup.ps1" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0..\installer\ProjectAGY-Setup.ps1" %*
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex"
)
