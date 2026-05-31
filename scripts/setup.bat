@echo off
chcp 65001 >nul
cd /d "%~dp0.."
echo ================================================
echo   Claude Telegram Bot — Setup
echo ================================================
echo.
echo [1/4] Checking environment...
python scripts\check_env.py
echo.
echo [2/4] Installing dependencies...
pip install -r requirements.txt
echo.
echo [3/4] Telegram Bot Token
echo Open @BotFather in Telegram, send /newbot.
echo You'll get a token like: 123456:ABCdef...
echo.
set /p TOKEN="Paste your token: "
echo TELEGRAM_BOT_TOKEN=%TOKEN%> .env
echo Token saved to .env
echo.
echo [4/4] Setup complete!
echo.
echo Run scripts\start.bat to launch.
echo Put a shortcut to scripts\start.bat in shell:startup for auto-start.
pause
