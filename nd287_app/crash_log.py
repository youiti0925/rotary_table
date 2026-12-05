# -*- coding: utf-8 -*-
"""アプリが落ちたときの記録（2026-12-05 機番を入れている途中で落ちた。exe は画面だけなので、どこで落ちたかが残らなかった）。

アプリの場所の「記録\\落ちた記録.txt」に書き足す:
  - 落ちる直前の Python の場所（faulthandler。全部のスレッド）
  - 拾われなかった Python のエラー（画面・裏のスレッドとも）
  - Qt の警告・致命的なエラー
測った値や機械には触らない。書けなければ何もしない（アプリは止めない）。
"""
import datetime
import faulthandler
import sys
import threading
import traceback
from pathlib import Path

_file = None                 # faulthandler が書く先（開いたままにしておく）
LOG_NAME = "落ちた記録.txt"


def log_path(base=None):
    if base is None:
        from .settings import app_dir
        base = app_dir()
    return Path(base) / "記録" / LOG_NAME


def _write(text):
    try:
        if _file is not None:
            _file.write(text if text.endswith("\n") else text + "\n")
            _file.flush()
    except Exception:
        pass


def _stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def install(base=None):
    """起動のはじめに1回呼ぶ。書いた先の Path を返す（書けなければ None）。"""
    global _file
    try:
        p = log_path(base)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and p.stat().st_size > 2_000_000:          # 大きくなりすぎたら古い分を1つだけ残す
            p.replace(p.with_suffix(".old.txt"))
        _file = open(p, "a", encoding="utf-8", buffering=1)
    except Exception:
        return None
    _write(f"==== 起動 {_stamp()} ====")
    try:
        faulthandler.enable(file=_file, all_threads=True)
    except Exception:
        pass

    prev_hook = sys.excepthook

    def hook(t, v, tb):
        _write(f"---- 拾われなかったエラー {_stamp()} ----\n" + "".join(traceback.format_exception(t, v, tb)))
        try:
            prev_hook(t, v, tb)
        except Exception:
            pass
    sys.excepthook = hook

    def thook(args):
        _write(f"---- 裏の処理のエラー {_stamp()}（{getattr(args.thread, 'name', '')}）----\n"
               + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    threading.excepthook = thook

    try:
        from PySide6 import QtCore

        def qt_handler(mode, ctx, msg):
            if mode in (QtCore.QtMsgType.QtWarningMsg, QtCore.QtMsgType.QtCriticalMsg, QtCore.QtMsgType.QtFatalMsg):
                where = f"{ctx.file}:{ctx.line} {ctx.function}" if ctx and ctx.file else ""
                _write(f"[Qt {mode.name}] {_stamp()} {msg} {where}")
                if mode == QtCore.QtMsgType.QtFatalMsg:
                    _write("".join(traceback.format_stack()))
        QtCore.qInstallMessageHandler(qt_handler)
    except Exception:
        pass
    return p
