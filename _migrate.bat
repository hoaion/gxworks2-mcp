@echo off
rem One-time setup after moving the package to this folder (non-interactive, log in _migrate_log.txt)
cd /d "%~dp0"
echo Installing gxworks2-mcp in %CD% ... please wait
call install.bat --client claude-desktop --yes < nul > _migrate_log.txt 2>&1
".venv\Scripts\python.exe" doctor.py < nul >> _migrate_log.txt 2>&1
echo Done. >> _migrate_log.txt
