# -*- coding: utf-8 -*-
"""検査アプリ連動の小さな窓（2026-12-20 清水さん「邪魔にならない程度の」「ユーチューブとかでも他の画面みてる時、画面小さいのが出てるよね あんなイメージ」）。

YouTube の小さい画面のように、画面の右下に浮かぶ小さな窓（いつも手前・枠なし・ドラッグで動かせる）。
はじめてモードの画面を開いていても隠れない。連動の指令が来た時だけ出て、▲で1行にたためる。×で次の指令まで隠す。
測り直しの時だけ、不良内容（製品検査の一覧）のボタンが並ぶ。押すと検査アプリへ返す。
中身の決め方は link_state（Qt なし）。この部品は描くだけ。
"""
from PySide6 import QtCore, QtGui, QtWidgets

from .link_state import LinkState


class LinkPanel(QtWidgets.QFrame):
    picked = QtCore.Signal(int, str)       # (何回目の測り直し, 選んだ不良内容)
    ui_command = QtCore.Signal(str)        # "complete"（測定完了）/ "next"（次へ）: 製品検査で同じボタンを押したのと同じ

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
        row.addWidget(self.b_complete, 1)
        row.addWidget(self.b_next, 1)
        self.ui_row = QtWidgets.QWidget()
        self.ui_row.setLayout(row)
        lay.addWidget(self.ui_row)
        self.lbl_msg = QtWidgets.QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setStyleSheet("color:#92400e;")
        lay.addWidget(self.lbl_msg)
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
        self.adjustSize()
        if not self._placed:
            self._place_corner()
            self._placed = True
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
        self._drag = None
        super().mouseReleaseEvent(e)

    # --- 出来事（gui.py から呼ぶ） ---
    def on_prepare(self, cmd):
        self.state.prepare(cmd)
        self.refresh()
        self._show()

    def on_capturing(self, work_id):
        self.state.capturing(work_id)
        self.refresh()
        self._show()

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
        lines = st.inspection_lines()
        self.lbl_insp.setText("\n".join(lines))
        self.lbl_insp.setVisible(bool(lines) and not self._folded)
        has = st.insp is not None
        self.ui_row.setVisible(has and not self._folded)
        self.b_complete.setEnabled(has and bool((st.insp or {}).get("current")))
        self.b_next.setEnabled(has and bool((st.insp or {}).get("current")))
        msg = (st.insp or {}).get("lastMsg") or ""
        if msg:
            self.lbl_msg.setText(msg)
        self.lbl_msg.setVisible(bool(self.lbl_msg.text()) and not self._folded)
        asking = bool(st.ask)
        was = self.body.isVisible()
        self.body.setVisible(asking and not self._folded)
        if self.isVisible() and was != self.body.isVisible():
            br = self.frameGeometry().bottomRight()       # 右下の角を動かさずに大きさを変える
            self.adjustSize()
            self.move(br.x() - self.width() + 1, br.y() - self.height() + 1)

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
        cols = 3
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
