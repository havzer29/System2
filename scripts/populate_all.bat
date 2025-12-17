@echo off
REM ============================================================
REM AI/DC Radar - Initial Data Population
REM Run this once to initialize all data, models, and signals
REM ============================================================

cd /d %~dp0..
call .venv-trading\Scripts\activate

echo.
echo ============================================================
echo   AI/DC Radar - Initial Data Population
echo ============================================================
echo.
echo This will:
echo   - Fetch news from NewsAPI
echo   - Build impact scores
echo   - Create training datasets
echo   - Train prediction models
echo   - Generate trading signals
echo.
echo This may take several minutes...
echo.

python populate_data.py

echo.
echo ============================================================
echo   populate_data.py finished!
echo ============================================================
echo.
echo You can now run:
echo   - scripts\run_dashboard.bat to view the UI
echo   - scripts\daily_update.bat for daily updates
echo.
pause
