@echo off
REM ============================================================
REM AI/DC Radar - Dashboard Server
REM Starts the web UI on http://localhost:3000
REM ============================================================

cd /d %~dp0..
call .venv-trading\Scripts\activate

echo.
echo ============================================================
echo   AI/DC Radar - Starting Dashboard
echo ============================================================
echo.
echo Server starting on: http://localhost:3000
echo.
echo Press Ctrl+C to stop the server.
echo.

python unified_system.py --mode server --port 3000

echo.
echo Server stopped.
pause
