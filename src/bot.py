"""
Telegram Bot -- 手机远程操控 Claude Code (v3)
=============================================
子进程在线程中运行。审批通过文字回复 y/n。
新增：剪贴板互通、文件回传、任务耗时显示。

用法:
  1. 设置环境变量 TELEGRAM_BOT_TOKEN
  2. python bot.py  (或通过 tray.py 托盘启动)
"""

import asyncio
import json
import os
import sys
import uuid
import hashlib
import subprocess
import tempfile
import time

from PIL import ImageGrab

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    filters, ContextTypes,
)

# -- 配置 --
DEFAULT_CWD = os.environ.get("BOT_CWD", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLAUDE_TIMEOUT = 300
def _find_claude():
    for p in [os.path.expandvars(r"%APPDATA%\npm\claude.cmd"),
              os.path.expandvars(r"%APPDATA%\npm\claude")]:
        if os.path.exists(p):
            return p
    return "claude"

CLAUDE_BIN = os.environ.get("CLAUDE_BIN", _find_claude())
HOOK_SETTINGS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "hook_settings.json")
REQUESTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "requests")
HEARTBEAT_FILE = os.path.join(REQUESTS_DIR, ".heartbeat")
TG_MAX_LENGTH = 4000

chat_cwd: dict[int, str] = {}
chat_session: dict[int, str] = {}
_last_active_chat: int | None = None

# 并发审批支持
_pending: dict[str, asyncio.Event] = {}  # req_id -> Event
_pending_results: dict[str, bool] = {}   # req_id -> approved/denied
_last_req_id: str | None = None           # 最近收到的审批请求


def get_session_id(chat_id: int) -> str:
    if chat_id not in chat_session:
        h = hashlib.md5(str(chat_id).encode()).hexdigest()
        chat_session[chat_id] = str(uuid.UUID(h))
    return chat_session[chat_id]


def split_message(text: str, limit: int = TG_MAX_LENGTH) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    while len(text) > limit:
        split_at = text.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(text[:split_at])
        text = text[split_at:].lstrip("\n")
    if text:
        chunks.append(text)
    return chunks


# -- 同步 Claude 调用（线程中运行）--

def _sync_run_claude(message: str, session_id: str, cwd: str):
    for attempt, extra_args in enumerate([
        ["--resume", session_id],
        ["--session-id", session_id],
    ]):
        try:
            proc = subprocess.Popen(
                [CLAUDE_BIN, "-p",
                 "--input-format", "stream-json",
                 "--output-format", "stream-json",
                 "--verbose",
                 "--permission-mode", "auto",
                 *extra_args],
                cwd=cwd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except (OSError, FileNotFoundError):
            if attempt == 0:
                continue
            return ("Claude 启动失败", [])

        payload = json.dumps({"type": "user", "message": {"role": "user", "content": message}})
        try:
            stdout, stderr = proc.communicate(input=(payload + "\n").encode(), timeout=CLAUDE_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            return ("  Claude 超时", [])

        stderr_text = stderr.decode("utf-8", errors="replace").strip()

        if proc.returncode != 0:
            if "No conversation found" in stderr_text and attempt == 0:
                continue
            return (f"  error:\n{stderr_text}" if stderr_text else f"  退出码: {proc.returncode}", [])

        if attempt == 0 and "No conversation found" in stderr_text:
            continue

        text_parts = []
        tool_uses = []

        for line in stdout.decode("utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue

            mtype = msg.get("type")
            if mtype == "assistant":
                for block in msg.get("message", {}).get("content", []):
                    btype = block.get("type")
                    if btype == "text":
                        text_parts.append(block["text"])
                    elif btype == "tool_use":
                        name = block.get("name", "?")
                        inp = block.get("input", {})
                        tool_uses.append((name, inp))

        lines = []
        if tool_uses:
            for name, inp in tool_uses:
                brief = json.dumps(inp, ensure_ascii=False)
                if len(brief) > 80:
                    brief = brief[:77] + "..."
                lines.append(f"  {name} {brief}")
            lines.append("")

        text = "\n".join(text_parts) if text_parts else ""
        if text:
            lines.append(text)

        return ("\n".join(lines) if lines else "(empty)", tool_uses)

    return ("无法连接到 Claude", [])


# -- 辅助功能 --

def _get_clipboard() -> str:
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-c", "Get-Clipboard"],
            capture_output=True, text=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return r.stdout.strip() or "(clipboard empty)"
    except Exception as e:
        return f"clipboard read failed: {e}"


def _set_clipboard(text: str) -> bool:
    try:
        escaped = text.replace("'", "''")
        subprocess.run(
            ["powershell", "-NoProfile", "-c", f"Set-Clipboard -Value '{escaped}'"],
            capture_output=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        return True
    except Exception:
        return False


# -- 命令 --

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Claude Code Bot v3\n\n"
        "Write/Edit/Bash 推送到手机审批。\n"
        "回复 y 同意 / n 拒绝\n\n"
        "/new -- 新会话\n/join <id> -- 接入会话\n"
        "/status -- 状态\n/screenshot -- 截屏\n"
        "/clipboard [text] -- 读取/写入剪贴板\n"
        "/dir [路径] -- 列出目录\n"
        "/sendfile <路径> -- 回传文件\n"
        "/camera -- 拍一张照片\n"
        "/vol <mute/unmute/up/down/0-100> -- 调音量\n"
        "/type <文字> -- 输入到PC\n"
        "发文件/图片 -- 保存到PC"
    )


async def cmd_new(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    chat_session[chat_id] = str(uuid.uuid4())
    await update.message.reply_text("new session")


async def cmd_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    args = context.args
    if not args:
        await update.message.reply_text("usage: /join <session-id>")
        return
    chat_session[chat_id] = args[0]
    await update.message.reply_text(f"joined {args[0][:8]}...")


async def cmd_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        '  Commands\n\n'
        'Chat: direct message\n'
        '/start -- welcome\n'
        '/new -- new session\n'
        '/join <id> -- join session\n'
        '/status -- status\n'
        '/order -- this list\n'
        'Tool:\n'
        '/screenshot -- screenshot\n'
        '/camera -- camera photo\n'
        '/clipboard -- read clipboard\n'
        '/clipboard <t> -- write clipboard\n'
        '/dir [path] -- list dir\n'
        '/sendfile <p> -- send file\n'
        '/type <t> -- paste to PC\n'
        '/vol mute/up/down -- volume\n'
        '/monitor -- toggle monitor\n\n'
        'Send photo/file -> saved to downloads/'
    )

async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    cwd = chat_cwd.get(chat_id, DEFAULT_CWD)
    sid = get_session_id(chat_id)
    await update.message.reply_text(f"cwd: {cwd}\nsession: {sid[:8]}...")


async def cmd_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.chat.send_action("upload_photo")
    try:
        img = await asyncio.to_thread(ImageGrab.grab, all_screens=True)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            img.save(f, format="PNG")
            tmp = f.name
        await update.message.reply_photo(photo=open(tmp, "rb"))
        os.unlink(tmp)
    except Exception as e:
        await update.message.reply_text(f"  screenshot failed: {e}")


async def cmd_clipboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        content = await asyncio.to_thread(_get_clipboard)
        await update.message.reply_text(content[:TG_MAX_LENGTH])
        return

    text = " ".join(args)
    ok = await asyncio.to_thread(_set_clipboard, text)
    await update.message.reply_text("  clipboard set" if ok else "  clipboard write failed")


async def cmd_sendfile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text("usage: /sendfile <path>")
        return

    path = " ".join(args)
    if not os.path.exists(path):
        await update.message.reply_text(f"  file not found: {path}")
        return

    try:
        await update.message.chat.send_action("upload_document")
        await update.message.reply_document(document=open(path, "rb"))
    except Exception as e:
        await update.message.reply_text(f"  send failed: {e}")


async def cmd_dir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    path = " ".join(args) if args else DEFAULT_CWD
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        await update.message.reply_text(f"  not a directory: {path}")
        return
    try:
        items = sorted(os.listdir(path))
        if not items:
            await update.message.reply_text(f"  {path}\n(empty)")
            return
        lines = [f"  {path}"]
        for name in items:
            full = os.path.join(path, name)
            tag = "/" if os.path.isdir(full) else ""
            lines.append(f"    {tag}{name}")
        text = "\n".join(lines)
        if len(text) > TG_MAX_LENGTH:
            text = text[:3970] + "\n..."
        await update.message.reply_text(text)
    except Exception as e:
        await update.message.reply_text(f"  dir failed: {e}")


async def cmd_camera(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.chat.send_action("upload_photo")
    try:
        import cv2
        cap = await asyncio.to_thread(cv2.VideoCapture, 0)
        if not cap.isOpened():
            await update.message.reply_text("  no camera found")
            return
        ret, frame = await asyncio.to_thread(cap.read)
        cap.release()
        if not ret:
            await update.message.reply_text("  camera read failed")
            return
        _, buf = await asyncio.to_thread(cv2.imencode, ".jpg", frame)
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(buf.tobytes())
            tmp = f.name
        await update.message.reply_photo(photo=open(tmp, "rb"))
        os.unlink(tmp)
    except ImportError:
        await update.message.reply_text("  opencv-python not installed\n  pip install opencv-python")
    except Exception as e:
        await update.message.reply_text(f"  camera failed: {e}")


def _vol_key(key):
    """模拟媒体键: 0xAD=mute, 0xAE=vol-, 0xAF=vol+"""
    import ctypes
    ctypes.windll.user32.keybd_event(key, 0, 0, 0)
    ctypes.windll.user32.keybd_event(key, 0, 2, 0)


async def cmd_vol(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text("usage: /vol <mute|up|down>")
        return
    action = args[0].lower()
    codes = {"mute": 0xAD, "down": 0xAE, "up": 0xAF}
    if action not in codes:
        await update.message.reply_text("usage: /vol <mute|up|down>")
        return
    try:
        await asyncio.to_thread(_vol_key, codes[action])
        await update.message.reply_text(f"  vol {action}")
    except Exception as e:
        await update.message.reply_text(f"  vol failed: {e}")


async def cmd_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text("usage: /type <text to paste>")
        return
    text = " ".join(args)
    try:
        _set_clipboard(text)
        subprocess.run(
            ["powershell", "-NoProfile", "-c",
             "(New-Object -ComObject WScript.Shell).SendKeys('^v')"],
            timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        await update.message.reply_text(f"  typed ({len(text)} chars)")
    except Exception as e:
        await update.message.reply_text(f"  type failed: {e}")


_monitor_toggle = None  # 由 tray.py 注入


async def cmd_monitor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if _monitor_toggle:
        _monitor_toggle()
        await update.message.reply_text("  monitor toggled")
    else:
        await update.message.reply_text("  monitor not available")


def _play_audio(path):
    """在线程中播放音频文件（支持 OGG/WAV/MP3）"""
    import pygame.mixer
    pygame.mixer.init()
    sound = pygame.mixer.Sound(path)
    sound.play()
    # 等待播放完毕
    dur = int(sound.get_length()) + 1
    time.sleep(dur)
    pygame.mixer.quit()


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """接收手机语音消息，在 PC 上实时播放"""
    voice = update.message.voice
    tg_file = await context.bot.get_file(voice.file_id)
    tmp = os.path.join(tempfile.gettempdir(), f"voice_{voice.file_id}.ogg")
    await tg_file.download_to_drive(tmp)
    await asyncio.to_thread(_play_audio, tmp)
    try:
        os.unlink(tmp)
    except OSError:
        pass
    await update.message.reply_text("  played")


async def handle_incoming_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """接收手机发来的文件/图片，保存到 PC"""
    save_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "downloads")
    os.makedirs(save_dir, exist_ok=True)

    if update.message.document:
        f = update.message.document
        name = f.file_name or f"{f.file_id}.bin"
        tg_file = await context.bot.get_file(f.file_id)
        path = os.path.join(save_dir, name)
        await tg_file.download_to_drive(path)
        await update.message.reply_text(f"  saved: downloads/{name}")
    elif update.message.photo:
        photo = update.message.photo[-1]
        tg_file = await context.bot.get_file(photo.file_id)
        name = f"photo_{photo.file_id[-8:]}.jpg"
        path = os.path.join(save_dir, name)
        await tg_file.download_to_drive(path)
        await update.message.reply_text(f"  saved: downloads/{name}")


# -- 消息处理 --

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global _last_active_chat, _last_req_id
    chat_id = update.effective_chat.id
    text = update.message.text.strip().lower()

    # 审批回复 (y/n)
    if _last_req_id is not None and text in ("y", "n", "yes", "no"):
        approved = text in ("y", "yes")
        if _last_req_id in _pending:
            _pending_results[_last_req_id] = approved
            _pending[_last_req_id].set()
            await update.message.reply_text("  OK" if approved else "  Denied")
            return
        # 事件不存在（可能已超时）
        await update.message.reply_text("  no pending approval")
        return

    # 普通消息 → 转发给 Claude
    _last_active_chat = chat_id
    try:
        cf = os.path.join(os.path.dirname(__file__), '.last_chat')
        with open(cf, 'w') as f:
            f.write(str(chat_id))
    except OSError:
        pass
    session_id = get_session_id(chat_id)
    cwd = chat_cwd.get(chat_id, DEFAULT_CWD)

    await update.message.chat.send_action("typing")

    t0 = time.time()
    response, tool_uses = await asyncio.to_thread(
        _sync_run_claude, update.message.text, session_id, cwd
    )
    elapsed = time.time() - t0

    if elapsed > 30:
        response = f"[{elapsed:.0f}s]\n{response}"

    for chunk in split_message(response):
        await update.message.reply_text(chunk)


# -- 审批监控 --

async def _handle_approval(app, req_id, resp_file, chat_id, tool, brief):
    """独立任务：等待单个审批请求完成。不阻塞 _watch 主循环。"""
    try:
        await app.bot.send_message(
            chat_id=chat_id,
            text=f"  {tool}\n{brief}\n\n回复 y 同意 / n 拒绝",
        )

        evt = asyncio.Event()
        _pending[req_id] = evt
        global _last_req_id
        _last_req_id = req_id

        try:
            await asyncio.wait_for(evt.wait(), timeout=120)
            approved = _pending_results.get(req_id, False)
        except asyncio.TimeoutError:
            approved = False
            await app.bot.send_message(
                chat_id=chat_id,
                text=f"  审批超时（{req_id[:8]}...），已自动拒绝",
            )

        try:
            with open(resp_file, "w", encoding="utf-8") as f:
                f.write("approved" if approved else "denied")
        except OSError:
            pass

        _pending.pop(req_id, None)
        _pending_results.pop(req_id, None)
        if _last_req_id == req_id:
            _last_req_id = None
    except Exception as e:
        print(f"[approval] error: {e}")
        try:
            with open(resp_file, "w") as f:
                f.write("denied")
        except OSError:
            pass


async def _watch(app):
    os.makedirs(REQUESTS_DIR, exist_ok=True)
    seen = set()
    last_cleanup = 0

    while True:
        # 心跳
        try:
            with open(HEARTBEAT_FILE, "w") as f:
                f.write(str(time.time()))
        except OSError:
            pass

        try:
            current_files = set(os.listdir(REQUESTS_DIR))
            # 定期清理 seen 中超时的旧条目（防止内存泄漏）
            seen &= current_files

            for fname in current_files:
                if not fname.endswith(".json"):
                    continue
                if fname in seen:
                    continue

                fpath = os.path.join(REQUESTS_DIR, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        req = json.load(f)
                except (json.JSONDecodeError, OSError):
                    continue

                req_id = req["id"]
                seen.add(fname)
                resp_file = os.path.join(REQUESTS_DIR, f"{req_id}.resp")

                if os.path.exists(resp_file):
                    continue

                chat_id = _last_active_chat
                if chat_id is None:
                    with open(resp_file, "w") as f:
                        f.write("denied")
                    continue

                tool = req.get("tool", "?")
                inp = req.get("input", {})
                brief = json.dumps(inp, ensure_ascii=False)
                if len(brief) > 200:
                    brief = brief[:197] + "..."

                print(f"[watcher] {req_id[:8]}... tool={tool}")

                # 异步处理审批，不阻塞主循环
                asyncio.create_task(
                    _handle_approval(app, req_id, resp_file, chat_id, tool, brief)
                )

            # 每 5 分钟清理超过 10 分钟的旧文件
            now = time.time()
            if now - last_cleanup > 300:
                for fname in os.listdir(REQUESTS_DIR):
                    if fname == ".heartbeat":
                        continue
                    fpath = os.path.join(REQUESTS_DIR, fname)
                    if now - os.path.getmtime(fpath) > 600:
                        try:
                            os.remove(fpath)
                        except OSError:
                            pass
                last_cleanup = now

        except Exception as e:
            print(f"[watcher] {e}")

        await asyncio.sleep(1)


# -- 跨线程 Telegram 通信 --

_app = None
_pending_messages = []  # (chat_id, text, photo_path)
_msg_lock = __import__('threading').Lock()


def send_telegram(chat_id, text=None, photo_path=None):
    """线程安全：写入队列，由 bot 事件循环消费"""
    with _msg_lock:
        _pending_messages.append((chat_id, text, photo_path))


async def _drain_messages():
    """后台任务：每秒消费队列中的消息"""
    while True:
        batch = []
        with _msg_lock:
            if _pending_messages:
                batch = _pending_messages[:]
                _pending_messages.clear()
        for chat_id, text, photo_path in batch:
            try:
                if photo_path:
                    await _app.bot.send_photo(chat_id, open(photo_path, "rb"))
                if text:
                    await _app.bot.send_message(chat_id, text)
            except Exception as e:
                pass
        await __import__('asyncio').sleep(1)


# -- 入口 --

def create_app(token):
    global _app
    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("join", cmd_join))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("screenshot", cmd_screenshot))
    app.add_handler(CommandHandler("clipboard", cmd_clipboard))
    app.add_handler(CommandHandler("sendfile", cmd_sendfile))
    app.add_handler(CommandHandler("dir", cmd_dir))
    app.add_handler(CommandHandler("camera", cmd_camera))
    app.add_handler(CommandHandler("vol", cmd_vol))
    app.add_handler(CommandHandler("order", cmd_order))
    app.add_handler(CommandHandler("type", cmd_type))
    app.add_handler(CommandHandler("monitor", cmd_monitor))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))
    app.add_handler(MessageHandler(filters.Document.ALL | filters.PHOTO, handle_incoming_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message, block=False))

    _app = app
    return app


def start_watcher(app):
    """在 app 的事件循环中启动审批监控任务。"""
    app.create_task(_watch(app))


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("error: set TELEGRAM_BOT_TOKEN")
        sys.exit(1)

    app = create_app(token)
    print("Bot v3 starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
