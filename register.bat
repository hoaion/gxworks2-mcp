@echo off
rem Add / update the gxworks2 server in your AI agents (interactive).
cd /d "%~dp0"
".venv\Scripts\python.exe" register.py %*
pause
