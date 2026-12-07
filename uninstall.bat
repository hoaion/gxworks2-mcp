@echo off
rem Remove the gxworks2 entry from every detected AI agent (backups are kept).
rem Afterwards you can delete this folder.
cd /d "%~dp0"
".venv\Scripts\python.exe" register.py --remove --all-detected
pause
