"""
Telegram Bot — 系统托盘常驻入口
================================
带看门狗自动重启 + 动态菜单 + 运动检测监控。

右键托盘菜单:
  - Start / Stop Monitor — 摄像头运动检测开关
  - Quit — 退出
"""

import asyncio
import os
import sys
import threading
import time
import tempfile
import traceback
from datetime import datetime

import pystray
import cv2
from PIL import Image, ImageDraw
import bot
from bot import create_app, send_telegram

LOG_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "bot.log")
RESTART_WINDOW = 300
MAX_RESTARTS = 3

# 监控状态
monitoring = False
detector = None


RESTART_MARKER = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".restart")


def _trim_memory():
    """释放工作集，减少被 Windows 杀进程的概率"""
    try:
        import ctypes
        ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
    except Exception:
        pass


def _log(msg):
    ts = datetime.now().strftime("%m-%d %H:%M:%S")
    print(ts, msg)
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 200_000:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(lines[-1000:])
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{ts} {msg}\n")
    except OSError:
        pass


def _create_icon():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, 60, 60], fill=(0, 136, 204))
    return img


# ── Bot 线程 ────────────────────────────────────────────

async def _keepalive(app):
    """每分钟保活 + 释放内存，防止系统误杀"""
    while True:
        await asyncio.sleep(60)
        _trim_memory()
        try:
            await app.bot.get_me()
        except Exception:
            pass


async def _async_run_bot(token, stop_event):
    app = create_app(token)
    async with app:
        await app.initialize()
        await app.start()
        app.create_task(bot._drain_messages())
        app.create_task(_keepalive(app))
        await app.updater.start_polling()
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, stop_event.wait)
        await app.updater.stop()
        await app.stop()


def _bot_thread(token, stop_event):
    try:
        asyncio.run(_async_run_bot(token, stop_event))
    except Exception as e:
        _log(f"Bot crashed: {e}")
        traceback.print_exc()


# ── 静音控制 ────────────────────────────────────────────

def _check_mute():
    try:
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetSpeakers().EndpointVolume.GetMute()
    except Exception:
        return False


def _set_mute(mute):
    try:
        from pycaw.pycaw import AudioUtilities
        AudioUtilities.GetSpeakers().EndpointVolume.SetMute(mute, None)
    except Exception:
        pass


# ── 运动检测 ────────────────────────────────────────────

class MotionDetector:
    """后台线程：摄像头运动检测 + 告警"""

    def __init__(self):
        self.running = False
        self.thread = None
        self.cooldown_until = 0

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        _log("Monitor started")

    def stop(self):
        self.running = False
        _log("Monitor stopped")

    def _loop(self):
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            _log("Monitor: camera not available")
            self.running = False
            return

        bgsub = cv2.createBackgroundSubtractorMOG2(
            history=100, varThreshold=36, detectShadows=False
        )

        while self.running:
            ret, frame = cap.read()
            if not ret:
                time.sleep(1)
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (320, 240))
            fgmask = bgsub.apply(small)

            motion_pct = (fgmask > 0).sum() / fgmask.size * 100

            if int(time.time()) % 30 == 0:
                _log(f"Monitor alive: motion={motion_pct:.1f}%")

            if 3 < motion_pct < 80 and time.time() > self.cooldown_until:
                _log(f"Motion detected: {motion_pct:.1f}%")
                self._alert(cap)
                self.cooldown_until = time.time() + 6

            time.sleep(1)

        cap.release()
        _log("Monitor: camera released")

    def _alert(self, cap):
        chat_id = bot._last_active_chat
        if not chat_id:
            cf = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".last_chat")
            if os.path.exists(cf):
                with open(cf) as f:
                    chat_id = int(f.read().strip())
        if not chat_id:
            _log("Alert skipped: no chat_id (send a message to the bot first)")
            return

        # 0. 检查/取消静音
        was_muted = _check_mute()
        _log(f"Alert: was_muted={was_muted}")
        if was_muted:
            _set_mute(False)
            _log("Alert: unmuted for TTS")
            time.sleep(0.3)

        # 1. 文字告警
        _log("Alert: sending text...")
        send_telegram(chat_id, text="[ALERT] 有人出现！")
        _log("Alert: text sent")

        # 清理上次遗留的旧照片
        import glob
        for old in glob.glob(os.path.join(tempfile.gettempdir(), "motion_*.jpg")):
            try:
                os.unlink(old)
            except OSError:
                pass

        # 2. 连拍 7 张
        _log("Alert: capturing photos...")
        photos = []
        for i in range(7):
            ret, frame = cap.read()
            if ret:
                _, buf = cv2.imencode(".jpg", frame)
                tmp = os.path.join(tempfile.gettempdir(), f"motion_{i}.jpg")
                with open(tmp, "wb") as f:
                    f.write(buf.tobytes())
                photos.append(tmp)
            if i < 6:
                time.sleep(0.5)
        _log(f"Alert: {len(photos)} photos captured")

        for p in photos:
            send_telegram(chat_id, photo_path=p)
        _log("Alert: photos queued")

        # 3. TTS 喊话
        _log("Alert: TTS starting...")
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.say("识别到有人进入，已开启录像并发送移动端")
            engine.runAndWait()
            _log("Alert: TTS done")
        except Exception as e:
            _log(f"TTS failed: {e}")

        # 4. 恢复静音状态
        if was_muted:
            _log("Alert: restoring mute")
            time.sleep(0.5)
            _set_mute(True)

        # 5. 等队列消费完再清理照片
        _log("Alert: waiting for queue drain...")
        time.sleep(15)
        for p in photos:
            try:
                os.unlink(p)
            except OSError:
                pass
        _log("Alert: complete")


# ── 托盘菜单 ────────────────────────────────────────────

def _toggle_monitor(icon=None):
    global monitoring, detector
    monitoring = not monitoring
    if monitoring:
        if detector is None:
            detector = MotionDetector()
        detector.start()
    else:
        if detector:
            detector.stop()
    if icon:
        icon.update_menu()


# 注入到 bot 模块，实现 /monitor 命令远程控制
bot._monitor_toggle = lambda: _toggle_monitor()


def _build_menu():
    global monitoring
    label = "Stop Monitor" if monitoring else "Start Monitor"
    return pystray.Menu(
        pystray.MenuItem(label, _toggle_monitor),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", _on_quit),
    )


def _on_quit(icon):
    global monitoring, detector
    _log("Quit requested")
    if detector:
        detector.stop()
    monitoring = False
    # 通知 bot 线程退出
    if '_stop_event' in globals():
        _stop_event.set()
    icon.stop()


# ── 看门狗 ──────────────────────────────────────────────

def _start_bot(token, stop_event):
    t = threading.Thread(target=_bot_thread, args=(token, stop_event), daemon=True)
    t.start()
    return t


def main():
    global _stop_event
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("error: set TELEGRAM_BOT_TOKEN")
        sys.exit(1)

    _log("Bot starting")

    _stop_event = threading.Event()
    restart_times = []

    bot_thread = _start_bot(token, _stop_event)

    def _watchdog():
        nonlocal bot_thread
        while not _stop_event.is_set():
            bot_thread.join(timeout=5)
            if _stop_event.is_set():
                return
            if not bot_thread.is_alive():
                # 检查是否为用户主动重启（不计入崩溃次数）
                is_restart = os.path.exists(RESTART_MARKER)
                if is_restart:
                    try:
                        os.remove(RESTART_MARKER)
                    except OSError:
                        pass
                    _log("User requested restart")
                else:
                    now = time.time()
                    restart_times[:] = [rt for rt in restart_times if now - rt < RESTART_WINDOW]
                    if len(restart_times) >= MAX_RESTARTS:
                        _log("Too many restarts, giving up")
                        return
                    restart_times.append(now)
                    _log(f"Bot died, restarting (#{len(restart_times)})")
                try:
                    bot_thread = _start_bot(token, _stop_event)
                except Exception as e:
                    _log(f"Restart failed: {e}")

    threading.Thread(target=_watchdog, daemon=True).start()

    icon = pystray.Icon(
        "claude_bot",
        _create_icon(),
        "Claude Bot",
        menu=_build_menu(),
    )
    icon.run()


if __name__ == "__main__":
    main()
