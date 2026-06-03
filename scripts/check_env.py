import os
import shutil
import sys


def check_python():
    v = sys.version_info
    ok = v >= (3, 10)
    print(f"  Python {v.major}.{v.minor}.{v.micro} ........ {'OK' if ok else 'FAIL (3.10+ required)'}")
    return ok


def check_disk():
    try:
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        drive = os.path.splitdrive(root)[0] or "C:"
        usage = shutil.disk_usage(drive)
        gb = usage.free / (1024 ** 3)
        ok = gb > 2
        print(f"  Disk ({drive}) ............ {gb:.0f}GB free{' OK' if ok else ' LOW (<2GB)'}")
        return ok
    except Exception:
        print("  Disk .................. check failed")
        return True


def check_camera():
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        ok = cap.isOpened()
        cap.release()
        print("  Camera ............... detected" if ok else "  Camera ............... not found")
        return True
    except ImportError:
        print("  Camera ............... opencv-python not installed")
        return True
    except Exception:
        print("  Camera ............... check failed")
        return True


def check_claude():
    candidates = [
        os.path.expandvars(r"%APPDATA%\npm\claude.cmd"),
        os.path.expandvars(r"%APPDATA%\npm\claude"),
        shutil.which("claude"),
        shutil.which("claude.cmd"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            print(f"  Claude CLI ........... found: {path}")
            return True
    print("  Claude CLI ........... not found")
    return False


def check_packages():
    required = {
        "telegram": "python-telegram-bot",
        "PIL": "pillow",
        "pystray": "pystray",
    }
    optional = {
        "cv2": "opencv-python",
        "pycaw": "pycaw",
        "pyttsx3": "pyttsx3",
        "pygame": "pygame",
    }

    missing_required = []
    print("\nRequired packages:")
    for module, package in required.items():
        try:
            __import__(module)
            print(f"  {package:25s} OK")
        except ImportError:
            print(f"  {package:25s} MISSING")
            missing_required.append(package)

    missing_optional = []
    print("\nOptional packages:")
    for module, package in optional.items():
        try:
            __import__(module)
            print(f"  {package:25s} OK")
        except ImportError:
            print(f"  {package:25s} MISSING")
            missing_optional.append(package)

    if missing_required:
        print(f"\nInstall required packages: pip install {' '.join(missing_required)}")
    if missing_optional:
        print(f"Install optional packages: pip install {' '.join(missing_optional)}")
    return not missing_required


def main():
    print("=" * 50)
    print("  Claude Telegram Bot - Environment Check")
    print("=" * 50)
    print()

    all_ok = check_python()
    all_ok &= check_disk()
    check_camera()
    all_ok &= check_claude()
    packages_ok = check_packages()

    print()
    if all_ok and packages_ok:
        print("All checks passed. Run start.bat to launch.")
    elif not all_ok:
        print("Fix the failed items above before running.")
    else:
        print("Install missing packages, then run start.bat.")


if __name__ == "__main__":
    main()
