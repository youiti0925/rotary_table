# -*- coding: utf-8 -*-
"""検索ボタンを押したあとの「検索中なのでお待ちください」の表示（どの検索も同じ文にそろえる）。

出すもの: 今どこを探しているか／何件中何件目か／経過秒／あと何秒くらいか。
あと何秒かは「件数の進み」か「前回かかった実際の秒」から出す。根拠が無い時は経過秒だけ（当てずっぽうの数字は出さない）。
前回の秒は ND287_search_seconds.json（アプリの隣）に、検索の種類ごとに最後の1回分だけ覚える。
"""
import json
import time

_MIN_DONE = 20      # 件数の進みから残りを出すのに必要な最低件数
_MIN_SEC = 2.0      # 始めて2秒たつまでは残りを出さない


def _store_path():
    from .settings import app_dir
    return app_dir() / "ND287_search_seconds.json"


def load_last(key):
    try:
        v = json.loads(_store_path().read_text(encoding="utf-8")).get(key)
        return float(v) if v else None
    except Exception:           # noqa: BLE001
        return None


def save_last(key, seconds):
    try:
        p = _store_path()
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:       # noqa: BLE001
            d = {}
        d[key] = round(float(seconds), 1)
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:           # noqa: BLE001
        pass


def _span(sec):
    sec = max(1, int(round(sec)))
    return f"{sec // 60}分{sec % 60:02d}秒" if sec >= 60 else f"{sec}秒"


def remaining(done, total, elapsed, last=None):
    """あと何秒か。根拠が無ければ None。件数の進みを優先し、無ければ前回の秒から経過を引く。"""
    if total and done >= _MIN_DONE and elapsed >= _MIN_SEC and total > done:
        return elapsed / done * (total - done)
    if last and not (total and done):
        return max(0.0, last - elapsed) if elapsed < last else None
    return None


def build_text(where, done, total, elapsed, last=None):
    parts = ["検索中なのでお待ちください"]
    if where:
        parts.append(where)
    if total:
        parts.append(f"{done:,} / {total:,} 件目")
    parts.append(f"経過 {_span(elapsed)}")
    left = remaining(done, total, elapsed, last)
    if left is not None:
        parts.append(f"あと約{_span(left)}" + ("" if total and done else "（前回は約" + _span(last) + "）"))
    elif last and elapsed >= last:
        parts.append(f"前回は約{_span(last)}でしたが、今回はもう少しかかっています")
    elif last:
        parts.append(f"前回は約{_span(last)}")
    return "。".join(parts) + "。"


class SearchWait:
    """label に出す。start() で始め、set_progress() を（どのスレッドからでなくてもよい、画面側で）呼び、finish() で止める。
    1秒ごとに経過秒だけ自分で更新する（探す側が固まっていても、画面が生きていると分かる）。"""

    def __init__(self, label, key, parent=None):
        from PySide6 import QtCore as _QC
        self.label, self.key = label, key
        self.where, self.done, self.total = "", 0, 0
        self.t0 = 0.0
        self.last = None
        self.running = False
        self._old_style = None
        self.timer = _QC.QTimer(parent if parent is not None else label)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

    def start(self, where=""):
        self.where, self.done, self.total = where, 0, 0
        self.t0 = time.time()
        self.last = load_last(self.key)
        self.running = True
        self._old_style = self.label.styleSheet() if hasattr(self.label, "styleSheet") else None
        if self._old_style is not None:                 # 待っていると一目で分かるよう、太字・濃い青で
            self.label.setStyleSheet("color:#1e3a8a; font-weight:bold;")
        self._tick()
        self.timer.start()

    def set_progress(self, where=None, done=None, total=None):
        if where is not None:
            self.where = where
        if done is not None:
            self.done = done
        if total is not None:
            self.total = total
        if self.running:
            self._tick()

    def _tick(self):
        if self.running:
            self.label.setText(build_text(self.where, self.done, self.total, time.time() - self.t0, self.last))

    def finish(self, remember=True):
        """止める。かかった秒を返す（次回の目安に覚える）。"""
        if not self.running:
            return 0.0
        self.running = False
        self.timer.stop()
        if getattr(self, "_old_style", None) is not None:
            self.label.setStyleSheet(self._old_style)
        el = time.time() - self.t0
        if remember and el >= 1.0:
            save_last(self.key, el)
        return el


class StatusLabel:
    """setText だけを持つ、画面下の帯（statusBar）用の入れ物。"""

    def __init__(self, bar):
        self.bar = bar

    def setText(self, text):
        self.bar.showMessage(text)


_LIVE_RELAYS = set()


def make_relay():
    """裏のスレッドから画面へ知らせる受け口。画面（窓）より長く生きる。
    裏のスレッドが、閉じかけの窓へ直接 emit すると落ちる（試験で Segmentation fault。窓が先に消えても、受け口は消えないので安全）。
    prog(世代, 場所, 済み, 全部) と done(世代, 番号, 失敗の理由)。窓は受け口の信号につなぐ。窓が消えれば接続は自動で外れる。"""
    from PySide6 import QtCore

    class _Relay(QtCore.QObject):
        prog = QtCore.Signal(int, str, int, int)
        done = QtCore.Signal(int, str, str)

        def __init__(self):
            super().__init__()
            self.done.connect(self._drop)

        @QtCore.Slot(int, str, str)
        def _drop(self, *_a):
            _LIVE_RELAYS.discard(self)
            self.deleteLater()

    r = _Relay()
    _LIVE_RELAYS.add(r)
    return r
