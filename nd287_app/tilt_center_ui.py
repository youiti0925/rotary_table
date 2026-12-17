# -*- coding: utf-8 -*-
"""一般精度: 傾斜分割の結果から、センタハイト用に ±90° へ送る量とプログラムを出し、
機械へ送って、PCのボタンで1つずつ動かす窓（計算は tilt_center、動かす所は tilt_center_run）"""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from . import fanuc, focas_backup, focas_client, tilt_center, tilt_center_run
from .ks_format import doc_to_data, load_ks

AXES = ["", "X", "Y", "Z", "A", "B", "C", "U", "V", "W"]
RED = "color:#b91c1c; font-weight:bold;"


class _Worker(QtCore.QThread):
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    say = QtCore.Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            self.done.emit(self._fn(self.say.emit))
        except Exception as e:  # noqa: BLE001 - 理由を画面に出す
            self.failed.emit(str(getattr(e, "message", "") or e))


class TiltCenterDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, data=None, axis="", settings=None, client_factory=None):
        super().__init__(parent)
        self.setWindowTitle("一般精度: ±90°へ送る（センタハイト用）")
        from .gui import fit_to_screen              # 画面に収まる大きさで開く（150%表示の 1280x672 でも切れない）
        fit_to_screen(self, 900, 700)
        self.data = data
        self.settings = settings if settings is not None else {}
        self._client_factory = client_factory
        self.client = None
        self.runner = None
        self._worker = None
        self._minus90 = "cw"
        self._backup_info, self._cnc_id = None, ""
        self._next = 0
        self.start_dir = str(self.settings.get("bs_save_root", "") or "")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QtWidgets.QFrame.NoFrame)
        outer.addWidget(sc)
        inner = QtWidgets.QWidget()
        sc.setWidget(inner)
        lay = QtWidgets.QVBoxLayout(inner)
        lay.addWidget(self._label(
            "傾斜分割の結果から、+90°/-90°にきれいに止まる送り量を出します。基準は「0°をCW（角度が増える向き）で"
            "寄せた所」です。バックラッシが乗るので、使う偏差は全部CWの値です。"))
        row = QtWidgets.QHBoxLayout()
        self.b_open = QtWidgets.QPushButton("保存した結果(.KS)を選ぶ…")
        self.b_open.clicked.connect(self._open)
        row.addWidget(self.b_open)
        self.b_now = QtWidgets.QPushButton("今の測定結果を使う")
        self.b_now.setEnabled(bool(data))
        self.b_now.clicked.connect(self._use_now)
        row.addWidget(self.b_now)
        row.addStretch(1)
        lay.addLayout(row)
        self.lbl = QtWidgets.QLabel("結果: 今の測定結果" if data else "結果が選ばれていません")
        lay.addWidget(self.lbl)

        form = QtWidgets.QHBoxLayout()
        form.addWidget(QtWidgets.QLabel("傾斜の軸"))
        self.cmb_axis = QtWidgets.QComboBox()
        self.cmb_axis.addItems(AXES)
        i = self.cmb_axis.findText(str(axis or "").upper())
        self.cmb_axis.setCurrentIndex(max(i, 0))
        self.cmb_axis.currentIndexChanged.connect(self._refresh)
        form.addWidget(self.cmb_axis)
        form.addWidget(QtWidgets.QLabel("行き過ぎる量(°)"))
        self.sp_over = QtWidgets.QDoubleSpinBox()
        self.sp_over.setRange(1.0, 30.0)
        self.sp_over.setValue(10.0)
        self.sp_over.valueChanged.connect(self._refresh)
        form.addWidget(self.sp_over)
        form.addWidget(QtWidgets.QLabel("プログラム番号 O"))
        self.sp_no = QtWidgets.QSpinBox()
        self.sp_no.setRange(1, 7999)
        self.sp_no.setValue(90)
        self.sp_no.valueChanged.connect(self._refresh)
        form.addWidget(self.sp_no)
        form.addStretch(1)
        lay.addLayout(form)
        self.lbl_axis = self._label("")
        lay.addWidget(self.lbl_axis)
        self.lbl_warn = self._label("")
        lay.addWidget(self.lbl_warn)
        self.b_ccw = QtWidgets.QPushButton("-90°を、-80°からCCWで寄せる形に切り替える")
        self.b_ccw.setCheckable(True)
        self.b_ccw.setToolTip("既定は「-100°まで行ってCWで寄せる」。測定した範囲が足りないときなどに、人が選びます")
        self.b_ccw.toggled.connect(self._ccw_toggled)
        lay.addWidget(self.b_ccw)

        self.tbl = QtWidgets.QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(
            ["動き", "0°からの量", "前の位置からの送り量", "止まって測る", "メモ"])
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.tbl, 3)
        self.txt = QtWidgets.QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.txt.setMaximumHeight(130)
        lay.addWidget(self.txt, 1)
        lay.addWidget(self._label(
            "分割測定のときと同じ状態（測定機・面板などを付けたまま）で使ってください。"
            "重さのかかり方が変わると、90°付近の止まり方が変わることがあります。"))
        bt = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("プログラムをコピー")
        b.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(self.txt.toPlainText()))
        bt.addWidget(b)
        b = QtWidgets.QPushButton("プログラムをファイルに保存…")
        b.clicked.connect(self._save)
        bt.addWidget(b)
        bt.addStretch(1)
        lay.addLayout(bt)

        box = QtWidgets.QGroupBox("機械へ送って、PCのボタンで1つずつ動かす")
        bl = QtWidgets.QVBoxLayout(box)
        r1 = QtWidgets.QHBoxLayout()
        r1.addWidget(QtWidgets.QLabel("機械のIP"))
        self.e_host = QtWidgets.QLineEdit(str(self.settings.get("focas_host", "192.168.1.1")))
        r1.addWidget(self.e_host, 1)
        self.b_connect = QtWidgets.QPushButton("つなぐ")
        self.b_connect.clicked.connect(self._connect)
        r1.addWidget(self.b_connect)
        self.b_send = QtWidgets.QPushButton("機械へ送る…")
        self.b_send.setToolTip("今ある測定プログラムの送り方と同じ確かめ（同じ番号・運転中・アラーム・読み戻し）を通ります")
        self.b_send.clicked.connect(self._send)
        r1.addWidget(self.b_send)
        bl.addLayout(r1)
        bl.addWidget(self._label(
            "［つなぐ］を押すと、機械へ何かする前に控え（パラメータ全部・プログラム・PMCのタイマ/キープリレー/カウンタ/データ表）を自動で取ります。控えが取れなければ、送らず・動かしません。\n"
            "ラダー（PMCのプログラム）本体はこのアプリでは取れません。機械の画面で SYSTEM → PMC → I/O からメモリカード／USBに出して控えてください。\n"
            "送ったら、制御装置でやること: ①モードを MEM（メモリ）にする ②プログラム番号を選ぶ（上のO番号）"
            "③早送りを25%にする ④傾斜の軸が当たらないか確かめる。"
            "あとは下のボタンを1つずつ。起動ボタンは SwitchBot が押します（未設定のときは人が押します）。"))
        self.lbl_axis_warn = self._label("傾斜の軸を動かします。回転の軸と取り違えないでください。")
        self.lbl_axis_warn.setStyleSheet(RED)
        bl.addWidget(self.lbl_axis_warn)
        rm = QtWidgets.QHBoxLayout()
        rm.addWidget(QtWidgets.QLabel("起動のしかた"))
        self.cmb_method = QtWidgets.QComboBox()
        self.cmb_method.addItem("SwitchBot で起動ボタンを押す", "bot")
        self.cmb_method.addItem("FOCAS で起動の信号(ST)を出す（実機未確認）", "focas")
        self.cmb_method.addItem("人が起動ボタンを押す", "manual")
        self.cmb_method.setToolTip("SwitchBot が未設定・押せないときは、自動で「人が押す」に落ちます。"
                                   "FOCAS はラダーが信号を上書きする機械では効かないことがあります（そのときも人が押す形に落ちます）")
        self.cmb_method.currentIndexChanged.connect(self._method_changed)
        rm.addWidget(self.cmb_method, 1)
        bl.addLayout(rm)
        r2 = QtWidgets.QHBoxLayout()
        self.step_btns = []
        for n, name in enumerate(tilt_center_run.STEP_LABELS):
            b = QtWidgets.QPushButton(f"［{name}］")
            b.clicked.connect(lambda _=False, k=n: self._press_step(k))
            r2.addWidget(b)
            self.step_btns.append(b)
        bl.addLayout(r2)
        self.lbl_run = self._label("機械につながっていません")
        bl.addWidget(self.lbl_run)
        lay.addWidget(box)
        b = QtWidgets.QPushButton("閉じる")
        b.clicked.connect(self.accept)
        lay.addWidget(b, 0, QtCore.Qt.AlignRight)
        self._refresh()

    @staticmethod
    def _label(text):
        w = QtWidgets.QLabel(text)
        w.setWordWrap(True)
        return w

    # --- 結果を選ぶ ---
    def _open(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "傾斜分割の結果(.KS)を選ぶ", self.start_dir, "傾斜分割 (*.KS *.ks)")
        if not path:
            return
        try:
            self.data = doc_to_data(load_ks(path))
        except Exception as e:  # noqa: BLE001
            self.lbl.setText(f"⚠ 読めませんでした: {e}")
            return
        self.lbl.setText(f"結果: {os.path.basename(path)}")
        self._refresh()

    def _use_now(self):
        self.lbl.setText("結果: 今の測定結果")
        self._refresh()

    def _ccw_toggled(self, on):
        self._minus90 = "ccw" if on else "cw"
        self._refresh()

    # --- 計算・表示 ---
    def _axis(self):
        return self.cmb_axis.currentText().strip()

    def _program_no_problem(self):
        main_no = int(self.settings.get("fanuc_main_number", 100))
        if self.sp_no.value() == main_no:
            return f"O{main_no:04d} は測定プログラムの番号です。別の番号にしてください"
        return ""

    def _program(self):
        if not self.data or self._program_no_problem():
            return ""
        return tilt_center.build_program(
            self.data, axis=self._axis(), number=self.sp_no.value(),
            overshoot=self.sp_over.value(), minus90=self._minus90)

    def _refresh(self, *_):
        self.tbl.setRowCount(0)
        self.txt.setPlainText("")
        self.lbl_warn.setText("")
        self.lbl_axis.setText("")
        if not self.data:
            self._update_buttons()
            return
        over = self.sp_over.value()
        pl = tilt_center.plan(self.data, overshoot=over, minus90=self._minus90)
        warn = []
        if pl["error"]:
            warn.append(pl["error"])
        else:
            if pl["zero_interp"]:
                warn.append("0° は補間です（測定点の間です。ウォームのむらのぶん、ずれることがあります）")
            for a, p in pl["points"].items():
                if a != 0.0 and p["interp"]:
                    warn.append(f"{a:+.0f}° は補間です（測定点の間です。ウォームのむらのぶん、ずれることがあります）")
            if self._minus90 == "cw":
                warn.append(f"-{90 + over:g}° まで動きます。当たらないか・ソフトリミットを確かめてください")
                if pl["outside"]:
                    warn.append("⚠ -%g° は測定した範囲の外まで動きます（偏差は -90° の点のものを使います）。"
                                "気になるときは上のボタンで CCW の形に切り替えてください（自動では切り替えません）" % (90 + over))
        self.lbl_warn.setText("\n".join(warn))
        self.lbl_warn.setStyleSheet(RED if (pl["error"] or pl["outside"]) else "")
        if not self._axis():
            self.lbl_axis.setText("傾斜の軸が決まっていません。軸を選ぶまでプログラムは出しません。")
            self.lbl_axis.setStyleSheet(RED)
        else:
            self.lbl_axis.setText(f"傾斜の軸: {self._axis()}（2軸の製品は、回転の軸と取り違えないでください）")
            self.lbl_axis.setStyleSheet("")
        self.tbl.setRowCount(len(pl["moves"]))
        for i, m in enumerate(pl["moves"]):
            cells = [m["label"], f'{m["pos"]:.4f}°', f'{m["step"]:+.4f}°',
                     "○" if m["stop"] else "", m["note"]]
            for j, t in enumerate(cells):
                self.tbl.setItem(i, j, QtWidgets.QTableWidgetItem(t))
        prob = self._program_no_problem()
        prog = self._program()
        self.txt.setPlainText(prog or (prob or ("（軸を選ぶと出ます）" if not pl["error"] else "")))
        self._update_buttons()

    def _save(self):
        text = self._program()
        if not text.strip():
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "プログラムを保存", f"O{self.sp_no.value():04d}.txt", "NCプログラム (*.txt *.nc *.NC)")
        if path:
            with open(path, "wb") as f:
                f.write(fanuc.nc_bytes(text))

    # --- 機械へ送る・動かす ---
    def _update_buttons(self):
        have = bool(self._program())
        self.b_send.setEnabled(have)
        for n, b in enumerate(self.step_btns):
            b.setEnabled(have and self.runner is not None and n == self._next and self._worker is None)
        self.b_connect.setEnabled(self._worker is None)

    def _ensure_client(self):
        if self.client is None:
            f = self._client_factory or (lambda st: focas_client.make_client(st))
            self.client = f(self.settings)
        return self.client

    def _connect(self):
        host = self.e_host.text().strip()
        if not host:
            return
        client = self._ensure_client()
        port = int(self.settings.get("focas_port", 8193))
        timeout = focas_client.connect_timeout(self.settings)
        families = dict(self.settings.get("focas_families") or {})

        settings = self.settings

        def work(say):
            say("つないでいます…")
            client.call("connect", {"host": host, "port": port, "timeout": timeout,
                                    "families": families})
            ident = client.call("identify")
            say("控えを取っています…（機械は読むだけです。パラメータ全部とプログラム。少し時間がかかります）")
            root = focas_backup.resolve_root(settings)
            res = focas_backup.take_backup(
                client, root, settings, purpose="センタハイト前", host=host, port=port,
                progress=lambda d, t, note: say(f"控えを取っています… {d}/{t} {note}"))
            return (tilt_center_run.read_state(client), ident, res)

        def ok(out):
            st, ident, res = out
            self._worker = None
            self._backup_info = dict(res.info or {}, complete=bool(res.complete))
            self._cnc_id = (ident or {}).get("cnc_id") or ""
            if not res.complete:
                self.runner = None
                self.lbl_run.setText("控えが不完全なので、動かしません: " + "・".join(res.problems[:4]))
                self.lbl_run.setStyleSheet(RED)
                self._update_buttons()
                return
            self.runner = tilt_center_run.Runner(
                client, self.settings, method=self._method(),
                backup_info=self._backup_info, cnc_id=self._cnc_id)
            self._next = 0
            bad = tilt_center_run.problems(st)
            self.lbl_run.setText(f"つながりました。控えを取りました（{res.folder}）。"
                                 + ("（" + "・".join(bad) + "）" if bad else "押せます"))
            self.lbl_run.setStyleSheet("")
            self._update_buttons()

        self._start(work, ok)

    def _send(self):
        from .gui import FocasProgramSendDialog
        text = self._program()
        if not text:
            return
        if tilt_center_run.backup_problem(self._backup_info, self._cnc_id):
            QtWidgets.QMessageBox.warning(
                self, "機械へ送る", "先に［つなぐ］を押してください。つなぐと、機械へ何かする前に控え"
                "（パラメータ全部とプログラム）を自動で取ります。控えが取れていないので、送りません。")
            return
        eob = fanuc.DEFAULT_EOB
        FocasProgramSendDialog(self, self.settings, fanuc.nc_bytes(text, eob), eob,
                               machine="", auto=True).exec()

    def _method(self):
        return self.cmb_method.currentData() or "bot"

    def _method_changed(self, *_):
        self._focas_ok = False                      # 選び直したら、FOCAS の許可は取り直す
        if self.runner is not None:
            self.runner.method = self._method()

    def _confirm_focas(self):
        """FOCAS で ST を書く前に、人の許可を取る（実機でまだ試していないため、押すたびではなく最初の1回）。"""
        if self._method() != "focas" or getattr(self, "_focas_ok", False):
            return True
        ok = QtWidgets.QMessageBox.question(
            self, "FOCAS で起動の信号を出す",
            "PCから機械の起動の信号（ST・既定 G0007.2）を1回だけ入れて戻します。\n\n"
            "・この機能は実機でまだ試していません。ラダーによっては効かないことがあります"
            "（効かなければ、人が起動ボタンを押す形に落ちます）。\n"
            "・機械の前で、動かして安全なこと（人・測定器・取り付けた物）を確かめてから進めてください。\n\n"
            "この方法で動かしてよいですか？",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes
        self._focas_ok = ok
        return ok

    def _press_step(self, k):
        if self.runner is None or k != self._next:
            return
        name = tilt_center_run.STEP_LABELS[k]
        if QtWidgets.QMessageBox.question(
                self, "動かす前の確認",
                f"［{name}］で機械が動きます。\n\nテコ式（測定器）を逃がしましたか？\n"
                "モードは MEM、プログラムは選んでありますか？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        if not self._confirm_focas():
            return
        runner = self.runner
        runner.method = self._method()

        def work(say):
            return runner.step(progress=say)

        def ok(res):
            self._worker = None
            if res["ok"]:
                self._next = (k + 1) % len(self.step_btns)
                self.lbl_run.setText(f"［{name}］止まりました。測ってから、次のボタンを押してください。"
                                     if self._next else "最後まで終わりました（0°へ戻りました）")
                self.lbl_run.setStyleSheet("")
            else:
                self.lbl_run.setText(res["message"])
                self.lbl_run.setStyleSheet(RED)
            self._update_buttons()

        self._start(work, ok)

    def _start(self, work, ok):
        if self._worker is not None:
            return
        w = _Worker(work, self)
        self._worker = w
        w.say.connect(self.lbl_run.setText)
        w.done.connect(ok)

        def fail(msg):
            self._worker = None
            self.lbl_run.setText(f"失敗しました: {msg}")
            self.lbl_run.setStyleSheet(RED)
            self._update_buttons()

        w.failed.connect(fail)
        self.lbl_run.setStyleSheet("")
        self._update_buttons()
        w.start()

    def done(self, r):
        if self._worker is not None:
            self._worker.wait(2000)
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                pass
        super().done(r)
