@echo off
chcp 65001 >nul
cd /d "%~dp0.."

echo ================================================
echo   Claude Telegram Bot Setup
echo ================================================
echo.

echo [1/3] Checking environment...
python scripts\check_env.py
echo.

echo [2/3] Installing dependencies...
pip install -r requirements.txt
echo.

echo [3/3] Writing .env
echo Open @BotFather in Telegram and create/reset your bot token.
set /p TOKEN="Telegram bot token: "
echo Send /whoami to the bot after first start if you do not know your chat_id.
set /p CHAT_IDS="Allowed chat_id(s), comma separated: "
set /p ROOTS="Allowed file root(s) [D:\claudecode]: "
if "%ROOTS%"=="" set ROOTS=D:\claudecode

(
echo TELEGRAM_BOT_TOKEN=%TOKEN%
echo ALLOWED_CHAT_IDS=%CHAT_IDS%
echo ALLOWED_ROOTS=%ROOTS%
echo MAX_FILE_MB=50
echo DOWNLOAD_RETENTION_DAYS=30
echo DATA_MAX_MB=500
) > .env

echo.
echo Setup complete. Run start.bat or scripts\start.bat.
pause
