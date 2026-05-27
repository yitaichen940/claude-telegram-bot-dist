"""
Claude Code PreToolUse Hook -- 审批拦截
========================================
拦截 Write/Edit/Bash 操作，写入请求文件，阻塞等待 Bot 审批。

Claude Code 会设置环境变量:
  CLAUDE_TOOL_NAME  - 工具名
  CLAUDE_TOOL_INPUT - 工具参数 (JSON)
"""

import json
import os
import sys
import time
import uuid

REQUESTS_DIR = r"D:\claudecode\telegram-bot\requests"
TIMEOUT = 120  # 最长等待秒数


def main():
    tool_name = os.environ.get("CLAUDE_TOOL_NAME", "?")
    try:
        tool_input = json.loads(os.environ.get("CLAUDE_TOOL_INPUT", "{}"))
    except json.JSONDecodeError:
        tool_input = {}

    # 生成请求文件
    os.makedirs(REQUESTS_DIR, exist_ok=True)
    req_id = str(uuid.uuid4())
    req_file = os.path.join(REQUESTS_DIR, f"{req_id}.json")
    resp_file = os.path.join(REQUESTS_DIR, f"{req_id}.resp")

    with open(req_file, "w", encoding="utf-8") as f:
        json.dump({
            "id": req_id,
            "tool": tool_name,
            "input": tool_input,
        }, f, ensure_ascii=False)

    # 轮询等待 Bot 写入审批结果
    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        if os.path.exists(resp_file):
            with open(resp_file, "r", encoding="utf-8") as f:
                result = f.read().strip()
            # 清理文件
            try:
                os.remove(req_file)
                os.remove(resp_file)
            except OSError:
                pass
            if result == "approved":
                sys.exit(0)  # 允许执行
            else:
                sys.exit(1)  # 拒绝执行
        time.sleep(0.5)

    # 超时 → 拒绝
    try:
        os.remove(req_file)
    except OSError:
        pass
    sys.exit(1)


if __name__ == "__main__":
    main()
