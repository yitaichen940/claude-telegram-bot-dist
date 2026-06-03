"""
Telegram Bot 鈥?绯荤粺鎵樼洏甯搁┗鍏ュ彛
================================
甯︾湅闂ㄧ嫍鑷姩閲嶅惎 + 鍔ㄦ€佽彍鍗?+ 杩愬姩妫€娴嬬洃鎺с€?

鍙抽敭鎵樼洏鑿滃崟:
  - Start / Stop Monitor 鈥?鎽勫儚澶磋繍鍔ㄦ娴嬪紑鍏?
  - Quit 鈥?閫€鍑?
"""

import asyncio
import json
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

BOT_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BOT_DIR, "data")
LOG_DIR = os.path.join(DATA_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "bot.log")
RESTART_WINDOW = 300
MAX_RESTARTS = 3

# 鐩戞帶鐘舵€?
monitoring = False
detector = None
tray_icon = None


RESTART_MARKER = os.path.join(DATA_DIR, ".restart")
STATE_FILE = os.path.join(DATA_DIR, "state.json")
STOP_SUPERVISOR_MARKER = os.path.join(DATA_DIR, ".stop_supervisor")


def _keep_alive_win(active=True):
    """Ask Windows to keep this process awake."""
    try:
        import ctypes
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        ES_DISPLAY_REQUIRED = 0x00000002
        ES_AWAYMODE_REQUIRED = 0x00000040
        flags = ES_CONTINUOUS
        if active:
            flags |= ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED | ES_AWAYMODE_REQUIRED
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def _trim_memory():
    """Trim the process working set."""
    try:
        import ctypes
        ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
    except Exception:
        pass


def _log(msg):
    ts = datetime.now().strftime("%m-%d %H:%M:%S")
    print(ts, msg)
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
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


def _load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {
            "monitoring": bool(data.get("monitoring", False)),
        }
    except (OSError, json.JSONDecodeError, TypeError):
        return {"monitoring": False}


def _save_state():
    tmp = STATE_FILE + ".tmp"
    data = {
        "monitoring": bool(monitoring),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)
    except OSError as e:
        _log(f"State save failed: {e}")


# 鈹€鈹€ Bot 绾跨▼ 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

async def _keepalive(app):
    """Keep the bot and host process alive."""
    while True:
        await asyncio.sleep(60)
        _keep_alive_win()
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


# 鈹€鈹€ 闈欓煶鎺у埗 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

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


# 鈹€鈹€ 杩愬姩妫€娴?鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

class MotionDetector:
    """鍚庡彴绾跨▼锛氭憚鍍忓ご杩愬姩妫€娴?+ 鍛婅"""

    def __init__(self):
        self.running = False
        self.thread = None
        self.cooldown_until = 0
        self.last_loop_time = 0
        self.last_frame_time = 0
        self.last_alive_log = 0
        self.fail_count = 0

    def start(self):
        if self.running and self.thread and self.thread.is_alive():
            return
        self.running = True
        self.last_loop_time = time.time()
        self.last_frame_time = 0
        self.last_alive_log = 0
        self.fail_count = 0
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        _log("Monitor started")

    def stop(self):
        self.running = False
        _log("Monitor stopped")

    def _open_camera(self):
        if os.name == "nt":
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        else:
            cap = cv2.VideoCapture(0)
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        return cap

    def _new_bgsub(self):
        return cv2.createBackgroundSubtractorMOG2(
            history=100, varThreshold=36, detectShadows=False
        )

    def _loop(self):
        cap = self._open_camera()
        if not cap.isOpened():
            _log("Monitor: camera not available")
            self.running = False
            return

        bgsub = self._new_bgsub()

        while self.running:
            now = time.time()
            self.last_loop_time = now
            if now - self.last_alive_log >= 30:
                frame_age = now - self.last_frame_time if self.last_frame_time else -1
                _log(
                    f"Monitor alive: frame_age={frame_age:.0f}s "
                    f"fail_count={self.fail_count}"
                )
                self.last_alive_log = now
                _keep_alive_win()

            try:
                ret, frame = cap.read()
            except Exception as e:
                _log(f"Monitor: camera read error: {e}, reconnecting...")
                cap.release()
                time.sleep(2)
                cap = self._open_camera()
                if not cap.isOpened():
                    _log("Monitor: camera reconnect failed")
                    self.running = False
                    break
                bgsub = self._new_bgsub()
                self.fail_count = 0
                continue

            if not ret:
                self.fail_count += 1
                if self.fail_count in (5, 15, 30) or self.fail_count % 60 == 0:
                    _log(f"Monitor: camera returned no frame ({self.fail_count})")
                if self.fail_count >= 10:
                    _log("Monitor: reconnecting camera after repeated empty frames")
                    try:
                        cap.release()
                    except Exception:
                        pass
                    time.sleep(2)
                    cap = self._open_camera()
                    if cap.isOpened():
                        bgsub = self._new_bgsub()
                        self.fail_count = 0
                        _log("Monitor: camera reconnected")
                    else:
                        _log("Monitor: camera reconnect failed")
                time.sleep(1)
                continue

            self.fail_count = 0
            self.last_frame_time = time.time()
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (320, 240))
            fgmask = bgsub.apply(small)

            motion_pct = (fgmask > 0).sum() / fgmask.size * 100

            if 3 < motion_pct < 80 and time.time() > self.cooldown_until:
                _log(f"Motion detected: {motion_pct:.1f}%")
                try:
                    self._alert(cap)
                except Exception as e:
                    _log(f"Alert error: {e}")
                self.cooldown_until = time.time() + 6

            time.sleep(1)

        cap.release()
        _log("Monitor: camera released")

    def _alert(self, cap):
        if not self.running:
            return
        chat_id = bot._last_active_chat
        if not chat_id:
            cf = bot.LAST_CHAT_FILE
            if os.path.exists(cf):
                with open(cf) as f:
                    chat_id = int(f.read().strip())
        if not chat_id:
            _log("Alert skipped: no chat_id (send a message to the bot first)")
        if not bot.is_allowed_chat_id(chat_id):
            _log("Alert skipped: chat_id is not allowed")
            return
            return

        # 0. 妫€鏌?鍙栨秷闈欓煶
        was_muted = _check_mute()
        _log(f"Alert: was_muted={was_muted}")
        if was_muted:
            _set_mute(False)
            _log("Alert: unmuted for TTS")
            time.sleep(0.3)

        # 1. 鏂囧瓧鍛婅
        if not self.running:
            if was_muted:
                _set_mute(True)
            return
        _log("Alert: sending text...")
        send_telegram(chat_id, text="[ALERT] 检测到有人进入")
        _log("Alert: text sent")

        # 娓呯悊涓婃閬楃暀鐨勬棫鐓х墖
        import glob
        for old in glob.glob(os.path.join(tempfile.gettempdir(), "motion_*.jpg")):
            try:
                os.unlink(old)
            except OSError:
                pass

        # 2. 杩炴媿 7 寮?
        if not self.running:
            if was_muted:
                _set_mute(True)
            return
        _log("Alert: capturing photos...")
        photos = []
        for i in range(7):
            if not self.running:
                break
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
            if not self.running:
                break
            send_telegram(chat_id, photo_path=p)
        _log("Alert: photos queued")

        # 3. TTS 鍠婅瘽
        if not self.running:
            if was_muted:
                _set_mute(True)
            for p in photos:
                try:
                    os.unlink(p)
                except OSError:
                    pass
            return
        _log("Alert: TTS starting...")
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.say("检测到有人进入，已开启监控并发送到手机终端")
            engine.runAndWait()
            _log("Alert: TTS done")
        except Exception as e:
            _log(f"TTS failed: {e}")

        # 4. 鎭㈠闈欓煶鐘舵€?
        if was_muted:
            _log("Alert: restoring mute")
            time.sleep(0.5)
            _set_mute(True)

        # 5. 绛夐槦鍒楁秷璐瑰畬鍐嶆竻鐞嗙収鐗?
        if self.running:
            _log("Alert: waiting for queue drain...")
            for _ in range(45):
                if not self.running:
                    break
                if bot.pending_message_count() == 0:
                    break
                time.sleep(1)
        else:
            _log("Alert: stopped, cleaning up photos")
        for p in photos:
            try:
                os.unlink(p)
            except OSError:
                pass
        _log("Alert: complete")


# 鈹€鈹€ 鎵樼洏鑿滃崟 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

def _set_monitor(enabled, icon=None, save=True):
    global monitoring, detector
    monitoring = bool(enabled)
    if monitoring:
        if detector is None:
            detector = MotionDetector()
        detector.start()
    else:
        if detector:
            detector.stop()
    if save:
        _save_state()
    target_icon = icon or tray_icon
    if target_icon:
        target_icon.title = "Claude Bot - Monitor ON" if monitoring else "Claude Bot - Monitor OFF"
        target_icon.update_menu()
    return monitoring


def _toggle_monitor(icon=None):
    return _set_monitor(not monitoring, icon=icon, save=True)


def _monitor_status():
    return monitoring


# 娉ㄥ叆鍒?bot 妯″潡锛屽疄鐜?/monitor 鍛戒护杩滅▼鎺у埗
bot._monitor_toggle = lambda: _toggle_monitor()
bot._monitor_status = lambda: _monitor_status()
bot._monitor_set = lambda enabled: _set_monitor(enabled)


def _build_menu():
    return pystray.Menu(
        pystray.MenuItem(
            lambda item: "Status: Monitor ON" if monitoring else "Status: Monitor OFF",
            None,
            enabled=False,
        ),
        pystray.MenuItem(
            lambda item: "Stop Monitor" if monitoring else "Start Monitor",
            _toggle_monitor,
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", _on_quit),
    )


def _on_quit(icon):
    global monitoring, detector
    _log("Quit requested")
    if detector:
        detector.stop()
    monitoring = False
    _save_state()
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(STOP_SUPERVISOR_MARKER, "w", encoding="utf-8") as f:
            f.write(datetime.now().isoformat(timespec="seconds"))
    except OSError:
        pass
    if '_stop_event' in globals():
        _stop_event.set()
    _keep_alive_win(False)
    icon.stop()
    os._exit(0)


# 鈹€鈹€ 鐪嬮棬鐙?鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

def _start_bot(token, stop_event):
    t = threading.Thread(target=_bot_thread, args=(token, stop_event), daemon=True)
    t.start()
    return t


def main():
    global _stop_event, tray_icon
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("error: set TELEGRAM_BOT_TOKEN")
        sys.exit(1)

    _log("Bot starting")
    _keep_alive_win()

    _stop_event = threading.Event()
    restart_times = []

    bot_thread = _start_bot(token, _stop_event)

    def _monitor_watchdog():
        global detector
        while not _stop_event.is_set():
            time.sleep(15)
            _keep_alive_win()
            if not monitoring:
                continue

            if detector is None:
                _log("Monitor watchdog: detector missing, starting")
                detector = MotionDetector()
                detector.start()
                continue

            now = time.time()
            thread_alive = bool(detector.thread and detector.thread.is_alive())
            loop_age = now - detector.last_loop_time if detector.last_loop_time else 999
            frame_age = now - detector.last_frame_time if detector.last_frame_time else 999
            stale_loop = loop_age > 60
            stale_frame = frame_age > 120

            if not thread_alive or stale_loop or stale_frame:
                _log(
                    "Monitor watchdog: restarting detector "
                    f"(thread_alive={thread_alive}, "
                    f"loop_age={loop_age:.0f}s, frame_age={frame_age:.0f}s)"
                )
                try:
                    detector.stop()
                    time.sleep(1)
                except Exception as e:
                    _log(f"Monitor watchdog: stop failed: {e}")
                detector.running = False
                detector.start()

    def _watchdog():
        nonlocal bot_thread
        while not _stop_event.is_set():
            bot_thread.join(timeout=5)
            if _stop_event.is_set():
                return
            if not bot_thread.is_alive():
                # 妫€鏌ユ槸鍚︿负鐢ㄦ埛涓诲姩閲嶅惎锛堜笉璁″叆宕╂簝娆℃暟锛?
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
                        _log("Too many restarts, backing off for 60s")
                        time.sleep(60)
                        restart_times.clear()
                    restart_times.append(now)
                    _log(f"Bot died, restarting (#{len(restart_times)})")
                try:
                    bot_thread = _start_bot(token, _stop_event)
                except Exception as e:
                    _log(f"Restart failed: {e}")

    threading.Thread(target=_monitor_watchdog, daemon=True).start()
    threading.Thread(target=_watchdog, daemon=True).start()

    if _load_state().get("monitoring"):
        _log("Restoring monitor state: on")
        _set_monitor(True, save=False)

    tray_icon = pystray.Icon(
        "claude_bot",
        _create_icon(),
        "Claude Bot - Monitor ON" if monitoring else "Claude Bot - Monitor OFF",
        menu=_build_menu(),
    )
    tray_icon.run()


if __name__ == "__main__":
    main()
