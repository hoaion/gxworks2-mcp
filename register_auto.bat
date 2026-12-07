@echo off
rem Register with Claude Desktop only (no questions).
cd /d "%~dp0"
".venv\Scripts\python.exe" register.py --client claude-desktop --yes
pause
