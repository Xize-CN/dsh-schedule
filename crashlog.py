# -*- coding: utf-8 -*-
"""崩溃日志：把未捕获异常写入文件，便于在手机上排查闪退。

Android 上没有控制台，Python 异常默认随进程消失，用户只能看到"闪退"。
这里做两件事：

1. 安装全局异常钩子（sys.excepthook），任何未捕获异常连同 traceback
   写进 <应用私有目录>/crash.log。
2. 启动时若检测到此前的崩溃日志，把内容展示在界面上（或至少打印到
   logcat），方便一次定位问题。

注意：导入本模块不会触碰 Kivy 图形栈，可在极早期安全调用。
"""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime

_MAX_SIZE = 256 * 1024  # 日志超过 256KB 时轮转，避免无限增长


def log_dir() -> str:
    """崩溃日志目录。优先 ANDROID_PRIVATE，其次用户目录。"""
    base = os.environ.get("ANDROID_PRIVATE")
    if not base:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        base = os.path.join(base, "xuexitong-app")
    try:
        os.makedirs(base, exist_ok=True)
    except Exception:
        base = os.path.expanduser("~")
    return base


def log_path() -> str:
    return os.path.join(log_dir(), "crash.log")


def _rotate_if_needed(path: str) -> None:
    try:
        if os.path.exists(path) and os.path.getsize(path) > _MAX_SIZE:
            os.replace(path, path + ".old")
    except Exception:
        pass


def write(text: str) -> None:
    """追加一条日志。绝不抛异常——日志失败不能影响主流程。"""
    path = log_path()
    try:
        _rotate_if_needed(path)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n{'=' * 60}\n{datetime.now():%Y-%m-%d %H:%M:%S}\n{text}\n")
    except Exception:
        pass
    # Android 上同时打到 stdout，adb logcat 也能看到
    try:
        print(f"[crash-log] {text}", flush=True)
    except Exception:
        pass


def install() -> None:
    """安装全局异常钩子。放在程序最开头调用。"""
    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        write("未捕获异常:\n" + detail)
        try:
            sys.__excepthook__(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = _hook

    # Python 3.8+ 的线程异常钩子（后台线程里的异常默认只打印不退出）
    try:
        def _thread_hook(args):
            detail = "".join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback))
            write(f"线程 {args.thread.name} 未捕获异常:\n{detail}")
        import threading
        threading.excepthook = _thread_hook
    except Exception:
        pass


def read_previous() -> str:
    """读取上次崩溃内容（如果存在），供界面展示。"""
    path = log_path()
    try:
        if not os.path.exists(path):
            return ""
        with open(path, encoding="utf-8", errors="replace") as f:
            data = f.read()
        # 只取最后 4000 字符，避免界面被撑爆
        return data[-4000:].strip()
    except Exception:
        return ""


def clear() -> None:
    for p in (log_path(), log_path() + ".old"):
        try:
            os.remove(p)
        except OSError:
            pass
