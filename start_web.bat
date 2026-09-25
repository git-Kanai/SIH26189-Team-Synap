@echo off
REM Starts the API and the web client, then opens the app in your browser.
REM Close the two black windows it opens to stop the servers.

cd /d "%~dp0"

start "Criminal Network Analysis - API" cmd /k "python -m uvicorn web.api.main:app --port 8000 --reload"
start "Criminal Network Analysis - Web" cmd /k "cd web\client && npm run dev -- --port 5173 --strictPort --host 127.0.0.1"

REM Give the dev server a moment to boot before opening the tab.
timeout /t 4 /nobreak >nul

start http://127.0.0.1:5173/
