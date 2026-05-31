# Claude Telegram Bot

在手机上远程操控 PC 端的 Claude Code，支持实时聊天、截屏、摄像头拍照、语音对讲、运动检测监控。

## 快速开始

### 1. 环境检测
```
scripts\check_env.py
```
会检查 Python 版本、磁盘空间、摄像头、Claude CLI、依赖包。缺失包会显示大小。

### 2. 安装
```
scripts\setup.bat
```
自动安装依赖包 + 引导创建 Telegram Bot + 配置 Token。

### 3. 启动
```
scripts\start.bat
```
Bot 在系统托盘常驻。右键菜单：Start/Stop Monitor（运动检测）、Quit（退出）。

### 4. 开机自启
将 `scripts\start.bat` 快捷方式放入 `shell:startup` 文件夹。

## 依赖

| 级别 | 包名 | 大小 | 功能 |
|------|------|------|------|
| 核心 | python-telegram-bot, pillow, pystray | ~5MB | 聊天、截图、托盘 |
| 语音 | pygame | ~15MB | 语音消息播放 |
| 监控 | opencv-python, pycaw, pyttsx3 | ~65MB | 运动检测、TTS、音量 |

- 完整安装：`pip install -r requirements.txt`
- 最小安装：`pip install -r requirements-core.txt`（无监控/语音）

## 手机端命令

| 命令 | 功能 |
|------|------|
| 发消息 | 与 Claude 对话 |
| `/screenshot` | 截屏 |
| `/camera` | 拍照 |
| `/dir [路径]` | 列目录 |
| `/sendfile <路径>` | 回传文件 |
| `/clipboard [文字]` | 读/写剪贴板 |
| `/type <文字>` | 粘贴到 PC |
| `/vol mute\|up\|down` | 音量控制 |
| `/monitor` | 开关运动检测 |
| `/order` | 所有指令 |
| 发语音 | PC 播放 |
| 发文件/图片 | 保存到 PC |

## 文件结构

```
├── src/             # 源代码
├── scripts/         # 安装/启动脚本
├── config/          # 配置模板
├── requirements.txt # 完整依赖
├── requirements-core.txt # 最小依赖
└── downloads/       # 运行时：接收文件
```

## 要求

- Windows 10/11
- Python 3.10+
- Claude Code CLI (`npm i -g @anthropic-ai/claude-code`)
- 摄像头（监控功能可选）
