@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   GX Works2 MCP server - installer
echo ============================================
echo Folder: %CD%
echo (Keep this folder where it is. If you move it, run install.bat again.)
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [!] Python not found. Install Python 3.10+ ^(64-bit^) from https://www.python.org/downloads/
  echo     and tick "Add python.exe to PATH" during setup. Then run install.bat again.
  pause
  exit /b 1
)

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo [!] Python 3.10 or newer is required.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating virtual environment .venv ...
  %PY% -m venv .venv
  if errorlevel 1 ( echo [!] Could not create .venv & pause & exit /b 1 )
) else (
  echo [1/4] Virtual environment already exists.
)

echo [2/4] Installing packages ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 ( echo [!] Package installation failed & pause & exit /b 1 )

echo [3/4] Self test ...
".venv\Scripts\python.exe" -m gxworks2_mcp --selftest
if errorlevel 1 ( echo [!] Self test failed & pause & exit /b 1 )
".venv\Scripts\python.exe" -c "import pywinauto, win32gui; print('Windows automation libraries OK')"
if errorlevel 1 ( echo [!] pywinauto / pywin32 not working & pause & exit /b 1 )

echo.
echo [4/4] Register the server with your AI agents
rem Pass options through, e.g. install.bat --client claude-desktop --yes (no questions)
".venv\Scripts\python.exe" register.py %*

echo.
echo Done. See README.md (English) or README_VI.md (Tieng Viet).
echo Ready-made configs for other agents: mcp-config-examples\
pause
