# -*- coding: utf-8 -*-
"""2軸テーブルで測る前の、測らない軸の確かめ（2026-12-05 利用者）。

傾斜と回転を取り違えて動かすとケガになる。測るときは、測らない方の軸を操作盤の「軸取り外し」で無効にする。
・機械（PMC G0124/F0110）を読んで、測らない軸が有効のままなら、測定を始めない。画面に大きく出す。
・やむを得ず両軸有効で測るときは、チェック「両軸有効のまま測る」を入れたときだけ始められる。
・機械が読めないときは、人が目で確かめてチェックを入れたときだけ始められる。

どの軸を測るかが分からないとき（通常の画面）は、「有効な軸が 2 つ以上」を「両軸有効」とみる。
はじめてモードの手順どおり、つないでいない軸は取り外したまま・測る軸だけ有効にする使い方が前提。"""
import threading

from PySide6 import QtCore, QtGui, QtWidgets

from . import easy_flow

OK, LEFT_ON, UNKNOWN = "ok", "left_on", "unknown"


def gate(names, detached, used=None):
    """機械の軸の名前・取り外し中の軸・測る軸 → {"state", "left"（有効のままの測らない軸）, "enabled"}。
    detached が None（読めない）・名前が無いときは UNKNOWN。"""
    if detached is None or not names:
        return {"state": UNKNOWN, "left": [], "enabled": []}
    off = {str(a).upper() for a in detached}
    enabled = [str(n).upper() for n in names if str(n).upper() not in off]
    used = [str(a).upper() for a in (used or []) if a]
    if used:
        left = [a for a in enabled if a not in used]
    else:
        left = enabled if len(enabled) >= 2 else []
    return {"state": LEFT_ON if left else OK, "left": left, "enabled": enabled}


def read_machine(settings, host, client_factory=None):
    """機械を1回読む（書かない）。(軸の名前, 取り外し中の軸)。読めなければ (None, None)。"""
    from . import focas_client
    if not host:
        return None, None
    factory = client_factory or (lambda st: focas_client.make_client(st))
    client = None
    try:
        port = int(settings.get("focas_port") or 8193)
    except (TypeError, ValueError):
        port = 8193
    try:
        client = factory(settings)
        client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                                "families": dict(settings.get("focas_families") or {})})
        names = (client.call("identify") or {}).get("axis_names") or []
        if not names:
            return None, None
        g = (client.call("pmc_read", {"area": "G", "start": 124, "end": 124}) or {}).get("bytes") or [0]
        f = (client.call("pmc_read", {"area": "F", "start": 110, "end": 110}) or {}).get("bytes") or [0]
        return [str(n).upper() for n in names], easy_flow.detached_axes(names, g[0], f[0])
    except Exception:
        return None, None
    finally:
        if client is not None:
            try:
                client.call("disconnect")
            except Exception:
                pass
            try:
                client.close()
            except Exception:
                pass


def headline(g):
    """大きく出す1行。"""
    if g["state"] == OK:
        return "測らない方の軸は、取り外されています"
    if g["state"] == LEFT_ON:
        return "⚠ 測らない軸が有効のままです: " + "・".join(f"{a}軸" for a in g["left"]) + "\n操作盤で取り外してください"
    return "⚠ 測らない方の軸を、\n操作盤で取り外してから測ってください"


def detail(g):
    if g["state"] == OK:
        return "機械を読んで確かめました（有効な軸: " + ("・".join(f"{a}軸" for a in g["enabled"]) or "なし") + "）。"
    if g["state"] == LEFT_ON and g.get("care"):         # 製品の軸が分かっている: 製品に関係ない軸を並べない（2026-12-13）
        on = [a for a in g["enabled"] if a in g["care"]]
        return ("この製品の軸で、いま有効なのは " + "・".join(f"{a}軸" for a in on) + "（機械のほかの軸は、ここでは見ていません）。"
                "測らない軸を間違えて動かすとケガをします。取り外すと、ここが自動で変わります。")
    if g["state"] == LEFT_ON:
        return ("有効な軸: " + "・".join(f"{a}軸" for a in g["enabled"]) + "。測らない軸を間違えて動かすとケガをします。"
                "取り外すと、ここが自動で変わります。")
    return "機械から軸の取り外しの状態が読めません。目で確かめてください（測らない軸を間違えて動かすとケガをします）。"


def check_label(g, verb="測る"):
    """チェックの文。両軸有効のとき／読めないときで分ける。"""
    if g["state"] == UNKNOWN:
        return "測らない軸を取り外したのを、目で確かめた"
    return f"やむを得ず、測らない軸が有効のまま{verb}"


class _Reader(QtCore.QObject):
    done = QtCore.Signal(object)


class AxisGateDialog(QtWidgets.QDialog):
    """始める前の確かめの窓。read() は {"state",…}（gate の戻り値）を返す（時間がかかってよい・別の糸で呼ぶ）。
    取り外されれば自動で［測る］が押せるようになる。両軸有効・読めないときは、チェックを入れたときだけ押せる。
    exec() のあと: self.override（チェックで通したか）。"""

    def __init__(self, parent, first, read=None, interval_ms=1500, big=False, go_text="測る", verb="測る", which=None):
        super().__init__(parent)
        self.setWindowTitle("測らない軸の確認")
        self.setModal(True)
        self.read = read
        self.verb = verb                                 # チェックの文の動き（「測る」／プログラムを「送る」）
        self.override = False
        self.g = first
        self._busy = False
        # 字の大きさは px で決める（画面の色の決まり（スタイルシート）が字の大きさを上書きするため、setFont では効かない）
        base = max(11, QtGui.QFontInfo(self.font()).pixelSize())
        k = 1.5 if big else 1.0                          # はじめてモード: 字の大きい画面に合わせる
        self._px = {"head": int(base * 2.0 * k), "body": int(base * 1.2 * k), "btn": int(base * 1.15 * k)}
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        self.head = QtWidgets.QLabel()
        self.head.setWordWrap(True)
        self.body = QtWidgets.QLabel()
        self.body.setWordWrap(True)
        self.body.setStyleSheet(f"font-size:{self._px['body']}px;")
        # which＝(傾斜を測るか, 傾斜の軸の文字, 回転の軸の文字)。渡すと、左に2軸テーブルの絵を出す
        # （動かす軸＝橙の矢印、取り外す軸＝灰色の点線と ✕。取り違えるとケガになるので、字だけでなく絵でも見せる。2026-12-08 利用者）
        self.pic = None
        if which is not None:
            from . import easy_art, main_top
            top = QtWidgets.QHBoxLayout()
            top.setSpacing(14)
            ph = int(self._px["body"] * (10.5 if big else 10))
            pw = int(ph * 520 / 250)
            self.pic = QtWidgets.QLabel()
            dpr = max(1.0, self.devicePixelRatioF()) * 2
            self.pic.setPixmap(main_top.svg_pixmap(easy_art.two_axis_which(*which), pw, ph, dpr))
            self.pic.setFixedSize(pw, ph)
            top.addWidget(self.pic, 0, QtCore.Qt.AlignTop)
            col = QtWidgets.QVBoxLayout()
            col.setSpacing(8)
            col.addWidget(self.head)
            col.addWidget(self.body)
            col.addStretch(1)
            top.addLayout(col, 1)
            lay.addLayout(top)
        else:
            lay.addWidget(self.head)
            lay.addWidget(self.body)
        self.chk = QtWidgets.QCheckBox()
        self.chk.setStyleSheet(f"font-size:{self._px['body']}px;")
        self.chk.toggled.connect(lambda _c: self._sync())
        lay.addWidget(self.chk)
        row = QtWidgets.QHBoxLayout()
        self.b_reread = QtWidgets.QPushButton("機械を読み直す")
        self.b_reread.clicked.connect(self._tick)
        self.b_reread.setVisible(read is not None)
        row.addWidget(self.b_reread)
        row.addStretch(1)
        self.b_go = QtWidgets.QPushButton(go_text)
        self.b_go.setObjectName("primary")
        self.b_go.clicked.connect(self._go)
        self.b_no = QtWidgets.QPushButton("やめる")
        self.b_no.clicked.connect(self.reject)
        row.addWidget(self.b_go)
        row.addWidget(self.b_no)
        lay.addLayout(row)
        for b in (self.b_reread, self.b_go, self.b_no):
            b.setStyleSheet(f"font-size:{self._px['btn']}px; padding:4px 14px;")
        self.b_no.setDefault(True)
        self._reader = _Reader()
        self._reader.done.connect(self._got)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        if read is not None:
            self.timer.start(interval_ms)
        self.setMinimumWidth((1180 if big else 900) if which is not None else (900 if big else 680))
        lay.addStretch(0)
        self._show()

    def _fit_height(self):
        """折り返す字の高さが、窓の高さに入りきらず切れるのを防ぐ（字12・はじめてモードで、見出しと説明の下が切れていた。2026-12-24）。"""
        try:
            h = self.layout().minimumHeightForWidth(self.width())
            if h > 0 and self.height() < h:
                self.resize(self.width(), h)
        except Exception:
            pass

    def showEvent(self, e):
        super().showEvent(e)
        self._fit_height()
        QtCore.QTimer.singleShot(0, self._fit_height)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_height()

    def _tick(self):
        if self.read is None or self._busy:
            return
        self._busy = True

        def work():
            try:
                g = self.read()
            except Exception:
                g = {"state": UNKNOWN, "left": [], "enabled": []}
            self._reader.done.emit(g)
        threading.Thread(target=work, daemon=True).start()

    @QtCore.Slot(object)
    def _got(self, g):
        self._busy = False
        if g.get("state") != self.g.get("state") or g.get("left") != self.g.get("left"):
            self.chk.setChecked(False)               # 様子が変わったら、チェックはやり直し
        self.g = g
        self._show()

    def _show(self):
        g = self.g
        ok = g["state"] == OK
        self.head.setText(headline(g))
        self.head.setStyleSheet(("color:#166534;" if ok else "color:#b91c1c;") + f" font-size:{self._px['head']}px; font-weight:bold;")
        self.body.setText(detail(g))
        self.chk.setText(check_label(g, self.verb))
        self.chk.setVisible(not ok)
        self._sync()
        self._fit_height()

    def _sync(self):
        self.b_go.setEnabled(self.g["state"] == OK or self.chk.isChecked())

    def _go(self):
        self.override = self.g["state"] != OK
        self.timer.stop()
        self.accept()

    def done(self, r):
        self.timer.stop()
        super().done(r)
