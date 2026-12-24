# -*- coding: utf-8 -*-
"""字11pt以上の主画面の「見た目」（色・線・題の帯・角の丸み）。2026-12-24 ゆうさんが色「1 仕切りをはっきり」を選んだ。
色・線・丸みの値は themes.BIG_STYLE の1か所だけ（ここは表から QSS を作るだけ。色の字を直接は書かない）。
10pt以下は何も変えない。apply(win, True/False) は何度呼んでもよい。False で元の見た目へ戻す。
ボタン・欄・表の値は無くさず、窓・確認・止まる所は足さない。"""
from PySide6 import QtCore, QtGui, QtWidgets
from .themes import BIG_STYLE as S


def qss():
    r = S["radius_card"]
    return f"""
QWidget#lkRight > QLabel {{ color: {S['on_ground']}; font-weight: bold; }}
QLineEdit {{ placeholder-text-color: {S['text_unit']}; }}
QMainWindow, QWidget#lkCentral {{ background: {S['ground']}; }}
/* ---- 上のボタンの帯 ---- */
QToolBar#topBar {{ background: {S['bar_bg']}; border: none; }}
QToolBar#topBar QPushButton, QToolBar#topBar QToolButton {{ background: transparent; border: none; border-radius: 15px;
    color: {S['bar_text']}; padding: 3px 9px; }}
QToolBar#topBar QPushButton:hover, QToolBar#topBar QToolButton:hover {{ background: rgba(255,255,255,41); color: {S['bar_text']}; border: none; }}
QToolBar#topBar QPushButton:disabled {{ color: rgba(255,255,255,92); background: transparent; border: none; }}
QToolBar#topBar QFrame#topSep {{ background: rgba(255,255,255,56); margin: 6px 2px; }}
QToolBar#topBar QPushButton[now="true"] {{ background: {S['now_bg']}; color: {S['now_text']}; border: none; font-weight: bold; }}
QToolBar#topBar QPushButton[now="true"]:disabled {{ background: transparent; color: rgba(255,255,255,92); }}
QToolBar#topBar QPushButton#topMain {{ background: {S['now_bg']}; color: {S['now_text']}; border: none; font-weight: bold; }}
QToolBar#topBar QPushButton#topMain:disabled {{ background: transparent; color: rgba(255,255,255,92); }}
QToolBar#topBar QPushButton#topEasy {{ background: transparent; border: 1.5px solid {S['easy_border']}; color: {S['easy_text']}; font-weight: bold; }}
QToolBar#topBar QPushButton#topEasy:hover {{ background: rgba(255,255,255,41); }}
/* ---- 案内の帯 ---- */
QToolBar#flowBar {{ background: {S['flow_bg']}; border: none; border-bottom: 1px solid {S['flow_line']}; }}
QToolBar#flowBar QPushButton#primary {{ background: {S['blue']}; color: #ffffff; border: none; border-radius: 14px; padding: 4px 16px; font-weight: bold; }}
QToolBar#flowBar QPushButton#chip {{ background: transparent; border: none; color: {S['text_unit']}; }}
/* ---- 一番下の帯 ---- */
QStatusBar {{ background: {S['bar_bg']}; color: {S['bar_status_text']}; }}
QStatusBar QLabel {{ color: {S['bar_status_text']}; background: transparent; }}
QStatusBar QPushButton {{ color: {S['bar_status_text']}; background: transparent; border: none; }}
QStatusBar QComboBox {{ color: {S['bar_status_text']}; background: transparent; border: none; }}
/* ---- グラフの題の帯と枠 ---- */
QWidget#lkBand {{ background: {S['gband_bg']}; border: 1px solid {S['card_border']}; border-bottom: none;
    border-top-left-radius: {r}; border-top-right-radius: {r}; }}
QWidget#lkBand QLabel {{ background: transparent; color: {S['gband_text']}; font-size: 16px; }}
QLabel#lkBandL {{ background: {S['gband_bg']}; border: 1px solid {S['card_border']}; border-bottom: none;
    border-top-left-radius: {r}; border-top-right-radius: {r}; color: {S['gband_text']}; font-size: 16px; padding-left: 10px; }}
QGraphicsView#lkPlot {{ background: #ffffff; border: 1px solid {S['card_border']};
    border-bottom-left-radius: {r}; border-bottom-right-radius: {r}; }}
/* ---- 切り替え（補正前/補正後…・種類） ---- */
QWidget#lkSeg {{ background: {S['seg_bg']}; border-radius: 8px; }}
/* ---- 右の列 ---- */
QLabel#lkCounts {{ background: #ffffff; border-radius: 11px; }}
QLabel#lkVerdict {{ background: #ffffff; border: 1px solid {S['card_border']}; border-radius: {r}; }}
QPushButton#lkRemeasure {{ background: {S['input_bg']}; color: {S['blue']}; border: none; border-radius: 6px; font-weight: bold; }}
QTableWidget#lkTbl {{ background: #ffffff; border: 1px solid {S['card_border']}; border-radius: {r}; gridline-color: {S['row_line']}; }}
QTableWidget#lkTbl QHeaderView::section {{ background: {S['band_bg']}; color: {S['band_text']}; border: none; padding: 2px 6px;
    font-weight: bold; }}
QTableWidget#lkTbl QTableCornerButton::section {{ background: {S['band_bg']}; border: none; }}
"""


class _RowLine(QtWidgets.QStyledItemDelegate):
    """行の下に細い線（縦の線は引かない）。"""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        painter.save()
        painter.setPen(QtGui.QPen(QtGui.QColor(S["row_line"]), 1))
        r = option.rect
        painter.drawLine(r.left(), r.bottom(), r.right(), r.bottom())
        painter.restore()


def _remember(win, w, prop_getter):
    d = win.__dict__.setdefault("_lk_saved", [])
    d.append((w, prop_getter))


def apply(win, on):
    on = bool(on)
    if getattr(win, "_lk_on", False) == on:
        if on:
            refresh(win)
        return
    win._lk_on = on
    cw = win.centralWidget()
    if on:
        win._lk_prev_qss = win.styleSheet()
        if cw is not None:
            cw.setObjectName("lkCentral")
        win.setStyleSheet(win._lk_prev_qss + qss())
        g = getattr(win, "plots_grid", None)
        if g is not None:
            g.setColumnStretch(0, 17); g.setColumnStretch(1, 8)        # 右のグラフの題の帯に「ウォーム ● CW ● CCW」が入る幅
        _structure(win, True)
        _strip(win, True)
    else:
        win.setStyleSheet(getattr(win, "_lk_prev_qss", ""))
        g = getattr(win, "plots_grid", None)
        if g is not None:
            g.setColumnStretch(0, 7); g.setColumnStretch(1, 3)
        if cw is not None and cw.objectName() == "lkCentral":
            cw.setObjectName("")
        _structure(win, False)
        _strip(win, False)
    _repolish(win)


def _strip(win, on):
    ss = getattr(win, "flow_steps", None)
    if ss is not None:
        ss._look = on
        ss.update()


def _repolish(win):
    for w in [win] + win.findChildren(QtWidgets.QWidget):
        st = w.style()
        st.unpolish(w)
        st.polish(w)
    win.update()


def _structure(win, on):
    """名前の付いていない部品に名前を付ける（QSS が当たる所）。"""
    pairs = []
    for leg, plot in ((win.legend_wheel, win.plot_wheel), (win.legend_worm, win.plot_worm), (win.legend_rep, win.plot_rep)):
        par = leg.parentWidget()
        if par is not None and par is not win.rep_box and par.layout() is not None and par.layout().count() <= 2:
            pairs.append((par, "lkBand", plot))
        else:
            pairs.append((leg, "lkBandL", plot))
    for band, name, plot in pairs:
        band.setObjectName(name if on else "")
        plot.setObjectName("lkPlot" if on else "")
        try:
            plot.setFrameShape(QtWidgets.QFrame.NoFrame if on else QtWidgets.QFrame.StyledPanel)
        except Exception:
            pass
    for nm in ("counts", "live"):
        lb = getattr(win, nm, None)
        if lb is not None:
            lb.setObjectName("lkCounts" if on else "")
    rc = getattr(win, "right_col", None)
    if rc is not None:
        rc.setObjectName("lkRight" if on else "")
    v = getattr(win, "lbl_verdict", None)
    if v is not None:
        v.setObjectName("lkVerdict" if on else "")
    b = getattr(win, "b_remeasure_here", None)
    if b is not None:
        b.setObjectName("lkRemeasure" if on else "")
    for t in (win.table_series, getattr(win, "table_series2", None), win.table_misc, getattr(win, "table_spec", None),
              getattr(win, "table_rep5", None)):
        if t is not None:
            t.setObjectName("lkTbl" if on else "")
            t.setShowGrid(not on)
            t.setItemDelegate(_RowLine(t) if on else QtWidgets.QStyledItemDelegate(t))


def refresh(win):
    pass


def active(win):
    return bool(getattr(win, "_lk_on", False))


def style_verdict(win, card, ok, ng):
    """判定の札: 丸いしるし（緑の✓／赤の!）＋ 大きい字。下の「測り直し」ボタンは別（lkRemeasure）。"""
    col = S["ok"] if ok else S["ng"]
    txt = S["ok_text"] if ok else S["ng_text"]
    card.setStyleSheet(f"QLabel#lkVerdict {{ font-weight:bold; font-size:19px; color:{txt}; padding-left:52px; padding-top:6px; padding-bottom:6px; }}")
    card.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
    ic = card.findChild(QtWidgets.QLabel, "lkIcon")
    if ic is None:
        ic = QtWidgets.QLabel(card)
        ic.setObjectName("lkIcon")
        ic.setAlignment(QtCore.Qt.AlignCenter)
        ic.setFixedSize(34, 34)
    ic.setText("✓" if ok else "!")
    ic.setStyleSheet(f"background:{col}; color:#ffffff; border-radius:17px; font-weight:bold; font-size:20px; border:none;")
    ic.move(10, max(0, (card.height() - 34) // 2) if card.height() > 40 else 4)
    ic.show()


_HEAD_NAMES = {"series2": ("単一・隣接", "単一", "隣接"), "series": ("精度と傾き", "精度PP", "傾き")}


def _num_item(it, c):
    if it is None:
        return
    fl = it.textAlignment()
    it.setTextAlignment(int((QtCore.Qt.AlignLeft if c == 0 else QtCore.Qt.AlignRight) | QtCore.Qt.AlignVCenter))


def style_tables(win):
    """右の結果の表: 見出しは題の帯（左に題・右に列名）・名前は左・数字は右そろえで太く・規格の行は普通の太さ。"""
    for key, t in (("series", win.table_series), ("series2", getattr(win, "table_series2", None))):
        if t is None or t.columnCount() != 3:
            continue
        names = _HEAD_NAMES[key]
        hdr = [t.horizontalHeaderItem(i) for i in range(3)]
        if hdr[0] is not None and hdr[0].text() == "系列":
            for i, nm in enumerate(names):
                hdr[i].setText(nm)
                hdr[i].setTextAlignment(int((QtCore.Qt.AlignLeft if i == 0 else QtCore.Qt.AlignRight) | QtCore.Qt.AlignVCenter))
    tabs = [win.table_series, getattr(win, "table_series2", None), getattr(win, "table_spec", None), win.table_misc,
            getattr(win, "table_rep5", None)]
    base = QtGui.QBrush()
    for t in tabs:
        if t is not None and t.objectName() != "lkTbl":
            t.setObjectName("lkTbl")
            t.setShowGrid(False)
            t.setItemDelegate(_RowLine(t))
            t.style().unpolish(t); t.style().polish(t)
    for t in tabs:
        if t is None or not t.isVisible() and t.rowCount() == 0:
            continue
        ncol = t.columnCount()
        for r in range(t.rowCount()):
            i0 = t.item(r, 0)
            if i0 is None:
                continue
            if t is getattr(win, "table_spec", None):
                import re
                nt = re.sub(r'[（(][^）)]*?規格\s*([\d.]+)\s*["″”]?[）)]', r' ≦\1″', i0.text()).replace("精度規格 ", "")
                if nt != i0.text():
                    i0.setText(nt)
            tx = i0.text()
            spec_row = tx.endswith("規格") and "型式" not in tx
            title_row = ("型式の精度" in tx.replace("\n", "")) or tx.startswith("― ") or tx.startswith("一 ")
            for c in range(ncol):
                it = t.item(r, c)
                if it is None:
                    continue
                f = it.font()
                if title_row:
                    if c == 0 and ncol >= 2 and t.columnSpan(r, 0) < ncol:
                        t.setSpan(r, 0, 1, ncol)
                    if c == 0:
                        it.setText("― 型式の精度規格 ―" if (t is getattr(win, "table_spec", None) and r == 0) or "型式の精度" in it.text().replace("\n", "") else it.text())
                    it.setBackground(QtGui.QColor(S["band_bg"]))
                    it.setForeground(QtGui.QColor(S["band_text"]))
                    f.setBold(True)
                    it.setFont(f)
                    it.setTextAlignment(int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter))
                    continue
                it.setBackground(base)
                if spec_row:
                    it.setForeground(QtGui.QColor(S["text_unit"]))
                    f.setBold(False)
                else:
                    f.setBold(c > 0 and ncol >= 3)
                    if c == 0:
                        f.setBold(False)
                it.setFont(f)
                if ncol >= 2:
                    it.setTextAlignment(int((QtCore.Qt.AlignLeft if c == 0 else QtCore.Qt.AlignRight) | QtCore.Qt.AlignVCenter))
