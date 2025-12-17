@echo off
REM ============================================================
REM AI/DC Radar - Environment Installation Script
REM Creates virtual environment and installs dependencies
REM ============================================================

REM Go to project root (this .bat is in scripts/, go up one level)
cd /d %~dp0..

echo.
echo ============================================================
echo   AI/DC Radar - Environment Setup
echo ============================================================
echo.

echo [1/4] Checking Python installation...
python --version
if %ERRORLEVEL% neq 0 (
    echo ERROR: Python is not installed or not in PATH.
    echo Please install Python 3.10+ and try again.
    pause
    exit /b 1
)

echo.
echo [2/4] Creating virtual environment .venv-trading...
if not exist ".venv-trading" (
    python -m venv .venv-trading
    echo     Virtual environment created.
) else (
    echo     Virtual environment already exists.
)

echo.
echo [3/4] Activating virtual environment...
call .venv-trading\Scripts\activate

echo.
echo [4/4] Installing requirements...
pip install --upgrade pip
pip install -r requirements.txt

echo.
echo ============================================================
echo   Environment ready!
echo ============================================================
echo.
echo Next steps:
echo   1. Configure NEWSAPI_KEY (see README_produit_v1.md)
echo   2. Run: scripts\populate_all.bat (first time)
echo   3. Run: scripts\run_dashboard.bat (to start UI)
echo.
pause
