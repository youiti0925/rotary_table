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
*[lkClear="true"] {{ background: transparent; }}
QScrollArea[lkClear="true"] {{ background: transparent; border: none; }}
QScrollArea[lkClear="true"] > QWidget > QWidget {{ background: transparent; }}
QScrollArea[lkClear="true"] QScrollBar:vertical {{ background: {S['ground']}; width: 8px; margin: 0; }}
QScrollArea[lkClear="true"] QScrollBar::handle:vertical {{ background: rgba(255,255,255,120); border-radius: 4px; min-height: 24px; }}
QScrollArea[lkClear="true"] QScrollBar::add-line:vertical, QScrollArea[lkClear="true"] QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollArea[lkClear="true"] QScrollBar:horizontal {{ background: {S['ground']}; height: 8px; margin: 0; }}
QScrollArea[lkClear="true"] QScrollBar::handle:horizontal {{ background: rgba(255,255,255,120); border-radius: 4px; min-width: 24px; }}
QScrollArea[lkClear="true"] QScrollBar::add-line:horizontal, QScrollArea[lkClear="true"] QScrollBar::sub-line:horizontal {{ width: 0; }}
QFrame#lkCard {{ background: #ffffff; border: 1px solid {S['card_border']}; border-radius: {r}; }}
QFrame#lkCard QLabel {{ background: transparent; border: none; }}
QWidget#lkSeg {{ background: {S['seg_bg']}; border-radius: 8px; }}
QPushButton#lkTool {{ background: transparent; border: none; color: {S['on_ground']}; padding: 2px 8px; }}
QPushButton#lkTool:hover {{ background: rgba(255,255,255,41); border-radius: 6px; }}
QPushButton#lkOps {{ background: {S['band_bg']}; color: {S['on_ground']}; border: none; border-radius: 6px; padding: 2px 8px; }}
QPushButton#lkOps:disabled {{ background: {S['band_bg']}; color: #b9c8ea; border: none; }}
QWidget#lkRight > QLabel {{ color: {S['on_ground']}; font-weight: bold; }}
QLineEdit {{ placeholder-text-color: {S['text_unit']}; }}
QMainWindow, QWidget#lkCentral {{ background: {S['ground']}; }}
/* ---- 上のボタンの帯 ---- */
QToolBar#topBar {{ background: {S['bar_bg']}; border: none; }}
QToolBar#topBar QWidget {{ background: transparent; }}
QToolBar#topBar QScrollArea {{ border: none; }}
QToolBar#flowBar QWidget {{ background: transparent; }}
/* ---- 帯の中のボタンが開くメニュー・選ぶ欄の一覧（「その他 ▾」など）----
   上の「QWidget は透明」を受けると、開いたメニューの地が塗られず黒地になる（2026-12-25 別PC 12pt）。
   この窓の規則はアプリ全体のテーマの規則より強いので、ここで地と字をはっきり指定する。 */
QToolBar#topBar QMenu, QToolBar#flowBar QMenu, QStatusBar QMenu {{ background: #ffffff; color: {S['text']};
    border: 1px solid {S['card_border']}; }}
QToolBar#topBar QMenu::item, QToolBar#flowBar QMenu::item, QStatusBar QMenu::item {{ background: transparent; color: {S['text']}; padding: 4px 22px 4px 22px; }}
QToolBar#topBar QMenu::item:selected, QToolBar#flowBar QMenu::item:selected, QStatusBar QMenu::item:selected {{ background: {S['blue']}; color: #ffffff; }}
QToolBar#topBar QMenu::item:disabled, QToolBar#flowBar QMenu::item:disabled, QStatusBar QMenu::item:disabled {{ background: transparent; color: {S['text_dim']}; }}
QToolBar#topBar QMenu::separator, QToolBar#flowBar QMenu::separator, QStatusBar QMenu::separator {{ height: 1px; background: {S['line']}; margin: 3px 6px; }}
QToolBar#topBar QAbstractItemView, QToolBar#flowBar QAbstractItemView, QStatusBar QAbstractItemView {{ background: #ffffff; color: {S['text']};
    border: 1px solid {S['card_border']}; selection-background-color: {S['blue']}; selection-color: #ffffff; }}
QToolBar#topBar QPushButton, QToolBar#topBar QToolButton {{ background: transparent; border: none; border-radius: 15px;
    color: {S['bar_text']}; padding: 3px 9px; }}
QToolBar#topBar QPushButton:hover, QToolBar#topBar QToolButton:hover {{ background: rgba(255,255,255,41); color: {S['bar_text']}; border: none; }}
QToolBar#topBar QPushButton:disabled {{ color: rgba(255,255,255,92); background: transparent; border: none; }}
QToolBar#topBar QFrame#topSep {{ background: rgba(255,255,255,56); margin: 6px 2px; }}
QToolBar#topBar QPushButton[now="true"] {{ background: {S['now_bg']}; color: {S['now_text']}; border: none; border-radius: 13px; padding: 3px 14px; font-weight: bold; }}
QToolBar#topBar QPushButton[now="true"]:disabled {{ background: transparent; color: rgba(255,255,255,92); }}
QToolBar#topBar QPushButton#topMain {{ background: transparent; color: #ffffff; border: none; border-radius: 13px; padding: 3px 14px; font-weight: bold; }}
QToolBar#topBar QPushButton#topMain:disabled {{ background: transparent; color: rgba(255,255,255,92); }}
QToolBar#topBar QPushButton[now="true"][lkPlain="true"] {{ background: transparent; color: #ffffff; font-weight: bold; }}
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
QLabel#lkVerdict {{ background: transparent; border: none; }}
QPushButton#lkRemeasure {{ background: {S['input_bg']}; color: {S['blue']}; border: none; border-radius: 6px; font-weight: bold; padding: 1px 8px; }}
QTableWidget#lkTbl {{ background: #ffffff; border: 1px solid {S['card_border']}; border-radius: {r}; gridline-color: {S['row_line']}; }}
QTableWidget#lkTbl::item {{ padding-left: 4px; padding-right: 4px; }}
QTableWidget#lkTbl QHeaderView::section {{ background: {S['band_bg']}; color: {S['band_text']}; border: none; padding: 0px 6px;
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
            g.setColumnStretch(0, 17); g.setColumnStretch(1, 0 if win.plot_worm.isHidden() else 8)        # 右のグラフの題の帯に「ウォーム ● CW ● CCW」が入る幅（再現性だけでウォームを隠している時は幅を取らない。2026-12-25）
        _structure(win, True)
        _strip(win, True)
    else:
        win.setStyleSheet(getattr(win, "_lk_prev_qss", ""))
        g = getattr(win, "plots_grid", None)
        if g is not None:
            g.setColumnStretch(0, 7); g.setColumnStretch(1, 0 if win.plot_worm.isHidden() else 3)
        if cw is not None and cw.objectName() == "lkCentral":
            cw.setObjectName("")
        _structure(win, False)
        _strip(win, False)
    try:
        win.refresh_kind_choices()          # 種類のボタンを今の見た目で作り直す
    except Exception:
        pass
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


def _clear_props(win, on):
    ws = [getattr(win, "_b_col", None), getattr(win, "side_col", None) and win.side_col.parentWidget(), win.plots_widget, win.plots_widget.parentWidget(), getattr(win, "bar_scroll", None), getattr(win, "right_scroll", None),
          getattr(win, "right_col", None), getattr(win, "side_col", None)]
    bs = getattr(win, "bar_scroll", None)
    if bs is not None:
        ws += [bs.viewport(), bs.widget()]
    rs = getattr(win, "right_scroll", None)
    if rs is not None:
        ws += [rs.viewport()]
    for w in ws:
        if w is not None:
            w.setProperty("lkClear", "true" if on else None)


def _set_ss(win, w, qss, on):
    d = win.__dict__.setdefault("_lk_ss", {})
    if on:
        d.setdefault(w, w.styleSheet())
        w.setStyleSheet(qss)
    elif w in d:
        w.setStyleSheet(d.pop(w))


_ARROW = []


def white_arrow():
    """帯の中の「▾」（白）の絵。"""
    if _ARROW:
        return _ARROW[0]
    import os, tempfile
    d = os.path.join(tempfile.gettempdir(), "nd287_spin_arrows")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "down_white.png")
    pm = QtGui.QPixmap(9, 6)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor("#ffffff"))
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(0.5, 0.5), QtCore.QPointF(8.5, 0.5), QtCore.QPointF(4.5, 5.5)]))
    p.end()
    pm.save(f)
    _ARROW.append(f.replace("\\", "/"))
    return _ARROW[0]


def seg_css():
    """種類の切り替え（溝の中）。選んだ所は白い面に青の太字。"""
    return ("QPushButton{padding:2px 6px; border:none; background:transparent; color:%s; border-radius:6px; %%s}"
            "QPushButton:checked{background:#ffffff; color:%s; font-weight:bold;}" % (S["text_sub"], S["blue"]))


def _structure(win, on):
    """名前の付いていない部品に名前を付ける・白い枠に入れる（QSS が当たる所）。"""
    _clear_props(win, on)
    pairs = []
    for leg, plot in ((win.legend_wheel, win.plot_wheel), (win.legend_worm, win.plot_worm), (win.legend_rep, win.plot_rep)):
        par = leg.parentWidget()
        if par is not None and par is not win.rep_box and par.layout() is not None and par.layout().count() <= 4:
            pairs.append((par, "lkBand", plot))
        else:
            pairs.append((leg, "lkBandL", plot))
    for band, name, plot in pairs:
        band.setObjectName(name if on else "")
        band.setFixedHeight(28) if on else (band.setMinimumHeight(0), band.setMaximumHeight(16777215))
        plot.setObjectName("lkPlot" if on else "")
        try:
            plot.setFrameShape(QtWidgets.QFrame.NoFrame if on else QtWidgets.QFrame.StyledPanel)
        except Exception:
            pass
    # 枠と枠の間は 8（青が見える）
    g = getattr(win, "plots_grid", None)
    if g is not None:
        g.setHorizontalSpacing(8 if on else 4)
    pl = win.plots_widget.layout()
    if pl is not None:
        pl.setSpacing(8 if on else 2)
    rl = win.right_col.layout()
    rl.setSpacing(8 if on else 2)
    # 「受信」は帯の中で空の白い札にならない（データ数の札だけ白）
    lv = getattr(win, "live", None)
    if lv is not None:
        _set_ss(win, lv, "color:%s; padding:2px; background:transparent;" % S["text_unit"], on)
    c = getattr(win, "counts", None)
    if c is not None:
        c.setObjectName("lkCounts" if on else "")
    # 切り替え・ツール
    cb = getattr(win, "corr_bar", None)
    if cb is not None:
        cb.setObjectName("lkSeg" if on else "")
        for b in (win.b_before, win.b_after, win.b_pitch):
            _set_ss(win, b, ("QPushButton{border:none; background:transparent; color:%s; border-radius:6px; margin:1px; padding:2px 8px;}"
                             "QPushButton:checked{background:#ffffff; color:%s; font-weight:bold;}" % (S["text_sub"], S["blue"])), on)
    for nm in ("b_zoom", "b_detail", "b_jis", "b_adjmark"):
        b = getattr(win, nm, None)
        if b is not None:
            b.setObjectName("lkTool" if on else "")
            _set_ss(win, b, "", on) if on else _set_ss(win, b, "", False)
    for nm in ("b_cancel", "b_take", "b_undo_pt", "b_back1"):
        b = getattr(win, nm, None)
        if b is not None:
            b.setObjectName("lkOps" if on else b.objectName() if b.objectName() != "lkOps" else "")
    ops = getattr(win, "ops_group", None)
    if ops is not None:
        for b in ops.findChildren(QtWidgets.QPushButton):
            if b.objectName() in ("", "lkOps"):
                b.setObjectName("lkOps" if on else "")
    ol = ops.layout() if ops is not None else None
    if ol is not None:                                   # 中止・手動取込・1点戻る がくっついて見えるので、間をあける
        if on:
            win.__dict__.setdefault("_lk_ops_sp", ol.spacing())
            ol.setSpacing(8)
        elif "_lk_ops_sp" in win.__dict__:
            ol.setSpacing(win._lk_ops_sp)
    for nm in ("b_read", "b_start"):
        b = getattr(win, nm, None)
        if b is not None:
            b.setProperty("lkPlain", "true" if on else None)
    fl = getattr(win, "lbl_flow", None)
    if fl is not None:
        if on:
            win._lk_fl_al = fl.alignment()
            fl.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        elif getattr(win, "_lk_fl_al", None) is not None:
            fl.setAlignment(win._lk_fl_al)
    lr = getattr(win, "legend_rep", None)
    if lr is not None:
        lr.setAlignment((QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter) if on else QtCore.Qt.AlignCenter)
        _set_ss(win, lr, "padding:0 6px 0 9px;", on)
    c = getattr(win, "counts", None)
    if c is not None and c.parentWidget() is not None and c.parentWidget().layout() is not None:
        lay_ = c.parentWidget().layout()
        try:
            lay_.setAlignment(c, QtCore.Qt.AlignRight if on else QtCore.Qt.Alignment())
        except Exception:
            pass
    # 注意の帯（傾斜を測る…）: 白・左に赤5・丸み8
    ab = getattr(win, "axis_box", None)
    if ab is not None:
        _set_ss(win, ab, "QFrame#axisCaution { background:#ffffff; border:none; border-left:5px solid %s; border-radius:8px; }" % S["ng"], on)
        cap = getattr(win, "axis_pic_cap", None)
        if cap is not None and on:
            cap.setStyleSheet("color:%s; background:%s; border:none; border-radius:6px; padding:0px 8px; font-weight:bold;" % (S["warn_text"], S["warn_bg"]))
    # 右の列: 判定の札・測り直し・種類の1行を1枚の白い枠へ
    _verdict_card(win, on)
    for nm in ("lbl_verdict",):
        pass
    b = getattr(win, "b_remeasure_here", None)
    if b is not None:
        b.setObjectName("lkRemeasure" if on else "")
    rc = getattr(win, "right_col", None)
    if rc is not None:
        rc.setObjectName("lkRight" if on else "")
    v = getattr(win, "lbl_verdict", None)
    if v is not None:
        v.setObjectName("lkVerdict" if on else "")
    for t in (win.table_series, getattr(win, "table_series2", None), win.table_misc, getattr(win, "table_spec", None),
              getattr(win, "table_rep5", None)):
        if t is not None:
            t.setObjectName("lkTbl" if on else "")
            t.setShowGrid(not on)
            t.setItemDelegate(_RowLine(t) if on else QtWidgets.QStyledItemDelegate(t))
    # 種類の切り替えの溝
    kb = getattr(win, "kind_btn_box", None)
    if kb is not None:
        kb.setObjectName("lkSeg" if on else "")
        kl = getattr(win, "_kind_btn_lay", None)
        if kl is not None:
            if on:
                win._lk_kl_old = kl.contentsMargins()
                kl.setContentsMargins(3, 3, 3, 3)
            elif getattr(win, "_lk_kl_old", None) is not None:
                kl.setContentsMargins(win._lk_kl_old)


def _verdict_card(win, on):
    rl = win.right_col.layout()
    card = getattr(win, "_lk_card", None)
    v = getattr(win, "lbl_verdict", None)
    rb = getattr(win, "b_remeasure_here", None)
    if v is None or rb is None:
        return
    title = None
    for i in range(rl.count()):
        w = rl.itemAt(i).widget()
        if isinstance(w, QtWidgets.QLabel) and w is not v and w.objectName() in ("",) and w.parentWidget() is win.right_col:
            title = w
            break
    if on and card is None:
        card = QtWidgets.QFrame()
        card.setObjectName("lkCard")
        cl = QtWidgets.QVBoxLayout(card)
        cl.setContentsMargins(10, 3, 10, 4)
        cl.setSpacing(2)
        idx = rl.indexOf(v)
        win._lk_card_orig = [(w, rl.indexOf(w)) for w in (v, rb, title) if w is not None]
        rl.insertWidget(idx, card)
        for w in (v, rb, title):
            if w is not None:
                rl.removeWidget(w)
                cl.addWidget(w)
        if title is not None:
            title.setStyleSheet("color:%s; font-weight:normal; background:transparent;" % S["text_unit"])
            title.setObjectName("lkTitle")
        win._lk_card = card
        win._lk_title = title
    elif not on and card is not None:
        cl = card.layout()
        orig = win._lk_card_orig
        for w, _i in orig:
            cl.removeWidget(w)
        pos = rl.indexOf(card)
        rl.removeWidget(card)
        for k, (w, _i) in enumerate(orig):
            rl.insertWidget(pos + k, w)
            w.setVisible(True) if False else None
        t = getattr(win, "_lk_title", None)
        if t is not None:
            t.setStyleSheet("")
            t.setObjectName("")
        card.deleteLater()
        win._lk_card = None


def sync_card(win):
    card = getattr(win, "_lk_card", None)
    if card is None:
        return
    ws = [w for w in (win.lbl_verdict, win.b_remeasure_here, getattr(win, "_lk_title", None)) if w is not None]
    card.setVisible(any(w.isVisibleTo(card) for w in ws))


def refresh(win):
    pass


def active(win):
    return bool(getattr(win, "_lk_on", False))


def style_verdict(win, card, ok, ng):
    """判定の札: 丸いしるし（緑の✓／赤の!）＋ 大きい字。下の「測り直し」ボタンは別（lkRemeasure）。"""
    col = S["ok"] if ok else S["ng"]
    txt = S["ok_text"] if ok else S["ng_text"]
    card.setStyleSheet(f"QLabel#lkVerdict {{ font-weight:bold; font-size:19px; color:{txt}; padding-left:52px; padding-top:2px; padding-bottom:2px; }}")
    card.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
    card.setMinimumHeight(38)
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


def _tidy_rows(win):
    """右の結果を1画面に収める: ①値が全部「—」の規格の行は隠す ②再現性の見出し行と「全ブロック最大」を「精度と傾き」の表の下へ
    ③出典の行は右の列のいちばん下へ。"""
    if getattr(win, "_lk_busy", False):
        return
    win._lk_busy = True
    try:
        changed = set()
        ts = win.table_series
        if ts.columnCount() == 3:
            for r in range(ts.rowCount()):
                a, b, c = (ts.item(r, i) for i in range(3))
                if a is not None and a.text().endswith("規格") and b is not None and c is not None \
                        and b.text().strip() in ("—", "-", "―") and c.text().strip() in ("—", "-", "―") and not ts.isRowHidden(r):
                    ts.setRowHidden(r, True)
                    changed.add(ts)
        tm = win.table_misc
        if tm.columnCount() == 3 and ts.columnCount() == 3:
            for r in range(tm.rowCount() - 1):
                a, b = tm.item(r, 0), tm.item(r, 1)
                if a is not None and a.text() == "再現性" and b is not None and b.text() == "CW" and not tm.isRowHidden(r):
                    for k in (r, r + 1):
                        n = ts.rowCount()
                        ts.insertRow(n)
                        for c in range(3):
                            it = tm.item(k, c)
                            if it is not None:
                                it = it.clone()
                                if c == 0:
                                    it.setText(it.text())
                                ts.setItem(n, c, it)
                        tm.setRowHidden(k, True)
                    changed.update((ts, tm))
                    break
        sp = getattr(win, "table_spec", None)
        lab = getattr(win, "_lk_src", None)
        if lab is None:
            lab = QtWidgets.QLabel("")
            lab.setObjectName("lkSrc")
            lab.setStyleSheet("color:%s; background:transparent; padding:2px 6px;" % S["on_ground"])
            win.right_col.layout().addWidget(lab)
            win._lk_src = lab
        src = ""
        if sp is not None:
            for r in range(sp.rowCount()):
                a = sp.item(r, 0)
                if a is not None and a.text().startswith("出典"):
                    src = a.text()
                    if not sp.isRowHidden(r):
                        sp.setRowHidden(r, True)
                        changed.add(sp)
        lab.setText(src)
        lab.setVisible(bool(src))
        t2 = getattr(win, "table_series2", None)
        if t2 is not None and t2.columnCount() == 3 and t2.rowCount():
            hh2 = t2.horizontalHeader()
            hh2.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
            bf_ = QtGui.QFont(t2.font()); bf_.setBold(True)
            fm_ = QtGui.QFontMetrics(bf_)
            for c_, w_ in ((1, fm_.horizontalAdvance('≦5″参考') + 16), (2, fm_.horizontalAdvance('12.0″') + 16)):
                hh2.setSectionResizeMode(c_, QtWidgets.QHeaderView.Fixed)
                t2.setColumnWidth(c_, w_)
        last = ts.item(ts.rowCount() - 1, 0) if ts.rowCount() else None
        if last is not None and last.text() == "全ブロック最大" and ts.columnCount() == 3:
            hh = ts.horizontalHeader()
            hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
            f_ = max(1.0, win.font().pointSizeF() / 12.0)
            for c_, w_ in ((1, int(58 * f_)), (2, int(44 * f_))):
                hh.setSectionResizeMode(c_, QtWidgets.QHeaderView.Fixed)
                if ts.columnWidth(c_) != w_:
                    ts.setColumnWidth(c_, w_)
        if ts in changed:
            ts.setWordWrap(False)
            if ts.columnCount() == 3:
                hh = ts.horizontalHeader()
                hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
                for c_, w_ in ((1, 60), (2, 46)):
                    hh.setSectionResizeMode(c_, QtWidgets.QHeaderView.Fixed)
                    ts.setColumnWidth(c_, w_)
        for t in changed:
            win._fit_table_height(t)
    finally:
        win._lk_busy = False


def _more_hint(win):
    """右の列の下に続きがある時、行の途中で切れて見えないよう、行の区切りから下を青い帯で隠し「▼ 下へ」を出す。"""
    rs = getattr(win, "right_scroll", None)
    if rs is None:
        return
    vp = rs.viewport()
    lab = getattr(win, "_lk_more", None)
    if lab is None:
        lab = QtWidgets.QLabel("▼ 下へ", vp)
        lab.setAlignment(QtCore.Qt.AlignCenter)
        lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        lab.setStyleSheet("background:%s; color:%s; font-weight:bold; border-radius:6px;" % (S["ground"], S["on_ground"]))
        win._lk_more = lab
        rs.verticalScrollBar().valueChanged.connect(lambda _v: _more_hint(win))
    sb = rs.verticalScrollBar()
    if not active(win) or sb.maximum() <= 12 or sb.value() >= sb.maximum() - 12:
        lab.hide()
        return
    vh = vp.height()
    cuts = {0}
    inner = rs.widget()
    for t in inner.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
        if not t.isVisibleTo(inner):
            continue
        top = t.mapTo(vp, QtCore.QPoint(0, 0)).y()
        cuts.add(top + t.height())
        if isinstance(t, QtWidgets.QTableWidget):
            y = top + t.horizontalHeader().height() + t.frameWidth() if not t.horizontalHeader().isHidden() else top + t.frameWidth()
            cuts.add(y)
            for r in range(t.rowCount()):
                if t.isRowHidden(r):
                    continue
                y += t.rowHeight(r)
                cuts.add(y)
    best = max([c for c in cuts if c <= vh - 20] or [0])
    if best >= vh - 1:
        lab.hide()
        return
    lab.setGeometry(0, best, vp.width(), vh - best)
    lab.raise_()
    lab.show()


def style_tables(win):
    sync_card(win)
    _more_hint(win)
    _tidy_rows(win)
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
                nt = re.sub(r'（型式の値\s*([^・）]+)・要確[^）]*）?', r' \1', nt)
                if "要確" in i0.text():
                    i0.setToolTip(i0.text())
                if nt == "出典" and t.item(r, 1) is not None and t.item(r, 1).text().strip():
                    nt = "出典  " + t.item(r, 1).text().strip()
                    t.item(r, 1).setText("")
                    t.setSpan(r, 0, 1, ncol)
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
                        it.setText("型式の精度規格" if (t is getattr(win, "table_spec", None) and r == 0) or "型式の精度" in it.text().replace("\n", "") else it.text())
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
