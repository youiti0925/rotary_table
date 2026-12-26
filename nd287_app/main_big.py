# -*- coding: utf-8 -*-
"""字が大きい（11pt以上）ときの主画面の配置（2026-12-24 ゆうさん「ひどいね」→ Fable の設計し直し。絵は
/mnt/project-files/文字12の直し_20261224/設計し直し_Fable/。決めた事は docs/文字12の主画面_設計.md）。

字10pt以下の見た目は変えない。ここは「動かす・短くする・消す」だけで、ボタン・欄・表の値は1つも無くさず、
新しい窓・確認・止まる所は足さない。長い文は消さず、マウスを乗せると出る所（ToolTip）へ移す。
apply(win) は何度呼んでもよい（字を変えるたびに呼ぶ）。10pt以下に戻すと元の配置・文に戻す。"""
from PySide6 import QtCore, QtGui, QtWidgets

BIG_PT = 11
FORCE_BIG = False    # True なら文字の大きさに関わらず新しい形（gui.run() が本番の窓を作る前に立てる。2026-12-25: 設定の文字が7だと古い形で開いた。試験は立てない＝古い形の試験も残す）


def is_big_pt(pt):
    """この大きさの字で、新しい形（札3つ・大きく開く）にするか。"""
    return bool(FORCE_BIG or pt >= BIG_PT)


def is_big(win=None):
    app = QtWidgets.QApplication.instance()
    return bool(app and is_big_pt(app.font().pointSize()))


def apply(win):
    on = is_big()
    if getattr(win, "_big_on", None) == on:
        if on:
            _refresh(win)
        return
    win._big_on = on
    if not on:
        from . import main_big_b as _mb, main_big_look as _ml
        _ml.apply(win, False)
        _mb.apply(win, False)          # 案Bの左の列を先に元へ（欄を元の置き場へ返してから、ほかを戻す）
    _top(win, on)
    _who(win, on)
    _save_name(win, on)
    _kind_labels(win, on)
    _cond(win, on)
    _axis(win, on)
    _plots(win, on)
    _right(win, on)
    _ops(win, on)
    from . import main_big_cond, main_big_b
    main_big_cond.apply(win, on)
    if on:
        main_big_b.apply(win, True)
        from . import main_big_look
        main_big_look.apply(win, True)
    _axis_row(win, on)
    _counts(win, on)
    _live(win, on)
    _status(win, on)
    _flow(win, on)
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
    fb = getattr(win, "flow_bar", None)
    if fb is not None:
        fb.setMaximumHeight(44 if on else 16777215)      # 案内の段は44（設計）
    try:
        win._fit_top()
    except Exception:
        pass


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
    for pl in (win.plot_wheel, win.plot_worm):              # 右端の目盛り「360」が枠ぎりぎりで欠ける（12-26）
        pl.getPlotItem().setContentsMargins(0, 0, 8, 0)
    if not getattr(win, "_big_on", False):
        win.right_scroll.setVisible(True)
        for pl in (win.plot_wheel, win.plot_worm, win.plot_rep):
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
    try:
        pr = win.plot_rep
        pr.getPlotItem().getAxis("left").setStyle(showValues=not empty)
        if empty:
            n = int(win.e_blocks.value()) * int(win.e_repeats.value()) * 2
            if n > 0 and getattr(win, "_big_rep_x", None) != n:
                win._big_rep_x = n
                pr.setXRange(1, n, padding=0.02)
        else:
            win._big_rep_x = None
    except Exception:
        pass
    if empty:
        try:                                                  # 測る前のウォームの横は、測定条件の範囲（0〜範囲）
            r = float(win.e_range.value())
            if r > 0 and getattr(win, "_big_worm_x", None) != r:
                win._big_worm_x = r
                win.plot_worm.setXRange(-0.05 * r, r, padding=0.0)      # 0 の目盛りが左の端で消えない
        except Exception:
            pass
    else:
        win._big_worm_x = None


class _Overlay(QtCore.QObject):
    """測る前の点検の札を、グラフの右上に重ねて置く（グラフの大きさが変わっても右上のまま）。"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            place_note(self.win)
        return False


def fit_axis_band(win):
    """2軸の赤い帯: 文が幅に入らない時は折り返して、帯の高さを2行ぶんにする（安全の文を切らない）。"""
    box = getattr(win, "axis_box", None)
    lab = getattr(win, "lbl_axis_caution", None)
    if box is None or lab is None:
        return
    if not getattr(win, "_big_on", False):
        if box.minimumHeight():
            box.setMinimumHeight(0)
        return
    if not box.isVisible():
        return
    w = max(40, lab.width())
    need = lab.fontMetrics().boundingRect(0, 0, w, 2000, QtCore.Qt.TextWordWrap, lab.text()).height()
    m = box.layout().contentsMargins()
    h = need + m.top() + m.bottom() + 6
    if box.minimumHeight() != h:
        box.setMinimumHeight(h)


def tick(win):
    """700ms ごと・結果が入ったとき・字を変えたときに呼ぶ。右の列と点検の札の置き場所を決め直す。"""
    sync_right(win)
    fit_axis_band(win)
    place_note(win)
    tidy_tables(win)
    try:
        from . import main_big_b, main_big_look
        main_big_b.refresh(win)
        if main_big_look.active(win):
            main_big_look.style_tables(win)
    except Exception:
        pass
    _sp = getattr(win, "table_spec", None)
    if _sp is not None and _sp.isVisible() and not win.table_series.rowCount() and not win.table_misc.rowCount():
        _sp.setRowCount(0); _sp.setFixedHeight(0); _sp.setVisible(False)
    _r5 = getattr(win, "table_rep5", None)
    if _r5 is not None and _r5.isVisible() and not win.table_misc.rowCount() and not win.table_series.rowCount():
        _r5.setRowCount(0); _r5.setVisible(False)
    for lb in win.statusBar().findChildren(QtWidgets.QLabel):
        if lb.text() == "接続先" and getattr(win, "_big_on", False):
            lb.setVisible(False)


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
        band.layout().setSpacing(2)
        band.layout().setContentsMargins(10, 6, 10, 6)
        hh = band.layout().heightForWidth(band.width())
        band.setFixedHeight(hh if hh > 0 else band.sizeHint().height())
        band.move(max(0, pw.width() - band.width() - 10), 40)
        band.raise_()
        if win.is_capturing():
            band.hide()                          # 取込が始まったら消す（測った点に重ならないように）
    elif band.parent() is pw:
        band.setParent(win.right_col)
        rv.insertWidget(0, band)
        band.setMinimumWidth(0)
        band.setMaximumWidth(16777215)
        band.setMinimumHeight(0)
        band.setMaximumHeight(16777215)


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


def _big_title(t):
    """画面の題（gui が setTitle に渡す長い文）を、凡例の行に出す短い題にする。
    2026-12-25: 「ホイール（ピッチエラー補正後の見込み…）」まで「再現性」と出ていた（形を1つにして誰でも新しい形で見るので直した）。"""
    import re
    if not t:
        return ""
    if t.startswith("位置決め"):
        return "位置決め精度"
    if t.startswith("再現性"):
        return "再現性"
    if t.startswith("ウォーム"):
        return "ウォーム"
    if t.startswith("ホイール"):
        m = re.search(r"補正は([0-9.]+)°ごと", t)
        return f"ホイール ピッチエラー補正後（{m.group(1)}°ごと）" if "ピッチエラー補正後" in t else "ホイール"
    return t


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
            if plot is win.plot_wheel and win.is_repeat():
                default = "位置決め精度" if win.is_iso() else "再現性"        # 字を大きくした時に、再現性の題が「ホイール」に戻った（2026-12-25）
            win._big_titles[plot] = default

            def set_title(t=None, *a, _plot=plot, **k):
                t = str(t or "")
                win._big_titles[_plot] = _big_title(t)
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
                html = html.replace("</span> ", "</span>").replace("　", "&nbsp;")        # ●と字・語の間を詰める
                QtWidgets.QLabel.setText(_leg, (f"<b>{t}</b>&nbsp;&nbsp;" if t and html else (f"<b>{t}</b>" if t else "")) + (html or ""))
            leg.setText = set_text
            leg.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            if plot is win.plot_wheel:
                try:
                    win._wheel_leg_lay.setAlignment(leg, QtCore.Qt.AlignLeft)      # 題と凡例は左寄せ（ウォームと同じ）
                except Exception:
                    pass
            if plot is win.plot_worm:
                leg.setStyleSheet('font-size:15px; padding:0 6px 0 9px;')      # ウォームのグラフは狭い（約165）。CCW まで入れる
            plot.getPlotItem().setTitle(None)
        else:
            plot.__dict__.pop("setTitle", None)
            leg.__dict__.pop("setText", None)
            leg.setAlignment(QtCore.Qt.AlignCenter)
            if plot is win.plot_wheel:
                try:
                    win._wheel_leg_lay.setAlignment(leg, QtCore.Qt.Alignment())
                except Exception:
                    pass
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
    ("測り終わりました。規格なし（実測値）です。右の表の値を確かめてから『セーブ』を押してください。", "測り終わりました。規格なし（実測値）"),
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
            tip = str(t)
            if "有効のままです" in t:                              # 折り返しは「…Y軸」のあとで（半端な所で切らない）
                t = t.replace(" 操作盤で取り外す", "\n操作盤で取り外す")
            QtWidgets.QLabel.setText(_lab, t)
            _lab.setToolTip(tip)
        lab.setText = set_text
        win.chk_axis_both.setText("両軸有効で測る")
        win.chk_axis_both.setToolTip("やむを得ず、両軸を有効にしたまま測る。入れると、機械を読まずに始めます")
        win.axis_pic.setVisible(False)
        win.axis_pic.setFixedSize(0, 0)
        cap = win.axis_pic_cap
        win._big_cap_old = (cap.styleSheet(), cap.font())
        cap.setStyleSheet("color:#7A5600; background:#FFF3CF; border:1px solid #F0A400; border-radius:4px; padding:0px 4px; font-weight:normal;")
        cf = cap.font(); cf.setBold(False); cap.setFont(cf)         # 安全の文を切らないよう、札は普通の字に
        win.lbl_axis_state.setVisible(False)
        lab.setWordWrap(True)        # 狭い時は2行に折り返す（帯の高さは fit_axis_band が決める）。安全の文は切らない
        lab.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Minimum)
        lab.setMinimumWidth(60)      # 窓の最低の幅を押し広げない（狭い時だけ右が切れる。全文は吹き出し）
    else:
        lab.__dict__.pop("setText", None)
        win.chk_axis_both.setText("やむを得ず、両軸有効のまま測る")
        win.axis_pic.setVisible(True)
        old = getattr(win, "_big_cap_old", None)
        if old:
            win.axis_pic_cap.setStyleSheet(old[0]); win.axis_pic_cap.setFont(old[1])
        win.lbl_axis_state.setVisible(True)
        lab.setWordWrap(True)
        lab.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Minimum)
        lab.setMinimumWidth(0)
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


# ---- 結果の表の文: 設計の「短くした物」（値は変えない。名前・見出しだけ） ----
import re as _re
_CELL = (
    (_re.compile(r"^バックラッシュ (MIN|MAX)$"), lambda m: f"バックラッシ {m.group(1)}"),
    (_re.compile(r"^再現 バックラッシ (MIN|MAX)$"), lambda m: f"バックラッシ {m.group(1)}"),
    (_re.compile(r"^総合バックラッシ (MIN|MAX|平均|差)$"), lambda m: m.group(1)),
    (_re.compile(r"^規格（(.+)）$"), lambda m: f"{m.group(1)}規格"),
    (_re.compile(r"^主点精度 (ホイール|ウォーム)(CW|CCW)$"), lambda m: f"{m.group(1)} {m.group(2)}"),
    (_re.compile(r"^任意誤差 (正|逆)（(.+)）$"), lambda m: f"{m.group(1)}（{m.group(2)}）"),
    (_re.compile(r'^精度規格 (.+?)（型式の規格 ([\d.]+)"）$'), lambda m: f"{m.group(1)} ≦{m.group(2)}\u2033"),
    (_re.compile(r"^【(.+?)】　(.+?)　／　(.+?)　／　.+$"), lambda m: f"{m.group(1)}・{m.group(2)}・{m.group(3)}"),
    (_re.compile(r"^― 任意誤差（精度=H\+W・保存と同じ）―$"), lambda m: "任意誤差（精度=H+W）"),
    (_re.compile(r"^― センタハイト用 ±90° ―$"), lambda m: "センタハイト用（0°CW寄せ）"),
    (_re.compile(r"^([+-]90°)（0°をCWで寄せた所から）$"), lambda m: m.group(1)),
    (_re.compile(r"^(.+?°)（[+-]?\d+°([+-][\d.]+[″\"])）$"), lambda m: f"{m.group(1)}({m.group(2)})"),
    (_re.compile(r"^精度規格 出典$"), lambda m: "出典"),
    (_re.compile(r"^再現性 (CW|CCW)（全ブロック最大）$"), lambda m: f"{m.group(1)} 最大"),
    (_re.compile(r"^再現性 総合$"), lambda m: "総合"),
    (_re.compile(r"^バックラッシ (MIN|MAX)（CCW−CW）$"), lambda m: f"バックラッシ {m.group(1)}"),
    (_re.compile(r'^≦(.+?)"（参考）$'), lambda m: f"≦{m.group(1)}\u2033参考"),
)


def short_cell(text):
    for rx, fn in _CELL:
        m = rx.match(text)
        if m:
            return fn(m)
    return text


def _value_width(t, least):
    """名前｜値 の2列の表で、値がそのまま読める幅。名前（MIN・平均など）の幅は残す。"""
    name = need = 0
    for r in range(t.rowCount()):
        a, b = t.item(r, 0), t.item(r, 1)
        if a is None or b is None or not b.text() or t.columnSpan(r, 0) > 1:
            continue
        name = max(name, QtGui.QFontMetrics(a.font().resolve(t.font())).horizontalAdvance(a.text()) + 14)
        need = max(need, QtGui.QFontMetrics(b.font().resolve(t.font())).horizontalAdvance(b.text()) + 14)
    return max(least, min(need, t.viewport().width() - name))


def tidy_tables(win):
    if not getattr(win, "_big_on", False):
        return
    _merge_pairs(win)
    for t in (win.table_series, win.table_series2, win.table_misc, getattr(win, "table_rep5", None) or win.table_misc):
        try:
            t.setTextElideMode(QtCore.Qt.ElideMiddle)        # 入りきらない名前は真ん中を省く（MIN・MAX など末尾の大事な字を残す）
            for r in range(t.rowCount()):
                for c in range(t.columnCount()):
                    it = t.item(r, c)
                    if it is None:
                        continue
                    old = it.text()
                    new = short_cell(old)
                    if new != old:
                        if not it.toolTip():
                            it.setToolTip(old)
                        it.setText(new)
                    if c >= 1 and it.text().startswith("≦") and it.font().bold():
                        f = it.font(); f.setBold(False); it.setFont(f)         # 規格の欄は細字（太字だと折り返して行が倍の高さになる）
                if t.columnCount() == 3 and t.item(r, 1) is not None and t.item(r, 2) is not None \
                        and not t.item(r, 2).text() and len(t.item(r, 1).text()) > 9 and t.columnSpan(r, 1) == 1:
                    t.setSpan(r, 1, 1, 2)                                      # 長い値（出典など）は2列を使って1行に
            for r in range(t.rowCount()):                                          # 90.0008°(+3.0″) を1行に（長い所だけ字を小さく）
                it_ = t.item(r, 1)
                if it_ is not None and len(it_.text()) > 12 and it_.text()[-1] == ")" and it_.font().pointSizeF() >= t.font().pointSizeF() - 0.1:
                    f_ = it_.font(); f_.setPointSizeF(max(8.0, f_.pointSizeF() - 1.5)); it_.setFont(f_)
            for r in range(t.rowCount()):                                          # 列をまたぐ長い値（センタハイトの「-89.996°(+13.5″)」「-100…で寄せる」）は、入る大きさまで字を小さくして「…」で切らさない
                it_ = t.item(r, 1)
                sp_ = t.columnSpan(r, 1)
                if it_ is None or sp_ < 2 or not it_.text():
                    continue
                room = sum(t.columnWidth(c_) for c_ in range(1, min(t.columnCount(), 1 + sp_))) - 16
                f_ = QtGui.QFont(it_.font())
                if QtGui.QFontMetrics(f_).horizontalAdvance(it_.text()) <= room:
                    continue
                pt_ = f_.pointSizeF() if f_.pointSizeF() > 0 else float(f_.pointSize() or 9)
                while pt_ > 7.0 and QtGui.QFontMetrics(f_).horizontalAdvance(it_.text()) > room:
                    pt_ -= 0.5
                    f_.setPointSizeF(pt_)
                if f_.pointSizeF() != it_.font().pointSizeF():
                    it_.setFont(f_)
            if t.columnCount() == 5 and t.rowCount():                          # 再現性の表: No・角度・CW・CCW・LM を全部見せる
                hh = t.horizontalHeader()
                hh.setMinimumSectionSize(20)
                avail = max(240, t.viewport().width())
                def _need(pt_down):
                    fb = QtGui.QFont(t.font()); fb.setBold(True)
                    if pt_down:
                        fb.setPointSizeF(max(8.0, fb.pointSizeF() - pt_down))
                    fmb = QtGui.QFontMetrics(fb)
                    cols = [[(t.item(r, c).text() if t.item(r, c) is not None else "") for r in range(t.rowCount())]
                            + [t.horizontalHeaderItem(c).text() if t.horizontalHeaderItem(c) is not None else ""] for c in range(5)]
                    return [max(fmb.horizontalAdvance(x) for x in col) + (18 if i == 0 else 20) for i, col in enumerate(cols)]
                need = _need(0)
                small = 0.0
                if sum(need) > avail:                                            # 幅に入らない字の大きさでは、この表だけ字を1.5pt小さくする
                    small = 1.5
                    need = _need(small)
                for r in range(t.rowCount()):
                    for c in range(5):
                        it5 = t.item(r, c)
                        if it5 is not None:
                            f5 = it5.font()
                            want = t.font().pointSizeF() - small
                            if abs(f5.pointSizeF() - want) > 0.05:
                                f5.setPointSizeF(want)
                                it5.setFont(f5)
                ws = list(need)
                extra = avail - sum(ws)
                if extra > 0:                                                    # 余りは角度・CW・CCW・LM へ均等に
                    for c in (1, 2, 3, 4):
                        ws[c] += extra // 4
                    ws[4] += avail - sum(ws)
                win._r5_dbg = (avail, need)
                for c, w in zip(range(5), ws):
                    if t.columnWidth(c) != w:
                        hh.setSectionResizeMode(c, QtWidgets.QHeaderView.Fixed)
                        t.setColumnWidth(c, w)
        except Exception:
            pass
        try:
            for c in range(t.columnCount()):
                hi = t.horizontalHeaderItem(c)
                if hi is not None and hi.text() in ("単一誤差", "隣接誤差"):
                    hi.setToolTip(hi.text())
                    hi.setText(hi.text()[:2])
                elif hi is not None and hi.text() in ("CW範囲", "CCW範囲"):
                    hi.setToolTip(hi.text())
                    hi.setText(hi.text()[:-2])
        except Exception:
            pass
    try:
        tm = win.table_misc
        if tm.columnCount() >= 2 and tm.rowCount():
            hh = tm.horizontalHeader()
            w_ = 72 if tm.columnCount() == 2 else 64
            only1 = tm.columnCount() == 3 and not any((tm.item(r_, 2) is not None and tm.item(r_, 2).text()) for r_ in range(tm.rowCount()))
            for c_ in range(1, tm.columnCount()):
                if only1:                                   # 2つ目の値の列がずっと空（ISO230など）: 値は1列ぶん(72)だけ、名前の列を広く
                    w_ = 72 if c_ == 1 else 6
                if c_ == 1 and (only1 or tm.columnCount() == 2):   # 値の列は中身の幅（72固定だと「25.0\" 規…46.2\" OK」と規格が読めなかった 12-26）
                    w_ = _value_width(tm, w_)
                if tm.columnWidth(c_) != w_ or hh.sectionResizeMode(c_) != QtWidgets.QHeaderView.Fixed:
                    hh.setSectionResizeMode(c_, QtWidgets.QHeaderView.Fixed)
                    tm.setColumnWidth(c_, w_)
            hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
    except Exception:
        pass
    for t in (win.table_series, win.table_series2):
        try:
            if t.columnCount() == 3 and t.rowCount():
                hh = t.horizontalHeader()
                for c, w in ((1, 76), (2, 64)):
                    if hh.sectionResizeMode(c) != QtWidgets.QHeaderView.Fixed or t.columnWidth(c) != w:
                        hh.setSectionResizeMode(c, QtWidgets.QHeaderView.Fixed)
                        t.setColumnWidth(c, w)
                hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)      # 左は残り（設計は 118）
                key = (t.rowCount(), t.width(), sum(1 for r_ in range(t.rowCount()) if t.columnSpan(r_, 1) > 1))
                if getattr(t, '_big_key', None) != key:
                    t._big_key = key
                    t.resizeRowsToContents()
                    if not getattr(win, '_big_refit', False):
                        win._big_refit = True
                        def _refit(_w=win):
                            _w._big_refit = False
                            for _t in (_w.table_series, _w.table_series2):
                                try:
                                    _w._fit_table_height(_t)
                                except Exception:
                                    pass
                        QtCore.QTimer.singleShot(0, _refit)
        except Exception:
            pass
    v = getattr(win, "lbl_verdict", None)
    if v is not None:
        v.setMaximumHeight(38)


# ---- 2軸の赤い帯: 1行（［傾斜を測る］⚠ 測らない軸は操作盤で取り外す …… ☐ 両軸有効で測る） ----
def _axis_row(win, on):
    box = getattr(win, "axis_box", None)
    if box is None:
        return
    v = box.layout()
    h = v.itemAt(0).layout() if v is not None and v.count() else None
    chk = win.chk_axis_both
    if h is None:
        return
    if on:
        if h.indexOf(chk) < 0:
            v.removeWidget(chk)
            h.addWidget(chk, 0, QtCore.Qt.AlignVCenter)
        v.setContentsMargins(6, 3, 8, 3)
    else:
        if h.indexOf(chk) >= 0:
            h.removeWidget(chk)
            v.addWidget(chk, 0)
        v.setContentsMargins(6, 4, 8, 4)


# ---- データ数: 中止・手動取込・1点戻る と同じ1行の右へ（数字だけ。名前は色の凡例で分かる） ----
def _counts(win, on):
    c = win.counts
    og = getattr(win, "ops_group", None)
    if og is None:
        return
    lay = og.layout()
    if on:
        if "setText" in c.__dict__:
            return
        c._orig = c.text()
        lab = QtWidgets.QLabel("")
        lab.setTextFormat(QtCore.Qt.RichText)
        win._big_counts = lab
        win._big_rep = ""
        COL = {("ホイール", "CW"): "#1f77b4", ("傾斜", "CW"): "#1f77b4", ("ホイール", "CCW"): "#d62728", ("傾斜", "CCW"): "#d62728",
               ("ウォーム", "CW"): "#2ca02c", ("ウォーム", "CCW"): "#ff7f0e"}

        def render(_c=c):
            parts = []
            for m in _re.finditer(r"(ホイール|傾斜|ウォーム) (CW|CCW) (\d+/\d+)", _c._orig):
                parts.append(f'<span style="color:{COL[(m.group(1), m.group(2))]};">{m.group(3)}</span>')
            m = _re.search(r"^データ数:\s*(CW) (\d+/\d+)\s+(CCW) (\d+/\d+)$", _c._orig.strip())
            if m:                                         # 再現性だけ: ○ 青 × 赤
                parts += [f'<span style="color:#1f77b4;">○{m.group(2)}</span>', f'<span style="color:#d62728;">×{m.group(4)}</span>']
            if getattr(win, "_big_rep", ""):
                parts.append(win._big_rep)
            lab.setText("&nbsp;&nbsp;".join(parts))
            lab.setToolTip(_c._orig)
            lab.setStyleSheet("font-weight:bold; padding:2px 6px;")
            lab.setVisible(bool(parts))
        win._big_counts_render = render

        def set_text(t, _c=c):
            _c._orig = str(t or "")
            if not _c._orig:
                win._big_ops_seen = False if not win.b_cancel.isEnabled() else getattr(win, "_big_ops_seen", False)
            render()
            try:
                win._update_bar_buttons()
            except Exception:
                pass
        c.setText = set_text
        c.text = lambda _c=c: _c._orig
        win._wheel_leg_lay.removeWidget(c)
        c.setVisible(False)
        for i in range(lay.count()):
            lay.setStretch(i, 0)
        lay.addStretch(1)
        lay.addWidget(lab, 0)
        og.setStyleSheet("QPushButton{padding:2px 6px;}")
        set_text(c._orig)
        # 再現の題の行の数字は、この行へ移す
        lr = win.legend_rep

        def rep_text(html, _lr=lr):
            html = str(html or "")
            m = _re.search(r"<span style='color:#1d4ed8; font-weight:bold;'>(.*?)</span>", html)
            win._big_rep = ""
            if m:
                nums = _re.findall(r"(CW|CCW) (\d+/\d+)", m.group(1))
                win._big_rep = "&nbsp;&nbsp;".join(
                    f'<span style="color:{"#1f77b4" if k == "CW" else "#d62728"};">{"○" if k == "CW" else "×"}{v}</span>' for k, v in nums)
                html = html[:m.start()].rstrip("　") + html[m.end():]
                html = html.replace("　<span style='color:#1d4ed8; font-weight:bold;'></span>", "")
            QtWidgets.QLabel.setText(_lr, html.rstrip("　"))
            render()
        lr.setText = rep_text
    else:
        if "setText" not in c.__dict__:
            return
        lab = getattr(win, "_big_counts", None)
        if lab is not None:
            lay.removeWidget(lab)
            lab.setParent(None)
            og.setStyleSheet("")
        for i in range(lay.count() - 1, -1, -1):
            if lay.itemAt(i).spacerItem() is not None:
                lay.takeAt(i)
        for i in range(lay.count()):
            lay.setStretch(i, 1)
        orig = c._orig
        c.__dict__.pop("setText", None)
        c.__dict__.pop("text", None)
        win.legend_rep.__dict__.pop("setText", None)
        win._wheel_leg_lay.addWidget(c, 1)
        c.setVisible(True)
        c.setText(orig)


# ---- 受信の値: 表示器の札の中へ（「受信:」の字は無い） ----
def _live(win, on):
    lv = win.live
    chip = win.chip_nd
    if on:
        if "setText" in lv.__dict__:
            return
        from .main_top import ElidedLabel

        def set_text(t, _lv=lv):
            ElidedLabel.setText(_lv, t)
            val = str(t or "").replace("受信: ", "")
            if val.startswith("受信しました"):
                val = ""
            base = (chip._state[0] if getattr(chip, "_state", None) else chip.text().split("  ")[0]).split("  ")[0]
            chip.setText(f"{base}  {val}" if val else base)
        lv.setText = set_text
        lv.setVisible(False)
    else:
        if "setText" not in lv.__dict__:
            return
        lv.__dict__.pop("setText", None)
        lv.setVisible(True)
        chip._state = None


# ---- 下の帯: 「接続先」の字を消す（全部はマウスを乗せると出る） ----
# ---- 案内の帯の文: どれも1行（入りきらない時は、文の切れ目で切る。全部は吹き出し） ----
class _FlowElide(QtCore.QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Resize:
            QtCore.QTimer.singleShot(0, lambda: _flow_fit(self.win))
        return False


def _flow_fit(win):
    lb = win.lbl_flow
    full = getattr(lb, "_big_full", None)
    if full is None or lb.width() < 40:
        return
    fm = lb.fontMetrics()                              # 太字で出るので太字の幅で測る
    f = lb.font(); f.setBold(True)
    fm = QtGui.QFontMetrics(f)
    room = lb.width() - 6
    parts = [p for p in full.split("。") if p]
    text = ""
    for p in parts:
        cand = text + p + "。"
        if fm.horizontalAdvance(cand) > room:
            break
        text = cand
    if not text:
        text = fm.elidedText(full, QtCore.Qt.ElideRight, room)
    elif text != full and not full.endswith(text):
        pass
    QtWidgets.QLabel.setText(lb, text.rstrip("。") if text != full else full)


def _flow(win, on):
    lb = win.lbl_flow
    if on:
        if "setText" in lb.__dict__:
            return

        def set_text(t, _lb=lb):
            _lb._big_full = str(t or "")
            QtWidgets.QLabel.setText(_lb, _lb._big_full)
            _flow_fit(win)
        lb.setText = set_text
        lb.setWordWrap(False)
        lb.setMinimumWidth(60)
        lb.setMaximumHeight(36)
        lb.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        lb.setContentsMargins(0, 0, 0, 16)      # 丸い番号・ボタンと縦の中央をそろえる
        win._flow_elide = _FlowElide(win)
        lb.installEventFilter(win._flow_elide)
        lb._big_full = lb.text()
    else:
        if "setText" not in lb.__dict__:
            return
        lb.__dict__.pop("setText", None)
        lb.removeEventFilter(win._flow_elide)
        lb.setWordWrap(True)
        lb.setMinimumWidth(200)
        lb.setMaximumHeight(16777215)
        lb.setContentsMargins(0, 0, 0, 0)
        QtWidgets.QLabel.setText(lb, getattr(lb, "_big_full", lb.text()))


def _status(win, on):
    sb = win.statusBar()
    for lb in sb.findChildren(QtWidgets.QLabel):
        if lb.text() == "接続先":
            lb.setVisible(not on)
    if on:
        if "showMessage" in sb.__dict__:
            return
        orig = type(sb).showMessage

        def show(text, timeout=0, _sb=sb, _orig=orig):
            t = str(text or "")
            m = _re.match(r"^(ロードしました: )(.*[/\\])([^/\\]+)$", t)
            if m:
                _sb.setToolTip(t)
                t = m.group(1) + m.group(3)             # 名前だけ（全部の道はマウスを乗せると出る）
            t = t.replace("接続に失敗しました: ", "接続に失敗: ").replace("ボーレートが合っていない可能性があります。「通信診断」で確認してください", "「通信診断」で確かめてください")
            _orig(_sb, t, timeout)
        sb.showMessage = show
    else:
        sb.__dict__.pop("showMessage", None)


# ---- 分割+再現: 再現のブロックごとの行は No・角度・CW・CCW・LM の5列の表（右の列の中ほど） ----
def fill_rep5(win, rsum):
    """rsum=None なら表を隠す。入れたら True。"""
    t = getattr(win, "table_rep5", None)
    if rsum is None:
        if t is not None:
            t.clearSpans(); t.setRowCount(0); t.setFixedHeight(0); t.setVisible(False)
        return False
    from .gui import REPEAT_HEADERS
    from .rs_format import fmt_angle
    if t is None:
        t = QtWidgets.QTableWidget(0, 5)
        t.setHorizontalHeaderLabels(REPEAT_HEADERS)
        t.verticalHeader().setVisible(False)
        t.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        t.setFocusPolicy(QtCore.Qt.NoFocus)
        t.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        t.horizontalHeader().setStretchLastSection(False)
        lay = win.right_col.layout()
        lay.insertWidget(lay.indexOf(win.table_misc), t, 0)
        win.table_rep5 = t
    t.setHorizontalHeaderLabels(REPEAT_HEADERS)
    t.setRowCount(len(rsum["blocks"]))
    for i, b in enumerate(rsum["blocks"]):
        cells = [f"{i + 1}", fmt_angle(b["angle"]),
                 f'{b["cw"]:.1f}"' if b["cw"] is not None else "―",
                 f'{b["ccw"]:.1f}"' if b["ccw"] is not None else "―",
                 f'{b["lm"]:+.1f}"' if b.get("lm") is not None else "―"]
        for j, tx in enumerate(cells):
            t.setItem(i, j, QtWidgets.QTableWidgetItem(tx))
    t.setVisible(True)
    try:
        win._fit_table_height(t)
    except Exception:
        pass
    return True


# ---- 右の結果（案B）: 任意誤差は 全範囲／範囲1 の行に 正・逆 を横に、再現性は 全ブロック最大 の行に CW・CCW を横に ----
def _merge_pairs(win):
    from . import main_big_b
    if not main_big_b.active(win):
        return
    changed = []
    t = win.table_series
    try:
        if t.columnCount() == 3:
            r = 0
            while r < t.rowCount() - 1:
                a = t.item(r, 0); b = t.item(r + 1, 0)
                ma = _re.match(r"^正（(.+)）$", a.text()) if a is not None else None
                mb = _re.match(r"^逆（(.+)）$", b.text()) if b is not None else None
                if ma and mb and ma.group(1) == mb.group(1):
                    v1 = t.item(r, 1).text() if t.item(r, 1) is not None else ""
                    v2 = t.item(r + 1, 1).text() if t.item(r + 1, 1) is not None else ""
                    t.setSpan(r + 1, 1, 1, 1)
                    t.setSpan(r, 1, 1, 1)
                    t.removeRow(r + 1)
                    for c_, tx in ((0, ma.group(1)), (1, v1), (2, v2)):
                        it = QtWidgets.QTableWidgetItem(tx)
                        it.setTextAlignment((QtCore.Qt.AlignLeft if c_ == 0 else QtCore.Qt.AlignCenter) | QtCore.Qt.AlignVCenter)
                        t.setItem(r, c_, it)
                    if r > 0 and t.item(r - 1, 0) is not None and t.item(r - 1, 0).text().startswith("任意誤差") and t.item(r - 1, 1) is None:
                        _head_row(t, r - 1, "正", "逆")
                    changed.append(t)
                r += 1
        tm = win.table_misc
        if tm.columnCount() == 3:
            r = 0
            while r < tm.rowCount() - 1:
                a = tm.item(r, 0); b = tm.item(r + 1, 0)
                if a is not None and b is not None and a.text() == "CW 最大" and b.text() == "CCW 最大" and r > 0 \
                        and tm.item(r - 1, 0) is not None and tm.item(r - 1, 0).text() == "再現性":
                    v1 = tm.item(r, 1).text() if tm.item(r, 1) is not None else ""
                    v2 = tm.item(r + 1, 1).text() if tm.item(r + 1, 1) is not None else ""
                    tm.setSpan(r + 1, 1, 1, 1)
                    tm.setSpan(r, 1, 1, 1)
                    tm.removeRow(r + 1)
                    for c_, tx in ((0, "全ブロック最大"), (1, v1), (2, v2)):
                        it = QtWidgets.QTableWidgetItem(tx)
                        it.setTextAlignment((QtCore.Qt.AlignLeft if c_ == 0 else QtCore.Qt.AlignRight) | QtCore.Qt.AlignVCenter)
                        tm.setItem(r, c_, it)
                    _head_row(tm, r - 1, "CW", "CCW")
                    changed.append(tm)
                r += 1
    except Exception:
        pass
    try:
        if _split_spec(win):
            changed.append(win.table_series)
            changed.append(win.table_spec)
    except Exception:
        pass
    for tt in set(changed):
        try:
            win._fit_table_height(tt)
        except Exception:
            pass


def _head_row(t, r, a, b):
    """題の行（全幅）を、題＋2つの見出しにする。"""
    old = t.item(r, 0)
    title = old.text() if old is not None else ""
    bg = old.background() if old is not None else None
    t.setSpan(r, 0, 1, 1)
    for c_, tx in ((0, title), (1, a), (2, b)):
        it = QtWidgets.QTableWidgetItem(tx)
        f = it.font(); f.setBold(True); it.setFont(f)
        it.setTextAlignment((QtCore.Qt.AlignLeft if c_ == 0 else QtCore.Qt.AlignCenter) | QtCore.Qt.AlignVCenter)
        if bg is not None:
            it.setBackground(bg)
        t.setItem(r, c_, it)


def _split_spec(win):
    """「型式の精度規格」の行（割出精度・再現精度・出典）を、単一・隣接の表のすぐ下の別の表へ上げる（下へ送らずに見える）。"""
    t = win.table_series
    if t.columnCount() != 3:
        return False
    start = None
    for r in range(t.rowCount()):
        it = t.item(r, 0)
        if it is not None and "型式の精度規格" in it.text():
            start = r
            break
    if start is None:
        return False
    sp = getattr(win, "table_spec", None)
    if sp is None:
        sp = QtWidgets.QTableWidget(0, 3)
        sp.horizontalHeader().setVisible(False)
        sp.verticalHeader().setVisible(False)
        sp.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        sp.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        sp.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        sp.setFocusPolicy(QtCore.Qt.NoFocus)
        sp.setWordWrap(True)
        sp.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        hh = sp.horizontalHeader()
        hh.setStretchLastSection(False)
        lay = win.right_col.layout()
        lay.insertWidget(lay.indexOf(win.table_series), sp, 0)
        win.table_spec = sp
    sp.clearSpans()
    n = t.rowCount() - start
    sp.setRowCount(n)
    for i in range(n):
        r = start + i
        for c in range(3):
            it = t.item(r, c)
            if it is not None:
                it = it.clone()
                if c == 0:
                    import re as _re
                    tx = _re.sub(r'（規格\s*([\d.]+)(["″])）', r' ≦\1\2', it.text()).replace("精度規格 ", "").replace("（型式の規格 ", "（規格").replace("（型式の規格", "（規格").replace("― 型式の精度規格 ―", "― 型式の精度規格 ―").replace("一 型式の精度\n規格 一", "― 型式の精度規格 ―")
                    it.setText(tx)
                sp.setItem(i, c, it)
        v1 = t.item(r, 1)
        if i == 0 or v1 is None or not v1.text().strip():
            if i == 0 and sp.item(0, 0) is not None:
                sp.item(0, 0).setText("― 型式の精度規格 ―")
            sp.setSpan(i, 0, 1, 3)
            sp.setRowHeight(i, 24)
        else:
            sc = t.columnSpan(r, 1)
            if sc > 1:
                sp.setSpan(i, 1, 1, min(sc, 2))
    t.clearSpans() if False else None
    for r in range(t.rowCount() - 1, start - 1, -1):
        t.setSpan(r, 0, 1, 1)
        t.setSpan(r, 1, 1, 1)
        t.removeRow(r)
    hh = sp.horizontalHeader()
    hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
    for c, w in ((1, 76), (2, 34)):
        hh.setSectionResizeMode(c, QtWidgets.QHeaderView.Fixed)
        sp.setColumnWidth(c, w)
    sp.setVisible(True)
    return True
