@echo off
rem ELYSIA one-click set-up. Safe to run again: it only does what is missing.
rem   setup.cmd          install or update, download voice models, make phrase clips
rem   setup.cmd --force  also redo the theme, the 3D model and the phrase clips
setlocal
cd /d "%~dp0"

echo [1/4] Finding Python 3.12 or newer...
set "PY="
py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.12 or newer was not found. Install it from https://www.python.org/downloads/ and run setup.cmd again.
  goto :fail
)

echo [2/4] Preparing the private Python environment (core\.venv)...
if not exist "core\.venv\Scripts\python.exe" (
  %PY% -m venv core\.venv || goto :fail
)
set "VPY=core\.venv\Scripts\python.exe"
rem Always "python -m pip": Windows Application Control can block pip.exe.
"%VPY%" -m pip install --disable-pip-version-check -q -e ".\core[voice,assets,camera]" || goto :fail

echo [3/4] Your settings file (.env)...
if not exist ".env" (
  copy /y ".env.example" ".env" >nul
  echo Created .env. Fill in what you have ^(all optional^), save, close Notepad, and set-up continues.
  notepad ".env"
)

echo [4/4] Theme, 3D model, voice models and phrase clips...
"%VPY%" -m elysia.setup %*
if errorlevel 1 (
  echo.
  echo Some steps need attention ^(see above^). ELYSIA still runs without them; fix and run setup.cmd again.
) else (
  echo.
  echo All set. Start ELYSIA with start.cmd
)
pause
exit /b 0

:fail
echo.
echo Set-up stopped. Nothing was half-installed; fix the message above and run setup.cmd again.
pause
exit /b 1
