@echo off
setlocal
cd /d "%~dp0"

rem ---- pick interpreter: bundled portable Python first ----
set "PYEXE="
if exist ".runtime\python-embed\python.exe" set "PYEXE=.runtime\python-embed\python.exe"
if not defined PYEXE (
  where python >nul 2>nul && set "PYEXE=python"
)
if not defined PYEXE (
  echo.
  echo   [ERROR] No Python interpreter found.
  echo   - bundled runtime missing: .runtime\python-embed\python.exe
  echo   - system Python 3.10+ not installed either
  echo.
  pause
  exit /b 1
)

set PYTHONUTF8=1
echo ============================================================
echo   Unified Bot Suite - Local Console
echo   Open in browser : http://127.0.0.1:8765
echo   Stop service    : Ctrl + C in this window
echo ============================================================
echo.

"%PYEXE%" start.py %*
if errorlevel 1 (
  echo.
  echo   Failed to start. See the error above.
  pause
)

endlocal
