"""
Environment Check — 检测运行环境
=================================
检查 Python版本、pip包、摄像头、Claude CLI、磁盘空间。
"""

import os
import sys
import shutil
import subprocess


def check_python():
    v = sys.version_info
    ok = v >= (3, 10)
    print(f"  Python {v.major}.{v.minor}.{v.micro} ........ {'OK' if ok else 'FAIL (3.10+ required)'}")
    return ok


def check_disk():
    try:
        d = os.path.dirname(os.path.abspath(__file__))
        drive = os.path.splitdrive(d)[0] or "C:"
        usage = shutil.disk_usage(drive)
        gb = usage.free / (1024 ** 3)
        ok = gb > 2
        print(f"  Disk ({drive}) ............ {gb:.0f}GB free{' OK' if ok else ' LOW (<2GB)'}")
        return ok
    except Exception:
        print("  Disk .................. check failed")
        return True  # don't block


def check_camera():
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        if cap.isOpened():
            cap.release()
            print("  Camera ............... detected")
            return True
        cap.release()
        print("  Camera ............... not found (monitor disabled)")
        return True  # not required
    except ImportError:
        print("  Camera ............... opencv not installed")
        return True
    except Exception:
        print("  Camera ............... check failed")
        return True


def check_claude():
    paths = [
        os.path.expandvars(r"%APPDATA%\npm\claude.cmd"),
        os.path.expandvars(r"%APPDATA%\npm\claude"),
        shutil.which("claude"),
        shutil.which("claude.cmd"),
    ]
    for p in paths:
        if p and os.path.exists(p):
            print(f"  Claude CLI ........... found: {p}")
            return True
    print("  Claude CLI ........... NOT FOUND (install: npm i -g @anthropic-ai/claude-code)")
    return False


def check_packages():
    required = {
        "python-telegram-bot": ("python-telegram-bot", "~5MB"),
        "PIL": ("pillow", "~5MB"),
        "pystray": ("pystray", "~50KB"),
    }
    optional = {
        "pygame": ("pygame", "~15MB (voice intercom)"),
        "cv2": ("opencv-python", "~50MB (motion monitor)"),
        "pycaw": ("pycaw", "~1MB (volume control)"),
        "pyttsx3": ("pyttsx3", "~200KB (TTS warnings)"),
    }

    missing_req = []
    missing_opt = []

    print("\nRequired packages:")
    for mod, (pkg, size) in required.items():
        try:
            __import__(mod)
            print(f"  {pkg:25s} OK ({size})")
        except ImportError:
            print(f"  {pkg:25s} MISSING — {size}")
            missing_req.append(pkg)

    print("\nOptional packages:")
    for mod, (pkg, size) in optional.items():
        try:
            __import__(mod)
            print(f"  {pkg:25s} OK ({size})")
        except ImportError:
            print(f"  {pkg:25s} MISSING — {size}")
            missing_opt.append(pkg)

    if missing_req:
        print(f"\nMissing required: {len(missing_req)} package(s)")
        print(f"Install: pip install {' '.join(missing_req)}")
    if missing_opt:
        print(f"\nMissing optional: {len(missing_opt)} package(s)")
        print(f"Install: pip install {' '.join(missing_opt)}")

    return len(missing_req) == 0


def main():
    print("=" * 50)
    print("  Claude Telegram Bot — Environment Check")
    print("=" * 50)
    print()

    all_ok = True
    all_ok &= check_python()
    all_ok &= check_disk()
    check_camera()
    all_ok &= check_claude()
    pkgs_ok = check_packages()

    print()
    if all_ok and pkgs_ok:
        print("All checks passed! Run scripts/start.bat to launch.")
    elif not all_ok:
        print("Fix the FAIL items above before running.")
    else:
        print("Install missing packages, then run scripts/start.bat.")


if __name__ == "__main__":
    main()
