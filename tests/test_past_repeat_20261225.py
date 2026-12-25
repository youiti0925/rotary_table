# -*- coding: utf-8 -*-
"""過去データ検索に再現（.RS/.RSK）と測定条件を出す（2026-12-25）。ヘッダだけ読む・推測で埋めない。"""
import os
import tempfile
import time
import unittest
from pathlib import Path

from nd287_app import report
from nd287_app.bs_format import format_bs, pack_dms
from nd287_app.ks_format import format_ks
from nd287_app.rs_format import format_rs


def _bs(model="RWE-200"):
    ser = {k: dict(interval=pack_dms(30), n=6, points=12, slope=0.0, acc1=1.0, acc2=2.0)
           for k in ("HR", "WR", "WL", "HL")}
    ser["WR"]["interval"] = pack_dms(6)
    ser["WR"]["points"] = 10
    ser["WR"]["n"] = 1
    return format_bs(dict(model=model, date="2026/12/01", operator="A", temperature="20",
                          series=ser, spec_min=1.0, spec_max=3.0, rows={}))


def _ks(model="RTT-457"):
    return format_ks(dict(model=model, date="2026/12/02", operator="B",
                          start_h=pack_dms(-110), start_w=pack_dms(-110), range1_start=pack_dms(0),
                          end_h=pack_dms(110), end_w=pack_dms(110), range1_end=pack_dms(90),
                          interval_h=pack_dms(5), interval_w=pack_dms(0.5),
                          acc_cw=[1, 2, 3], acc_ccw=[1, 2, 3], range_cw=[], range_ccw=[],
                          max3=[5, 5, 5], min3=[1, 1, 1], b_corr=0, p_interval=0, p_unit=0,
                          order=[1, 2, 3, 4], points_h=44, points_w=440, rows={}))


def _rs(model="RWE-200"):
    doc = dict(model=model, close="", date="2026/12/01", operator="A", repeats=3,
               blocks=[([1.0, 2.0, 1.5], [3.0, 3.5, 3.2]), ([0.0, 0.5, 1.0], [2.0, 2.2, 2.1])])
    return format_rs(doc)


class TestPastRepeat(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name) / "RWE"
        self.root.mkdir()
        now = time.time()
        for i, (name, text) in enumerate([("261001.BS", _bs()), ("261001.RS", _rs()),
                                          ("261002.BS", _bs()), ("261003CTY.KS", _ks("RWE-300"))]):
            p = self.root / name
            p.write_bytes(text.encode("cp932"))
            os.utime(p, (now - 100 + i * 10, now - 100 + i * 10))
        # 別の機番の再現だけ（新しい）
        p = self.root / "261004.RS"
        p.write_bytes(_rs().encode("cp932"))

    def tearDown(self):
        self.d.cleanup()

    def test_default_has_no_repeat(self):
        recs = report.search_inspection(self.d.name, model="RWE")
        self.assertTrue(recs)
        self.assertFalse(any("再現" in r["モード"] for r in recs))

    def test_repeat_included_and_grouped(self):
        recs = report.search_inspection(self.d.name, model="RWE", include_repeat=True)
        modes = {(r["機番"], r["モード"]) for r in recs}
        self.assertIn(("261001", "回転再現性"), modes)
        self.assertIn(("261001", "回転分割"), modes)
        order = [r["機番"] for r in recs]
        i = order.index("261001")
        self.assertEqual(order[i:i + 2], ["261001", "261001"])   # 同じ機番は隣り合う
        modes1 = [r["モード"] for r in recs if r["機番"] == "261001"]
        self.assertEqual(modes1, ["回転分割", "回転再現性"])

    def test_limit_pulls_partner(self):
        recs = report.search_inspection(self.d.name, model="RWE", include_repeat=True, limit=1)
        # 一番新しい 261004.RS を含め、同じ機番の相方が無ければ1件のまま
        self.assertEqual([r["機番"] for r in recs], ["261004"])
        recs = report.search_inspection(self.d.name, machine="261001", include_repeat=True, limit=1)
        self.assertEqual({r["モード"] for r in recs}, {"回転分割", "回転再現性"})

    def test_rs_record(self):
        r = report.record_from_rs(self.root / "261001.RS")
        self.assertEqual(r["モード"], "回転再現性")
        self.assertIn("2か所", r["条件"])
        self.assertIn("3回", r["条件"])
        self.assertEqual(r["metrics"]["再現性総合"], 1.0)
        self.assertEqual(r["metrics"]["再現性CW"], 1.0)
        self.assertNotIn("総合BL MIN", r["metrics"])       # 分割の総合BLと混ぜない

    def test_conditions_from_header(self):
        b = report.record_from_bs(self.root / "261001.BS")
        self.assertIn("ホイール 範囲360° 刻み5°", b["条件"])
        self.assertIn("ウォーム 範囲60° 刻み6°", b["条件"])
        k = report.record_from_ks(self.root / "261003CTY.KS")
        self.assertIn("ホイール -110〜110° 刻み5°", k["条件"])
        self.assertIn("ウォーム -110〜110° 刻み0.5°", k["条件"])
        self.assertIn("評価範囲 0〜90°", k["条件"])
        self.assertEqual(k["末尾"], "CTY")

    def test_compare_table_with_repeat(self):
        recs = report.search_inspection(self.d.name, model="RWE", include_repeat=True)
        cols = report.available_metrics(recs)
        headers, rows = report.build_comparison_table(recs, cols)
        self.assertEqual(len(rows), len(recs))
        labels, values = report.aggregate_series(recs, "再現性総合")
        self.assertTrue(values)


if __name__ == "__main__":
    unittest.main()


class TestPastConditions(unittest.TestCase):
    def test_tail_reads(self):
        from nd287_app import past_conditions as P
        f = dict(P.tail_facts("IC"))
        self.assertIn("仮モーター", f["モーター"])
        self.assertIn("クローズ", f["種類"])
        self.assertNotIn("クランプ", f)                    # G が無い事を「クランプなし」と書かない
        self.assertIn("クランプ", dict(P.tail_facts("KGR")))
        self.assertEqual(P.tail_facts(""), [])             # 末尾なしは何も言わない
        self.assertEqual(P.tail_facts("ZZ"), [])
        self.assertIn("表では完組", dict(P.tail_facts("TY"))["種類"])

    def test_work_record_first_then_tail(self):
        import csv, io
        from nd287_app import past_conditions as P, work_record as WR
        buf = io.StringIO()
        WR.write_section(csv.writer(buf), [
            (WR.S_COND, "測定の種類(選んだもの)", "フルクロ"),
            (WR.S_SAVE, "機番の末尾の選び", "モーター=temp／クランプ=False／種類=['close']／軸数=1／NG回数=0"),
            (WR.S_PROG, "測定プログラムの扱い", "アプリが送った")])
        rows = WR.read_section(csv.reader(io.StringIO(buf.getvalue())))
        rec = dict(末尾="IC", モード="回転分割", 条件="")
        d = dict(P.facts(rec, rows))
        self.assertIn("作業の記録", d["種類"])
        self.assertIn("クランプの選び=いいえ", d["末尾の選び"])
        self.assertIn("アプリが送った", d["プログラム"])
        self.assertIn("末尾 IC から", d["モーター"])

    def test_four_point_repeat_angles(self):
        from nd287_app import past_conditions as P
        self.assertTrue(P.repeat_angle_fact(dict(モード="回転再現性", 条件="4か所 × 7回（角度はファイルに無し）")))
        self.assertFalse(P.repeat_angle_fact(dict(モード="傾斜再現性", 条件="4か所 × 7回")))
        self.assertFalse(P.repeat_angle_fact(dict(モード="回転再現性", 条件="5か所 × 7回")))

    def test_find_csv(self):
        import tempfile
        from nd287_app import past_conditions as P, work_record as WR
        import csv
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "RWE" / "261001IC.csv"
            p.parent.mkdir()
            with open(p, "w", newline="", encoding="cp932") as f:
                w = csv.writer(f)
                w.writerow(["ND287"])
                WR.write_section(w, [(WR.S_COND, "測定の種類(選んだもの)", "フルクロ")])
            rows = P.find_work_rows(d, dict(型式="RWE-200", 機番="261001IC", モード="回転分割"))
            self.assertTrue(rows)
            self.assertEqual(P.find_work_rows(d, dict(型式="RWE-200", 機番="999", モード="回転分割")), [])
