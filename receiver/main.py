"""班级远程点名 · 接收端入口。"""
import ctypes
import os
import sys


def _enable_dpi() -> None:
    if not sys.platform.startswith("win"):
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
        except Exception:
            pass


def _taskbar_id() -> None:
    if not sys.platform.startswith("win"):
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            "ClassCall.Receiver.1")
    except Exception:
        pass


if __name__ == "__main__":
    _enable_dpi()
    _taskbar_id()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ui import run

    run()
