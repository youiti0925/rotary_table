# -*- coding: utf-8 -*-
"""はじめてモードの、まだ通していなかった道を、偽の機械・偽の表示器・本物の窓で通す（2026-12-24）。
土台は test_easy_dialog_day（RTV-223,SA・23号機 A軸・製品のモーター）。実機は未確認。
通す道: 測っている途中の［一旦やめる］（1か所もどす／続ける／測り直す／ホームへ）→ 最初から、同じ製品の2台目（前の値・「済」が残らない）。
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_easy_dialog_day as DD                                        # noqa: E402
from test_easy_dialog_day import setUpModule, tearDownModule             # noqa: E402,F401
from nd287_app import easy_flow                                          # noqa: E402

W, ND = DD.W, DD.ND


class Paths(DD.DayDialog):
    locals().update({k: None for k in dir(DD.DayDialog) if k.startswith("test_")})

    def to_step(self, target, label="x"):
        """いまの流れを、target の手順に着くまで進める（人の代わりに押す）。"""
        d = self.d
        for _ in range(60):
            sid = self.sid()
            if sid == target:
                return
            self.log.append(("step", sid))
            if sid == "machine_in":
                self.drive_panel()
                self.pump()
            elif sid == "fields":
                self.fields()
                self.go_next()
            elif sid == "start1":
                self.pol.set(run=3)
                d._tick()
                self.pol.set(run=0)
                d._tick()
                self.pump(5)
            elif sid == "start2":
                self.pol.set(run=0)
                d._tick()
                self.pol.set(run=3)
                d._tick()
                self.pump(5)
            else:
                self.go_next()
        self.fail(f"{target} まで来ません " + str(self.log[-8:]))

    def begin(self):
        self.d._yesno = lambda *a, **k: True                            # 「消して…」「保存しないで進む」には、人が［はい］を押す
        self.log, self.overwrites = [], []
        d, mw = self.d, self.mw
        d._start_flow("measure")
        self.pump()
        mw.e_model.setText(DD.MODEL)
        mw.on_model_entered()

    def pause_with(self, key):
        seen = []
        self.d._ask_pause = lambda capturing, options: seen.append((capturing, [k for k, _ in options])) or key
        self.d._back()
        self.pump()
        return seen[0]

    def count(self):
        return (self.d._hctx().get("count") or (0, 0))[0]

    # ------------------------------------------------------------------
    def test_pause_in_the_middle_of_measuring(self):
        self.begin()
        self.to_step("measuring")
        mw = self.mw
        for _ in range(8):
            mw.take_manual()
        self.d._tick()
        self.pump()
        n0 = self.count()
        self.assertGreaterEqual(n0, 8, n0)
        capturing, keys = self.pause_with("continue")                   # 続ける: 何も変わらない
        self.assertTrue(capturing)
        self.assertEqual(keys[0], "continue")
        self.assertEqual(sorted(keys), sorted(["continue", "undo", "remeasure", "home"]))
        self.assertEqual((self.sid(), self.count()), ("measuring", n0))
        self.pause_with("undo")                                         # 1か所もどす
        self.d._tick()
        self.assertEqual(self.count(), n0 - 1, "1か所もどせていません")
        self.assertEqual(self.sid(), "measuring")
        self.measure_now()                                              # そのまま最後まで測れる
        self.pol.set(run=0)
        self.d._tick()
        self.pump()
        if self.sid() == "measuring":
            self.go_next()
        self.assertIn(self.sid(), ("summary", "result"))
        self.save_here("pause")
        files = self.log[-1][1]
        self.assertIn("50015179C.csv", files, files)

    def test_remeasure_from_the_start_clears_the_values(self):
        self.begin()
        self.to_step("measuring")
        mw = self.mw
        for _ in range(5):
            mw.take_manual()
        self.d._tick()
        self.pause_with("remeasure")
        self.d._tick()
        self.assertEqual(self.sid(), "prog_select")                     # 呼び出しからやり直す
        self.assertEqual(self.count(), 0, "前の値が残っています")
        self.assertFalse(self.d._hctx().get("capturing"))
        self.to_step("measuring")                                       # もう一度、最後まで
        self.measure_now()
        self.pol.set(run=0)
        self.d._tick()
        self.pump()
        if self.sid() == "measuring":
            self.go_next()
        self.assertIn(self.sid(), ("summary", "result"))
        self.save_here("redo")
        self.assertIn("50015179C.csv", self.log[-1][1])

    def test_home_in_the_middle_then_start_again(self):
        self.begin()
        self.to_step("measuring")
        for _ in range(5):
            self.mw.take_manual()
        self.d._tick()
        self.pause_with("home")
        self.pump()
        self.assertEqual(self.sid(), "home")
        self.assertFalse(self.d._hctx().get("capturing"), "測っている印が残っています")
        self.assertEqual(self.count(), 0)
        self.begin()                                                    # 同じ製品でもう一度
        self.to_step("measuring")
        self.assertEqual(self.count(), 0)
        self.measure_now()
        self.pol.set(run=0)
        self.d._tick()
        self.pump()
        if self.sid() == "measuring":
            self.go_next()
        self.assertIn(self.sid(), ("summary", "result"))

    def test_machine_starts_semi_then_full_then_semi(self):
        """機械がいまセミクロ（前の人が戻した後など）で、予定は フル先→セミ: 最初にフルへ書き換え（製品のモーターの2回書き）、
        フルを測って保存 → セミへ書き換えて測って保存。終わりは機械がセミ。保存は別名・両方。"""
        for no, v in ND.SEMI.items():
            self.lib.m.set_param(no, ND.AXN, v)
        self.assertEqual(self.now7(), ND.SEMI)
        self.begin()
        self.run_one("フル")
        self.assertEqual(self.log[-1][2], "フル・スケール付き")
        self.assertEqual(self.now7(), ND.FULL, "フルを測る前に、機械がフルになっていません")
        self.go_next()
        self.run_one("セミ")
        self.assertEqual(self.log[-1][2], "セミ・モーター")
        self.assertEqual(self.now7(), ND.SEMI)
        names = self.log[-1][1]
        for want in ("50015179.csv", "50015179C.csv", "50015179_再現.csv", "50015179C_再現.csv"):
            self.assertIn(want, names, names)

    # ---- 書く所の、うまくいかない時
    def to_write(self):
        self.begin()
        self.to_step("machine_in")
        self.assertFalse(self.drive_panel(stop="write"))
        p = self.d._wiz
        self.assertEqual(p.page, "write")
        self.estop(True)
        return p

    def finish_after_power(self, p):
        """電源を入れ直して読み戻す（書けていれば all_ok）。"""
        self.power_and_check(p)
        p._main()

    def test_alarm_other_than_sw0100_stops_the_trial(self):
        p = self.to_write()
        self.lib.m.alarms = list(self.lib.m.alarms) + [(500, 0, 0, "OVER TRAVEL : +X")]
        p._do_trial()
        self.pump(3)
        self.assertFalse(p.trial_ok, p._outcome)
        self.assertFalse(p.b_write.isEnabled() if hasattr(p, "b_write") else p.b_main.isEnabled(), "アラームが出ているのに書けます")
        self.assertTrue(p._outcome.get("text"), "止めた理由が出ていません")
        before = dict(self.lib.m.params)
        p._do_write()                                                   # 試しが通っていないので、押しても書かない
        self.pump(3)
        self.assertEqual(dict(self.lib.m.params), before)
        self.assertEqual(p.page, "write")

    def test_lan_lost_while_writing_then_retry(self):
        p = self.to_write()
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        m = self.day.machine
        m.cut = True                                                    # LAN が切れる
        p._do_write()
        self.pump(5)
        self.assertEqual(p.page, "write", "書けていないのに先へ進みました")
        self.assertNotEqual((p._outcome or {}).get("state"), "done")
        self.assertTrue((p._outcome or {}).get("text"), "切れた理由が出ていません")
        self.assertFalse(p._busy, "止まったまま（もう押せない）")
        m.cut = False                                                   # つなぎ直して、もう一度
        p._do_trial()
        self.pump(3)
        self.assertTrue(p.trial_ok, p._outcome)
        p._do_write()
        self.pump(3)
        self.assertEqual(p.page, "power", p._outcome)

    def test_readback_mismatch_stops_and_names_the_item(self):
        p = self.to_write()
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p._do_write()                                                   # 1回目（モーター番号）
        self.pump(3)
        self.power_and_check(p)
        p._main()
        self.pump(5)
        p._main()
        self.pump(3)
        self.assertEqual(p.page, "write")
        self.lib.sc["write_ignore"] = [2024]                            # 機械が 2024 を受けつけない（書いても読み戻すと前の値）
        p._do_trial()
        self.pump(3)
        p._do_write()
        self.pump(3)
        self.assertEqual(p.page, "write", "読み戻しが違うのに先へ進みました")
        self.assertEqual(p._outcome.get("state"), "stopped")
        self.assertIn("2024", p._outcome["text"])
        self.assertIn("読み戻し", p._outcome["text"])

    def test_lan_cut_in_the_middle_of_writing_then_write_again(self):
        """書いている途中（4件目）で LAN が切れる → つなぎ直して、もう一度［書く］: 書き終わった分は書き直さず、残りを書いて最後まで行く
        （画面の文は「全部を書き直します（書き終わった項目は同じ値なので変わりません）」）。"""
        p = self.to_write()
        for _ in range(3):                                              # 1回目（モーター番号）を書いて電源を入れ直し、2回目の一覧へ
            if (p.job or {}).get("stage1") is None and p.page == "write" and not (p.job or {}).get("stage1") and getattr(p, "_stage2", False):
                break
            p._do_trial()
            self.pump(3)
            p._do_write()
            self.pump(3)
            if (p.job or {}).get("stage1"):
                self.power_and_check(p)
                p._main()
                self.pump(5)
                p._main()
                self.pump(3)
        self.assertEqual(p.page, "write")
        self.assertFalse((p.job or {}).get("stage1"))
        p._do_trial()
        self.pump(3)
        self.assertTrue(p.trial_ok, p._outcome)
        m = self.day.machine
        n0 = len(self.lib.m.writes)
        m.cut_when = lambda mm, cmd, args: cmd == "param_write" and len(self.lib.m.writes) - n0 >= 3
        p._do_write()
        self.pump(5)
        self.assertEqual(p.page, "write", p._outcome)
        self.assertNotEqual(p._outcome.get("state"), "done")
        done = len(self.lib.m.writes) - n0
        self.assertGreaterEqual(done, 3)
        m.cut_when, m.cut = None, False                                 # つなぎ直した
        self.assertTrue(p.trial_ok)                                     # 画面は「もう一度［書く］を押してください」（試し書きは出し直さない）
        p._do_write()
        self.pump(5)
        self.assertEqual(p.page, "power", "つなぎ直して書き直しても進めません: " + str(p._outcome.get("text")))
        self.power_and_check(p)
        p._main()
        self.pump(5)
        self.assertTrue(p._checked and p._checked["all_ok"], p._checked)

if __name__ == "__main__":
    unittest.main()
