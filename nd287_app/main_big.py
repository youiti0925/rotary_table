# -*- coding: utf-8 -*-
"""字が大きい（11pt以上）ときの主画面の配置（2026-12-24 ゆうさん「ひどいね」→ Fable の設計し直し。絵は
/mnt/project-files/文字12の直し_20261224/設計し直し_Fable/。決めた事は docs/文字12の主画面_設計.md）。

字10pt以下の見た目は変えない。ここは「動かす・短くする・消す」だけで、ボタン・欄・表の値は1つも無くさず、
新しい窓・確認・止まる所は足さない。長い文は消さず、マウスを乗せると出る所（ToolTip）へ移す。
apply(win) は何度呼んでもよい（字を変えるたびに呼ぶ）。10pt以下に戻すと元の配置・文に戻す。"""
from PySide6 import QtCore, QtWidgets

BIG_PT = 11


def is_big(win=None):
    app = QtWidgets.QApplication.instance()
    return bool(app and app.font().pointSize() >= BIG_PT)


def apply(win):
    on = is_big()
    if getattr(win, "_big_on", None) == on:
        if on:
            _refresh(win)
        return
    win._big_on = on
    _top(win, on)
    _who(win, on)
    _save_name(win, on)
    _kind_labels(win, on)
    _cond(win, on)
    _axis(win, on)
    _plots(win, on)
    _right(win, on)
    _ops(win, on)
    _refresh(win)
    for fn in ("refresh_save_name", "_refresh_flow"):
        try:
            if fn == "_refresh_flow":
                win._flow_key = None
            getattr(win, fn)()
        except Exception:
            pass


def _refresh(win):
    win._big_refresh_flag = True


# ---- 上の段 ----
def _top(win, on):
    for cap in win.findChildren(QtWidgets.QLabel, "topCap"):
        cap.setVisible(not on)                       # 「測る」「結果を残す」…の見出しと「はじめての人・慣れていない人は ▼」
    win.b_easy.setText("▶ はじめてモード" if on else "▶ はじめてモード（絵で1つずつ案内）")


# ---- 左の列: 「測る人」を「製品」の枠の中へ ----
def _who(win, on):
    ig = win.info_group.layout()
    wg = win.who_group.layout()
    if on:
        if getattr(win, "_who_moved", False):
            return
        win._who_moved = True
        lab = QtWidgets.QLabel("")                          # 日付の字は無くす（欄の中の日付で分かる）
        lab.setVisible(False)
        win._who_label = lab
        win._who_deg = next((wg.itemAt(i).widget() for i in range(wg.count())
                             if isinstance(wg.itemAt(i).widget(), QtWidgets.QLabel) and wg.itemAt(i).widget().text() == "℃"), None)
        row = 2
        ig.addWidget(win.e_date, row, 0, 1, 2)
        ig.addWidget(win.e_operator, row, 2)
        ig.addWidget(win.e_temp, row, 3)
        if win._who_deg is not None:
            ig.addWidget(win._who_deg, row, 4)
        win.who_group.setVisible(False)
        win.info_group.setTitle("製品・測る人")
    else:
        if not getattr(win, "_who_moved", False):
            return
        win._who_moved = False
        wg.addWidget(win.e_date, 0, 0)
        wg.addWidget(win.e_operator, 0, 1)
        wg.addWidget(win.e_temp, 0, 2)
        if win._who_deg is not None:
            wg.addWidget(win._who_deg, 0, 3)
        win._who_label.setParent(None)
        win.who_group.setVisible(True)
        win.info_group.setTitle("製品")


# ---- 右の列: 結果の表が入るまで出さない ----
def _right(win, on):
    win._big_right_hide = on
    sync_right(win)


def sync_right(win):
    """測る前は右の列を出さず、グラフを右いっぱいまで広げる。結果の表が入ったら出す。"""
    if not getattr(win, "_big_on", False):
        win.right_scroll.setVisible(True)
        for pl in (win.plot_wheel, win.plot_worm):
            try:
                pl.getPlotItem().getAxis("left").setStyle(showValues=True)
            except Exception:
                pass
        return
    has = any(t.rowCount() for t in (win.table_series, win.table_series2, win.table_misc))
    win.right_scroll.setVisible(has)
    empty = not has
    try:
        empty = empty and not win.is_capturing()
    except Exception:
        pass
    for pl in (win.plot_wheel, win.plot_worm):
        try:
            pl.getPlotItem().getAxis("left").setStyle(showValues=not empty)      # 測る前は縦の目盛りの数字を出さない
        except Exception:
            pass


class _Overlay(QtCore.QObject):
    """測る前の点検の札を、グラフの右上に重ねて置く（グラフの大きさが変わっても右上のまま）。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            place_note(self.win)
        return False


def tick(win):
    """700ms ごと・結果が入ったとき・字を変えたときに呼ぶ。右の列と点検の札の置き場所を決め直す。"""
    sync_right(win)
    place_note(win)


def _panel(win):
    b = getattr(win, "better", None)
    pre = getattr(b, "pre", None) if b is not None else None
    return getattr(pre, "panel", None)


def place_note(win):
    """測る前の点検の札: 右の列が無い間は、グラフの右上に重ねる。右の列が出たら元の場所へ戻す。"""
    band = _panel(win)
    if band is None:
        return
    pw = win.plots_widget
    over = getattr(win, "_big_on", False) and not win.right_scroll.isVisible()
    rv = win.right_col.layout()
    if over:
        if band.parent() is not pw:
            rv.removeWidget(band)
            band.setParent(pw)
            if not getattr(win, "_overlay_filter", None):
                win._overlay_filter = _Overlay(win)
                pw.installEventFilter(win._overlay_filter)
        band.setFixedWidth(max(220, min(280, pw.width() // 3)))
        band.adjustSize()
        band.move(max(0, pw.width() - band.width() - 10), 40)
        band.raise_()
        if win.is_capturing():
            band.hide()                          # 取込が始まったら消す（測った点に重ならないように）
    elif band.parent() is pw:
        band.setParent(win.right_col)
        rv.insertWidget(0, band)
        band.setMinimumWidth(0)
        band.setMaximumWidth(16777215)


SHORT_CHECK = (
    ("表示器とつながっていません。上の帯の「表示器につなぎ直す」を押してください。", "表示器がつながっていません"),
    ("まだ入っていません: ", "未入力: "),
    ("測定温度", "温度"),
)


def short_check(text):
    for a, b in SHORT_CHECK:
        text = text.replace(a, b)
    return text


# ---- 左の列: 保存名を末尾の横へ ----
def _save_name(win, on):
    ig = win.info_group.layout()
    lb = win.lbl_save_name
    if on:
        ig.removeWidget(win.b_suffix_form)
        ig.addWidget(win.b_suffix_form, 1, 1, 1, 2, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        ig.addWidget(lb, 1, 3, 1, 2)
        lb.setWordWrap(False)
    else:
        ig.removeWidget(lb)
        ig.removeWidget(win.b_suffix_form)
        ig.addWidget(win.b_suffix_form, 1, 1, 1, 3, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        win.side_col.layout().itemAt(win.side_col.layout().count() - 1).layout().insertWidget(0, lb, 1)
        lb.setWordWrap(True)


def short_save(text):
    """保存する名前: 260976K（末尾 K 付き） → 保存名 260976K"""
    if not text.startswith("保存する名前: "):
        return text
    body = text[len("保存する名前: "):]
    if body.startswith("（機番を入れてください）") or body.startswith("（"):
        return "保存名 （機番を入れる）"
    return "保存名 " + body.split("（", 1)[0]


# ---- 測定の種類の欄の言葉 ----
def _kind_labels(win, on):
    pass


def short_kind_source(text):
    """測り方:モーター／規格:未登録 → 規格: 未登録"""
    if "／規格:" in text:
        return "規格: " + text.split("／規格:", 1)[1]
    return text


# ---- グラフ: 題と凡例を1行に・測る前の案内と縦の数字を消す ----
def _plots(win, on):
    for h in getattr(win, "_plot_hints", []):
        h.setVisible(False) if on else None
    pairs = ((win.plot_wheel, win.legend_wheel, "ホイール"), (win.plot_worm, win.legend_worm, "ウォーム"))
    win._big_titles = getattr(win, "_big_titles", {})
    for plot, leg, default in pairs:
        if on:
            if "setTitle" in plot.__dict__:
                continue
            win._big_titles[plot] = default

            def set_title(t=None, *a, _plot=plot, **k):
                t = str(t or "")
                win._big_titles[_plot] = t if t in ("ホイール", "ウォーム") else ("位置決め精度" if "位置決め" in t else "再現性" if t else "")
                pg_item = type(_plot).setTitle if False else None
                _plot.getPlotItem().setTitle(None)
                try:
                    win.update_legends()
                except Exception:
                    pass
            plot.setTitle = set_title

            def set_text(html, _leg=leg, _plot=plot):
                t = win._big_titles.get(_plot, "")
                html = (html or "").replace("ホイール ", "").replace("ウォーム ", "")      # 系列名の頭は題に出ている
                QtWidgets.QLabel.setText(_leg, (f"<b>{t}</b> " if t and html else (f"<b>{t}</b>" if t else "")) + (html or ""))
            leg.setText = set_text
            if plot is win.plot_worm:
                leg.setStyleSheet('font-size:10pt;')      # ウォームのグラフは狭い。CCW まで入れる
            plot.getPlotItem().setTitle(None)
        else:
            plot.__dict__.pop("setTitle", None)
            leg.__dict__.pop("setText", None)
            if plot is win.plot_worm:
                leg.setStyleSheet('')
            plot.getPlotItem().setTitle(default if plot is win.plot_worm else getattr(win, "_wheel_title", default))
    try:
        win.update_legends()
    except Exception:
        pass


# ---- 帯の文 ----
FLOW_SHORT = (
    ("機械の電源を入れ、PC と LAN ケーブルでつなぎます。つないだら『機械に入れる』を押します。", "機械の電源を入れて、LAN ケーブルをつなぐ"),
    ("機械が見えています。『機械に入れる』を押して、受注伝票番号を入れます。", "機械が見えています。『機械に入れる』を押す"),
    ("測り終わりました。規格外（赤い字）はありません。『セーブ』を押して保存してください。", "測り終わりました。規格外なし"),
    ("測り終わりました。規格が未登録です。右の表の値を確かめてから『セーブ』を押してください。", "測り終わりました。規格が未登録（合否なし）"),
)


def short_flow(text):
    import re
    for a, b in FLOW_SHORT:
        if text == a:
            return b
    m = re.match(r"測り終わりました。規格を超えた項目が (\d+) 件あります（右の表の赤い字）。", text)
    if m:
        return f"規格外 {m.group(1)} 件（右の表の赤い字）。残すならセーブ"
    return text


# ---- 測定条件: 単位を短く（「°/pt」→「°」。刻みだと欄の名前で分かる） ----
def _cond(win, on):
    for sp in (win.e_wheel, win.e_worm):
        sp.setSuffix(" °" if on else " °/pt")


# ---- 2軸の赤い警告: 1行に（絵と後ろの説明は吹き出しへ。安全の注意と「両軸有効のまま測る」の欄は残す） ----
def _axis(win, on):
    lab = win.lbl_axis_caution
    if on:
        if "setText" in lab.__dict__:
            return

        def set_text(t, _lab=lab):
            t = str(t).replace("\n", " ")
            t = t.replace("⚠ 測らない方の軸を、 操作盤で取り外してから測ってください", "⚠ 測らない軸は操作盤で取り外す")
            t = t.replace("操作盤で取り外してください", "操作盤で取り外す")
            QtWidgets.QLabel.setText(_lab, t)
            _lab.setToolTip(str(t))
        lab.setText = set_text
        win.chk_axis_both.setText("両軸有効で測る")
        win.chk_axis_both.setToolTip("やむを得ず、両軸を有効にしたまま測る。入れると、機械を読まずに始めます")
        win.axis_pic.setVisible(False)
        win.axis_pic.setFixedSize(0, 0)
        win.lbl_axis_state.setVisible(False)
        lab.setWordWrap(False)
        lab.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Minimum)
    else:
        lab.__dict__.pop("setText", None)
        win.chk_axis_both.setText("やむを得ず、両軸有効のまま測る")
        win.axis_pic.setVisible(True)
        win.lbl_axis_state.setVisible(True)
        lab.setWordWrap(True)
        lab.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Minimum)
    try:
        win._sync_axis_caution()
    except Exception:
        pass


# ---- グラフの上の帯: 取込中の操作(中止・手動取込・1点戻る)は測り始めてから別の1行に出す（設計 4-5） ----
def _ops(win, on):
    bs = getattr(win, "bar_scroll", None)
    og = getattr(win, "ops_group", None)
    if bs is None or og is None:
        return
    lv = bs.parentWidget().layout() if bs.parentWidget() is not None else None
    bar = bs.widget().layout() if bs.widget() is not None else None
    if lv is None or bar is None:
        return
    if on:
        i = lv.indexOf(bs)
        if i >= 0 and lv.indexOf(og) < 0:
            bar.removeWidget(og)
            lv.insertWidget(i, og, 0)
        bs.widget().setStyleSheet("QPushButton{padding:2px 4px; min-width:0px;}")
    else:
        if lv.indexOf(og) >= 0:
            lv.removeWidget(og)
            bar.insertWidget(0, og)
        bs.widget().setStyleSheet("QPushButton{padding:2px 6px; min-width:44px;}")
    try:
        win._update_bar_buttons()
    except Exception:
        pass
