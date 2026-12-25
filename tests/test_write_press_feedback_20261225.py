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


if __name__ == "__main__":
    unittest.main()
