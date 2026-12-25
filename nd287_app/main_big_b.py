# -*- coding: utf-8 -*-
"""字11pt以上の主画面の左の列を「案B 札を並べる」にする（2026-12-24 ゆうさんが選んだ。絵は
/mnt/project-files/文字12の直し_20261224/設計し直し_Fable/デザイン_左を1列に/ の 7・8・4・5）。

・左の列（幅316・動かし棒なし）: 「製品・測る人」の枠（1行1項目）と、「測定条件」の枠（種類・モード・札3つ）。
・札（ホイール・ウォーム・再現）は読むだけ。直すのは「大きく開く」か札を押して出る板（主画面の上に重ねる。別の窓にしない）。
・板の中は今ある入力欄をそのまま（欄・ボタンは1つも無くさない）。
・apply(win, True/False) は何度呼んでもよい。False で元の置き場へ戻す（字10pt以下は触らない）。
新しい窓・確認・止まる所は足さない。"""
from PySide6 import QtCore, QtGui, QtWidgets
from .themes import BIG_STYLE as S

# 部品の中に書いた色の字（既定値）を、themes.BIG_STYLE の今の値へ読み替える。見た目を替えるのは themes.BIG_STYLE だけ。
_DEFAULTS = {"#1e3a8a": "accent", "#0f172a": "text", "#334155": "text_sub", "#64748b": "text_dim", "#94a3b8": "text_faint",
             "#475569": "text_unit", "#cbd5e1": "card_border", "#e2e8f0": "line", "#f1f5f9": "name_bg", "#b45309": "changed",
             "#92400e": "changed_text", "#fef3c7": "badge_bg", "#f59e0b": "badge_border", "#1f77b4": "tag_wheel",
             "#2ca02c": "tag_worm", "#7c3aed": "tag_rep", "#ffffff": "card_bg", "border-radius:8px": "radius_card"}


def _t(qss):
    for hexv, key in _DEFAULTS.items():
        if key.startswith("radius"):
            qss = qss.replace(hexv, "border-radius:" + S[key])
        elif key == "card_bg" and False:
            pass
        else:
            qss = qss.replace(hexv, S[key])
    return qss

COL_W = 316
TAG_H = 56
COLORS = {"wheel": S["tag_wheel"], "worm": S["tag_worm"], "rep": S["tag_rep"]}
ORANGE = S["changed"]

def _white_arrow():
    from . import main_big_look
    return main_big_look.white_arrow()


CARD_QSS = ("QFrame#bCard { background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; }"
            "QFrame#bCard QLabel { background:transparent; }"
            f"QWidget#bBand {{ background:{S['band_bg']}; border:none; border-bottom:1px solid {S['card_border']}; "
            f"border-top-left-radius:9px; border-top-right-radius:9px; }}"
            f"QWidget#bBand QLabel {{ color:{S['band_text']}; font-weight:bold; font-size:16px; }}"
            f"QWidget#bBody {{ background:transparent; border:none; }}"
            f"QWidget#bBand QDateEdit {{ background:transparent; border:none; color:{S['band_sub']}; }}"
            f"QWidget#bBand QDateEdit::down-arrow {{ image:url(%ARROW%); width:9px; height:6px; }}"
            f"QWidget#bBand QPushButton {{ background:transparent; color:{S['band_text']}; border:1.5px solid {S['band_text']}; "
            f"border-radius:14px; font-weight:bold; padding:2px 12px; }}")


def active(win):
    return bool(getattr(win, "_b_on", False))


def _lab(text, w=0, bold=False, color="#475569"):
    lb = QtWidgets.QLabel(text)
    if w:
        lb.setFixedWidth(w)
    lb.setStyleSheet(_t(f"color:{color}; background:transparent;" + ("font-weight:bold;" if bold else "")))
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
        self.cap.setStyleSheet(_t("color:#64748b; font-size:13px; background:transparent;"))
        self.val = QtWidgets.QLabel("")
        self.val.setTextFormat(QtCore.Qt.RichText)
        self.val.setStyleSheet(_t("background:transparent;"))
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.val, 0, QtCore.Qt.AlignVCenter)
        self.chg = QtWidgets.QLabel("変更")
        self.chg.setStyleSheet(_t("color:#92400e; background:#fff1dc; border:1px solid #f6c98a; border-radius:8px; font-size:13px; font-weight:bold; padding:0px 6px;"))
        self.chg.setVisible(False)
        row.addWidget(self.chg, 0, QtCore.Qt.AlignVCenter)
        row.addStretch(1)
        v.addWidget(self.cap)
        v.addLayout(row)
        self._row = row
        self._real = []              # この「ます」が表す本物の欄（板の中も同じ欄）。押すと、その場で変えられる
        self._eds = []
        self.setCursor(QtCore.Qt.IBeamCursor)

    def bind(self, *spins):
        self._real = list(spins)
        if self._eds:
            for ed, rs in zip(self._eds, self._real):
                if ed.value() != rs.value():
                    ed.blockSignals(True); ed.setValue(rs.value()); ed.blockSignals(False)

    def editing(self):
        return bool(self._eds)

    def mousePressEvent(self, ev):
        ev.accept()                  # 札の「板を開く」へ伝えない（数字は押してその場で変える）
        if not self._eds and self._real and ev.button() == QtCore.Qt.LeftButton:
            self.start_edit()

    def start_edit(self):
        if self._eds or not self._real:
            return
        self.val.setVisible(False)
        self.chg.setVisible(False)
        for i, rs in enumerate(self._real):
            if i:
                sep = QtWidgets.QLabel("〜" if len(self._real) == 2 and isinstance(rs, QtWidgets.QDoubleSpinBox) else "×")
                sep.setStyleSheet(_t("background:transparent; color:#475569;"))
                self._row.insertWidget(self._row.count() - 1, sep)
                self._seps = getattr(self, "_seps", []) + [sep]
            ed = type(rs)()
            if isinstance(rs, QtWidgets.QDoubleSpinBox):
                ed.setDecimals(rs.decimals())
            ed.setRange(rs.minimum(), rs.maximum())
            ed.setSingleStep(rs.singleStep())
            ed.setSpecialValueText(rs.specialValueText())
            ed.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
            ed.setKeyboardTracking(False)
            ed.setValue(rs.value())
            ed.setMinimumHeight(28)
            ed.setMinimumWidth(0)
            ed.setStyleSheet(_t("background:#ffffff; border:1.5px solid #f59e0b; border-radius:5px; padding:0 1px; font-weight:bold; font-size:15px;"))
            ed.valueChanged.connect(lambda v, rs=rs: rs.setValue(v))
            ed.editingFinished.connect(self._after_enter)
            ed.installEventFilter(self)
            self._row.insertWidget(self._row.count() - 1, ed, 1)
            self._eds.append(ed)
        QtWidgets.QApplication.instance().focusChanged.connect(self._focus_moved)
        self._eds[0].setFocus()
        self._eds[0].selectAll()

    def _after_enter(self):
        """Enter／欄から出た時。次の欄があれば次へ、最後なら終わり（フォーカスが外へ出た時は _focus_moved が終わらせる）。"""
        ed = self.sender()
        if ed in self._eds and ed.hasFocus() and ed is self._eds[-1]:
            self.end_edit()
        elif ed in self._eds and ed.hasFocus():
            nxt = self._eds[self._eds.index(ed) + 1]
            nxt.setFocus(); nxt.selectAll()

    def _focus_moved(self, old, new):
        if self._eds and (new is None or not (new is self or self.isAncestorOf(new))):
            QtCore.QTimer.singleShot(0, self.end_edit)

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.KeyPress and ev.key() == QtCore.Qt.Key_Escape and obj in self._eds:
            self.end_edit()
            return True
        return False

    def end_edit(self):
        if not self._eds:
            return
        try:
            QtWidgets.QApplication.instance().focusChanged.disconnect(self._focus_moved)
        except Exception:
            pass
        for w_ in self._eds + getattr(self, "_seps", []):
            self._row.removeWidget(w_); w_.hide(); w_.setParent(None); w_.deleteLater()
        self._eds, self._seps = [], []
        self.val.setVisible(True)
        refresh(self._win)

    def set(self, cap, num, unit, changed=False, tail=""):
        """num: 大きい数字の字。unit: 小さい単位。tail: 数字のあとの小さい字（等分・箇所×など）。"""
        self.cap.setText(cap)
        color = ORANGE if changed else "#0f172a"
        avail = max(40, self.width() - 12 - (self.chg.sizeHint().width() + 4 if changed else 0))
        px = 22
        while px > 14:
            f = QtGui.QFont(self.val.font()); f.setPixelSize(px); f.setBold(True)
            fm = QtGui.QFontMetrics(f)
            sm = QtGui.QFont(self.val.font()); sm.setPixelSize(15)
            w = fm.horizontalAdvance(num) + QtGui.QFontMetrics(sm).horizontalAdvance(unit + tail)
            if w <= avail:
                break
            px -= 1
        sp = 15
        import re as _re
        tl = _re.sub(r"(\d+)", lambda m: f"<span style='font-size:{px}px;font-weight:bold;color:{color}'>{m.group(1)}</span>", tail) if "×" in tail else tail
        self.val.setText(f"<span style='font-size:{px}px;font-weight:bold;color:{color}'>{num}</span>"
                         f"<span style='font-size:{sp}px;color:#475569'>{unit}{tl}</span>")
        self.chg.setVisible(changed and not self._eds)
        self.cap.setStyleSheet(_t(f"color:{'#92400e' if changed else '#475569'}; font-size:15px; background:transparent;"))


class _Tag(QtWidgets.QFrame):
    def __init__(self, win, key, name):
        super().__init__()
        self._win = win
        self.key = key
        self.setObjectName("bTag")
        c = COLORS[key]
        self.setStyleSheet(f"QFrame#bTag {{ background:transparent; border:none; border-bottom:1px solid {S['line']}; }}"
                           "QFrame#bTag QLabel { border:none; background:transparent; }")
        self.setFixedHeight(TAG_H)
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        nm = QtWidgets.QLabel(f"<span style='color:{c}; font-size:15px;'>●</span>&nbsp;{name}")
        nm.setTextFormat(QtCore.Qt.RichText)
        nm.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        nm.setFixedWidth(104)
        nm.setStyleSheet(_t("font-weight:bold; color:#0f172a; padding-left:2px;"))
        h.addWidget(nm)
        self.c1 = _Cell(win)
        self.c2 = _Cell(win)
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
    for w_ in (win.e_model, win.e_machine, win.e_operator):          # 欄は枠の右端まで（幅の上限を外す）
        if w_.maximumWidth() != 16777215:
            w_.setMaximumWidth(16777215)
        if w_.minimumWidth() > 60:
            w_.setMinimumWidth(0)
    d = _diff_keys(win)
    tilt = win.is_tilt()
    vis = lambda g: g.isVisibleTo(win.cond_group)       # noqa: E731  そのモードで使う物だけ（元の出し分けをそのまま使う）
    t = win._b_tags
    # ホイール
    wt = t["wheel"]
    wt.setVisible(vis(win.wheel_group))
    if wt.isVisible() or vis(win.wheel_group):
        wt.c1.set("刻み", _g(win.e_wheel.value()), "°", "wheel" in d)
        wt.c1.bind(win.e_wheel)
        if tilt:
            wt.c2.setVisible(True)
            wt.c2.set("範囲", f"{_g(win.e_wstart.value())}〜{_g(win.e_wend.value())}", "°", bool(d & {"wstart", "wend"}))
            wt.c2.bind(win.e_wstart, win.e_wend)
        else:
            n = win.e_evald.value()
            if n:
                wt.c2.set("主点", str(n), "", False, " 等分")
                wt.c2.bind(win.e_evald)
                wt.c2.setVisible(True)
            else:
                wt.c2.setVisible(False)                           # 主点が「なし」の時は右のますを出さない（刻みのますが広がる）
    # ウォーム
    mt = t["worm"]
    mt.setVisible(vis(win.worm_group))
    if vis(win.worm_group):
        mt.c1.set("刻み", _g(win.e_worm.value()), "°", "worm" in d)
        mt.c1.bind(win.e_worm)
        mt.c2.set("範囲", _g(win.e_range.value()), "°", "range" in d)
        mt.c2.bind(win.e_range)
    # 再現
    rt = t["rep"]
    rt.setVisible(vis(win.repeat_group))
    if vis(win.repeat_group):
        rt.c1.set("回数", str(win.e_blocks.value()), "", bool(d & {"blocks", "repeats"}), f"箇所×{win.e_repeats.value()}回")
        rt.c1.bind(win.e_blocks, win.e_repeats)
        rt.c2.set("範囲", f"{_g(win.e_rstart.value())}〜{_g(win.e_rend.value())}", "°", bool(d & {"rstart", "rend"}))
        rt.c2.bind(win.e_rstart, win.e_rend)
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
    if getattr(win, "_b_panel", None) is not None and win._b_panel.isVisible():
        layout_panel(win)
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
        try:
            if p is None or not p.isVisible():
                return False
        except RuntimeError:        # 窓の後片付け中に板が先に消えている（例外を出すと後片付けが暴走する）
            return False
        if ev.type() == QtCore.QEvent.KeyPress and ev.key() == QtCore.Qt.Key_Escape and QtWidgets.QApplication.activePopupWidget() is None:
            close_panel(w)
            return False
        # 板の外を押しても閉じない（中の欄を押した押下が親へ伝わり「外」と数えられて消えていた: 12-25）。
        # 閉じるのは「閉じる」・「大きく開く」をもう一度・Esc だけ。
        return False


_PANEL_QSS = (f"QFrame#bPanel {{ background:#ffffff; border:2px solid {S['card_border']}; border-radius:{S['radius_card']}; }}"
              f"QFrame#bPanel QWidget#bBand {{ background:{S['band_bg']}; border:none; border-top-left-radius:8px; border-top-right-radius:8px; }}"
              f"QFrame#bPanel QWidget#bBand QLabel {{ color:{S['band_text']}; font-weight:bold; font-size:16px; background:transparent; }}"
              f"QFrame#bPanel QWidget#bBand QPushButton {{ background:transparent; color:{S['band_text']}; border:1.5px solid {S['band_text']}; "
              f"border-radius:14px; font-weight:bold; padding:2px 12px; }}"
              f"QFrame#bPanel QWidget#bBody {{ background:transparent; border:none; }}")


def open_panel(win):
    p = getattr(win, "_b_panel", None)
    if p is None or not active(win):
        return
    page = win.centralWidget()
    x = win.side_col.geometry().right() + 8
    w = max(480, page.width() - x - 6)
    p.setParent(page)
    f = QtGui.QFont(win.font())
    f.setPointSizeF(f.pointSizeF() + 1)                               # 板の中だけ1pt大きく
    p.setFont(f)
    p.setStyleSheet(_t(_PANEL_QSS) + win.side_col.styleSheet())          # 左の列と同じ欄の見た目（▲▼・高さ）
    p.setFixedWidth(w)
    layout_panel(win)
    p.show()
    p.adjustSize()
    h = min(p.sizeHint().height(), page.height() - 8)
    p.setGeometry(x, 4, w, h)
    p.raise_()


def toggle_panel(win):
    p = getattr(win, "_b_panel", None)
    if p is not None and p.isVisible():
        close_panel(win)
    else:
        open_panel(win)


def close_panel(win):
    p = getattr(win, "_b_panel", None)
    if p is not None:
        p.hide()
    refresh(win)


def _build_panel(win):
    p = QtWidgets.QFrame(win.centralWidget())
    p.setObjectName("bPanel")
    p.setStyleSheet(_t(_PANEL_QSS))
    vo = QtWidgets.QVBoxLayout(p)
    vo.setContentsMargins(0, 0, 0, 0)
    vo.setSpacing(0)
    pband = QtWidgets.QWidget()
    pband.setObjectName("bBand")
    pband.setFixedHeight(36)
    pbody = QtWidgets.QWidget()
    pbody.setObjectName("bBody")
    v = QtWidgets.QVBoxLayout(pbody)
    v.setContentsMargins(12, 8, 12, 8)
    v.setSpacing(6)
    vo.addWidget(pband)
    vo.addWidget(pbody, 1)
    head = QtWidgets.QHBoxLayout(pband)
    head.setContentsMargins(13, 0, 9, 0)
    t = QtWidgets.QLabel("測定条件")
    t.setObjectName("bPanelTitle")
    head.addWidget(t)
    head.addStretch(1)
    close = QtWidgets.QPushButton("閉じる ✕")
    close.setFixedHeight(26)
    close.clicked.connect(lambda: close_panel(win))
    head.addWidget(close)
    cols = QtWidgets.QHBoxLayout()
    cols.setContentsMargins(0, 0, 0, 0)
    cols.setSpacing(28)
    win._b_colL = QtWidgets.QVBoxLayout()
    win._b_colR = QtWidgets.QVBoxLayout()
    for c_ in (win._b_colL, win._b_colR):
        c_.setContentsMargins(0, 0, 0, 0)
        c_.setSpacing(6)
    cols.addLayout(win._b_colL, 1)
    cols.addLayout(win._b_colR, 1)
    v.addLayout(cols)
    foot = QtWidgets.QHBoxLayout()
    foot.setContentsMargins(0, 0, 0, 0)
    foot.setSpacing(6)
    win._b_extra = foot
    win._b_ndiff = QtWidgets.QLabel("")
    win._b_ndiff.setStyleSheet(_t(f"color:{ORANGE}; font-weight:bold;"))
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
    foot.insertWidget(2, src, 1)          # 板の下の行の持ち物にする。あとから setParent で板の直下へ出すと、
    #                                       配置から外れて 640×480 の透明な札が板の全面を覆い、板の中が一切押せなくなる（12-25 現場）
    src.setVisible(True)
    none_b.setVisible(True)
    reg.setVisible(True)
    reg.setEnabled(bool(win.chosen_kind()))
    if not win.chosen_kind():
        reg.setToolTip('測定の種類（モーター・駆動装置・フルクロ）を選ぶと、この条件を登録できます')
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
    card.setStyleSheet(_t(CARD_QSS.replace('%ARROW%', _white_arrow())))
    cvo = QtWidgets.QVBoxLayout(card)
    cvo.setContentsMargins(0, 0, 0, 0)
    cvo.setSpacing(0)
    band1 = QtWidgets.QWidget()
    band1.setObjectName("bBand")
    band1.setFixedHeight(34)
    body1 = QtWidgets.QWidget()
    body1.setObjectName("bBody")
    cv = QtWidgets.QVBoxLayout(body1)
    cv.setContentsMargins(10, 8, 10, 8)
    cv.setSpacing(5)
    cvo.addWidget(band1)
    cvo.addWidget(body1, 1)
    head = QtWidgets.QHBoxLayout(band1)
    head.setContentsMargins(11, 0, 11, 0)
    head.setSpacing(6)
    ti = QtWidgets.QLabel("製品・測る人")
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
    labs = {}

    grid = QtWidgets.QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(6)
    grid.setVerticalSpacing(5)
    grid.setColumnMinimumWidth(0, 52)
    grid.setColumnStretch(1, 1)
    grid.setColumnMinimumWidth(2, 56)
    grid.setColumnMinimumWidth(3, 18)
    cv.addLayout(grid)

    def lab(t, r):
        lb = _lab(t, 52)
        lb.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        lb.setFixedHeight(32)
        grid.addWidget(lb, r, 0)
        return lb
    for w_ in (win.e_model, win.e_machine, win.e_operator, win.e_temp, win.b_suffix_form):
        w_.setMinimumHeight(30); w_.setMaximumHeight(32)
    win._b_labs = [lab("型式", 0), lab("機番", 1), lab("保存名", 2), lab("測る人", 3)]
    grid.addWidget(win.e_model, 0, 1, 1, 3)
    grid.addWidget(win.e_machine, 1, 1)
    win.b_suffix_form.setFixedWidth(76)
    grid.addWidget(win.b_suffix_form, 1, 2, 1, 2)
    win.lbl_save_name.setMinimumWidth(0)
    win.lbl_save_name.setWordWrap(False)
    win.lbl_save_name.setFixedHeight(32)

    def set_name(t, _l=win.lbl_save_name):
        t = str(t)
        if t.startswith("保存名"):
            t = t[3:].strip()
        _l.setStyleSheet(_t("font-weight:normal; color:#94a3b8; background:transparent;" if t.startswith("（") or t.startswith("(") else "font-weight:bold; color:#0f172a; background:transparent;"))
        QtWidgets.QLabel.setText(_l, t)
    win.lbl_save_name.setText = set_name
    try:
        set_name(win.lbl_save_name.text())
    except Exception:
        pass
    grid.addWidget(win.lbl_save_name, 2, 1, 1, 3)
    win.e_temp.setFixedWidth(56)
    deg = _lab("℃")
    grid.addWidget(win.e_operator, 3, 1)
    grid.addWidget(win.e_temp, 3, 2)
    grid.addWidget(deg, 3, 3)
    win._b_rows = []
    win._b_deg = deg
    win._b_card = card
    for w in (win.e_model, win.e_machine, win.b_suffix_form, win.lbl_save_name, win.e_date, win.e_operator, win.e_temp):
        w.setVisible(True)
    # ---- 測定条件 ----
    cc = QtWidgets.QFrame()
    cc.setObjectName("bCard")
    cc.setStyleSheet(_t(CARD_QSS.replace('%ARROW%', _white_arrow())))
    kvo = QtWidgets.QVBoxLayout(cc)
    kvo.setContentsMargins(0, 0, 0, 0)
    kvo.setSpacing(0)
    band2 = QtWidgets.QWidget()
    band2.setObjectName("bBand")
    band2.setFixedHeight(34)
    body2 = QtWidgets.QWidget()
    body2.setObjectName("bBody")
    kv = QtWidgets.QVBoxLayout(body2)
    kv.setContentsMargins(10, 8, 10, 8)
    kv.setSpacing(5)
    kvo.addWidget(band2)
    kvo.addWidget(body2, 1)
    h2 = QtWidgets.QHBoxLayout(band2)
    h2.setContentsMargins(11, 0, 9, 0)
    t2 = QtWidgets.QLabel("測定条件")
    h2.addWidget(t2)
    h2.addStretch(1)
    win._b_open = QtWidgets.QPushButton("大きく開く")
    win._b_open.setFixedHeight(26)
    win._b_open.clicked.connect(lambda: toggle_panel(win))
    h2.addWidget(win._b_open)
    # 種類の切り替えと、モード
    ig = win.info_group.layout()
    ig.removeWidget(win.kind_btn_box)
    win.kind_btn_box.setParent(body2)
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
    win.mode_combo.setParent(body2)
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
    win._b_other.setStyleSheet(f"color:{S['text_unit']}; background:{S['input_bg']}; border:none; border-radius:6px; padding:4px 8px;")
    kv.addWidget(win._b_other)
    kv.addStretch(1)
    win._b_cc = cc
    # ---- 板 ----
    win._b_panel = _build_panel(win)
    sc = win.cond_scroll
    _build_rows(win)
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
    win.table_misc.setColumnCount(3)                    # 再現性の「全ブロック最大」の行に CW・CCW を横に並べるため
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
    from . import main_big_cond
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
    try:
        for w_ in win._b_panel.findChildren(QtWidgets.QWidget):
            pass
        win._b_unfit = False
        win.__dict__.pop("_arrange_cond", None); win.__dict__.pop("_arrange_repeat", None); win.__dict__.pop("_arrange_tight", None)
        win._arrange_cond = lambda narrow=True, *a, **k: main_big_cond._cond(win)
        win._arrange_repeat = lambda *a, **k: main_big_cond._cond(win)
        win._arrange_tight = lambda *a, **k: None
        main_big_cond._cond(win)                  # 欄を元の置き場（そろえた表）へ返す
    except Exception:
        pass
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
    win.table_misc.setColumnCount(2)
    win.lbl_save_name.__dict__.pop("setText", None)
    win.lbl_save_name.setStyleSheet(_t("font-weight:bold;"))
    win.lbl_save_name.setMinimumHeight(0); win.lbl_save_name.setMaximumHeight(16777215)
    for w_ in (win.e_model, win.e_machine, win.e_operator, win.e_temp, win.b_suffix_form):
        w_.setMinimumHeight(0); w_.setMaximumHeight(16777215)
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


# ---------------------------------------------------------------- 板の中（2列・1行に1項目・名前の列136・行の高さ34）
PLW = 136
PROW = 34


def _g2(x):
    return f"{x:g}"


class _Row:
    def __init__(self, win, label, items, cond, keys=(), fmt=None, check=None, tall=False):
        self.win, self.cond, self.keys, self.fmt = win, cond, keys, fmt
        self.w = QtWidgets.QWidget()
        self.w.setObjectName("bcT")
        h = QtWidgets.QHBoxLayout(self.w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        if check is not None:
            self.lab = check
            check.setFixedWidth(PLW)
            if not tall:
                check.setMinimumHeight(PROW)
        else:
            self.lab = QtWidgets.QLabel(label)
            self.lab.setFixedWidth(PLW)
            self.lab.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            self.lab.setStyleSheet(_t("background:transparent; color:#334155;"))
        h.addWidget(self.lab)
        self.items = []
        for it in items:
            if isinstance(it, str):
                lb = QtWidgets.QLabel(it)
                lb.setStyleSheet(_t("background:transparent; color:#475569;"))
                h.addWidget(lb)
                self.items.append(lb)
            else:
                h.addWidget(it, 1 if isinstance(it, QtWidgets.QLineEdit) else 0)
                self.items.append(it)
        self.badge = QtWidgets.QLabel("")
        self.badge.setStyleSheet(_t("color:#92400e; background:#fef3c7; border:1px solid #f59e0b; border-radius:4px; padding:0px 5px; font-size:13px;"))
        self.badge.setVisible(False)
        h.addWidget(self.badge)
        if not any(isinstance(it, QtWidgets.QLineEdit) for it in self.items):
            h.addStretch(1)
        self.w.setFixedHeight(2 * PROW + 6 if tall else PROW + 2)

    def update(self, diffs):
        on = bool(self.cond())
        self.w.setVisible(on)
        if not on:
            return
        for it in self.items:
            if not isinstance(it, QtWidgets.QLabel):
                it.setVisible(True)
        hit = [k for k in self.keys if k in diffs]
        base = self.lab.styleSheet().replace("color:#b45309; font-weight:bold;", "")
        if hit:
            self.lab.setStyleSheet(_t(base + "color:#b45309; font-weight:bold;"))
            self.badge.setText("登録は " + self.fmt(diffs))
            self.badge.setVisible(True)
        else:
            self.lab.setStyleSheet(_t(base))
            self.badge.setVisible(False)


def _hdr(text):
    lb = QtWidgets.QLabel(text)
    lb.setStyleSheet(_t("color:#1e3a8a; font-weight:bold; border-bottom:1px solid #cbd5e1; padding-bottom:2px; background:transparent;"))
    return lb


def _build_rows(win):
    cg = win.cond_group
    vis = lambda g: (lambda: g.isVisibleTo(cg))             # noqa: E731
    wv, mv, ev, rv, ov, bv = (vis(win.wheel_group), vis(win.worm_group), vis(win.eval_group), vis(win.repeat_group),
                              vis(win.order_group), vis(win.box_ranges))
    reg = lambda *ks: (lambda d: " 〜 ".join(_g2(d[k]) for k in ks if k in d) + ("°" if ks[0] not in ("blocks", "repeats") else ""))  # noqa: E731

    def regbr(d):
        return (f"{_g2(d['blocks'])} 箇所" if "blocks" in d else "") + ("　" if "blocks" in d and "repeats" in d else "") + (f"{_g2(d['repeats'])} 回" if "repeats" in d else "")
    for w_ in (win.e_wheel, win.e_worm, win.e_range, win.e_start, win.e_wstart, win.e_wend, win.e_evald, win.e_blcorr, win.e_blocks,
               win.e_repeats, win.e_rstart, win.e_rend, win.e_r1s, win.e_r1e, win.e_r2s, win.e_r2e):
        w_.setMinimumWidth(116); w_.setMaximumWidth(150)
        w_.setMinimumHeight(30); w_.setMaximumHeight(32)
    win.e_evald.setMaximumWidth(150)
    win.b_corr.setMaximumWidth(16777215); win.b_corr.setMinimumHeight(30); win.b_corr.setMaximumHeight(32)
    win.e_comment.setMinimumHeight(30); win.e_comment.setMaximumHeight(32)
    # 種類・モードは左の枠が本物。板の中は同じ働きの写し（押すと本物が変わる）
    win._b_pk_box = QtWidgets.QWidget()
    win._b_pk_box.setObjectName("bcT")
    win._b_pk_lay = QtWidgets.QHBoxLayout(win._b_pk_box)
    win._b_pk_lay.setContentsMargins(0, 0, 0, 0)
    win._b_pk_lay.setSpacing(0)
    win._b_pmode = QtWidgets.QComboBox()
    win._b_pmode.setMinimumHeight(30)
    win._b_pmode.setMinimumWidth(240)
    win._b_pmode.activated.connect(lambda _i: win.mode_combo.setCurrentText(win._b_pmode.currentText()))
    R = []
    L = win._b_colL
    L.addWidget(_hdr("測り方"))
    R2 = win._b_colR
    R2.addWidget(_hdr("補正・再現・順番"))
    win._b_rows_p = R
    cond_var = getattr(win, "cmb_variant", None)

    def add(col, row):
        R.append(row)
        col.addWidget(row.w)
        return row
    add(L, _Row(win, "種類", [win._b_pk_box], lambda: bool(getattr(win, "_kind_btns", {}))))
    add(L, _Row(win, "モード", [win._b_pmode], lambda: True))
    if cond_var is not None:
        add(L, _Row(win, "条件の名前", [cond_var], lambda: not cond_var.isHidden()))
    add(L, _Row(win, "ホイール刻み", [win.e_wheel], wv, ("wheel",), reg("wheel")))
    add(L, _Row(win, "角度", [win.e_wstart, "〜", win.e_wend], lambda: wv() and win.is_tilt(), ("wstart", "wend"), reg("wstart", "wend")))
    add(L, _Row(win, "主点評価", [win.e_evald], wv))
    add(L, _Row(win, "ウォーム刻み", [win.e_worm], mv, ("worm",), reg("worm")))
    add(L, _Row(win, "ウォーム範囲", [win.e_range], mv, ("range",), reg("range")))
    add(L, _Row(win, "ウォーム開始", [win.e_start], mv, ("start",), reg("start")))
    add(R2, _Row(win, "バックラッシ補正", [win.e_blcorr, win.b_corr], ev))
    add(R2, _Row(win, "再現", [win.e_blocks, "×", win.e_repeats], rv, ("blocks", "repeats"), regbr))
    add(R2, _Row(win, "再現の角度", [win.e_rstart, "〜", win.e_rend], rv, ("rstart", "rend"), reg("rstart", "rend")))
    ol = QtWidgets.QWidget()
    ol.setObjectName("bcT")
    olv = QtWidgets.QVBoxLayout(ol)
    olv.setContentsMargins(0, 0, 0, 0)
    olv.setSpacing(2)
    olv.addWidget(_lab("測定順", 0), 0, QtCore.Qt.AlignTop)
    olv.addWidget(win.order_ud, 0, QtCore.Qt.AlignTop)
    olv.addStretch(1)
    win._b_ol = ol
    add(R2, _Row(win, "", [win.order_list], ov, tall=True, check=ol))
    add(R2, _Row(win, "", [win.e_r1s, "〜", win.e_r1e], bv, check=win.c_r1))
    add(R2, _Row(win, "", [win.e_r2s, "〜", win.e_r2e], bv, check=win.c_r2))
    add(R2, _Row(win, "コメント", [win.e_comment], lambda: True))
    L.addStretch(1)
    R2.addStretch(1)
    for lab in (getattr(win, "_b_mode_lab", None),):
        pass
    # 元の「コメント」の名札は使わない（板の行に名前がある）
    for lb in win.cond_group.findChildren(QtWidgets.QLabel):
        if lb.text() == "コメント":
            lb.setVisible(False)
    win._arrange_cond = lambda *a, **k: layout_panel(win)
    win._arrange_repeat = lambda *a, **k: layout_panel(win)
    win._arrange_tight = lambda *a, **k: None


def layout_panel(win):
    """板の中の行を、いまのモードに合わせて出し入れし、種類の写し・モードの写し・登録と違う印を更新する。"""
    if not active(win) or not getattr(win, "_b_rows_p", None):
        return
    try:
        d = {k: a for k, a, _b in win._reg_diffs()}
    except Exception:
        d = {}
    # 種類の写し
    lay = win._b_pk_lay
    while lay.count():
        it = lay.takeAt(0)
        w_ = it.widget()
        if w_ is not None:
            w_.hide()
            w_.setParent(None)
            w_.deleteLater()
    kb = getattr(win, "_kind_btns", {}) or {}
    from . import main_big_look as _lk0
    win._b_pk_box.setObjectName("lkSeg" if _lk0.active(win) else "bcT")
    win._b_pk_box.style().unpolish(win._b_pk_box); win._b_pk_box.style().polish(win._b_pk_box)
    for k, b in kb.items():
        if k == "":
            continue
        nb = QtWidgets.QPushButton(b.text())
        nb.setCheckable(True)
        nb.setChecked(b.isChecked())
        from . import main_big_look as _lk
        nb.setStyleSheet((_lk.seg_css() % "") if _lk.active(win) else "padding:2px 4px;")        # 左の列と同じ見た目（二重の枠にしない）
        nb.setMinimumHeight(30)
        nb.setMinimumWidth(nb.fontMetrics().horizontalAdvance(b.text()) + 30)
        nb.clicked.connect(lambda _c=False, k=k: (win._on_kind_button(k), QtCore.QTimer.singleShot(0, lambda: layout_panel(win))))
        lay.addWidget(nb)
    # モードの写し
    pm = win._b_pmode
    if pm.count() != win.mode_combo.count():
        pm.blockSignals(True)
        pm.clear()
        for i in range(win.mode_combo.count()):
            pm.addItem(win.mode_combo.itemIcon(i), win.mode_combo.itemText(i))
        pm.setIconSize(win.mode_combo.iconSize())
        pm.blockSignals(False)
    pm.blockSignals(True)
    pm.setCurrentIndex(max(0, pm.findText(win.mode_combo.currentText())))
    pm.blockSignals(False)
    win.order_ud.setObjectName("bcT")
    win.order_list.setFont(QtWidgets.QApplication.font())               # 板の中でも測定順の字は今の大きさ（2×2が入る）
    try:
        win._fit_order_list()
    except Exception:
        pass
    for r in win._b_rows_p:
        r.update(d)
    p = getattr(win, "_b_panel", None)
    if p is not None and p.isVisible():
        p.adjustSize()
