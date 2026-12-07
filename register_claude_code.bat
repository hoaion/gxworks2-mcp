@echo off
rem Dang ky MCP gxworks2 voi Claude Code (can lenh "claude" tren PATH)
cd /d "%~dp0"
".venv\Scripts\python.exe" register.py --client claude-code --yes
pause
