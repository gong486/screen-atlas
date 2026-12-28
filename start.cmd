@echo off
cd /d "%~dp0"
if exist "..\ScreenAtlas\web\posters" (
  python -B server.py --media "..\ScreenAtlas"
) else (
  python -B server.py
)
if errorlevel 1 pause
