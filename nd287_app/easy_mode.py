# -*- coding: utf-8 -*-
"""はじめてモード（本当の初心者用の画面。今の画面は「通常」として残す）。

2026-11-24 利用者: 無駄なボタンを押させない・一方通行（もどる／次へ）・制御装置の操作は絵で案内・測定と保存まで。
文字ばかりにせず、イラスト多め。今の画面のデザインにとらわれない。

中身は新しく作らない。今ある機能を呼ぶだけ:
  機械に入れる … かんたん作成（ParamWizardDialog）を、この画面の中に入れる（host.easy_make_wizard）
  取込開始・保存 … 測定の画面と同じ関数（host.start / host.save）
  機械の様子   … easy_machine.MachinePoller（読むだけ。非常停止・操作モード・運転中・アラーム）
手順の決め方は easy_flow（Qt なし）。絵は easy_art（SVG。Qt なし）。
"""
import copy
import re
import threading
from pathlib import Path

from PySide6 import QtCore, QtGui, QtSvg, QtWidgets

from . import sent_cleanup_ui, sent_programs
from . import easy_look, easy_fit, easy_art, easy_flow, easy_live, easy_photo, easy_step_numbers, easy_steps_store, easy_sound, easy_words, flow_guide, op_log, recent_work
from . import kind_runtime as KR
from . import renzoku as RZ
from .easy_renzoku import RenzokuMixin, RZ_CTX_RESET
from .easy_flow import STEPS, INDEX, CHAPTERS

# 機械の「状態の数値」→ 絵のつまみの位置（easy_art.MODES の番号）
from . import easy_art as _ART
AUT_TO_DIAL = {0: _ART.MODE_INDEX["MDI"], 1: _ART.MODE_INDEX["メモリ運転"], 3: _ART.MODE_INDEX["記憶編集"],
               4: _ART.MODE_INDEX["ハンドル"], 5: _ART.MODE_INDEX["手動送り"], 9: _ART.MODE_INDEX["原点復帰"]}
WATCH_COLORS = {"wait": ("#E9EEF5", "#5A6876"), "ok": ("#E3F4EA", "#16864C"), "done": ("#E3F4EA", "#16864C"),
                "stop": ("#FBE9E7", "#C8362B")}
MANUAL_TEXT = "機械から読めません。\n終わったら、ここを押してください"
OFFLINE_TEXT = "機械とつながっていません（電源と LAN ケーブル）。\nつながらないまま進む"
FALLBACK_SEC = 25        # 機械から「できた」を読めないまま、これだけたったら、人が押す小さなボタンを出す
FALLBACK_MISMATCH_SEC = 6   # つまみの位置を読めているのに「合っていない」と出つづけるとき、早めに「やりました」を出す（読みが違う機械でも進める）

QSS = """
QDialog#easy { background:#2A4FA3; }
QLabel#title { font-size:26px; font-weight:900; color:#17212B; }
QLabel#line { font-size:17px; color:#17212B; }
QLabel#why { font-size:13px; color:#3D4A57; background:#F1F5FA; border-left:4px solid #1560D4; border-radius:6px; padding:7px 10px; }
QFrame#status { background:#E9F0FF; border:0; border-bottom:1px solid #C3CFE6; }
QLabel#chiphead { font-size:13px; font-weight:700; color:#475569; }
QLabel#chip { font-size:14px; font-weight:800; border-radius:6px; padding:2px 8px; border:1px solid #C3CFE6; }
QPushButton#chip { font-size:14px; font-weight:800; border-radius:6px; padding:2px 8px; border:1px solid #C3CFE6; text-align:center; }
QLabel#who { font-size:13px; font-weight:bold; border-radius:11px; padding:3px 14px; }
QLabel#watch { font-size:16px; font-weight:bold; border-radius:10px; padding:10px 14px; }
QWidget#artwrap, QWidget#rightw, QWidget#embedw, QWidget#widew, QWidget#mipanel, QWidget#afteritems, QWidget#homew { background:transparent; }
QFrame#art { background:#FFFFFF; border:1px solid #173A8A; border-radius:10px; }
QFrame#rightcard { background:#FFFFFF; border:1px solid #173A8A; border-radius:10px; }
QFrame#card { background:#FFFFFF; border:1px solid #D5DBE1; border-radius:12px; }
QPushButton#next { background:#1560D4; color:#FFFFFF; font-size:19px; font-weight:bold; border-radius:10px; padding:8px 22px; border:0; min-height:30px; }
QPushButton#next:disabled { background:#A9BFE6; }
QPushButton#next[go="true"] { background:#16864C; }
QPushButton#back { background:#FFFFFF; color:#17212B; font-size:14px; font-weight:700; border:1px solid #173A8A; border-radius:8px; padding:6px 14px; }
QPushButton#back:disabled { color:#B5BEC8; }
QPushButton#act { background:#F0A400; color:#2A1E00; font-size:19px; font-weight:bold; border-radius:12px; padding:14px 22px; border:0; }
QPushButton#act:disabled { background:#EBD9A8; }
QPushButton#sub { background:transparent; color:#5A6876; font-size:13px; text-decoration:underline; border:0; padding:4px; text-align:left; }
QPushButton#fallback { background:#FFFFFF; color:#17212B; font-size:15px; font-weight:700; border:2px solid #9AA6B2; border-radius:10px; padding:10px 16px; text-align:left; }
QPushButton#fallback:hover { border-color:#1560D4; background:#F3F7FD; }
QLineEdit#fld { font-size:21px; font-weight:bold; padding:7px 12px; border:2px solid #D5DBE1; border-radius:10px; background:#FFFFFF; color:#17212B; }
QLineEdit#fld:focus { border-color:#1560D4; }
QProgressBar#pbar { border:0; border-radius:7px; background:#DCE2E8; height:14px; text-align:center; }
QProgressBar#pbar::chunk { background:#1560D4; border-radius:7px; }
"""


class SvgView(QtWidgets.QWidget):
    """SVG を縦横の比を保って、いっぱいに描く。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._r = QtSvg.QSvgRenderer(self)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setMinimumSize(150, 120)
        self._svg = ""

    def set_svg(self, svg):
        self._pix = None
        if svg != self._svg:
            self._svg = svg
            self._r.load(QtCore.QByteArray(svg.encode("utf-8")))
        self.update()

    def set_photo(self, path):
        """写真を出す（向きは写真に入っている情報どおり）。読めなければ False（絵のまま）。"""
        cache = self.__dict__.setdefault("_pix_cache", {})
        key = str(path)
        if key not in cache:                          # 0.5秒ごとの描き直しで、毎回読み直さない
            rd = QtGui.QImageReader(key)
            rd.setAutoTransform(True)
            img = rd.read()
            if img.isNull():
                return False
            cache[key] = QtGui.QPixmap.fromImage(img.scaled(1400, 1400, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
        self._pix = cache[key]
        self._svg = ""
        self._below = None
        self.update()
        return True

    def set_below(self, svg):
        """写真の下に、絵も出す（写真＝実物の場所、絵＝どれをどちらへ）。写真を出したあとに呼ぶ。"""
        if getattr(self, "_below_svg", None) != svg or getattr(self, "_below", None) is None:
            self._below_svg = svg
            self._below = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")), self)
        self.update()

    def paintEvent(self, _e):
        pix = getattr(self, "_pix", None)
        if pix is not None:
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            below = getattr(self, "_below", None)
            if below is not None and below.isValid() and not below.defaultSize().isEmpty():
                sc = pix.scaled(self.width(), int(self.height() * 0.5), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
                p.drawPixmap((self.width() - sc.width()) // 2, 0, sc)
                p.setRenderHint(QtGui.QPainter.Antialiasing)
                top = sc.height() + 6
                size = below.defaultSize()
                k = min(self.width() / size.width(), (self.height() - top) / size.height())
                w, h = size.width() * k, size.height() * k
                below.render(p, QtCore.QRectF((self.width() - w) / 2, top, w, h))
                return
            sc = pix.scaled(self.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
            p.drawPixmap((self.width() - sc.width()) // 2, (self.height() - sc.height()) // 2, sc)
            return
        if not self._r.isValid():
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        size = self._r.defaultSize()
        if size.isEmpty():
            return
        k = min(self.width() / size.width(), self.height() / size.height())
        w, h = size.width() * k, size.height() * k
        self._r.render(p, QtCore.QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h))


class ClickLabel(QtWidgets.QLabel):
    """押せる小さな字（ボタンの数に数えない）。"""
    clicked = QtCore.Signal()

    def mousePressEvent(self, e):
        self.clicked.emit()

    def enterEvent(self, e):
        self.setCursor(QtCore.Qt.PointingHandCursor)
        super().enterEvent(e)


class ElideLabel(QtWidgets.QLabel):
    """1行に収まらない文は、まん中を … にして縮める（全文は、ふきだし）。"""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.setFull(text)

    def setFull(self, text):
        self._full = text or ""
        self.setToolTip(self._full)
        self._fit()

    def full(self):
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QtCore.QEvent.Type.FontChange, QtCore.QEvent.Type.StyleChange) and not getattr(self, "_fitting", False):
            self._fit()                       # 字・スタイルが後から変わっても、高さと縮め方を合わせ直す（会社PC 字12: 高さ22なのに27要った）

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _fit(self):
        self._fitting = True
        try:
            fm = QtGui.QFontMetrics(self.font())
            h = max(fm.height(), self.fontMetrics().height())      # 実際に使う字（スタイルシート込み）の高さも見る
            w = max(40, self.width() - 4)
            self.setText(fm.elidedText(self._full, QtCore.Qt.ElideMiddle, w))
            self.setFixedHeight(h + 8)
        finally:
            self._fitting = False


class TileButton(QtWidgets.QAbstractButton):
    """入り口の大きなタイル（絵と短い言葉。押すと、その流れが始まる）。"""

    def __init__(self, title, sub, svg, parent=None, badge=""):
        super().__init__(parent)
        self._title, self._sub, self._badge = title, sub, badge
        self._r = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")), self)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setMinimumSize(220, 150)
        self.setFocusPolicy(QtCore.Qt.NoFocus)           # 青い枠は「マウスが乗っている」だけ（選んだ印と見まちがえない）
        self.setAccessibleName(title)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(2, 2, -2, -2)
        hot = self.underMouse()
        frame = QtGui.QPainterPath()
        frame.addRoundedRect(r, 12, 12)
        p.fillPath(frame, QtGui.QColor("#FFFFFF"))
        f = p.font()
        f.setPixelSize(13)
        sub_w = max(10, int(r.width()) - 16)
        sub_h = QtGui.QFontMetrics(f).boundingRect(QtCore.QRect(0, 0, sub_w, 400), QtCore.Qt.TextWordWrap | QtCore.Qt.AlignHCenter,
                                                   self._sub).height()
        band_h = max(70, 34 + sub_h + 8)                    # 名前＋一言（2行まで折り返す。切らない）
        band = QtCore.QRectF(r.left(), r.bottom() - band_h, r.width(), band_h)
        p.save()
        p.setClipPath(frame)
        p.fillRect(band, QtGui.QColor("#EAF2FF" if hot else "#F4F7FD"))
        p.setPen(QtGui.QColor("#E2E8F3"))
        p.drawLine(band.topLeft(), band.topRight())
        p.restore()
        pic_h = r.height() - band_h - 8
        size = self._r.defaultSize()
        if pic_h > 20 and not size.isEmpty():
            k = min((r.width() - 20) / size.width(), pic_h / size.height())
            w, h = size.width() * k, size.height() * k
            self._r.render(p, QtCore.QRectF(r.center().x() - w / 2, r.top() + 4 + (pic_h - h) / 2, w, h))
        f.setPixelSize(19)
        f.setBold(True)
        while f.pixelSize() > 14 and QtGui.QFontMetrics(f).horizontalAdvance(self._title) > sub_w:
            f.setPixelSize(f.pixelSize() - 1)
        p.setFont(f)
        p.setPen(QtGui.QColor("#0F172A"))
        p.drawText(QtCore.QRectF(band.left(), band.top() + 6, band.width(), 26), QtCore.Qt.AlignCenter, self._title)
        f.setPixelSize(13)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QtGui.QColor("#475569"))
        p.drawText(QtCore.QRectF(band.left() + 8, band.top() + 33, sub_w, band_h - 36),
                   QtCore.Qt.TextWordWrap | QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop, self._sub)
        p.setBrush(QtCore.Qt.NoBrush)                        # 枠: 「はじめてはこれ」の札だけ黄色（今押す所は1つ）
        edge = "#FBBF24" if self._badge else ("#1560D4" if hot else "#173A8A")
        p.setPen(QtGui.QPen(QtGui.QColor(edge), 3 if (self._badge or hot) else 1))
        p.drawRoundedRect(r, 12, 12)
        if self._badge:                                   # 「はじめてはこれ」の札
            f.setPixelSize(14)
            f.setBold(True)
            p.setFont(f)
            bw = p.fontMetrics().horizontalAdvance(self._badge) + 24
            br = QtCore.QRectF(r.left() + 12, r.top() + 12, bw, 28)
            p.setPen(QtGui.QPen(QtGui.QColor("#B7791F"), 1))
            p.setBrush(QtGui.QColor("#FBBF24"))
            p.drawRoundedRect(br, 14, 14)
            p.setPen(QtGui.QColor("#1F2937"))
            p.drawText(br, QtCore.Qt.AlignCenter, self._badge)


class _NoWheelUnlessFocused(QtCore.QObject):
    """数の欄の上でホイールを回しても、値を変えない（頁を送るつもりで値が変わるのを防ぐ）。押して選んだ欄だけ変わる。"""

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Wheel and isinstance(obj, QtWidgets.QAbstractSpinBox) and not obj.hasFocus():
            w = obj.parentWidget()
            while w is not None and not isinstance(w, QtWidgets.QAbstractScrollArea):
                w = w.parentWidget()
            if w is not None:                          # 頁の方を送る
                QtWidgets.QApplication.sendEvent(w.verticalScrollBar(), ev)
            return True
        return False


_NO_WHEEL = None


def no_wheel(sp):
    global _NO_WHEEL
    if _NO_WHEEL is None:
        _NO_WHEEL = _NoWheelUnlessFocused()
    sp.setFocusPolicy(QtCore.Qt.StrongFocus)
    sp.installEventFilter(_NO_WHEEL)
    return sp


class _LanSignal(QtCore.QObject):
    done = QtCore.Signal(object)


class ChoiceButton(QtWidgets.QAbstractButton):
    """分かれ道の小さなボタン（絵と短い言葉。選ぶと緑の枠とチェックが付く）。"""

    def __init__(self, title, svg, parent=None, compact=False, row=False):
        super().__init__(parent)
        self._title = title
        self._row = row                              # 絵を字の左に置いた横長（高さ46。2026-12-24 Fable）
        self._compact = compact                      # 2軸の製品など、選びが縦に並ぶとき: 低くする
        self._r = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")), self)
        self.setCheckable(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setMinimumSize(110 if compact else 120, 66 if compact else 96)       # 3つ並べても狭い窓の右に切れない
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        if row:
            self.setMinimumSize(110, 46)
            self.setFixedHeight(46)
        self.setAccessibleName(title)

    def sizeHint(self):
        return QtCore.QSize(190, 46 if self._row else (68 if self._compact else 100))

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(2, 2, -2, -2)
        on, hot = self.isChecked(), self.underMouse()
        p.setPen(QtGui.QPen(QtGui.QColor("#16864C" if on else "#1560D4" if hot else "#D5DBE1"), 4 if on else 2))
        p.setBrush(QtGui.QColor("#E3F5EA" if on else "#EAF2FF" if hot else "#FFFFFF"))
        p.drawRoundedRect(r, 12, 12)
        size = self._r.defaultSize()
        if self._row:
            ph = r.height() - 8
            k = min(ph / max(1, size.height()), 90.0 / max(1, size.width())) if not size.isEmpty() else 0
            pw_ = size.width() * k
            f = p.font()
            f.setPixelSize(16)
            f.setBold(True)
            p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(self._title)
            x0 = r.center().x() - (pw_ + 10 + tw) / 2
            if k:
                self._r.render(p, QtCore.QRectF(x0, r.center().y() - size.height() * k / 2, pw_, size.height() * k))
            p.setPen(QtGui.QColor("#17212B"))
            p.drawText(QtCore.QRectF(x0 + pw_ + 10, r.top(), tw + 6, r.height()), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, self._title)
            if on:
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor("#16864C"))
                c = QtCore.QRectF(r.right() - 26, r.center().y() - 11, 22, 22)
                p.drawEllipse(c)
                p.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                p.drawPolyline([QtCore.QPointF(c.left() + 5, c.center().y()), QtCore.QPointF(c.center().x() - 1, c.bottom() - 6),
                                QtCore.QPointF(c.right() - 5, c.top() + 6)])
            return
        pic_h = r.height() - 30
        if pic_h > 10 and not size.isEmpty():
            k = min((r.width() - 12) / size.width(), pic_h / size.height())
            w, h = size.width() * k, size.height() * k
            self._r.render(p, QtCore.QRectF(r.center().x() - w / 2, r.top() + 4, w, h))
        f = p.font()
        f.setPixelSize(16)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QtGui.QColor("#17212B"))
        p.drawText(QtCore.QRectF(r.left(), r.bottom() - 26, r.width(), 24), QtCore.Qt.AlignCenter, self._title)
        if on:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor("#16864C"))
            c = QtCore.QRectF(r.right() - 26, r.top() + 4, 22, 22)
            p.drawEllipse(c)
            p.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            p.drawPolyline([QtCore.QPointF(c.left() + 5, c.center().y()), QtCore.QPointF(c.center().x() - 1, c.bottom() - 6),
                            QtCore.QPointF(c.right() - 5, c.top() + 6)])


class PauseDialog(QtWidgets.QDialog):
    """「一旦やめる」の画面。押しただけでは何も捨てず、機械にも何もしない。選んだものを self.chosen に入れる。"""

    def __init__(self, parent, capturing, options):
        super().__init__(parent)
        self.setWindowTitle("一旦やめる")
        self.chosen = "continue"
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(10)
        pic = SvgView()
        pic.setFixedHeight(150)
        if capturing:
            pic.set_svg(easy_art.pause_stop())
            v.addWidget(pic)
            t = QtWidgets.QLabel("① まず、機械を止めます\n操作盤の「送り停止」のボタンを押します。（PC からは止められません）")
            t.setWordWrap(True)
            t.setStyleSheet("background:#FFF3CF; color:#7A5200; padding:10px; font-size:15px; font-weight:700;")
            v.addWidget(t)
            n = QtWidgets.QLabel("② 下から選びます。アプリを閉じると、途中の値は消えます。")
            n.setWordWrap(True)
            v.addWidget(n)
        elif any(k == "save" for k, _t in options):
            pic.set_svg(easy_art.unsaved())
            v.addWidget(pic)
            t = QtWidgets.QLabel("まだ保存していません")
            t.setStyleSheet("font-size:16px; font-weight:900; color:#7A5200;")
            v.addWidget(t)
        for key, text in options:
            b = QtWidgets.QPushButton(text)
            b.setMinimumHeight(40)
            b.setStyleSheet("QPushButton{background:#F0A400;color:#2A1E00;font-size:17px;font-weight:900;border-radius:10px;}"
                            if key == "continue" else
                            "QPushButton{background:#FFFFFF;color:#17212B;font-size:15px;border:2px solid #C5CCD3;border-radius:10px;}"
                            "QPushButton:hover{border-color:#1560D4;}")
            b.clicked.connect(lambda _c=False, k=key: self._pick(k))
            v.addWidget(b)
        self.setMinimumWidth(420)

    def _pick(self, key):
        self.chosen = key
        self.accept()


class WordsDialog(QtWidgets.QDialog):
    """ことばの説明カード（絵1つ＋3行まで）。上の小さなボタンで、ほかのカードに切り替える。"""

    def __init__(self, parent, ids):
        super().__init__(parent)
        self.setWindowTitle("ことばの説明")
        self.ids = tuple(ids)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(10)
        # カードの切り替えボタンは3列に並べる（横1列だと 150% の画面で右が切れ、横の動かし棒が出た。11/26 会社PC）
        self.row = QtWidgets.QGridLayout()
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        self._btns = {}
        if len(self.ids) > 1:
            cols = 3
            wrap = QtWidgets.QScrollArea()
            wrap.setWidgetResizable(True)
            wrap.setFrameShape(QtWidgets.QFrame.NoFrame)
            wrap.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            inner = QtWidgets.QWidget()
            inner.setLayout(self.row)
            wrap.setWidget(inner)
            v.addWidget(wrap)
            for i, cid in enumerate(self.ids):
                b = QtWidgets.QPushButton(easy_words.card(cid)["title"])
                b.setCheckable(True)
                b.clicked.connect(lambda _c=False, c=cid: self.show_card(c))
                self.row.addWidget(b, i // cols, i % cols)
                self._btns[cid] = b
            bh = max(b.sizeHint().height() for b in self._btns.values())
            rows = (len(self.ids) + cols - 1) // cols
            shown = min(rows, 3)                                       # 3段まで見せる（それより多いときだけ縦に動かす）
            wrap.setFixedHeight(shown * bh + (shown - 1) * 6 + 2)      # 4段目が少しだけ覗いて切れて見えないよう、段の高さちょうど
            bw = max(b.sizeHint().width() for b in self._btns.values())
            self._row_w = cols * bw + (cols - 1) * 6 + 20
        self.pic = SvgView()
        self.pic.setMinimumHeight(220)
        v.addWidget(self.pic, 1)
        self.lbl_t = QtWidgets.QLabel("")
        self.lbl_t.setStyleSheet("font-size:20px; font-weight:900; color:#17212B;")
        v.addWidget(self.lbl_t)
        self.lbl_l = QtWidgets.QLabel("")
        self.lbl_l.setWordWrap(True)
        self.lbl_l.setStyleSheet("font-size:16px; color:#17212B;")
        v.addWidget(self.lbl_l)
        b = QtWidgets.QPushButton("とじる")
        b.clicked.connect(self.accept)
        v.addWidget(b)
        self.setMinimumWidth(max(520, getattr(self, "_row_w", 0) + 40))
        self.show_card(self.ids[0])

    def show_card(self, cid):
        c = easy_words.card(cid)
        self.current = cid
        for k, b in self._btns.items():
            b.setChecked(k == cid)
        self.lbl_t.setText(c["title"])
        self.lbl_l.setText("\n".join(c["lines"]))
        art = getattr(easy_art, c["art"], easy_art.blank)
        self.pic.set_svg(art() if c["art"] not in ("verdict",) else easy_art.verdict(False))


class ChapterBar(QtWidgets.QWidget):
    """上の6つの段。高さ40の1行（設計 2026-12-24）。済んだ段=緑の丸に✓、今の段=白い丸い札、まだ=線の丸。
    今の段の中の進み具合は、札の下の高さ3の線。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self._names = list(CHAPTERS)
        self._p = [0.0] * len(CHAPTERS)
        self._cur = 0

    def set_progress(self, progress, cur, names=None, skipped=()):
        """skipped＝今より前の章のうち、まだ通っていない章（緑にしない。2026-12-13 流れの写真:
        製品の頁にいるとき、まだ決めていない「測り方」が緑だった）。"""
        names = list(names or self._names)
        skipped = set(skipped or ())
        if progress != self._p or cur != self._cur or names != self._names or skipped != getattr(self, "_skipped", set()):
            self._p, self._cur, self._names, self._skipped = list(progress), cur, names, skipped
            self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#0F2466"))
        n = max(1, len(self._names))
        f = p.font()
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        circ, gap, line = 22, 6, 22
        pad_cur = 8                                              # 今の段の札の左右の余白
        fixed = 12 * 2 + (n - 1) * (line + 2 * 8) + n * (circ + gap) + 2 * pad_cur
        room = max(60, self.width() - fixed)
        full = [fm.horizontalAdvance(nm) for nm in self._names]
        if sum(full) > room:                                     # 入らない時は、今の段以外の名前を縮める（今の段の名前は残す）
            cur_w = full[self._cur] if self._cur < n else 0
            share = max(30, (room - cur_w) // max(1, n - 1))
            full = [w if k == self._cur else min(w, share) for k, w in enumerate(full)]
        x = 12
        skipped = getattr(self, "_skipped", ())
        for k, name in enumerate(self._names):
            done = k < self._cur and k not in skipped
            cur = k == self._cur
            tw = full[k]
            w_item = circ + gap + tw
            if cur:
                pill = QtCore.QRectF(x - pad_cur, 6, w_item + 2 * pad_cur, 28)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor("#FFFFFF"))
                p.drawRoundedRect(pill, 14, 14)
                prog = 0.0 if k >= len(self._p) else self._p[k]
                if prog > 0:
                    p.setBrush(QtGui.QColor("#2A6BE0"))
                    p.drawRoundedRect(QtCore.QRectF(pill.left() + 8, pill.bottom() - 3, (pill.width() - 16) * min(1.0, prog), 3), 1.5, 1.5)
                x_c = x
            else:
                x_c = x
            cy = 20
            if done:
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor("#22C55E"))
                p.drawEllipse(QtCore.QPointF(x_c + circ / 2, cy), circ / 2, circ / 2)
                p.setPen(QtGui.QPen(QtGui.QColor("#FFFFFF"), 2.4, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                p.drawPolyline([QtCore.QPointF(x_c + 6, cy + 1), QtCore.QPointF(x_c + 10, cy + 5), QtCore.QPointF(x_c + 17, cy - 4)])
                tcol = "#D6E4FF"
            elif cur:
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor("#0F2466"))
                p.drawEllipse(QtCore.QPointF(x_c + circ / 2, cy), circ / 2, circ / 2)
                p.setPen(QtGui.QColor("#FFFFFF"))
                p.drawText(QtCore.QRectF(x_c, cy - circ / 2, circ, circ), QtCore.Qt.AlignCenter, str(k + 1))
                tcol = "#0F2466"
            else:
                p.setPen(QtGui.QPen(QtGui.QColor("#A9BCEC"), 1.5))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawEllipse(QtCore.QPointF(x_c + circ / 2, cy), circ / 2 - 1, circ / 2 - 1)
                p.drawText(QtCore.QRectF(x_c, cy - circ / 2, circ, circ), QtCore.Qt.AlignCenter, str(k + 1))
                tcol = "#A9BCEC"
            p.setPen(QtGui.QColor(tcol))
            label = fm.elidedText(name, QtCore.Qt.ElideRight, int(tw) + 1)
            p.drawText(QtCore.QRectF(x + circ + gap, 0, tw + 2, 40 - (3 if cur else 0)), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, label)
            x += w_item
            if cur:
                x += pad_cur
            if k < n - 1:
                x += 8
                p.setPen(QtGui.QPen(QtGui.QColor("#22C55E" if done else "#3D5CA8"), 2))
                p.drawLine(QtCore.QPointF(x, cy), QtCore.QPointF(x + line, cy))
                x += line + 8


class _CountLabel(QtWidgets.QLabel):
    """下の行の「測る準備　2 ／ 4」。窓が狭いときは章の名前をやめて「2 ／ 4」だけにする（切れて「2 ／ 」になるのを防ぐ）。"""

    def __init__(self, *a):
        super().__init__(*a)
        self._full = ""
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)

    def set_full(self, text):
        self._full = text
        # 数だけ（「2 ／ 4」）は必ず入る幅を、いまの字の大きさで決める（固定の40pxだと、字体によって切れた。画面を出さない設定で試験が揺れた）
        short = text.rsplit("\u3000", 1)[-1] if "\u3000" in text else text
        self.setMinimumWidth(max(40, self.fontMetrics().horizontalAdvance(short) + 2))
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        t = self._full
        if "\u3000" in t and self.fontMetrics().horizontalAdvance(t) + 4 > self.width():
            t = t.rsplit("\u3000", 1)[-1]
        if t != self.text():
            self.setText(t)


class EasyModeDialog(RenzokuMixin, QtWidgets.QDialog):
    """はじめてモード。host（測定の画面）の easy_* を呼ぶだけ。poller は機械の様子を読む（読むだけ）。"""

    def __init__(self, host, poller, parent=None):
        super().__init__(parent if parent is not None else (host if isinstance(host, QtWidgets.QWidget) else None))
        self.setObjectName("easy")
        self.setWindowTitle("はじめてモード")
        self.setStyleSheet(QSS + easy_look.QSS + easy_fit.FIT_QSS)
        self.host = host
        self.poller = poller
        self.i = 0
        self.flow = "home"               # home / measure / program / results / alarm
        self.step_rows = self._load_step_rows()          # 現場で直した文・写真（流れに入るたびに読む。測っている途中は変えない）
        self.history = []
        self.ctx = {"powered_on": False, "cycled": False, "cycled_in_wizard": False, "handoff": False,
                    "skip_machine": False, "counter_reset": True, "offline_go": False}
        self._rz_init()
        self.track = {"offline": False}
        self.manual = False              # 人が「やりました」を押した（機械から読めない手順）
        self._entered_at = 0.0
        self._phase = 0
        self._shown_key = None
        self._notice = ""
        self._pending_next = False
        self._wiz = None                 # 中に入れたかんたん作成
        self._pitch_panel = None         # 結果の頁の中に入れた補正の窓
        self._last_products = []         # 閉じた後も、起動前の注意に使う製品
        self._wiz_closing = False
        self.st = easy_flow.OFFLINE
        self._build()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        QtCore.QTimer.singleShot(0, self._first)

    # ------------------------------------------------------------ 組み立て
    def _build(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.bar = ChapterBar()
        root.addWidget(self.bar)
        self.status = QtWidgets.QFrame()             # いまの様子（製品・測り方・機械・軸・表示器）。どの手順でも上に出す（読むだけ）
        self.status.setObjectName("status")
        sv = QtWidgets.QVBoxLayout(self.status)
        sv.setContentsMargins(12, 4, 12, 4)
        sv.setSpacing(2)
        self.status_lay = QtWidgets.QHBoxLayout()
        self.status_lay.setContentsMargins(0, 0, 0, 0)
        self.status_lay.setSpacing(6)
        sv.addLayout(self.status_lay)
        self.status_row2 = QtWidgets.QWidget()           # 2段目（1段に入りきらない札だけ）
        self.status_lay2 = QtWidgets.QHBoxLayout(self.status_row2)
        self.status_lay2.setContentsMargins(0, 0, 0, 0)
        self.status_lay2.setSpacing(6)
        sv.addWidget(self.status_row2)
        self.status_row2.setVisible(False)
        self._status_key = None
        self.status.setVisible(False)
        root.addWidget(self.status)
        self.lbl_link = QtWidgets.QLabel("")              # 検査アプリ（親）から指示が来ているときだけ出す帯（2026-12-20）。右の列に置くと入り口・つなぐ頁で隠れるので、どの頁でも見える上に置く
        self.lbl_link.setObjectName("link_band")
        self.lbl_link.setWordWrap(True)
        self.lbl_link.setStyleSheet("background:#E6F4FF; color:#0B3D66; border:2px solid #1560D4; border-radius:10px;"
                                    " padding:6px 12px; font-size:14px; font-weight:700;")
        self.lbl_link.setVisible(False)
        # 製品検査で別の段の工程が始まった時だけ出す「その頁へ」（押すかどうかは人が決める。勝手に頁を飛ばさない）
        self.b_link_go = QtWidgets.QPushButton("")
        self.b_link_go.setObjectName("link_go")
        self.b_link_go.setStyleSheet("QPushButton{background:#1560D4;color:#FFFFFF;font-size:14px;font-weight:700;border:none;"
                                     "border-radius:10px;padding:8px 14px;}QPushButton:hover{background:#0F4DB0;}")
        self.b_link_go.setVisible(False)
        self.b_link_go.clicked.connect(self._link_go)
        self._link_go_to = None
        link_row = QtWidgets.QHBoxLayout()
        link_row.setSpacing(8)
        link_row.addWidget(self.lbl_link, 1)
        link_row.addWidget(self.b_link_go, 0)
        inner_root = QtWidgets.QVBoxLayout()                  # 帯の下: 左右12・上8・下0（2026-12-24 設計。縦を詰める）
        inner_root.setContentsMargins(12, 8, 12, 8)
        inner_root.setSpacing(8)
        root.addLayout(inner_root, 1)
        inner_root.addLayout(link_row)
        mid = QtWidgets.QHBoxLayout()
        mid.setSpacing(12)
        self.art = QtWidgets.QFrame()
        self.art.setObjectName("art")
        art_v = QtWidgets.QVBoxLayout(self.art)
        art_v.setContentsMargins(12, 12, 12, 12)
        art_v.setSpacing(8)
        self.lbl_tag = easy_look.art_tag(False)          # 「機械で」「PC で」
        self.lbl_tag.setVisible(False)
        art_v.addWidget(self.lbl_tag, 0, QtCore.Qt.AlignLeft)
        al = QtWidgets.QHBoxLayout()
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(10)
        art_v.addLayout(al, 1)
        self.result_card = easy_look.ResultCard()        # 保存の頁: これから保存する結果
        self.result_card.setVisible(False)
        self.v_map = SvgView()
        self.v_main = SvgView()
        al.addWidget(self.v_main, 1)
        self.lbl_plan = QtWidgets.QLabel("")           # 「これから測る中身」（登録から読み込んだ測り方・点数・規格・見込みの時間）。絵の代わりに出す
        self.lbl_plan.setObjectName("plan")
        self.lbl_plan.setTextFormat(QtCore.Qt.RichText)
        self.lbl_plan.setWordWrap(True)
        self.lbl_plan.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.lbl_plan.setStyleSheet("background:#FFFFFF; border:1px solid #D5DBE1; border-radius:12px; padding:14px 18px; color:#17212B;")
        self.lbl_plan.setVisible(False)
        al.addWidget(self.lbl_plan, 1)
        al.addWidget(self.result_card, 1)
        self.lbl_cap = QtWidgets.QLabel("")              # 機械でやる手順: 絵の下の紺の一行
        self.lbl_cap.setWordWrap(True)
        self.lbl_cap.setAlignment(QtCore.Qt.AlignCenter)
        self.lbl_cap.setStyleSheet("background:#1F3F96; color:#FFFFFF; font-size:16px; font-weight:800; border-radius:7px; padding:7px 10px;")
        self.lbl_cap.setVisible(False)
        art_v.addWidget(self.lbl_cap)
        self.b_photo = QtWidgets.QPushButton("絵 ／ 写真")
        self.b_photo.setCheckable(True)
        self.b_photo.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_photo.setStyleSheet("QPushButton{background:#FFFFFF;border:2px solid #C5CCD3;border-radius:10px;padding:6px 12px;font-weight:700;font-size:13px;}"
                                   "QPushButton:checked{background:#E3EEFF;border-color:#1560D4;}")
        self.b_photo.clicked.connect(self._toggle_photo)
        self.b_photo.setVisible(False)
        self.show_photo = True                      # 写真があれば、初めは写真を出す（絵とは「絵 ／ 写真」で切り替え）
        self.art_wrap = QtWidgets.QWidget()          # 絵と写真の切り替えを1つにまとめる（隠すときは、まとめて隠す＝左を空けない）
        self.art_wrap.setObjectName("artwrap")
        art_col = QtWidgets.QVBoxLayout(self.art_wrap)
        art_col.setContentsMargins(0, 0, 0, 0)
        art_col.setSpacing(6)
        art_col.addWidget(self.art, 1)
        art_col.addWidget(self.b_photo, 0, QtCore.Qt.AlignRight)
        mid.addWidget(self.art_wrap, 6)
        self.right_w = QtWidgets.QWidget()
        self.right_w.setObjectName("rightw")
        outer = QtWidgets.QVBoxLayout(self.right_w)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QtWidgets.QFrame()               # 右の文は、白い札にまとめて、上下まん中に置く（片側に寄せない・空白だらけにしない）
        self.card.setObjectName("rightcard")
        outer.addWidget(self.card, 1)                        # 枠は上から置き、下は左の絵の枠と同じ高さまで伸ばす（2026-12-24 Fable）
        card_v = QtWidgets.QVBoxLayout(self.card)
        card_v.setContentsMargins(0, 0, 0, 0)
        card_v.setSpacing(0)
        self.card_head = QtWidgets.QFrame()                  # 題の帯（高さ32・#1F3F96）: 左に「機械で／PCで」の札、右に No.
        self.card_head.setObjectName("cardhead")
        self.card_head.setFixedHeight(32)
        self.card_head.setStyleSheet("QFrame#cardhead{background:#1F3F96; border-top-left-radius:9px; border-top-right-radius:9px; border:0;}")
        self.card_head_lay = QtWidgets.QHBoxLayout(self.card_head)
        self.card_head_lay.setContentsMargins(12, 0, 12, 0)
        card_v.addWidget(self.card_head)
        card_body = QtWidgets.QWidget()
        card_body.setObjectName("cardbody")
        card_body.setStyleSheet("QWidget#cardbody{background:transparent;}")
        card_v.addWidget(card_body, 1)
        right = QtWidgets.QVBoxLayout(card_body)
        right.setContentsMargins(26, 14, 26, 22)
        right.setSpacing(6)
        self.lbl_rz = QtWidgets.QLabel("")                # 連続測定のあいだだけ出す帯（いま何番目の工程か）
        self.lbl_rz.setObjectName("rz_band")
        self.lbl_rz.setWordWrap(True)
        self.lbl_rz.setStyleSheet("background:#FFF3CF; color:#5A4300; border:2px solid #F0A400; border-radius:10px;"
                                  " padding:6px 12px; font-size:14px; font-weight:700;")
        self.lbl_rz.setVisible(False)
        self.lbl_rz.setWordWrap(False)
        self.lbl_rz.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        self.lbl_rz_head = QtWidgets.QLabel("つづけて")
        self.lbl_rz_head.setObjectName("chiphead")
        self.lbl_rz_head.setVisible(False)
        self.lbl_who = QtWidgets.QLabel("")
        self.lbl_who.setObjectName("who")
        self.lbl_who.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        self.card_head_lay.addWidget(self.lbl_who, 0, QtCore.Qt.AlignVCenter)
        self.card_head_lay.addStretch(1)
        # 手順の番号（口で伝えられる。押すと、その手順を直す画面が開く。2026-12-15）。場所を取らないよう、右の列の右上に重ねて置く
        self.lbl_no = ClickLabel("", self.card_head)
        self.lbl_no.setStyleSheet("color:#FFFFFF; background:transparent; font-size:13px; padding:1px 4px;")
        self.lbl_no.setFixedHeight(23)
        self.lbl_who.setFixedHeight(23)
        self.card_head_lay.addWidget(self.lbl_no, 0, QtCore.Qt.AlignVCenter)
        self.lbl_no.setToolTip("この手順の番号です。押すと、この手順の文を見る・直す画面が開きます")
        self.lbl_no.clicked.connect(lambda: self._open_step_editor())
        self.right_w.installEventFilter(self)
        self.lbl_title = QtWidgets.QLabel("")
        self.lbl_title.setObjectName("title")
        self.lbl_title.setWordWrap(True)
        right.addWidget(self.lbl_title)
        self.lbl_lines = QtWidgets.QLabel("")
        self.lbl_lines.setObjectName("line")
        self.lbl_lines.setWordWrap(True)
        right.addWidget(self.lbl_lines)
        self.lbl_why = QtWidgets.QLabel("")            # 何のためにやるか（各手順に一行。easy_flow.WHY）
        self.lbl_why.setObjectName("why")
        self.lbl_why.setWordWrap(True)
        right.addWidget(self.lbl_why)
        self.extra = QtWidgets.QVBoxLayout()
        self.extra.setSpacing(8)
        right.addLayout(self.extra)
        self.lbl_watch = QtWidgets.QLabel("")
        self.lbl_watch.setObjectName("watch")
        self.lbl_watch.setWordWrap(True)
        self.map_row = QtWidgets.QHBoxLayout()          # ボタンの場所（操作盤の全体）と、PC の知らせを横に並べる
        self.map_row.setSpacing(10)
        self.map_box = QtWidgets.QFrame()
        self.map_box.setObjectName("mapbox")
        self.map_box.setStyleSheet("QFrame#mapbox{background:#F4F7FD; border:1px solid #C3CFE6; border-radius:8px;}")
        self.map_box.setVisible(False)
        mv = QtWidgets.QVBoxLayout(self.map_box)
        mv.setContentsMargins(6, 6, 6, 4)
        mv.setSpacing(2)
        mv.addWidget(self.v_map)
        cap = QtWidgets.QLabel("ボタンの場所（操作盤の全体）")
        cap.setAlignment(QtCore.Qt.AlignCenter)
        cap.setStyleSheet("font-size:13px; color:#475569; background:transparent;")
        mv.addWidget(cap)
        self.map_row.addWidget(self.map_box, 0, QtCore.Qt.AlignTop)
        self.map_row.addWidget(self.lbl_watch, 1, QtCore.Qt.AlignTop)
        right.addLayout(self.map_row)
        self.b_manual = QtWidgets.QPushButton(MANUAL_TEXT)
        self.b_manual.setObjectName("fallback")      # 小さい下線の文字ではなく、はっきりしたボタン（主ボタンの「次へ」よりは控えめ）
        self.b_manual.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_manual.clicked.connect(self._manual_done)
        right.addWidget(self.b_manual)
        self.b_nd = QtWidgets.QPushButton("角度を読む表示器につなぐ")       # 表示器（ND287）がつながっていない時だけ。窓は増やさない（2026-12-25 本物）
        self.b_nd.setObjectName("fallback")
        self.b_nd.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_nd.clicked.connect(self._nd_connect)
        self.b_nd.setVisible(False)
        right.addWidget(self.b_nd)
        # 機械が見えないとき: PC の有線の口に、機械と話せる住所が無ければ入れる（2026-12-12 利用者）
        self.b_lan = QtWidgets.QPushButton("")
        self.b_lan.setObjectName("fallback")
        self.b_lan.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_lan.clicked.connect(self._lan_apply)
        self.b_lan.setVisible(False)
        right.addWidget(self.b_lan)
        self._lan = {"fix": None, "at": 0.0, "busy": False}
        self._lan_sig = _LanSignal()
        self._lan_sig.done.connect(self._lan_done)
        self.v_map.setFixedSize(230, 144)           # 操作盤の全体の絵（どこを触るか）は右に置き、左は拡大の絵を大きく
        right.addStretch(1)
        self.right_scroll = QtWidgets.QScrollArea()   # 右の札が窓より高くなっても、中を潰さない（足りない分は縦に動かす）
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.right_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)     # 狭い窓でも、右のボタンが切れて押せない所を作らない（横にも動かせる）
        self.right_scroll.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
        self.right_scroll.setWidget(self.right_w)
        mid.addWidget(self.right_scroll, 5)
        self.embed = QtWidgets.QWidget()           # 「機械に入れる」: かんたん作成を、この画面の中に入れる
        self.embed.setObjectName("embedw")
        el = QtWidgets.QVBoxLayout(self.embed)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(8)
        self.strip = QtWidgets.QFrame()              # 絵と短い言葉（かんたん作成の長い説明の代わり）
        self.strip.setObjectName("art")
        sl = QtWidgets.QHBoxLayout(self.strip)
        sl.setContentsMargins(12, 8, 12, 8)
        sl.setSpacing(16)
        self.v_strip = SvgView()
        self.v_strip.setFixedSize(200, 120)
        sl.addWidget(self.v_strip)
        sv = QtWidgets.QVBoxLayout()
        sv.setSpacing(4)
        self.lbl_s_title = QtWidgets.QLabel("")
        self.lbl_s_title.setStyleSheet("font-size:20px; font-weight:900; color:#17212B;")
        self.lbl_s_say = QtWidgets.QLabel("")
        self.lbl_s_say.setWordWrap(True)
        self.lbl_s_say.setObjectName("watch")
        self.lbl_s_detail = QtWidgets.QLabel("")
        self.lbl_s_detail.setWordWrap(True)
        self.lbl_s_detail.setStyleSheet("font-size:12px; color:#5A6876;")
        for wd in (self.lbl_s_title, self.lbl_s_say, self.lbl_s_detail):
            sv.addWidget(wd)
        sl.addLayout(sv, 1)
        el.addWidget(self.strip)
        self.lbl_rz_in = QtWidgets.QLabel("")              # 連続測定の帯（「機械に入れる」の中でも、いま何番目かが見えるように）
        self.lbl_rz_in.setObjectName("rz_band_in")
        self.lbl_rz_in.setWordWrap(True)
        self.lbl_rz_in.setStyleSheet(self.lbl_rz.styleSheet())
        self.lbl_rz_in.setVisible(False)
        el.insertWidget(0, self.lbl_rz_in)
        self.embed.setVisible(False)
        mid.addWidget(self.embed, 1)
        self.wide = QtWidgets.QWidget()            # 「測っています」「こういう結果でした」: 横いっぱいを使う（本物のグラフと、いまの状況）
        self.wide.setObjectName("widew")
        self.wide_lay = QtWidgets.QVBoxLayout(self.wide)
        self.wide_lay.setContentsMargins(0, 0, 0, 0)
        self.wide_lay.setSpacing(0)
        self.v_measure = None                        # 要るときに作る（easy_measure_ui）
        self.v_summary = None
        self.wide.setVisible(False)
        mid.addWidget(self.wide, 1)
        self.home = QtWidgets.QWidget()               # 入り口: 絵のタイルから選ぶ
        hg = QtWidgets.QGridLayout(self.home)
        self.home.setObjectName("homew")
        hg.setContentsMargins(0, 0, 0, 0)
        hg.setSpacing(12)
        band = QtWidgets.QFrame()                    # 題の帯: 何をする画面か
        band.setObjectName("homeband")
        band.setStyleSheet("QFrame#homeband{background:#0F2466; border-radius:10px;}")
        bl = QtWidgets.QHBoxLayout(band)
        bl.setContentsMargins(14, 6, 14, 6)
        bl.setSpacing(12)
        for text, css, stretch in (("はじめてモード", "font-size:19px; font-weight:800; color:#FFFFFF;", 0),
                                   ("やりたいことを、1つ選んでください。絵と文で、順に案内します。", "font-size:14px; color:#D6E4FF;", 1)):
            lb = QtWidgets.QLabel(text)
            lb.setWordWrap(bool(stretch))
            lb.setStyleSheet(css + " background:transparent;")
            bl.addWidget(lb, stretch)
        hg.addWidget(band, 0, 0, 1, 4)
        pics = {"measure": easy_art.tile_measure, "program": easy_art.tile_program,
                "results": easy_art.tile_results, "alarm": easy_art.tile_alarm, "cond": easy_art.tile_cond, "words": easy_art.tile_words,
                "renishaw": easy_art.tile_renishaw,
                "center": easy_art.tile_center}
        self.tiles = {}
        for n, (fid, fl) in enumerate(easy_flow.FLOWS.items()):
            t = TileButton(fl["title"], fl["sub"], pics[fid](), badge=fl.get("badge", ""))
            t.clicked.connect(lambda _c=False, f=fid: self._start_flow(f))
            hg.addWidget(t, n // 4 + 1, n % 4)
            hg.setRowStretch(n // 4 + 1, 1)
            self.tiles[fid] = t
        self.recent_box = QtWidgets.QVBoxLayout()     # 最近の作業（案10）: 押すと、同じ設定で次の1台を始める
        self.recent_box.setSpacing(6)
        hg.addLayout(self.recent_box, (len(easy_flow.FLOWS) + 3) // 4 + 1, 0, 1, 4)
        self._recent_key = None
        self.b_edit_steps = ClickLabel("手順の文・写真を見る・直す…")   # 直せるのは管理者だけ（見るのは誰でも）
        self.b_edit_steps.setStyleSheet("ClickLabel{color:#FFFFFF; font-size:14px; font-weight:700; border:1px solid #8EA6DE;"
                                        " border-radius:8px; padding:6px 14px; background:transparent;}")
        self.b_edit_steps.clicked.connect(lambda: self._open_step_editor(home=True))
        self.home.setVisible(False)
        mid.addWidget(self.home, 1)
        inner_root.addLayout(mid, 1)
        foot = QtWidgets.QHBoxLayout()
        foot.setSpacing(8)
        self.b_back = QtWidgets.QPushButton("◀ もどる")
        self.b_back.setObjectName("back")
        self.b_back.clicked.connect(self._back)
        foot.addWidget(self.b_back)
        foot.addWidget(self.b_edit_steps)               # 入り口の頁だけ出す（下の段の静かなボタンと並べる）
        self.b_edit_steps.setVisible(False)
        self.b_words = QtWidgets.QPushButton("？ことば")
        self.b_words.setObjectName("sub")
        self.b_words.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_words.clicked.connect(lambda: self._open_words(easy_words.cards_for(STEPS[self.i]["id"])))
        self.b_words.setStyleSheet(easy_look.quiet_button())
        self.b_words.setVisible(False)
        foot.addWidget(self.b_words)
        self.b_alarm = QtWidgets.QPushButton("アラーム")
        self.b_alarm.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_alarm.setStyleSheet(easy_look.quiet_button())
        self.b_alarm.clicked.connect(self.open_alarm)
        self.b_alarm.setVisible(False)
        foot.addWidget(self.b_alarm)
        self.b_motor_help = QtWidgets.QPushButton("モーターのヘルプ")        # 壊れるモーター・DD・DiS-B などのまとめ（通常画面の詳細ヘルプと同じ頁）
        self.b_motor_help.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_motor_help.setStyleSheet(easy_look.quiet_button())
        self.b_motor_help.clicked.connect(self._open_motor_help)
        foot.addWidget(self.b_motor_help)
        self.b_pause = QtWidgets.QPushButton("■ 一旦やめる")
        self.b_pause.setObjectName("sub")
        self.b_pause.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_pause.clicked.connect(self._open_pause)
        self.b_pause.setStyleSheet(easy_look.quiet_button())
        self.b_pause.setVisible(False)
        foot.addWidget(self.b_pause)
        self.b_rec = QtWidgets.QPushButton("画面を記録")          # 止まった・おかしいとき、写真と記録を1つにまとめて残す（案3）
        self.b_rec.setObjectName("sub")
        self.b_rec.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_rec.setToolTip("いまの画面の写真・直前の操作・機械の状態を、記録のフォルダにまとめます（機械には何もしません）")
        self.b_rec.clicked.connect(lambda _c=False: self._record_screen("手で記録"))
        self.b_rec.setStyleSheet(easy_look.quiet_button())
        foot.addWidget(self.b_rec)
        self.b_skip = QtWidgets.QPushButton("もう機械に入っている（飛ばす）")
        self.b_skip.setObjectName("sub")
        self.b_skip.setStyleSheet(easy_look.quiet_button())
        self.b_skip.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_skip.clicked.connect(self._skip_machine)
        self.b_skip.setVisible(False)
        foot.addWidget(self.b_skip)
        self.lbl_count = _CountLabel("")
        self.lbl_count.setStyleSheet("color:#D6E4FF; font-size:13px;")
        # 下の行が横に伸びて窓の最小幅を押し上げないよう、狭いときはこの数の表示を縮める（会社PCの字では 1053>1024 だった）
        self.lbl_count.setMinimumWidth(40)
        foot.addWidget(self.lbl_count, 1)
        self.b_next = QtWidgets.QPushButton("次へ ▶")
        self.b_next.setObjectName("next")
        self.b_next.clicked.connect(self._next)
        foot.addWidget(self.b_next)
        self.foot_fill = QtWidgets.QWidget()            # 入り口の頁だけ出す空き（下のボタンを中身の幅にする）
        self.foot_fill.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.foot_fill.setStyleSheet("background:transparent;")
        self.foot_fill.setVisible(False)
        foot.addWidget(self.foot_fill, 1)
        for _b in (self.b_back, self.b_words, self.b_alarm, self.b_motor_help, self.b_pause, self.b_rec, self.b_skip, self.b_next):
            easy_fit.fit_text(_b, 10, 24)                   # 幅の広い字体で下のボタンの字が切れない（2026-12-24）
        self.foot_lay = foot
        inner_root.addLayout(foot)
        self.resize(1100, 700)
        scr = QtWidgets.QApplication.primaryScreen()
        if scr is not None:                          # 小さい画面（1024x768・1366x768）に収める。広い画面では横を使う（グラフと状況を並べるため）
            g = scr.availableGeometry()
            self.resize(min(1260, g.width() - 20), min(720, g.height() - 40))
        self.setMinimumSize(900, 580)
        self._install_click_log()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_scale()
        try:
            self._fit_chips()
        except Exception:
            pass

    def _apply_scale(self):
        """画面が大きいほど、右の文字を大きくする（右がスカスカにならないように）。小さい画面では今のまま。"""
        k = max(1.0, min(1.5, min(self.width() / 1100.0, self.height() / 700.0)))
        key = round(k, 2)
        if getattr(self, "_scale_key", None) == key:
            return
        self._scale_key = key
        self.right_w.setStyleSheet(
            f"QLabel#title{{font-size:{int(26 * k)}px;}} QLabel#line{{font-size:{int(17 * k)}px;}}"
            f"QLabel#watch{{font-size:{int(16 * k)}px;}} QLabel#who{{font-size:{int(13 * k)}px;}}"
            f"QPushButton#act{{font-size:{int(19 * k)}px;}} QPushButton#fallback{{font-size:{int(15 * k)}px;}}")

    # ------------------------------------------------------------ 手順の移り変わり
    def _hctx(self):
        """測定の画面の状態（取込・結果・入力欄）。"""
        try:
            return self.host.easy_ctx()
        except Exception:
            return {}

    def _all_ctx(self):
        c = dict(self.ctx)
        c.update(self._hctx())
        try:                                                    # 早送りを機械の信号 G0014 から読んで自動で進めてよいか（実機で確かめたら True にする。既定は見せるだけ）
            c["rapid_trusted"] = bool((getattr(self.host, "settings", None) or {}).get("easy_rapid_g14_trusted", False))
        except Exception:
            c["rapid_trusted"] = False
        try:
            c["cond_missing"] = not self.host.e_model.text().strip()
        except Exception:
            c["cond_missing"] = False
        try:                                                    # 型式に種類の登録があるのに、まだ選んでいない・決まらない
            axes = self._kind_axes_eff()
            c["kind_missing"] = any((not a["state"].get("kind")) or bool(a["state"].get("error")) for a in axes)
        except Exception:
            c["kind_missing"] = False
        try:                                                    # 駆動装置で測る（号機を使わない）
            c["drive_unit"] = bool(self.ctx.get("skip_machine")) and self.host.chosen_kind() == "セミ・駆動装置"
        except Exception:
            c["drive_unit"] = False
        c["cond_unreg"] = bool(self._cond_lacking()) and self.ctx.get("cond_once") != self._model_text()
        c["axis_other"] = self._axis_gate_other()               # 2軸テーブル: 取り外しにする、測らない軸（分からなければ空）
        try:                                                    # 「軸取り外しを有効にする」: 有効にする軸（機械を読んで、できたかを見る）
            c["axis_used"] = [str(a).upper() for _k, a in self._axis_on_axes()]
        except Exception:
            c["axis_used"] = []
        diff = self._plan_diff()
        if diff and self.ctx.get("plan_diff_ok") != tuple(diff):   # 登録と違う値: どちらで測るかを選ぶまで先へ進めない
            c["missing"] = tuple(c.get("missing") or ()) + ("登録と違う条件の確認",)
        c.update(self._ws_ctx(c))
        return self._rz_ctx(c)

    def _plan_diff(self):
        try:
            return [tuple(x) for x in (self.host.easy_plan_diff() or [])]
        except Exception:
            return []

    def _build_plan_diff(self):
        """主画面の条件が登録と違うとき: 違う所を出し、「登録どおりにもどす」か「この値で測る」かを選ばせる（黙って測らない）。"""
        diff = self._plan_diff()
        if not diff:
            return
        if self.ctx.get("plan_diff_ok") == tuple(diff):
            self._small_note("登録と違う値で測ります（「この値で測る」を選びました）: " + "、".join(f"{k} {a}→{b}" for k, a, b in diff))
            return
        lb = QtWidgets.QLabel("登録と違います: " + "、".join(f"{k} {a}→{b}" for k, a, b in diff)
                              + "\n主画面で手で変えた値が入っています。どちらで測りますか？")
        lb.setWordWrap(True)
        lb.setStyleSheet("color:#7A5200; background:#FFF4D6; border:2px solid #F0A500; border-radius:8px; padding:8px; font-size:14px; font-weight:700;")
        self.extra.addWidget(lb)
        self._extra_widgets["plan_diff"] = lb
        self._extra_widgets["plan_reset"] = self._act_button("登録どおりにもどす", self._plan_diff_reset)
        b = QtWidgets.QPushButton("この値で測る（登録は変えません）")
        b.setObjectName("fallback")
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(lambda _c=False, d=tuple(diff): self._plan_diff_keep(d))
        self.extra.addWidget(b)
        self._extra_widgets["plan_keep"] = b

    def _plan_diff_reset(self):
        try:
            self.host.easy_reset_to_registered()
        except Exception as e:
            self._notice = f"もどせませんでした: {e}"
        self.ctx.pop("plan_diff_ok", None)
        self._enter(self.i)

    def _plan_diff_keep(self, diff):
        self.ctx["plan_diff_ok"] = diff
        self._enter(self.i)

    # ------------------------------------------------------------ 作業標準（傾斜）
    def _ws_ctx(self, c):
        """作業標準の手順を出すかの材料: 傾斜を測るか・設定・測る軸・続けて測るものが残っているか。"""
        out = {}
        try:
            out["tilt"] = bool(self.host.is_tilt())
        except Exception:
            out["tilt"] = False
        try:
            out["ws_on"] = bool(self.host.settings.get("easy_work_standard", True))
        except Exception:
            out["ws_on"] = True
        try:
            used = self._axis_gate_used()
        except Exception:
            used = []
        if not used:
            axes = [str(a).upper()[:1] for _k, a in (self.ctx.get("axes") or []) if a]
            used = axes if len(axes) == 1 else []
        out["ws_axes"] = used
        try:
            out["model"] = self.host.e_model.text().strip()          # 型式（出し先の「型式」で出し分ける）
        except Exception:
            out["model"] = ""
        out["vertical"] = (True if str(self.ctx.get("drive_area") or "") == "中間分割縦" else (None if self.ctx.get("vertical") is None else bool(self.ctx.get("vertical"))))     # 駆動装置の「中間分割縦」＝縦置き（ゆうさん 12-15）
        out["vertical_known"] = bool(self.ctx.get("vertical_known")) or str(self.ctx.get("drive_area") or "") == "中間分割縦"
        try:
            out["detector"] = "フル" if str(self.host.chosen_kind() or "").startswith("フル") else "セミ"     # 出し先の「検出器」の札
        except Exception:
            out["detector"] = "セミ"
        rz = getattr(self, "rz", None)
        out["ws_last"] = not c.get("next_mode") and (rz is None or bool(getattr(rz, "is_last", True)))
        return out

    def _ws_skip(self):
        """準備（取り付け）はもう済んでいる: 取り付けの手順を飛ばして、機械から読める確かめへ。"""
        self.ctx["ws_skip"] = True
        self._next()

    def _model_text(self):
        try:
            return self.host.e_model.text().strip()
        except Exception:
            return ""

    def _cond_lacking(self):
        """いまの型式・測り方で、登録が無いもの（["分割", "再現性"] のうち）。種類別の登録がある型式は、そちらで決まるので空。"""
        try:
            st = self.host.easy_cond_state()
        except Exception:
            return []
        if not st.get("model"):
            return []
        try:
            if self._kind_axes_eff():
                return []
        except Exception:
            pass
        mode = str(st.get("mode") or "")
        out = []
        if "分割" in mode and st.get("div") not in ("登録", "会社の一覧"):
            out.append("分割")
        if "再現" in mode and st.get("rep") != "登録":
            out.append("再現性")
        return out

    def _first(self):
        self.st = self.poller.state() if self.poller else easy_flow.OFFLINE
        self._enter(INDEX["home"])

    def _enter(self, i):
        import time
        cur = getattr(self, "i", None)
        if STEPS[i]["id"] not in ("home", "choose"):           # 型式・製品を確かめる頁から先は、帯に今回の製品を出す
            self.ctx["model_seen"] = True
        if STEPS[i]["id"] == "start1" and (cur is None or STEPS[cur]["id"] != "start1") and not self._axis_gate_ok():
            if self.history and self.history[-1] == self.i:
                self.history.pop()                      # 進まなかったので、積んだ「もどり先」も取り消す
            return                                      # 2軸: 測らない軸が有効のまま（やめた）。いまの手順のまま
        self.i = i
        s = STEPS[i]
        if s["id"] == "start1" and (cur is None or STEPS[cur]["id"] != "start1"):
            self._pitch_record_start()                  # 測り始め: 機械に入っている補正を読んで記録する（読むだけ）
        if s["id"] != "alarm_look":
            self._alarm_return = None
        self.manual = False
        self._entered_at = time.time()
        self.track = {"offline": not self.st["online"]} if s["id"] == "cycle_power" else {"offline": False}
        self._auto_done0, self._auto_ticks = None, 0     # 機械を読んで自動で次へ: 入ったときの「できた」・つづけて「できた」だった回数
        if s.get("detect") == "running":                 # 起動: 入ったときの運転の状態（振りの後 M00 で止まると、戻らない）
            self.track["run0"] = self.st.get("run") if self.st.get("online") else None
        if s["id"] == "power":
            self.ctx["powered_on"] = True
        if s["id"] == "placement":                       # 前に同じ型式で選んだ答えを先に選んでおく（人が見て押す）
            try:
                mem = self.host.remembered_vertical()
            except Exception:
                mem = None
            self.ctx["vertical_remembered"] = mem is not None
            self.ctx["vertical"] = bool(mem) if mem is not None else None      # 前に同じ型式で選んだ答えがある時だけ選んである。無ければ何も選ばず、選ぶまで進めない（2026-12-26）
        self._suffix_wide = False                        # 末尾の表は、頁に入るたびに閉じた形から
        if s["id"] == "fields":
            self.ctx["ws_done"] = True                  # 作業標準の準備は、この製品ではもう済んだ（再現性・2つ目の工程では出さない）
        if self.poller is not None and hasattr(self.poller, "want_backlash"):
            self.poller.want_backlash(self._all_ctx().get("ws_axes") or [] if s["id"] == "ws_backlash" else None)
        if self.poller is not None and hasattr(self.poller, "want_stall"):
            used = self._axis_gate_used() if s["id"] in ("start1", "start2", "measuring") else []
            self.poller.want_stall(used[0] if len(used) == 1 else "")
        if self.poller is not None and hasattr(self.poller, "want_read"):
            self.poller.want_read({"prog_select": {"prog"}, "override": {"rapid"}}.get(s["id"], ()))
        if s["id"] == "prog_select":
            self._auto_prepare_program()
        if s["id"] == "rz_plan":
            self._rz_enter_plan()
        if s["id"] == "start1" or (s["id"] == "start2" and False):
            self._start_capture()
        self._shown_key = None
        op_log.log("頁", f"{s['id']}（{s['title']}）　{op_log.machine_line(self.st)}")
        self._link_page_entered(s["id"])
        self._render()

    def _auto_prepare_program(self):
        """測る直前: 次に測るメインのプログラムが機械で選ばれているか見て、無ければ（機械に入っていれば選ぶ・入っていなければ控えを取って送って選ぶ）。
        運転開始はしない。機械が止まっていて（運転中・動作中・非常停止・アラームのときはヘルパーが断る）、つながっているときだけ。"""
        c = self._all_ctx()
        progs = c.get("programs") or ()
        if not progs or c.get("prog") == "manual" or self.poller is None or not hasattr(self.poller, "run_exclusive"):
            return
        if not self.st.get("online"):
            return
        number = int(progs[0])
        if getattr(self, "_prep_busy", False):
            return
        self._prep_busy = True
        keep = self.ctx.get("prog_keep") or {}
        if keep.get("model") != self._model_text():          # 型式が変わったら、前の製品の中身は使わない
            keep = {}
        plan, unit = keep.get("plan"), keep.get("unit", "")
        settings = dict(getattr(self.host, "settings", None) or self.poller.settings)
        self._notice = self._notice_ok = None
        self._notice = self._notice_ok = f"O{number:04d} を機械で選んでいます…（運転は始めません）"   # 途中の知らせは赤にしない

        def work():
            from . import easy_machine_in as M
            try:
                res = self.poller.run_exclusive(lambda cl, host, port: M.ensure_program_ready(
                    cl, settings, number, plan=plan, host=host, port=port, unit=unit))
            except Exception as e:                           # noqa: BLE001
                res = {"state": "blocked", "text": f"用意できませんでした: {e}"}
            self._lan_sig.done.emit({"prep": res or {"state": "blocked", "text": "機械につながらなかったので、選んでいません"}, "prep_no": number})
        threading.Thread(target=work, daemon=True).start()

    def _fill_recent(self):
        rows = recent_work.load() if hasattr(self.host, "easy_apply_recent") else []
        key = repr(rows)
        if key == self._recent_key:
            return
        self._recent_key = key
        while self.recent_box.count():
            it = self.recent_box.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        if not rows:
            return
        head = QtWidgets.QLabel("最近の作業（押すと、同じ設定で次の1台を始めます）")
        head.setStyleSheet("color:#5A6876; font-size:13px; font-weight:700;")
        self.recent_box.addWidget(head)
        for r in rows[:2]:
            b = QtWidgets.QPushButton(f"{recent_work.label(r)}　（{r.get('date', '')}）")
            b.setObjectName("sub")
            b.setStyleSheet("QPushButton{background:#FFFFFF;color:#17212B;font-size:14px;font-weight:700;border:2px solid #C5CCD3;border-radius:10px;padding:8px 14px;text-align:left;}QPushButton:hover{border-color:#1560D4;}")
            b.clicked.connect(lambda _c=False, rec=dict(r): self._start_recent(rec))
            self.recent_box.addWidget(b)

    def _start_recent(self, rec):
        """最近の作業から始める: 型式・測るもの・種類を入れ、機械がそのままかを1回だけ聞く。"""
        try:
            self.host.easy_apply_recent(rec)
        except Exception as e:
            self._notice = f"最近の作業を入れられませんでした: {e}"
        self._start_flow("measure")
        self.ctx["model_seen"] = True
        if rec.get("unit"):
            self.ctx["unit"] = str(rec["unit"])
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("最近の作業")
        box.setText(f"{recent_work.label(rec)} の設定を入れました。\n\n機械は、前に測ったときのまま（製品の設定・測定プログラムが入ったまま）ですか？")
        yes = box.addButton("そのまま（書く・送るを飛ばす）", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("入れ直す", QtWidgets.QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is yes:
            self._skip_machine()

    def _plan_done_add(self):
        """保存まで済んだ測定を、測るものの表に残す（同じ保存名は1回）。"""
        try:
            import ntpath
            c = self.host.easy_ctx()
            name = ntpath.basename(c.get("saved_path") or "")
            kind = self.host.chosen_kind() if hasattr(self.host, "chosen_kind") else ""
            label = str(c.get("mode") or "") + (f"（{KR.label(kind)}）" if kind else "")
            done = self.ctx.setdefault("plan_done", [])
            if name and not any(d["name"] == name for d in done):
                done.append({"label": label, "name": name})
        except Exception:
            pass
        self._rz_keep_semi_data()

    def _record_recent(self):
        try:
            st = self.host.easy_recent_state()
            st["unit"] = str(self.ctx.get("unit") or "")
            recent_work.add(st)
        except Exception:
            pass

    def _install_click_log(self):
        """押したボタンを記録する（この窓の中のボタンだけ。機械・測定には触らない）。"""
        dlg = self

        class _F(QtCore.QObject):
            def eventFilter(self, obj, ev):
                try:
                    if (ev.type() == QtCore.QEvent.MouseButtonRelease and isinstance(obj, QtWidgets.QAbstractButton)
                            and obj.window() is dlg and obj.isEnabled()):
                        op_log.log("押した", obj.text() or obj.objectName() or obj.toolTip()[:20])
                except Exception:
                    pass
                return False
        self._click_filter = _F(self)
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.installEventFilter(self._click_filter)

    def _record_screen(self, reason="手で記録"):
        """この画面を記録する。写真＋直前の操作＋機械の状態を1つのフォルダに。"""
        d = op_log.bundle(reason, self.st, save_shot=lambda p: self.grab().save(p),
                          extra=f"頁: {STEPS[self.i]['id']}　赤い知らせ: {self._notice or '（なし）'}")
        if reason == "手で記録":
            self._notice = self._notice_ok = op_log.short_status(d)
            self._refresh()
        return d

    def _axis_gate_state(self):
        """いまの機械の様子（1秒ごとに読んでいるもの）から、測らない軸の確かめ。読めなければ UNKNOWN。"""
        from . import axis_gate
        st = self.poller.state() if self.poller is not None else easy_flow.OFFLINE
        names = self.poller.axis_names() if (self.poller is not None and hasattr(self.poller, "axis_names")) else None
        used = self._axis_gate_used()
        if not st.get("online"):
            return axis_gate.gate(None, None)
        return axis_gate.gate(names, st.get("detached"), used)

    def _axis_gate_need(self):
        try:
            return bool(self.host.axis_gate_needed())
        except Exception:
            return False

    def _axis_on_axes(self):
        """「軸取り外しを有効にする」手順で有効にする軸 [(種別, 文字)]。2軸テーブルは、いま測る軸だけ。"""
        axes = [(k, a) for k, a in (self.ctx.get("axes") or []) if a]
        other = self._axis_gate_other()
        return [(k, a) for k, a in axes if str(a).upper() not in other] if other else axes

    def _axis_gate_other(self):
        """2軸テーブルで、取り外しにする（測らない）軸の文字。測る軸が決められないとき・1軸のときは空。
        案内（手順の文と絵）なので、練習用のにせ物の表示器でも同じに出す（確かめの窓は _axis_gate_need のときだけ）。"""
        try:
            used = self._axis_gate_used()
        except Exception:
            return []
        if not used:
            return []
        return [str(a).upper() for _k, a in (self.ctx.get("axes") or []) if a and str(a).upper() not in used]

    def _axis_kinds(self):
        """{軸の文字: "傾斜"/"回転"}（アプリが決めた軸）。絵のスイッチの列に「傾斜」「回転」の札を付けるため。"""
        out = {}
        for k, a in (self.ctx.get("axes") or []):
            a = str(a or "").upper()[:1]
            if a and str(k or "") in ("傾斜", "回転"):
                out[a] = str(k)
        return out

    def _axis_which(self):
        """2軸テーブルで、いま測るのはどちらか (傾斜を測るか, 傾斜の軸の文字, 回転の軸の文字)。2軸でない・決められないときは None。"""
        kinds = self._axis_kinds()
        tilt = [a for a, k in kinds.items() if k == "傾斜"]
        rot = [a for a, k in kinds.items() if k == "回転"]
        if len(tilt) != 1 or len(rot) != 1:
            return None
        try:
            measure_tilt = bool(self.host.is_tilt())
        except Exception:
            return None
        return (measure_tilt, tilt[0], rot[0])

    def _axis_gate_used(self):
        """いま測る軸の文字。2軸の製品は、アプリが決めた軸 [(種別, 文字)] のうち、いまの測り方（傾斜／回転）の種別のもの。
        決められなければ空（そのときは「有効な軸が2つ以上」を両軸有効とみる）。"""
        axes = [(str(k or ""), str(a or "").upper()) for k, a in (self.ctx.get("axes") or []) if a]
        if len(axes) <= 1:
            return [a for _k, a in axes]
        try:
            want = "傾斜" if self.host.is_tilt() else "回転"
        except Exception:
            return []
        hit = [a for k, a in axes if k == want]
        return hit if len(hit) == 1 else []

    def _axis_gate_ok(self):
        """2軸テーブル: 緑の起動ボタンの前に、測らない軸が取り外されているかを確かめる（2026-12-05 利用者）。
        有効のまま・読めないときは大きい窓を出し、取り外す（自動で変わる）か、チェックを入れたときだけ進む。"""
        from . import axis_gate
        h = self.host
        if not self._axis_gate_need():
            return True
        try:
            if self._hctx().get("capturing"):
                return True
        except Exception:
            pass
        g = self._axis_gate_state()
        if g["state"] != axis_gate.OK:
            dlg = axis_gate.AxisGateDialog(self, g, self._axis_gate_state, interval_ms=1000, big=True,
                                           which=getattr(self, "_axis_which", lambda: None)())
            if dlg.exec() != QtWidgets.QDialog.Accepted:
                self._notice = "やめました。測らない軸を操作盤で取り外してから、もう一度［次へ］を押してください。"
                self._render()
                return False
        h._axis_gate_pass_once = True                  # 取込開始で、もう一度機械へつながない（同じ機械へ2本つながない）
        return True

    # ----- 検査アプリ（親）との連動（2026-12-20 ゆうさん「検査アプリが上・指示を出す方」） -----
    # 準備: 型式・機番・測り方は本体の欄に入る（はじめてモードはそこを読む）。ここは帯で知らせるだけ。
    # 開始: はじめてモードでは「緑の起動ボタンを押す」の頁に入ったときに取込が始まる（今までどおり）。
    #       それより手前の頁なら待つ（帯で知らせる）。機械の起動ボタンは人が押す（スイッチボットは使わない）。
    #   ⚠赤い知らせ（_notice）は使わない。_notice があると起動の自動の次へが止まる。

    def link_note(self, text):
        """検査アプリからの知らせを帯に出す（空なら消す）。頁は作り直さない（入れかけの欄を消さない）。"""
        self.lbl_link.setText(f"検査アプリ: {text}" if text else "")
        self.lbl_link.setVisible(bool(text))

    def _link_page_entered(self, sid):
        """頁に入った: その頁が製品検査のどの段かを本体へ知らせる（本体が検査アプリへ送る）。「その頁へ」はその段に着いたら消す。"""
        stage = easy_flow.link_stage_of(sid)
        if self._link_go_to and self._link_go_to[0] == stage:
            self._link_go_to = None
            self.b_link_go.setVisible(False)
        if not stage:
            return
        try:
            self.host.easy_link_stage(stage)
        except Exception:
            pass

    def link_current_stage(self):
        """今の頁の段（無ければ ""）。"""
        return easy_flow.link_stage_of(STEPS[self.i]["id"]) if getattr(self, "i", None) is not None else ""

    def _link_find_page(self, stage, allow_back=False):
        """今の流れの先に、その段の頁があればその位置と流れ。センターハイトは別の流れ（center）なので、その最初の頁。"""
        c = self._all_ctx()
        if stage == "center" and self.flow != "center":
            j = easy_flow.first_index(self.st, c, "center")
            return (j, "center") if j is not None else (None, None)
        j = self.i
        for _ in range(len(STEPS)):
            j = easy_flow.next_index(j, self.st, c, self.flow) if self.flow not in ("home",) else None
            if j is None:
                break                                               # 先に無ければ、下で最初から探す
            if easy_flow.link_stage_of(STEPS[j]["id"]) == stage:
                return j, self.flow
        if allow_back and self.flow not in ("home",):          # 戻ってやり直す（中止して準備から）: 流れの最初から探す
            j = easy_flow.first_index(self.st, c, self.flow)
            while j is not None:
                if easy_flow.link_stage_of(STEPS[j]["id"]) == stage:
                    return j, self.flow
                j = easy_flow.next_index(j, self.st, c, self.flow)
        return None, None

    def link_product_stage(self, stage, title="", allow_back=False):
        """検査アプリで、ある段の工程が始まった。今の頁がその段なら何もしない。先にその段の頁があれば「その頁へ」を出す。"""
        name = easy_flow.LINK_STAGE_LABEL.get(stage, stage)
        if not stage or self.link_current_stage() == stage:
            return
        j, flow = self._link_find_page(stage, allow_back)
        what = f"「{title}」" if title else f"「{name}」"
        if j is None:
            self.link_note(f"製品検査で{what}が始まりました。")
            self._link_go_to = None
            self.b_link_go.setVisible(False)
            return
        if allow_back:
            self.link_note("置き方・プログラムの間違いで中止しました。準備からやり直すときは、右のボタンでその頁へ戻れます。")
        else:
            self.link_note(f"製品検査で{what}が始まりました。この画面で続けるときは、右のボタンでその頁へ進めます。")
        self._link_go_to = (stage, j, flow)
        self.b_link_go.setText(f"「{STEPS[j]['title']}」へ ▶")
        self.b_link_go.setVisible(True)

    def _link_go(self):
        """「その頁へ」を押した: 人が決めて進む（途中の頁は飛ばす）。"""
        go = self._link_go_to
        self._link_go_to = None
        self.b_link_go.setVisible(False)
        if not go:
            return
        _stage, j, flow = go
        if flow != self.flow:
            self._start_flow(flow)
            return
        self.history.append(self.i)
        self._enter(j)

    def link_start_requested(self):
        """検査アプリで測定の工程が始まった。今どこにいるかで、知らせの言い方を変える。戻り値 'capturing' / 'waiting'。"""
        sid = STEPS[self.i]["id"]
        if self._hctx().get("capturing"):
            self.link_note("測定の工程が始まりました。いま測っています。")
            return "capturing"
        if sid == "start1":                              # 取込はこの頁に入ったときに始まる。始まっていなければもう一度
            self._start_capture()
            if self._hctx().get("capturing"):
                self.link_note("測定の工程が始まりました。緑の起動ボタンを押してください。")
                return "capturing"
            self.link_note("測定の工程が始まりましたが、PC の取込を始められていません。赤い知らせを直してください（起動ボタンはまだ押さない）。")
            return "waiting"
        self.link_note("測定の工程が始まりました。「緑の起動ボタンを押す」の頁まで進めてください。そこで取込が始まります。")
        return "waiting"

    def _nd_connect(self):
        """表示器（ND287）につなぐ。主画面の「表示器につなぎ直す」と同じもの（この窓が開いている間は主画面を押せない）。"""
        try:
            (getattr(self.host, "connect_device_either", None) or self.host.connect_device)()
        except Exception as e:                           # noqa: BLE001
            self._notice = f"表示器につなげませんでした: {e}"
        self._render()

    def _start_capture(self):
        """機械を動かす前に、PC の「取込」を始めておく（値を取りこぼさない。取込開始が先、起動があと）。"""
        h = self._hctx()
        if h.get("capturing"):
            return
        try:
            self.host.easy_start_capture()
        except Exception as e:                          # 取込を始められないとき: 理由を出す（黙らない）
            self._notice = (f"取込を始められませんでした。理由: {e}。"
                            "直したら［もどる］で前の画面へもどり、もう一度この画面に入ると、取込をやり直します（機械の起動はまだ押さないでください）")

    def _start_flow(self, flow):
        """ホームのタイルが押された: その流れの最初の手順へ。"""
        if flow == "words":                              # ことばの説明は手順ではなく、カードの窓を開く
            self._open_words(easy_words.ALL)
            return
        self.step_rows = self._load_step_rows()          # 直した文・足した手順を、流れに入るとき1回読む（ホームにいる間に並びへ入れる）
        if flow in ("measure", "renishaw"):
            self.ctx["meter"] = "carto" if flow == "renishaw" else "nd287"
        c = self._all_ctx()
        j = easy_flow.first_index(self.st, c, flow)
        if j is None:
            return
        self.flow = flow
        self.history = [INDEX["home"]]
        self.ctx["offline_go"] = False
        if flow == "measure":
            try:
                self.host.easy_new_work()
            except Exception:
                pass
            self.rz, self.rz_last_machine = None, None
            self.ctx["plan_done"] = []                      # 測るものの表（保存後）は、新しい測定で空から
            self.ctx.update(RZ_CTX_RESET)
            self.host.pitch_record = None
            self.ctx.update(pitch_before=None, handoff=False, skip_machine=False, offline_carto=False, no_machine=False, offline_go=False, params="auto", prog="auto", axes=[], ref_axes=[], ref_needed=False, params_written=False, params_in=False,
                            ws_done=False, ws_skip=False, pre_backups=[], bl_seen={}, how_choice="")
            self.ctx["model_seen"] = False                  # 型式・製品を、この測定で決めるまで（確かめる頁に来るまで）帯は「まだ決まっていません」   # 初めから「自動・自動」が選ばれている（人に決めさせない。違うときだけ押し直す）
        if flow == "cond":
            self.ctx["cond_once_flow"] = False
            self.ctx.update(cond_kind="one", cond_tilt=self._default_tilt(), cond_registered=False, cond_msgs=[])
        self._enter(j)

    def _default_tilt(self):
        """回転か傾斜かは、いまの測り方（モード）から。決められなければ回転。"""
        try:
            return bool(self.host.easy_cond_state().get("tilt"))
        except Exception:
            return False

    def _go_home(self, force=False):
        if not force and not self._unsaved_ok():
            return
        if self._wiz is not None and not self._close_wizard():
            return
        self.flow = "home"
        self.history = []
        self._enter(INDEX["home"])

    def _next(self):
        self._notice = ""                               # 前の知らせは、人が先へ進むときに消す（ずっと残っていた）
        s = STEPS[self.i]
        c = self._all_ctx()
        if s["id"] == "rz_plan":
            self._rz_confirm()
            return
        if s["id"] == "placement":                       # 選んだ置き方を覚える（次から先に選んでおく）
            self.ctx["vertical_known"] = True
            try:
                self.host.note_vertical(bool(self.ctx.get("vertical")))
            except Exception:
                pass
        if s["id"] == "ch_restore" and self.ctx.get("rz_center_back"):     # 連続測定の途中のセンタハイト: 終わったら測定の終わりの画面へ戻る
            self._rz_center_back()
            return
        if s["id"] == "finish" and self.rz is not None and not self.rz.is_last and not self.ctx.get("rz_return_mode"):
            self._rz_advance()
            return
        if s["id"] == "finish":
            nm = c.get("next_mode")
            if nm:
                self._next_measurement(nm)
                return
            self._go_home()
            return
        if s["id"] == "cond_kind":                       # 選んだ測り方を、測定の画面のモードに入れる（登録があれば、その値が入る）
            try:
                self.host.easy_cond_mode(self.ctx["cond_kind"], bool(self.ctx["cond_tilt"]))
            except Exception as e:
                self._notice = f"測り方を入れられませんでした: {e}"
        if s["id"] == "cond_done" and self.ctx.get("cond_return") is not None:      # 測るの流れから来たとき: そこへもどる
            back = self.ctx.pop("cond_return")
            self.ctx["cond_once_flow"] = False
            self.flow = "measure"
            self.history.append(self.i)
            self._enter(back)
            return
        if s["id"] == "alarm_look" and self._alarm_return:     # 別の手順から飛んできた: もとへもどる
            self._alarm_back()
            return
        j = easy_flow.next_index(self.i, self.st, c, self.flow)
        if j is None or s["id"] in ("output", "alarm_look", "prog_done", "cond_done"):
            self._go_home()
            return
        self.history.append(self.i)
        self._enter(j)

    def _back(self):
        self._notice = ""
        c = self._hctx()
        if c.get("capturing") and not c.get("finished"):
            self._open_pause()                          # 測っている途中: 黙って前へもどらない（取込が続いたままになるため）
            return
        if STEPS[self.i]["id"] == "result" and self.history and STEPS[self.history[-1]]["id"] == "summary":
            self._enter(self.history.pop())             # 保存の画面 → 結果の画面へは、聞かずにもどる（まだ何も捨てない）
            return
        if STEPS[self.i]["id"] in ("summary", "result", "finish") and not self._unsaved_ok():
            return
        if self._wiz is not None and not self._close_wizard():
            return
        if self.history:
            j = self.history.pop()
            while STEPS[j]["id"] == "measuring" and self.history:
                j = self.history.pop()                  # 「測っています」は待つだけの画面。もどるときは飛び越える（入ると 1.2 秒後に結果へ戻されるため）
            if STEPS[j]["id"] == "home":
                self.flow = "home"
            self._enter(j)

    def _next_measurement(self, mode):
        """分割 → 再現性のように、続けて測る。測り方を切り替えて、プログラムの呼び出しからやり直す。"""
        try:
            self.host.easy_next_mode(mode)
        except Exception:
            pass
        self.ctx["finish_seen"] = False
        self.history.append(self.i)
        self._enter(INDEX["prog_select"])

    def _other_axis_kind(self):
        """2軸の製品で、まだ測っていない方（"回転"/"傾斜"）。無ければ ""。"""
        done = list(self.ctx.get("two_axis_done") or [])
        if not done or not self.ctx.get("two_axis_query"):
            return ""
        left = [k for k in ("傾斜", "回転") if k not in done]
        return left[0] if len(left) == 1 else ""

    def _measure_other(self, kind):
        """2軸のもう片方を測る: 機械に入れる画面へ、同じ製品と測る方を入れて戻る（パラメータはもう入っているので、
        書くものは 0 件。プログラムだけ送り直す）。測らない軸の取り外しは、プログラムを送る前に機械を読んで確かめる。"""
        if not self._unsaved_ok():
            return
        self.ctx["other_preset"] = {"query": self.ctx.get("two_axis_query"), "measure_tilt": kind == "傾斜"}
        if self.ctx.get("connect_both"):
            self.ctx["other_preset"]["connect_both"] = True
        for k in ("handoff", "finish_seen", "cycled", "cycled_in_wizard"):
            self.ctx.pop(k, None)
        self.history.append(self.i)
        self._enter(INDEX["machine_in"])

    def _repeat_mode(self):
        try:
            return str(self.host.easy_repeat_mode() or "")
        except Exception:
            return ""

    def _measure_repeat(self, mode):
        """同じ軸の再現性を測る: 測り方を再現性にして、機械に入れる画面へ（パラメータは入っているので 0 件。
        再現性のプログラムを送り直す）。測り終えたら、保存後の画面で分割に足して登録できる。"""
        if not self._unsaved_ok():
            return
        try:
            self.host.easy_next_mode(mode)
        except Exception as e:
            self._notice = f"再現性に切り替えられませんでした: {e}"
            self._render()
            return
        preset = {"query": self.ctx.get("two_axis_query") or self.ctx.get("last_query"), "measure_tilt": mode.startswith("傾斜")}
        if self.ctx.get("connect_both"):     # 分割で「両方つなぐ」を選んでいた: 再現性でも同じ
            preset["connect_both"] = True
        self.ctx["other_preset"] = preset
        self.ctx["choice_pref"] = "repeat"
        for k in ("handoff", "finish_seen", "cycled", "cycled_in_wizard"):
            self.ctx.pop(k, None)
        self.history.append(self.i)
        self._enter(INDEX["machine_in"])

    def _finish_sent_cleanup(self):
        """保存後: このアプリが送った測定プログラムが残っていれば、消すボタンを出す。"""
        try:
            settings = self.host.settings
            others = sent_programs.other_machines(settings)
            if others:                                       # 制御装置が2つ: 前の号機に送ったプログラムが残っている（その号機をつなぎ直すと消せる）
                self._small_note("前の号機にも、送ったプログラム（" + "・".join(
                    f"O{n:04d}" for g in others for n in sorted(g["numbers"])) + "）が残っています。その号機をつなぎ直して、消せます。")
            if not sent_programs.pending(settings):
                return
        except Exception:
            return
        b = self._act_button("送ったプログラムを消しますか…（非常停止を戻してから押します）",
                             lambda: self._open_sent_cleanup(settings))
        b.setEnabled(not getattr(self, "_sent_busy", False))
        self._extra_widgets["sent_cleanup"] = b
        self._finish_sent_offer(settings)

    def _finish_sent_offer(self, settings):
        """最後の工程（セミクロの後・ふつうの1回測定）が済んだ頁では、通常画面の保存後と同じ「送ったプログラムを消しますか」を1回だけ出す。
        前は小さいボタンだけで、気づかないと消す機会が無かった（2026-12-25 ゆうさん「セミクロ終わった後はプログラム消すって出なかったかも」）。
        途中の工程（このあと続けてセミ）では出さない（次の工程で使う）。同じ保存では二度出さない。"""
        try:
            if self.rz is not None and not self.rz.is_last and not self.ctx.get("rz_return_mode"):
                return
            key = str(self.ctx.get("saved_path") or "") + "|" + "・".join(str(r["number"]) for r in sent_programs.pending(settings))
            if getattr(self, "_sent_offer_key", None) == key:
                return
            self._sent_offer_key = key
            self._sent_box = sent_cleanup_ui.offer(self, settings)
        except Exception:
            pass

    def _open_sent_cleanup(self, settings):
        if getattr(self, "_sent_busy", False):              # 控えを取っている間の二度押し（画面は固まらないので押せてしまう）
            return
        self._sent_busy = True
        b = self._extra_widgets.get("sent_cleanup")
        if b is not None:
            b.setEnabled(False)
        try:
            sent_cleanup_ui.open_cleanup(self, settings)
        finally:
            self._sent_busy = False
        self._enter(self.i)

    def _finish_register(self):
        """保存後: この測定条件を、型式・種類で登録する（同じ物はもう登録済みと出す）。2026-12-12 利用者。"""
        try:
            r = self.host.easy_register_state()
        except Exception:
            return
        if not r.get("ok"):
            if r.get("why"):
                self._small_note(r["why"])
            return
        axis = "傾斜" if r["tilt"] else "回転"
        head = f"{r['model']}・{r['label']}・{axis}（{r['what']}）"
        others = [a for a, on in (r.get("axes") or {}).items() if on and a != axis]
        tail = f"　{'・'.join(others)}はもう登録があります（この登録と1組になります）" if others else ""
        if r.get("same"):
            lb = QtWidgets.QLabel(f"✓ この測定条件は登録済みです: {head}{tail}")
            lb.setWordWrap(True)
            lb.setStyleSheet("color:#16864C; font-size:14px; font-weight:700;")
            self.extra.addWidget(lb)
            self._extra_widgets["reg_done"] = lb
            return
        text = ("この測定条件で登録を書き換える" if r.get("had") else "この測定条件で登録する")
        if r.get("had") and "再現" in str(r.get("what") or "") and "分割" not in str(r.get("what") or ""):
            text = "この測定条件の再現性を、登録に足す"     # 分割はもう登録してあり、再現性はまだ: 「書き換える」と言わない
        b = self._act_button(f"{text}（{head}。次から型式と種類を選ぶだけで入ります）", self._finish_register_go)
        self._extra_widgets["reg"] = b
        if tail:
            self._small_note(tail.strip())

    def _finish_register_go(self):
        try:
            ok = self.host.register_kind_here(ask=False)
        except Exception as e:
            self._notice = f"登録できませんでした: {e}"
            ok = False
        if ok:
            self._notice = self._notice_ok = "登録しました。次から、この型式と種類を選ぶだけで、この測定条件が入ります。"      # うまくいった知らせは緑で出す
        self._enter(self.i)

    def _remeasure(self):
        self.history.append(self.i)
        self._enter(INDEX["prog_select"])

    # ------------------------------------------------------------ ピッチエラー補正を機械に入れて測り直す（つなぐ道。2026-12-25 ゆうさん）
    def _pitch_can(self):
        """分割（回転・傾斜）の結果があり、機械が見えているとき。書けるかどうかは窓が機械を読んで決める（書けない理由を出す）。"""
        try:
            h = self.host
            d = getattr(h, "data", None) or {}
            return bool(h.view_kind in ("indexing", "combined") and (d.get("wheel_cw") or ([],))[0]
                        and self.poller is not None and self.poller.host())
        except Exception:
            return False

    def _pitch_axis(self, tilt):
        """測った軸の番号（1 始まり）。アプリが決めた軸（種別・文字）から。"""
        from . import controllers
        ax = [(str(k), str(a).upper()[:1]) for k, a in (self.ctx.get("axes") or []) if a]
        want = "傾斜" if tilt else "回転"
        pick = next((a for k, a in ax if k == want), None) or (ax[0][1] if len(ax) == 1 else None)
        return controllers.AXES.index(pick) + 1 if pick in controllers.AXES else None

    def _pitch_record_start(self):
        """測定の開始時に、機械のピッチ誤差補正を読んで記録する（読むだけ・人の操作は増やさない）。
        機械が見えていない・軸が決まっていない・読めない時も測定は止めない（記録に理由を残し、結果の窓で伝える）。"""
        h = self.host
        h.pitch_record = None
        try:
            if self.ctx.get("skip_machine") or self.ctx.get("drive_unit") or self.ctx.get("no_machine") or self.poller is None:
                return
            host = self.poller.host()
            tilt = bool(h.is_tilt())
            axis = self._pitch_axis(tilt)
            if not host or axis is None:
                return
            from . import focas_client, pitch_apply
            from .easy_backlash_ui import _Worker
            from .settings import app_dir
            try:
                port = int(h.settings.get("focas_port", 8193))
            except (TypeError, ValueError):
                port = 8193
            factory = getattr(h, "_rz_client_factory", None) or (
                lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))

            def work():
                c = factory(h.settings)
                try:
                    c.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(h.settings),
                                       "families": dict(h.settings.get("focas_families") or {})})
                    return pitch_apply.record_now(c, axis, rotary=not tilt)
                finally:
                    try:
                        c.close()
                    except Exception:
                        pass
            try:
                self.poller.pause()
            except Exception:
                pass
            w = _Worker(work)
            self._pitch_rec_worker = w

            def done(res):
                try:
                    self.poller.resume()
                except Exception:
                    pass
                if isinstance(res, dict) and "__error__" in res:
                    res = {"ok": False, "empty": False, "old": None, "state": None, "reason": str(res["__error__"])}
                h.pitch_record = res
                self.ctx["pitch_rec_done"] = True
            w.done.connect(done)
            w.start()
        except Exception as e:                           # 測定は止めない
            h.pitch_record = {"ok": False, "empty": False, "old": None, "state": None, "reason": str(e)}

    def _pitch_open(self):
        from . import focas_client
        from .easy_pitch_ui import PitchDialog
        from .settings import app_dir
        h = self.host
        tilt = bool(h.is_tilt())
        axis = self._pitch_axis(tilt)
        if axis is None:
            QtWidgets.QMessageBox.information(self, "ピッチエラー補正", "測った軸が分かりません。機械に入れる頁で軸を決めてから、もう一度押してください。")
            return
        try:
            port = int(h.settings.get("focas_port", 8193))
        except (TypeError, ValueError):
            port = 8193
        interval, unit = h.pitch_interval_unit()
        factory = getattr(h, "_rz_client_factory", None) or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        env = dict(settings=h.settings, factory=factory, host=self.poller.host(), port=port, unit=str(self.ctx.get("unit") or ""),
                   axis=axis, rotary=not tilt, data=copy.deepcopy(h.data), interval=interval, unit_deg=unit,
                   remeasure=self._pitch_remeasure, record=getattr(h, "pitch_record", None),
                   state_then=(getattr(h, "pitch_record", None) or {}).get("state"))
        self._pitch_panel_show(PitchDialog(self, env))

    def _pitch_panel_show(self, dlg):
        """補正の窓を、別の窓にせず、結果の頁の中に入れる（2026-12-25）。閉じる＝結果の頁にもどる。"""
        self._pitch_panel_drop()
        dlg.setWindowFlags(QtCore.Qt.Widget)
        dlg.setMaximumSize(16777215, 16777215)
        self.embed.layout().addWidget(dlg, 1)
        self._pitch_panel = dlg
        dlg.finished.connect(lambda *_: QtCore.QTimer.singleShot(0, self._pitch_panel_closed))
        if self.poller is not None:
            self.poller.pause()
        dlg.show()
        self._render()

    def _pitch_panel_closed(self):
        if getattr(self, "_pitch_panel", None) is not None:
            self._pitch_panel_drop()
            if STEPS[self.i]["id"] == "finish":
                self._render()

    def _pitch_panel_drop(self):
        w, self._pitch_panel = getattr(self, "_pitch_panel", None), None
        if w is None:
            return
        try:
            self.embed.layout().removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        except RuntimeError:
            pass
        if self.poller is not None:
            self.poller.resume()

    def _pitch_remeasure(self, before, plan):
        """補正を入れたあと、同じ条件でもう一度測る（書く・送るは飛ばす）。測り直す前の結果を覚えておく（前と後を並べるため）。"""
        self.ctx["pitch_before"] = before
        self._remeasure()

    def _pitch_compare(self):
        from .easy_pitch_ui import CompareDialog
        h = self.host
        item = "傾斜角精度" if h.is_tilt() else "割出精度"
        r = (h.accuracy_spec() or {}).get(item) or {}
        limit = None if (not r or r.get("pm") or not r.get("limit")) else float(r["limit"])
        self._pitch_panel_show(CompareDialog(self, dict(settings=h.settings, before=self.ctx["pitch_before"], after=copy.deepcopy(h.data),
                                                        limit=limit, tilt=bool(h.is_tilt()))))

    # ------------------------------------------------------------ 一旦やめる・保存忘れ
    def _yesno(self, text, yes="はい", no="いいえ"):
        """確かめる（試験では、この関数を差しかえる）。"""
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("はじめてモード")
        box.setText(text)
        by = box.addButton(yes, QtWidgets.QMessageBox.AcceptRole)
        box.addButton(no, QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(box.buttons()[-1])
        box.exec()
        return box.clickedButton() is by

    def _unsaved(self):
        c = self._hctx()
        return bool(c.get("finished") and not c.get("saved") and not c.get("capturing"))

    def _unsaved_ok(self):
        """測り終えて、まだ保存していないとき、先へ進んでよいか確かめる。進んでよい（または保存済み）なら True。"""
        if not self._unsaved():
            return True
        if self._yesno("まだ保存していません。保存しないで進みますか？\n（保存しないと、アプリを閉じたときに測った値が消えます）",
                       "保存しないで進む", "もどる"):
            return True
        return False

    def _pause_options(self):
        """いまの様子に合わせた、選べるもの [(キー, 文)]。先頭がおすすめ。"""
        c = self._hctx()
        sid = STEPS[self.i]["id"]
        opts = [("continue", "つづける")]
        if c.get("capturing") and not c.get("finished"):
            opts += [("undo", "1か所もどす（測った値は残ります）"),
                     ("remeasure", "この測定をやめて、最初から測り直す"),
                     ("home", "やめてホームへ")]
        elif self._unsaved():
            opts += [("save", "保存する"), ("home", "保存しないでホームへ")]
        else:
            if self.history:
                opts.append(("back", "前の手順にもどる"))
            opts.append(("home", "この作業をやめてホームへ"))
        if sid == "machine_in" and self._wiz is not None:
            opts.insert(0, ("continue", "書き終わるまで待つ（おすすめ）"))
            opts = opts[:1] + [o for o in opts[1:] if o[0] != "continue"]
        return opts

    def _ask_pause(self, capturing, options):
        """「一旦やめる」の画面を出して、選んだキーを返す（試験では差しかえる）。"""
        dlg = PauseDialog(self, capturing, options)
        dlg.exec()
        return dlg.chosen

    def _open_pause(self):
        c = self._hctx()
        capturing = bool(c.get("capturing") and not c.get("finished"))
        key = self._ask_pause(capturing, self._pause_options())
        if key == "undo":
            try:
                self.host.easy_undo()
            except Exception as e:
                self._notice = f"もどせませんでした: {e}"
            self._refresh()
        elif key == "remeasure":
            n = (c.get("count") or (0, 0))[0]
            if self._yesno(f"測った {n} か所は消えます。最初から測り直しますか？", "消して測り直す", "やめる"):
                self._cancel_capture()
                self.history.append(self.i)
                self._enter(INDEX["prog_select"])
        elif key == "home":
            if capturing:
                n = (c.get("count") or (0, 0))[0]
                if not self._yesno(f"測った {n} か所は消えます。やめてホームへ行きますか？", "消してホームへ", "やめる"):
                    return
                self._cancel_capture()
                self._go_home(force=True)
            else:
                self._go_home()
        elif key == "back":
            self._back()
        elif key == "save":
            self._save()

    def _update_alarm_button(self):
        """どの手順にも出る「アラーム」。出ているときは赤く件数。読めていないときは、出ているともいないとも言わない。"""
        alarms = (self.st or {}).get("alarms")
        if alarms:
            from . import easy_machine_in
            from . import alarm_watch
            alarms = easy_machine_in.split_alarms(alarm_watch.normalize(alarms), self._alarm_settings(), self._ignore_unit())[0]
        here = STEPS[self.i]["id"] == "alarm_look"
        self.b_alarm.setVisible(not here)
        self.b_motor_help.setVisible(STEPS[self.i]["kind"] != "run")      # 測っている間は隠す（下の行が 1024 に収まらなくなる。モーターの話は測る前に読む）
        if alarms:
            self.b_alarm.setText(f"▲ アラーム {len(alarms)} 件")
            self.b_alarm.setStyleSheet("QPushButton{background:#FDE8E6;color:#B02A20;font-size:14px;font-weight:900;border:2px solid #D43A2F;border-radius:10px;padding:8px 11px;}")
        else:
            self.b_alarm.setText("アラーム")
            self.b_alarm.setStyleSheet(easy_look.quiet_button())

    def _open_words(self, ids):
        WordsDialog(self, ids).exec()

    def _cancel_capture(self):
        try:
            self.host.easy_cancel()
        except Exception as e:
            self._notice = f"中止できませんでした: {e}"

    # ---------------------------------------------------------------- PC の LAN の口に住所を入れる
    def _lan_show(self, offline):
        """機械が見えないまま待っているとき: 直す口があれば、ボタンを出す（調べるのは15秒に1回・裏で）。"""
        import time as _t
        lan = self._lan
        if not offline:
            self.b_lan.setVisible(False)
            return
        if not lan["busy"] and _t.time() - lan["at"] > 15:
            lan["busy"], lan["at"] = True, _t.time()
            settings = dict(getattr(self.host, "settings", {}) or {})
            run = getattr(self, "_lan_run", None)

            def work():
                from . import lan_setup
                try:
                    res = {"fix": lan_setup.suggest(settings, run)}
                except Exception:
                    res = {"fix": None}
                self._lan_sig.done.emit(res)
            threading.Thread(target=work, daemon=True).start()
        fix = lan["fix"]
        self.b_lan.setVisible(bool(fix) and not lan["busy"])
        if fix:
            self.b_lan.setText(f"このPCの LAN の口に、機械と話せる住所を入れる\n（{fix['alias']} に {fix['ip']}）")
            self.b_lan.setToolTip(fix["why"] + "\nPC の設定を変えます（機械には何もしません）。")

    def _lan_done(self, res):
        if "prep" in res:
            self._prep_busy = False
            r = res["prep"]
            self._notice = r["text"]
            self._notice_ok = r["text"] if r["state"] != "blocked" else None
            op_log.log("自動", "プログラム用意: " + r["text"])
            self._render()
            return
        lan = self._lan
        lan["busy"] = False
        if "applied" in res:
            ok, msg = res["applied"]
            lan["fix"] = None if ok else lan["fix"]
            lan["at"] = 0.0
            self._notice = msg
            self._notice_ok = msg if ok else None          # うまくいった知らせは緑で出す
            self._render()
            return
        lan["fix"] = res.get("fix")

    def _lan_apply(self):
        lan = self._lan
        fix = lan["fix"]
        if not fix or lan["busy"]:
            return
        lan["busy"] = True
        self.b_lan.setVisible(False)
        run = getattr(self, "_lan_run", None)

        def work():
            from . import lan_setup
            try:
                res = lan_setup.set_static(fix, run)
            except Exception as e:
                res = (False, f"住所を入れられませんでした: {e}")
            self._lan_sig.done.emit({"applied": res})
        threading.Thread(target=work, daemon=True).start()

    def _manual_done(self):
        self.manual = True
        if STEPS[self.i].get("detect") == "online":     # 機械につながらないまま進む。以降の機械の手順は、人の「やりました」で進める
            self.ctx["offline_go"] = True
        self._refresh()

    # ------------------------------------------------------------ 画面
    def _clear_extra(self):
        while self.extra.count():
            it = self.extra.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif it.layout() is not None:
                lay = it.layout()
                while lay.count():
                    x = lay.takeAt(0)
                    xw = x.widget()
                    if xw is not None:
                        xw.setParent(None)
                        xw.deleteLater()

    def _render(self):
        """手順が変わったとき: 文・ボタン・入力欄を作り直す。"""
        s = STEPS[self.i]
        if s["id"] != "finish" and getattr(self, "_pitch_panel", None) is not None:
            self._pitch_panel_drop()
        if s["id"] != "machine_in" and self._wiz is not None and not self._close_wizard():
            self.i = INDEX["machine_in"]            # 書いている最中にやめない、と答えたとき
            s = STEPS[self.i]
        c = self._all_ctx()
        self.lbl_who.setText(easy_flow.WHO.get("auto" if s["kind"] == "run" else s["kind"], "PC で")
                             if s["kind"] != "info" else "")
        self.lbl_who.setVisible(s["kind"] not in ("info", "choose", "cond"))
        if s["kind"] == "machine":
            self.lbl_who.setStyleSheet("background:#FFFFFF; color:#0F2466;")
        else:
            self.lbl_who.setStyleSheet("background:#E3ECFF; color:#1F3F96;")
        self._clear_extra()
        self._extra_widgets = {}
        title, lines = s["title"], list(s["lines"])
        sid = s["id"]
        if sid == "prog_select":
            progs = c.get("programs") or ()
            if progs:
                title = f"{flow_guide._o(progs[:1])} を呼び出す"
        if sid == "result":
            ng, spec = c.get("ng", 0), c.get("has_spec", False)
            lines = ([f"規格を超えた項目が {ng} 件あります（前の画面で見られます）。このまま保存することも、もどって測り直すこともできます。"] if ng else
                     ["全項目、規格内（合格）です。"] if spec else
                     ["この型式のフルは規格がありません（実測値）。値を確かめてから、保存してください。"] if c.get("spec_none") else
                     ["規格が未登録です。値を確かめてから、保存してください。"])
        if c.get("drive_unit") and sid in ("start1", "start2"):
            # 駆動装置: 起動するのは駆動装置の制御装置。手順は、まだ聞いていない（2026-12-12。知ったら入れる）
            lines = ["駆動装置の制御装置で、テーブルを回し始めます（社内の号機の緑のボタンではありません）。",
                     "駆動装置の操作は、駆動装置の取扱説明書のとおりに行ってください。"]
        if sid in ("start1", "start2"):                      # ブレーキ付き・バッテリーレスは、動かす前にもう一度（壊れる注意）
            try:
                from . import cautions
                w = self._wiz
                if w is not None and type(w).__name__ == "MachineInPanel":
                    sel = list(w.products or [])              # 伝票番号から決まった製品（はじめてモード）
                elif getattr(self, "_last_products", None):
                    sel = list(self._last_products)
                else:
                    sel = [f for f in getattr(self.host, "_files", []) if f.get("chk") is not None and f["chk"].isChecked()]
                ks = [x["key"] for x in cautions.cautions_for(sel, "drive" if c.get("drive_unit") else "product")]
                if "brake" in ks:
                    lines = list(lines) + ["⛔ ブレーキ付きのモーターです。解除用の線をつなぎ合わせてあるか、確かめてから押してください（つないでいないまま回すと壊れます。古い制御装置ではブレーキを外せません）。"]
                if "bl" in ks:
                    lines = list(lines) + ["⛔ バッテリーレスのモーターです。バッテリーレス対応の号機につないでいるか、確かめてから押してください（非対応の号機ではモーターが壊れます）。"]
            except Exception:                                # noqa: BLE001
                pass
        if sid == "jog_origin":
            title, lines = easy_flow.origin_lines(self.ctx.get("axes") or (), self.ctx.get("ref_axes"))
        if sid == "axis_on":
            on_axes = self._axis_on_axes()
            title, lines = easy_flow.detach_lines(on_axes)
            # 操作盤のスイッチ（PMC）を読めた機械では、いまの取り外しの様子を出す（読めない機械は写真のまま）
            got = easy_flow.detach_status_line(on_axes, (self.st or {}).get("detached"))
            if got:
                lines = list(lines) + [got]
            other = self._axis_gate_other()
            if other:                                       # 2軸テーブル: 測らない軸は有効にしない（2026-12-05 写真で見つかった）
                lines = list(lines) + ["2軸テーブル: 測らない " + "・".join(f"{a}軸" for a in other)
                                       + " は、取り外しのままにします（有効にしません）。傾斜と回転を取り違えて動かすとケガをします。"]
        if sid == "axis_off":
            other, used = self._axis_gate_other(), self._axis_gate_used()
            if other:
                title = "・".join(f"{a}軸" for a in other) + "を「取り外し」にする"
                lines = ["操作盤の「軸取り外し」の列の " + "・".join(f"「{a}軸」" for a in other) + " のスイッチを、取り外しの向きにします。",
                         "測る " + "・".join(f"{a}軸" for a in used) + " は、有効のままにします。傾斜と回転を取り違えて動かすとケガをします。"]
                det = (self.st or {}).get("detached")
                if det is None:
                    lines.append("機械から読めません。目で確かめてから押してください（起動の前に、もう一度確かめます）。")
                else:
                    left = [a for a in other if a not in det]
                    lines.append("機械から読んだ結果: " + ("・".join(f"{a}軸" for a in left) + " は、まだ有効です。" if left
                                                          else "取り外しになりました。"))
        if sid in ("start1", "start2"):                                    # 原点のアラーム（DS0300）が出たまま起動する時: 動かないときの理由を出す（窓・確認は足さない）
            if any(str(a.get("code") or "").upper() == "DS0300" for a in ((self.st or {}).get("alarms") or []) if isinstance(a, dict)):
                lines = list(lines) + ["いま機械に DS0300（APC アラーム: 原点復帰が要る）が出ています。出たまま起動して動くかは、まだ確かめていません。"
                                       "動かないときは、操作盤で原点復帰をしてからもう一度起動ボタンを押してください。"]
        if sid == "ws_record" and "フル" in str(c.get("kind") or ""):
            try:
                worm = "worm_cw" in self.host.current_measure_order()
            except Exception:
                worm = True
            lines = list(lines) + ["フルクロ: 内挿が割り切れないときは、ホイールだけの値の大きい方を書きます。割り切れるときは、同じ向きのホイールとウォームを足した値の大きい方を書きます。"
                                   if worm else "フルクロ: ホイールの値の大きい方を書きます（このスケールは、ウォームを測りません）。"]
        if sid == "rn_run" and self.ctx.get("offline_carto"):
            lines = list(easy_flow.RN_RUN_OFFLINE)
        if sid == "ws_record" and self.ctx.get("meter") == "carto":
            lines = ["CARTO の結果を「ロード」でこのアプリに読み込んで、出た精度を品質規格とチェックシートに書きます。",
                     "分割: 正と逆があるときは、大きい方を書きます。再現性: 出た再現精度の値を書きます。"]
        if sid == "ws_after" and self.ctx.get("meter") == "carto":
            lines = ["フルクロでも測るときは、パラメータをフルクロに変えて、同じように通し測定をします。",
                     "K32 組立の値（上面振れ・穴振れ・真直度・0°／180°／90°／-90°の平行）をチェックシートに書き写します。",
                     "高さ・センターハイト・通りの差を測ります" + ("（センターハイトは、下のボタンで案内します）。" if c.get("tilt") else "。"),
                     "全部が規格の中か確かめ、検査表の Excel に入れて品質規格に書き写します。片付けは、制御装置と PC の電源を切ってから、XR20-W・治具・レーザーを外します。"]
        if sid == "ws_after" and not c.get("tilt"):      # 回転: センターハイト（傾斜90°・-90°。原本17〜19）は傾斜の手順なので出さない。転記する平行も、傾斜の90°・-90°は書かない
            lines = [x.replace("（傾斜 90°・-90° は、表示器の値で合わせる）。下のボタンで、社内の作業標準の手順どおりに案内します。", "。")
                      .replace("高さ（0°の平均）・センターハイト・通りの差を測ります", "高さ（0°の平均）・通りの差を測ります")
                      .replace("高さ・センターハイト・通りの差を測ります", "高さ・通りの差を測ります")
                      .replace("（上面振れ・穴振れ・真直度・0°／180°／90°／-90° の平行）", "（上面振れ・穴振れ・真直度・平行）")
                      .replace("（上面振れ・穴振れ・真直度・0°／180°／90°／-90°の平行）", "（上面振れ・穴振れ・真直度・平行）") for x in lines]
        if sid == "view_result":
            ng, spec = c.get("view_ng", 0), c.get("view_spec", False)
            title = "規格を超えた項目があります" if ng else ("全項目、規格内（合格）です" if spec else "結果")
            lines = ([f"規格を超えた項目は {ng} 件です。"] + ["通常の画面で、くわしく見られます。"]) if ng else []
        if sid == "finish":
            path = c.get("saved_path") or ""
            lines = ["保存しました。"]
            if path:
                import ntpath              # Windows の道（\\ 区切り）を、どの OS で動かしても同じに分ける
                folder = ntpath.basename(ntpath.dirname(path)) or ntpath.dirname(path)
                lines = [f"保存先: {folder} フォルダ（{ntpath.basename(path)}）"]
            if c.get("next_mode"):
                lines.append(f"つぎは「{c['next_mode']}」です。")
        if sid == "rz_plan":
            plan = self._rz_plan() or {}
            lines = []                                    # 予定の一行は、下の札の中に出す（二重にしない）
            title = "つづけて測ります"
        if sid == "finish" and self.rz is not None:
            title, lines2, _b = self._rz_finish_lines()
            if lines2:
                lines = (lines[:1] if c.get("saved_path") else []) + lines2
        self._rz_band(sid)
        easy_steps_store.set_model(self._model_text())                   # 型式別の版（いまの型式が当たれば、その写真・文に入れ替える）
        ov = easy_steps_store.overrides(sid, self.step_rows.get(sid))
        if sid in easy_steps_store.TEMPLATED and (ov["title"] or ov["lines"]):      # 差し込み式: 直した文の {軸} などを、いまの値に置き換える
            try:
                vals = self._step_marks(sid, c)
                ov = dict(ov, title=easy_steps_store.fill(ov["title"], vals) if ov["title"] else None,
                          lines=[easy_steps_store.fill(x, vals) for x in ov["lines"]] if ov["lines"] else None)
            except Exception:
                ov = dict(ov, title=None, lines=None)                 # 値が決まらないときは、アプリの文のまま
        if ov["title"]:
            title = ov["title"]
        if ov["lines"]:
            lines = list(ov["lines"])
        if sid == "placement" and c.get("vertical_remembered"):          # 覚えがあるときだけ「先に選んである」と言う
            lines = list(lines) + ["前に同じ型式で選んだ答えが、先に選んであります。"]
        lines = list(lines) + list(ov["extra"])
        self.lbl_no.setText(easy_step_numbers.label(sid))
        self.lbl_no.setVisible(sid != "home")
        self._place_no()
        self.lbl_title.setText(title)
        self.lbl_lines.setText(self._saved_band(c, lines) if sid == "finish" else "\n".join(lines))
        self.lbl_lines.setVisible(bool(lines))
        why = ov["why"] or s.get("why") or ""
        if self.ctx.get("meter") == "carto" and sid in ("ws_record", "ws_after"):      # 分割測定機向けの理由を出さない
            why = ("品質規格とチェックシートは、出荷の記録です。PC の保存とは別に、決まった用紙に残します。" if sid == "ws_record"
                   else "出荷までに要る検査を、抜けなく済ませるためです。")
        if sid == "ws_after" and self.ctx.get("meter") != "carto" and not c.get("tilt") and not ov["why"]:
            why = "社内の作業標準で、測定のあとも分割測定機と表示器はつないだままにすると決まっています。"
        self.lbl_why.setText(("なぜ: " + why) if why else "")
        self.lbl_why.setVisible(bool(why))
        if sid == "machine_in":
            self._open_wizard_inside()
        elif sid == "rz_plan":
            self._build_rz_plan()
        elif sid == "rz_return":
            self._build_rz_return()
        elif sid == "choose":
            self._build_choose()
        elif sid == "cond_check":
            self._build_cond_check()
        elif sid == "placement":
            self._build_placement()
        elif sid == "cond_kind":
            self._build_cond_kind()
        elif sid in ("cond_div", "cond_rep"):
            self._build_cond_fields(sid)
        elif sid == "cond_reg":
            self._build_cond_reg()
        elif sid == "cond_done":
            if self.ctx.get("cond_once_flow"):
                self.ctx["cond_once"] = self._model_text()
                self._tell_now_cond_once()                       # 上の帯の「条件」も「手で入れた（登録なし）」にする
                lines = ["今回だけ、この値で測ります。", "登録はしていません（次に同じ型式を測るときは、また聞きます）。"]
            else:
                lines = list(self.ctx.get("cond_msgs") or []) + ["次から、この型式を入れると自動で入ります。"]
            self.lbl_lines.setText("\n".join(lines))
        elif sid == "ws_backlash" and self._bl_machine_path() and (self.st or {}).get("online"):
            # 社内の号機を FOCAS でつないでいる: 人に手で 0 にさせない。PC が今の値を控えて記録し、承認のうえ 0 を書き、読み戻す
            self.lbl_lines.setText("\n".join([
                "PC が機械から、測る軸の 1851・1852（バックラッシ補正量）を読んでいます。",
                "0 でないときは、下の橙色のボタンで開く窓で今の値を控えてから 0 を書きます。元の値は、終わりの頁の「機械を元に戻す…」で戻せます。"]))
            if c.get("ws_done"):
                self._small_note("傾斜の取り付けは、社内の作業標準「クレードルタイプ傾斜作業手順」で、分割のときに済んでいます。ここでは、バックラッシ補正の確認だけです。")
            self._extra_widgets["act"] = self._act_button("バックラッシ補正を 0 にする（今の値を控えてから書きます）", lambda: self._bl_open("zero"))   # 0 のときは押せなくする（下の更新で）
        elif sid.startswith("ws_") and sid not in ("ws_backlash", "ws_record", "ws_after"):
            self._small_note("社内の作業標準「クレードルタイプ傾斜作業手順」より。" + ("" if c.get("tilt") else "（縦置きの回転も同じ手順です）"))
            hb = QtWidgets.QPushButton("取り付けはもう済んでいる（ここから先の準備を飛ばす）")
            hb.setObjectName("sub")
            hb.setCursor(QtCore.Qt.PointingHandCursor)
            hb.clicked.connect(lambda _c=False: self._ws_skip())
            self.extra.addWidget(hb)
            self._extra_widgets["ws_skip"] = hb
        elif sid == "params_manual":
            self._extra_widgets["act"] = self._act_button("打つ値の一覧を見る…", self._param_list)
            self._small_note("機械の操作は、まだ実機で確かめていません。")
        elif sid == "prog_manual":
            self._small_note("機械の操作は、まだ実機で確かめていません。")
        elif sid == "axis_on":
            hb = QtWidgets.QPushButton("手で軸を動かしたいとき（ふだんは要りません）…")
            hb.setObjectName("sub")
            hb.setCursor(QtCore.Qt.PointingHandCursor)
            hb.clicked.connect(lambda _c=False: self._open_words(("hand_move",)))
            self.extra.addWidget(hb)
            self._extra_widgets["hand_move"] = hb
        elif sid == "finish":
            if c.get("saved_path"):
                el = ElideLabel(c["saved_path"])
                el.setStyleSheet("color:#5A6876; font-size:12px;")
                self.extra.addWidget(el)
                self._extra_widgets["path"] = el
            self._finish_register()
            self._finish_sent_cleanup()
            sent_b = self._extra_widgets.get("sent_cleanup")
            if sent_b is not None:                           # 下の「やりたい時だけ」の段へ移す
                self.extra.removeWidget(sent_b)
                note = getattr(sent_b, "_note_label", None)
                if note is not None:
                    self.extra.removeWidget(note)
                    note.setText(f"「{sent_b.text()}」は、{note.text()}")
            rep = self._repeat_mode()
            other = self._other_axis_kind()
            self._plan_table(c, rep, other)                  # 測るものの表（済み・次はこれ・まだ）。案6
            head = QtWidgets.QLabel("やりたい時だけ押します")
            head.setStyleSheet("font-size:13px; font-weight:700; color:#475569; padding-top:6px;")
            self.extra.addWidget(head)
            small = easy_look.FlowRow(6)                     # 印刷・PDF・もう一度・元に戻す: 表の下に小さく並べる（入りきらなければ折り返す）

            def _small(btn):
                btn.setObjectName("sub")
                btn.setStyleSheet(easy_look.SMALL_CSS)
                btn.setCursor(QtCore.Qt.PointingHandCursor)
                btn.setMinimumWidth(0)
                small.addWidget(btn)
                return btn
            if sent_b is not None:
                _small(sent_b)
            for text, slot, tip in (("同じ条件でもう一度測る", self._remeasure_asked, "書く・送るは飛ばします"),
                                    ("印刷", self._print, ""), ("PDF", self._pdf, "")):
                b = _small(QtWidgets.QPushButton(text))
                b.setToolTip(tip)
                b.clicked.connect(lambda _c=False, f=slot: f())
            if hasattr(self.host, "show_restore_machine") and not c.get("skip_machine"):    # 測り終えたら、書いたパラメータを書く前の値に戻す（2026-12-12 利用者）
                rb = _small(QtWidgets.QPushButton("機械を元に戻す…"))
                rb.setToolTip("機械に書いたパラメータを、書く前の控えの値に戻します。一覧を見て確かめてから戻します。")
                rb.clicked.connect(lambda _c=False: self.host.show_restore_machine())
                self._extra_widgets["restore"] = rb
            if c.get("saved_path"):
                _small(QtWidgets.QPushButton("保存した場所を開く")).clicked.connect(lambda _c=False: self._open_folder())
            if c.get("skip_machine") and not c.get("drive_unit"):   # 「そのほか（客先の制御装置）」: 社内で書かないので、補正は表にして印刷して渡す（2026-12-14 ゆうさん）
                pb = _small(QtWidgets.QPushButton("客先に渡すピッチ補正表を印刷…"))
                pb.clicked.connect(lambda _c=False: self.host.show_pitch_correction())
                pb.setToolTip("ピッチエラー補正の窓が開きます。「補正パラメータ生成」で FANUC／三菱を選び「客先に渡す表を印刷」を押します")
            if not c.get("skip_machine") and not c.get("drive_unit") and self._pitch_can():        # つなぐ道: 補正を機械に入れて測り直す（2026-12-25 ゆうさん）
                pb = _small(QtWidgets.QPushButton("ピッチエラー補正を機械に入れて測り直す…"))
                pb.clicked.connect(lambda _c=False: self._pitch_open())
                pb.setToolTip("測った結果から補正を作り、機械へ入れて（控えを取り、読み戻します）、同じ条件で測り直します")
            if self.ctx.get("pitch_before") and self._pitch_can():
                _small(QtWidgets.QPushButton("補正の前と後を並べて見る…")).clicked.connect(lambda _c=False: self._pitch_compare())
            self.extra.addLayout(small)
            if sent_b is not None and getattr(sent_b, "_note_label", None) is not None:
                self.extra.addWidget(sent_b._note_label)
            if c.get("skip_machine") and c.get("manual_orig"):       # 手で 0 にした補正は、測り終えたら元の値に打ち直す（2026-12-14）
                self._small_note("機械で 0 にした補正を、元の値に打ち直してください: "
                                 + "　".join(f"N{int(n):05d}＝{v}" for n, v in sorted(c["manual_orig"].items())))
            if c.get("skip_machine") and not c.get("drive_unit"):   # 「そのほか（客先の制御装置）」: 社内で書かないので、補正は表にして印刷して渡す（2026-12-14 ゆうさん）
                pb = self._act_button("客先に渡すピッチ補正表を印刷…", lambda: self.host.show_pitch_correction())
                pb.setObjectName("fallback")
                pb.setToolTip("ピッチエラー補正の窓が開きます。「補正パラメータ生成」で FANUC／三菱を選び「客先に渡す表を印刷」を押します")
            if not c.get("skip_machine") and not c.get("drive_unit") and self._pitch_can():        # つなぐ道: 補正を機械に入れて測り直す（2026-12-25 ゆうさん）
                pb = self._act_button("ピッチエラー補正を機械に入れて測り直す…", self._pitch_open)
                pb.setObjectName("fallback")
                pb.setToolTip("測った結果から補正を作り、機械へ入れて（控えを取り、読み戻します）、同じ条件で測り直します")
            if self.ctx.get("pitch_before") and self._pitch_can():
                cb = self._act_button("補正の前と後を並べて見る…", self._pitch_compare)
                cb.setObjectName("fallback")
            if self._rz_center_pending():
                self._act_button("つづけてセンタハイトを測る（セミクロのまま）", self._rz_go_center)
            elif self.rz is not None and self.rz.is_last and not self.ctx.get("rz_return_mode"):
                if self._rz_two_ctrl():
                    nb = self._act_button("つぎの1台へ（次の号機へ移る）", self._rz_next_unit)
                    try:                                              # 説明の1行は吹き出しに（縦を詰める。150% の画面で収めるため）
                        nb.setToolTip("測定機とLANを次の号機へ移します。次の1台も、その号機に書く・送るところから始めます。")
                    except Exception:
                        pass
                else:
                    self._act_button("つぎの1台へ（載せ替え）", self._rz_next_unit)
        elif sid == "fields":
            self.lbl_lines.setVisible(False)            # 型式と測り方は左の箱に出ている。ここで重ねて言うと、温度の欄が札の下にはみ出す（会社PCで20）
            if self.ctx.get("meter") != "carto":        # 分割測定機の測定条件（点数・O7900）は、レニショーでは使わない
                self._build_plan_diff()
            self._build_fields()
        elif sid == "open_past":
            self._extra_widgets["act"] = self._act_button("結果をさがす…", self._open_past)
        elif sid == "ch_state":
            now = self.ctx.get("ch_state") or "full"
            for key, text in ((("keep", "いまセミクロのまま、セミの傾斜分割の結果で測る"),) if c.get("rz_center_back") else ()) + (("full", "いまフルクロで、傾斜分割を測り終えたところ"), ("semi", "いまセミクロ（フルクロに切り替える）"),
                              ("off", "後日・電源を切ったあと（フルクロの設定は残っている）")):
                self._act_button(("✓ " if now == key else "") + text, lambda k=key: self._pick_center_state(k))
        elif sid == "ch_run":
            self._extra_widgets["act"] = self._act_button("結果を選んで、動かして測る…", self._open_center)
        elif sid == "ws_after" and c.get("tilt") and self.flow == "measure":
            self._act_button("このままセンタハイトを測る（しくみから案内）…", self._go_center)
        elif sid == "meter":
            now = self.ctx.get("meter") or "nd287"
            self._act_button(("✓ " if now == "nd287" else "") + "分割測定機（ND287）で測る", lambda: self._pick_meter("nd287"))
            self._act_button(("✓ " if now == "carto" else "") + "レニショーで測る・パラメータは入っている",
                             lambda: self._pick_meter("carto", params_in=True))
            self._act_button("レニショーで測る・パラメータをこれから入れる", lambda: self._pick_meter("carto"))
        elif sid == "rn_run":
            self._extra_widgets["act"] = self._act_button("CARTO の通し測定を開く…", self._open_carto_run)
        elif sid == "rn_done":
            self._extra_widgets["act"] = self._act_button("結果ファイル（RTA）を読み込む…", self._load_rta)
        elif sid == "output":
            self._act_button("印刷する", self._print)
            self._act_button("PDFにする", self._pdf)
        elif sid == "alarm_look":
            self._build_alarm()
        elif sid == "result":
            self._build_suffix()
            b = self._act_button("保存する", self._save)
            self._extra_widgets["act"] = b
            QtCore.QTimer.singleShot(0, lambda bb=b: self._show_button(bb))      # 「保存する」が下に隠れて、止まって見えないように
        elif sid == "measuring":
            self._meas_online = False
            self._show_wide("measure")
        elif sid in ("summary", "view_result"):
            self._show_wide("summary")
        if sid == "ws_after":
            self._build_after_items(lines, why)
        left = [x for x in ov["extra"] if x not in self.lbl_lines.text()]
        if left and sid != "fields":                         # 上の分岐で文を作り直した手順にも、足したひとことを出す
            br = "<br>" if self.lbl_lines.text().startswith("<table") else "\n"
            self.lbl_lines.setText((self.lbl_lines.text() + br + br.join(left)).strip())
            self.lbl_lines.setVisible(True)
        self._add_step_photos(sid, ov)
        self._refresh()

    # ------------------------------------------------------------ 横いっぱいの画面（測っています／こういう結果でした）
    def _show_wide(self, which):
        """本物のグラフの画面を用意する（はじめて要るときに作る。作れなければ、今までの絵と文のまま＝止まらない）。"""
        try:
            from . import easy_measure_ui as MU
            if which == "measure" and self.v_measure is None:
                self.v_measure = MU.MeasureView(self.wide)
                self.wide_lay.addWidget(self.v_measure)
            if which == "summary" and self.v_summary is None:
                self.v_summary = MU.SummaryView(self.wide)
                self.v_summary.card_requested.connect(lambda cid: self._open_words((cid,)))
                self.v_summary.read_requested.connect(self._read_result)
                self.v_summary.remeasure_requested.connect(self._remeasure_asked)
                self.v_summary.correction_requested.connect(self._apply_correction)
                self.v_summary.corrected_requested.connect(self._set_corrected)
                self.wide_lay.addWidget(self.v_summary)
        except Exception as e:
            self._notice = f"グラフの画面を出せませんでした: {e}"
            return
        if self.v_measure is not None:
            self.v_measure.setVisible(which == "measure")
        if self.v_summary is not None:
            self.v_summary.setVisible(which == "summary")

    def _wide_on(self, sid):
        if sid == "measuring":
            return self.v_measure is not None
        if sid in ("summary", "view_result"):
            return self.v_summary is not None
        return False

    def _remeasure_asked(self):
        """結果の画面の「もう一度測る」。測った値は消えるので、確かめる。"""
        if self._unsaved() and not self._yesno("いま測った値は保存されていません。消して、もう一度測りますか？", "消して測り直す", "やめる"):
            return
        self._remeasure()

    @staticmethod
    def _mode_for_kinds(mode, kinds):
        """製品の種別が傾斜だけ（回転だけ）なら、測り方の「回転／傾斜」をそれに合わせる。2軸・分からないときはそのまま。"""
        ks = {k for k in (kinds or []) if k in ("回転", "傾斜")}
        mode = str(mode or "")
        if ks == {"傾斜"}:
            return mode.replace("回転", "傾斜")
        if ks == {"回転"}:
            return mode.replace("傾斜", "回転")
        return mode

    def _wiz_product(self):
        """機械に入れる画面の途中で、伝票番号から決まった (型式, [種別…])。無ければ ("", [])。"""
        w = self._wiz
        if w is None or type(w).__name__ != "MachineInPanel":
            return "", []
        try:
            if getattr(w, "measure_tilt", None) is not None and w.two_axis():
                return w._model(), ["傾斜" if w.measure_tilt else "回転"]      # 2軸: 今回測る方
            return w._model(), [str(p.get("kind") or "") for p in (w.products or [])]
        except Exception:
            return "", []

    def _wiz_page_changed(self):
        """機械に入れる画面の頁が変わった: 見張りは止まっているので、ここで上の帯だけ合わせる。"""
        try:
            w = self._wiz
            self._set_bar()
            if getattr(w, "page", "") == "drive":            # 号機を使わない頁: 「飛ばす」は出さない（写真の見直し E4）
                self.b_skip.setVisible(False)
        except Exception:
            pass
        try:
            self._update_status(self._all_ctx(), self.st)
        except Exception:
            pass

    def _mode_undecided(self, c, wiz_model):
        """測り方がまだ決まっていないか: 製品が決まっていない／2軸の製品で、どちらを測るかまだ選んでいない。"""
        if not (wiz_model or str((c or {}).get("model") or "").strip()):
            return True
        w = self._wiz
        if w is not None and type(w).__name__ == "MachineInPanel":
            try:
                if not w.products and not getattr(w, "_no_data", False) and not w._model():
                    return True
                if w.products and w.two_axis() and getattr(w, "measure_tilt", None) is None:
                    return True
            except Exception:
                pass
        return False

    def _machine_note(self):
        """機械の札に、つながり具合の代わりに出す文。無ければ ""。"""
        w = self._wiz
        if w is not None and type(w).__name__ == "MachineInPanel":
            try:
                if w.page == "drive" or (w.products and w._drive_kind()):
                    return "使いません（駆動装置で測ります）"
            except Exception:
                pass
        try:
            c_ = self._all_ctx()
            if c_.get("drive_unit"):
                return "使いません（駆動装置で測ります）"
            if c_.get("skip_machine"):
                return "つなぎません（機械にはもう入っています）"
        except Exception:
            pass
        try:
            from . import practice
            if practice.active():
                return "練習用（つなぎません）"
        except Exception:
            pass
        return ""

    def _update_status(self, c, st):
        """上の「いまの様子」の帯。変わったときだけ作り直す。"""
        model, kinds = self._wiz_product()          # 機械に入れる途中: 測定の画面の入力欄はまだ空でも、決まった製品を出す（2026-12-05 洗い出し）
        if model and not str((c or {}).get("model") or "").strip():
            c = dict(c or {}, model=model)
        if kinds:
            c = dict(c or {}, mode=self._mode_for_kinds((c or {}).get("mode"), kinds))
        elif self.flow == "measure" and self.ctx.get("model_seen") is False and not model:
            # 測り始めたばかり: 主画面に残っている前回の製品・測り方を「今回」と出さない（洗い出し B1）
            c = dict(c or {}, prev_model=(c or {}).get("model") or "", model="", serial="", mode="", kind="")
        if self.flow == "measure" and self._mode_undecided(c, model):
            c = dict(c or {}, mode_wait=True)
        ctx = self.ctx
        if self._wiz is not None and self.poller is not None and getattr(getattr(self.poller, "_paused", None), "is_set", lambda: False)():
            ctx = dict(ctx, machine_paused=True)             # 機械に入れる画面が自分でつなぐ間
            try:
                _rd = getattr(self._wiz, "rd", None)
                if _rd and _rd.get("ok"):
                    ctx["machine_wiz_connected"] = True     # その画面が機械を読めた: 「この画面でつなぎます」のままにしない
            except Exception:
                pass
        note = self._machine_note()
        if note:
            ctx = dict(ctx, machine_note=note)
        try:
            chips = easy_live.status_chips(c, st, ctx)
            if self.flow == "center":
                chips = []                      # 前の製品・測り方を出さない（センタハイトは結果を選んでから）
        except Exception:
            chips = []
        if self._wiz is not None:
            prod = next((t for h_, t, tone_ in chips if h_ == "製品" and tone_ == "plain"), "")
            try:
                if getattr(self._wiz, "shown_product", None) != prod:
                    self._wiz.shown_product = prod           # 左の「ここまでに決まったこと」も同じ物を出す
                    look = getattr(self._wiz, "_apply_look", None)
                    if look is not None:
                        look()
            except Exception:
                pass
        key = repr(chips)
        if key == self._status_key:
            return
        self._status_key = key
        self.status.setVisible(bool(chips) or not self.lbl_rz.isHidden())          # 出すものが無いときは、白い帯だけを残さない
        for lay in (self.status_lay, self.status_lay2):
            while lay.count():
                it = lay.takeAt(0)
                wd = it.widget()
                if wd is not None:
                    if wd in (self.lbl_rz_head, self.lbl_rz):      # 「つづけて」の札は使い回す
                        continue
                    wd.setParent(None)
                    wd.deleteLater()
        tones = {"ok": ("#E3F4EA", "#16864C"), "stop": ("#FBE9E7", "#C8362B"), "wait": ("#FFF3CF", "#7A5200"), "plain": ("#FFFFFF", "#17212B")}
        pairs = []                                   # (見出し, 中身) の組。字は縮めない（見出し13px・中身14px）。入らなければ2段に折る（2026-12-24 設計）
        for head, text, tone in chips:
            h = QtWidgets.QLabel(head)
            h.setObjectName("chiphead")
            bg, fg = tones.get(tone, tones["plain"])
            if head in self.CHIP_CLICK:                  # 案1: 札を押すと、出どころと変え方が出る
                short = text.replace("（フル・スケール付き）", "（フル）").replace("（セミ・モーター）", "（セミ）")      # 上の帯は1段に収める（全部の名前は吹き出しと、押すと出る窓に）
                v = QtWidgets.QPushButton(short)
                v.setObjectName("chip")
                v.setCursor(QtCore.Qt.PointingHandCursor)
                v.setFlat(True)
                v.setToolTip((text + "\n" if short != text else "") + "押すと、この値がどこで決まったかと、変え方が出ます")
                v.setAccessibleName(f"札:{head}")
                v.clicked.connect(lambda _c=False, hd=head, tx=text: self._chip_clicked(hd, tx))
            else:
                v = QtWidgets.QLabel(text)
                v.setObjectName("chip")
                v.setToolTip(text)
            v.setStyleSheet(f"background:{bg}; color:{fg};")
            v.setProperty("is_alarm", head == "アラーム")
            pairs.append((h, v))
        self._chip_pairs = pairs
        self._pack_chips()

    def _pack_chips(self):
        """札を1段に並べ、入りきらなければ2段にする。アラーム（赤）は1段目の右端に必ず出す。"""
        pairs = list(getattr(self, "_chip_pairs", None) or [])
        rz = getattr(self, "lbl_rz", None)
        if rz is not None and not rz.isHidden():
            pairs.append((self.lbl_rz_head, rz))
        if not pairs:
            return
        l1, l2 = self.status_lay, self.status_lay2
        for lay in (l1, l2):
            while lay.count():
                lay.takeAt(0)
        m = l1.contentsMargins()
        avail = (self.status.width() if self.status.width() > 200 else max(300, self.width() - 24)) - m.left() - m.right() - 24      # 帯そのものの左右の余白（12+12）
        for h, v in pairs:                                 # 帯の字と余白を当ててから幅を測る（当てる前だと、字7では札が狭く見積もられて1段に詰まり、字が切れた。2026-12-26）
            for w in (h, v):
                if w.parentWidget() is None:
                    w.setParent(self.status)
                w.ensurePolished()
        alarm = [p for p in pairs if p[1].property("is_alarm")]
        rest = [p for p in pairs if not p[1].property("is_alarm")]
        need = sum(p[0].sizeHint().width() + p[1].sizeHint().width() + 6 * 3 + 6 for p in pairs)     # 札の間の余白も数える
        gap = 6 if need <= avail else 1                     # 1段に入らなければ、まず札の間を詰める（2段目は縦を使う）
        for lay in (l1, l2):
            lay.setSpacing(6 if gap == 6 else 4)
        used = sum(p[0].sizeHint().width() + p[1].sizeHint().width() + 6 * 2 for p in alarm) + 6
        row = 1
        for h, v in rest:
            w = h.sizeHint().width() + v.sizeHint().width() + (6 * 3 + 6 if gap == 6 else 4 * 3 + 1)
            if row == 1 and used + w > avail:
                row = 2
                used = 0
            used += w
            lay = l1 if row == 1 else l2
            lay.addWidget(h)
            lay.addWidget(v)
            lay.addSpacing(gap)
        l1.addStretch(1)
        l2.addStretch(1)
        for h, v in alarm:
            l1.addWidget(h)
            l1.addWidget(v)
        self.status_row2.setVisible(row == 2)
        for h, v in pairs:
            h.show()
            v.show()
        if rz is None or rz.isHidden():
            self.lbl_rz_head.hide()

    def _fit_chips(self):
        """窓の幅が変わったら、札の段の分け方を決め直す。"""
        try:
            self._pack_chips()
        except RuntimeError:
            pass

    CHIP_CLICK = ("測り方", "種類", "条件")

    def _chip_back_target(self):
        """札から「測り方を確かめる」へもどれるか。(行き先の位置, 理由) 。行き先が None なら、理由を言う。"""
        ci = INDEX["cond_check"]
        c = self._hctx()
        if c.get("capturing") and not c.get("finished"):
            return None, "いま測っている途中なので、ここでは変えられません。"
        if self.i == ci:
            return None, "いま、その画面にいます。右の「測り方を確かめる」で変えられます。"
        if ci not in self.history:
            return None, "この流れには、測り方を変える画面がありません。"
        k = len(self.history) - 1 - self.history[::-1].index(ci)
        if any(STEPS[x]["id"] in ("machine_in", "result", "finish") for x in self.history[k + 1:]) or STEPS[self.i]["id"] in ("result", "finish"):
            return None, ("機械にもう書いた（または保存した）あとなので、ここでは変えられません。"
                          "変えるときは、一旦やめて、はじめからやり直します。")
        return k, ""

    def _chip_go_back(self):
        k, why = self._chip_back_target()
        if k is None:
            return False
        j = self.history[k]
        del self.history[k:]
        self._enter(j)
        return True

    def _chip_clicked(self, head, text):
        src = {"測り方": "測り方（分割・再現性など）は、最初の「何をしますか？」と型式の登録から決まりました。",
               "種類": "種類（モーター・駆動装置・フルクロ）は、「測り方を確かめる」で選んだものです。",
               "条件": "条件（刻み・範囲・規格）の出どころは「" + str(text) + "」です。"}.get(head, "")
        k, why = self._chip_back_target()
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(f"{head}: {text}")
        box.setText(src + "\n\n" + ("変えるには、「測り方を確かめる」の画面にもどります。" if k is not None else why))
        go = box.addButton("測り方の画面にもどる", QtWidgets.QMessageBox.AcceptRole) if k is not None else None
        box.addButton("閉じる", QtWidgets.QMessageBox.RejectRole)
        box.exec()
        if go is not None and box.clickedButton() is go:
            self._chip_go_back()

    def _read_result(self):
        from . import better_app
        better_app.open_result(self.host)

    def _show_button(self, btn):
        try:
            self.right_scroll.ensureWidgetVisible(btn, 0, 12)
        except RuntimeError:
            pass

    def _ng_rows(self, items, limit=8):
        """外れた所の一覧。項目名は折り返し、値は右にそろえて折り返さない（値だけが次の行に落ちない）。
        値が長いときだけ、項目名の下に横いっぱいで出す（名前の欄を押しつぶさない）。"""
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        for n, val in items[:limit]:
            a = QtWidgets.QLabel("・" + str(n))
            a.setObjectName("line")
            a.setWordWrap(True)
            b = QtWidgets.QLabel(str(val))
            b.setObjectName("line")
            b.setStyleSheet("font-weight:900; color:#C8362B;")
            if len(str(val)) <= 12:
                row = QtWidgets.QHBoxLayout()
                row.setSpacing(14)
                row.addWidget(a, 1)
                b.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignTop)
                row.addWidget(b, 0)
            else:
                row = QtWidgets.QVBoxLayout()
                row.setSpacing(0)
                b.setWordWrap(True)
                b.setIndent(14)
                row.addWidget(a)
                row.addWidget(b)
            v.addLayout(row)
        if len(items) > limit:
            m = QtWidgets.QLabel(f"…ほか {len(items) - limit} か所")
            m.setObjectName("line")
            v.addWidget(m)
        sc = QtWidgets.QScrollArea()                 # 件数が多くても1行ずつの高さは潰さない。足りない分は縦に動かす
        sc.setWidgetResizable(True)
        sc.setFrameShape(QtWidgets.QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        box.setObjectName("ng_rows")
        sc.setObjectName("ng_rows")
        sc.setWidget(box)
        box.setMinimumWidth(10)
        h = box.sizeHint().height() + 4
        sc.setFixedHeight(max(40, min(h, 160)))
        self.extra.addWidget(sc)
        self._extra_widgets["ng"] = sc

    # ------------------------------------------------------------ 測り方（測定条件）
    def _cond_get(self):
        try:
            return self.host.easy_cond_get()
        except Exception:
            return {}

    def _cond_marks(self):
        try:
            return list(self.host.easy_cond_state().get("blocks") or [])
        except Exception:
            return []

    def _model_edit(self):
        h = self.host
        lb = QtWidgets.QLabel("型式（例 RWE-200）")
        lb.setStyleSheet("color:#5A6876; font-size:13px;")
        self.extra.addWidget(lb)
        e = QtWidgets.QLineEdit(h.e_model.text())
        e.setObjectName("fld")
        e.setMaximumWidth(340)
        e.textChanged.connect(lambda t: h.e_model.setText(t))
        self.extra.addWidget(e)
        self._edits = [e]

    def _build_cond_check(self):
        """「測る」の流れの中で、測り方がもう登録されているか見せる。無ければ、その場で決めて登録できる。"""
        self._model_edit()
        self._kind_box = QtWidgets.QWidget()                # 測定の種類（モーター／駆動装置／フルクロ）の選び方。型式に登録があるときだけ中身が出る
        self._kind_lay = QtWidgets.QVBoxLayout(self._kind_box)
        self._kind_lay.setContentsMargins(0, 0, 0, 0)
        self._kind_lay.setSpacing(8)
        self.extra.addWidget(self._kind_box)
        for e in getattr(self, "_edits", []):
            e.editingFinished.connect(self._fill_kind_box)
        self._fill_kind_box()
        self._rz_once_box = QtWidgets.QWidget()             # フルクロのあと、続けてセミクロも（今回だけ）
        self._rz_once_lay = QtWidgets.QVBoxLayout(self._rz_once_box)
        self._rz_once_lay.setContentsMargins(0, 0, 0, 0)
        self.extra.addWidget(self._rz_once_box)
        self._rz_once_fill()
        try:
            st = self.host.easy_cond_state()
        except Exception:
            st = {}
        lack = self._cond_lacking()
        once = self.ctx.get("cond_once") == st.get("model")
        if st.get("model") and not self._kind_axes_eff():
            have = [n for n, k in (("分割", st.get("div")), ("再現性", st.get("rep"))) if k in ("登録", "会社の一覧")]
            if lack and once:
                text, color = "今回だけ、手で入れた値で測ります（登録していません）。", "#7A5200"
            elif lack:
                text, color = ("この型式は、" + "・".join(lack) + "の測り方が、まだ登録されていません。"
                               "登録するか、今回だけ手で入れるかを選んでください。"), "#B02A20"
            else:
                text, color = "登録から読み込みました（左に中身が出ています）: " + "・".join(have), "#16864C"
            lb = QtWidgets.QLabel(text)
            lb.setWordWrap(True)
            lb.setStyleSheet(f"font-size:14px; font-weight:700; color:{color};")
            self.extra.addWidget(lb)
            self._extra_widgets["cond_note"] = lb
        if lack and not once:                           # 登録が無いときは、登録の画面へ進むのが普通の道。横に「今回だけ」
            self.lbl_lines.setVisible(False)            # 上の決まり文句は出さない（下の2つのボタンが札の中に収まるように）
            self.lbl_why.setVisible(False)              # 「なぜ:」も出さない（赤い字が、いま何をするかを言っている。札が縦にはみ出すため）
            self._extra_widgets["act"] = self._act_button("登録する（次から自動で入ります）", self._cond_from_check)
            o = QtWidgets.QPushButton("今回だけ手で入れる（登録しません）")
            o.setObjectName("fallback")
            o.setCursor(QtCore.Qt.PointingHandCursor)
            o.clicked.connect(self._cond_once_from_check)
            self.extra.addWidget(o)
            self._extra_widgets["once"] = o
        r = None
        if not (lack and not once):
            r = QtWidgets.QPushButton("測り方を変える・登録し直す…")
            r.setObjectName("sub")
            r.setCursor(QtCore.Qt.PointingHandCursor)
            r.clicked.connect(self._cond_from_check)
        k = None
        # 登録が無いとき（下に大きいボタンが2つ）は出さない: 「登録する」が、選んだ種類の登録も一緒にする。札が縦にはみ出す（会社PCで2px）
        if hasattr(self.host, "easy_open_kind_conditions") and not (lack and not once and self._kind_btns and not self._kind_axes_eff()):
            # モーター・駆動装置・フルクロの3種類をまとめて登録する画面（専用 Excel にも保存）。型式を渡して開く
            k = QtWidgets.QPushButton("種類別にまとめて登録…")
            k.setToolTip("モーター・駆動装置・フルクロの3種類の測り方を、1つの画面でまとめて登録します（測定条件_種類別.xlsx）")
            k.setObjectName("sub")
            k.setCursor(QtCore.Qt.PointingHandCursor)
            k.clicked.connect(lambda: self.host.easy_open_kind_conditions(st.get("model") or "", tilt=bool(st.get("tilt"))))
        if r is not None or k is not None:                  # 小さい2つは1行に並べる（札が縦にはみ出さないように）
            line = QtWidgets.QHBoxLayout()
            for x in (r, k):
                if x is not None:
                    line.addWidget(x)
            line.addStretch(1)
            self.extra.addLayout(line)

    def _build_suffix(self):
        """保存する名前（機番＋末尾）と、末尾の表。自動の記号は選んである。違うときだけ表を押して選び直す。"""
        h = self.host
        if not hasattr(h, "make_suffix_panel"):
            return
        try:
            h.refresh_save_name()
            lb = QtWidgets.QLabel("")
            lb.setWordWrap(True)
            lb.setObjectName("save_name")
            lb.setStyleSheet("color:#0F172A; font-size:20px; font-weight:800; background:transparent;")
            box = QtWidgets.QFrame()                 # 保存する名前と、末尾を選び直すボタンを1つの枠に
            box.setObjectName("namebox")
            box.setStyleSheet("QFrame#namebox{background:#FFFFFF; border:1px solid #9DB4EA; border-radius:9px;}")
            bv = QtWidgets.QVBoxLayout(box)
            bv.setContentsMargins(14, 8, 14, 8)
            bv.setSpacing(5)
            bv.addWidget(lb)
            self.extra.addWidget(box)
            panel = h.make_suffix_panel(self)
            panel.as_dialog = True
            panel.setTitle("機番の末尾を選び直す（ここを押すと、表が別の窓で大きく開きます）")
            panel.blockSignals(True)
            panel.setChecked(False)                 # 表はこの札の中には広げない（押すと別の窓で大きく開く）
            panel.blockSignals(False)
            panel.picker.setVisible(False)

            def _open(on, _p=panel):
                if on:
                    _p.blockSignals(True)
                    _p.setChecked(False)
                    _p.blockSignals(False)
                    _p.picker.setVisible(False)
                    h._open_suffix_dialog(True)
            panel.toggled.connect(_open)
            panel.setVisible(False)                 # 小さい見出しのチェックではなく、はっきりしたボタンで開く（下）
            self.extra.addWidget(panel)
            ob = QtWidgets.QPushButton("末尾の記号を選び直す…")
            ob.setObjectName("fallback")
            ob.setCursor(QtCore.Qt.PointingHandCursor)
            ob.clicked.connect(lambda _c=False: h._open_suffix_dialog(True))
            bv.addWidget(ob, 0, QtCore.Qt.AlignLeft)
            note = QtWidgets.QLabel("社内の表が開きます。自動で選んだものでよければ、押さなくて大丈夫です。")
            note.setWordWrap(True)
            note.setStyleSheet("color:#475569; font-size:13px; background:transparent;")
            bv.addWidget(note)
            self._extra_widgets["suffix_open"] = ob
            self._save_name_lbl, self._suffix_panel = lb, panel

            h.register_save_name_label(lb)         # 末尾・機番が変わるたび、ホストが一斉に更新する（表の選択と必ず一致）
        except Exception as e:
            self._notice = f"機番の末尾の表を出せませんでした: {e}"

    DRIVE_KIND = "セミ・駆動装置"

    def _drop_drive(self, st):
        """最初の問いで社内の号機（製品／仮モーター）と答えたら、測定の種類に「駆動装置」は出さない（駆動装置は最初の問いだけで決める）。
        型式に種類の登録があって、そこに駆動装置が無いときも出さない（今回使わない選びを並べない。2026-12-18）。"""
        how = self.ctx.get("how_choice")
        if not isinstance(st, dict) or how == "drive":
            return st
        registered = [k.get("kind") for k in st.get("kinds") or []]
        unused = bool(registered) and self.DRIVE_KIND not in registered and st.get("chosen") != self.DRIVE_KIND
        if how not in ("unit", "temp") and not unused:
            return st
        st = dict(st)
        for key in ("kinds", "all"):
            if st.get(key):
                st[key] = [k for k in st[key] if k.get("kind") != self.DRIVE_KIND]
        if st.get("chosen") == self.DRIVE_KIND:
            st["chosen"] = ""
        return st

    def _kind_state(self):
        try:
            return self._drop_drive(self.host.easy_kind_state() or {})
        except Exception:
            return {}

    def _fill_kind_box(self):
        """「測り方を確かめる」の中の、測定の種類の帯と選び方。種類別の表の問題は、種類の有無にかかわらず赤い帯で出す。"""
        lay = getattr(self, "_kind_lay", None)
        if lay is None:
            return
        try:
            lay.count()
        except RuntimeError:
            return
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        try:
            self.host.refresh_kind_choices()
        except Exception:
            pass
        st = self._kind_state()
        if st.get("problems"):
            band = QtWidgets.QLabel(st["problems"])
            band.setObjectName("kind_problem")
            band.setWordWrap(True)
            band.setStyleSheet("background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px;"
                               " padding:8px 12px; font-size:14px; font-weight:700;")
            lay.addWidget(band)
        axes = self._kind_axes_eff()
        lay.setSpacing(8)
        if not axes:
            self._fill_kind_free(lay, st)
            return
        self._kind_btns, self._kind_btns_axis = {}, {}
        two = len(axes) > 1
        for ax in axes:
            self._fill_kind_axis(lay, ax["state"], ax["label"] if two else "", ax["axis"], first=(ax is axes[0]))
        lay.invalidate()                                    # 中身を作り直したあと、入れ物の高さを取り直す（文が選びの絵に重ならないように）
        self._kind_box.updateGeometry()
        lay.activate()

    def _fill_kind_free(self, lay, st):
        """種類の登録が無い型式: 3つの種類を1行で出す（機械の1815で先に選んである。人は選び直すだけ）。
        選ばなくても測れる。選んだ種類は保存のCSV・機番の末尾に効き、［この型式・種類で登録］で次から選ぶだけで入る。
        札の高さが足りない（登録が無いときは下に2つのボタンが出る）ので、絵のない低いボタンにする。"""
        self._kind_btns, self._kind_btns_axis = {}, {}
        allk = st.get("all") or []
        if not st.get("model") or not allk:
            return
        lay.setSpacing(4)                                   # 登録が無いときは下にボタンが2つ出る。札が縦にはみ出さないよう詰める（会社PCで2px）
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        # もう選んである（製品の頁などで）ときは、聞き直す言い方にしない（2026-12-13 流れの写真）
        head = QtWidgets.QLabel("測定の種類:" if (st.get("chosen") or st.get("kind"))
                                else "どの種類で測りますか？")
        head.setObjectName("kind_head_free")
        head.setToolTip("モーター・駆動装置はセミクロ、フルクロはスケール付きです。機械につながっていれば、"
                        "パラメータ 1815 の読みで先に選んであります。違えば押し直してください。選ばなくても測れます。")
        head.setStyleSheet("color:#17212B; font-size:15px; font-weight:700;")
        row.addWidget(head)
        chosen = st.get("chosen") or ""
        for k in allk:
            b = QtWidgets.QPushButton(k["label"])
            b.setCheckable(True)
            b.setChecked(chosen == k["kind"])
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setToolTip(k.get("hint", ""))
            b.setStyleSheet("QPushButton{font-size:14px; font-weight:700; padding:3px 10px; border:2px solid #D5DBE1;"
                            " border-radius:8px; background:#FFFFFF; color:#17212B;}"
                            "QPushButton:checked{background:#E3F5EA; border:3px solid #16864C; color:#0E5A32;}")
            b.clicked.connect(lambda _c=False, kk=k["kind"], tt=bool(st.get("tilt")): self._choose_kind(kk, tt))
            row.addWidget(b, 1)
            self._kind_btns[k["kind"]] = b
        lay.addLayout(row)
        self._kind_btns_axis["rotary" if not st.get("tilt") else "tilt"] = dict(self._kind_btns)
        if chosen and not self._cond_lacking():
            r = QtWidgets.QPushButton(f"この型式・{next((k['label'] for k in allk if k['kind'] == chosen), '')}で登録（次から選ぶだけで入ります）")
            r.setObjectName("sub")
            r.setCursor(QtCore.Qt.PointingHandCursor)
            r.clicked.connect(self._register_kind_here)
            lay.addWidget(r)
            self._extra_widgets["kind_register"] = r
        lay.invalidate()
        self._kind_box.updateGeometry()
        lay.activate()

    def _register_kind_here(self):
        try:
            ok = self.host.register_kind_here(ask=False)
        except Exception as e:
            self._notice = f"登録できませんでした: {e}"
            ok = False
        if ok:
            self._notice = self._notice_ok = "この型式・種類の測り方として登録しました。次から種類を選ぶだけで入ります。"
        self._enter(self.i)                  # 登録したあとの状態（種類の選び・帯）で札を作り直す

    def _kind_axes_eff(self):
        """種類の登録がある軸のうち、選んだ種類にも登録があるもの。選んだ種類に登録が無い軸（例: フルクロの製品を「製品どおり」で
        フルクロに決めたが、登録はモーター・駆動装置だけ）は、登録の無い型式と同じに扱う（登録する／今回だけ手で入れる）。2026-12-12"""
        out = []
        axes = self._kind_axes()
        if len(axes) > 1:
            # 2軸の型式でも、今回測る軸（測り方の回転／傾斜）だけを聞く（見出しが「回転分割」なのに傾斜も選ばせていた。2026-12-12 利用者）
            try:
                want = "tilt" if self.host.is_tilt() else "rotary"
                axes = [a for a in axes if a.get("axis") == want] or axes
            except Exception:
                pass
        for a in axes:
            s = a.get("state") or {}
            ch = s.get("chosen") or ""
            names = [k.get("kind") if isinstance(k, dict) else k for k in (s.get("kinds") or [])]
            if ch and ch not in names:
                continue
            out.append(a)
        return out

    def _kind_axes(self):
        """種類の登録がある軸ごとの状態。ホストが軸ごとに答えられないとき（古い形）は、今の軸だけ。"""
        try:
            return [dict(a, state=self._drop_drive(a.get("state"))) for a in self.host.easy_kind_axes()]
        except AttributeError:
            st = self._kind_state()
            return [{"axis": "rotary", "label": "", "state": st}] if st.get("kinds") else []
        except Exception:
            return []

    def _fill_kind_axis(self, lay, st, axis_label, axis, first=True):
        # 3つの種類を必ず並べる（登録が無い種類も選べる。選ぶと「登録する／今回だけ」へ）。2026-12-12 利用者「フルクロが選択肢として一切出てこない」
        kinds = st.get("all") or st.get("kinds") or []
        chosen = st.get("chosen") or st.get("kind")
        head = QtWidgets.QLabel((f"【{axis_label}】" if axis_label else "") +
                                ("測定の種類:" if chosen else "どの種類で測りますか？"))
        head.setObjectName("kind_head_" + axis)
        head.setWordWrap(True)
        head.setStyleSheet("color:#17212B; font-size:15px; font-weight:700;")
        lay.addWidget(head)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        btns = {}
        for k in kinds:
            unreg = k.get("registered") is False
            b = ChoiceButton(k["label"] + ("（登録なし）" if unreg else ""), easy_art.choice_measure_kind(k["kind"]), compact=True)   # 低い窓でも、下の説明が絵に重ならない高さ
            b.setChecked(chosen == k["kind"])
            b.setToolTip(k.get("hint", ""))
            b.clicked.connect(lambda _c=False, kk=k["kind"], tt=bool(st.get("tilt")): self._choose_kind(kk, tt))
            row.addWidget(b)
            btns[k["kind"]] = b
        lay.addLayout(row)
        self._kind_btns_axis[axis] = btns
        if first:
            self._kind_btns = btns
        cur = next((k for k in kinds if k["kind"] == chosen), None)
        if cur is not None and cur.get("registered") is False:
            msg, col = "この種類の測り方は、まだ登録されていません。下で登録するか、今回だけ手で入れます。", "#B02A20"
            cur = None
            lb = QtWidgets.QLabel(msg)
            lb.setWordWrap(True)
            lb.setStyleSheet(f"font-size:14px; font-weight:700; color:{col};")
            lay.addWidget(lb)
            return
        if cur is None:
            msg, col = "どれで測るか、選んでください。選ぶと「次へ」が押せます。", "#8A6A00"
        elif st.get("error"):
            msg, col = st["error"] + "\nこのままでは測定プログラムを作れません。登録を直してください。", "#B02A20"
        else:
            msg, col = cur.get("hint", ""), "#16864C"
            if cur.get("semi") and not axis_label:
                msg += "\nセミクロの結果も検査表・Webに出します。保存するときは、機番の末尾でフルクロと名前を分けます。"
        lb = QtWidgets.QLabel(msg)
        lb.setWordWrap(True)
        lb.setStyleSheet(f"font-size:14px; font-weight:700; color:{col};")
        lb.setMinimumHeight(lb.fontMetrics().lineSpacing() * (msg.count("\n") + 2))      # 折り返しでも、前の絵に重ならない高さ
        lay.addWidget(lb)

    def _choose_kind(self, kind, tilt=None):
        rz = getattr(self, "rz", None)
        if rz is not None and not self.ctx.get("rz_return_mode"):
            cur = rz.current
            if cur.get("kind") and kind != cur["kind"]:             # 連続測定中は、予定の種類で測る（押し違えで、セミの回がフルの名前で保存されるのを防ぐ）
                self._notice = f"連続測定の「{cur['label']}」は、予定どおりの種類で測ります。種類を変えるときは、連続測定をやめてください。"
                self._rz_apply_current()
                self._fill_kind_box()
                self._refresh()
                return
        try:
            if tilt is None:
                self.host.easy_set_kind(kind)
            else:
                self.host.easy_set_kind(kind, tilt)
        except Exception as e:
            self._notice = f"種類を入れられませんでした: {e}"
        if STEPS[self.i]["id"] == "cond_check":
            # 種類を替えると、登録の有る無しが変わる（フルクロは未登録、など）。「登録する」「今回だけ手で入れる」と赤い文は
            # この頁の下半分にあるので、頁ごと作り直す（作り直さないと「次へ」が灰色のまま、理由もボタンも出なかった。2026-12-25）
            self._enter(self.i)
            return
        self._fill_kind_box()
        self._rz_once_fill()
        self._refresh()

    def _cond_from_panel(self, query, tilt=None):
        """製品の頁（型式が空で始めた流れ）で登録が無かった: 型式を先に入れたときと同じ「測り方を確かめる」頁へ。
        選び終わって次へ進むと、同じ伝票番号・測る軸で製品の頁から続ける（2026-12-12 利用者・決まり）。"""
        if isinstance(query, dict):                        # 製品データなしで進んでいた
            self.ctx["other_preset"] = dict(query)
        elif query:
            self.ctx["other_preset"] = {"query": query, "measure_tilt": tilt}
            self.ctx["from_cond"] = True                   # もどったら、種類の頁まで進める（同じ頁を2回通らせない）
            try:                                           # 「何で回しますか」で選んだ物も、もどったとき残す（仮モーターが製品のモーターに戻っていた）
                if self._wiz is not None and getattr(self._wiz, "_how_touched", False):
                    self.ctx["other_preset"]["how"] = str(getattr(self._wiz, "_how_pre", "") or "")
            except Exception:
                pass
            try:                                           # 「両方つなぐ（2軸）」を選んでいたら、もどったときも残す（2026-12-13）
                if self._wiz is not None and getattr(self._wiz, "connect_both", False):
                    self.ctx["other_preset"]["connect_both"] = True
            except Exception:
                pass

        def go():
            if self._wiz is not None and not self._close_wizard():
                return
            if tilt is not None:                           # 測る軸のまま（2026-12-12 本物の画面: 傾斜を選んだのに回転分割で開いた）
                try:
                    self.host.easy_cond_mode(self._default_cond_kind(), bool(tilt))
                except Exception:
                    pass
            self.history.append(self.i)
            self._enter(INDEX["cond_check"])
        QtCore.QTimer.singleShot(0, go)

    def _default_cond_kind(self):
        """測り方を決める頁の「何を測りますか」の初め: 主画面のモードに合わせる（分割なら分割だけ）。
        2026-12-12 本物の画面: 初めが「両方」で、今回だけを選ぶと主画面が「分割+再現」に変わっていた。"""
        try:
            m = str(self.host.current_mode() or "")
        except Exception:
            m = ""
        if "再現" in m and "分割" in m:
            return "one"
        if "再現" in m:
            return "repeat"
        return "division"

    def _cond_once_from_check(self):
        """今回だけ手で入れる（登録しない）。値を入れる画面だけ通って、ここにもどる。"""
        self._cond_from_check(once=True)

    def _cond_from_check(self, _checked=False, once=False):
        """測るの流れの途中から、測り方の流れへ。終わったら、ここにもどる。"""
        self.ctx["cond_return"] = self.i
        self.ctx["cond_once_flow"] = bool(once)
        self.ctx.update(cond_kind=self._default_cond_kind(), cond_tilt=self._default_tilt(), cond_registered=False, cond_msgs=[])
        self.flow = "cond"
        self.history.append(self.i)
        self._enter(easy_flow.first_index(self.st, self._all_ctx(), "cond"))

    def _build_placement(self):
        A = easy_art
        self._choice_btns = {}
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        for val, text in ((False, "横置き（ふつう）"), (True, "縦置き")):
            b = ChoiceButton(text, A.choice_place(val))
            b.setChecked(self.ctx.get("vertical") is not None and bool(self.ctx.get("vertical")) == val)
            b.clicked.connect(lambda _c=False, v=val: self._choose("vertical", v))
            row.addWidget(b)
            self._choice_btns[("vertical", val)] = b
        self.extra.addLayout(row)

    def _build_cond_kind(self):
        A = easy_art
        self._choice_btns = {}
        rows = (("cond_kind", "何を測りますか", (("division", "分割だけ", A.choice_kind("division")),
                                                  ("repeat", "再現性だけ", A.choice_kind("repeat")),
                                                  ("one", "両方", A.choice_kind("one")))),
                ("cond_tilt", "回転ですか、傾斜ですか", ((False, "回転", A.choice_tilt(False)), (True, "傾斜", A.choice_tilt(True)))))
        self._model_edit()
        if self.ctx.get("cond_return") is not None:
            # 測るの流れの途中から来た: 何を測るか・回転か傾斜かは、もう決まっている。聞き直さず、決まったことだけ見せる（洗い出し B11）
            names = {"division": "分割だけ", "repeat": "再現性だけ", "one": "分割と再現性の両方"}
            lb = QtWidgets.QLabel(f"今回測るもの: {names.get(self.ctx.get('cond_kind'), '')}・"
                                  f"{'傾斜' if self.ctx.get('cond_tilt') else '回転'}（前の画面で決めました）。"
                                  "このまま「次へ」で、測る刻みを入れます。")
            lb.setWordWrap(True)
            lb.setObjectName("cond_kind_fixed")
            lb.setStyleSheet("color:#17212B; font-size:15px; font-weight:700;")
            self.extra.addWidget(lb)
            return
        for key, head, opts in rows:
            lb = QtWidgets.QLabel(head)
            lb.setStyleSheet("color:#17212B; font-size:15px; font-weight:700;")
            self.extra.addWidget(lb)
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(10)
            for val, text, svg in opts:
                b = ChoiceButton(text, svg)
                b.setChecked(self.ctx.get(key) is not None and self.ctx.get(key) == val)
                b.clicked.connect(lambda _c=False, k=key, v=val: self._choose(k, v))
                row.addWidget(b)
                self._choice_btns[(key, val)] = b
            self.extra.addLayout(row)

    _COND_FIELDS = {
        "cond_div": (("wheel", "何度ごとに測るか（°）", "ホイールの刻みです。360 ÷ 刻み ＝ 測る箇所の数です。"),
                     ("worm", "細かく測る刻み（°）", "ウォームを細かく見る位置の刻みです。"),
                     ("range", "細かく測る範囲（°）", "細かく測る範囲の広さです。"),
                     ("start", "細かく測り始める角度（°）", "")),
        "cond_div_tilt": (("wstart", "どこから（°）", "傾斜の開始角度です。"),
                          ("wend", "どこまで（°）", "傾斜の終了角度です。"),
                          ("wheel", "何度ごとに測るか（°）", ""),
                          ("worm", "細かく測る刻み（°）", ""),
                          ("range", "細かく測る範囲（°）", ""),
                          ("start", "細かく測り始める角度（°）", "")),
        "cond_rep": (("blocks", "何か所で測るか", "止まる位置の数です。"),
                     ("repeats", "何回ずつ測るか", "同じ位置へ行って、くり返す回数です。"),
                     ("rstart", "どこから（°）", "最初の止まる位置です。"),
                     ("rend", "どこまで（°）", "最後の止まる位置です。")),
    }

    def _build_cond_fields(self, sid):
        tilt = bool(self.ctx.get("cond_tilt"))
        key = "cond_div_tilt" if (sid == "cond_div" and tilt) else sid
        self._cond_spins = {}
        vals = self._cond_get()
        pending = bool(tilt and sid == "cond_div" and self._range_pending())
        self._cond_pending_range = pending
        for name, label, help_ in self._COND_FIELDS[key]:
            if pending and name in ("wstart", "wend"):
                help_ = ("傾斜の" + ("開始" if name == "wstart" else "終了") + "角度です。測る範囲は客先の仕様（製品の使い方）で決まります。"
                         "この型式は登録が無いので、ここで入れてください。")
            lb = QtWidgets.QLabel(label + ("　" + help_ if help_ else ""))
            lb.setStyleSheet("color:#5A6876; font-size:13px;")
            lb.setWordWrap(True)
            self.extra.addWidget(lb)
            integer = name in ("blocks", "repeats")
            sp = QtWidgets.QSpinBox() if integer else QtWidgets.QDoubleSpinBox()
            # 角度は負もある（傾斜 -30° から など。0〜 にしていて -30 が 0 に見えた。2026-12-12 本物の画面）
            sp.setRange(0 if integer or name in ("wheel", "worm", "range") else -3600, 999 if integer else 3600)
            if not integer:
                sp.setDecimals(3)
            if pending and name in ("wstart", "wend"):
                sp.setSpecialValueText("（入れてください）")      # 仮の数字は見せない。入れるまで空欄のまま
                sp.setValue(sp.minimum())
            else:
                sp.setValue(int(vals.get(name, 0)) if integer else float(vals.get(name, 0)))
            sp.setMaximumWidth(220)
            sp.setMinimumSize(180, 38)
            no_wheel(sp)                     # 数字が小さくて読みにくかった（2026-12-12 本物の画面）
            sp.setStyleSheet("font-size:17px; font-weight:600; padding:2px 6px;")
            sp.valueChanged.connect(lambda v, n=name: self._cond_changed(n, v))
            self.extra.addWidget(sp)
            self._cond_spins[name] = sp
        self.lbl_cond = QtWidgets.QLabel("")
        self.lbl_cond.setWordWrap(True)
        self.lbl_cond.setStyleSheet("background:#FFF3CF; color:#7A5200; padding:6px; font-size:15px; font-weight:700;")
        self.extra.addWidget(self.lbl_cond)
        self._cond_summary(sid)

    def _tell_now_cond_once(self):
        try:
            self.host.now.set(cond_once=self._model_text())
        except Exception:
            pass

    def _range_pending(self):
        try:
            return bool(self.host.easy_tilt_range_pending())
        except Exception:
            return False

    def _cond_changed(self, name, v):
        if name in ("wstart", "wend") and getattr(self, "_cond_pending_range", False) and v <= -3599:
            return                                         # 空欄（入れてください）のまま
        try:
            self.host.easy_cond_set(name, v)
        except Exception as e:
            self._notice = f"入れられませんでした: {e}"
        else:
            if self.ctx.get("cond_once_flow") and not self._range_pending():
                self._tell_now_cond_once()                   # 今回だけの条件: 入れた直後に、上の帯の「条件」を「手で入れた（登録なし）」にする
        self._cond_summary(STEPS[self.i]["id"])
        self._refresh()

    def _cond_summary(self, sid):
        g = self._cond_get()
        if sid == "cond_div" and self.ctx.get("cond_tilt"):     # 傾斜: どこから〜どこまでを刻みで（360 で割らない）
            w = g.get("wheel") or 0
            a, b = g.get("wstart") or 0, g.get("wend") or 0
            if self._range_pending():
                txt = "どこから・どこまでを入れてください（この型式は登録が無いので、仮の数字は入れていません）"
            elif w and b > a:
                n = int((b - a) / w + 1e-9) + 1
                txt = f"{a:g}° から {b:g}° まで {w:g}° ごと ＝ {n} か所"
            else:
                txt = "どこから・どこまで・刻みを入れてください"
        elif sid == "cond_div":
            w = g.get("wheel") or 0
            # 0° と 360° の両方を測るので、か所は 360÷刻み＋1（まとめの点数と同じ数え方。洗い出し B9）
            txt = (f"0° から 360° まで {w:g}° ごと ＝ {int(round(360 / w)) + 1} か所（0° と 360° の両方）" if w else "刻みを入れてください")
        else:
            marks = self._cond_marks()
            txt = (" ・ ".join(f"{a:g}°" for a in marks) + f"　の {len(marks)} か所 × {g.get('repeats', 0):g} 回") if marks else ""
        if getattr(self, "lbl_cond", None) is not None:
            try:
                self.lbl_cond.setText(txt)
            except RuntimeError:
                pass

    def _build_cond_reg(self):
        try:
            st = self.host.easy_cond_state()
        except Exception:
            st = {}
        ck = self.ctx.get("cond_kind")
        lines = [f"型式 {st.get('model', '')}　（{'傾斜' if self.ctx.get('cond_tilt') else '回転'}）"]
        if ck in ("division", "one"):
            lines.append("分割: " + {"登録": "登録あり", "会社の一覧": "会社の一覧にあります", "なし": "まだ登録なし"}.get(st.get("div"), ""))
        if ck in ("repeat", "one"):
            lines.append("再現性: " + ("登録あり（上書きします）" if st.get("rep") == "登録" else "まだ登録なし"))
        if (ck in ("division", "one") and not self.ctx.get("cond_tilt") and st.get("div") == "会社の一覧"
                and not st.get("div_same_master")):
            lines.append("これからは、あなたの登録を先に使います。測る順番は標準にもどります。")
        lb = QtWidgets.QLabel("\n".join(lines))
        lb.setWordWrap(True)
        lb.setStyleSheet("font-size:14px; color:#17212B;")
        self.extra.addWidget(lb)
        self._extra_widgets["act"] = self._act_button("この型式で登録する", self._cond_register)

    def _cond_register(self):
        try:
            msgs = self.host.easy_cond_register(self.ctx["cond_kind"], bool(self.ctx["cond_tilt"]))
        except Exception as e:
            self._notice = f"登録できませんでした: {e}"
            self._refresh()
            return
        self.ctx["cond_msgs"] = list(msgs)
        self.ctx["cond_registered"] = True
        self.history.append(self.i)
        self._next_after_register()

    def _next_after_register(self):
        j = easy_flow.next_index(self.i, self.st, self._all_ctx(), self.flow)
        if j is not None:
            self._enter(j)

    def _small_note(self, text):
        lb = QtWidgets.QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet("color:#8A6A00; font-size:12px;")
        self.extra.addWidget(lb)

    def _build_choose(self):
        """分かれ道: パラメータと、プログラム。それぞれ「自動」か「手」。最初の1回で決める。"""
        A = easy_art
        self._choice_btns = {}
        rows = (("params", "パラメータ", (("auto", "自動で入れる", A.choice_params(True)), ("manual", "手で打つ", A.choice_params(False)))),
                ("prog", "測定プログラム", (("auto", "自動で作って入れる", A.choice_prog(True)), ("manual", "自分で作る", A.choice_prog(False)))))
        for key, head, opts in rows:
            lb = QtWidgets.QLabel(head)
            lb.setStyleSheet("color:#17212B; font-size:15px; font-weight:700;")
            self.extra.addWidget(lb)
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(10)
            for val, text, svg in opts:
                b = ChoiceButton(text, svg, compact=True)     # 低くして、2つの選びが送らなくても見える（案7）
                b.setChecked(self.ctx.get(key) == val)
                b.clicked.connect(lambda _c=False, k=key, v=val: self._choose(k, v))
                row.addWidget(b)
                self._choice_btns[(key, val)] = b
            self.extra.addLayout(row)

    def _choose(self, key, val):
        self.ctx[key] = val
        for (k, v), b in self._choice_btns.items():
            if k == key:
                b.setChecked(v == val)
        self._refresh()

    def _param_list(self):
        try:
            self.host.easy_param_list()
        except Exception as e:
            self._notice = f"一覧を開けませんでした: {e}"
        self._refresh()

    def _saved_band(self, c, lines):
        """このあとの頁: 保存した事を緑の帯にする（文は同じ。出し方だけ）。"""
        import html
        if not lines:
            return ""
        band = ("<table width='100%' cellpadding='7' style='background:#E8F6EE;'><tr><td style='color:#166534; font-weight:700;'>"
                "✓ " + html.escape(lines[0]) + "</td></tr></table>")
        return band + "<br>".join(html.escape(x) for x in lines[1:])

    def _plan_table(self, c, rep, other):
        """保存後の「測るものの表」（案6）: 済んだもの（✓と保存した名前）・次はこれ・まだ。
        次の行を押すと、今までのボタンと同じ流れに入る（パラメータはそのまま・プログラムを送り直す）。"""
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        for col, head in enumerate(("測るもの", "状態", "保存した名前")):
            h = QtWidgets.QLabel(head)
            h.setStyleSheet("color:#5A6876; font-size:13px; font-weight:700;")
            grid.addWidget(h, 0, col)
        r = 1
        for d in self.ctx.get("plan_done") or []:
            for col, (txt, st) in enumerate(((d["label"], "font-size:16px; font-weight:700;"), ("✓ 済み", "color:#16864C; font-size:16px; font-weight:900;"), (d["name"], "color:#5A6876; font-size:14px;"))):
                lb = ElideLabel(txt) if col == 2 else QtWidgets.QLabel(txt)         # 長い保存名は縮めて、右の枠をはみ出させない（全文はふきだし）
                lb.setStyleSheet(st)
                grid.addWidget(lb, r, col)
            r += 1
        grid.setColumnStretch(2, 1)
        todo = []
        if rep:
            todo.append((f"{rep}", lambda _c=False, m=rep: self._measure_repeat(m)))
        if other:
            todo.append((f"{other}", lambda _c=False, o=other: self._measure_other(o)))
        first = True
        for label, slot in todo:
            lb = QtWidgets.QLabel(label)
            lb.setStyleSheet("font-size:16px; font-weight:700;")
            grid.addWidget(lb, r, 0)
            b = QtWidgets.QPushButton("▶ 次はこれ" if first else "まだ")
            b.setObjectName("act" if first else "sub")
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setToolTip("パラメータはそのままで、プログラムを送り直します。")
            b.setAccessibleName(f"次に{label}を測る")
            b.clicked.connect(slot)
            grid.addWidget(b, r, 1)
            dash = QtWidgets.QLabel("—")
            dash.setStyleSheet("font-size:14px; color:#5A6876;")
            grid.addWidget(dash, r, 2)
            first = False
            r += 1
        nxt = ""                                   # つづけて測る予定が残っている: 下の大きいボタンと同じ物を「つぎ」と出す
        if self.rz is not None and not self.rz.is_last and not self.ctx.get("rz_return_mode"):
            u = self.rz.upcoming
            nxt = f"{u['label']}（{RZ.STAGE_JA[u['stage']]}）"
        elif self._rz_center_pending():
            nxt = "センタハイト（セミクロのまま）"
        if nxt:
            for col, (txt, st) in enumerate(((nxt, "font-size:16px; font-weight:700;"),
                                             ("つぎ", "color:#8A4B00; font-size:16px; font-weight:900;"),
                                             ("—", "font-size:14px; color:#5A6876;"))):
                lb = QtWidgets.QLabel(txt)
                lb.setStyleSheet(st)
                grid.addWidget(lb, r, col)
            r += 1
        if not todo and not nxt:
            done_all = QtWidgets.QLabel("予定の測定は、これで全部です。")
            done_all.setStyleSheet("color:#16864C; font-size:16px; font-weight:700;")
            grid.addWidget(done_all, r, 0, 1, 3)
        box = QtWidgets.QFrame()
        box.setObjectName("plantable")
        box.setStyleSheet("QFrame#plantable{background:#FFFFFF; border:1px solid #C3CFE6; border-radius:9px;}")
        grid.setContentsMargins(12, 6, 12, 8)
        box.setLayout(grid)
        self.extra.addWidget(box)
        self._extra_widgets["plan_table"] = box

    # ------------------------------------------------------------ バックラッシ補正を入れ直す（測り終えたあと）
    def _bl_machine_path(self):
        """社内の号機を機械につないで書いた道か（駆動装置・そのほかは、機械に書かず手で打つ）。"""
        return bool(self.ctx.get("handoff")) and not self.ctx.get("skip_machine") and self.poller is not None

    def _bl_zero_done(self, now, folder):
        """0 を書いた。書く前の値と控えの場所を覚える（測り終えたあと、入れ直す値の出どころ①②）。"""
        self._note_bl_seen(now)
        pb = self.ctx.setdefault("pre_backups", [])
        if folder and folder not in pb:
            pb.append(folder)

    def _bl_written(self, job, res, ok, zero):
        """バックラッシ補正(1851・1852)を機械に書いた。何をいつ書いたかを、保存するCSVの「作業の記録」に残す。"""
        try:
            from . import work_record as WR
            rec = self.host.work_rec
            tag = "測る前に0にした" if zero else "測り終えて入れ直した"
            for it in (job or {}).get("items") or []:
                rec.put(WR.S_FIX, f"{tag}: N{int(it.get('no', 0)):05d} {it.get('label', '')}",
                        f"元 {it.get('old')} → 書いた値 {it.get('new')}（読み戻し{'一致' if ok else '要確認'}）")
            rec.put(WR.S_FIX, f"{tag}: 書いた時刻", __import__("time").strftime("%Y-%m-%d %H:%M:%S"))
            rec.put(WR.S_FIX, f"{tag}: 控えの場所", (job or {}).get("backup_folder"))
        except Exception:
            pass

    def _bl_open(self, mode=""):
        from . import focas_client
        from .easy_backlash_ui import BacklashDialog
        p = self.poller
        host = p.host() if p else ""
        names = p.axis_names() if p else None
        if not host or not names:
            QtWidgets.QMessageBox.information(self, "バックラッシ補正", "機械が見えません。LAN と電源を確かめてから、もう一度押してください。")
            return
        c = self._all_ctx()
        axes = list(c.get("ws_axes") or [])
        if not axes:
            axes = [str(a).upper()[:1] for _k, a in (self.ctx.get("axes") or []) if a]
        try:
            port = int(self.host.settings.get("focas_port", 8193))
        except (TypeError, ValueError):
            port = 8193
        try:
            measured = list(self.host.current_result_rows() or [])
        except Exception:
            measured = []
        from .settings import app_dir
        factory = getattr(self.host, "_rz_client_factory", None) or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        env = dict(settings=self.host.settings, factory=factory, axes=axes, names=names, unit=str(self.ctx.get("unit") or ""),
                   seiban="", host=host, port=port, seen=self.ctx.get("bl_seen") or {}, folders=list(self.ctx.get("pre_backups") or []),
                   measured=measured, kind_text="傾斜" if c.get("tilt") else "回転", mode=mode, on_zero=self._bl_zero_done, on_written=self._bl_written)
        p.pause()
        try:
            BacklashDialog(self, env).exec()
        finally:
            p.resume()

    def _act_button(self, text, slot):
        # 長い文は、ボタンには前半だけ、カッコの中は下に折り返す小さい字で出す
        # （ボタンは折り返せず、右の欄が横にはみ出して文が切れていた。会社PC 1280×672 の写真 12-12）
        main, sep, rest = text.partition("（")
        dots = ""
        if sep and rest.endswith("）…"):                  # 「…（しくみから案内）…」: 最後の「…」はボタンに残す（長いままだと右の欄が横にはみ出した。2026-12-24）
            rest, dots = rest[:-1], "…"
        note = (sep + rest) if sep and rest.endswith("）") else ""
        b = QtWidgets.QPushButton((main + dots) if note else text)
        b.setObjectName("act")
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(slot)
        if note:
            b.setToolTip(text)
        b.setMinimumWidth(220)
        self.extra.addWidget(b, 0, QtCore.Qt.AlignLeft)      # ボタンは中身の幅（2026-12-26 の絵）
        easy_fit.fit_text(b)
        if note:
            lb = QtWidgets.QLabel(note[1:-1])
            lb.setWordWrap(True)
            lb.setStyleSheet("color:#475569; font-size:13px;")
            self.extra.addWidget(lb)
            b._note_label = lb
        return b

    def _build_fields(self):
        h = self.host
        specs = [("機番（保存するファイルの名前になります）", h.e_machine), ("名前（測る人）", h.e_operator),
                 ("温度（℃）", h.e_temp)]
        if not h.e_model.text().strip():
            specs.insert(0, ("型式（例 RWE-200）", h.e_model))
        self._edits = []
        pend = []                                           # 名前・温度は横に2つ並べる（縦に並べると、会社PCの低い画面で右の札が下へはみ出した）
        for label, src in specs:
            lb = QtWidgets.QLabel(label)
            lb.setStyleSheet("color:#5A6876; font-size:13px;")
            e = QtWidgets.QLineEdit(src.text())
            e.setObjectName("fld")
            e.setMaximumWidth(340)
            self._fld_height(e)
            e.textChanged.connect(lambda t, src=src: src.setText(t))
            if src is h.e_model:
                e.editingFinished.connect(lambda: self._model_entered())
            self._edits.append(e)
            if src in (h.e_operator, h.e_temp):
                pend.append((lb, e))
                continue
            self.extra.addWidget(lb)
            self.extra.addWidget(e)
            if src is h.e_machine:
                self._build_fields_suffix()                 # 機番のすぐ下に末尾（通常画面と同じ並び。2026-12-12 利用者「末尾ないよ」）
        self._pair_pend = pend
        self._build_fields_more()

    @staticmethod
    def _fld_height(e):
        """入れる欄の高さを、字の高さから決める（決め打ちの 34・38px だと、字体によって字の下が切れた。2026-12-25）。"""
        try:
            if e.objectName() != "fld":
                e.setMaximumHeight(max(34, e.sizeHint().height()))
                return
            e.setStyleSheet("padding:2px 12px;")
            f = QtGui.QFont(e.font())                      # 欄はまだ窓に入っていない: 窓の決まり（#fld 21px・太字）の字で測る
            f.setPixelSize(21)
            f.setBold(True)
            e.setFixedHeight(int(QtGui.QFontMetrics(f).height() + 2 * 2 + 2 * 2 + 4))
        except Exception:
            pass

    def _add_pair_grid(self, items):
        """[(見出し, 入れる欄)…] を横2列で出す。"""
        if not items:
            return
        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(2)
        for i, (lb, e) in enumerate(items):
            e.setMaximumWidth(230)
            if isinstance(e, QtWidgets.QDateEdit):
                e.setMaximumHeight(34)
            if isinstance(e, QtWidgets.QLineEdit):
                self._fld_height(e)
            e.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            g.addWidget(lb, 0, i, QtCore.Qt.AlignBottom)
            g.addWidget(e, 1, i, QtCore.Qt.AlignTop)
        for _i in range(len(items)):
            g.setColumnStretch(_i, 1)
        box = QtWidgets.QWidget()
        box.setStyleSheet("background:transparent;")
        box.setLayout(g)
        g.setContentsMargins(0, 0, 0, 0)
        self.extra.addWidget(box)

    def _build_fields_suffix(self):
        """機番の末尾: 社内の表をこの画面に広げて出す。測る状態（種類・仮モーター・クランプ）から決まる記号は先に選んである。
        人は確かめて、違えば表を押して直す。通常画面と同じ表・同じ選び（suffix_sel）を使う。"""
        h = self.host
        if not hasattr(h, "make_suffix_panel"):
            return
        try:
            if not getattr(h, "_suffix_confirmed", False) and hasattr(h, "apply_auto_suffix"):
                h.apply_auto_suffix()                       # 人がまだ確かめていなければ、いまの状態から選び直す
            lb = QtWidgets.QLabel("")
            lb.setWordWrap(True)
            lb.setObjectName("save_name")
            lb.setStyleSheet("color:#17212B; font-size:14px; font-weight:700;")
            self.extra.addWidget(lb)
            panel = h.make_suffix_panel(self)
            panel.setTitle("機番の末尾（社内の表）: 自動で選んであります。違うときは表を押して直してください")
            panel.blockSignals(True)
            panel.setChecked(True)
            panel.blockSignals(False)
            panel.picker.setVisible(True)
            panel.picker.enable_fit()                       # 全部の列を見える幅に並べ、字は列に入る大きさにする
            # 表は初めはたたむ（開いたままだと、右の札を縦に 500px 以上押し出していた。会社PC 12-12）。自動で選んだ末尾は上の「保存する名前」に出ている
            tg = QtWidgets.QPushButton("末尾の表を開いて直す")
            tg.setObjectName("fallback")
            tg.setCursor(QtCore.Qt.PointingHandCursor)
            tg.setCheckable(True)

            def _toggle(on, panel=panel, tg=tg):
                # 表を開いている間は、左の「これから測る中身」を外して、表を横いっぱいに出す
                # （半分の幅だと1列 28px で、見出し・マスの字が切れ、右の2列が見えなかった。2026-12-25 ゆうさん「見えない」）
                self._suffix_wide = bool(on)
                self.art_wrap.setVisible(not on)
                panel.setVisible(bool(on))
                tg.setText("末尾の表を閉じる" if on else "末尾の表を開いて直す")
                if on:
                    QtCore.QTimer.singleShot(0, lambda: self._show_button(panel))
            tg.toggled.connect(_toggle)
            self._suffix_row = QtWidgets.QHBoxLayout()
            self._suffix_row.addWidget(tg)
            self.extra.addLayout(self._suffix_row)
            self._extra_widgets["suffix_toggle"] = tg
            panel.setVisible(False)
            self.extra.addWidget(panel)

            def _touched(*_a):
                h._suffix_confirmed = True                  # この画面の表で押した（はじめてモードは窓の中なので、ここで印を付ける）
                h.refresh_save_name()
                self._refresh_suffix_ok()
            panel.picker.changed.connect(_touched)
            ok = QtWidgets.QPushButton("この末尾でよい")
            ok.setObjectName("fallback")
            ok.setCursor(QtCore.Qt.PointingHandCursor)
            ok.clicked.connect(_touched)
            self._suffix_row.addWidget(ok)
            self._extra_widgets["suffix_ok"] = ok
            self._fields_suffix_panel = panel
            h.register_save_name_label(lb)
            self._refresh_suffix_ok()
        except Exception as e:
            self._notice = f"機番の末尾の表を出せませんでした: {e}"

    def _refresh_suffix_ok(self):
        b = self._extra_widgets.get("suffix_ok")
        if b is None:
            return
        try:
            done = bool(getattr(self.host, "_suffix_confirmed", False))
            b.setText("確かめました ✓" if done else "この末尾でよい")
        except RuntimeError:
            pass

    def _build_fields_more(self):
        """通常画面の測定情報にあって、ここに無かったもの: 日付・コメント（2026-12-12 突き合わせ）。"""
        h = self.host
        pend = []
        de = getattr(h, "e_date", None)
        if de is not None:
            lb = QtWidgets.QLabel("日付")
            lb.setStyleSheet("color:#5A6876; font-size:13px;")
            d = QtWidgets.QDateEdit(de.date())
            d.setDisplayFormat("yyyy-MM-dd")
            d.setCalendarPopup(True)
            d.setMaximumWidth(200)
            d.dateChanged.connect(lambda v, src=de: src.setDate(v))
            pend.append((lb, d))
        ce = getattr(h, "e_comment", None)
        if ce is not None:
            lb = QtWidgets.QLabel("コメント（任意）")
            lb.setStyleSheet("color:#5A6876; font-size:13px;")
            e = QtWidgets.QLineEdit(ce.text())
            e.setObjectName("fld")
            e.setMaximumWidth(340)
            e.textChanged.connect(lambda v, src=ce: src.setText(v))
            pend.append((lb, e))
        self._add_pair_grid(list(getattr(self, "_pair_pend", [])) + pend)
        self._pair_pend = []

    def _pick_center_state(self, state):
        self.ctx["ch_state"] = state
        self._next()

    def _go_center(self):
        if not self._unsaved_ok():
            return
        self.ctx["ch_state"] = "full"
        self._start_flow("center")

    def _open_center(self):
        data = getattr(self, "_rz_semi_data", None) if self.ctx.get("rz_center_back") else None     # 連続測定から来たとき: 直前に測ったセミの分割の結果を使う
        if data is not None:
            self.host.show_tilt_center(data=data)
        else:
            self.host.show_tilt_center()

    def _pick_meter(self, meter, params_in=False):
        """params_in: パラメータが機械に入っている。製品・伝票番号・パラメータの頁は出さない（2026-12-22 ゆうさん「パラメータ入ってるし」）。"""
        self.ctx["meter"] = meter
        self.ctx["params_in"] = bool(params_in)
        self.ctx["prog"] = "manual" if meter == "carto" else "auto"     # CARTO の通し測定が、自分のプログラムを送る
        self._next()

    def _carto_axis(self):
        """CARTO の窓に入れる回す軸の文字。アプリが決めた軸（ctx["axes"]）の傾斜の軸、傾斜と書いた軸が無く1つだけならその軸。無ければ空。"""
        axes = [(str(k or ""), str(a or "").upper()[:1]) for k, a in (self.ctx.get("axes") or []) if a]
        tilt = [a for k, a in axes if k == "傾斜"]
        if len(tilt) == 1:
            return tilt[0]
        return axes[0][1] if len(axes) == 1 else ""

    def _open_carto_run(self):
        try:
            self.host.easy_open_carto_run(axis=self._carto_axis(), offline=bool(self.ctx.get("offline_carto")))
        except Exception as e:
            self._notice = f"開けませんでした: {e}"
        self._refresh()

    def _load_rta(self):
        try:
            self.host.easy_load_rta()
        except Exception as e:
            self._notice = f"読み込めませんでした: {e}"
        self._refresh()

    def _open_past(self):
        try:
            self.host.easy_open_past()
        except Exception as e:
            self._notice = f"開けませんでした: {e}"
        self._refresh()

    def _open_folder(self):
        try:
            self.host.easy_open_folder()
        except Exception as e:
            self._notice = f"開けませんでした: {e}"
        self._refresh()

    def _print(self):
        try:
            self.host.easy_print()
        except Exception as e:
            self._notice = f"印刷できませんでした: {e}"

    def _pdf(self):
        try:
            self.host.easy_pdf()
        except Exception as e:
            self._notice = f"PDFにできませんでした: {e}"

    # ------------------------------------------------------------ アラーム（① 一覧 → ② 意味とやること → ③ 確かめる → ④ 記録）
    # 機械から読むだけ。PC からアラームを消す（リセットする）ことはしない。
    _alarm_return = None             # open_alarm で飛んできたとき、もどる先 (手順の番号, 流れ, 履歴)

    def _alarm_settings(self):
        return getattr(self.host, "settings", None) or {}

    def _alarm_db(self):
        from . import fanuc_alarms
        p = self._alarm_settings().get("fanuc_alarm_csv")
        try:
            if p:
                from pathlib import Path
                from .settings import app_dir
                if not Path(p).is_absolute():
                    p = str(app_dir() / p)
            return fanuc_alarms.load_alarms(p or None)
        except Exception:
            return fanuc_alarms.load_alarms()

    def _alarm_log_path(self):
        """アラーム記録.csv の場所（PC 側。マスタの外）。試験では差しかえる。"""
        from . import alarm_watch
        from .settings import app_dir
        return app_dir() / alarm_watch.RECORD_FILE

    def _alarm_allowed(self):
        from . import focas_ops
        return focas_ops.allowed_codes(self._alarm_settings())

    def _ignore_unit(self):
        return str(self.ctx.get("unit") or "")

    def _alarm_all(self):
        from . import alarm_watch
        return alarm_watch.normalize(self.st.get("alarms"))

    def _alarm_now(self):
        """出すアラーム（無視中のものは除く。無視中は _alarm_hidden）。"""
        from . import easy_machine_in
        return easy_machine_in.split_alarms(self._alarm_all(), self._alarm_settings(), self._ignore_unit())[0]

    def _alarm_hidden(self):
        from . import easy_machine_in
        return easy_machine_in.split_alarms(self._alarm_all(), self._alarm_settings(), self._ignore_unit())[1]

    def _alarm_ignore(self, code):
        from . import easy_machine_in
        easy_machine_in.add_ignore(self._alarm_settings(), self._ignore_unit(), code)
        self._alarm_save_settings()
        self._al["key"] = None
        self._alarm_sync()
        self._refresh()

    def _alarm_unignore(self, code):
        from . import easy_machine_in
        easy_machine_in.remove_ignore(self._alarm_settings(), self._ignore_unit(), code)
        self._alarm_save_settings()
        self._al["key"] = None
        self._alarm_sync()
        self._refresh()

    def _alarm_save_settings(self):
        """無視の一覧を設定に残す（試験では差しかえる）。"""
        try:
            self.host.easy_save_settings()
        except Exception:
            pass

    def _alarm_unread(self):
        """つながっているのに、アラームを読めなかった（None）。「アラームなし」とは別。"""
        return bool(self.st.get("online")) and self.st.get("alarms") is None

    def _al_label(self, style="", wrap=True):
        lb = QtWidgets.QLabel("")
        lb.setWordWrap(wrap)
        if style:
            lb.setStyleSheet(style)
        return lb

    def _build_alarm(self):
        """① いま機械に出ているアラームの一覧 ② 意味とやること ③ やったあと確かめる ④ 直ったら記録。
        番号を打って調べることも、今までどおりできる。"""
        self._al = {"sel": None, "snap": [], "key": None, "pic": None, "asked": set(), "fixed": None, "remedy": ""}
        self.lbl_alarm_head = self._al_label("font-size:16px; font-weight:bold; color:#17212B;")
        self.extra.addWidget(self.lbl_alarm_head)
        self.alarm_scroll = QtWidgets.QScrollArea()          # 最大 10 件。画面が伸びないように、高さを決める
        self.alarm_scroll.setWidgetResizable(True)
        self.alarm_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.alarm_scroll.setMaximumHeight(130)
        self.alarm_scroll.setMinimumHeight(78)
        self.alarm_box = QtWidgets.QWidget()
        self.alarm_list = QtWidgets.QVBoxLayout(self.alarm_box)
        self.alarm_list.setContentsMargins(0, 0, 0, 0)
        self.alarm_list.setSpacing(4)
        self.alarm_scroll.setWidget(self.alarm_box)
        self.extra.addWidget(self.alarm_scroll)
        self.b_al_read = QtWidgets.QPushButton("もう一度読む")
        self.b_al_read.setObjectName("sub")
        self.b_al_read.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_al_read.clicked.connect(self._alarm_reread)
        self.extra.addWidget(self.b_al_read)
        self.lbl_al_big = self._al_label("font-size:20px; font-weight:900; color:#17212B; background:#FFF3CF; "
                                         "border-radius:8px; padding:8px 12px;")
        self.lbl_al_big.setVisible(False)
        self.extra.addWidget(self.lbl_al_big)
        self.lbl_alarm = self._al_label()
        self.lbl_alarm.setObjectName("line")
        self.extra.addWidget(self.lbl_alarm)
        self.b_al_ignore = QtWidgets.QPushButton("この機械では無視する")
        self.b_al_ignore.setObjectName("sub")
        self.b_al_ignore.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_al_ignore.clicked.connect(lambda: self._al["sel"] and self._alarm_ignore(self._al["sel"]["code"]))
        self.b_al_ignore.setVisible(False)
        self.extra.addWidget(self.b_al_ignore)
        self.b_al_check = self._act_button("やりました。確かめる ▶", self._alarm_check)
        self.b_al_check.setVisible(False)
        self.lbl_al_result = self._al_label("font-size:15px; font-weight:bold; color:#17212B;")
        self.lbl_al_result.setVisible(False)
        self.extra.addWidget(self.lbl_al_result)
        self.al_ask = QtWidgets.QWidget()                      # ④ 直ったら1回だけ聞く
        ak = QtWidgets.QVBoxLayout(self.al_ask)
        ak.setContentsMargins(0, 0, 0, 0)
        ak.setSpacing(6)
        self.al_ask_title = self._al_label("font-size:15px; font-weight:bold; color:#16864C;")
        ak.addWidget(self.al_ask_title)
        self.b_al_fix_std = QtWidgets.QPushButton("")
        self.b_al_fix_std.setObjectName("act")
        self.b_al_fix_std.clicked.connect(self._alarm_fix_std)
        ak.addWidget(self.b_al_fix_std)
        self.e_al_fix = QtWidgets.QLineEdit()
        self.e_al_fix.setObjectName("fld")
        self.e_al_fix.setPlaceholderText("ほかのやり方なら、ここに一言（例: 非常停止を押して、もどした）")
        ak.addWidget(self.e_al_fix)
        row = QtWidgets.QHBoxLayout()
        b_free = QtWidgets.QPushButton("この一言で記録する")
        b_free.setObjectName("back")
        b_free.clicked.connect(self._alarm_fix_free)
        b_skip = QtWidgets.QPushButton("記録しない")
        b_skip.setObjectName("sub")
        b_skip.clicked.connect(self._alarm_fix_skip)
        row.addWidget(b_free)
        row.addWidget(b_skip)
        row.addStretch(1)
        ak.addLayout(row)
        self.al_ask.setVisible(False)
        self.extra.addWidget(self.al_ask)
        lb = QtWidgets.QLabel("番号を打って調べる（例 PS0010。機械の画面に出ています）")
        lb.setStyleSheet("color:#5A6876; font-size:13px;")
        self.extra.addWidget(lb)
        e = QtWidgets.QLineEdit()
        e.setObjectName("fld")
        e.setMaximumWidth(340)
        self.extra.addWidget(e)
        self.e_alarm = e
        e.textChanged.connect(self._alarm_search)
        self._alarm_sync()
        first = next((a for a in self._alarm_now() if not self._alarm_is_normal(a)), None)
        if first is not None:                         # 機械に出ているものがあれば、最初から意味を出す
            self._alarm_pick(first)
        else:
            self._alarm_search("")

    def _alarm_is_normal(self, a):
        from . import alarm_watch
        return alarm_watch.is_normal(a, self._alarm_allowed())

    def _alarm_sync(self):
        """① 一覧を、いまの機械の様子に合わせる（変わったときだけ作り直す。打っている字は消さない）。"""
        if not hasattr(self, "_al") or not hasattr(self, "alarm_list"):
            return
        now = self._alarm_now()
        online = bool(self.st.get("online"))
        unread = self._alarm_unread()
        hidden = self._alarm_hidden()
        key = (online, unread) + tuple((a["code"], a["text"], a["axis"]) for a in now) + tuple(a["code"] for a in hidden)
        if key == self._al["key"]:
            return
        self._al["key"] = key
        while self.alarm_list.count():
            w = self.alarm_list.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        if not online:
            self.lbl_alarm_head.setText("機械につながっていません（電源と LAN ケーブル）")
        elif unread:
            self.lbl_alarm_head.setText("アラームを読めませんでした（「もう一度読む」を押してください）")
        elif not now:
            self.lbl_alarm_head.setText("いま機械に出ているアラームは、ありません")
        else:
            self.lbl_alarm_head.setText(f"いま機械に出ているアラーム {len(now)} 件（押すと、意味とやることが出ます）")
        for a in (now if online else []):
            normal = self._alarm_is_normal(a)
            axis = f"（軸 {a['axis']}）" if a.get("axis") else ""
            b = QtWidgets.QPushButton(f"{'●' if normal else '▲'} {a['code']}{axis}　{a['text']}")
            b.setObjectName("back")
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setStyleSheet("text-align:left; font-size:14px; padding:6px 12px;")
            b.clicked.connect(lambda _=False, a=a: self._alarm_pick(a))
            self.alarm_list.addWidget(b)
        if online and now:
            leg = self._al_label("color:#5A6876; font-size:12px;")
            leg.setText("▲ 異常　● 異常ではない")
            self.alarm_list.addWidget(leg)
        for a in (hidden if online else []):                # 無視中: 小さな灰色の1行（消さない。やめられる）
            row = QtWidgets.QWidget()
            hl = QtWidgets.QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            gl = self._al_label("color:#5A6876; font-size:12px;")
            gl.setText(f"無視中: {a['code']}")
            hl.addWidget(gl)
            bu = QtWidgets.QPushButton("無視をやめる")
            bu.setObjectName("sub")
            bu.clicked.connect(lambda _=False, c=a["code"]: self._alarm_unignore(c))
            hl.addWidget(bu)
            hl.addStretch(1)
            self.alarm_list.addWidget(row)
        self.alarm_list.addStretch(1)

    def _alarm_reread(self):
        """もう一度読む（読む係が持っている、いちばん新しい値に合わせる）。"""
        if self.poller is not None:
            try:
                self.st = self.poller.state()
            except Exception:
                pass
        self._al["key"] = None
        self._alarm_sync()
        self._refresh()

    def _alarm_pick(self, a):
        """② 1件を選んだ: 意味・原因・やること。ここで「いまの一覧」を覚えておく（③ で比べる）。"""
        from . import alarm_watch as AW
        self._al.update(sel=a, snap=self._alarm_now(), pic=None, remedy="")
        self.lbl_al_result.setVisible(False)
        self.al_ask.setVisible(False)
        code, text = a["code"], a["text"]
        lines = []
        normal = self._alarm_is_normal(a)
        if normal:
            lines.append(AW.NORMAL_NOTE + "。")
        else:
            fix = AW.last_fix(self._alarm_log_path(), code)
            if fix:
                lines.append(f"前はこれで直りました: {fix}")
            res = AW.lookup(self._alarm_db(), code, text)
            if res["known"]:
                x = res["exact"][0]
                lines.append(f"{x.get('code', '')}  {x.get('title', '')}")
                lines.append(f"原因: {x.get('cause', '')}")
                lines.append(f"やること: {x.get('remedy', '')}")
                self._al["remedy"] = x.get("remedy", "")
            else:
                lines.append(f"{AW.UNKNOWN_NOTE}。上の「機械の画面の文字」を見て、機械メーカーの資料で確かめてください。")
                for x in res["near"][:2]:
                    lines.append(f"{AW.NEAR_LABEL}: {x.get('code', '')}  {x.get('title', '')}（{x.get('remedy', '')}）")
            self._al["pic"] = AW.remedy_art(code, text)
        self.lbl_al_big.setText(f"機械の画面の文字（{code}）\n{text}" if text else f"{code}")
        self.lbl_al_big.setVisible(True)
        self.lbl_alarm.setText("\n".join(lines))
        self.b_al_check.setVisible(not normal)
        self.b_al_ignore.setVisible(not normal)
        self.b_al_ignore.setText("この機械では無視する" if self._ignore_unit() else "全部の機械で無視する")
        self.e_alarm.blockSignals(True)
        self.e_alarm.setText("")
        self.e_alarm.blockSignals(False)
        self._refresh()

    def _alarm_check(self):
        """③ やったあと、読み直して比べる。消えた ✓／まだ出ている／新しく出た。"""
        from . import alarm_watch as AW
        sel = self._al.get("sel")
        if sel is None:
            return
        self._alarm_reread()
        if not self.st.get("online"):
            self.lbl_al_result.setText("機械につながっていません（電源と LAN ケーブル）。つながってから、もう一度押してください。")
            self.lbl_al_result.setVisible(True)
            return
        if self._alarm_unread():                          # 読めていない: 直ったとも、まだとも言わない
            self.lbl_al_result.setText("アラームを読めませんでした（「もう一度読む」を押してください）。")
            self.lbl_al_result.setVisible(True)
            self.al_ask.setVisible(False)
            return
        d = AW.alarm_diff(self._al["snap"], self._alarm_now())

        def bad(lst):
            return [a for a in lst if not self._alarm_is_normal(a)]
        gone, still, new = bad(d["gone"]), bad(d["still"]), bad(d["new"])
        lines = [f"消えました ✓  {a['code']}" for a in gone]
        lines += [f"まだ出ています  {a['code']}  {a['text']}" for a in still]
        lines += [f"新しく出ました  {a['code']}  {a['text']}" for a in new]
        if not still and not new:
            lines.append("直りました。")
        else:
            lines.append("まだ残っています。「やること」をもう一度見て、機械で試してください（アプリからは消せません）。")
        self.lbl_al_result.setText("\n".join(lines))
        self.lbl_al_result.setVisible(True)
        fixed = next((a for a in gone if a["code"] == sel["code"]), None) or (gone[0] if gone else None)
        if not still and not new and fixed is not None and fixed["code"] not in self._al["asked"]:
            self._alarm_ask(fixed)

    def _alarm_ask(self, a):
        """④ 全部消えたら1回だけ聞く: どれで直りましたか。"""
        self._al["fixed"] = a
        self._al["asked"].add(a["code"])
        self.al_ask_title.setText(f"どれで直りましたか（{a['code']}）。次に同じアラームが出たとき、最初に出します。")
        rem = self._al.get("remedy") or ""
        self.b_al_fix_std.setText(f"「やること」のとおりにしたら直りました\n{rem}" if rem else "")
        self.b_al_fix_std.setVisible(bool(rem))
        self.e_al_fix.setText("")
        self.al_ask.setVisible(True)

    def _alarm_fix_std(self):
        self._alarm_record(self._al.get("remedy") or "")

    def _alarm_fix_free(self):
        t = self.e_al_fix.text().strip()
        if not t:
            self.e_al_fix.setFocus()
            return
        self._alarm_record(t)

    def _alarm_fix_skip(self):
        self.al_ask.setVisible(False)

    def _alarm_record(self, did):
        from . import alarm_watch as AW
        a = self._al.get("fixed")
        if a is None:
            return
        em = getattr(self.host, "e_machine", None)
        try:
            AW.append_record(self._alarm_log_path(), {
                "機番": em.text() if em is not None else "", "CNC ID": self.st.get("cnc_id") or "",   # CNC ID は読む係がまだ出さない（空）
                "番号": a["code"], "機械の文字": a["text"], "やったこと": did, "結果": AW.RESULT_FIXED})
            msg = "記録しました。次に同じ番号が出たら、この直し方を最初に出します。"
        except Exception as e:
            msg = f"記録できませんでした: {e}"
        self.al_ask.setVisible(False)
        self.lbl_al_result.setText(self.lbl_al_result.text() + "\n" + msg)

    def _alarm_search(self, q):
        """番号を打って調べる（機械につながっていなくても使える）。ぴったり同じ番号を先に出す。"""
        from . import fanuc_alarms, alarm_watch as AW
        q = q.strip()
        self.b_al_check.setVisible(False)
        self.lbl_al_result.setVisible(False)
        self.al_ask.setVisible(False)
        self.lbl_al_big.setVisible(False)
        self._al["sel"], self._al["pic"] = None, None
        if not q:
            self.lbl_alarm.setText("番号を入れてください。")
            return
        if self._alarm_typed_normal(q):
            self.lbl_alarm.setText(AW.NORMAL_NOTE + "。")
            return
        try:
            rows = self.host.easy_alarm_info(q)
        except Exception as e:
            self.lbl_alarm.setText(f"調べられませんでした: {e}")
            return
        exact = [r for r in rows if fanuc_alarms.is_exact_code({"code": r[0]}, q)]
        if exact:
            code, title, cause, remedy = exact[0]
            self.lbl_alarm.setText(f"{code}  {title}\n原因: {cause}\nやること: {remedy}")
            return
        letters, num = fanuc_alarms._split_code(q)
        prefixes = {fanuc_alarms._split_code(a.get("code", ""))[0] for a in self._alarm_db()}
        looks_code = (letters in prefixes and num is not None) or q.isdigit()
        if looks_code:                                     # 「PS0010」のような番号: ぴったりは無い
            near = "".join(f"\n{AW.NEAR_LABEL}: {r[0]}  {r[1]}" for r in rows[:2])
            self.lbl_alarm.setText(f"{AW.UNKNOWN_NOTE}。機械の画面の文字を見て、機械メーカーの資料で確かめてください。{near}")
            return
        if not rows:
            self.lbl_alarm.setText("見つかりませんでした。通常の画面の「アラーム検索」で、ことばでも探せます。")
            return
        code, title, cause, remedy = rows[0]
        self.lbl_alarm.setText(f"{code}  {title}\n原因: {cause}\nやること: {remedy}")

    def _alarm_typed_normal(self, q):
        """打った番号が、異常ではないアラーム（SW0100 など）か。"""
        from . import fanuc_alarms
        want = fanuc_alarms._split_code(q)
        if not want[0] or want[1] is None:
            return False
        return any(fanuc_alarms._split_code(c) == want for c in self._alarm_allowed())

    def open_alarm(self):
        """どの手順からでも、アラームの手順へ飛ぶ。「もとの手順にもどる」で、飛ぶ前の手順へもどる。"""
        if STEPS[self.i]["id"] == "alarm_look":
            return
        prev = (self.i, self.flow, list(self.history))
        self.flow = "alarm"
        self.history = prev[2] + [self.i]
        self._alarm_return = prev
        self._enter(INDEX["alarm_look"])
        if STEPS[self.i]["id"] != "alarm_look":            # 書き込み中などで移れなかった: 元のまま
            self.flow, self.history, self._alarm_return = prev[1], prev[2], None

    def _alarm_back(self):
        r, self._alarm_return = self._alarm_return, None
        if not r:
            self._back()
            return
        i, flow, hist = r
        self.flow, self.history = flow, hist
        self._enter(i)

    def _model_entered(self):
        try:
            self.host.on_model_entered()
        except Exception:
            pass

    def _refresh(self):
        """毎回（0.5秒ごと）: 絵・機械の様子・「次へ」を、いまの状態に合わせる。"""
        s = STEPS[self.i]
        sid = s["id"]
        c = self._all_ctx()
        st = self.st
        if c.get("no_machine") and not c.get("handoff"):   # 機械につながない道（駆動装置・そのほか）: 機械が見えていても、読んだ値を出さず、手順は人が「やりました」で進める
            st = dict(st, online=False)
        if sid == "home":                            # 入り口: 絵のタイルだけ
            for w in (self.right_scroll, self.art_wrap, self.embed, self.wide, self.status, self.b_next, self.b_back, self.b_pause, self.b_words, self.b_alarm, self.b_skip, self.lbl_count, self.bar):
                w.setVisible(False)
            self.b_edit_steps.setVisible(True)
            self.foot_fill.setVisible(True)
            self.home.setVisible(True)
            self._fill_recent()
            self.b_back.setEnabled(False)
            return
        if sid == "alarm_look":
            self._alarm_sync()
        self.home.setVisible(False)
        self.b_edit_steps.setVisible(False)
        self.foot_fill.setVisible(False)
        self.bar.setVisible(True)
        self.b_back.setVisible(True)
        self.b_pause.setVisible(True)
        self.b_words.setVisible(True)
        self._update_alarm_button()
        inside = (sid == "machine_in" and self._wiz is not None) or (sid == "finish" and getattr(self, "_pitch_panel", None) is not None)
        wide = self._wide_on(sid)                    # 測っています／こういう結果でした: 横いっぱい（本物のグラフ）
        self._update_status(c, st)
        self.status.setVisible(self.flow != "center")
        self.right_scroll.setVisible(not inside and not wide)
        self.art_wrap.setVisible(not inside and not wide
                                 and not (sid == "fields" and getattr(self, "_suffix_wide", False)))      # 保存の段は、機番の末尾の表を広く見せるため、左の絵を外す
        self.embed.setVisible(inside)
        self.wide.setVisible(wide)
        # 専用の画面（MachineInPanel）の中は、「何で回しますか」の「そのほか」が飛ばす入口（案5）。下の小さい入口は、専用の画面が無いときだけ
        self.b_skip.setVisible(sid == "machine_in" and not c.get("handoff") and self.flow == "measure"
                               and type(self._wiz).__name__ != "MachineInPanel" and getattr(self._wiz, "page", "") != "drive")
        self.b_next.setVisible(not inside)
        self.lbl_count.setVisible(not inside)
        if inside:                                   # 中のかんたん作成の操作（入れる・押す）はそのまま。案内は絵と短い言葉
            self._update_strip()
            self.b_back.setEnabled(bool(self.history))
            self._set_bar()
            return
        done = easy_flow.done_now(sid, st, c, self.track) or (self.manual and s["kind"] == "machine")
        # 手順の絵
        ph = (self._phase % 2) * 0.9
        self._set_art(s, st, c, done, ph)
        self._look_art(s, sid, c)
        # 機械の様子（読めたものだけ）
        wl = easy_flow.watch_line(sid, st, c, self.track)
        if c.get("no_machine") and not c.get("handoff"):
            wl = None
        if self._notice:
            wl = ("ok" if self._notice == getattr(self, "_notice_ok", None) else "stop", self._notice)
        if sid == "measuring":
            cur, total = c.get("count") or (0, 0)
            wl = ("wait", f"{cur} ／ {total} か所" if total else "値を待っています…")
            # 測っている途中で機械が止まった・見えなくなった: 知らせる（洗い出し F5・F7）。測った値は画面に残っている（保存はまだ）
            if (st or {}).get("online"):
                self._meas_online = True
                if (st or {}).get("alarm"):
                    wl = ("stop", f"{cur} ／ {total} か所。機械がアラームで止まりました。測ったところまでは画面に残っています（保存はまだです）。"
                                  "上の「アラーム」で意味を見られます。")
            elif getattr(self, "_meas_online", False):
                wl = ("stop", f"{cur} ／ {total} か所。機械とつながらなくなりました（電源が切れたか、LAN が外れました）。"
                              "測ったところまでは画面に残っています（保存はまだです）。")
            if wide:
                try:
                    self.v_measure.refresh(self.host, c)
                except Exception as e:
                    self._notice = f"グラフを描けませんでした: {e}"
            if c.get("finished") and not self._pending_next:
                self._pending_next = True
                QtCore.QTimer.singleShot(1200, self._after_measuring)
        if wide and sid in ("summary", "view_result"):
            try:
                if sid == "summary":
                    self.v_summary.refresh(self.host, c.get("ng", 0), c.get("has_spec", False), c.get("ng_items") or [])
                else:
                    self.v_summary.refresh(self.host, c.get("view_ng", 0), c.get("view_spec", False),
                                           c.get("view_ng_items") or [], can_remeasure=False)
            except Exception as e:
                self._notice = f"結果を出せませんでした: {e}"
        if sid == "start1" and not c.get("capturing") and not self._notice:
            wl = ("wait", "PC の取込を始めています…")
        if sid in ("start1", "start2", "measuring") and (st or {}).get("stall") and not (wl and wl[0] == "stop"):
            wl = ("stop", st["stall"])             # 運転中なのに軸が動かない: 理由（オーバーライド 0% など）を大きく言う
        nd_bad = bool(sid in ("override", "start1", "start2", "measuring") and self.flow == "measure"
                      and not (self.ctx.get("offline_go") or self.ctx.get("no_machine")) and self.ctx.get("meter", "nd287") == "nd287"
                      and c.get("nd_ok") is False and not c.get("nd_dummy"))
        self.b_nd.setVisible(nd_bad)
        if nd_bad and not (wl and wl[0] == "stop"):
            wl = ("stop", "角度を読む表示器（ND287）が PC につながっていません。下の「角度を読む表示器につなぐ」を押してください。"
                          "（つながるまで、機械の起動は押さないでください）")
        self._sound_feed(sid, wl, c)
        if wl:
            bg, fg = WATCH_COLORS[wl[0]]
            self.lbl_watch.setStyleSheet(f"background:{bg}; color:{fg};")
            self.lbl_watch.setText(("● " if wl[0] == "wait" and self._phase % 2 else "● ") + wl[1])
            self.lbl_watch.setVisible(True)
        else:
            self.lbl_watch.setVisible(False)
        # 機械から読めないときだけ、人が押す小さなボタン
        import time
        d = s.get("detect")
        waited = time.time() - self._entered_at
        offline_go = bool(self.ctx.get("offline_go") or self.ctx.get("no_machine")) and not st["online"]   # つながらないまま進むと決めたあと: 機械の手順は、待たずに人が押せる
        if d == "online":                                      # 電源: 機械が見えないまま待ちつづけない
            show_manual = bool(s["kind"] == "machine" and not done and not st["online"] and waited > FALLBACK_SEC)
            self.b_manual.setText(OFFLINE_TEXT)
            self._lan_show(show_manual)
        else:
            bl_unknown = (d == "backlash_zero" and st["online"]            # 測る軸が分からない・読んだのに値が取れない → 人が操作盤で見て押す
                          and (not c.get("ws_axes") or (st.get("backlash") is not None
                                                        and easy_flow.backlash_state(c.get("ws_axes"), st.get("backlash"))[0] == "unknown")))
            show_manual = bool(s["kind"] == "machine" and d and not done
                               and (not easy_flow.can_detect(d, st) and st["online"] or bl_unknown or waited > FALLBACK_SEC or offline_go
                                    or (str(d).startswith("aut_") and st["online"] and waited > FALLBACK_MISMATCH_SEC)))
            self.b_manual.setText(MANUAL_TEXT)
        self.b_manual.setVisible(show_manual)
        # 「次へ」
        no_detect = s["kind"] == "machine" and not d
        nx = self.b_next
        label, go, enabled = "次へ ▶", False, False
        if sid in ("machine_in", "result"):
            label = "次へ ▶"
            enabled = bool(done)
        elif sid == "measuring":
            label, enabled = "測り終わるまで待ちます", False
        elif sid == "summary":
            label, go, enabled = "保存へ進む ▶", True, True
        elif sid == "finish":
            label, go, enabled = ("次の測定へ ▶" if c.get("next_mode") else "ホームへ"), True, True
            if self.rz is not None and not self.ctx.get("rz_return_mode"):
                b = self._rz_finish_lines()[2]
                if b:
                    label = b
        elif sid == "cond_done" and self.ctx.get("cond_return") is not None:
            label, go, enabled = "測る手順へ ▶", True, True      # 先へ進む大きいボタンが「◀ もどる」だった（2026-12-13 流れの写真）
        elif sid == "alarm_look" and getattr(self, "_alarm_return", None):
            label, go, enabled = "もとの手順にもどる", True, True
        elif sid in ("output", "alarm_look", "prog_done", "cond_done"):
            label, go, enabled = "ホームへ", True, True
        elif sid == "rn_run":
            label, go, enabled = "次へ ▶", True, True
        elif sid == "open_past":
            label, enabled = "次へ ▶", bool(c.get("has_data"))
            go = enabled
        elif no_detect:
            label, enabled = "やりました ▶", True
        elif sid in ("meter", "ch_state", "ch_run") or (sid == "rn_done" and self.flow == "measure"):
            label, enabled = "次へ ▶", True
        elif s["kind"] == "info":
            label, enabled = s.get("button") or "次へ ▶", True
        else:
            enabled = bool(done)
            go = enabled
        if sid == "cond_div" and self.ctx.get("cond_tilt") and self._range_pending():
            label, enabled, go = "どこから・どこまでを入れてください", False, False
        if sid == "machine_in" and done:
            go = True
        if nd_bad:                                   # 表示器につながるまで、起動の頁へ進めない（同じ頁で、つながれば自分で押せるようになる）
            enabled = False
            self.b_manual.setVisible(False)
        if not enabled:                              # 点線のボタンには、何を待っているかを書く
            det = str(s.get("detect") or "")
            if sid == "result":
                label = "保存すると進めます"
            elif (s["kind"] == "machine" and label == "次へ ▶" and not self.manual and not nd_bad and st.get("online")
                  and not show_manual and (det == "running" or det in easy_flow.AUTO_NEXT_DETECTS)):
                label = "押すと、自動で進みます" if det == "running" else "できると、自動で進みます"
        nx.setText(label)
        nx.setEnabled(enabled)
        easy_look.settle_primary(self.right_w, nx)
        if nx.property("go") != go:
            nx.setProperty("go", go)
            nx.style().unpolish(nx)
            nx.style().polish(nx)
        act = self._extra_widgets.get("act") if hasattr(self, "_extra_widgets") else None
        if act is not None:
            if sid == "machine_in":
                act.setEnabled(not done)
            if sid == "result":
                act.setEnabled(not done)
            if sid == "ws_backlash":
                act.setEnabled(easy_flow.backlash_state(c.get("ws_axes"), (st or {}).get("backlash"))[0] != "zero")
        self.b_back.setEnabled(bool(self.history))
        shown = [x for x in range(len(STEPS)) if x == self.i or (self.flow in STEPS[x]["fl"] and easy_flow.needed(STEPS[x]["id"], st, c))]
        # 済んだ手順が数から抜けて「2／5」の次が「2／4」になっていた（2026-12-13 流れの写真）。一度出した手順は数に残す
        if self.i == 0 or not hasattr(self, "_count_seen"):
            self._count_seen = {}
        seen = self._count_seen.setdefault(self.flow, set())
        seen.update(x for x in shown if self.flow in STEPS[x]["fl"])
        shown = sorted(set(shown) | seen)
        self.lbl_count.set_full(easy_flow.chapter_count(self.i, self.flow, shown))     # 「測る準備　2 ／ 4」（全体の通し番号は数が変わるのでやめた）
        self._set_bar()

    def _set_bar(self):
        f = self.flow if self.flow in easy_flow.FLOWS else "measure"
        chapters = easy_flow.FLOWS[f]["chapters"]
        if f == "cond" and self.ctx.get("cond_once_flow"):
            chapters = tuple("今回だけ" if c == "登録" else c for c in chapters)   # 登録しないのに「登録」の段が進んでいた（洗い出し B10）
        cur = STEPS[self.i]["fl"].get(f, 0)
        # 流れごとに覚える（測り方を決める流れへ寄り道してもどったとき、通った「用意」が灰色になっていた。2026-12-13）
        if self.i == 0 or not hasattr(self, "_bar_seen"):
            self._bar_seen = {}
        seen = self._bar_seen.setdefault(f, set())
        seen.add(cur)
        prog = list(easy_flow.chapter_progress(self.i, f))
        w = self._wiz
        if type(w).__name__ == "MachineInPanel" and STEPS[self.i]["id"] == "machine_in" and 0 <= cur < len(prog):
            try:                                           # 専用の画面の中: 伝票番号→号機→つなぐ→…の進みを、この章の棒に出す
                from .easy_machine_in_ui import PAGES as _PG
                prog[cur] = max(prog[cur], _PG.index(w.page) / max(1, len(_PG)))
            except Exception:
                pass
        self.bar.set_progress(prog, cur, chapters,
                              skipped=({c for c in range(cur) if c not in seen} if cur < len(chapters) - 1 else set()))   # 終わりの章では、通らなかった章も緑（終わった印）

    def _update_strip(self):
        w = self._wiz
        if type(w).__name__ == "MachineInPanel":
            self.strip.setVisible(False)
            return
        self.strip.setVisible(True)
        try:
            b = w.guide_brief()
        except Exception:
            return
        br = easy_flow.wizard_brief(b["step"], b["kind"], b["text"], b["missing"], b["done"])
        A = easy_art
        ph = (self._phase % 2) * 0.9
        pic = br["pic"]
        label = "機械に入れています" if b["step"] == 3 else "測定プログラムを入れます"
        if pic == "product":
            svg = A.product(not b["missing"])
        elif pic == "table":                       # 傾斜の作業（センタハイト・傾斜の準備・傾斜を測る）は、傾斜の絵（2026-12-26）
            tilt = self.flow == "center" or sid.startswith("ws_") or bool(c.get("tilt"))
            svg = A.axis_kind_pic("傾斜") if tilt else A.table_picture()
        elif pic == "power":
            svg = A.power(False, True, ph)
        elif pic == "scene":
            svg = A.scene()
        elif pic == "estop":
            svg = A.estop(False, ph)
        elif pic == "estop_press":
            svg = A.estop_press(False, ph)
        elif pic == "auto_done":
            svg = A.auto(True, "入りました")
        else:
            svg = A.auto(br["kind"] == "done", label)
        self.v_strip.set_svg(svg)
        self.lbl_s_title.setText(f"{br['title']}")
        bg, fg = WATCH_COLORS["wait" if br["kind"] == "do" else br["kind"]]
        if br["kind"] == "do":
            bg, fg = "#FFF3CF", "#7A5200"
        self.lbl_s_say.setStyleSheet(f"background:{bg}; color:{fg};")
        self.lbl_s_say.setText(br["say"])
        self.lbl_s_detail.setText(br["detail"])
        self.lbl_s_detail.setVisible(bool(br["detail"]))

    # ------------------------------------------------------------ 手順の文・写真を直す画面（2026-12-15）
    def eventFilter(self, obj, ev):
        if obj is getattr(self, "right_w", None) and getattr(self, "lbl_no", None) is not None and ev.type() == QtCore.QEvent.Resize:
            self._place_no()
        return super().eventFilter(obj, ev)

    def _place_no(self):
        return                                              # 題の帯の中に置いたので、位置合わせは要らない

    def _app_settings(self):
        st = getattr(self.host, "settings", None)
        return st if isinstance(st, dict) else {}

    def _load_step_rows(self):
        try:
            from .settings import app_dir
            return easy_steps_store.load_for_run(self._app_settings(), getattr(self, "photo_base", None) or app_dir())
        except Exception:
            return {}                                      # 読めなければ元の文で動く（止まらない）

    def _step_photo_dir(self):
        return Path(self._photo_base()) / "はじめて写真"

    def _add_step_photos(self, sid, ov):
        """直した写真（2枚目以降は、右の列に並べる。1枚目は絵の場所に出す: _refresh の _step_photo_path）。"""
        self._step_photo = None
        from . import easy_photo_marks
        marks = list(ov.get("photo_marks") or []) + [[]] * 3
        files = [(easy_steps_store.photo_file(self._step_photo_dir(), n), cap, marks[i]) for i, (n, cap) in enumerate(ov["photos"])]
        files = [(easy_photo_marks.marked_path(p, mk) if p is not None else None, cap) for p, cap, mk in files]       # 印（丸・矢印・番号）を重ねる。元の写真は変えない
        files = [(p, cap) for p, cap in files if p is not None]
        if not files:
            return
        self._step_photo = files[0][0]
        if ov["photo_first"]:
            self.show_photo = True
        if files[0][1]:
            self._small_note(files[0][1])
        for p, cap in files[1:]:
            pm = QtGui.QPixmap(str(p))
            if pm.isNull():
                continue
            im = QtWidgets.QLabel()
            im.setPixmap(pm.scaledToWidth(360, QtCore.Qt.SmoothTransformation))
            self.extra.addWidget(im)
            self._extra_widgets["step_photo_%s" % p.name] = im
            if cap:
                self._small_note(cap)

    def _step_marks(self, sid, c):
        """直した文の {印} に入れる、いまの値（アプリが文を作る手順。easy_steps_store.TEMPLATED と同じ名前）。"""
        axes = lambda xs: "・".join(f"{a}軸" for a in xs)
        if sid == "axis_on":
            return {"軸": axes([a for _k, a in self._axis_on_axes()])}
        if sid == "axis_off":
            return {"測らない軸": axes(self._axis_gate_other()), "測る軸": axes(self._axis_gate_used())}
        if sid == "jog_origin":
            return {"軸": axes([a for _k, a in (self.ctx.get("axes") or []) if a])}
        if sid == "prog_select":
            return {"プログラム": flow_guide._o((c.get("programs") or ())[:1])}
        if sid == "result":
            return {"件数": c.get("ng", 0)}
        if sid == "finish":
            import ntpath
            p = c.get("saved_path") or ""
            return {"保存先": (ntpath.basename(ntpath.dirname(p)) + " フォルダ（" + ntpath.basename(p) + "）") if p else ""}
        return {}

    def _open_step_editor(self, home=False):
        try:
            from . import easy_edit_ui
            sid = None if home else STEPS[self.i]["id"]
            from .settings import app_dir
            dlg = easy_edit_ui.EditDialog(self._app_settings(), getattr(self, "photo_base", None) or app_dir(), self,
                                          start_step=sid or "start1")
            dlg.exec()
            if STEPS[self.i]["id"] != "measuring":         # 直した直後の文・足した手順は、この画面にも反映する（測っている最中は変えない）
                cur = STEPS[self.i]["id"]
                hist = [STEPS[j]["id"] for j in self.history]
                self.step_rows = self._load_step_rows()    # 足した手順が入ると番号（位置）がずれるので、名前で戻す
                self.i = INDEX.get(cur, INDEX["home"])
                self.history = [INDEX[h] for h in hist if h in INDEX]
                self._render()
        except Exception as e:
            self._notice = f"手順の編集画面を開けませんでした: {e}"

    def _photo_base(self):
        try:
            from .settings import app_dir
            return getattr(self, "photo_base", None) or app_dir()
        except Exception:
            return "."

    def _toggle_photo(self):
        self.show_photo = self.b_photo.isChecked()
        self._refresh()

    def _kinds_registered(self):
        """今の軸に、種類別の登録があるか（まだ選んでいなくても）。"""
        try:
            return bool(self.host.easy_kind_state(self.host.is_tilt()).get("kinds"))
        except Exception:
            return False

    def _plan_html(self, shrink=1.0):
        """これから測る中身（host.easy_plan。読むだけ）。出せなければ ""（絵のまま）。shrink＝箱に入らないとき字を小さくする倍率。"""
        try:
            p = self.host.easy_plan()
        except Exception:
            return ""
        if not p or not p.get("model") or not p.get("rows"):
            return ""
        try:
            cs = self.host.easy_cond_state()
        except Exception:
            cs = {}
        mode = str(p.get("mode") or "")
        src = []
        if "分割" in mode:
            src.append(("分割", cs.get("div")))
        if "再現" in mode:
            src.append(("再現性", cs.get("rep")))
        kinds = bool(p.get("kind")) and p.get("kind_registered", True)       # 種類を選んでいても、登録が無ければ今までの登録から
        src_html = ""
        for name, where in src:
            if kinds and where not in ("手(今回だけ)", "式の仮", "なし"):          # 分割は登録したが、再現性は手で入れた（帯と同じ）ときは、「登録から」と言わない
                src_html += f'<span style="color:#16864C;">✓ {name}: 種類別の登録（{p["kind"]}）から読み込みました</span><br>'
            elif where in ("登録", "会社の一覧"):
                src_html += f'<span style="color:#16864C;">✓ {name}: {"あなたの登録" if where == "登録" else "会社の一覧"}から読み込みました</span><br>'
            elif name == "分割" and where == "なし" and p.get("kind") and self._range_pending():     # 傾斜: 登録が無いと範囲は空欄（仮の数字は入れない）
                src_html += '<span style="color:#7A5200;">● 分割: 登録が無いので、どこから・どこまでかは、次の頁で入れます</span><br>'
            elif name == "分割" and where == "なし" and p.get("kind") and self.ctx.get("cond_once") != p.get("model"):      # 種類は選んだが、分割の登録がまだ: 会社の一覧の値で測る
                src_html += '<span style="color:#7A5200;">● 分割: 登録が無いので、会社の一覧（今まで）の値で測ります。違えば直せます</span><br>'
            elif name == "再現性" and where == "なし" and p.get("kind") and self.ctx.get("cond_once") != p.get("model"):      # 分割は登録したが、再現性はまだ: 「型式が登録なし」とは言わない
                src_html += '<span style="color:#7A5200;">● 再現性: 登録が無いので、画面の初めの値（箇所数・回数）で測ります。違えば直せます</span><br>'
            elif self.ctx.get("cond_once") == p.get("model"):
                src_html += f'<span style="color:#7A5200;">● {name}: 今回だけ、手で入れた値です（登録していません）</span><br>'
            elif not p.get("kind") and self._kinds_registered():
                # 種類別の登録はあるのに、まだ種類を選んでいない: 「登録がありません」と言わない（2026-12-13 写真 RTT-112,CA）
                src_html += f'<span style="color:#7A5200;">● {name}: 測定の種類を選ぶと、種類別の登録から入ります</span><br>'
            else:
                src_html += f'<span style="color:#C8362B;">✕ {name}: この型式は、まだ登録がありません</span><br>'
        if src_html and "●" in src_html and "種類を選ぶと" in src_html and "✓" not in src_html:
            k0 = (getattr(self, "_scale_key", 1.0) or 1.0) * shrink
            return (f'<div style="font-size:{max(10, int(14 * k0))}px; color:#5A6876; font-weight:700;">これから測る中身</div>'
                    f'<div style="font-size:{int(23 * k0)}px; font-weight:900;">{p["model"]}　{mode}</div>'
                    f'<div style="font-size:{max(10, int(14 * k0))}px; margin-top:4px;">{src_html}</div>'
                    f'<div style="font-size:{int(17 * k0)}px; margin-top:8px; color:#7A5200;"><b>測定の種類を選んでください。</b><br>'
                    '選ぶと、点数と測り方がここに出ます。</div>')
        if src_html and "次の頁で入れます" in src_html and "✓" not in src_html:
            k0 = (getattr(self, "_scale_key", 1.0) or 1.0) * shrink
            return (f'<div style="font-size:{max(10, int(14 * k0))}px; color:#5A6876; font-weight:700;">これから測る中身</div>'
                    f'<div style="font-size:{int(23 * k0)}px; font-weight:900;">{p["model"]}　{mode}</div>'
                    f'<div style="font-size:{max(10, int(14 * k0))}px; margin-top:4px;">{src_html}</div>'
                    f'<div style="font-size:{int(17 * k0)}px; margin-top:8px; color:#7A5200;"><b>どこから・どこまでかは、次の頁で入れます。</b><br>'
                    '入れると、点数と測り方がここに出ます。</div>')
        if src_html and "✕" in src_html and "✓" not in src_html and "●" not in src_html:
            # 登録が無い型式に、画面に残っている（前の製品の）値を出さない。登録か手で入れるまで「まだ決まっていません」（洗い出し A3）
            k0 = (getattr(self, "_scale_key", 1.0) or 1.0) * shrink
            return (f'<div style="font-size:{max(10, int(14 * k0))}px; color:#5A6876; font-weight:700;">これから測る中身</div>'
                    f'<div style="font-size:{int(23 * k0)}px; font-weight:900;">{p["model"]}　{mode}</div>'
                    f'<div style="font-size:{max(10, int(14 * k0))}px; margin-top:4px;">{src_html}</div>'
                    f'<div style="font-size:{int(17 * k0)}px; margin-top:8px; color:#7A5200;"><b>測り方は、まだ決まっていません。</b><br>'
                    '登録するか、今回だけ手で入れると、点数と測り方がここに出ます。</div>')
        # 向きごとの点数は2つずつ横に並べる（縦に並べると、会社PC 150% で下の「規格」の行が箱から切れた。2026-11-26）
        cell = lambda label, n: f'<td style="padding:1px 14px 1px 0;">{label}</td><td align="right" style="padding-right:34px;"><b>{n}</b> 点</td>'
        rr = list(p["rows"])
        rows = "".join("<tr>" + "".join(cell(l, n) for l, n in rr[i:i + 2]) + "</tr>" for i in range(0, len(rr), 2))
        k = (getattr(self, "_scale_key", 1.0) or 1.0) * shrink
        f1, f2, f3 = int(23 * k), int(17 * k), max(10, int(14 * k))
        html = (f'<div style="font-size:{f3}px; color:#5A6876; font-weight:700;">これから測る中身</div>'
                f'<div style="font-size:{f1}px; font-weight:900;">{p["model"]}　{mode}</div>'
                f'<div style="font-size:{f3}px; margin-top:4px;">{src_html}</div>'
                f'<table style="font-size:{f2}px; margin-top:6px;">{rows}'
                f'<tr><td style="padding-top:3px;"><b>全部で</b></td><td align="right" style="padding-top:3px;"><b>{p["total"]}</b> 点</td></tr></table>'
                f'<div style="font-size:{f3}px; color:#5A6876;">{p.get("usual", "")}</div>')
        if p.get("cond"):
            html += f'<div style="font-size:{f3}px; margin-top:8px;"><b>測り方</b><br>' + "<br>".join(p["cond"]) + "</div>"
        diff = self._plan_diff()
        if diff:
            html += (f'<div style="font-size:{f3}px; margin-top:6px; color:#7A5200;"><b>登録と違います</b>（'
                     + "、".join(f"{k} {a}→{b}" for k, a, b in diff) + "）</div>")
        if p.get("spec"):
            html += f'<div style="font-size:{f3}px; margin-top:8px;"><b>規格（これを超えると赤い字）</b><br>' + "<br>".join(p["spec"]) + "</div>"
        if p.get("programs"):
            html += (f'<div style="font-size:{f3}px; margin-top:8px;"><b>機械で動かすプログラム</b>　'
                     + "・".join(flow_guide._o((n,)) for n in p["programs"]) + "</div>")
        return html

    def _set_art(self, s, st, c, done, ph):
        """絵を出し、同じ内容の写真が `写真` フォルダにあれば、写真に切り替えられるようにする（無ければ絵のまま）。"""
        plan = self._plan_html() if s["id"] in ("fields", "cond_check") else ""
        self.lbl_plan.setVisible(bool(plan))
        self.v_main.setVisible(not plan)
        key = (plan, self.lbl_plan.width(), self.lbl_plan.height())
        if key != getattr(self, "_plan_shown", None):
            self._plan_shown = key
            self.lbl_plan.setText(plan)
            self.plan_clipped = False
            if plan and self.lbl_plan.height() > 80:
                # 箱に入りきらないときは、入るまで字を小さくする（会社PC 150% の字の高さで、下の行が切れた。2026-11-26）
                for shrink in (1.0, 0.93, 0.87, 0.81, 0.75, 0.7):
                    if shrink != 1.0:
                        self.lbl_plan.setText(self._plan_html(shrink))
                    need = self.lbl_plan.heightForWidth(self.lbl_plan.width())
                    self.plan_clipped = need + 8 > self.lbl_plan.height()
                    if not self.plan_clipped:
                        break
        if plan:
            self.v_map.setVisible(False)
            self.b_photo.setVisible(False)
            return
        self._set_art_svg(s, st, c, done, ph)
        path = None
        try:
            path = getattr(self, "_step_photo", None) or easy_photo.step_photo(s, self._photo_base())   # 直した写真があればそれを先に
        except Exception:
            path = None
        self.b_photo.setVisible(path is not None)
        if path is not None:
            self.b_photo.setChecked(self.show_photo)
            if self.show_photo:
                if not self.v_main.set_photo(path):
                    self.b_photo.setVisible(False)
                if s.get("part"):
                    self.v_map.setVisible(True)          # 操作盤の全体の絵（どこを触るか）は、写真のときも残す
                if s.get("art") == "axis_detach":        # 写真は実物の場所、絵は「どの軸をどちらへ」。両方出す（写真のスイッチの向きは、撮ったときのもの）
                    ax = [a for _k, a in self._axis_on_axes()]
                    self.v_main.set_below(easy_art.axis_detach("".join(str(a)[:1] for a in ax), self.manual, ph, on_side=easy_flow.DETACH_ON_SIDE, wide=True,
                                                               kinds=self._axis_kinds()))
                elif s.get("art") == "axis_detach_off":
                    self.v_main.set_below(easy_art.axis_detach("".join(self._axis_gate_used()), self.manual, ph, on_side=easy_flow.DETACH_ON_SIDE,
                                                               wide=True, off="".join(self._axis_gate_other()), kinds=self._axis_kinds()))

    def _look_art(self, s, sid, c):
        """左の枠の札と紺の一行、保存の頁の「いま保存する結果」、右の「ボタンの場所」の出し入れ（出し方だけ）。"""
        self.map_box.setVisible(not self.v_map.isHidden())
        kind = s["kind"]
        tagged = kind not in ("info", "choose", "cond")
        if tagged:
            easy_look.set_tag(self.lbl_tag, kind == "machine")
        self.lbl_tag.setVisible(tagged)
        result = sid == "result"
        self.result_card.setVisible(result)
        if result:
            self.v_main.setVisible(False)
            self.b_photo.setVisible(False)
            ng, spec = c.get("ng", 0), c.get("has_spec", False)
            items = [(str(n), str(v)) for n, v in (c.get("ng_items") or [])]
            tone, title, _sub = easy_live.verdict(ng, spec, c.get("ng_items") or [], spec_none=bool(c.get("spec_none")))
            facts = []
            what = str(c.get("mode") or "")
            if c.get("kind"):
                what = f"{what}（{c['kind']}）" if what else str(c["kind"])
            if what:
                facts.append(("測ったもの", what))
            seq = getattr(self.host, "seq", None)
            try:
                if seq is not None and seq.done():
                    facts.append(("点の数", f"{len(seq)} 点（全部入りました）"))
            except Exception:                        # noqa: BLE001
                pass
            self.result_card.show_result(tone, title, items, facts)
        on_machine = kind == "machine" and not self.v_main.isHidden()
        self.lbl_cap.setText(self.lbl_title.text() if on_machine else "")
        self.lbl_cap.setVisible(on_machine)
        if sid != "ws_after":                           # 絵の枠は幅 400（写真・「これから測る中身」は広いまま）
            narrow = (result or sid == "finish" or (on_machine and not self.b_photo.isVisibleTo(self))) and self.width() >= 1200
            self.art_wrap.setMaximumWidth(400 if narrow else 16777215)

    def _set_art_svg(self, s, st, c, done, ph):
        sid = s["id"]
        A = easy_art
        aut = st["aut"]
        dial_now = AUT_TO_DIAL.get(aut, _ART.MODE_INDEX["メモリ運転"])
        if s.get("part"):
            self.v_map.setVisible(True)
            mode_idx = A.MODE_INDEX[s["to"]] if (s.get("to") and done) else dial_now
            self.v_map.set_svg(A.panel(s["part"], mode_idx, ph))
            z = s["zoom"]
            if z == "power":
                svg = A.power(done, False, ph)
            elif z == "power_cycle":
                svg = A.power(done, True, ph)
            elif z == "estop":
                svg = A.estop(done, ph)
            elif z == "estop_press":
                svg = A.estop_press(done, ph)
            elif z == "dial":
                svg = A.dial(A.MODE_INDEX[s["to"]], dial_now, done, ph)
            elif z == "knob":
                svg = A.knob(self.manual, ph)
            elif z == "start":
                svg = A.start(done, False, ph)
            elif z == "start_again":
                svg = A.start(done, True, ph)
            elif z == "keys":
                progs = c.get("programs") or ()
                svg = A.keys(self.manual, flow_guide._o(progs[:1]) or "O0100")
            elif z == "jog":
                oa = easy_flow.origin_axes(self.ctx.get("axes") or (), self.ctx.get("ref_axes"))
                svg = A.jog(self.manual, ph, axis=oa[0][1] if oa else "")
            else:
                svg = A.blank()
            self.v_main.set_svg(svg)
            return
        self.v_map.setVisible(False)
        art = s.get("art")
        if sid == "finish" and self.rz is not None:                  # 連続測定: 済んだ工程の印つきの絵
            self.v_main.set_svg(A.renzoku(self._rz_art_items(), self.rz.pos + 1, back=False))
            return
        if sid == "counter0" or art == "counter":
            svg = A.counter(self.manual, ph)
        elif art == "scene":
            svg = A.scene()
        elif art == "choose":
            svg = A.flowchart(c.get("params"), c.get("prog"))
        elif art == "renzoku":
            svg = A.renzoku(self._rz_art_items(), 0 if sid == "rz_plan" else 2, back=(sid == "rz_return"))
        elif art in ("ch1", "ch2", "ch3", "ch4", "ch5", "ch6", "ch7"):
            svg = A.center_theory(int(art[2:]))
        elif art == "cond_kind":
            svg = A.tile_cond()
        elif art == "cond_div" and self.ctx.get("cond_tilt"):
            svg = A.choice_tilt(True)                      # 傾斜は 360 の目盛りにしない（36 か所と出ていた）
        elif art == "cond_div":
            g = self._cond_get()
            svg = A.cond_dial(g.get("wheel") or 0)
        elif art == "cond_rep":
            svg = A.cond_dial(marks=self._cond_marks())
        elif art == "cond_reg":
            svg = A.cond_drawer(self._model_text())
        elif art == "axis_detach":
            ax = [a for _k, a in self._axis_on_axes()]
            svg = A.axis_detach("".join(str(a)[:1] for a in ax), self.manual, ph, on_side=easy_flow.DETACH_ON_SIDE,
                                kinds=self._axis_kinds())
        elif art == "axis_detach_off":
            svg = A.axis_detach("".join(self._axis_gate_used()), done, ph, on_side=easy_flow.DETACH_ON_SIDE,
                                off="".join(self._axis_gate_other()), kinds=self._axis_kinds(), which=self._axis_which())
        elif art == "params_manual":
            svg = A.params_manual()
        elif art == "backlash":
            svg = A.backlash(easy_flow.backlash_rows(c.get("ws_axes"), st.get("backlash")))
        elif art == "prog_manual":
            svg = A.prog_manual()
        elif art == "product":
            svg = A.product(bool(c.get("handoff") or c.get("skip_machine")))
        elif art == "table":
            tilt = self.flow == "center" or str(STEPS[self.i]["id"]).startswith("ws_") or bool(c.get("tilt"))
            svg = A.axis_kind_pic("傾斜") if tilt else A.table_picture()    # 傾斜の作業（センタハイト・傾斜の準備・傾斜を測る）の頁に回転テーブルの絵を出さない
        elif art == "measure":
            cur, total = c.get("count") or (0, 0)
            svg = A.measure(cur, total or 36)
        elif art == "verdict":
            if sid == "view_result":
                ng, spec = c.get("view_ng", 0), c.get("view_spec", False)
                svg = A.verdict(False if ng else (True if spec else None), saved=False)
            else:
                ng, spec = c.get("ng", 0), c.get("has_spec", False)
                svg = A.verdict(False if ng else (True if spec else None), saved=bool(c.get("saved")))
        elif art == "verdict_saved":
            svg = A.verdict(True, saved=True)
        elif art == "folder":
            svg = A.folder()
        elif art == "printer":
            svg = A.printer()
        elif art == "alarm":
            pic = (getattr(self, "_al", None) or {}).get("pic")
            if pic == "power_cycle":
                svg = A.power(False, True, ph)
            elif pic == "estop":
                svg = A.estop(False, ph)
            else:
                svg = A.alarm_screen(bool(st.get("alarms")), online=bool(st.get("online", True)))
        elif art == "auto_done" and s["id"] == "cond_done":
            if self.ctx.get("cond_once_flow"):             # 今回だけ: 登録しない（引き出しの絵にしない）。入れた分割の数を出す
                g = self._cond_get()
                svg = A.choice_tilt(True) if self.ctx.get("cond_tilt") else A.cond_dial(g.get("wheel") or 0)
            else:
                svg = A.cond_drawer(self._model_text())    # 測り方は PC の中だけ（機械へ入れる絵にしない。2026-12-12 本物の画面）
        elif art == "auto_done":
            svg = A.auto(True, "入りました")

        else:
            svg = A.blank()
        self.v_main.set_svg(svg)

    # ------------------------------------------------------------ 0.5秒ごと
    def _set_corrected(self, on):
        """結果の画面の［原点を押す］: 通常画面の［補正後］/［補正前］と同じ処理（gui.set_corrected。傾きを直す＋0°合わせ）。"""
        try:
            self.host.set_corrected(bool(on))
        except Exception as e:
            self._notice = f"原点（0°合わせ）を切り替えられませんでした: {e}"
        self._refresh()

    def _apply_correction(self, value):
        """結果の画面の［補正適用］: 通常画面の「バックラッシ補正」欄に入れて、同じ処理（gui.apply_correction）を呼ぶ。"""
        try:
            self.host.e_blcorr.setValue(float(value))
            self.host.apply_correction()
        except Exception as e:
            self._notice = f"バックラッシ補正を適用できませんでした: {e}"
        self._refresh()

    def _note_bl_seen(self, bl):
        """作業標準の手順で、機械から読んだ 0 でない補正量を覚える（測り終えたあと、入れ直す値の出どころ①）。先に読んだ値を残す。"""
        seen = self.ctx.setdefault("bl_seen", {})
        for a, got in (bl or {}).items():
            for no, v in (got or {}).items():
                try:
                    nz = float(str(v).strip()) != 0
                except (TypeError, ValueError):
                    nz = False
                if nz:
                    seen.setdefault(str(a).upper(), {}).setdefault(str(no), str(v).strip())

    def _tick(self):
        self._phase += 1
        if self.poller is not None:
            st = self.poller.state()
            if not st["online"]:
                self.track["offline"] = True
            self.st = st
            easy_flow.note_run(STEPS[self.i].get("detect"), st, self.track)
            if STEPS[self.i]["id"] == "ws_backlash" and st.get("backlash"):
                self._note_bl_seen(st["backlash"])
        s = STEPS[self.i]
        # 電源を入れ直す手順が済んだら記録（次から出さない）
        if s["id"] == "cycle_power" and easy_flow.is_done("cycled", self.st, self.track):
            self.ctx["cycled"] = True
        if s["id"] == "machine_in" and self._wiz is not None and self.ctx.get("prog") == "manual":
            w = self._wiz                                  # プログラムは自分で作る: パラメータが入ったら、ここは終わり
            if getattr(w, "_params_ok", False) or getattr(w, "_params_same", False):
                self._params_only_done()
                return
        if self._auto_start_next(s):
            return
        if self._auto_machine_next(s):
            return
        # 機械の様子が変わって、いまの手順がもう要らなくなったときは、そのまま見せる（勝手に飛ばさない）
        self._refresh()

    def _auto_start_next(self, s):
        """緑の起動ボタン: 押したのが機械の様子で分かったら、［次へ］を押さなくても次の画面へ（2026-12-12 利用者）。
        1回目（start1）: 振り動作が始まって、M00 で止まったら → 表示器を 0 にする画面へ。
        2回目（start2）: 運転が始まったら → 測定の画面へ。取込が始まっていない（赤い帯）ときは進めない。"""
        if s["id"] not in ("start1", "start2") or self.track.get("auto_sent") or self.manual:
            return False
        st = self.st or {}
        if not st.get("online") or self._notice:
            return False
        try:
            if not self._hctx().get("capturing"):
                return False
        except Exception:
            return False
        if s["id"] == "start1":
            go = bool(self.track.get("ran")) and st.get("run") != 3      # 振りが終わって止まった（M00）
        else:
            go = easy_flow.is_done("running", st, self.track)
        if not go:
            return False
        self.track["auto_sent"] = True
        self._sound("next")
        QtCore.QTimer.singleShot(0, self._next)
        return True

    def _auto_machine_next(self, s):
        """機械でやる手順（電源・非常停止・つまみ・軸取り外し）: できたのが機械を読んで分かったら、
        ✓ を 1.5 秒見せてから、［次へ］を押さなくても次の画面へ（2026-12-12）。
        入ったときにもう「できた」だった手順は、人が確かめて押す（勝手に飛ばさない）。
        人が「やりました」を押した・知らせが出ている・中の画面を出しているときは進めない。"""
        if s.get("kind") != "machine" or (s.get("detect") or s.get("read")) not in easy_flow.AUTO_NEXT_DETECTS:
            return False
        if self.manual or self._notice or self.track.get("auto_sent") or self._wiz is not None:
            return False
        try:
            done = bool(easy_flow.done_now(s["id"], self.st, self._all_ctx(), self.track))
        except Exception:
            return False
        if self._auto_done0 is None:
            self._auto_done0 = done
        self._auto_ticks = self._auto_ticks + 1 if done else 0
        if not easy_flow.auto_next(s["id"], self._auto_done0, self._auto_ticks):
            return False
        self.track["auto_sent"] = True
        self._sound("next")
        QtCore.QTimer.singleShot(0, self._next)
        return True

    # ------------------------------------------------------------ 音で知らせる
    def _sound(self, kind):
        try:
            easy_sound.play(kind, getattr(self.host, "settings", None), getattr(self, "_sound_log", None))
        except Exception:
            pass

    def _sound_feed(self, sid, wl, c):
        """赤い知らせ・測り終わり・値が来ないを、音でも知らせる（画面を見ていなくても分かるように）。"""
        try:
            import time
            w = getattr(self, "_sound_watch", None)
            if w is None:
                w = self._sound_watch = easy_sound.Watcher()
            cur, _total = c.get("count") or (0, 0)
            stop = wl[1] if wl and wl[0] == "stop" else ""
            if stop and stop != getattr(self, "_oplog_stop", ""):          # 赤い文が新しく出た: 記録して、自動で1回まとめる
                op_log.log("赤", stop)
                self._record_screen("赤い知らせ")
            self._oplog_stop = stop
            k = w.feed(time.time(), stop_text=(wl[1] if wl and wl[0] == "stop" else ""),
                       measuring=(sid == "measuring"), count=cur, finished=bool(c.get("finished")))
            if k:
                self._sound(k)
        except Exception:
            pass

    def _params_only_done(self):
        """パラメータが機械に入った（または同じだった）。プログラムは送らず、次へ進む。"""
        if self._wiz is not None and not self._close_wizard():
            return
        self.ctx["handoff"] = True
        QtCore.QTimer.singleShot(0, self._next)

    def _after_measuring(self):
        self._pending_next = False
        if STEPS[self.i]["id"] == "measuring" and self._hctx().get("finished"):
            j = INDEX["summary"]
            self.history.append(self.i)
            self._enter(j)

    # ------------------------------------------------------------ 押すもの
    def _skip_machine(self):
        res = {}
        w = self._wiz
        if w is not None and type(w).__name__ == "MachineInPanel":   # 製品の頁で選んだ製品・測る方は残す（飛ばすと回転分割に戻っていた。2026-12-12 本物の画面）
            try:
                res = dict(w.result() or {})
            except Exception:
                res = {}
        if self._wiz is not None and not self._close_wizard():
            return
        self._rz_skip_machine()
        self.ctx["skip_machine"] = True
        self.ctx["offline_carto"] = bool(res.get("offline_manual")) and self.ctx.get("meter") == "carto"      # つながない道で CARTO を測る: 通しの窓は「機械につながない」で開く
        if res.get("manual_orig"):                           # 手で 0 にした補正の元の値（測り終えたあと、打ち直しを出す）
            self.ctx["manual_orig"] = dict(res["manual_orig"])
        self._keep_wiz_choice(res)
        if res:                                            # 画面の中の「機械に入れずに進む」: 次の手順へ（同じ頁に戻ると、また選ぶように見えた）
            QtCore.QTimer.singleShot(0, self._next)
        else:
            self._render()

    def _params_manual_from_panel(self):
        """機械に入れる画面から「パラメータは手で打つ」へ切り替える（ファナック以外の製品・どうしてもつながらない。洗い出し A7・C10）。"""
        self.ctx["params"] = "manual"
        self._skip_machine()

    def _keep_wiz_choice(self, res):
        """機械に入れずに進むとき: 伝票番号で決まった型式・測る方（傾斜/回転）を、測定の画面に入れる。"""
        if not res:
            return
        try:
            if res.get("measure_kind"):
                done = list(self.ctx.get("two_axis_done") or [])
                if res["measure_kind"] not in done:
                    done.append(res["measure_kind"])
                self.ctx["two_axis_done"] = done
                self.ctx["two_axis_query"] = res.get("query") or ""
            if res.get("model") and not self.host.e_model.text().strip():
                self.host.e_model.setText(str(res["model"]))
            mode = self._mode_for_kinds(self.host.current_mode(),
                                        [res["measure_kind"]] if res.get("measure_kind") else res.get("kinds"))
            if mode and mode != self.host.current_mode():
                self._set_mode_reload(mode)
        except Exception:
            pass

    def _set_mode_reload(self, mode):
        """測り方（回転/傾斜）を変えたら、その測り方の登録を読み直す（変えただけだと前の測り方の値が残り、
        「登録と違います」と出ていた。2026-12-12 本物の画面）。"""
        self.host.mode_combo.setCurrentText(mode)
        if hasattr(self.host, "on_model_entered"):
            self.host.on_model_entered()

    def _open_wizard_inside(self):
        """かんたん作成を、この画面の中に入れる（別の窓を開かない）。開いている間は、機械を読む係を止める。"""
        c = self._all_ctx()
        if self._wiz is not None or c.get("handoff") or c.get("skip_machine"):
            return
        env = None
        try:
            env = self.host.easy_machine_in_env()
        except Exception:
            env = None
        if env:                                            # 専用の画面（伝票番号→号機→つなぐ→決まったこと→書く。すでにつながっていれば先につなぐ）
            from .easy_machine_in_ui import MachineInPanel
            if self.rz is not None:                        # 連続測定: 今の工程に合わせて、初めの選びを決めておく（人が直せる）
                env = dict(env, semi_pref=bool(self.ctx.get("rz_semi")), choice_pref=self.ctx.get("rz_choice"), rz_on=not self.rz.is_last)
            if self.ctx.get("other_preset"):               # 2軸のもう片方: 同じ製品・測る方を入れて始める
                env = dict(env, preset=self.ctx.pop("other_preset"), from_cond=bool(self.ctx.pop("from_cond", False)))
                if self.ctx.get("last_axes"):
                    env["last_axes"] = self.ctx["last_axes"]
            else:
                try:                                       # 型式を先に入れて測り方（回転／傾斜）を決めてきた: 製品の頁で聞き直さない
                    if self.host.e_model.text().strip():
                        env = dict(env, mode_tilt=bool(self.host.is_tilt()))
                except Exception:
                    pass
            if (self.rz is not None and self.rz.pos > 0 and not env.get("preset") and self.ctx.get("rz_seiban")
                    and not self.ctx.get("rz_return_mode")):
                # 連続測定の2回目: 1回目に答えた 伝票番号・何で回すか は聞き直さない（頁を飛ばす。「ひとつ前」で戻れる）
                env = dict(env, preset={"query": str(self.ctx["rz_seiban"]), "how": self.ctx.get("rz_how") or "unit"}, rz_skip=True)
            if self.ctx.get("choice_pref"):                  # 再現性を続けて測る: 再現性のプログラムを作る
                env = dict(env, choice_pref=self.ctx.pop("choice_pref"))
            elif not env.get("choice_pref"):
                # 測り方で選んだもの（分割／再現性／分割＋再現）に合わせる。分割を選んだのに、初めの選びが
                # 「1本にまとめる（分割＋再現）」になっていた（2026-12-13 流れの写真 No.037）。人は頁で選び直せる
                try:
                    pref = ("one" if self.host.is_combined() else "repeat" if self.host.is_repeat() else "division")
                    # 画面の初めの測り方（分割）のままなら、登録に再現性があるとき最初から「分割＋再現」にする（人が頁で選び直せる）
                    env = dict(env, choice_pref=pref, choice_auto=(pref == "division"))
                except Exception:
                    pass
            env = dict(env, cond_flow=self._cond_from_panel,   # 製品の頁で登録が無いとき: 「測り方を確かめる」頁へ
                       cond_once_fn=lambda: bool(self.ctx.get("cond_once")) and self.ctx.get("cond_once") == self._model_text(),
                       skip_machine=lambda: (self.ctx.__setitem__("no_machine", True), QtCore.QTimer.singleShot(0, self._skip_machine)),   # つながらないときの別の道
                       meter_fn=lambda: self.ctx.get("meter") or "nd287", carto_subs=getattr(self.host, "easy_carto_subs", None), carto_axis_fn=self._carto_axis,   # つながない道で、CARTO 用のプログラムを出す
                       params_manual=lambda: QtCore.QTimer.singleShot(0, self._params_manual_from_panel),
                       prep=lambda: (self.ctx.get("params") or "auto", self.ctx.get("prog") or "auto"),   # 準備の仕方（号機の頁で聞く）
                       set_prep=lambda k, v: self.ctx.__setitem__(k, v),
                       # プログラムを送る頁の「カスタマイズ」: 主画面の測る中身を読む・変える・今回だけにする・登録する
                       cond_get=self.host.easy_cond_get, cond_set=self.host.easy_cond_set,
                       set_cond_once=lambda: (self.ctx.__setitem__("cond_once", self._model_text()), self._tell_now_cond_once()),
                       cond_register=lambda tilt: self.host.easy_cond_register(self._default_cond_kind(), bool(tilt)))   # ファナック以外・つながらない: 手で打つへ
            if hasattr(self.host, "easy_once_masters"):
                env = dict(env, once_masters=self.host.easy_once_masters)
            sw = self._rz_switch(env)                      # 連続測定の切り替え: 前もって用意した値があれば、切替の頁から
            if sw:
                env = dict(env, switch=sw)
            self.ctx["no_machine"] = False                 # 「そのほか」を選んで機械を使わない道は、頁をやり直したら選び直し
            self.ctx.pop("prog_keep", None)                 # 画面を開き直す＝前に送った中身は古い
            panel = MachineInPanel(env, self.embed)
            self.strip.setVisible(False)
            self.embed.layout().addWidget(panel, 1)
            panel.finished.connect(self._wizard_finished)
            panel.page_changed.connect(self._wiz_page_changed)   # 伝票番号で製品が決まったら、上の帯の「製品」をすぐ変える（2026-12-09）
            self._wiz = panel
            self._move_panel_foot(panel)
            if self.poller is not None:
                self.poller.pause()
            panel.start()
            return
        w = self.host.easy_make_wizard(self.embed)
        w.embedded = True                                  # 長い説明は出さない（上の絵と短い言葉が案内する）
        w.setWindowFlags(QtCore.Qt.Widget)
        w.setMaximumSize(16777215, 16777215)               # 単独の窓用の幅の上限を外す（中に入れたら、見せている側が横いっぱいを使う）
        for name in ("b_mode", "b_close"):               # 「全部表示」への切り替えと「閉じる」は出さない（初心者用。進むのは「測定へ進む」）
            try:
                getattr(w, name).hide()
            except Exception:
                pass
        self.embed.layout().addWidget(w, 1)
        w.finished.connect(self._wizard_finished)
        w.show()
        try:
            w._apply_mode()                                # 長い説明を隠す
        except Exception:
            pass
        self._wiz = w
        if self.poller is not None:
            self.poller.pause()

    AFTER_TITLES = (("フルクロでも", "フルクロでも測る時"), ("K32", "K32 組立の値を書き写す"), ("高さ", "高さ・センターハイト・通りの差を測る"),
                    ("全部が規格", "規格を確かめて、検査表に入れる"), ("測る前にバックラッシ", "機械を元に戻す"), ("片付けは", "片付け"))

    def _build_after_items(self, lines, why):
        """「このあと」の頁: 1つの段落の壁をやめ、番号つきの項目にする（文は落とさない。設計 2026-12-24）。
        1つの文ごとに1項目。題は文の出だしで決め、説明はその文そのまま。左の絵の枠は幅330まで。"""
        sents = []
        for ln in lines:
            for part in str(ln).replace("。", "。\n").split("\n"):
                part = part.strip()
                if part:
                    sents.append(part)
        items = []
        for t in sents:
            title = next((nm for key, nm in self.AFTER_TITLES if t.startswith(key)), None)
            if title and title.startswith("高さ") and not self._all_ctx().get("tilt"):
                title = "高さ・通りの差を測る"                    # 回転にはセンターハイトを出さない
            if title is None and items:                     # 前の文の続き（「分割測定機と表示器は…」「下のボタンで…」）は、前の項目の説明に足す
                items[-1] = (items[-1][0], items[-1][1] + t)
                continue
            if title is None:
                title = t.split("（")[0].split("。")[0][:20]
            for pre in ("フルクロでも測るときは、", "K32 組立の値", "高さ（0°の平均）・センターハイト・通りの差を測ります", "高さ（0°の平均）・通りの差を測ります", "高さ・通りの差を測ります", "全部が規格の中か確かめ、", "測る前に", "片付けは、"):
                if t.startswith(pre) and len(t) > len(pre) + 6:       # 題と同じ出だしは、説明から外す（文の中身は残す）
                    t = t[len(pre):]
                    break
            items.append((title, t))
        if not items:
            return
        self.lbl_lines.setVisible(False)
        self.lbl_why.setVisible(False)
        self.art_wrap.setMaximumWidth(330)
        box = QtWidgets.QWidget()
        box.setObjectName("afteritems")
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        for n, (title, desc) in enumerate(items, 1):
            if n > 1:
                ln_ = QtWidgets.QFrame()
                ln_.setFixedHeight(1)
                ln_.setStyleSheet("background:#D5DEF0; border:0;")
                bl.addWidget(ln_)
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(0, 2, 0, 2)
            row.setSpacing(10)
            no = QtWidgets.QLabel(str(n))
            no.setFixedSize(26, 26)
            no.setAlignment(QtCore.Qt.AlignCenter)
            no.setStyleSheet("background:#1F3F96; color:#FFFFFF; border-radius:13px; font-size:14px; font-weight:700;")
            row.addWidget(no, 0, QtCore.Qt.AlignTop)
            col = QtWidgets.QVBoxLayout()
            col.setSpacing(1)
            tl = QtWidgets.QLabel(title)
            tl.setStyleSheet("font-size:17px; font-weight:700; color:#17212B; background:transparent;")
            dl = QtWidgets.QLabel(desc)
            dl.setWordWrap(True)
            dl.setStyleSheet("font-size:14px; color:#475569; background:transparent;")
            col.addWidget(tl)
            col.addWidget(dl)
            row.addLayout(col, 1)
            bl.addLayout(row)
        self.extra.insertWidget(0, box)
        if why:                                            # 「なぜ」の1行とセンターハイトのボタンは、項目の下に横に並べる
            btn = self._extra_widgets.get("act") if hasattr(self, "_extra_widgets") else None
            wl = QtWidgets.QLabel("なぜ: " + why)
            wl.setObjectName("why")
            wl.setWordWrap(True)
            foot = QtWidgets.QHBoxLayout()
            foot.setSpacing(10)
            self._after_btn = None
            for k in range(self.extra.count()):
                w_ = self.extra.itemAt(k).widget()
                if isinstance(w_, QtWidgets.QPushButton) and w_.objectName() == "act":
                    self._after_btn = w_
                    break
            if self._after_btn is not None:
                if getattr(self._after_btn, "_note_label", None) is not None:
                    self._after_btn._note_label.hide()
                self.extra.removeWidget(self._after_btn)
                foot.addWidget(self._after_btn, 0)
            foot.addWidget(wl, 1)
            self.extra.addLayout(foot)

    def _move_panel_foot(self, panel):
        """機械に入れる頁の「ひとつ前」「次へ」を、窓の下のボタンの段の右へ移す（ほかの頁と同じ1段にする）。"""
        try:
            lay = self.foot_lay
            at = lay.indexOf(self.lbl_count) + 1
            sp = QtWidgets.QSpacerItem(0, 0, QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Minimum)
            lay.insertItem(at, sp)                                       # 左の6つは字の幅のまま左寄せ。「ひとつ前」「次へ」は右（Fable 2026-12-24）
            self._foot_spacer = sp
            at += 1
            panel.b_prev.setMinimumHeight(46)
            for k, w in enumerate((panel.b_prev, panel.b_main)):        # 進み具合の文（lbl_prog）は長いので、窓の中の下に残す（下のボタンの段へ入れると切れた）
                panel.foot_lay.removeWidget(w)
                lay.insertWidget(at + k, w)
            panel.lbl_prog.setStyleSheet("color:#D6E4FF; font-size:13px;")
            panel.lbl_prog.setWordWrap(True)
            easy_fit.fit_text(panel.b_prev, 10, 24)
            easy_fit.fit_text(panel.b_main, 10, 24)
        except Exception:
            pass

    def _wizard_finished(self, _r):
        """中のかんたん作成の「測定へ進む」が押された（accept）。結果を受け取って、次へ進む。"""
        w = self._wiz
        if w is None or self._wiz_closing:
            return
        res = (w.result() if type(w).__name__ == "MachineInPanel" else self.host.easy_wizard_result(w)) or {}
        if type(w).__name__ == "MachineInPanel" and hasattr(self.host, "set_suffix_motor"):
            try:                                           # 機番の末尾: 通常画面と同じ決め方（仮モーター→I）。2026-12-05 洗い出し: C と IC で違った
                self.host.set_suffix_motor(bool(res.get("motor_temp")), bool(res.get("semi_written")))
            except Exception as e:
                self._notice = f"機番の末尾を決められませんでした: {e}"
        self._drop_wizard()
        try:                                               # 機械に入れた内容を、保存するCSVの後ろの「作業の記録」へ
            self.host.work_rec.merge_rows(res.get("record"))
        except Exception:
            pass
        if res.get("backup_folder"):                       # 書く前の控え（バックラッシ補正を入れ直すときの、元の値の出どころ）
            pb = self.ctx.setdefault("pre_backups", [])
            if res["backup_folder"] not in pb:
                pb.append(res["backup_folder"])
        self._rz_after_wizard(res)
        if res.get("seiban"):
            self.ctx["rz_seiban"] = str(res["seiban"])
        if res.get("how_choice"):
            self.ctx["rz_how"] = str(res["how_choice"])
        if res.get("unit"):
            self.ctx["unit"] = res["unit"]
        self.ctx["connect_both"] = bool(res.get("connect_both"))   # 続けて再現性・もう片方を測るとき、同じつなぎ方で始める
        if res.get("axes") and res.get("unit"):            # 決めた軸も覚える（2回目で、1回目と違う軸を選べてしまっていた。2026-12-13 流れ2の写真）
            self.ctx["last_axes"] = {"unit": str(res["unit"]), "axes": [list(x) for x in res["axes"]]}
        if res.get("measure_kind"):                        # 2軸: 測った方を覚える（おつかれさまで「次にもう片方を測る」を出す）
            done = list(self.ctx.get("two_axis_done") or [])
            if res["measure_kind"] not in done:
                done.append(res["measure_kind"])
            self.ctx["two_axis_done"] = done
            self.ctx["two_axis_query"] = res.get("query") or ""
        try:                                               # 製品が傾斜と回転の2つなら、2軸テーブルの型式として覚える（登録が無くても赤い帯・確かめを出す）
            kinds = list(res.get("kinds") or []) + [k for k, _a in (res.get("axes") or [])]
            if hasattr(self.host, "note_two_axis"):
                self.host.note_two_axis(res.get("model") or self.host.e_model.text(), kinds)
        except Exception:
            pass
        if res.get("axes"):                                # アプリが決めた軸（原点にもどす手順・上の帯に、そのまま出す）
            self.ctx["axes"] = list(res["axes"])
            self.ctx["ref_axes"] = list(res.get("ref_axes") or [])
        self.ctx["ref_needed"] = bool(res.get("ref_needed"))
        if res.get("drive_area"):                          # 駆動装置で選んだエリア（出し先の札・縦置きの判定に使う）
            self.ctx["drive_area"] = str(res["drive_area"])
            self.ctx["drive_program"] = int(res.get("drive_program") or 0)
        if res.get("how_choice"):
            self.ctx["how_choice"] = str(res["how_choice"])   # 最初の問い（社内の号機か・駆動装置か）。測定の種類で聞き直さない
        self.ctx["params_written"] = bool(res.get("params_written"))   # 書いた＝補正は 0 で書いてある。確かめの頁は出さない
        if res.get("program_manual"):                      # 測定プログラムを送らなかったときは、機械で用意する
            self.ctx["prog"] = "manual"
        if not res.get("program_handoff"):                 # 送らなかったとき: 伝票番号で決まった製品を、測定の画面に入れる（帯が「まだ決まっていません」に戻った）
            try:
                if res.get("model") and not self.host.e_model.text().strip():
                    self.host.e_model.setText(str(res["model"]))
                mode = self._mode_for_kinds(self.host.current_mode(),
                                            [res["measure_kind"]] if res.get("measure_kind") else res.get("kinds"))
                if mode and mode != self.host.current_mode():
                    self._set_mode_reload(mode)
            except Exception:
                pass
        if res.get("program_handoff"):                     # 送ったとき: 型式・測り方を、送ったプログラムに合わせる
            try:
                self.host.easy_apply_handoff(res["program_handoff"])
            except Exception as e:
                self._notice = f"型式と測り方を入れられませんでした: {e}"
        # 送ったプログラムの中身は、画面を閉じたあとも持っておく（測る直前の用意で、中身の確かめと送り直しに使う。
        # 「プログラムを呼び出す」の頁では画面は閉じていて、中身が無いと「選ぶだけ」しかできない）
        if res.get("program_handoff") and getattr(w, "prog_plan", None):
            self.ctx["prog_keep"] = {"plan": w.prog_plan, "unit": getattr(w, "unit", ""), "model": self._model_text()}
        if res.get("cycled") and (res.get("program_manual") or res.get("panel")):
            self.ctx["cycled"] = True                      # 電源の入れ直しは、画面の中で済んだ（そのあとの原点復帰は次の手順）
        if res.get("handoff"):
            self.ctx["handoff"] = True
        if res.get("cycled"):
            self.ctx["cycled_in_wizard"] = True
        if self.ctx.get("handoff"):
            QtCore.QTimer.singleShot(0, self._next)
        else:
            self._render()

    def _open_motor_help(self):
        try:
            from . import help_text
            title = next(t for t, _ in help_text.HELP_SECTIONS if t.startswith("難しいモーターの話"))
            self.host.show_help(start_title=title)
        except Exception as e:                              # noqa: BLE001
            QtWidgets.QMessageBox.information(self, "ヘルプ", f"ヘルプを開けませんでした: {e}")

    def _drop_wizard(self):
        w, self._wiz = self._wiz, None
        if w is not None and type(w).__name__ == "MachineInPanel" and getattr(w, "products", None):
            self._last_products = list(w.products)         # 起動前の案内（ブレーキ・バッテリーレス）で使う
        if self.poller is not None:
            self.poller.resume()
        if w is not None:
            if type(w).__name__ == "MachineInPanel":          # 下のボタンの段へ移した「ひとつ前・次へ」も、一緒に片づける
                sp = getattr(self, "_foot_spacer", None)
                if sp is not None:
                    self.foot_lay.removeItem(sp)
                    self._foot_spacer = None
                for x in (getattr(w, "b_prev", None), getattr(w, "b_main", None)):
                    try:
                        if x is not None:
                            self.foot_lay.removeWidget(x)
                            x.setParent(None)
                            x.deleteLater()
                    except RuntimeError:
                        pass
            w.setParent(None)
            w.deleteLater()

    def _close_wizard(self):
        """中のかんたん作成を片づける。書いている最中は、今までと同じ確認が出る。片づけたら True。"""
        w = self._wiz
        if w is None:
            return True
        try:
            if getattr(w, "_writer", None) is not None and not w._close_writer():
                return False
        except Exception:
            pass
        self._wiz_closing = True
        try:
            w.reject()
        except Exception:
            pass
        self._wiz_closing = False
        self._drop_wizard()
        return True

    def _push_record(self):
        """はじめてモードでたどった道（機械につないだか・手で打ったか・控えの場所…）を、保存するCSVの「作業の記録」に貯める。"""
        try:
            from . import work_record as WR
            c, rec = self.ctx, self.host.work_rec
            way = ("機械につながず、手で打つ・手順は人が「やりました」で進めた" if c.get("no_machine") else
                   ("機械には入れず、製品の値だけ使った（機械は見ない）" if c.get("skip_machine") else
                    ("機械につないで入れた" if c.get("handoff") else "")))
            rec.put(WR.S_HOW, "はじめてモードのたどった道", way)
            rec.put(WR.S_HOW, "社内の号機", c.get("unit"))
            rec.put(WR.S_WRITE, "パラメータの扱い", {"auto": "アプリが書いた", "manual": "手で打った(アプリは書かない)"}.get(c.get("params"), c.get("params")))
            rec.put(WR.S_PROG, "測定プログラムの扱い", {"auto": "アプリが送った", "manual": "手で用意した(アプリは送らない)"}.get(c.get("prog"), c.get("prog")))
            rec.put(WR.S_WRITE, "書く前の控えの場所", c.get("pre_backups"))
            rec.put(WR.S_WRITE, "機械に入れたあと電源を入れ直した", c.get("cycled_in_wizard") or c.get("cycled"))
            rec.put(WR.S_WRITE, "原点の決め直しが要った", c.get("ref_needed"))
            rec.put(WR.S_MACHINE, "割り当てた軸(種別, 軸)", [f"{k}:{a}" for k, a in (c.get("axes") or [])])
            rec.put(WR.S_MACHINE, "測る前に機械から読んだバックラッシ補正(1851・1852)", c.get("bl_seen"))
            rec.put(WR.S_ORDER, "2軸のうち測った方", c.get("two_axis_done"))
        except Exception:
            pass

    def _save(self):
        self._push_record()
        try:
            self.host.easy_save()
            try:
                _saved = bool(getattr(self.host, "saved", False) or self.host.easy_ctx().get("saved"))
            except Exception:
                _saved = bool(getattr(self.host, "saved", False))
            if _saved:                                      # 2026-12-13 流れの写真: 実機の窓には saved が無く、「✓ 済み」の行が出なかった
                self._record_recent()
                self._plan_done_add()
                try:                                        # 押した結果が見えるように（ボタンが薄くなるだけで、保存できたか分からなかった。2026-12-14 見直し）
                    import ntpath
                    nm = ntpath.basename(str((self.host.easy_ctx() or {}).get("saved_path") or ""))
                except Exception:
                    nm = ""
                self._notice = self._notice_ok = "✓ 保存しました" + (f"（{nm}）" if nm else "") + "。下の「次へ」で進みます。"
        except Exception as e:
            self._notice = f"保存できませんでした: {e}"
        self._refresh()

    # ------------------------------------------------------------ 閉じる
    def done(self, r):
        try:
            app = QtWidgets.QApplication.instance()
            if app is not None and getattr(self, "_click_filter", None) is not None:
                app.removeEventFilter(self._click_filter)
        except Exception:
            pass
        if self._wiz is not None:
            self._close_wizard()
        if self.poller is not None:
            self.poller.stop()
        self._timer.stop()
        super().done(r)

    def reject(self):
        if self._hctx().get("capturing"):
            a = QtWidgets.QMessageBox.question(
                self, "はじめてモード", "測っている途中です。やめますか？（測った値は通常の画面に残ります）",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if a != QtWidgets.QMessageBox.Yes:
                return
        elif not self._unsaved_ok():
            return
        super().reject()
