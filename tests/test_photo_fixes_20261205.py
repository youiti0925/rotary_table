# -*- coding: utf-8 -*-
"""操作の流れの写真（2026-12-05 TWA-160・23号機）で見つかった不具合の試験。"""
import struct
import unittest

from nd287_app import easy_flow, wizard_programs as WP
from nd287_app import focas_helper as H


class TestProgramAxis(unittest.TestCase):
    """1. 測定プログラムは、アプリが決めた軸を動かす（設定に残った Z ではなく）。"""
    def test_rotary_uses_the_rotary_axis(self):
        axes = [("傾斜", "X"), ("回転", "Y")]
        self.assertEqual(WP.program_axis(axes, False), "Y")
        self.assertEqual(WP.program_axis(axes, True), "X")

    def test_single_product(self):
        self.assertEqual(WP.program_axis([("回転", "b")], False), "B")
        self.assertEqual(WP.program_axis([("", "C")], True), "C")

    def test_undecided(self):
        self.assertEqual(WP.program_axis([], False), "")
        self.assertEqual(WP.program_axis([("", "X"), ("", "Y")], False), "")

    def test_plan_program_moves_the_decided_axis(self):
        from nd287_app import fanuc
        cfg = WP._cfg(dict(fanuc_axis="Y"), 7900, 7910)
        self.assertEqual(cfg.axis, "Y")
        plan = WP.make_plan({"fanuc_axis": "Z"}, {}, "XX", ["回転"], axes=[("傾斜", "X"), ("回転", "Y")])
        self.assertEqual(plan.get("axis"), "Y")
        plan = WP.make_plan({"fanuc_axis": "Z"}, {}, "XX", ["回転", "傾斜"], tilt=False, axes=[("", "X"), ("", "Y")])
        self.assertTrue(any("どの軸を動かす" in p for p in plan["problems"]))
        self.assertIsNotNone(fanuc)


class TestCondCheckSkipped(unittest.TestCase):
    """4. はじめてモード: 型式は受注伝票番号から入るので、先に型式を聞かない。"""
    st = easy_flow.OFFLINE

    def test_model_empty_and_machine_in_ahead(self):
        self.assertFalse(easy_flow.needed("cond_check", self.st, {"cond_missing": True}))

    def test_model_entered(self):
        self.assertTrue(easy_flow.needed("cond_check", self.st, {"cond_missing": False}))

    def test_all_by_hand_still_asks(self):
        self.assertTrue(easy_flow.needed("cond_check", self.st,
                                         {"cond_missing": True, "params": "manual", "prog": "manual"}))
        self.assertTrue(easy_flow.needed("cond_check", self.st, {"cond_missing": True, "skip_machine": True}))


class TestRealDecimals(unittest.TestCase):
    """6. 機械の今の値が小数1桁でも、9999.999 を丸めずに書ける。"""
    def test_write_decimals(self):
        self.assertEqual(H.write_decimals(1, "9999.999"), 3)
        self.assertEqual(H.write_decimals(3, "-1.0"), 3)
        self.assertEqual(H.write_decimals(1, "8000.0005"), 3)       # 3桁まで: 4桁の値は丸めずに断る
        self.assertEqual(H.write_decimals(-1, "1.5"), -1)           # 負の桁は今までどおり断る
        self.assertEqual(H.encode_param_value("real", "9999.999", H.write_decimals(1, "9999.999")),
                         struct.pack("<ii", 9999999, 3))


if __name__ == "__main__":
    unittest.main()
