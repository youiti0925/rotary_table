"""「電源・モード・起動の実験」の画面。読むだけの確認と、人が押したときだけ動く書く・押すボタン。
書く・押すボタンは「有効にする」にチェックを入れるまで押せない。実機での使い方は docs/電源とモードと起動の実験_手順.md。"""
from __future__ import annotations

import threading

from PySide6 import QtCore, QtWidgets

from . import carto_m00
from . import experiment_ops as E
from . import focas_client, switch_trial as T, switchbot
from .settings import app_dir, save_settings


class ExperimentDialog(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal()
    trial_done = QtCore.Signal(object)         # 確かめを1つ動かしたあとの号機の記録（辞書）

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

        # ---- ⑦ 実機の確かめ（G10 で自動に切り替えるための確かめ。号機ごとに結果を残す）----
        g7 = QtWidgets.QGroupBox("⑦ 実機の確かめ（上から順に、1つずつ押します。結果は号機ごとに残ります）")
        v7 = QtWidgets.QVBoxLayout(g7)
        n7 = QtWidgets.QLabel(
            "①は読むだけ。②〜⑦は機械が動く・書く・電源が変わる項目です（上の「有効にする」にチェックが要ります）。"
            "④⑤は今と同じ値を書くだけです。書く前に必ず控えを取り、取れなければ何もしません。"
            "リセットは⑥だけで送ります。電源を切る⑦は、測定データを保存済みで機械が止まっているときだけです。"
            "通った号機だけで、G10 の自動の切替（設定で有効にするまで無効）が使えます。")
        n7.setWordWrap(True)
        v7.addWidget(n7)
        rb = QtWidgets.QHBoxLayout()
        self.c_botmode = QtWidgets.QComboBox()
        for key, label in switchbot.POWER_MODES:
            self.c_botmode.addItem(label, key)
        self.c_botmode.setCurrentIndex(max(0, self.c_botmode.findData(switchbot.power_mode(settings))))
        self.c_saved = QtWidgets.QCheckBox("測定データは保存済みで、機械は止まっている（⑦で電源を切ってよい）")
        rb.addWidget(QtWidgets.QLabel("電源のボット"))
        rb.addWidget(self.c_botmode)
        v7.addLayout(rb)
        v7.addWidget(self.c_saved)
        self.trial_btn, self.trial_lbl = {}, {}
        for item, title, writes in T.ITEMS:
            row = QtWidgets.QHBoxLayout()
            lab = QtWidgets.QLabel(title)
            lab.setWordWrap(True)
            st = QtWidgets.QLabel("未")
            st.setMinimumWidth(70)
            b = QtWidgets.QPushButton("確かめる")
            row.addWidget(lab, 1)
            row.addWidget(st)
            row.addWidget(b)
            v7.addLayout(row)
            self.trial_btn[item], self.trial_lbl[item] = b, st
            b.clicked.connect(lambda _=False, it=item, w=writes, t=title: self._trial_click(it, w, t))
        self.lbl_auto = QtWidgets.QLabel("")
        self.lbl_auto.setWordWrap(True)
        v7.addWidget(self.lbl_auto)
        lay.addWidget(g7)
        self._trial_rec = {"items": {}}
        self.c_botmode.currentIndexChanged.connect(self._botmode_changed)
        self.trial_done.connect(self._trial_show)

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
        self._trial_show(self._trial_rec)

    # ---- 部品 ----
    def _gate(self, on):
        for b in self._writers:
            b.setEnabled(bool(on))
        self._trial_enable()

    def _busy(self, busy):
        self._is_busy = busy
        for b in (self.b_read,) + self._writers:
            b.setEnabled(not busy and (b is self.b_read or self.c_on.isChecked()))
        self._trial_enable()

    # ---- ⑦ 実機の確かめ ----
    _is_busy = False

    def _trial_enable(self):
        if not hasattr(self, "trial_btn"):
            return
        rec = self._trial_rec
        for item, _t, writes in T.ITEMS:
            ok = (not self._is_busy) and T.can_run(rec, item) and (not writes or self.c_on.isChecked())
            self.trial_btn[item].setEnabled(bool(ok))

    def _trial_show(self, rec):
        self._trial_rec = rec if rec and "items" in rec else {"items": {}}
        for item in T.ITEM_IDS:
            r = (self._trial_rec.get("items") or {}).get(item)
            if not r:
                self.trial_lbl[item].setText("未")
            else:
                self.trial_lbl[item].setText(("通った " if r.get("passed") else "だめ ") + str(r.get("when", ""))[5:16])
        self.lbl_auto.setText(T.status_lines(self.settings, self._trial_rec, self._trial_rec.get("cnc_id", "")))
        self._trial_enable()

    def _botmode_changed(self):
        self.settings["power_bot_mode"] = self.c_botmode.currentData()
        try:
            save_settings(self.settings)
        except Exception as e:
            self.said.emit(f"設定を保存できませんでした: {e}")

    def _trial_click(self, item, writes, title):
        if writes:
            what = {"m00": "軸が動かない約20秒のプログラムを送り、M00 からの再開を2回確かめます。",
                    "mode": "モードを MDI → メモリ運転に切り替えます（G0043）。",
                    "write_same": "控えを取ってから、0020 に今と同じ値を、非常停止なしで書きます。",
                    "g10_same": "O7998 を送り、G10 で 0020 に今と同じ値を書きます。",
                    "reset_sw0100": "NC をリセットして SW0100 が消えるかを見て、何もしない O7997 を起動します。",
                    "bot_power": "制御装置の電源をボットで切って入れ直します。"}[item]
            ask = f"{title}\n\n{what}\n\n機械の前にいて、押しても安全ですか？"
            if QtWidgets.QMessageBox.question(self, "確かめの確認", ask) != QtWidgets.QMessageBox.Yes:
                return
        self._trial_run(item)

    def _trial_run(self, item):
        saved = self.c_saved.isChecked()
        if item == "bot_power":
            self._busy(True)
            return self._trial_thread(item, saved, need_client=True)
        self._busy(True)
        self._trial_thread(item, saved)

    def _trial_thread(self, item, saved, need_client=True):
        def body():
            client = None
            try:
                client = self._client()
                cnc_id = str((client.call("identify") or {}).get("cnc_id") or "")

                def m00(c):
                    n = 7999
                    return carto_m00.test_resume(
                        c, n, lambda data: T.send_program(c, self.settings, data, {n}, n, say=self.said.emit),
                        say=self.said.emit, settings=self.settings, cnc_id=cnc_id,
                        remember=lambda: save_settings(self.settings))
                ctx = {"say": self.said.emit, "saved_ok": saved, "m00": m00,
                       "power_fn": lambda: E.restart_check(self.settings, self._client)}
                r = T.run_item(item, client, self.settings, ctx)
                for l in r["lines"]:
                    self.said.emit(l)
                self.said.emit(("通りました: " if r["ok"] else "★通りませんでした: ") + T.TITLE[item].split("（")[0])
                self.trial_done.emit(r.get("rec") or {})
            except Exception as e:
                self.said.emit(f"止まりました: {getattr(e, 'message', e)}")
            finally:
                try:
                    if client is not None:
                        client.close()
                except Exception:
                    pass
                self.done.emit()
        threading.Thread(target=body, daemon=True).start()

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
