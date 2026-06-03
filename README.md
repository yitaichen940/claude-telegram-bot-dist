# Claude Telegram Bot

Personal Telegram remote-control bot for a Windows PC. It can forward messages to Claude Code, capture screenshots/photos, control a simple motion monitor, transfer files inside allowed folders, and keep itself running through a hidden supervisor.

This project is designed for personal use. Treat the bot token and allowed chat IDs as secrets.

## Features

- Telegram command interface for a personal Windows PC.
- Claude Code message forwarding.
- Motion monitor with camera alerts and local TTS warning.
- Screenshot, camera snapshot, clipboard, volume, and paste-to-PC commands.
- File listing and file send-back limited by `ALLOWED_ROOTS`.
- Hidden supervisor with single-instance protection.
- Runtime data isolated in `data/` with log rotation and download cleanup.

## Directory Layout

```text
.
+-- bot.py
+-- tray.py
+-- start.bat
+-- .env.example
+-- requirements.txt
+-- scripts/
|   +-- check_env.py
|   +-- setup.bat
|   +-- start.bat
|   +-- start_hidden.vbs
|   +-- supervisor.ps1
+-- data/              # runtime only, ignored by git
```

## Install

1. Install Python 3.10+.
2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Check the environment:

```powershell
python scripts\check_env.py
```

4. Copy `.env.example` to `.env`:

```powershell
copy .env.example .env
```

5. Edit `.env` with your own values.

```env
TELEGRAM_BOT_TOKEN=put-your-bot-token-here
ALLOWED_CHAT_IDS=123456789
ALLOWED_ROOTS=D:\claudecode
MAX_FILE_MB=50
DOWNLOAD_RETENTION_DAYS=30
DATA_MAX_MB=500
```

You can also run:

```powershell
scripts\setup.bat
```

## Getting Your Chat ID

If you do not know your Telegram `chat_id`:

1. Put your bot token into `.env`.
2. Start the bot.
3. Send `/whoami` to the bot.
4. Copy the returned ID into `ALLOWED_CHAT_IDS`.
5. Restart the bot.

Only chat IDs listed in `ALLOWED_CHAT_IDS` can use remote-control commands.

## Run

Use the root launcher:

```powershell
start.bat
```

The launcher starts `scripts\supervisor.ps1` through `scripts\start_hidden.vbs`, so there should be no permanent console window.

Repeated launches are safe. The supervisor keeps one active instance and exits duplicate launchers.

## Commands

```text
/whoami                    show current chat_id
/start                     short help
/order                     full command list
/status                    cwd, session, monitor status
/new                       new Claude session
/join <id>                 join Claude session

/monitor on|off|status     motion monitor control
/screenshot                capture screen
/camera                    capture camera photo
/clipboard                 read clipboard
/clipboard <text>          write clipboard
/dir [path]                list directory inside ALLOWED_ROOTS
/sendfile <path>           send file inside ALLOWED_ROOTS
/type <text>               paste text to PC
/vol mute|up|down          volume control
```

Direct text messages are forwarded to Claude Code for authorized users.

## Safety Notes

- Never commit `.env`.
- Rotate your Telegram bot token if it is ever exposed.
- Keep `ALLOWED_CHAT_IDS` limited to trusted accounts.
- Keep `ALLOWED_ROOTS` narrow. Avoid granting access to your whole system drive.
- `data/` contains logs, downloads, state, and runtime queues. It is ignored by git.
- Commands such as screenshot, camera, clipboard, paste, and Claude forwarding are powerful. They are available only to authorized chat IDs.

## Runtime Cleanup

The bot keeps runtime files under `data/`.

- Logs are trimmed automatically.
- Downloads are cleaned by age and total size.
- Defaults:

```env
DOWNLOAD_RETENTION_DAYS=30
DATA_MAX_MB=500
```

Set either value in `.env` to fit your storage policy.

## Publishing Checklist

Before pushing to a public repository:

```powershell
git status --short
```

Commit source, templates, scripts, and requirements. Do not commit:

```text
.env
data/
__pycache__/
*.pyc
```

If a real token was ever committed, rotate it and clean git history before publishing.
