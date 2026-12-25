# -*- coding: utf-8 -*-
"""字11pt以上の左の列（製品・測る人／測定条件）を、Fable の設計の行の組み方に組み直す（2026-12-24）。
設計: /mnt/project-files/文字12の直し_20261224/設計し直し_Fable/絵を作った道具/gen.py の product()・cond()。
欄名の列68・欄の高さ27・行の間3・列の幅384。バックラッシ補正の欄名は列をまたぎ、その幅で列を広げない。
10pt以下は何も変えない（apply(win, False) で元の組み方に戻す）。ボタン・欄は1つも無くさない。"""
import re
from PySide6 import QtCore, QtWidgets

LBL = 68
SPIN_QSS = """
QSpinBox, QDoubleSpinBox, QAbstractSpinBox { padding-top: 0px; padding-bottom: 0px; padding-left: 6px; padding-right: 18px; min-height: 22px; }
QGroupBox { padding: 9px 3px 2px 3px; }
QWidget#bcT { background: transparent; }
QWidget#bcR { background: palette(base); }
QDateEdit::up-button { width: 0px; border: none; }
QDateEdit::down-button { subcontrol-origin: border; subcontrol-position: center right; width: 17px; border: none; }
QDateEdit::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 17px; border: none; }
QDateEdit::down-arrow, QComboBox::down-arrow { image: url(%DOWN%); width: 9px; height: 6px; }
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 17px; border: none; }
QComboBox { padding-top: 0px; padding-bottom: 0px; min-height: 22px; }
QPushButton { padding-top: 1px; padding-bottom: 1px; min-height: 20px; }
QAbstractSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 17px; border-left: 1px solid #94a3b8; }
QAbstractSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 17px; border-left: 1px solid #94a3b8; border-top: 1px solid #cbd5e1; }
QAbstractSpinBox::up-arrow { image: url(%UP%); width: 9px; height: 6px; }
QAbstractSpinBox::down-arrow { image: url(%DOWN%); width: 9px; height: 6px; }
"""


def _spin_qss():
    """▲▼ の絵を作って QSS に入れる（Qt の素の上下ボタンは、枠を付けると ┤ の形に崩れる）。"""
    import os, tempfile
    from PySide6 import QtGui
    d = os.path.join(tempfile.gettempdir(), "nd287_spin_arrows")
    os.makedirs(d, exist_ok=True)
    out = {}
    for name, up in (("up", True), ("down", False)):
        f = os.path.join(d, name + ".png")
        pm = QtGui.QPixmap(9, 6)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#334155"))
        pts = [QtCore.QPointF(0.5, 5.5), QtCore.QPointF(8.5, 5.5), QtCore.QPointF(4.5, 0.5)] if up else \
              [QtCore.QPointF(0.5, 0.5), QtCore.QPointF(8.5, 0.5), QtCore.QPointF(4.5, 5.5)]
        p.drawPolygon(QtGui.QPolygonF(pts))
        p.end()
        pm.save(f)
        out[name] = f.replace("\\", "/")
    return SPIN_QSS.replace("%UP%", out["up"]).replace("%DOWN%", out["down"])
_AL = QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter


def _clear(lay):
    out = []
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            out.append(it.widget())
    return out


def _lab(text, width=0, win=None):
    lb = QtWidgets.QLabel(text)
    if width:
        lb.setMinimumWidth(width)
    return lb


def _sp(w, design):
    """欄の幅: 設計の幅。字が要る幅は割らない（数字の欄は今の字＋符号1字＋上下ボタン17＋枠の空き）。"""
    if isinstance(w, QtWidgets.QAbstractSpinBox):
        fm = w.fontMetrics()
        need = fm.horizontalAdvance(w.text()) + fm.horizontalAdvance("0") + 17 + 8
    else:
        need = w.minimumSizeHint().width()
    w.setMinimumWidth(max(design, need))
    w.setMaximumWidth(max(design, need))


def _free_boxes(win):
    """行の入れ物を捨てる前に、中の本物の欄を入れ物から出す（入れ物と一緒に消えないように）。"""
    for b_ in getattr(win, "_bc_boxes", []):
        lay = b_.layout()
        while lay is not None and lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None and w not in getattr(win, "_bc_labels", []):
                w.setParent(win.cond_group)
                w.setVisible(False)
        b_.setParent(None)
        b_.deleteLater()
    win._bc_boxes = []


def apply(win, on):
    if on:
        _on(win)
    else:
        _off(win)


# ---------------------------------------------------------------- 入れる
def _on(win):
    if getattr(win, "_bc_on", False):
        late(win)
        return
    win._bc_on = True
    # 並べ直しの関数は、設計の組み方を呼ぶだけにする（元の関数は消さずに保つ）
    win._bc_style = win.side_col.styleSheet()
    win.side_col.setStyleSheet(win._bc_style + _spin_qss())
    win._bc_orig = {n: win.__dict__.get(n) for n in ("_arrange_cond", "_arrange_repeat", "_arrange_tight")}
    win._arrange_cond = lambda narrow=True, *a, **k: _cond(win)
    win._arrange_repeat = lambda *a, **k: _cond(win)
    win._arrange_tight = lambda *a, **k: None
    win._bc_names = {}
    for g in (win.wheel_group, win.worm_group, win.eval_group, win.repeat_group, win.order_group, win.worm_eval_col, win.box_ranges):
        win._bc_names[g] = g.objectName()
        g.setObjectName("bcR" if g is win.box_ranges else "bcT")      # 評価範囲の後ろは白（枠の背景は灰色）
    win.cond_group.layout().setContentsMargins(3, 2, 3, 2)
    win.info_group.layout().setContentsMargins(3, 4, 3, 4)
    _info(win)
    _cond(win)
    late(win)


def _off(win):
    if not getattr(win, "_bc_on", False):
        return
    win._bc_on = False
    for n, v in win._bc_orig.items():
        if v is None:
            win.__dict__.pop(n, None)
        else:
            setattr(win, n, v)
    for g, n in getattr(win, '_bc_names', {}).items():
        g.setObjectName(n)
    win.cond_group.layout().setContentsMargins(6, 2, 6, 2)
    win.info_group.layout().setContentsMargins(6, 4, 6, 4)
    win.cond_group.setMaximumHeight(16777215)
    _ranges_stretch(win, False)
    _comment_up(win, False)
    _free_boxes(win)
    win.side_col.setStyleSheet(getattr(win, "_bc_style", ""))
    _info_back(win)
    win._cond_narrow = None
    win._rg_stacked = None
    win._cond_tight = 0
    # 元の並べ方へ（元の関数は幅の決め直しも呼ぶ）
    try:
        win.e_evald.setMaximumWidth(118)
        win.l_evald_row.setVisible(True)
        win._eg.addWidget(win.l_evald_row, 0, 0)
        win._eg.addWidget(win.e_evald, 0, 1)
        for lb in getattr(win, "_bc_labels", []):
            lb.setParent(None)
        win._bc_labels = []
        win._arrange_repeat(False, force=True)
        win._arrange_cond(True)
        for w in (getattr(win, "_rg_head", None),) + tuple(x for p in win._rg_fields for x in p):
            if w is not None:
                w.setVisible(True)
        wg = win._wg
        wg.addWidget(win.e_wheel, 0, 1)
        for w in (win.l_wstart2, win.l_wend2):
            w.setVisible(True)
        for lb in win.wheel_group.findChildren(QtWidgets.QLabel):
            lb.setVisible(True)
        wg.addWidget(win.l_wstart2, 1, 0)
        wg.addWidget(win.e_wstart, 1, 1)
        wg.addWidget(win.l_wend2, 1, 2)
        wg.addWidget(win.e_wend, 1, 3)
        cv = win.cond_group.layout()
        cv.setSpacing(2)
        win._groups_grid.setVerticalSpacing(3)
        for g in (win._wg, win._wmg, win._eg, win._rg):
            g.setVerticalSpacing(3)
            g.setColumnMinimumWidth(0, win._bc_lw)
        for e in (win.e_wheel, win.e_worm, win.e_range, win.e_start, win.e_evald, win.e_blcorr,
                  win.e_blocks, win.e_repeats, win.e_rstart, win.e_rend, win.e_wstart, win.e_wend):
            e.setMinimumWidth(0)
            e.setMaximumWidth(118)
            e.setMinimumHeight(0)
            e.setMaximumHeight(16777215)
        for e in (win.e_wstart, win.e_wend, win.e_range, win.e_start):
            e.setMaximumWidth(88)
        win.b_corr.setMaximumWidth(84)
        win.b_corr.setMinimumHeight(0); win.b_corr.setMaximumHeight(16777215)
        win.mode_combo.setMinimumHeight(0); win.mode_combo.setMaximumHeight(16777215)
        win.box_ranges.layout().setSpacing(3)
        win.info_group.layout().setVerticalSpacing(4)
        for e in (win.e_r1s, win.e_r1e, win.e_r2s, win.e_r2e):
            e.setMinimumHeight(0); e.setMaximumHeight(16777215)
    except Exception:
        pass
    try:
        win.on_mode_changed(win.mode_combo.currentText())
        win._apply_metrics()
    except Exception:
        pass


# ---------------------------------------------------------------- 製品・測る人
def _info(win):
    ig = win.info_group.layout()
    ig.setVerticalSpacing(3)
    ig.setHorizontalSpacing(4)
    labs = {}
    for i in range(ig.count()):
        w = ig.itemAt(i).widget()
        if isinstance(w, QtWidgets.QLabel) and w.text() in ("型式", "機番", "末尾"):
            labs[w.text()] = w
    if len(labs) < 3:
        labs = getattr(win, "_bc_info_labs", labs)          # 2回目（案Bから戻す時）は欄名が枠の外にある
    for r_ in getattr(win, "_bc_rows", ()):
        ig.removeWidget(r_)
        r_.setParent(None)
    win._bc_info_labs = labs
    for w in (win.e_model, win.e_machine, win.b_suffix_form, win.lbl_save_name, win.e_date, win.e_operator,
              win.e_temp, getattr(win, "_who_deg", None)) + tuple(labs.values()):
        if w is not None:
            ig.removeWidget(w)

    def row():
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        return w, h
    w1, h1 = row()
    labs["型式"].setMinimumWidth(36); h1.addWidget(labs["型式"]); h1.addWidget(win.e_model, 1)
    h1.addSpacing(2); h1.addWidget(labs["機番"]); win.e_machine.setFixedWidth(124); h1.addWidget(win.e_machine)
    w2, h2 = row()
    labs["末尾"].setMinimumWidth(36); h2.addWidget(labs["末尾"])
    win.b_suffix_form.setFixedWidth(106)
    h2.addWidget(win.b_suffix_form)
    h2.addSpacing(2); h2.addWidget(win.lbl_save_name, 1)
    win.lbl_save_name.setMinimumWidth(0)
    w3, h3 = row()
    spacer = QtWidgets.QWidget(); spacer.setFixedWidth(36)
    win.e_date.setFixedWidth(128)
    win.e_date.setMinimumWidth(128)
    h3.addWidget(win.e_date); h3.addWidget(win.e_operator, 1)
    win.e_temp.setFixedWidth(60)
    h3.addWidget(win.e_temp)
    if getattr(win, "_who_deg", None) is not None:
        h3.addWidget(win._who_deg)
    win._bc_rows = (w1, w2, w3)
    for w_ in (w1, w2, w3):
        w_.setObjectName("bcT")
    ig.addWidget(w1, 0, 0, 1, 5)
    ig.addWidget(w2, 1, 0, 1, 5)
    ig.addWidget(w3, 2, 0, 1, 5)
    for w_ in (w1, w2, w3):
        w_.setVisible(True)
    # 末尾のボタンの字は「K ▾」「選ぶ ▾」
    b = win.b_suffix_form
    if "setText" not in b.__dict__:
        def set_text(t, _b=b):
            t = str(t)
            m = re.match(r"^末尾\s*(.*?)[\s　]*選ぶ…?$", t)
            if m:
                k = m.group(1).strip()
                t = "選ぶ ▾" if k in ("", "?", "？", "なし ?", "なし？", "なし ？") else f"{k} ▾"
                _b.setToolTip("社内の表から機番の末尾を選びます。末尾が無いときは、表の窓で「末尾なし」を押します。")
            QtWidgets.QPushButton.setText(_b, t)
        b.setText = set_text
        try:
            set_text(b.text())
        except Exception:
            pass


def _info_back(win):
    ig = win.info_group.layout()
    labs = getattr(win, "_bc_info_labs", {})
    b = win.b_suffix_form
    b.__dict__.pop("setText", None)
    b.setMinimumWidth(0); b.setMaximumWidth(16777215)
    win.e_machine.setMinimumWidth(0); win.e_machine.setMaximumWidth(16777215)
    win.e_date.setMinimumWidth(0); win.e_date.setMaximumWidth(16777215)
    win.e_temp.setMinimumWidth(0); win.e_temp.setMaximumWidth(16777215)
    for w in getattr(win, "_bc_rows", ()):
        ig.removeWidget(w)
    ig.addWidget(labs["型式"], 0, 0); ig.addWidget(win.e_model, 0, 1)
    ig.addWidget(labs["機番"], 0, 2); ig.addWidget(win.e_machine, 0, 3)
    ig.addWidget(labs["末尾"], 1, 0)
    ig.addWidget(win.b_suffix_form, 1, 1, 1, 3, _AL)
    for w in getattr(win, "_bc_rows", ()):
        w.setParent(None)
    win._bc_rows = ()
    ig.setVerticalSpacing(4)
    ig.setHorizontalSpacing(6)


# ---------------------------------------------------------------- 測定条件
def _cond(win):
    """設計 cond() の行どおりに、既にある欄を並べ直す（何度呼んでもよい）。"""
    cv = win.cond_group.layout()
    cv.setSpacing(3)
    cv.setContentsMargins(6, 2, 6, 2)
    win._groups_grid.setVerticalSpacing(3)
    win.worm_eval_col.layout().setSpacing(3)
    for lb in getattr(win, "_bc_labels", []):
        lb.setParent(None)
    win._bc_labels = []
    _free_boxes(win)
    for g_ in (win._wg, win._wmg, win._eg, win._rg):
        g_.__dict__.pop('_bc_rows', None) if hasattr(g_, '__dict__') else None

    def mk(text, w=0):
        lb = QtWidgets.QLabel(text)
        if w:
            lb.setMinimumWidth(w)
        win._bc_labels.append(lb)
        return lb
    for g in (win._wg, win._wmg, win._eg, win._rg):
        for w in _clear(g):
            if isinstance(w, QtWidgets.QLabel) and w not in (win.l_wstart2, win.l_wend2, win.l_range, win.l_wstart_worm,
                                                            win.l_evald_row, win._rg_head):
                w.setVisible(False)
        g.setVerticalSpacing(3)
        g.setHorizontalSpacing(4)
        g.setColumnMinimumWidth(0, 0)
        for c in range(1, 8):
            g.setColumnStretch(c, 0)
    for lb in win.wheel_group.findChildren(QtWidgets.QLabel):
        if lb not in (win.l_wstart2, win.l_wend2):
            lb.setVisible(False)
    for lb in win.worm_group.findChildren(QtWidgets.QLabel):
        if lb not in (win.l_range, win.l_wstart_worm):
            lb.setVisible(False)
    for lb in win.repeat_group.findChildren(QtWidgets.QLabel):
        lb.setVisible(False)
    for lb in win.eval_group.findChildren(QtWidgets.QLabel):
        lb.setVisible(False)

    def put(g, r, items):
        """1行 = 欄名（列0・幅68）＋ 残りを左詰めで並べた入れ物（列1〜）。行ごとに独立（他の行の列に引きずられない）。"""
        old = getattr(g, "_bc_rows", {}).get(r)
        if old is not None:
            old.setParent(None)
        head = items[0]
        if isinstance(head, str) and head == "":
            head = QtWidgets.QWidget()
            head.setObjectName("bcT")
            head.setFixedSize(LBL, 0)
            win._bc_labels.append(head)
        elif isinstance(head, str):
            head = mk(head)
        g.addWidget(head, r, 0, _AL)
        head.setVisible(True)
        box = QtWidgets.QWidget()
        box.setObjectName("bcT")
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        for it in items[1:]:
            if isinstance(it, str):
                it = mk(it)
            h.addWidget(it)
            it.setVisible(True)
        h.addStretch(1)
        g.addWidget(box, r, 1, _AL)
        box.setVisible(True)
        g.setColumnStretch(1, 1)
        if not hasattr(g, "_bc_rows"):
            g._bc_rows = {}
        g._bc_rows[r] = box
        win._bc_boxes.append(box)
    # ホイール｜刻み［ ］ 主点評価［ ］ ／（傾斜）角度［ ］〜［ ］
    put(win._wg, 0, [mk("ホイール", LBL), mk("刻み"), win.e_wheel, mk("主点評価"), win.e_evald])
    put(win._wg, 1, ["", win.l_wstart2, win.e_wstart, win.l_wend2, win.e_wend])
    win._wg.setColumnStretch(5, 1)
    # ウォーム｜刻み［ ］ 範囲［ ］ ／ 開始［ ］
    put(win._wmg, 0, [mk("ウォーム", LBL), mk("刻み"), win.e_worm, win.l_range, win.e_range])
    put(win._wmg, 1, ["", mk("開始"), win.e_start])
    win.l_wstart_worm.setVisible(False)
    win._wmg.setColumnStretch(5, 1)
    # バックラッシ補正［ ］［補正適用］: 欄名は列をまたぐ（欄名の幅で左の列を広げない）
    win.l_evald_row.setVisible(False)
    eg = win._eg
    bl = mk("バックラッシ補正")
    eg.addWidget(bl, 0, 0, 1, 2, _AL)
    bl.setVisible(True)
    eg.addWidget(win.e_blcorr, 0, 2, _AL)
    win.b_corr.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
    win.b_corr.setMaximumWidth(16777215)
    eg.addWidget(win.b_corr, 0, 3, _AL)
    eg.setColumnStretch(4, 1)
    # 再現｜［4 箇所］×［7 回］ ／ 角度［ ］〜［ ］
    rg = win._rg
    for w in [win._rg_head] + [x for p in win._rg_fields for x in p]:
        w.setVisible(False)
    put(rg, 0, [mk("再現", LBL), win.e_blocks, mk("×"), win.e_repeats])
    put(rg, 1, ["", mk("角度"), win.e_rstart, mk("〜"), win.e_rend])
    win.e_blocks.setVisible(True); win.e_repeats.setVisible(True); win.e_rstart.setVisible(True); win.e_rend.setVisible(True)
    iso = getattr(win, "_rg_iso", None)
    if iso is not None:
        rg.addWidget(iso, 2, 0, 1, 6)
    rg.setColumnStretch(6, 1)
    # 測定順｜☑① ☑② ／ ［↑］［↓］｜☑③ ☑④（↑↓は欄名の列の2行目）
    og = win._og
    for w in (win.l_order, win.order_ud, win.order_list):
        og.removeWidget(w)
    og.setHorizontalSpacing(4)
    og.setVerticalSpacing(0)
    og.setColumnMinimumWidth(0, LBL)
    og.addWidget(win.l_order, 0, 0, _AL | QtCore.Qt.AlignTop)
    og.addWidget(win.order_ud, 1, 0, _AL | QtCore.Qt.AlignTop)
    og.addWidget(win.order_list, 0, 1, 2, 2)
    og.setColumnStretch(3, 1)
    # モード・コメントの欄名の幅
    for i in range(cv.count()):
        it = cv.itemAt(i)
        lay = it.layout()
        if lay is not None and lay is not win._groups_grid:
            w0 = lay.itemAt(0).widget() if lay.count() else None
            if isinstance(w0, QtWidgets.QLabel) and w0.text() in ("モード", "コメント"):
                w0.setMinimumWidth(LBL)
    late(win)


def _set_level(win, lv):
    """縦に入りきらない時だけ、行の間・枠の空き・欄の高さを詰める（0: 設計どおり／1: 行の間1／2: さらに欄を低く）。"""
    win._bc_level = lv
    gap = (3, 1, 1, 1)[lv]
    cv = win.cond_group.layout()
    cv.setSpacing(gap)
    cv.setContentsMargins(3, (2, 1, 0, 0)[lv], 3, (2, 1, 0, 0)[lv])
    win._groups_grid.setVerticalSpacing(gap)
    win.worm_eval_col.layout().setSpacing(gap)
    for g in (win._wg, win._wmg, win._eg, win._rg):
        g.setVerticalSpacing(gap)
    win.box_ranges.layout().setSpacing(gap)
    win.info_group.layout().setVerticalSpacing(gap)
    h = (27, 27, 24, 22)[lv]
    for e in (win.e_wheel, win.e_evald, win.e_worm, win.e_range, win.e_start, win.e_wstart, win.e_wend, win.e_rstart,
              win.e_rend, win.e_blocks, win.e_repeats, win.e_blcorr, win.e_r1s, win.e_r1e, win.e_r2s, win.e_r2e):
        e.setMinimumHeight(h)
        e.setMaximumHeight(h)
    win.mode_combo.setFixedHeight(h)
    for e in (win.e_comment, win.e_model, win.e_machine, win.e_date, win.e_operator, win.e_temp):
        e.setMinimumHeight(0)
    win.b_corr.setFixedHeight(h)
    for lay in (cv, win._groups_grid):
        lay.invalidate()


def _ranges_stretch(win, on):
    """評価範囲の行: ☐評価範囲1［ ］〜［ ］を左に詰める（後ろに空きを足す）。"""
    for blk in win.box_ranges.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
        lay = blk.layout()
        if lay is None:
            continue
        blk.setObjectName("bcT" if on else "")
        last = lay.itemAt(lay.count() - 1) if lay.count() else None
        has = last is not None and last.spacerItem() is not None
        if on and not has:
            lay.addStretch(1)
        elif not on and has:
            lay.takeAt(lay.count() - 1)


def _comment_up(win, on):
    """コメントの行は測定順のすぐ下へ。空きは枠の外（下）へ。"""
    cv = win.cond_group.layout()
    for i in range(cv.count()):
        it = cv.itemAt(i)
        if it.layout() is win._groups_grid:
            cv.setStretch(i, 0 if on else 1)
        elif it.spacerItem() is not None:
            cv.setStretch(i, 1 if on else 0)
    win._groups_grid.setRowStretch(4, 0 if on else 1)


def _vfit(win):
    """測定条件が縦の動かし棒なしで入るか見て、入らなければ詰め方を上げる。"""
    if not getattr(win, "_bc_on", False):
        return
    sc = win.cond_scroll
    if sc.height() < 60:
        return
    win.cond_group.setMaximumHeight(16777215)
    _ranges_stretch(win, True)
    _comment_up(win, True)
    for lv in (0, 1, 2, 3):
        _set_level(win, lv)
        win.cond_group.layout().activate()
        if win.cond_group.sizeHint().height() <= sc.viewport().height():
            break
    win.cond_group.layout().invalidate()
    win.cond_group.setMaximumHeight(win.cond_group.sizeHint().height() + 2)      # 余った高さは枠の外（下）へ


def late(win):
    try:                                                       # 後から名前を変えた枠にもQSSを当てる
        for w_ in [win.box_ranges] + list(win.box_ranges.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly)):
            w_.style().unpolish(w_); w_.style().polish(w_)
    except Exception:
        pass
    """欄の幅と高さ。設計の幅。ただし字が要る幅（上下ボタン分）は割らない。_apply_metrics の後にも呼ぶ。"""
    if not getattr(win, "_bc_on", False):
        return
    for e, d in ((win.e_wheel, 88), (win.e_evald, 92), (win.e_worm, 96), (win.e_range, 96), (win.e_start, 96),
                 (win.e_wstart, 104), (win.e_wend, 104), (win.e_rstart, 96), (win.e_rend, 104),
                 (win.e_blocks, 92), (win.e_repeats, 80), (win.e_blcorr, 88),
                 (win.e_r1s, 92), (win.e_r1e, 92), (win.e_r2s, 92), (win.e_r2e, 92)):
        e.setMinimumWidth(0)
        e.setMaximumWidth(16777215)
        _sp(e, d)
    win.e_evald.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon) if isinstance(win.e_evald, QtWidgets.QComboBox) else None
    win.b_corr.setMaximumWidth(16777215)
    win.b_corr.setMinimumWidth(0)
    win.mode_combo.setFixedHeight(27)
    QtCore.QTimer.singleShot(0, lambda: _vfit(win))
    QtCore.QTimer.singleShot(150, lambda: _vfit(win))
