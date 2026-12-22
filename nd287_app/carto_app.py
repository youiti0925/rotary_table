"""CARTO（Capture・Explore）を使うときに開き、終わったら閉じる（2026-12-16 利用者）。

元から開いていればそれを使う。測り終えて取り込めたら閉じる。失敗したときは、画面を見られるように開いたままにする。
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

from . import carto_errdlg as E
from . import carto_uia as U
from .carto_export import EXPLORE_TITLE
from .carto_run import CAPTURE_TITLE, CartoError

PROGRAMS = {CAPTURE_TITLE: ("Capture", "Capture.exe"),
            EXPLORE_TITLE: ("Explore", "Renishaw.Calibration.Explore.exe")}


def exe_path(title):
    folder, name = PROGRAMS[title]
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Renishaw CARTO" / folder / name


def window(title):
    try:
        return U.Window(title)
    except U.UiaError:
        return None


def launch(title, *, say=lambda t: None, timeout=120, sleep=time.sleep, find=None, start=None,
           dialogs=None, dismiss=None, running=None, retries=1):
    """title の窓を返す。開いていなければ起動して待つ。

    起動直後に「Goodhew.Analytics のロード試行中に例外…」のようなエラー窓が出て落ちたら（2026-12-22）、
    その窓を閉じて、アプリが消えるのを待ち、retries 回（既定1回）だけ開き直す。2回目も落ちたら理由つきで止める。
    """
    find = find or (lambda t: window(t))
    w = find(title)
    if w is not None:
        return w
    path = exe_path(title)
    exe = PROGRAMS[title][1]
    if dialogs is None:
        dialogs = lambda: E.find_error_dialogs(exe, title)
    if dismiss is None:
        dismiss = E.dismiss
    if running is None:
        running = lambda: E.process_running(exe)
    if start is None:
        if not path.is_file():
            raise CartoError("screen", f"CARTO が見つかりません: {path}")
        # 自分のフォルダで起動しないと「Goodhew.Analytics のロード中に例外」で落ちる（実機で確認）
        start = lambda p: os.startfile(str(p), cwd=str(p.parent))

    def handle_errors():
        """エラー窓があれば閉じて、その文を返す。なければ None。"""
        found = dialogs()
        if not found:
            return None
        reasons = [E.describe(d) for d in found]
        for d in found:
            dismiss(d)
        say(f"{title} の起動でエラーの窓が出ました: {reasons[0]}。窓を閉じました")
        for _ in range(15):                               # 窓を閉じたあと、アプリが終わるのを待つ
            sleep(1.0)
            if not running():
                break
        return reasons[0]

    last = ""
    for attempt in range(retries + 1):
        say(f"{title} を起動しています" if attempt == 0 else f"{title} を開き直しています（{attempt}回目）")
        start(path)
        failed = False
        for _ in range(timeout):
            sleep(1.0)
            last = handle_errors() or ""
            if last:
                failed = True
                break
            w = find(title)
            if w is not None and w.elements():
                sleep(3.0)
                last = handle_errors() or ""            # 開いてから遅れて出るエラー窓
                if not last:
                    return w
                failed = True
                break
        if not failed:
            break                                       # 時間切れ（エラー窓は出ていない）
        if find(title) is not None and running():
            break
    if last:
        raise CartoError("screen", f"{title} が起動できません（エラーの窓: {last}）。"
                                   f"{'開き直しても同じでした。' if retries else ''}CARTO を手で開いて確かめてください")
    raise CartoError("screen", f"{title} が開きません")


def _find(w, auto_id, kind=None):
    for e in w.elements():
        if e.auto_id == auto_id and (kind is None or e.control_type == kind):
            return e
    return None


def _wait(w, auto_id, sleep, timeout=60):
    for _ in range(timeout):
        e = _find(w, auto_id)
        if e is not None:
            return e
        sleep(1.0)
    raise CartoError("screen", f"CARTO の画面に「{auto_id}」が出ません")


def maximize(w):
    """入力欄の場所は画面の文字の位置から計算するので、実機で通したのと同じ最大化にそろえる。"""
    ctypes.windll.user32.ShowWindow(w.hwnd, 3)
    time.sleep(1.0)


def open_capture(*, say=lambda t: None, sleep=time.sleep, need_xr20=True):
    """Capture を回転軸（XR20）の測定画面にして返す。XR20 が切れていればつなぐ。"""
    w = launch(CAPTURE_TITLE, say=say, sleep=sleep)
    maximize(w)
    w.front()
    try:
        tab = _find(w, "LandingScreenModes_XR20DeviceButton")
        if tab is None and _find(w, "データ設定") is None:
            sleep(5.0)
            tab = _find(w, "LandingScreenModes_XR20DeviceButton")
        if tab is not None:                                  # 最初の画面
            tab.select()
            sleep(1.5)
            _wait(w, "LandingScreenModes_RotaryModeButton", sleep).invoke()
        _wait(w, "データ設定", sleep)
        if need_xr20:
            connect_xr20(w, say=say, sleep=sleep)
    finally:
        w.release()
    return w


def _xr20_connected(w):
    e = _find(w, "XR20StatusView_Status")
    return e is not None and e.name not in ("", "切断")


def connect_xr20(w, *, say=lambda t: None, sleep=time.sleep):
    for _ in range(10):                                       # 自分でつながるのを少し待つ
        if _xr20_connected(w):
            return
        sleep(1.0)
    say("XR20 を探しています")
    _wait(w, "XR20StatusView_OpenBrowseButton", sleep).invoke()
    box = _wait(w, "BrowseXR20Dialog_AvailableDevicesListBox", sleep)
    del box
    item = None
    for _ in range(40):
        items = [e for e in w.elements() if e.control_type == U.LISTITEM]
        if items:
            item = items[0]
            break
        sleep(1.0)
    if item is None:
        cancel = _find(w, "BrowseXR20Dialog_CancelButton")
        if cancel is not None:
            cancel.invoke()
        raise CartoError("xr20", "XR20 が見つかりません。XR20 の電源を入れて、もう一度②を押してください")
    item.select()
    sleep(0.5)
    _wait(w, "BrowseXR20Dialog_ConnectButton", sleep).invoke()
    for _ in range(40):
        if _xr20_connected(w):
            return
        sleep(1.0)
    raise CartoError("xr20", "XR20 につながりません。電源と電池を確かめてください")


def open_explore(*, say=lambda t: None, sleep=time.sleep):
    w = launch(EXPLORE_TITLE, say=say, sleep=sleep)
    maximize(w)
    return w


def close(title, *, sleep=time.sleep, timeout=20):
    """窓を閉じる（×と同じ）。閉じきらない（確認が出た等）ときは False。無理に終わらせない。"""
    u = ctypes.windll.user32
    u.FindWindowW.restype = wintypes.HWND
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    h = u.FindWindowW(None, title)
    if not h:
        return True
    u.PostMessageW(h, 0x0010, 0, 0)
    for _ in range(timeout):
        sleep(1.0)
        if not u.FindWindowW(None, title):
            return True
    return False


def close_all(*, say=lambda t: None):
    for title in (EXPLORE_TITLE, CAPTURE_TITLE):
        if not close(title):
            say(f"{title} が閉じません。画面を確かめて閉じてください")
