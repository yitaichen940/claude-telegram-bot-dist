"""
Telegram Bot -- 手机远程操控 Claude Code (v3)
=============================================
子进程在线程中运行，不阻塞事件循环。
审批通过文字回复：收到审批请求后，回复 y 同意，n 拒绝。

用法:
  1. 设置环境变量 TELEGRAM_BOT_TOKEN
  2. python bot.py
"""

import asyncio
import json
import os
import sys
import uuid
import hashlib
import subprocess
import tempfile

from PIL import ImageGrab

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, filters, ContextTypes,
)

# -- 配置 --
DEFAULT_CWD = r"D:\claudecode\pptmake"
CLAUDE_TIMEOUT = 300
CLAUDE_BIN = r"C:\Users\fyh\AppData\Roaming\npm\claude.cmd"
HOOK_SETTINGS = r"D:\claudecode\telegram-bot\hook_settings.json"
REQUESTS_DIR = r"D:\claudecode\telegram-bot\requests"
TG_MAX_LENGTH = 4000

chat_cwd: dict[int, str] = {}
chat_session: dict[int, str] = {}
_last_active_chat: int | None = None

# 审批 -- 用 asyncio.Event 在线程间通信
_pending_event: asyncio.Event | None = None
_pending_req_id: str | None = None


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
    """返回 (text_response, tool_uses_list)"""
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
                 "--settings", HOOK_SETTINGS,
                 *extra_args],
                cwd=cwd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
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


# -- 命令 --

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Claude Code Bot v3\n\n"
        "Write/Edit/Bash 会推送到手机。\n"
        "收到审批后回复 y (同意) 或 n (拒绝)\n\n"
        "/new -- 新会话\n"
        "/join <id> -- 接入会话\n"
        "/status -- 状态"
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
            tmp_path = f.name
        await update.message.reply_photo(photo=open(tmp_path, "rb"))
        os.unlink(tmp_path)
    except Exception as e:
        await update.message.reply_text(f"  screenshot failed: {e}")


# -- 消息处理 --

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global _last_active_chat, _pending_event, _pending_req_id
    chat_id = update.effective_chat.id
    text = update.message.text.strip().lower()

    # 检测审批回复 (y/n)
    if _pending_event is not None and text in ("y", "n", "yes", "no"):
        approved = text in ("y", "yes")
        _pending_event.result = approved  # 用于传值
        _pending_event.set()
        await update.message.reply_text("  OK" if approved else "  Denied")
        return

    # 普通消息 → 转发给 Claude
    _last_active_chat = chat_id
    session_id = get_session_id(chat_id)
    cwd = chat_cwd.get(chat_id, DEFAULT_CWD)

    await update.message.chat.send_action("typing")

    # 在线程中运行 Claude
    response, tool_uses = await asyncio.to_thread(
        _sync_run_claude, update.message.text, session_id, cwd
    )

    for chunk in split_message(response):
        await update.message.reply_text(chunk)


# -- 审批监控 (后台任务) --

async def _watch(app):
    global _pending_event, _pending_req_id
    os.makedirs(REQUESTS_DIR, exist_ok=True)
    seen = set()

    while True:
        try:
            for fname in os.listdir(REQUESTS_DIR):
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

                # 发送审批请求
                await app.bot.send_message(
                    chat_id=chat_id,
                    text=f"  {tool}\n{brief}\n\n回复 y 同意 / n 拒绝",
                )

                # 等待用户回复
                evt = asyncio.Event()
                evt.result = False  # 自定义属性
                _pending_event = evt
                _pending_req_id = req_id

                try:
                    await asyncio.wait_for(evt.wait(), timeout=120)
                    approved = getattr(evt, 'result', False)
                except asyncio.TimeoutError:
                    approved = False

                _pending_event = None
                _pending_req_id = None

                print(f"[watcher] {req_id[:8]}... approved={approved}")

                # 写入响应（释放 Hook）
                try:
                    with open(resp_file, "w", encoding="utf-8") as f:
                        f.write("approved" if approved else "denied")
                except OSError:
                    pass

        except Exception as e:
            print(f"[watcher] {e}")

        await asyncio.sleep(1)


# -- 入口 --

def create_app(token):
    """构建并返回已配置的 Application（不启动运行）"""
    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("join", cmd_join))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("screenshot", cmd_screenshot))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message, block=False))

    async def _on_startup(app_ref):
        app_ref.create_task(_watch(app_ref))

    app.post_init = _on_startup
    return app


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("error: set TELEGRAM_BOT_TOKEN")
        sys.exit(1)

    app = create_app(token)
    print("Bot v3 starting (text-based approval)...")
    app.run_polling()


if __name__ == "__main__":
    main()
