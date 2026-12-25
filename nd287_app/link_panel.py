# -*- coding: utf-8 -*-
"""検査アプリ連動の小さな窓（2026-12-20 清水さん「邪魔にならない程度の」「ユーチューブとかでも他の画面みてる時、画面小さいのが出てるよね あんなイメージ」）。

YouTube の小さい画面のように、画面の右下に浮かぶ小さな窓（いつも手前・枠なし・ドラッグで動かせる）。
はじめてモードの画面を開いていても隠れない。連動の指令が来た時だけ出て、▲で1行にたためる。×で次の指令まで隠す。
測り直しの時だけ、不良内容（製品検査の一覧）のボタンが並ぶ。押すと検査アプリへ返す。
中身の決め方は link_state（Qt なし）。この部品は描くだけ。
"""
from PySide6 import QtCore, QtGui, QtWidgets

from .link_state import LinkState, STAGE_LABEL


class LinkPanel(QtWidgets.QFrame):
    picked = QtCore.Signal(int, str)       # (何回目の測り直し, 選んだ不良内容)
    ui_command = QtCore.Signal(str)        # "complete"（測定完了）/ "next"（次へ）: 製品検査で同じボタンを押したのと同じ
    align = QtCore.Signal(str)             # "product"（製品検査をこちらに合わせる）/ "here"（こちらを製品検査に合わせる）
    stale_answer = QtCore.Signal(object, bool)   # (アプリを開く前に来た指令, 動かすか)
    abort_req = QtCore.Signal()            # 「測定中止」（通常画面の中止と同じ）

    def __init__(self, parent=None, now=None):
        super().__init__(parent, QtCore.Qt.Tool | QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)   # 出ても測定の画面から手前の操作を奪わない
        self._drag = None
        self._placed = False
        self.state = LinkState(now=now) if now else LinkState()
        self.setObjectName("linkPanel")
        self.setWindowTitle("検査アプリ連動")
        self.setStyleSheet("#linkPanel{background:#eff6ff;border:1px solid #93c5fd;border-radius:6px;}"
                           "#linkPanel QPushButton[reason='1']{padding:4px 10px;}"
                           "#linkPanel QPushButton[sug='1']{background:#fef3c7;border:1px solid #f59e0b;font-weight:bold;}")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 4)
        lay.setSpacing(2)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(8)
        self.lbl_head = QtWidgets.QLabel("")
        self.lbl_head.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        f = self.lbl_head.font(); f.setBold(True); self.lbl_head.setFont(f)
        self.lbl_status = QtWidgets.QLabel("")
        self.b_fold = QtWidgets.QToolButton()
        self.b_fold.setText("▲ たたむ")
        self.b_fold.setToolTip("検査アプリ連動の帯を1行にたたむ／ひらく")
        self.b_fold.clicked.connect(self.toggle_fold)
        self.b_close = QtWidgets.QToolButton()
        self.b_close.setText("×")
        self.b_close.setToolTip("次の指令が来るまで隠す")
        self.b_close.clicked.connect(self.hide)
        top.addWidget(self.lbl_head, 1)
        top.addWidget(self.b_fold, 0)
        top.addWidget(self.b_close, 0)
        lay.addLayout(top)
        lay.addWidget(self.lbl_status)          # 2行目: 今の段と経過（横に長くしない＝小さい窓のまま）
        # 製品検査の今の作業・次の作業と、測定完了・次へ（2026-12-20 清水さん「測定完了ボタンとか次ボタンとかの次作業とか出しておかないとだめだろ」）
        self.lbl_insp = QtWidgets.QLabel("")
        self.lbl_insp.setWordWrap(True)
        lay.addWidget(self.lbl_insp)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.b_complete = QtWidgets.QPushButton("測定完了")
        self.b_complete.setToolTip("製品検査の今の作業を完了にします（製品検査の画面で完了を押したのと同じ）")
        self.b_next = QtWidgets.QPushButton("次へ ▶")
        self.b_next.setToolTip("今の作業を完了にして、次の作業を始めます（製品検査の音声の「次」と同じ決まり）")
        for b in (self.b_complete, self.b_next):
            f2 = b.font(); f2.setBold(True); b.setFont(f2)
            b.setMinimumHeight(32)
        self.b_complete.clicked.connect(lambda: self._ui("complete"))
        self.b_next.clicked.connect(lambda: self._ui("next"))
        # 測っている間だけ出す「測定中止」（2026-12-20 清水さん「測定失敗して最初からだったらどうする？」→「修正作業で残す」）
        self.b_abort = QtWidgets.QPushButton("⏹ 測定中止")
        self.b_abort.setToolTip("取込を中止します（通常画面の中止と同じ。測った値は消えます）。製品検査では、やり直しを修正作業として残します")
        f3 = self.b_abort.font(); f3.setBold(True); self.b_abort.setFont(f3)
        self.b_abort.setMinimumHeight(32)
        self.b_abort.setStyleSheet("QPushButton{background:#fee2e2;border:1px solid #f87171;color:#991b1b;}")
        self.b_abort.clicked.connect(self._abort_clicked)
        row.addWidget(self.b_complete, 1)
        row.addWidget(self.b_next, 1)
        row.addWidget(self.b_abort, 1)
        self.ui_row = QtWidgets.QWidget()
        self.ui_row.setLayout(row)
        lay.addWidget(self.ui_row)
        self.lbl_msg = QtWidgets.QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setStyleSheet("color:#92400e;")
        lay.addWidget(self.lbl_msg)
        # 製品検査とこの PC の段が食い違った時だけ出す行（2026-12-20 片方だけ進んだ時に揃え直す）
        self.mis_box = QtWidgets.QWidget()
        ml = QtWidgets.QVBoxLayout(self.mis_box)
        ml.setContentsMargins(0, 2, 0, 0)
        ml.setSpacing(3)
        self.lbl_mis = QtWidgets.QLabel("")
        self.lbl_mis.setWordWrap(True)
        self.lbl_mis.setStyleSheet("color:#9a3412;font-weight:bold;")
        ml.addWidget(self.lbl_mis)
        mrow = QtWidgets.QHBoxLayout()
        mrow.setSpacing(6)
        self.b_align_product = QtWidgets.QPushButton("製品検査をこちらに合わせる")
        self.b_align_product.clicked.connect(lambda: self.align.emit("product"))
        self.b_align_here = QtWidgets.QPushButton("こちらを製品検査に合わせる")
        self.b_align_here.clicked.connect(lambda: self.align.emit("here"))
        mrow.addWidget(self.b_align_product, 1)
        mrow.addWidget(self.b_align_here, 1)
        ml.addLayout(mrow)
        lay.addWidget(self.mis_box)
        self.mis_box.hide()
        # アプリを開く前に来た指令（準備・測定開始）。古いまま機械を動かさないよう、人に聞く
        self.stale_box = QtWidgets.QWidget()
        self.stale_lay = QtWidgets.QVBoxLayout(self.stale_box)
        self.stale_lay.setContentsMargins(0, 2, 0, 0)
        self.stale_lay.setSpacing(3)
        lay.addWidget(self.stale_box)
        self.stale_box.hide()
        self._stale = []
        self.body = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(2)
        self.lbl_ask = QtWidgets.QLabel("")
        self.lbl_ask.setWordWrap(True)
        bl.addWidget(self.lbl_ask)
        self.reason_box = QtWidgets.QWidget()
        self.reason_grid = QtWidgets.QGridLayout(self.reason_box)
        self.reason_grid.setContentsMargins(0, 0, 0, 0)
        self.reason_grid.setHorizontalSpacing(4)
        self.reason_grid.setVerticalSpacing(4)
        bl.addWidget(self.reason_box)
        lay.addWidget(self.body)
        self._folded = False
        self.body.hide()
        self.hide()
        self._tick = QtCore.QTimer(self)
        self._tick.timeout.connect(self.refresh)
        self._tick.start(1000)

    FLAGS = QtCore.Qt.Tool | QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.FramelessWindowHint

    def reparent(self, parent):
        """親を替える（はじめてモードを開いている間はその子にして、押せるようにする）。場所と見え方はそのまま。"""
        vis = self.isVisible()
        pos = self.pos()
        self.setParent(parent, self.FLAGS)        # setParent は窓の種類を消すので、同じ種類を渡し直す
        self.move(pos)
        if vis:
            self.show()
            self.raise_()

    # --- 置き場所とドラッグ ---
    def _show(self):
        if not self.isVisible():
            self.show()
        if not self._placed:
            self.adjustSize()
            self._place_corner()
            self._placed = True
        else:
            self._fit()
        self.raise_()

    def _place_corner(self):
        """右下に置く（親の窓がある画面の、タスクバーを除いた所）。"""
        par = self.parentWidget()
        scr = (par.screen() if par is not None else None) or QtGui.QGuiApplication.primaryScreen()
        if scr is None:
            return
        g = scr.availableGeometry()
        self.move(g.right() - self.width() - 16, g.bottom() - self.height() - 16)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & QtCore.Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self.move(*self._clamped(self.x(), self.y()))   # ドラッグで画面の外へ出しきらない
        self._drag = None
        super().mouseReleaseEvent(e)

    # --- 出来事（gui.py から呼ぶ） ---
    def on_prepare(self, cmd):
        self.state.prepare(cmd)
        self.refresh()
        self._show()

    def on_capturing(self, work_id, cmd=None):
        self.state.capturing(work_id, cmd)
        self.refresh()
        self._show()

    def on_product_stage(self, cmd):
        """製品検査で段の工程が始まった（制御装置用意・治具設置・結果確認など）。"""
        self.state.set_product_stage(cmd)
        self.refresh()
        self._show()

    def on_local_stage(self, stage):
        self.state.set_own_stage(stage)
        self.refresh()

    def on_product_remeasure(self, work_id, rnd):
        self.state.product_remeasure(work_id, rnd)
        self.refresh()
        self._show()

    def _abort_clicked(self):
        if QtWidgets.QMessageBox.question(self, "測定中止", "取込を中止しますか？\n測った値は消えます。製品検査では、やり直しを修正作業として残します。",
                                          QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes:
            self.abort_req.emit()

    def on_abort(self, rnd, options):
        if not self.state.work_id:
            return
        self.state.abort(rnd, options)
        self._build_reasons()
        if self._folded:
            self.toggle_fold()
        self.refresh()
        self._show()

    def set_options(self, options):
        self._options = list(options or [])

    def on_stale(self, command):
        """アプリを開く前に来た指令を並べる。押すまで何もしない。"""
        self._stale.append(command)
        self._build_stale()
        self.refresh()
        self._show()

    def _build_stale(self):
        while self.stale_lay.count():
            it = self.stale_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
            elif it.layout() is not None:
                lw = it.layout()
                while lw.count():
                    x = lw.takeAt(0).widget()
                    if x is not None:
                        x.deleteLater()
        for c in self._stale:
            what = "準備" if c.get("type") == "prepare" else ("測り直し" if c.get("remeasure") else "測定開始")
            who = "・".join(x for x in (str(c.get("lotLabel") or ""), str(c.get("machine") or ""), str(c.get("stepTitle") or "")) if x)
            lbl = QtWidgets.QLabel(f"アプリを開く前に来た指令: {what}（{who or c.get('workId') or ''}）")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color:#7c2d12;")
            self.stale_lay.addWidget(lbl)
            row = QtWidgets.QHBoxLayout()
            b_run = QtWidgets.QPushButton("今うごかす" if c.get("type") == "start_capture" else "今入れる")
            b_run.clicked.connect(lambda _=False, cc=c: self._stale_pick(cc, True))
            b_skip = QtWidgets.QPushButton("うごかさない")
            b_skip.clicked.connect(lambda _=False, cc=c: self._stale_pick(cc, False))
            row.addWidget(b_run, 1)
            row.addWidget(b_skip, 1)
            self.stale_lay.addLayout(row)
        self.stale_box.setVisible(bool(self._stale))

    def drop_stale(self, command):
        self._stale = [c for c in self._stale if c is not command]
        self._build_stale()
        self.refresh()

    def show_msg(self, text):
        self.lbl_msg.setText(str(text or ""))
        self.refresh()
        self._show()

    def _stale_pick(self, command, run):
        self._stale = [c for c in self._stale if c is not command]
        self._build_stale()
        self.refresh()
        self.stale_answer.emit(command, run)

    def on_done(self, judgement, rnd=0):
        if not self.state.work_id:
            return
        self.state.done(judgement, rnd)
        self.refresh()

    def on_inspection(self, doc):
        """製品検査の今の作業・次の作業（gui.py が rotaryStatus を読んで渡す）。"""
        if not self.state.work_id:
            return
        before = self.state.insp
        self.state.set_inspection(doc)
        if self.state.reason_wait(getattr(self, "_options", [])):
            self._build_reasons()          # 製品検査で理由が空の回: ここでも選べるように出す
            if self._folded:
                self.toggle_fold()
            self.refresh()
            self._show()
            return
        if self.state.insp != before:
            self.refresh()

    def _ui(self, action):
        self.lbl_msg.setText("製品検査へ送りました…")
        self.ui_command.emit(action)

    def on_remeasure(self, rnd, kind, options):
        if not self.state.work_id:
            return
        self.state.remeasure(rnd, kind, options)
        self._build_reasons()
        if self._folded:
            self.toggle_fold()          # 選ぶ時はひらく
        self.refresh()
        self._show()

    # --- 描く ---
    def toggle_fold(self):
        self._folded = not self._folded
        self.b_fold.setText("▼ ひらく" if self._folded else "▲ たたむ")
        self.refresh()

    def refresh(self):
        st = self.state
        self.lbl_head.setText(st.headline())
        self.lbl_status.setText(st.status())
        # 1行の見出し・経過は、字が大きくても長い台・工程名でも右が切れない幅を取る（2026-12-24 字12で「…制御装置用意」が切れた）。
        # 折り返しにすると窓が細くなって他の行と重なったので、1行のまま幅を確保する（画面からはみ出す分は _clamped が戻す）。
        r = self._screen_rect()
        cap = max(200, (r.width() - 60) if r is not None else 900)
        for lb in (self.lbl_head, self.lbl_status):
            lb.setMinimumWidth(min(cap, lb.fontMetrics().horizontalAdvance(lb.text()) + 24) if lb.text() else 0)
        lines = st.inspection_lines()
        self.lbl_insp.setText("\n".join(lines))
        self.lbl_insp.setVisible(bool(lines) and not self._folded)
        has = st.insp is not None
        measuring = st.phase == "測定中"
        self.ui_row.setVisible((has or measuring) and not self._folded)
        self.b_abort.setVisible(measuring)
        self.b_complete.setVisible(has)
        self.b_next.setVisible(has)
        ok = st.ui_allowed()
        self.b_complete.setEnabled(ok)
        self.b_next.setEnabled(ok)
        tip = "" if ok or not has else "測っている間は押せません。測り終わってから押してください"
        self.b_complete.setToolTip(tip or "製品検査の今の作業を完了にします（製品検査の画面で完了を押したのと同じ）")
        self.b_next.setToolTip(tip or "今の作業を完了にして、次の作業を始めます（製品検査の音声の「次」と同じ決まり）")
        msg = (st.insp or {}).get("lastMsg") or ""
        if msg:
            self.lbl_msg.setText(msg)
        self.lbl_msg.setVisible(bool(self.lbl_msg.text()) and not self._folded)
        mis = st.mismatch()
        if mis:
            self.lbl_mis.setText(f"段がずれています: 製品検査は「{STAGE_LABEL.get(mis[0], mis[0])}」、こちらは「{STAGE_LABEL.get(mis[1], mis[1])}」")
            self.b_align_here.setVisible(bool(self._has_easy()))
        self.mis_box.setVisible(bool(mis) and not self._folded)
        self.stale_box.setVisible(bool(self._stale) and not self._folded)
        asking = bool(st.ask)
        self.body.setVisible(asking and not self._folded)
        if self.isVisible():
            self._fit()

    def _has_easy(self):
        par = self.parentWidget()
        return par is not None and par.__class__.__name__ == "EasyModeDialog"

    def _screen_rect(self):
        scr = self.screen() or QtGui.QGuiApplication.primaryScreen()
        return scr.availableGeometry() if scr is not None else None

    def _fit(self):
        """中身に合わせて大きさを直し（たたむと小さく）、右下の角を保ったまま画面の中に収める。
        2026-12-20 家PCの試し: 測り直しのボタンが増えると窓が画面の下にはみ出し、不良内容を選べなかった。"""
        br = self.frameGeometry().bottomRight()
        self.setMinimumSize(0, 0)
        self.resize(self.sizeHint())
        self.adjustSize()
        x, y = br.x() - self.width() + 1, br.y() - self.height() + 1
        self.move(*self._clamped(x, y))

    def resizeEvent(self, e):
        """中身があとから伸び縮みした時も、画面の外へ出さない（下の辺を画面の中に戻す）。"""
        super().resizeEvent(e)
        if self.isVisible() and self._drag is None:
            nx, ny = self._clamped(self.x(), self.y())
            if (nx, ny) != (self.x(), self.y()):
                self.move(nx, ny)

    def _clamped(self, x, y):
        g = self._screen_rect()
        if g is None:
            return x, y
        x = max(g.left(), min(x, g.right() - self.width() + 1))
        y = max(g.top(), min(y, g.bottom() - self.height() + 1))
        return x, y

    def _clear_reasons(self):
        while self.reason_grid.count():
            it = self.reason_grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _build_reasons(self):
        self._clear_reasons()
        ask = self.state.ask or {}
        opts = ask.get("options") or []
        self.lbl_ask.setVisible(not opts)       # 一覧が出る時は2行目の「えらんでください」で足りる
        if opts:
            self.lbl_ask.setText("")
        else:
            self.lbl_ask.setText("製品検査の不良内容の一覧を読めませんでした。製品検査の画面でえらんでください。")
        g = self._screen_rect()
        cols = 3 if (g is None or g.width() >= 900) else 2
        for i, o in enumerate(opts):
            b = QtWidgets.QPushButton(o + ("（おすすめ）" if o == ask.get("suggested") else ""))
            b.setProperty("reason", "1")
            b.setProperty("sug", "1" if o == ask.get("suggested") else "0")
            b.clicked.connect(lambda _=False, r=o: self._pick(r))
            self.reason_grid.addWidget(b, i // cols, i % cols)
        later = QtWidgets.QPushButton("あとで（製品検査でえらぶ）")
        later.clicked.connect(self._later)
        n = len(opts)
        self.reason_grid.addWidget(later, n // cols + (1 if n % cols else 0), 0, 1, cols)

    def _pick(self, reason):
        res = self.state.pick(reason)
        self._clear_reasons()
        self.refresh()
        if res:
            self.picked.emit(res[0], res[1])

    def _later(self):
        self.state.later()
        self._clear_reasons()
        self.refresh()
