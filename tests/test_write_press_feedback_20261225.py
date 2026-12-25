# -*- coding: utf-8 -*-
"""「書く」を押しても何も起きない件（2026-12-25 27号機）。
偽の機械で、返事が遅い・返らない・描き直された、の場面を実際に押して見る。
- 書いている間に画面が描き直されても、古い「書く」を押せる見た目に戻らない（押しても黙るだけだった）
- 押したとき、いま何をしているか1行出る
- 返事が来なければ決めた時間で戻り、制御装置の電源を切らなくても、もう一度押せる（二重には書かない）"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets                                           # noqa: E402
import test_easy_machine_in as TE                                       # noqa: E402
from fake_client import DirectClient                                    # noqa: E402
from nd287_app import easy_machine_in_ui as UI                          # noqa: E402


class SlowClient(DirectClient):
    """gate が開くまで、hang_on の命令で返事をしない機械。abort() されたら失敗で戻る。"""
    def __init__(self, gate, hang_on, **kw):
        super().__init__(**kw)
        self.gate, self.hang_on, self.aborted = gate, hang_on, False

    def call(self, cmd, args=None, timeout=None, on_event=None):
        if cmd in self.hang_on:
            self.gate.wait(30)
            if self.aborted:
                raise RuntimeError("aborted")
        return super().call(cmd, args, timeout, on_event)

    def abort(self):
        self.aborted = True
        self.gate.set()


class TestPressFeedback(TE.TestPanel):
    def pump(self, secs=0.3):
        app = QtWidgets.QApplication.instance()
        end = time.time() + secs
        while time.time() < end:
            app.processEvents()
            time.sleep(0.01)

    def until(self, cond, secs=5):
        end = time.time() + secs
        while time.time() < end and not cond():
            self.pump(0.02)
        return cond()

    def to_write_trial_ok(self, hang_on=("param_write",)):
        gate = threading.Event()
        p = self.panel()
        self.walk_to_write(p)
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p.sync = False
        made = []
        p.factory = lambda st: (made.append(SlowClient(gate, hang_on, lib=self.lib)) or made[-1])
        return p, gate, made

    def test_redraw_while_writing_keeps_button_off_and_says_so(self):
        p, gate, _ = self.to_write_trial_ok()
        p._main()
        self.assertTrue(p._writing)
        p._render()                                           # 書いている最中に、どこかが描き直した
        self.assertFalse(p.b_main.isEnabled())
        self.assertIn("書いている", p.lbl_msg.text())
        self.assertNotIn("下の「書く」を押すと", p.lbl_msg.text())
        gate.set()
        self.assertTrue(self.until(lambda: not p._busy))

    def test_press_while_busy_says_what_is_going_on(self):
        p, gate, _ = self.to_write_trial_ok()
        p._main()
        p._main()
        self.assertIn("最中です", p.lbl_msg.text())
        p._prev()
        self.assertIn("最中です", p.lbl_msg.text())
        gate.set()
        self.assertTrue(self.until(lambda: not p._busy))

    def test_no_answer_returns_by_time_and_can_press_again_without_power_cycle(self):
        old = UI.LIMIT_SCALE
        UI.LIMIT_SCALE = 0.01                                 # 240秒ほどを 2.4 秒に
        self.addCleanup(lambda: setattr(UI, "LIMIT_SCALE", old))
        p, gate, made = self.to_write_trial_ok()
        p._main()
        self.assertTrue(p._busy)
        self.assertTrue(self.until(lambda: not p._busy, 8), "時間が来ても戻らない")
        self.assertFalse(p._writing)
        self.assertEqual(p._outcome.get("state"), "stopped")
        self.assertIn("返事がありません", p._outcome["text"])
        self.assertTrue(p.b_main.isEnabled())                 # もう一度押せる
        self.assertTrue(all(c.aborted for c in made), "返事待ちの通信を止めていない（二重に書く元）")
        # 機械が戻った: 押し直すと、最初から全部書き直して終わる
        gate.clear()
        p.factory = lambda st: DirectClient(lib=self.lib)
        p._main()
        self.assertTrue(self.until(lambda: p.page == "power", 8), (p.page, p._outcome))
        self.assertEqual(p._outcome["state"], "done")

    def test_trial_no_answer_also_returns(self):
        old = UI.LIMIT_SCALE
        UI.LIMIT_SCALE = 0.01
        self.addCleanup(lambda: setattr(UI, "LIMIT_SCALE", old))
        gate = threading.Event()
        p = self.panel()
        self.walk_to_write(p)
        p.sync = False
        p.factory = lambda st: SlowClient(gate, ("connect",), lib=self.lib)
        p._do_trial()
        self.assertTrue(p._busy)
        self.assertTrue(self.until(lambda: not p._busy, 8))
        self.assertEqual(p._outcome.get("state"), "failed")
        self.assertIn("返事がありません", p._outcome["text"])
        self.assertFalse(p.trial_ok)

    def test_stuck_flag_without_worker_is_released_on_press(self):
        p, gate, _ = self.to_write_trial_ok()
        p._busy = p._writing = True                           # 終わりの処理が流れず、印だけ残った
        p._main()
        self.assertFalse(p._busy or p._writing)
        self.assertIn("もう一度押してください", p.lbl_msg.text())


class TestOwnPowerAlarmFromTrial(TE.TestPanel):
    """書き試しが電源の要る番号を書いて PW0000 が出た。本番の「書く」が、それで止まらない（2026-12-25 27号機）。"""

    def power_on_every_write(self, p):
        self.lib.sc["write_alarms"] = {str(it["no"]): [[0, 1, 0, "POWER MUST BE OFF"]] for it in p.job["items"]}

    def test_trial_power_alarm_does_not_stop_the_real_write(self):
        p = self.panel()
        self.walk_to_write(p)
        self.power_on_every_write(p)
        p._main()                                              # 1回押す: 確かめ（PW0000 が出る）→ 本番
        self.assertTrue(any(a[0] == 0 for a in self.lib.m.alarms), "偽の機械が PW0000 を出していない")
        self.assertEqual(p._outcome.get("state"), "done", p._outcome)
        self.assertEqual(p.page, "power")

    def test_power_alarm_already_there_before_the_trial_still_stops(self):
        self.lib.m.alarms = [(0, 1, 0, "POWER MUST BE OFF")] + list(self.lib.m.alarms)
        p = self.panel()
        self.walk_to_write(p)
        p._main()
        self.assertFalse(p.trial_ok)
        self.assertEqual(p._outcome["state"], "not_ready")
        self.assertIn("PW0000", p._outcome["text"])
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)       # 本番は1件も書かない
        p._estop_read({"emergency": 1, "alarms": ["PW0000"]})     # 見張りが読み直しても、まだある PW0000 の文を消さない
        self.assertEqual(p._outcome["state"], "not_ready")
        self.assertIn("PW0000", p.lbl_msg.text())

    def test_not_ready_names_the_alarm_and_the_way_forward(self):
        p = self.panel()
        self.walk_to_write(p)
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        self.lib.m.alarms = list(self.lib.m.alarms) + [(300, 10, 2, "APC ALARM: NEED REF RETURN")]   # 試しのあとに別のアラームが出た
        p._main()
        self.assertEqual(p._outcome["state"], "not_ready")
        self.assertIn("DS0300", p._outcome["text"])
        self.assertIn("もう一度", p._outcome["text"])
        self.assertTrue(p.b_main.isEnabled())                 # 押し直せる


class TestNoTrialWhenKindsKnown(TE.TestPanel):
    """型が全部確かめ済みなら、同じ値を書く確かめは無い。本番の1件目が確かめを兼ねる。"""

    def first_time_then_reset_machine(self):
        p = self.panel()
        self.walk_to_write(p)
        p._main()                                              # 1回目: 型が未確認なので、確かめ → 本番
        self.assertEqual(p._outcome["state"], "done")
        self.assertTrue(self.settings.get("focas_verified_kinds"))
        for it in p.job["items"]:                              # 機械を元の値に戻す
            self.lib.m.set_param(it["no"], it["label"], str(it["old"]))
        self.lib.m.alarms = []

    def test_second_time_writes_only_real_items(self):
        self.first_time_then_reset_machine()
        p2 = self.panel()
        self.walk_to_write(p2)
        self.assertFalse(p2.job.get("verify_keys"), "型が確かめ済みなのに、まだ確かめを求めている")
        before = self.lib.called("cnc_wrparam")
        p2._main()
        self.assertEqual(p2._outcome["state"], "done", p2._outcome)
        self.assertEqual(self.lib.called("cnc_wrparam") - before, len(p2.job["items"]))   # 同じ値の確かめの書き込みは無い

    def test_refused_on_first_real_item_changes_nothing(self):
        self.first_time_then_reset_machine()
        self.lib.sc["pwe_required"] = True
        p2 = self.panel()
        self.walk_to_write(p2)
        snap = dict(self.lib.m.params)
        p2._main()
        self.assertEqual(p2._outcome["state"], "protected", p2._outcome)
        self.assertIn("『パラメータ書込』を 1 にしてください", p2.lbl_msg.text())
        self.assertEqual(dict(self.lib.m.params), snap)         # 1件も変わらない
        self.assertTrue(p2.b_main.isEnabled())


class TestPartialWrite(TE.TestPanel):
    """書いている途中で電源を切られた／止まった。次に作る一覧は、機械を読み直した件数になる。"""

    def test_list_after_partial_write_counts_only_what_is_left(self):
        p = self.panel()
        self.walk_to_write(p)
        n0 = len(p.job["items"])
        it = p.job["items"][0]
        self.lib.m.set_param(it["no"], it["label"], str(it["new"]))      # 1件だけ書けたところで切れた
        p2 = self.panel()                                                  # 開き直し: 機械を読み直して一覧を作る
        p2.start()
        self.connected(p2)
        p2._main()
        self.choose_undecided(p2)
        if n0 == 1:
            self.assertIsNone(p2.job)
            self.assertIn("書くものがありません", p2._job_error)
        else:
            self.assertEqual(len(p2.job["items"]), n0 - 1, "書けた分が一覧に残っている")


if __name__ == "__main__":
    unittest.main()
