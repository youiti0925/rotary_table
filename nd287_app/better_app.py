"""測定の画面に「もっと良くする」機能をつなぐ所（2026-11-26）。

gui.py には「ボタン1つ」と attach() の1行だけを足し、中身はここと、機能ごとの新しいファイルに置く
（gui.py は他の作業と重なりやすいため）。ここは今ある画面の状態を**読むだけ**で、測定・保存・機械には触らない。

- 結果を読む（result_guide.py / result_guide_ui.py）: 1段目「データを見る」の「結果を読む」。
  測り終わって規格から外れた所があれば、そのボタンに「今やる所」の色を付ける（窓は勝手に開かない。
  自動で続けて測る流れを止めないため）。前に外れていた項目が今回入っていたら、開いたときに1回だけ
  「何をしましたか？」と聞いて記録帳に残す。
- 測っているあいだの実況と見張り（live_guide.py / live_guide_ui.py）: 右の列（精度の表が出る所）の上に、
  測っている間だけ札を出す。向き・何点目・あと何分・見張り（大きく動いた所／値が来ない）。
- 測る前の点検（precheck.py / precheck_ui.py）: 同じ右の列に、まだ測っていないときだけ出す札。
- 登録の育ち具合（growth.py / growth_ui.py）:「その他 ▾」→「登録の育ち具合…」。数えて見せるだけ。
"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from . import main_top, result_guide as RG


class Better(QtCore.QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.tracker = RG.Tracker()
        self.fixed = []          # 前に外れていて、今回入った項目（開いたとき1回だけ聞く）
        self.kinds = []          # 今回 外れた項目
        self._was = False
        from . import live_guide_ui
        self.live = live_guide_ui.LiveWatch(win)       # 測っているあいだの実況と見張り（右の列の上。読むだけ）
        from . import precheck_ui
        self.pre = precheck_ui.PreWatch(win)           # 測る前の点検（同じ場所。まだ測っていないときだけ）
        menu = win.b_tools.menu() if getattr(win, "b_tools", None) is not None else None
        if menu is not None:                           # 登録の育ち具合（数えて見せるだけ）
            more = getattr(win, "more_menu", None)         # 「その他 ▾」の「そのほか ▸」の中（古い物・試し用。2026-12-21 メニューの見直し）
            self.act_growth = QtGui.QAction("登録の状況…", menu)
            before = (getattr(win, "_menu_heads", {}) or {}).get("機械・プログラム")       # 「登録」の見出しの下（型式ごとの登録の次）に置く
            if before is not None:
                acts = menu.actions()
                i = acts.index(before)
                if i and acts[i - 1].isSeparator():
                    before = acts[i - 1]
                menu.insertAction(before, self.act_growth)
            else:
                menu.addAction(self.act_growth)
            self.act_growth.setToolTip("何が何件登録されていて、何が自動になっているか、次に何を登録すると楽になるかを表示します")
            self.act_growth.triggered.connect(self.open_growth)
            from . import practice
            if not practice.active():                  # 練習モード（本番を汚さない別の窓）を開く
                self.act_practice = (more if more is not None else menu).addAction("練習モードで開く…")
                self.act_practice.setToolTip("本番の設定・マスタ・測定データ・機械に触れない練習用の窓を、別に開きます")
                self.act_practice.triggered.connect(lambda _c=False: practice.launch(None))
        self._mark_practice()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.tick()

    def _mark_practice(self):
        """練習モードなら、窓の題名と下の帯に、はっきり出す。"""
        from . import practice
        if not practice.active():
            return
        w = self.win
        w.setWindowTitle("【練習モード】ND287 分割測定 — 本番の設定・データ・機械には触れません")
        lab = QtWidgets.QLabel("  練習モード（保存・登録は練習の場所へ。機械にはつなぎません）  ")
        lab.setStyleSheet("background:#FDE68A; color:#7C2D12; font-weight:bold; padding:2px 8px; border-radius:4px;")
        w.statusBar().insertPermanentWidget(0, lab)
        self.practice_label = lab

    # 1秒ごと。状態を読むだけ
    def tick(self):
        w = self.win
        try:
            self.live.tick()
        except Exception:
            self.live.panel.hide()
        try:
            self.pre.tick()
        except Exception:
            self.pre.panel.hide()
        b = getattr(w, "b_read", None)
        try:
            can = bool(w.has_view_data()) and getattr(w, "view_kind", "") != "repeat"
        except Exception:
            can = False
        if b is not None:
            b.setEnabled(can)
        measured = bool(getattr(w, "_flow_measured", False)) and can
        if measured and not self._was:
            self.on_finished()
        elif not measured and self._was:
            self.kinds = []
            self._mark()
        self._was = measured

    def on_finished(self):
        """測り終わった直後に1回。外れた項目を覚え、前に外れていて今回入った項目を見つける。"""
        from . import result_guide_ui as U
        w = self.win
        try:
            _devs, _lessons, _ng, kinds = U.host_state(w)
        except Exception:
            kinds = []
        self.kinds = list(kinds)
        fixed = self.tracker.observe(w.e_machine.text(), kinds)
        if fixed:
            self.fixed = fixed
        self._mark()

    def _mark(self):
        b = getattr(self.win, "b_read", None)
        if b is None:
            return
        on = bool(self.kinds or self.fixed)
        if bool(b.property("now")) != on:
            main_top.set_now(b, on)
        if self.fixed:
            tip = "前に規格を超えていた項目が、今回は規格内になりました。何をしたかを残せます（次に測る人に表示されます）"
        elif self.kinds:
            tip = "規格を超えた項目があります。どこが・どれだけ・次に何をするかを見られます"
        else:
            tip = "いまの結果を、この結果のグラフで説明します（精度・単一誤差・隣接誤差・傾き）。いつもの値とも比べます"
        b.setToolTip(tip)

    def open_result(self):
        from . import result_guide_ui as U
        fixed, self.fixed = self.fixed, []
        dlg = U.open_result_guide(self.win, fixed)
        self._mark()
        return dlg


    def open_growth(self):
        from . import growth_ui
        return growth_ui.open_growth(self.win)


def attach(win):
    """MainWindow の最後で1回呼ぶ。"""
    win.better = Better(win)
    return win.better


def open_result(win):
    b = getattr(win, "better", None)
    if b is not None:
        return b.open_result()
    from . import result_guide_ui as U
    return U.open_result_guide(win)
