# -*- coding: utf-8 -*-
"""写真を撮る道具用: 窓の中で、字が切れていそうな部品（入りきらない字・隠れる行）を探す。
画面には何も足さない。flow_shots.py の snap() から呼ぶだけ（結果.txt に ★切れ として出る）。"""
from PySide6 import QtWidgets


def _name(w):
    t = ""
    if hasattr(w, "text"):
        try:
            t = w.text()
        except Exception:
            t = ""
    t = " ".join(t.replace("\n", " ").split())
    return f"{type(w).__name__}「{t[:40]}」"


def find(root):
    """root の下で見えている部品のうち、いまの大きさに字が入りきらない物の一覧（文）。"""
    out, seen = [], set()
    for w in root.findChildren(QtWidgets.QWidget):
        try:
            if not w.isVisible() or w.width() < 4 or w.height() < 4:
                continue
            if isinstance(w, QtWidgets.QLabel):
                if not w.text() or w.pixmap() is not None and not w.text():
                    continue
                if w.wordWrap():
                    need = w.heightForWidth(w.width())
                    if need > w.height() + 2:
                        msg = f"{_name(w)} 折り返しの字が{need - w.height()}px切れる（高さ{w.height()}・要{need}）"
                    else:
                        continue
                else:
                    sh = w.sizeHint()
                    if sh.width() > w.width() + 2 or sh.height() > w.height() + 2:
                        msg = f"{_name(w)} 字が入らない（幅{w.width()}・要{sh.width()}／高さ{w.height()}・要{sh.height()}）"
                    else:
                        continue
            elif isinstance(w, QtWidgets.QAbstractButton):
                if not w.text():
                    continue
                sh = w.sizeHint()
                if sh.width() > w.width() + 2 or sh.height() > w.height() + 2:
                    msg = f"{_name(w)} 字が入らない（幅{w.width()}・要{sh.width()}／高さ{w.height()}・要{sh.height()}）"
                else:
                    continue
            else:
                continue
            key = msg.split("（")[0]
            if key in seen:
                continue
            seen.add(key)
            out.append(msg)
        except RuntimeError:
            continue
    return out


def hscroll(root):
    """横に動かす棒が出ている入れ物（普通は出ない。出たら中のどれかが幅を取りすぎている）と、幅を取っている部品。"""
    out = []
    for sc in root.findChildren(QtWidgets.QScrollArea):
        try:
            if not sc.isVisible():
                continue
            hb = sc.horizontalScrollBar()
            if hb.maximum() <= 0 or not hb.isVisible():
                continue
            vw = sc.viewport().width()
            wide = []
            for w in sc.widget().findChildren(QtWidgets.QWidget):
                if w.isVisible() and w.minimumSizeHint().width() > vw - 4:
                    par = w.parentWidget()
                    wide.append(f"{_name(w)} obj={w.objectName()!r} 親={type(par).__name__ if par else ''}/{par.objectName() if par else ''} 最小幅{w.minimumSizeHint().width()} 中の字={[c.text()[:20] for c in w.findChildren(QtWidgets.QLabel)][:2]}")
            out.append(f"横の棒が出ている（はみ出し{hb.maximum()}px・見える幅{vw}）: " + " / ".join(wide[:4]))
        except RuntimeError:
            continue
    return out
