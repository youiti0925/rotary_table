# -*- coding: utf-8 -*-
"""csv→フル/セミの値（mkprm_calc）。50015080(RTV-223,SC・1/180・αA1000S) の本物の値と1件ずつ比べる。
本物の値: セミ=12/23版、フル=同じHV・同じエンコーダのPB(50013490)と同じ（12/25 会社PC側が読んだ結果）。"""
import unittest

from nd287_app import mkprm_calc as mc

ROWS = [("ﾊﾟﾗﾒｰﾀﾄﾞｯｸﾞ(回転)", "無"), ("ﾊﾟﾗﾒｰﾀﾄﾞｯｸﾞ(傾斜)", ""), ("ﾓｰﾀ回転方向(回転)", "CCW"), ("ﾓｰﾀ回転方向(傾斜)", ""),
        ("ｵﾌﾟｼｮﾝ1(回転)", "CW"), ("ｵﾌﾟｼｮﾝ1(傾斜)", ""), ("ﾌﾙｸﾛｰｽﾞ時ｴﾝｺｰﾀﾞ(回転)", "αA1000S"), ("ﾌﾙｸﾛｰｽﾞ時ｴﾝｺｰﾀﾞ(傾斜)", ""),
        ("最小設定単位(回転)", "0.001"), ("最小設定単位(傾斜)", ""), ("最小検出単位(回転)", "0.001"), ("最小検出単位(傾斜)", ""),
        ("総減速比(回転)", "1/180"), ("総減速比(傾斜)", "")]

SEMI = {1815: "'00100000", 1821: "2000", 2000: "***0***0", 2022: "-111", 2023: "8192", 2024: "12500",
        2084: "1", 2085: "500", 2209: "*0******"}
FULL = {1815: "'00100010", 1821: "45000", 2000: "***1***0", 2018: "*******0", 2022: "-111", 2024: "69",
        2084: "9", 2085: "25", 2209: "*1******"}


def run(rows, mode, actual):
    spec = mc.spec_from_rows(rows, "回転")
    v, u = mc.compute(spec, mode)
    return mc.compare(v, u, actual), u


class T(unittest.TestCase):
    def test_semi_matches(self):
        r, u = run(ROWS, "セミ", SEMI)
        for n, (res, a, b) in r.items():
            self.assertIn(res, ("一致",), (n, a, b))

    def test_full_matches(self):
        r, u = run(ROWS, "フル", FULL)
        for n, (res, a, b) in r.items():
            if n == 2023:
                continue                      # フルの 2023 は本物の値を読んでいない（式は 8192）
            self.assertEqual(res, "一致", (n, a, b))

    def test_is_full(self):
        self.assertTrue(mc.is_full(mc.spec_from_rows(ROWS)))
        self.assertFalse(mc.is_full(mc.spec_from_rows([("ﾌﾙｸﾛｰｽﾞ時ｴﾝｺｰﾀﾞ(回転)", "")])))

    def test_unknown_not_guessed(self):
        rows = [r for r in ROWS if not r[0].startswith("ﾌﾙｸﾛｰｽﾞ")] + [("ﾌﾙｸﾛｰｽﾞ時ｴﾝｺｰﾀﾞ(回転)", "RCN226")]
        v, u = mc.compute(mc.spec_from_rows(rows), "フル")
        self.assertIn(1815, u)
        self.assertNotIn(1815, v)
        rows2 = [r if not r[0].startswith("最小設定単位") else (r[0], "0.0001") for r in ROWS]
        v, u = mc.compute(mc.spec_from_rows(rows2), "セミ")
        self.assertEqual(v, {})
        rows3 = [r if not r[0].startswith("総減速比") else (r[0], "2/7") for r in ROWS]
        self.assertEqual(mc.compute(mc.spec_from_rows(rows3), "セミ")[0], {})

    def test_dock_and_direction(self):
        rows = [r if not r[0].startswith("ﾊﾟﾗﾒｰﾀﾄﾞｯｸﾞ(回転)") else (r[0], "有") for r in ROWS]
        v, _ = mc.compute(mc.spec_from_rows(rows), "セミ")
        self.assertEqual(v[1815], "'00000000")
        rows = [r if not r[0].startswith("ﾓｰﾀ回転方向(回転)") else (r[0], "CW") for r in ROWS]
        v, _ = mc.compute(mc.spec_from_rows(rows), "フル")
        self.assertEqual((v[2022], v[2018]), ("111", "*******1"))

    def test_real_item_names(self):
        """実物の csv は「回転軸総減速比」「傾斜軸総減速比」の形（12-25 会社PCで確認）。"""
        rows = [r for r in ROWS if not r[0].startswith("総減速比")] + [("回転軸総減速比", "1/180"), ("傾斜軸総減速比", "1/90")]
        self.assertEqual(mc.spec_from_rows(rows, "回転")["総減速比"], "1/180")
        self.assertEqual(mc.spec_from_rows(rows, "傾斜")["総減速比"], "1/90")
        r, _ = run(rows, "セミ", SEMI)
        self.assertTrue(all(v[0] == "一致" for v in r.values()))

    def test_derive_from_semi_prm(self):
        d = mc.derive(mc.spec_from_rows(ROWS), SEMI)
        self.assertTrue(d["ok"], d)
        self.assertEqual((d["have"], d["target"]), ("セミ", "フル"))
        for n, v in FULL.items():
            self.assertEqual(d["values"][n], v)

    def test_derive_from_full_prm(self):
        d = mc.derive(mc.spec_from_rows(ROWS), {**FULL, 2023: "8192"})
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["values"][1821], "2000")
        self.assertEqual(d["values"][2018], mc.ABSENT)

    def test_derive_refuses_when_same_side_disagrees(self):
        bad = {**SEMI, 1821: "4000"}              # 本物の1821が計算と違う（減速比が違う機械など）
        d = mc.derive(mc.spec_from_rows(ROWS), bad)
        self.assertFalse(d["ok"])
        self.assertEqual(d["values"], {})
        self.assertIn("1821", d["reason"])

    def test_derive_refuses_without_full_encoder(self):
        rows = [r if not r[0].startswith("ﾌﾙｸﾛｰｽﾞ") else (r[0], "") for r in ROWS]
        d = mc.derive(mc.spec_from_rows(rows), SEMI)
        self.assertFalse(d["ok"])
        self.assertEqual(d["values"], {})

    def test_old_csv_units_from_prm(self):
        rows = [r for r in ROWS if not r[0].startswith("最小")]
        prm = {**SEMI, 1013: "'00000000", 1820: "2"}
        d = mc.derive(mc.spec_from_rows(rows), prm)
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["values"][1821], "45000")
        d = mc.derive(mc.spec_from_rows(rows), SEMI)      # .prm にも単位が無ければ作らない
        self.assertFalse(d["ok"])

    def test_derive_unreadable_mode(self):
        d = mc.derive(mc.spec_from_rows(ROWS), {})
        self.assertFalse(d["ok"])

    def test_tilt_pick(self):
        rows = [("ﾓｰﾀ回転方向", "CCW"), ("ﾓｰﾀ回転方向", "CW")]
        self.assertEqual(mc.spec_from_rows(rows, "回転")["ﾓｰﾀ回転方向"], "CCW")
        self.assertEqual(mc.spec_from_rows(rows, "傾斜")["ﾓｰﾀ回転方向"], "CW")


if __name__ == "__main__":
    unittest.main()
