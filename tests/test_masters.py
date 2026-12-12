# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from nd287_app.masters import (
    condition_params,
    find_entry,
    formula_minmax,
    load_conditions,
    load_judgement,
)

MASTER_DIR = Path(__file__).parent.parent / "マスタ"


class TestConditionsMaster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conditions = load_conditions(MASTER_DIR / "測定条件.csv")
        cls.judgement = load_judgement(MASTER_DIR / "合否判定.csv")

    def test_rwe200_loads(self):
        cond = find_entry(self.conditions, "RWE-200")
        self.assertEqual(cond["interval_h"], 300000)  # 30°
        self.assertEqual(cond["n_h"], 3)
        self.assertEqual(cond["div1"], 12)
        self.assertEqual(cond["div2"], 10)
        self.assertEqual(cond["order"], ["HR", "WR", "WL", "HL"])

    def test_dms(self):
        from nd287_app.masters import dms_to_deg
        self.assertAlmostEqual(dms_to_deg(111500), 11.25)
        self.assertAlmostEqual(dms_to_deg(3600), 0.6)
        self.assertAlmostEqual(dms_to_deg(120000), 12.0)
        self.assertAlmostEqual(dms_to_deg(3.6), 3.6)                  # 小数で書いた行は度のまま

    def test_rwe200_params(self):
        cond = find_entry(self.conditions, "RWE-200")
        judge = find_entry(self.judgement, "RWE-200")
        params = condition_params(cond, judge)
        # 30°×1/3 = 10°刻み
        self.assertAlmostEqual(params["wheel_pitch"], 10.0)
        # 間隔W=3000 は度分秒で 0°30′ = 0.5°、×分割数10 = 5°（2026-12-12 まで 0.3° と読み違えていた）
        self.assertAlmostEqual(params["worm_pitch"], 0.5)
        self.assertAlmostEqual(params["worm_range"], 5.0)

    def test_worm_comes_from_conditions_not_teeth(self):
        # ウォームは測定条件の間隔W基準（歯数はP補正用で測定条件には使わない）
        cond = find_entry(self.conditions, "RW-250")
        judge = find_entry(self.judgement, "RW-250")  # 歯数72があっても無関係
        params = condition_params(cond, judge)
        self.assertAlmostEqual(params["worm_pitch"], 0.5)          # 3000 = 0°30′（度分秒）
        self.assertAlmostEqual(params["worm_range"], 5.0)          # 歯72の1枚ぶん 5° とも合う
        self.assertAlmostEqual(params["wheel_pitch"], 10.0)

    def test_variant_lookup(self):
        # RB-250Ri はRi仕様（ウォーム0.15°×8、測定順 HR→HL→WR→WL）
        cond = find_entry(self.conditions, "RB-250Ri")
        self.assertEqual(cond["close"], "Ri")
        self.assertEqual(cond["interval_w"], 1500)
        self.assertEqual(cond["div2"], 8)
        self.assertEqual(cond["order"], ["HR", "HL", "WR", "WL"])
        # 無印とは別エントリ
        base = find_entry(self.conditions, "RB-250")
        self.assertEqual(base["close"], "")
        self.assertEqual(base["order"], ["HR", "WR", "WL", "HL"])

    def test_order_with_skipped_sections(self):
        # RT-222: 測定順 1,,,2 → HR→HL のみ（ウォームなし）
        cond = find_entry(self.conditions, "RT-222")
        self.assertEqual(cond["order"], ["HR", "HL"])
        # TT-200: 1,2,0,0 → HR→WR のみ（CCWなし）
        cond = find_entry(self.conditions, "TT-200")
        self.assertEqual(cond["order"], ["HR", "WR"])

    def test_unknown_model(self):
        self.assertIsNone(find_entry(self.conditions, "XX-999"))
        self.assertIsNone(find_entry(self.conditions, ""))


class TestJudgementMaster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.judgement = load_judgement(MASTER_DIR / "合否判定.csv")

    def test_formula_with_temperature(self):
        # RWE-200: MIN=-0.6α+24, MAX=-1.3α+80
        judge = find_entry(self.judgement, "RWE-200")
        mn, mx = formula_minmax(judge, 26.0)
        self.assertAlmostEqual(mn, -0.6 * 26 + 24)   # 8.4
        self.assertAlmostEqual(mx, -1.3 * 26 + 80)   # 46.2
        # 温度が変わると規格が変わる
        mn20, mx20 = formula_minmax(judge, 20.0)
        self.assertAlmostEqual(mn20, 12.0)
        self.assertAlmostEqual(mx20, 54.0)

    def test_constant_spec_when_a_empty(self):
        # RBS-160: A空欄 → 温度に依らず 5〜15
        judge = find_entry(self.judgement, "RBS-160")
        self.assertEqual(formula_minmax(judge, 10.0), (5.0, 15.0))
        self.assertEqual(formula_minmax(judge, 30.0), (5.0, 15.0))

    def test_no_spec_returns_none(self):
        # RT-122: MIN/MAXすべて空欄 → 規格なし
        judge = find_entry(self.judgement, "RT-122")
        self.assertIsNone(formula_minmax(judge, 20.0))
        self.assertIsNone(formula_minmax(None, 20.0))
        self.assertIsNone(formula_minmax(find_entry(self.judgement, "RWE-200"), None))

    def test_slope_specs(self):
        judge = find_entry(self.judgement, "RWE-200")
        self.assertEqual(judge["slope_h"], 4.0)
        self.assertEqual(judge["slope_w"], 7.0)
        judge = find_entry(self.judgement, "RTH-538")
        self.assertEqual(judge["slope_h"], 3.0)
        self.assertEqual(judge["slope_w"], 5.0)

    def test_teeth(self):
        self.assertEqual(find_entry(self.judgement, "RW-250")["teeth"], 72.0)
        self.assertIsNone(find_entry(self.judgement, "RWE-200")["teeth"])

    def test_variant_with_multi_axis(self):
        # RN-100N（多軸N）は表示名キーでも引ける
        judge = find_entry(self.judgement, "RN-100N")
        self.assertEqual(judge["multi"], "N")
        self.assertEqual(judge["teeth"], 36.0)

    def test_close_variant_falls_back_to_base(self):
        # .BSの型式 RW-250R（クローズR）は専用行が無いのでベース RW-250 で引く
        base = find_entry(self.judgement, "RW-250")
        variant = find_entry(self.judgement, "RW-250R")
        self.assertIsNotNone(variant)
        self.assertEqual(variant["model"], "RW-250")
        self.assertEqual(formula_minmax(variant, 26.0), formula_minmax(base, 26.0))
        self.assertEqual(tuple(round(x, 1) for x in formula_minmax(variant, 26.0)),
                         (8.4, 46.2))



class TestUserConditions(unittest.TestCase):
    def test_rotary_roundtrip(self):
        import os, tempfile
        from nd287_app.masters import (ROTARY_USER_FIELDS, load_user_conditions,
                                       upsert_user_condition, user_condition_params,
                                       delete_user_condition)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ur.csv")
            upsert_user_condition(path, ROTARY_USER_FIELDS, {
                "型式": "RX-100", "ホイール刻み": "10", "ウォーム刻み": "0.5",
                "ウォーム範囲": "5", "ウォーム開始": "0"})
            recs = load_user_conditions(path, ROTARY_USER_FIELDS)
            self.assertIn("RX-100", recs)
            p = user_condition_params(recs["RX-100"], tilt=False)
            self.assertAlmostEqual(p["wheel_pitch"], 10.0)
            self.assertAlmostEqual(p["worm_range"], 5.0)
            self.assertTrue(delete_user_condition(path, ROTARY_USER_FIELDS, "RX-100"))
            self.assertEqual(load_user_conditions(path, ROTARY_USER_FIELDS), {})

    def test_tilt_params(self):
        from nd287_app.masters import TILT_USER_FIELDS, user_condition_params
        rec = {"型式": "TX-1", "開始角度": "-30", "終了角度": "120", "刻み": "10",
               "ウォーム刻み": "0.5", "ウォーム範囲": "5", "ウォーム開始": "0"}
        p = user_condition_params(rec, tilt=True)
        self.assertAlmostEqual(p["wheel_start"], -30.0)
        self.assertAlmostEqual(p["wheel_end"], 120.0)
        self.assertAlmostEqual(p["wheel_pitch"], 10.0)

    def test_repeat_roundtrip(self):
        import os
        import tempfile
        from nd287_app.masters import (REPEAT_USER_FIELDS, load_user_conditions,
                                       upsert_user_condition)
        self.assertEqual(REPEAT_USER_FIELDS,
                         ["型式", "ブロック数", "回数", "再現開始", "再現終了"])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rep.csv")
            upsert_user_condition(path, REPEAT_USER_FIELDS, {
                "型式": "RX-9", "ブロック数": "6", "回数": "5",
                "再現開始": "0", "再現終了": "300"})
            recs = load_user_conditions(path, REPEAT_USER_FIELDS)
            self.assertEqual(recs["RX-9"]["ブロック数"], "6")
            self.assertEqual(recs["RX-9"]["再現終了"], "300")


class TestMasterStatus(unittest.TestCase):
    def test_missing_masters_detects_bad_paths(self):
        from nd287_app.masters import load_masters, missing_masters
        bad = {"conditions_csv": "マスタ/NOPE.csv", "judgement_csv": "/x/NOPE2.csv"}
        labels = [label for label, _ in missing_masters(bad)]
        self.assertIn("測定条件CSV", labels)
        self.assertIn("合否判定CSV", labels)
        # 欠けても load_masters は落ちず、空 dict を返す
        m = load_masters(bad)
        self.assertEqual(m["conditions"], {})
        self.assertEqual(m["judgement"], {})

    def test_present_masters_not_flagged(self):
        from nd287_app.masters import missing_masters
        # 既定（マスタ/測定条件.csv・合否判定.csv は存在）→ 欠落なし
        self.assertEqual(missing_masters({}), [])


if __name__ == "__main__":
    unittest.main()
