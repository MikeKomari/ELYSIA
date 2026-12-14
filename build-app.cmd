@echo off
rem Build the ELYSIA desktop app (ADR 0023). Run setup.cmd first.
rem Needs once: Node.js 20+, Rust (rustup), and Visual Studio Build Tools with "Desktop development with C++".
setlocal
cd /d "%~dp0"
where npm >nul 2>nul || (echo Node.js was not found. Install it from https://nodejs.org and run build-app.cmd again. & goto :fail)
where cargo >nul 2>nul || (echo Rust was not found. Install it from https://rustup.rs and run build-app.cmd again. & goto :fail)
if not exist "core\.venv\Scripts\python.exe" (echo ELYSIA is not set up yet. Run setup.cmd first. & goto :fail)

echo [1/2] Installing the build tool...
pushd ui
call npm install --no-fund --no-audit || (popd & goto :fail)
echo [2/2] Building the app (the first build takes several minutes)...
call npm run build || (popd & goto :fail)
popd
echo.
echo Done. The app is ui\src-tauri\target\release\elysia-desktop.exe
echo The installer is in ui\src-tauri\target\release\bundle\nsis
echo Keep the app inside this folder, or set ELYSIA_REPO to this folder, so it can find the core.
exit /b 0
:fail
echo Build stopped.
pause
exit /b 1
