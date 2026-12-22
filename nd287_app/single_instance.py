"""二重起動を防ぐ（2026-12-22 会社PCでアプリが2つ・3つ同時に起動した）。

同じ使い方（本番／練習／疑似デバイス）のアプリがもう動いていたら、動いている方の窓を前に出して、自分は終わる。
動いているかは鍵のファイル（QLockFile）で見る。窓が出る前の起動の途中でも分かり、落ちたあとの鍵は Qt が持ち主の有無を見て外す。
「前に出して」は QLocalSocket で伝える（同じPC・同じ利用者の中だけ）。
"""
from __future__ import annotations

import getpass

from PySide6 import QtCore, QtNetwork

CONNECT_MS = 1000
CURRENT_KIND = "main"            # acquire が入れる（gui.run が同じ名前で待ち受ける）
_lock = None


def server_name(kind="main"):
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return "nd287_single_" + "".join(ch if ch.isalnum() else "_" for ch in f"{user}_{kind}")


def acquire(kind="main"):
    """自分が1つ目なら True（鍵は終わるまで持つ）。もう動いていれば、そちらへ「前に出して」と伝えて False。"""
    global CURRENT_KIND, _lock
    CURRENT_KIND = kind
    lock = QtCore.QLockFile(QtCore.QDir(QtCore.QDir.tempPath()).filePath(server_name(kind) + ".lock"))
    lock.setStaleLockTime(0)                     # 時間では外さない（1日開けたままでも1つ）
    if lock.tryLock(0):
        _lock = lock
        return True
    if lock.error() != QtCore.QLockFile.LockFailedError:
        return True                              # 鍵を作れない PC では、起動を止めない
    ask_front(kind)
    return False


def ask_front(kind="main", connect_ms=CONNECT_MS):
    """動いている方に「前に出して」と伝える。伝わったら True。"""
    sock = QtNetwork.QLocalSocket()
    sock.connectToServer(server_name(kind))
    if not sock.waitForConnected(connect_ms):
        return False
    _allow_foreground()
    sock.write(b"front\n")
    sock.waitForBytesWritten(connect_ms)
    sock.disconnectFromServer()
    return True


def _allow_foreground():
    """Windows は、後ろの窓が自分で前に出るのを断る。いま開かれた側（前に出る権利がある）が、相手に許す。"""
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:
        pass


def listen(on_front, kind="main", parent=None):
    """2つ目からの「前に出して」を受ける。戻り値は持っておくこと。"""
    name = server_name(kind)
    QtNetwork.QLocalServer.removeServer(name)
    server = QtNetwork.QLocalServer(parent)
    if not server.listen(name):
        return None

    def got():
        while server.hasPendingConnections():
            server.nextPendingConnection().deleteLater()
            on_front()                           # つながったこと自体が「前に出して」
    server.newConnection.connect(got)
    return server


def bring_to_front(win):
    win.setWindowState((win.windowState() & ~QtCore.Qt.WindowMinimized) | QtCore.Qt.WindowActive)
    win.show()
    win.raise_()
    win.activateWindow()
