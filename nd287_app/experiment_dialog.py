"""「電源・モード・起動の実験」の画面。読むだけの確認と、人が押したときだけ動く書く・押すボタン。
書く・押すボタンは「有効にする」にチェックを入れるまで押せない。実機での使い方は docs/電源とモードと起動の実験_手順.md。"""
from __future__ import annotations

import threading

from PySide6 import QtCore, QtWidgets

from . import experiment_ops as E
from . import focas_client, switchbot
from .settings import app_dir


class ExperimentDialog(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal()

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings = settings
        self.rows = []
        self.setWindowTitle("電源・モード・起動の実験")
        self.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint, True)
        outer = QtWidgets.QVBoxLayout(self)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        inner = QtWidgets.QWidget()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        lay = QtWidgets.QVBoxLayout(inner)
        note = QtWidgets.QLabel(
            "①は読むだけです（つまみを動かすたびに1回読んで、記録を作る）。②モードはG0043の下位3ビット、③はSTを短く立てて戻す"
            "（メモリ運転・非常停止なし・アラームなしのときだけ）、⑤は切る→消えるのを待つ→入れる→つながるまで待つ。"
            "②〜⑤は機械が動いたり電源が変わったりします。機械の前で、安全を確かめた人だけが「有効にする」にチェックを入れてください。"
            "止めるときは操作盤の送り停止・リセット・非常停止が先です。")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(48)
        self.log.setMaximumHeight(72)
        lay.addWidget(self.log)

        g1 = QtWidgets.QGroupBox("① 読むだけの確認")
        r1 = QtWidgets.QHBoxLayout(g1)
        self.c_knob = QtWidgets.QComboBox()
        self.c_knob.addItems(E.KNOB_POSITIONS)
        self.b_read = QtWidgets.QPushButton("読む")
        self.b_save = QtWidgets.QPushButton("記録を保存")
        r1.addWidget(QtWidgets.QLabel("いまのつまみの位置"))
        r1.addWidget(self.c_knob, 1)
        r1.addWidget(self.b_read)
        r1.addWidget(self.b_save)
        lay.addWidget(g1)

        self.c_on = QtWidgets.QCheckBox("書く・押すボタンを有効にする（機械の前で、許可を受けた人だけ）")
        self.c_on.setStyleSheet("")
        lay.addWidget(self.c_on)
        g2 = QtWidgets.QGroupBox("② モードを切り替える")
        r2 = QtWidgets.QHBoxLayout(g2)
        self.s_mode = QtWidgets.QSpinBox()
        self.s_mode.setRange(0, 7)
        self.b_mode = QtWidgets.QPushButton("切り替える")
        r2.addWidget(QtWidgets.QLabel("値 0〜7"))
        r2.addWidget(self.s_mode)
        r2.addWidget(self.b_mode)
        lay.addWidget(g2)
        g3 = QtWidgets.QGroupBox("③ サイクルスタート")
        r3 = QtWidgets.QHBoxLayout(g3)
        self.b_start = QtWidgets.QPushButton("起動する")
        r3.addWidget(self.b_start)
        lay.addWidget(g3)
        g4 = QtWidgets.QGroupBox("④ ボットを1回押す")
        r4 = QtWidgets.QHBoxLayout(g4)
        self.c_role = QtWidgets.QComboBox()
        for role, label in switchbot.ROLES:
            self.c_role.addItem(label, role)
        self.b_bot = QtWidgets.QPushButton("押す")
        r4.addWidget(self.c_role, 1)
        r4.addWidget(self.b_bot)
        lay.addWidget(g4)
        g5 = QtWidgets.QGroupBox("⑤ 再起動して確かめる")
        r5 = QtWidgets.QHBoxLayout(g5)
        self.b_cycle = QtWidgets.QPushButton("再起動")
        r5.addWidget(self.b_cycle)
        lay.addWidget(g5)

        g6 = QtWidgets.QGroupBox("⑥ 呼び出し／無人実行")
        r6 = QtWidgets.QGridLayout(g6)
        self.s_prog = QtWidgets.QSpinBox()
        self.s_prog.setRange(1, 9999)
        self.s_prog.setValue(7920)
        self.b_sel = QtWidgets.QPushButton("呼び出す")
        self.b_run = QtWidgets.QPushButton("一括実行")
        r6.addWidget(QtWidgets.QLabel("O番号"), 0, 0)
        r6.addWidget(self.s_prog, 0, 1)
        r6.addWidget(self.b_sel, 1, 0, 1, 2)
        r6.addWidget(self.b_run, 2, 0, 1, 2)
        lay.addWidget(g6)

        self._writers = (self.b_mode, self.b_start, self.b_bot, self.b_cycle, self.b_sel, self.b_run)
        self.c_on.toggled.connect(self._gate)
        self._gate(False)
        self.b_read.clicked.connect(self.read_only)
        self.b_save.clicked.connect(self.save)
        self.b_mode.clicked.connect(lambda: self._confirm_run(
            f"モードを値 {self.s_mode.value()} に切り替えます。", self._do_mode))
        self.b_start.clicked.connect(lambda: self._confirm_run(
            "サイクルスタートを送ります。軸が動くことがあります。", self._do_start))
        self.b_bot.clicked.connect(lambda: self._confirm_run(
            f"「{self.c_role.currentText()}」のボットを1回押します。", self._do_bot))
        self.b_cycle.clicked.connect(lambda: self._confirm_run(
            "制御装置の電源を切って入れ直します。測定中・加工中でないことを確かめましたか。", self._do_cycle))
        self.b_sel.clicked.connect(lambda: self._confirm_run(
            f"O{self.s_prog.value()} を呼び出します。", self._do_select))
        self.b_run.clicked.connect(lambda: self._confirm_run(
            f"モード値 {self.s_mode.value()} → O{self.s_prog.value()} 呼び出し → 起動 → 終わるまで待ちます。"
            "軸が動きます。", self._do_run))
        self.said.connect(self.log.appendPlainText)
        self.done.connect(lambda: self._busy(False))
        self.resize(660, 600)

    # ---- 部品 ----
    def _gate(self, on):
        for b in self._writers:
            b.setEnabled(bool(on))

    def _busy(self, busy):
        for b in (self.b_read,) + self._writers:
            b.setEnabled(not busy and (b is self.b_read or self.c_on.isChecked()))

    def _client(self):
        client = focas_client.make_client(self.settings, log_path=str(app_dir() / "focas_helper.log"))
        client.start()
        client.call("connect", {"host": self.settings.get("focas_host"),
                                "port": int(self.settings.get("focas_port", 8193) or 8193),
                                "timeout": focas_client.connect_timeout(self.settings),
                                "families": dict(self.settings.get("focas_families") or {})})
        return client

    def _run(self, work, need_client=True):
        self._busy(True)

        def body():
            client = None
            try:
                client = self._client() if need_client else None
                work(client)
            except Exception as e:
                self.said.emit(f"止まりました: {e}")
            finally:
                try:
                    if client is not None:
                        client.close()
                except Exception:
                    pass
                self.done.emit()

        threading.Thread(target=body, daemon=True).start()

    def _confirm_run(self, text, fn):
        ask = text + "\n\n機械の前にいて、押しても安全ですか？"
        if QtWidgets.QMessageBox.question(self, "実行の確認", ask) == QtWidgets.QMessageBox.Yes:
            fn()

    # ---- 操作 ----
    def read_only(self):
        knob = self.c_knob.currentText()

        def work(client):
            row, lines = E.read_snapshot(client, knob)
            self.rows.append(row)
            for l in lines:
                self.said.emit(l)
        self._run(work)

    def save(self):
        if not self.rows:
            self.log.appendPlainText("まだ読んでいません")
            return
        self.log.appendPlainText("保存しました: " + E.save_record(self.rows, app_dir() / "実験記録"))

    def _do_mode(self):
        v = self.s_mode.value()
        self._run(lambda c: self.said.emit(("OK: " if (r := E.set_mode(c, v))[0] else "NG: ") + r[1]))

    def _do_start(self):
        self._run(lambda c: self.said.emit(("OK: " if (r := E.cycle_start(c))[0] else "NG: ") + r[1]))

    def _do_bot(self):
        role = self.c_role.currentData()

        def work(_c):
            ok, msg = switchbot.press_role(self.settings, role)
            self.said.emit(("OK: " if ok else "NG: ") + msg)
        self._run(work, need_client=False)

    def _do_cycle(self):
        def work(_c):
            ok, log, todo = E.restart_check(self.settings, self._client)
            for l in log:
                self.said.emit(l)
            for t in todo:
                self.said.emit("人がすること: " + t)
            self.said.emit("再起動 成功（つながり・アラーム無し）" if ok else "再起動 失敗（上のログを見てください）")
        self._run(work, need_client=False)

    def _do_select(self):
        n = self.s_prog.value()
        self._run(lambda c: self.said.emit(("OK: " if (r := E.select_program(c, n))[0] else "NG: ") + r[1]))

    def _do_run(self):
        n, m = self.s_prog.value(), self.s_mode.value()

        def work(c):
            ok, log = E.power_sequence.run_program_unattended(E.unattended_deps(c), n, mode_value=m)
            for l in log:
                self.said.emit(l)
            self.said.emit("無人実行 成功" if ok else "無人実行 失敗（上のログを見てください）")
        self._run(work)
