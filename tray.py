"""
Telegram Bot — 系统托盘常驻入口
================================
启动后在系统托盘显示图标，bot 在后台线程运行。
右键托盘图标可退出。
"""

import asyncio
import os
import sys
import threading

import pystray
from PIL import Image, ImageDraw

from bot import create_app


def _create_icon():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, 60, 60], fill=(0, 136, 204))
    return img


async def _async_run_bot(token, stop_event):
    app = create_app(token)
    async with app:
        await app.start()
        await app.updater.start_polling()
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, stop_event.wait)
        await app.updater.stop()
        await app.stop()


def _bot_thread(token, stop_event):
    asyncio.run(_async_run_bot(token, stop_event))


def _on_quit(icon, stop_event):
    stop_event.set()
    icon.stop()


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("error: set TELEGRAM_BOT_TOKEN")
        sys.exit(1)

    stop_event = threading.Event()
    t = threading.Thread(target=_bot_thread, args=(token, stop_event), daemon=True)
    t.start()

    icon = pystray.Icon(
        "claude_bot",
        _create_icon(),
        "Claude Bot",
        menu=pystray.Menu(
            pystray.MenuItem("Quit", lambda icon: _on_quit(icon, stop_event)),
        ),
    )
    icon.run()


if __name__ == "__main__":
    main()
