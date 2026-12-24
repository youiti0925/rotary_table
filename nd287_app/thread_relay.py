# -*- coding: utf-8 -*-
"""裏のスレッドから窓の信号（Signal）へ知らせる時の、落ちない受け口（2026-12-24）。

裏のスレッドが、閉じかけの（C++ が消える途中の）窓へ直接 emit すると、アクセス違反で落ちる
（検索中に窓を閉じると Segmentation fault。15回中3回。会社PCの「落ちた記録」にも access violation が出ていた）。
make_safe(窓, "信号の名前", ...) を窓の __init__ で1回呼ぶと、そのあと `self.said.emit(...)` を
 ・窓の（画面の）スレッドから呼んだ時: 今までどおりその場で emit
 ・裏のスレッドから呼んだ時: 窓より長く生きる受け口へ渡し、画面のスレッドで、窓がまだ生きている時だけ emit
にする。connect・disconnect は今までどおり。呼ぶ側の書き方は変えない。
"""
import weakref

from PySide6 import QtCore

_HUB = None


def _hub():
    global _HUB
    if _HUB is None:
        class _Hub(QtCore.QObject):
            call = QtCore.Signal(object, object)

            def __init__(self):
                super().__init__()
                self.call.connect(self._run, QtCore.Qt.QueuedConnection)

            @QtCore.Slot(object, object)
            def _run(self, safe, args):
                safe._deliver(args)

        h = _Hub()
        app = QtCore.QCoreApplication.instance()
        if app is not None and h.thread() is not app.thread():
            h.moveToThread(app.thread())
        _HUB = h
    return _HUB


def _alive(obj):
    try:
        import shiboken6
        return obj is not None and shiboken6.isValid(obj)
    except Exception:
        return obj is not None


class SafeSignal:
    """窓の Signal の代わり。connect/disconnect/emit を持つ。"""

    def __init__(self, owner, name):
        self._ref = weakref.ref(owner)
        self._name = name
        self._real = getattr(owner, name)
        self._thread = owner.thread()

    def connect(self, *a, **k):
        return self._real.connect(*a, **k)

    def disconnect(self, *a, **k):
        return self._real.disconnect(*a, **k)

    def emit(self, *args):
        if QtCore.QThread.currentThread() is self._thread:
            return self._real.emit(*args)
        _hub().call.emit(self, args)

    def __call__(self, *args):
        """信号の名前が QDialog.done と同じ（CartoRunDialog などの done）でも、accept/reject が呼ぶ本来の done が動くようにする。"""
        owner = self._ref()
        if self._name == "done" and owner is not None:
            from PySide6 import QtWidgets
            if isinstance(owner, QtWidgets.QDialog):
                return QtWidgets.QDialog.done(owner, *args)
        raise TypeError(f"{self._name} は信号です。emit を使ってください")

    def _deliver(self, args):
        owner = self._ref()
        if not _alive(owner):
            return
        try:
            self._real.emit(*args)
        except RuntimeError:
            pass                                   # 窓が先に消えた


def make_safe(owner, *names):
    _hub()                                         # 画面のスレッドで受け口を作っておく
    for n in names:
        setattr(owner, n, SafeSignal(owner, n))
