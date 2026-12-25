"""「電源・モード・起動の実験」の画面。読むだけの確認と、人が押したときだけ動く書く・押すボタン。
書く・押すボタンは「有効にする」にチェックを入れるまで押せない。実機での使い方は docs/電源とモードと起動の実験_手順.md。"""
from __future__ import annotations

import re
import threading

from PySide6 import QtCore, QtWidgets
from . import thread_relay

from . import carto_m00
from . import experiment_ops as E
from . import focas_client, no_estop, switch_trial as T, switchbot
from . import window_parts as WP
from .settings import app_dir, save_settings


class ExperimentDialog(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal()
    trial_done = QtCore.Signal(object)         # 確かめを1つ動かしたあとの号機の記録（辞書）

    def __init__(self, parent, settings):
        super().__init__(parent)
        thread_relay.make_safe(self, "said", "done", "trial_done")      # 裏のスレッドからの emit を、窓が消える途中でも落ちない形にする
        self.settings = settings
        self._eff = no_estop.enabled(settings)
        self._last = "9" if self._eff else "8"        # 項目のいちばん後ろの番号（案内の文に使う）
        self.rows = []
        self.setWindowTitle("電源・モード・起動の実験")
        self._tl_bare = True                      # 中の枠はそのまま青い地に（外の白い枠は付けない）
        self.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint, True)
        outer = QtWidgets.QVBoxLayout(self)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        inner = QtWidgets.QWidget()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        _fb = QtWidgets.QHBoxLayout()                       # 下の帯: 閉じるは右（窓のバツと同じ働き）
        _fb.addStretch(1)
        self.b_close_win = QtWidgets.QPushButton("閉じる")
        self.b_close_win.clicked.connect(self.close)
        _fb.addWidget(self.b_close_win)
        outer.addLayout(_fb)
        lay = QtWidgets.QVBoxLayout(inner)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        top = QtWidgets.QHBoxLayout()
        self._left = QtWidgets.QVBoxLayout()
        top.addLayout(self._left, 0)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(260)
        self.log.setPlaceholderText("確かめた結果の記録が、ここに出ます")
        top.addWidget(self.log, 1)
        lay.addLayout(top, 1)
        # 今までの操作（1つずつ動かす）は畳んでおく。実機の確かめが窓の一番上
        self.b_detail = QtWidgets.QToolButton()
        self.b_detail.setText("▸ 1つずつ動かす（詳しい操作）")
        self.b_detail.setCheckable(True)
        self.b_detail.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
        lay.addWidget(self.b_detail)
        self.detail = QtWidgets.QWidget()
        dlay = QtWidgets.QVBoxLayout(self.detail)
        dlay.setContentsMargins(0, 0, 0, 0)
        self.detail.setVisible(False)
        lay.addWidget(self.detail)
        self.b_detail.toggled.connect(self._toggle_detail)
        note = QtWidgets.QLabel(
            "「読む」は読むだけです。「モード」は G0043 の下位3ビット、「起動」は ST を短く立てて戻す（メモリ運転・非常停止なし・アラームなしのときだけ）、"
            "「再起動」は切る→消えるのを待つ→入れる→つながるまで待つ。機械が動いたり電源が変わったりします。止めるときは操作盤の送り停止・リセット・非常停止が先です。")
        note.setWordWrap(True)
        dlay.addWidget(note)

        g1 = QtWidgets.QGroupBox("読む")
        r1 = QtWidgets.QHBoxLayout(g1)
        self.c_knob = QtWidgets.QComboBox()
        self.c_knob.addItems(E.KNOB_POSITIONS)
        self.b_read = QtWidgets.QPushButton("読む")
        self.b_save = QtWidgets.QPushButton("記録を保存")
        r1.addWidget(QtWidgets.QLabel("いまのつまみの位置"))
        r1.addWidget(self.c_knob, 1)
        r1.addWidget(self.b_read)
        r1.addWidget(self.b_save)
        dlay.addWidget(g1)

        self.c_on = QtWidgets.QCheckBox("書く・押すボタンを有効にする（機械の前で、許可を受けた人だけ）")
        self.c_on.setStyleSheet("")
        g2 = QtWidgets.QGroupBox("モード")
        r2 = QtWidgets.QHBoxLayout(g2)
        self.s_mode = QtWidgets.QSpinBox()
        self.s_mode.setRange(0, 7)
        self.b_mode = QtWidgets.QPushButton("切り替える")
        r2.addWidget(QtWidgets.QLabel("値 0〜7"))
        r2.addWidget(self.s_mode)
        r2.addWidget(self.b_mode)
        dlay.addWidget(g2)
        g3 = QtWidgets.QGroupBox("起動（サイクルスタート）")
        r3 = QtWidgets.QHBoxLayout(g3)
        self.b_start = QtWidgets.QPushButton("起動する")
        r3.addWidget(self.b_start)
        dlay.addWidget(g3)
        g4 = QtWidgets.QGroupBox("ボットを1回押す")
        r4 = QtWidgets.QHBoxLayout(g4)
        self.c_role = QtWidgets.QComboBox()
        for role, label in switchbot.ROLES:
            self.c_role.addItem(label, role)
        self.b_bot = QtWidgets.QPushButton("押す")
        r4.addWidget(self.c_role, 1)
        r4.addWidget(self.b_bot)
        dlay.addWidget(g4)
        g5 = QtWidgets.QGroupBox("再起動して確かめる")
        r5 = QtWidgets.QHBoxLayout(g5)
        self.b_cycle = QtWidgets.QPushButton("再起動")
        r5.addWidget(self.b_cycle)
        dlay.addWidget(g5)

        g6 = QtWidgets.QGroupBox("呼び出し／無人実行")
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
        dlay.addWidget(g6)

        # ---- ⑦ 実機の確かめ（G10 で自動に切り替えるための確かめ。号機ごとに結果を残す）----
        g7 = QtWidgets.QGroupBox("実機の確かめ（結果は号機ごとに残ります。項目どうしは独立）")
        v7 = QtWidgets.QVBoxLayout(g7)
        v7.setSpacing(3)
        v7.addWidget(self.c_on)
        n7 = QtWidgets.QLabel("書くのは今と同じ値だけ（控えが取れなければ何もしません）。リセットは 6 だけ。電源は保存済みと停止を確かめてから。")
        n7.setWordWrap(True)
        v7.addWidget(n7)
        rb = QtWidgets.QHBoxLayout()
        self.c_botmode = QtWidgets.QComboBox()
        for key, label in switchbot.POWER_MODES:
            self.c_botmode.addItem(label, key)
        self.c_botmode.setCurrentIndex(max(0, self.c_botmode.findData(switchbot.power_mode(settings))))
        rb.addWidget(QtWidgets.QLabel("電源のボット"))
        rb.addWidget(self.c_botmode, 1)
        v7.addLayout(rb)
        self.c_saved = QtWidgets.QCheckBox("測定データは保存済みで、機械は止まっている（7 で電源を切ってよい）")
        v7.addWidget(self.c_saved)
        self.trial_btn, self.trial_lbl = {}, {}
        for item, title, writes in T.ITEMS:
            box = WP.plain(QtWidgets.QWidget())
            row = QtWidgets.QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            lab = QtWidgets.QLabel(title)
            st = QtWidgets.QLabel("未")
            st.setMinimumWidth(96)
            b = QtWidgets.QPushButton("確かめる")
            row.addWidget(lab, 1)
            row.addWidget(st)
            row.addWidget(b)
            v7.addWidget(box)
            box.setVisible(item != "numbers" or self._eff)       # 9 は効率モードを入れた時だけ
            self.trial_btn[item], self.trial_lbl[item] = b, st
            b.clicked.connect(lambda _=False, it=item, w=writes, t=title: self._trial_click(it, w, t))
        nbox = WP.plain(QtWidgets.QWidget())
        rn = QtWidgets.QHBoxLayout(nbox)              # 9 で試す軸と番号
        rn.setContentsMargins(0, 0, 0, 0)
        self.e_axis = QtWidgets.QLineEdit()
        self.e_axis.setPlaceholderText("例 X")
        self.e_axis.setMaximumWidth(60)
        self.e_numbers = QtWidgets.QLineEdit(" ".join(str(n) for n in no_estop.SWITCH_NUMBERS))
        rn.addWidget(QtWidgets.QLabel("9 の軸"))
        rn.addWidget(self.e_axis)
        rn.addWidget(QtWidgets.QLabel("番号"))
        rn.addWidget(self.e_numbers, 1)
        v7.addWidget(nbox)
        nbox.setVisible(self._eff)
        self.lbl_now = QtWidgets.QLabel("")          # いま何をしているか・押せない理由（押しても黙っている、を無くす。2026-12-23）
        self.lbl_now.setWordWrap(True)
        self.lbl_now.setStyleSheet("background:#eff6ff; color:#1e3a8a; padding:5px; border:1px solid #93c5fd; font-weight:bold;")
        v7.addWidget(self.lbl_now)
        self.lbl_auto = QtWidgets.QLabel("")
        self.lbl_auto.setWordWrap(True)
        v7.addWidget(self.lbl_auto)
        self.lbl_rec = QtWidgets.QLabel("")
        self.lbl_rec.setWordWrap(True)
        v7.addWidget(self.lbl_rec)
        g7.setMinimumWidth(440)
        self._left.addWidget(g7)
        self._left.addStretch(1)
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
        self.resize(1120, 580)
        self._trial_show(self._trial_rec)

    # ---- 部品 ----
    def _toggle_detail(self, on):
        self.detail.setVisible(bool(on))
        self.b_detail.setText(("▾" if on else "▸") + " 1つずつ動かす（詳しい操作）")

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
    _doing = ""

    def _trial_enable(self):
        if not hasattr(self, "trial_btn"):
            return
        rec = self._trial_rec
        for item, _t, writes in T.ITEMS:
            ok = (not self._is_busy) and T.can_run(rec, item) and (not writes or self.c_on.isChecked())
            self.trial_btn[item].setEnabled(bool(ok))
        if self._is_busy:
            self.lbl_now.setText(self._doing or "動いています。終わるまで、ほかのボタンは押せません")
        elif not T.can_run(rec, "m00"):
            self.lbl_now.setText("まず 1 の「確かめる」を押してください（つなぐボタンは要りません。押すと自分でつなぎます）。"
                                 f"2〜{self._last} は、1 が通ると押せます")
        elif not self.c_on.isChecked():
            self.lbl_now.setText(f"2〜{self._last} は、上の「書く・押すボタンを有効にする」にチェックを入れると押せます")
        else:
            self.lbl_now.setText(f"1〜{self._last} のどれでも押せます")

    def _trial_show(self, rec):
        self._trial_rec = rec if rec and "items" in rec else {"items": {}}
        for item in T.ITEM_IDS:
            r = (self._trial_rec.get("items") or {}).get(item)
            if not r:
                self.trial_lbl[item].setText("未")
            else:
                self.trial_lbl[item].setText(("通った " if r.get("passed") else "だめ ") + str(r.get("when", ""))[5:16])
        self.lbl_auto.setText(T.status_lines(self.settings, self._trial_rec, self._trial_rec.get("cnc_id", "")))
        cid = self._trial_rec.get("cnc_id", "")
        self.lbl_rec.setText(("記録: " + str(T.record_path(T.root_of(self.settings), cid))) if cid else "記録: 1 を押すと、この号機の記録ができます")
        self._trial_enable()

    def _botmode_changed(self):
        self.settings["power_bot_mode"] = self.c_botmode.currentData()
        try:
            save_settings(self.settings)
        except Exception as e:
            self.said.emit(f"設定を保存できませんでした: {e}")

    def _trial_click(self, item, writes, title):
        if item == "numbers" and not (self.e_axis.text().strip() and self._numbers()):
            self.log.appendPlainText("9 の軸（例 X）と番号を入れてください。何もしていません")
            return
        if writes:
            what = T.WHAT[item]
            if item == "numbers":
                what = f"{self.e_axis.text().strip().upper()}軸: {'・'.join(map(str, self._numbers()))}\n{what}"
            ask = f"{title}\n\n{what}\n\n機械の前にいて、押しても安全ですか？"
            if QtWidgets.QMessageBox.question(self, "確かめの確認", ask) != QtWidgets.QMessageBox.Yes:
                self.log.appendPlainText(f"{title}: やめました（何もしていません）")
                return
        self._trial_run(item)

    def _numbers(self):
        return [int(n) for n in re.findall(r"\d+", self.e_numbers.text())]

    def _trial_run(self, item):
        saved = self.c_saved.isChecked()
        self._try = (self.e_axis.text().strip().upper(), self._numbers())
        self._doing = f"{T.TITLE[item]} を動かしています。{self._connect_text()}"
        self.log.appendPlainText(f"── {T.TITLE[item]} ──\n{self._connect_text()}")       # 押した瞬間に出す
        self._busy(True)
        self._trial_thread(item, saved)

    def _trial_thread(self, item, saved):
        def body():
            client = None
            try:
                client = self._client()
                self.said.emit("つながりました")
                cnc_id = str((client.call("identify") or {}).get("cnc_id") or "")

                def m00(c):
                    n = 7999
                    return carto_m00.test_resume(
                        c, n, lambda data: T.send_program(c, self.settings, data, {n}, n, say=self.said.emit),
                        say=self.said.emit, settings=self.settings, cnc_id=cnc_id,
                        remember=lambda: save_settings(self.settings))
                ctx = {"say": self.said.emit, "saved_ok": saved, "m00": m00, "axis": self._try[0], "numbers": self._try[1],
                       "power_fn": lambda: E.restart_check(self.settings, self._client)}
                r = T.run_item(item, client, self.settings, ctx)
                if item == "numbers":
                    save_settings(self.settings)          # 確かめた型を残す
                for l in r["lines"]:
                    self.said.emit(l)
                self.said.emit(("通りました: " if r["ok"] else "★通りませんでした: ") + T.TITLE[item].split("（")[0])
                self.trial_done.emit(r.get("rec") or {})
            except Exception as e:
                self.said.emit(self._stop_text(e, client is not None))
            finally:
                try:
                    if client is not None:
                        client.close()
                except Exception:
                    pass
                self.done.emit()
        threading.Thread(target=body, daemon=True).start()

    def _connect_text(self):
        host, port = self.settings.get("focas_host"), int(self.settings.get("focas_port", 8193) or 8193)
        wait = focas_client.connect_timeout(self.settings) + focas_client.CONNECT_MARGIN + focas_client.DEFAULT_TIMEOUTS["start"]
        return f"機械（{host}:{port}）につないでいます。つながらない時は、長くて約{wait}秒で理由が出ます"

    def _stop_text(self, e, connected):
        """止まった理由。つなぐ所で止まったなら、見る所も書く（原因は決めつけない）。"""
        t = f"★止まりました: {getattr(e, 'message', None) or e}"
        if not connected:
            t += "\n機械につなぐ所で止まりました。機械には何もしていません。"
            if not str(getattr(e, "kind", "")).startswith("no_"):       # このPCの部品が無い時は、機械を見ても直らない
                t += f"機械の電源・LANケーブル・設定のIP（{self.settings.get('focas_host')}）を見てください"
        return t

    def _client(self):
        client = focas_client.make_client(self.settings, log_path=str(app_dir() / "focas_helper.log"))
        try:
            client.start()
            client.call("connect", {"host": self.settings.get("focas_host"),
                                    "port": int(self.settings.get("focas_port", 8193) or 8193),
                                    "timeout": focas_client.connect_timeout(self.settings),
                                    "families": dict(self.settings.get("focas_families") or {})})
        except Exception:
            try:
                client.close()                          # つながらなかった時、裏の部品を残さない
            except Exception:
                pass
            raise
        return client

    def _run(self, work, need_client=True):
        self._doing = self._connect_text() if need_client else ""
        if need_client:
            self.log.appendPlainText(self._connect_text())
        self._busy(True)

        def body():
            client = None
            try:
                client = self._client() if need_client else None
                work(client)
            except Exception as e:
                self.said.emit(self._stop_text(e, client is not None or not need_client))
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
