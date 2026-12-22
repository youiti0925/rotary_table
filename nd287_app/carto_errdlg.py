"""CARTO を開いた直後に出る「起動エラーの窓」を見つけて閉じる（2026-12-22 ゆうさん）。

実際に出た窓: 「モジュール Goodhew.Analytics のロード試行中に例外が発生しました。アプリケーションが終了します。」
閉じたあとに Capture が消えていたら、carto_app.launch が1回だけ開き直す。
画面の読み書きだけで、機械には触らない。Windows 以外では何も見つけない。
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
from ctypes import wintypes

# 窓の文・タイトルにこれが入っていたら起動エラーの窓とみなす（ふつうの確認窓は閉じない）
ERROR_WORDS = ("Goodhew", "ロード試行中", "例外が発生", "アプリケーションが終了", "Unhandled", "Exception",
               "例外", "has stopped working", "動作を停止")


def is_launch_error(title: str, text: str) -> bool:
    s = f"{title}\n{text}"
    return any(w in s for w in ERROR_WORDS)


def process_running(exe_name: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/NH", "/FO", "CSV"],
                             capture_output=True, text=True, timeout=15,
                             creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return exe_name.lower() in out.lower()


def _image_name(pid: int) -> str:
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)                 # QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        n = wintypes.DWORD(520)
        k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        return buf.value.replace("/", "\\").rsplit("\\", 1)[-1]
    finally:
        k.CloseHandle(h)


def _text(hwnd) -> str:
    u = ctypes.windll.user32
    n = u.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def find_error_dialogs(exe_name: str, main_title: str) -> list[dict]:
    """exe_name のプロセスが出している、メイン窓以外の窓のうち、起動エラーらしい物。"""
    if sys.platform != "win32":
        return []
    u = ctypes.windll.user32
    found: list[dict] = []
    ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def child_texts(hwnd):
        out: list[str] = []

        def cb(h, _):
            t = _text(h)
            if t:
                out.append(t)
            return True
        u.EnumChildWindows(hwnd, ENUM(cb), 0)
        return out

    def top(hwnd, _):
        if not u.IsWindowVisible(hwnd):
            return True
        title = _text(hwnd)
        if title == main_title:
            return True
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if _image_name(pid.value).lower() != exe_name.lower():
            return True
        text = "\n".join(child_texts(hwnd))
        if is_launch_error(title, text):
            found.append({"hwnd": int(hwnd), "title": title, "text": text})
        return True

    u.EnumWindows(ENUM(top), 0)
    return found


def dismiss(dialog: dict) -> None:
    """OK（なければ閉じる）を押す。"""
    if sys.platform != "win32":
        return
    u = ctypes.windll.user32
    hwnd = dialog["hwnd"]
    ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    buttons: list[int] = []

    def cb(h, _):
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, cls, 64)
        if cls.value.lower() == "button":
            buttons.append(int(h))
        return True
    u.EnumChildWindows(hwnd, ENUM(cb), 0)
    if buttons:
        u.PostMessageW(wintypes.HWND(buttons[0]), 0x00F5, 0, 0)       # BM_CLICK
    else:
        u.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)             # WM_CLOSE


def describe(dialog: dict) -> str:
    text = " ".join(dialog.get("text", "").split())
    return f"「{dialog.get('title', '')}」{text}"[:200]
