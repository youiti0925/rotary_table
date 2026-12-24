# -*- coding: utf-8 -*-
"""23号機のくせの偽物の機械（A軸ではなく試験の機械の Z 軸）で、はじめてモードの「製品のモーター」「仮モーター」を、
伝票番号 → 書く → 電源 → 測る → 保存 → セミ/フルの切替 まで続けて通す（2026-12-24）。

機械の今のモーター番号（2020）= 288（前のモーター）、製品 = 285。製品のモーター: 1回目（2020 と DGPR だけ）→ 電源の入れ直し →
機械を読み直す → 2回目（残り）。仮モーター: 2020 は書かない（電源の入れ直しは残りを書いたあとの1回だけ）。
偽物: 機械・CARTO・時計。本物: はじめてモードの頁・書く処理・主画面・通しの窓。実機は未確認。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_swap_whole as W                                              # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401
from test_easy_semi import full_product                                  # noqa: E402
import test_easy_machine_in as EM                                       # noqa: E402
TestPanel = EM.TestPanel

FULL, SEMI = W.FULL, W.SEMI


class Base(W.Whole):
    said_product = True

    def panel(self, **extra):
        extra.setdefault("model", W.MODEL)
        p = super().panel(**extra)
        p.factory = lambda s: self.day.machine
        return p

    def setUp(self):
        super().setUp()
        self.lib.m.set_param(2020, "A3", "288")                          # 機械には前のモーター（288）が付いている
        (Path(self.settings["param_product_dir"]) / "R50014984.prm").write_text(
            full_product().replace('"2020","A5","","","299"', '"2020","A5","","","285"'), encoding="cp932")
        self.day.main._easy_dlg = mock.Mock()
        self.day.main.settings["efficiency_mode"] = True
        self.estop(True)

    def power_cycle(self, keep=()):
        super().power_cycle(keep)
        v = self.lib.m.params.get((2000, "A3"))                           # 電源を入れ直すと、機械は DGPR（2000 の #1）を 1 に戻す
        if v and len(v) == 8 and v[-2] == "0":
            self.lib.m.set_param(2000, "A3", v[:-2] + "1" + v[-1])

    def motor(self):
        return self.lib.m.params[(2020, "A3")]

    def to_decide(self, p, temp=None):
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertEqual(p.page, "how")
        p._how_choose("temp" if temp else "unit")
        if temp:
            kind = p.products[0]["kind"]
            lst = p.lst_tm[kind]
            lst.setCurrentRow(next(i for i in range(lst.count()) if lst.item(i).data(0x0100) == temp))
            p._main()
        TestPanel.pick(self, p, "23")
        p._main()
        p._read()
        self.assertTrue(p.rd["ok"], p.rd)
        p._main()
        self.assertEqual(p.page, "decide")
        for k, r in enumerate(list(p.rows)):
            if not r["axis"]:
                p._apply_axis(k, "Z")
        p._render()

    def finish_params(self, p):
        """書く頁から、電源の入れ直し・読み戻しまで → 測定プログラムの頁は送らずに進む。"""
        self.write_and_read(p)
        self.estop(False)
        self.power_cycle()
        p._main()
        self.assertEqual(p.page, "prog", p._outcome)                      # 測定プログラムの頁（この試験の機械には測定条件の表が無いので、ここでは送らない。
        ended = []                                                        # 測定プログラムは、下の通しの窓が送る）
        p.finished.connect(ended.append)
        p._finish()
        self.assertEqual(ended, [1])

    def measure_both(self, p_first):
        main = self.day.main
        main.set_measure_kind("フル・スケール付き")
        main.easy_carto_stage("フルクロ", False)
        main.easy_open_carto_run("Z")
        self.measure("フルクロ")
        p = self.switch_panel("semi", carto_stage=main.easy_carto_stage, carto_program=main.easy_carto_program)
        self.estop(True)
        p._main()
        self.write_and_read(p)
        self.assertEqual(self.now7(), SEMI)
        self.estop(False)
        self.power_cycle()
        p._main()
        self.assertEqual(p.page, "prog", p._outcome)
        ended = []
        p.finished.connect(ended.append)
        p._main()
        self.assertEqual(ended, [1])
        self.slots_back()
        main.set_measure_kind("セミ・モーター")
        main.easy_carto_stage("セミクロ", False)
        main.easy_open_carto_run("Z")
        self.measure("セミクロ")
        self.assertEqual(self.now7(), SEMI)


class TestProductMotor(Base):
    def test_two_stages_then_measure_save_and_swap(self):
        p = self.panel()
        self.to_decide(p)
        self.assertEqual((p.rows[0]["motor"], p.rows[0]["motor_id"], p.rows[0]["pid"]), ("product", "288", "285"))
        self.assertIn("電源の入れ直しが1回増えます", self.texts(p))
        p._main()
        self.assertEqual(p.page, "write", p._job_error)
        self.assertEqual(sorted(it["no"] for it in p.job["items"]), [2000, 2020])
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        self.assertEqual(self.motor(), "285")
        self.assertEqual(self.lib.m.params[(2024, "A3")], "0")           # 残りは、電源を入れ直すまで書かない
        self.assertNotEqual(self.now7(), FULL)
        self.estop(False)
        self.power_cycle()                                                # 1回目の電源の入れ直し（機械は DGPR を 1 に戻す）
        self.estop(True)
        p._main()                                                         # 機械を読み直して2回目へ
        self.assertEqual(p.page, "decide", (p.rd or {}).get("error"))
        self.assertIsNone(p.job["stage1"])
        p._main()
        self.assertEqual(p.page, "write")
        self.finish_params(p)
        self.assertEqual(self.motor(), "285")
        self.assertEqual(self.now7(), FULL)
        self.measure_both(p)

    def test_unreadable_machine_number_goes_the_same_way(self):
        self.lib.m.set_param(2020, "A3", "0")
        p = self.panel()
        self.to_decide(p)
        self.assertEqual((p.rows[0]["motor"], p.rows[0]["motor_cur_unread"]), ("product", True))
        p._main()
        self.assertEqual(sorted(it["no"] for it in p.job["items"]), [2000, 2020])
        p._do_trial()
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        self.assertEqual(self.motor(), "285")


class TestTempMotor(Base):
    said_product = False

    def test_temp_never_writes_2020_and_measures(self):
        p = self.panel()
        self.to_decide(p, temp="273")
        self.assertEqual(p.rows[0]["motor"], "temp")
        p._main()
        self.assertEqual(p.page, "write", p._job_error)
        self.assertIsNone(p.job["stage1"])
        self.assertNotIn(2020, [it["no"] for it in p.job["items"]])
        self.finish_params(p)
        self.assertEqual(self.motor(), "288")                             # 2020 は触らない
        self.assertEqual(self.now7(), FULL)
        self.assertTrue(p.result()["motor_temp"])
        self.measure_both(p)


if __name__ == "__main__":
    unittest.main()
