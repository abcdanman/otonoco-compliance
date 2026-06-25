@echo off
echo ============================================
echo  Compliance Agent - Setup & Start
echo ============================================

REM Check if venv exists
if not exist "venv" (
    echo [1/3] Creating virtual environment...
    py -m venv venv
)

echo [2/3] Installing dependencies...
call venv\Scripts\activate
py -m pip install -r requirements.txt --quiet

REM Check for .env
if not exist ".env" (
    echo.
    echo [!] No .env file found. Creating from template...
    copy .env.example .env
    echo [!] IMPORTANT: Edit .env and add your ANTHROPIC_API_KEY before using.
    echo     Get your key from: https://console.anthropic.com/
    echo.
    pause
)

echo [3/3] Starting server...
echo.
echo  Open in browser: http://localhost:8000
echo  Press Ctrl+C to stop
echo.
py main.py
