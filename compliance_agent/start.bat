@echo off
cd /d "%~dp0"
set "PYTHON=%LOCALAPPDATA%\Python\bin\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

if not exist "venv\Scripts\python.exe" (
    echo Creating the private Python environment...
    "%PYTHON%" -m venv venv
)

venv\Scripts\python.exe -c "import fastapi,uvicorn,sqlalchemy" >nul 2>&1
if errorlevel 1 (
    echo Installing dependencies for the first run...
    venv\Scripts\python.exe -m pip install -r requirements.txt
)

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

echo.
echo  Open in browser: http://localhost:8000
echo  Press Ctrl+C to stop
echo.
venv\Scripts\python.exe main.py
