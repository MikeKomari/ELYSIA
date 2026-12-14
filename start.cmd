@echo off
rem Start ELYSIA: runs the core and opens her page in your browser.
setlocal
cd /d "%~dp0"
if not exist "core\.venv\Scripts\python.exe" (
  echo ELYSIA is not set up yet. Run setup.cmd first.
  pause
  exit /b 1
)
"core\.venv\Scripts\python.exe" -m elysia --dev --open %*
if errorlevel 1 pause
