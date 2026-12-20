# -*- coding: utf-8 -*-
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from nd287_app import controllers, motor_rules as mr

ROOT = Path(__file__).resolve().parent.parent
MASTER = str(ROOT / "マスタ" / "制御装置マスタ.csv")


def _units(cands):
    return sorted(str(c.unit) for c, _a in cands)


class TestMotorRules(unittest.TestCase):
    def setUp(self):
        self.ctls = controllers.load_controllers(MASTER)
        self.cands = [(c, []) for c in self.ctls]

    def test_default_d_and_b(self):
        rules = mr.load_rules(None)
        out, used = mr.apply(self.cands, ["αiF12/4000-D"], rules)
        self.assertEqual(_units(out), ["32", "35"])             # 31・84 は RTT-213,215 のときだけ（表: Dﾓｰﾀ可）
        out, used = mr.apply(self.cands, ["αiF12/4000-D"], rules, product_models=["RTT-213"])
        self.assertEqual(_units(out), ["31", "32", "35", "84"])
        out, used = mr.apply(self.cands, ["αiS8/4000-B"], rules)
        self.assertEqual(len(out), len(self.cands))      # 根拠が「推測」の -B 規則では絞らない（DiS-B が0台になった不具合 12-19）
        self.assertEqual(used, [])
        out, used = mr.apply(self.cands, ["αiS8/4000", "DiS 100"], rules)
        self.assertEqual(len(out), len(self.cands))
        self.assertEqual(used, [])

    def test_b_rule_not_for_400v_and_d_only_models(self):
        rules = mr.load_rules(None)
        out, used = mr.apply(self.cands, ["αiS12/4000HV-B"], rules, voltage="400V")
        self.assertEqual(len(out), len(self.cands))                 # 400V の -B は CNC で絞らない
        self.assertEqual(used, [])
        newc = controllers.Controller("91", cnc="35i-MB", caps={"X": "20A"}, d_drive="○ RTT-213,215のみ")
        c2 = [(newc, [])]
        self.assertEqual(len(mr.apply(c2, ["αiF4/5000-D"], rules, product_models=["RTT-213"])[0]), 1)
        self.assertEqual(len(mr.apply(c2, ["αiF4/5000-D"], rules, product_models=["RTT-215,AB"])[0]), 1)
        self.assertEqual(len(mr.apply(c2, ["αiF4/5000-D"], rules, product_models=["RTT-311"])[0]), 0)

    def test_senyouki_and_400v_only_400v_units(self):
        from nd287_app import seiban_flow as sf
        c85 = [c for c in self.ctls if str(c.unit) == "85"][0]
        self.assertTrue(sf.only_model_ok(c85, ["RTT-311,AA"]))
        self.assertTrue(sf.only_model_ok(c85, ["RTT-312"]))
        self.assertFalse(sf.only_model_ok(c85, ["RTT-112"]))
        self.assertFalse(sf.only_model_ok(c85, []))
        c31 = [c for c in self.ctls if str(c.unit) == "31"][0]
        self.assertTrue(all(sf.only_model_ok(c31, [m]) for m in ("RTH-421", "RTT-213,AA", "RTT-215,AB")))
        self.assertTrue(all(sf.only_model_ok(c31, [m]) for m in ("RTT-112,JB", "RTT-113", "RTT-210", "RTT-311", "RTT-312")))   # 表の駆動装置欄で31号機が載っている型式
        self.assertFalse(sf.only_model_ok(c31, ["RTT-219"]))
        self.assertTrue(sf.only_model_ok([c for c in self.ctls if str(c.unit) == "23"][0], ["RTT-112"]))   # 専用型式が空なら誰でも
        got = sf.capable_controllers(self.ctls, ["40A"], "400V")        # 400V品は400V号機だけ（読み替えで200V号機に出さない）
        self.assertEqual(sorted(str(c.unit) for c, _a in got), ["27", "28", "33", "34", "35"])

    def test_shipped_csv_equals_default(self):
        rules = mr.load_rules(str(ROOT / "マスタ" / "モーター規則.csv"))
        self.assertEqual([(r["末尾"], r["見る列"], r["条件"], r["根拠"]) for r in rules],
                         [(r["末尾"], r["見る列"], r["条件"], r["根拠"]) for r in mr.DEFAULT_RULES])

    def test_edit_and_new_controller_follow_the_table(self):
        newc = controllers.Controller("90", cnc="0i-MF Plus", caps={"X": "20A"}, d_drive="○")
        cands = self.cands + [(newc, [])]
        out, _ = mr.apply(cands, ["αiF2/5000-D"], mr.load_rules(None))
        self.assertIn("90", _units(out))               # マスタに○で足した新しい制御装置は、コードを直さず -D の候補に入る
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.csv"
            mr.save_rules(p, [{"末尾": "B", "見る列": "-Bなめらか補正", "条件": "○", "根拠": "マスタ", "説明": ""}])
            out, used = mr.apply(cands, ["x-B"], mr.load_rules(p))
        self.assertEqual(_units(out), ["32", "33", "34", "35"])
        self.assertEqual(used[0]["根拠"], "マスタ")

    def test_controller_edit_keeps_amps_and_flags(self):
        import nd287_app.gui as G
        from PySide6 import QtWidgets
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        c = controllers.Controller("99", cnc="35i-MB", caps={"X": "20A"}, amps={"X": "A06B-6240-H206"},
                                   b_corr="○", d_drive="○")
        d = G.ControllerEditDialog(None, c)
        d._accept()
        r = d.result_controller
        self.assertEqual((r.amps.get("X"), r.b_corr, r.d_drive), ("A06B-6240-H206", "○", "○"))
