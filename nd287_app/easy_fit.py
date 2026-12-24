# -*- coding: utf-8 -*-
"""ボタンの字が幅に入りきらないとき、字を1px ずつ小さくして収める（折り返せないボタン用）。
会社PCの字体は幅が広く、こちらで入っていたボタンの字が切れた（2026-12-24）。最小は min_px。それでも入らなければそのまま。"""
from PySide6 import QtCore, QtGui, QtWidgets


class _Fit(QtCore.QObject):
    def __init__(self, btn, min_px, pad):
        super().__init__(btn)
        self.btn, self.min_px, self.pad = btn, min_px, pad
        self.base_qss = btn.styleSheet()
        self.base_px = None
        self.cur = None
        btn.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show, QtCore.QEvent.FontChange):
            QtCore.QTimer.singleShot(0, self.fit)
        return False

    def fit(self):
        b = self.btn
        try:
            if not b.isVisible() or b.width() < 20 or not b.text():
                return
            if self.base_px is None:
                self.base_px = max(self.min_px, b.fontInfo().pixelSize())
            avail = b.width() - self.pad
            px = self.base_px
            while px > self.min_px:
                f = QtGui.QFont(b.font())
                f.setPixelSize(px)
                if QtGui.QFontMetrics(f).horizontalAdvance(b.text()) <= avail:
                    break
                px -= 1
            if px != self.cur:
                self.cur = px
                if self.base_qss:                      # 自分の書式を持つボタン: その書式の字の大きさだけ差し替える
                    b.setStyleSheet(self.base_qss + (f"QPushButton{{font-size:{px}px;}}" if px != self.base_px else ""))
                else:                                  # 窓全体の書式で決まるボタン: 書式は触らず、字体の大きさだけ変える（背景・枠を消さない）
                    b.setProperty("fp", int(px) if px != self.base_px else 0)
                    b.style().unpolish(b)
                    b.style().polish(b)
        except RuntimeError:
            pass


def fit_text(btn, min_px=10, pad=30):
    """btn の字が幅に入りきらないとき縮める。何度呼んでもよい。"""
    if btn is not None and not btn.property("_fit_on"):
        btn.setProperty("_fit_on", True)
        _Fit(btn, min_px, pad)
    return btn


# 窓全体の書式に足す: ボタンの字の大きさの段（fit_text が property "fp" で選ぶ）。物の名前ごとに、より具体的な決まりにして勝たせる
FIT_QSS = "".join(f'QPushButton#{n}[fp="{px}"]{{font-size:{px}px;}}\n' for n in ("act", "back", "next", "fallback", "sub", "chip") for px in range(8, 21))
