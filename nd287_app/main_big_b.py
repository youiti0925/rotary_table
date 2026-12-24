# -*- coding: utf-8 -*-
"""字11pt以上の主画面の左の列を「案B 札を並べる」にする（2026-12-24 ゆうさんが選んだ。絵は
/mnt/project-files/文字12の直し_20261224/設計し直し_Fable/デザイン_左を1列に/ の 7・8・4・5）。

・左の列（幅316・動かし棒なし）: 「製品・測る人」の枠（1行1項目）と、「測定条件」の枠（種類・モード・札3つ）。
・札（ホイール・ウォーム・再現）は読むだけ。直すのは「大きく開く」か札を押して出る板（主画面の上に重ねる。別の窓にしない）。
・板の中は今ある入力欄をそのまま（欄・ボタンは1つも無くさない）。
・apply(win, True/False) は何度呼んでもよい。False で元の置き場へ戻す（字10pt以下は触らない）。
新しい窓・確認・止まる所は足さない。"""
from PySide6 import QtCore, QtGui, QtWidgets

COL_W = 316
TAG_H = 52
COLORS = {"wheel": "#1f77b4", "worm": "#2ca02c", "rep": "#7c3aed"}
ORANGE = "#b45309"

CARD_QSS = ("QFrame#bCard { background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; }"
            "QFrame#bCard QLabel { background:transparent; }")


def active(win):
    return bool(getattr(win, "_b_on", False))


def _lab(text, w=0, bold=False, color="#475569"):
    lb = QtWidgets.QLabel(text)
    if w:
        lb.setFixedWidth(w)
    lb.setStyleSheet(f"color:{color}; background:transparent;" + ("font-weight:bold;" if bold else ""))
    return lb


class _Cell(QtWidgets.QWidget):
    """札の右の「ます」: 上に小さい薄い見出し、下に大きい数字と小さい単位。"""

    def __init__(self, win):
        super().__init__()
        self._win = win
        self.setObjectName("bCell")
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(8, 2, 4, 2)
        v.setSpacing(0)
        self.cap = QtWidgets.QLabel("")
        self.cap.setStyleSheet("color:#64748b; font-size:13px; background:transparent;")
        self.val = QtWidgets.QLabel("")
        self.val.setTextFormat(QtCore.Qt.RichText)
        self.val.setStyleSheet("background:transparent;")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.val, 0, QtCore.Qt.AlignVCenter)
        self.chg = QtWidgets.QLabel("変更")
        self.chg.setStyleSheet("color:#92400e; background:#fef3c7; border:1px solid #f59e0b; border-radius:3px; font-size:12px; padding:0px 3px;")
        self.chg.setVisible(False)
        row.addWidget(self.chg, 0, QtCore.Qt.AlignVCenter)
        row.addStretch(1)
        v.addWidget(self.cap)
        v.addLayout(row)

    def set(self, cap, num, unit, changed=False, tail=""):
        """num: 大きい数字の字。unit: 小さい単位。tail: 数字のあとの小さい字（等分・箇所×など）。"""
        self.cap.setText(cap)
        color = ORANGE if changed else "#0f172a"
        avail = max(40, self.width() - 12 - (self.chg.sizeHint().width() + 4 if changed else 0))
        px = 21
        while px > 14:
            f = QtGui.QFont(self.val.font()); f.setPixelSize(px); f.setBold(True)
            fm = QtGui.QFontMetrics(f)
            sm = QtGui.QFont(self.val.font()); sm.setPixelSize(max(11, px - 8))
            w = fm.horizontalAdvance(num) + QtGui.QFontMetrics(sm).horizontalAdvance(unit + tail)
            if w <= avail:
                break
            px -= 1
        sp = max(11, px - 8)
        self.val.setText(f"<span style='font-size:{px}px;font-weight:bold;color:{color}'>{num}</span>"
                         f"<span style='font-size:{sp}px;color:#475569'>{unit}{tail}</span>")
        self.chg.setVisible(changed)
        self.cap.setStyleSheet(f"color:{'#92400e' if changed else '#64748b'}; font-size:13px; background:transparent;")


class _Tag(QtWidgets.QFrame):
    def __init__(self, win, key, name):
        super().__init__()
        self._win = win
        self.key = key
        self.setObjectName("bTag")
        c = COLORS[key]
        self.setStyleSheet(f"QFrame#bTag {{ background:#ffffff; border:1px solid #cbd5e1; border-left:6px solid {c}; border-radius:6px; }}"
                           "QFrame#bTag QLabel { border:none; }")
        self.setFixedHeight(TAG_H)
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        nm = QtWidgets.QLabel(name)
        nm.setAlignment(QtCore.Qt.AlignCenter)
        nm.setFixedWidth(78)
        nm.setStyleSheet("background:#f1f5f9; font-weight:bold; color:#0f172a; border:none; border-right:1px solid #e2e8f0;")
        h.addWidget(nm)
        self.c1 = _Cell(win)
        self.c2 = _Cell(win)
        self.c2.setStyleSheet("QWidget#bCell { border-left:1px solid #e2e8f0; }")
        h.addWidget(self.c1, 1)
        h.addWidget(self.c2, 1)

    def mousePressEvent(self, ev):
        open_panel(self._win)


def _g(x):
    return f"{x:g}"


def _diff_keys(win):
    try:
        return {k for k, _a, _b in win._reg_diffs()}
    except Exception:
        return set()


def refresh(win):
    """札の数字・「変更」札・「ほかの設定」を、いまの欄の値から作り直す（読むだけ）。"""
    if not active(win):
        return
    d = _diff_keys(win)
    tilt = win.is_tilt()
    vis = lambda g: g.isVisibleTo(win.cond_group)       # noqa: E731  そのモードで使う物だけ（元の出し分けをそのまま使う）
    t = win._b_tags
    # ホイール
    wt = t["wheel"]
    wt.setVisible(vis(win.wheel_group))
    if wt.isVisible() or vis(win.wheel_group):
        wt.c1.set("刻み", _g(win.e_wheel.value()), "°", "wheel" in d)
        if tilt:
            wt.c2.set("範囲", f"{_g(win.e_wstart.value())}〜{_g(win.e_wend.value())}", "°", bool(d & {"wstart", "wend"}))
        else:
            n = win.e_evald.value()
            if n:
                wt.c2.set("主点", str(n), "", False, " 等分")
            else:
                wt.c2.set("主点", "なし", "", False)
    # ウォーム
    mt = t["worm"]
    mt.setVisible(vis(win.worm_group))
    if vis(win.worm_group):
        mt.c1.set("刻み", _g(win.e_worm.value()), "°", "worm" in d)
        mt.c2.set("範囲", _g(win.e_range.value()), "°", "range" in d)
    # 再現
    rt = t["rep"]
    rt.setVisible(vis(win.repeat_group))
    if vis(win.repeat_group):
        rt.c1.set("回数", str(win.e_blocks.value()), "", bool(d & {"blocks", "repeats"}), f"箇所×{win.e_repeats.value()}回")
        rt.c2.set("範囲", f"{_g(win.e_rstart.value())}〜{_g(win.e_rend.value())}", "°", bool(d & {"rstart", "rend"}))
    # ほかの設定（初めの値と違う物だけ）
    parts = []
    try:
        if win.e_start.value() != 0:
            parts.append(f"ウォーム開始 {_g(win.e_start.value())}°")      # ウォーム開始が0でない時は必ず出す
        if win.e_blcorr.value() != 0:
            parts.append(f"補正 {win.e_blcorr.value():.2f} 秒")
        lst = win.order_list
        off = [lst.item(i) for i in range(lst.count()) if lst.item(i).checkState() != QtCore.Qt.Checked]
        if off:
            parts.append("測定順 " + "".join(lst.item(i).text()[:1] if lst.item(i).checkState() == QtCore.Qt.Checked else "" for i in range(lst.count()))
                         + " のみ")
        if win.box_ranges.isVisibleTo(win.cond_group):
            rs = []
            for c, a, b in ((win.c_r1, win.e_r1s, win.e_r1e), (win.c_r2, win.e_r2s, win.e_r2e)):
                if c.isChecked():
                    rs.append(f"{_g(a.value())}〜{_g(b.value())}°")
            if rs:
                parts.append("評価範囲 " + "／".join(rs))
        if win.e_comment.text().strip():
            parts.append("コメント " + win.e_comment.text().strip())
    except Exception:
        pass
    other = win._b_other
    other.setVisible(bool(parts))
    full = "　".join(parts)
    other.setToolTip(full)
    fm = other.fontMetrics()
    other.setText("ほかの設定  " + fm.elidedText(full, QtCore.Qt.ElideRight, max(60, COL_W - 24 - fm.horizontalAdvance("ほかの設定  "))))
    n = len(d)
    win._b_ndiff.setText(f"登録と違う値 {n} つ" if n else "")
    win._b_ndiff.setVisible(bool(n))


# ---------------------------------------------------------------- 板（主画面の上に重ねる）
class _Outside(QtCore.QObject):
    def __init__(self, win):
        super().__init__(win)
        self._win = win

    def eventFilter(self, obj, ev):
        w = self._win
        p = getattr(w, "_b_panel", None)
        if p is None or not p.isVisible():
            return False
        if ev.type() == QtCore.QEvent.KeyPress and ev.key() == QtCore.Qt.Key_Escape:
            close_panel(w)
            return False
        if ev.type() == QtCore.QEvent.MouseButtonPress and isinstance(obj, QtWidgets.QWidget) and obj.window() is w:
            if not (obj is p or p.isAncestorOf(obj)) and not (obj is w._b_open or w._b_open.isAncestorOf(obj)):
                close_panel(w)
        return False


_PANEL_QSS = ("QFrame#bPanel { background:#ffffff; border:2px solid #1e3a8a; border-radius:8px; }"
              "QFrame#bPanel QLabel#bPanelTitle { color:#1e3a8a; font-weight:bold; font-size:16px; border:none; }")


def open_panel(win):
    p = getattr(win, "_b_panel", None)
    if p is None or not active(win):
        return
    page = win.centralWidget()
    x = win.side_col.geometry().right() + 8
    w = min(470, max(320, page.width() - x - 6))
    p.setParent(page)
    p.setStyleSheet(_PANEL_QSS + win.side_col.styleSheet())          # 左の列と同じ欄の見た目（▲▼・高さ）
    p.setFixedWidth(w)
    p.adjustSize()
    h = min(p.sizeHint().height(), page.height() - 8)
    p.setGeometry(x, 4, w, h)
    p.show()
    p.raise_()


def close_panel(win):
    p = getattr(win, "_b_panel", None)
    if p is not None:
        p.hide()
    refresh(win)


def _build_panel(win):
    p = QtWidgets.QFrame(win.centralWidget())
    p.setObjectName("bPanel")
    p.setStyleSheet("QFrame#bPanel { background:#ffffff; border:2px solid #1e3a8a; border-radius:8px; }"
                    "QFrame#bPanel QLabel#bPanelTitle { color:#1e3a8a; font-weight:bold; font-size:16px; border:none; }")
    v = QtWidgets.QVBoxLayout(p)
    v.setContentsMargins(10, 8, 10, 8)
    v.setSpacing(6)
    head = QtWidgets.QHBoxLayout()
    t = QtWidgets.QLabel("測定条件")
    t.setObjectName("bPanelTitle")
    head.addWidget(t)
    head.addStretch(1)
    close = QtWidgets.QPushButton("閉じる ✕")
    close.setStyleSheet("QPushButton{background:#1e3a8a;color:white;font-weight:bold;border-radius:4px;padding:3px 10px;}")
    close.clicked.connect(lambda: close_panel(win))
    head.addWidget(close)
    v.addLayout(head)
    win._b_panel_body = QtWidgets.QVBoxLayout()
    win._b_panel_body.setContentsMargins(0, 0, 0, 0)
    v.addLayout(win._b_panel_body)
    foot = QtWidgets.QHBoxLayout()
    foot.setContentsMargins(0, 0, 0, 0)
    foot.setSpacing(6)
    win._b_extra = foot
    win._b_ndiff = QtWidgets.QLabel("")
    win._b_ndiff.setStyleSheet(f"color:{ORANGE}; font-weight:bold;")
    foot.addStretch(1)
    foot.addWidget(win._b_ndiff)
    v.addLayout(foot)
    p.hide()
    return p


def place_extras(win, none_b, reg, src):
    """「今の値のまま」「この条件を登録」「規格: …」は板の下の行へ（種類を作り直すたびに呼ばれる）。"""
    foot = win._b_extra
    for w in getattr(win, "_b_extra_w", []):
        foot.removeWidget(w)
        w.hide()
        w.deleteLater()
    foot.removeWidget(src)
    win._b_extra_w = [none_b, reg]
    foot.insertWidget(0, none_b)
    foot.insertWidget(1, reg)
    foot.insertWidget(2, src, 1)
    src.setParent(win._b_panel)
    src.setVisible(True)
    none_b.setVisible(True)
    reg.setVisible(bool(win.chosen_kind()))
    src.setMinimumWidth(0)


# ---------------------------------------------------------------- 左の列
def _row(label, *widgets, stretch_last=True, lw=44):
    w = QtWidgets.QWidget()
    w.setObjectName("bcT")
    h = QtWidgets.QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    if label:
        lb = _lab(label, lw)
        lb.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        h.addWidget(lb)
    for x in widgets:
        h.addWidget(x[0], x[1]) if isinstance(x, tuple) else h.addWidget(x)
    return w


def apply(win, on):
    if on == active(win):
        if on:
            refresh(win)
        return
    if on:
        _on(win)
    else:
        _off(win)


def _on(win):
    from . import main_big_cond
    win._b_on = True
    side = win.side_col
    sv = side.layout()
    win._b_old = {"fit": win.__dict__.get("_fit_side_width")}
    # ---- 製品・測る人 ----
    card = QtWidgets.QFrame()
    card.setObjectName("bCard")
    card.setStyleSheet(CARD_QSS)
    cv = QtWidgets.QVBoxLayout(card)
    cv.setContentsMargins(10, 6, 10, 8)
    cv.setSpacing(5)
    head = QtWidgets.QHBoxLayout()
    head.setSpacing(6)
    ti = QtWidgets.QLabel("製品・測る人")
    ti.setStyleSheet("color:#1e3a8a; font-weight:bold; font-size:16px;")
    head.addWidget(ti)
    head.addStretch(1)
    for w in (win.e_model, win.e_machine, win.b_suffix_form, win.lbl_save_name, win.e_date, win.e_operator, win.e_temp, getattr(win, "_who_deg", None)):
        if w is None:
            continue
        lay = w.parentWidget().layout() if w.parentWidget() is not None else None
        if lay is not None:
            lay.removeWidget(w)
            for sub in lay.findChildren(QtWidgets.QLayout):
                sub.removeWidget(w)
    for gname in ("info_group", "who_group"):
        g = getattr(win, gname, None)
        if g is not None:
            for r in getattr(win, "_bc_rows", ()):
                r.setParent(None) if gname == "info_group" else None
    win._b_saved_sizes = {w: (w.minimumWidth(), w.maximumWidth()) for w in (win.e_machine, win.e_date, win.e_temp, win.b_suffix_form, win.e_operator)}
    for w in win._b_saved_sizes:
        w.setMinimumWidth(0); w.setMaximumWidth(16777215)
    win.e_date.setFixedWidth(138)
    head.addWidget(win.e_date)
    cv.addLayout(head)
    labs = {}

    def mk(label, *ws):
        r = _row(label, *ws)
        r.setFixedHeight(32)
        cv.addWidget(r)
        for x in ws:
            wd = x[0] if isinstance(x, tuple) else x
            if isinstance(wd, (QtWidgets.QLineEdit, QtWidgets.QPushButton)):
                wd.setMinimumHeight(30); wd.setMaximumHeight(32)
        return r
    win._b_rows = [mk("型式", (win.e_model, 1)),
                   mk("機番", (win.e_machine, 1), win.b_suffix_form)]
    win.b_suffix_form.setFixedWidth(84)
    win.lbl_save_name.setMinimumWidth(0)
    win._b_rows.append(mk("", (win.lbl_save_name, 1)))
    deg = _lab("℃")
    win.e_temp.setFixedWidth(74)
    win._b_rows.append(mk("測る人", (win.e_operator, 1), win.e_temp, deg))
    win._b_deg = deg
    win._b_card = card
    for w in (win.e_model, win.e_machine, win.b_suffix_form, win.lbl_save_name, win.e_date, win.e_operator, win.e_temp):
        w.setVisible(True)
    # ---- 測定条件 ----
    cc = QtWidgets.QFrame()
    cc.setObjectName("bCard")
    cc.setStyleSheet(CARD_QSS)
    kv = QtWidgets.QVBoxLayout(cc)
    kv.setContentsMargins(10, 6, 10, 8)
    kv.setSpacing(5)
    h2 = QtWidgets.QHBoxLayout()
    t2 = QtWidgets.QLabel("測定条件")
    t2.setStyleSheet("color:#1e3a8a; font-weight:bold; font-size:16px;")
    h2.addWidget(t2)
    h2.addStretch(1)
    win._b_open = QtWidgets.QPushButton("大きく開く")
    win._b_open.setStyleSheet("QPushButton{background:#1e3a8a;color:white;font-weight:bold;border-radius:5px;padding:3px 10px;}")
    win._b_open.clicked.connect(lambda: open_panel(win))
    h2.addWidget(win._b_open)
    kv.addLayout(h2)
    # 種類の切り替えと、モード
    ig = win.info_group.layout()
    ig.removeWidget(win.kind_btn_box)
    win.kind_btn_box.setParent(cc)
    kv.addWidget(win.kind_btn_box)
    win.kind_btn_box.setVisible(bool(getattr(win, "_kind_btns", {})))
    # モードの欄: 元の「モード」の行から出して、ここへ
    win._b_mode_lay = None
    for lay in win.cond_group.findChildren(QtWidgets.QHBoxLayout):
        i = lay.indexOf(win.mode_combo)
        if i >= 0:
            win._b_mode_lay = (lay, i)
            lay.removeWidget(win.mode_combo)
            it0 = lay.itemAt(0)
            lb0 = it0.widget() if it0 is not None else None
            if isinstance(lb0, QtWidgets.QLabel) and lb0.text() == "モード":
                lb0.setVisible(False)
                win._b_mode_lab = lb0
            break
    win.mode_combo.setParent(cc)
    win.mode_combo.setMinimumHeight(34); win.mode_combo.setMaximumHeight(34)
    win.mode_combo.setMinimumWidth(0); win.mode_combo.setMaximumWidth(16777215)
    win.mode_combo.setVisible(True)
    kv.addWidget(win.mode_combo)
    cv_var = getattr(win, "cmb_variant", None)
    win._b_tags = {}
    for key, name in (("wheel", "ホイール"), ("worm", "ウォーム"), ("rep", "再現")):
        tg = _Tag(win, key, name)
        win._b_tags[key] = tg
        kv.addWidget(tg)
    win._b_other = QtWidgets.QLabel("")
    win._b_other.setStyleSheet("color:#334155; border-top:1px dashed #cbd5e1; padding-top:3px;")
    kv.addWidget(win._b_other)
    kv.addStretch(1)
    win._b_cc = cc
    # ---- 板 ----
    win._b_panel = _build_panel(win)
    sc = win.cond_scroll
    win._b_cond_title = win.cond_group.title()
    win.cond_group.setTitle("")                                    # 板の題と重ねない
    win._b_cond_widget = sc.takeWidget()
    win._b_panel_body.addWidget(win._b_cond_widget)
    win._b_cond_widget.setVisible(True)
    foot = win._b_extra
    for w in (getattr(win, "b_kind_register", None), win.lbl_kind_source):
        pass
    # ---- 左の列に並べる ----
    win._b_hidden = [win.info_group, win.who_group, sc]
    for g in win._b_hidden:
        g.setVisible(False)
    win._b_col = QtWidgets.QWidget()
    colv = QtWidgets.QVBoxLayout(win._b_col)
    colv.setContentsMargins(0, 0, 0, 0)
    colv.setSpacing(6)
    colv.addWidget(card)
    colv.addWidget(cc)
    colv.addStretch(1)
    sv.insertWidget(0, win._b_col, 1)
    win._fit_side_width = lambda: win.side_col.setFixedWidth(COL_W)
    side.setFixedWidth(COL_W)
    try:                                  # 右の結果: 札 → 一部だけ測り直す → 単一・隣接 → 精度PP・傾き → ……
        rv = win.right_col.layout()
        rv.removeWidget(win.table_series2)
        rv.insertWidget(rv.indexOf(win.table_series), win.table_series2, 0)
    except Exception:
        pass
    win._b_filter = _Outside(win)
    QtWidgets.QApplication.instance().installEventFilter(win._b_filter)
    for sp in (win.e_wheel, win.e_worm, win.e_range, win.e_wstart, win.e_wend, win.e_blocks, win.e_repeats, win.e_rstart, win.e_rend,
               win.e_start, win.e_blcorr, win.e_evald):
        sp.valueChanged.connect(win._b_refresh_slot) if hasattr(win, "_b_refresh_slot") else None
    win._b_refresh_slot = lambda *a: refresh(win)
    for sp in (win.e_wheel, win.e_worm, win.e_range, win.e_wstart, win.e_wend, win.e_blocks, win.e_repeats, win.e_rstart, win.e_rend,
               win.e_start, win.e_blcorr, win.e_evald, win.e_r1s, win.e_r1e, win.e_r2s, win.e_r2e):
        sp.valueChanged.connect(win._b_refresh_slot)
    win.mode_combo.currentTextChanged.connect(win._b_refresh_slot)
    for c in (win.c_r1, win.c_r2):
        c.toggled.connect(win._b_refresh_slot)
    win.e_comment.textChanged.connect(win._b_refresh_slot)
    try:
        win.refresh_kind_choices()
    except Exception:
        pass
    refresh(win)
    QtCore.QTimer.singleShot(0, lambda: refresh(win))


def _off(win):
    win._b_on = False
    p = getattr(win, "_b_panel", None)
    if p is not None:
        p.hide()
    f = getattr(win, "_b_filter", None)
    if f is not None:
        QtWidgets.QApplication.instance().removeEventFilter(f)
    slot = getattr(win, "_b_refresh_slot", None)
    if slot is not None:
        for sp in (win.e_wheel, win.e_worm, win.e_range, win.e_wstart, win.e_wend, win.e_blocks, win.e_repeats, win.e_rstart, win.e_rend,
                   win.e_start, win.e_blcorr, win.e_evald, win.e_r1s, win.e_r1e, win.e_r2s, win.e_r2e):
            try:
                sp.valueChanged.disconnect(slot)
            except Exception:
                pass
        for sig in (win.mode_combo.currentTextChanged, win.c_r1.toggled, win.c_r2.toggled, win.e_comment.textChanged):
            try:
                sig.disconnect(slot)
            except Exception:
                pass
    # 欄を元の置き場へ
    sc = win.cond_scroll
    cw = getattr(win, "_b_cond_widget", None)
    if cw is not None:
        win.cond_group.setTitle(getattr(win, "_b_cond_title", win.cond_group.title()))
        win._b_panel_body.removeWidget(cw)
        sc.setWidget(cw)
    lm = getattr(win, "_b_mode_lay", None)
    if lm:
        lay, i = lm
        win.mode_combo.setParent(win.cond_group)
        lay.insertWidget(i, win.mode_combo, 2)
        lb0 = getattr(win, "_b_mode_lab", None)
        if lb0 is not None:
            lb0.setVisible(True)
    win.mode_combo.setMinimumHeight(0); win.mode_combo.setMaximumHeight(16777215)
    ig = win.info_group.layout()
    win.kind_btn_box.setParent(win.info_group)
    ig.addWidget(win.kind_btn_box, 7, 0, 1, 4)
    for w in (win.lbl_kind_source,):
        w.setParent(win.info_group)
    for w, (a, b) in getattr(win, "_b_saved_sizes", {}).items():
        w.setMinimumWidth(a); w.setMaximumWidth(b)
    win.e_date.setMinimumWidth(0); win.e_date.setMaximumWidth(16777215)
    win.e_temp.setMinimumWidth(0); win.e_temp.setMaximumWidth(16777215)
    col = getattr(win, "_b_col", None)
    if col is not None:
        win.side_col.layout().removeWidget(col)
        for w in (win.e_model, win.e_machine, win.b_suffix_form, win.lbl_save_name, win.e_date, win.e_operator, win.e_temp):
            w.setParent(win.info_group)
        col.setParent(None)
        col.deleteLater()
    if p is not None:
        p.setParent(None)
        p.deleteLater()
    win._b_panel = None
    win.__dict__.pop("_fit_side_width", None)
    try:
        rv = win.right_col.layout()
        rv.removeWidget(win.table_series2)
        rv.insertWidget(rv.indexOf(win.table_series) + 1, win.table_series2, 0)
    except Exception:
        pass
    for g in getattr(win, "_b_hidden", []):
        g.setVisible(True)
    for n in ("_b_col", "_b_card", "_b_cc", "_b_tags", "_b_other", "_b_open", "_b_rows", "_b_deg", "_b_extra", "_b_ndiff"):
        win.__dict__.pop(n, None)
    # 元の並べ方（字11pt以上の「そろえた表」）へ
    try:
        from . import main_big_cond
        main_big_cond._info(win)
        win.refresh_kind_choices()
        win._fit_side_width()
    except Exception:
        pass
