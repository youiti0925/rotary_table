# -*- coding: utf-8 -*-
"""手で打つ中身（manual_enter）。2026-12-14 ゆうさん「画面に出して手打ち・サブプロ前提」。"""
import unittest

from nd287_app import fanuc, manual_enter as ME


def _plan(**kw):
    cfg = fanuc.FanucConfig(axis="X", main_number=7900, rep_sub_number=7910, division_subs=True)
    text = fanuc.generate(cfg, rotary=True, wheel_pitch=10.0, wheel_start=0, wheel_end=360, worm_pitch=0.5,
                          worm_range=5.0, blocks=[0, 90, 180, 270], repeats=7, **kw)
    slots = [{"role": "main", "number": 7900, "label": "測定プログラム"}, {"role": "sub", "number": 7910, "label": "再現性のサブ"}]
    return {"programs": [{"text": text, "lines": {7900: "O7900：回転"}}], "slots": slots}


class TestProgramCards(unittest.TestCase):
    def test_subs_first_then_main(self):
        cards = ME.program_cards(_plan())
        self.assertEqual([c["number"] for c in cards], [7910, 7911, 7912, 7913, 7914, 7900])
        self.assertEqual(cards[-1]["role"], "main")
        self.assertTrue(all(c["role"] == "sub" for c in cards[:-1]))

    def test_lines_have_no_percent_or_eob_char(self):
        for c in ME.program_cards(_plan()):
            self.assertFalse(any(l == "%" or ";" in l for l in c["lines"]))

    def test_totals_match_signal_count(self):
        cards = ME.program_cards(_plan())
        n, lines, pts = ME.program_totals(cards)
        self.assertEqual(n, 6)
        self.assertLess(lines, 100)
        self.assertEqual(pts, 152)                              # 2×37＋2×11＋4か所×7×2

    def test_main_calls_every_sub(self):
        cards = ME.program_cards(_plan())
        main = cards[-1]["lines"]
        for no in (7911, 7912, 7913, 7914, 7910):
            self.assertTrue(any(l.startswith(f"M98P{no}L") for l in main), no)

    def test_manual_settings(self):
        s = ME.manual_settings({"fanuc_axis": "Z"}, axis="a", mcode="m81")
        self.assertEqual((s["fanuc_axis"], s["fanuc_mcode"], s["fanuc_division_subs"]), ("A", "M81", True))
        self.assertTrue(ME.mcode_ok("M80"))
        self.assertFalse(ME.mcode_ok("80"))


class TestParamRows(unittest.TestCase):
    VALS = {1815: "'00110000", "N02020": "255", 1320: "'+111.000", 1851: "12", 2084: "1", (1005, "A1"): "*******1"}

    def test_groups_order_and_zero_rows(self):
        rows = ME.param_rows(self.VALS, words={1815: "検出器"})
        order = [r["group"] for r in rows]
        self.assertEqual(order, sorted(order, key=ME.GROUP_ORDER.index))
        z = {r["no"]: r for r in rows if r["group"] == "zero"}
        self.assertEqual(sorted(z), [1850, 1851, 1852])          # 製品データに無い 1850・1852 も 0 の行として出す
        self.assertTrue(all(r["value"] == "0" for r in z.values()))   # 1851 は製品の 12 でなく 0

    def test_temp_motor_hides_motor_number(self):
        self.assertTrue(any(r["no"] == 2020 for r in ME.param_rows(self.VALS)))
        self.assertFalse(any(r["no"] == 2020 for r in ME.param_rows(self.VALS, temp_motor=True)))

    def test_bits_and_power(self):
        r = {x["no"]: x for x in ME.param_rows(self.VALS)}
        self.assertEqual(r[1815]["bits"], "00110000")
        self.assertTrue(r[1815]["power"])
        self.assertEqual(r[1005]["label"], "A1")
        self.assertEqual(r[1320]["group"], "range")
        self.assertEqual(r[1320]["value"], "+111.000")       # 先頭の ' は表示しない
        self.assertTrue(r[1851]["word"])                       # 1851 にも意味の文が出る
        self.assertIn("電源", ME.param_summary(list(r.values())))
        self.assertIn("打つのは 7 件", ME.param_summary(list(r.values())))      # 範囲の行(1320)は数えない


if __name__ == "__main__":
    unittest.main()
