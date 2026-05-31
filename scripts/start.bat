@echo off
chcp 65001 >nul
cd /d "%~dp0.."

if not exist .env (
    echo .env not found. Run scripts\setup.bat first.
    pause
    exit /b 1
)

for /f "tokens=2 delims==" %%a in ('findstr TELEGRAM_BOT_TOKEN .env') do set TELEGRAM_BOT_TOKEN=%%a

if "%TELEGRAM_BOT_TOKEN%"=="" (
    echo Token not found in .env. Run scripts\setup.bat first.
    pause
    exit /b 1
)

start "" pythonw "%~dp0..\src\tray.py"
echo Bot started. Check system tray.
timeout /t 2 >nul
