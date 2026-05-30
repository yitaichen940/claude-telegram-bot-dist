"""
Claude Code PreToolUse Hook -- 审批拦截
========================================
每被调用必定写入 debug 日志，用于诊断是否触发。
"""

import json
import os
import sys
import time
import uuid

REQUESTS_DIR = r"D:\claudecode\telegram-bot\requests"
HEARTBEAT_FILE = os.path.join(REQUESTS_DIR, ".heartbeat")
DEBUG_FILE = os.path.join(REQUESTS_DIR, ".hook_debug")
TIMEOUT = 120
HEARTBEAT_TIMEOUT = 15


def _debug(msg):
    with open(DEBUG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} [{os.getpid()}] {msg}\n")


def main():
    # 检查心跳：Bot 是否在运行
    bot_running = False
    if os.path.exists(HEARTBEAT_FILE):
        age = time.time() - os.path.getmtime(HEARTBEAT_FILE)
        bot_running = age < HEARTBEAT_TIMEOUT

    if not bot_running:
        sys.exit(0)

    # 从 stdin 读工具信息
    tool_name = os.environ.get("CLAUDE_TOOL_NAME", "?")
    tool_input = {}
    try:
        stdin_raw = sys.stdin.read()
        if stdin_raw.strip():
            hook_data = json.loads(stdin_raw)
            tool_name = hook_data.get("tool_name", tool_name)
            tool_input = hook_data.get("tool_input", {})
    except (json.JSONDecodeError, Exception):
        pass
    if tool_name == "?":
        try:
            tool_input = json.loads(os.environ.get("CLAUDE_TOOL_INPUT", "{}"))
        except json.JSONDecodeError:
            pass

    _debug(f"Tool: {tool_name} Input: {json.dumps(tool_input, ensure_ascii=False)[:120]}")

    # 创建请求文件
    os.makedirs(REQUESTS_DIR, exist_ok=True)
    req_id = str(uuid.uuid4())
    req_file = os.path.join(REQUESTS_DIR, f"{req_id}.json")
    resp_file = os.path.join(REQUESTS_DIR, f"{req_id}.resp")

    with open(req_file, "w", encoding="utf-8") as f:
        json.dump({"id": req_id, "tool": tool_name, "input": tool_input}, f, ensure_ascii=False)

    _debug(f"Request created: {req_id[:8]}..., waiting for approval")

    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        if os.path.exists(resp_file):
            with open(resp_file, "r", encoding="utf-8") as f:
                result = f.read().strip()
            _debug(f"Response: {result}")
            try:
                os.remove(req_file)
                os.remove(resp_file)
            except OSError:
                pass
            sys.exit(0 if result == "approved" else 1)
        time.sleep(0.5)

    _debug("Timeout, denying")
    try:
        os.remove(req_file)
    except OSError:
        pass
    sys.exit(1)


if __name__ == "__main__":
    main()
