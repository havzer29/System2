@echo off
REM ============================================================
REM AI/DC Radar - Daily Update Pipeline
REM Run this daily to refresh data, signals, and KPIs
REM ============================================================

cd /d %~dp0..
call .venv-trading\Scripts\activate

echo.
echo ============================================================
echo   AI/DC Radar - Daily Update
echo ============================================================
echo.
echo Updating news, prices, signals, and KPIs...
echo.

python daily_update.py

echo.
echo ============================================================
echo   daily_update.py finished!
echo ============================================================
echo.
pause
