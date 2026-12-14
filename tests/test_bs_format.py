# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from nd287_app.analysis import summarize
from nd287_app.bs_format import (
    data_to_doc,
    doc_to_data,
    format_bs,
    join_dms,
    pack_dms,
    parse_bs,
    split_dms,
    unpack_dms,
)

FIXTURE = Path(__file__).parent / "fixtures" / "260976K_fragment.bs"


class TestDmsColumns(unittest.TestCase):
    def test_split_dms(self):
        self.assertEqual(split_dms(40.0), (40.0, 0.0, 0.0))
        d, m, s = split_dms(39.0 + 59 / 60 + 59.5 / 3600)
        self.assertEqual((d, m), (39.0, 59.0))
        self.assertAlmostEqual(s, 59.5, places=6)

    def test_join_dms(self):
        self.assertAlmostEqual(join_dms(39.0, 59.0, 59.5), 39.0 + 59 / 60 + 59.5 / 3600)
        self.assertAlmostEqual(join_dms(0.0, 30.0, 0.0), 0.5)

    def test_roundtrip_no_60_seconds(self):
        d, m, s = split_dms(10.0 - 1e-10)
        self.assertEqual((d, m, s), (10.0, 0.0, 0.0))

    def test_pack_dms_carries_rounded_seconds(self):
        # 2°00'59.6" は 2°01'00" へ繰り上げ（以前は 20060 という不正DMSになった）
        self.assertEqual(pack_dms(2.0 + 59.6 / 3600.0), 20100)
        self.assertEqual(pack_dms(0.5), 3000)      # 通常値は従来どおり
        self.assertEqual(pack_dms(30.0), 300000)
        self.assertEqual(pack_dms(1.0 - 0.4 / 3600.0), 10000)  # 59.6分→1°へも繰り上げ

    def test_unpack_dms(self):
        # pack_dms の逆変換（.KS評価範囲の読み戻しに使用）
        self.assertAlmostEqual(unpack_dms(223000), 22.5)     # 22°30'00"
        self.assertAlmostEqual(unpack_dms(3000), 0.5)        # 0°30'00"
        self.assertAlmostEqual(unpack_dms(900000), 90.0)
        self.assertAlmostEqual(unpack_dms(-1800000), -180.0)
        self.assertAlmostEqual(unpack_dms(0), 0.0)
        for deg in (0.0, 0.5, 22.5, 90.5, 110.0, -30.0):
            self.assertAlmostEqual(unpack_dms(pack_dms(deg)), deg, places=6)


class TestParseRealFile(unittest.TestCase):
    """実物の260976K.BS（61行で完結）が正しく読めること"""

    @classmethod
    def setUpClass(cls):
        cls.text = FIXTURE.read_text(encoding="utf-8")
        cls.doc = parse_bs(cls.text)

    def test_header(self):
        self.assertEqual(self.doc["model"], "RW-250R")
        self.assertEqual(self.doc["date"], "2026/06/11")
        self.assertEqual(self.doc["operator"], "ODA")
        self.assertEqual(self.doc["temperature"], "26")
        self.assertEqual(self.doc["spec_min"], 10.0)
        self.assertEqual(self.doc["spec_max"], 24.0)

    def test_series_params(self):
        hr = self.doc["series"]["HR"]
        self.assertEqual(hr["interval"], 300000)  # 30°（0.0001°単位）
        self.assertEqual(hr["n"], 3)
        self.assertEqual(hr["points"], 12)        # 12×3=36区間+閉じ点=37行
        self.assertEqual(hr["slope"], -4.0)
        self.assertEqual(hr["acc1"], 7.5)
        wr = self.doc["series"]["WR"]
        self.assertEqual(wr["points"], 10)

    def test_block_row_counts(self):
        # 1行にCWとCCWの両方が入るので、ブロックはホイールとウォームの2つ
        self.assertEqual(len(self.doc["rows"]["wheel"]), 12 * 3 + 1)
        self.assertEqual(len(self.doc["rows"]["worm"]), 10 * 1 + 1)

    def test_row_holds_both_directions(self):
        # 40°の行: CW測定 39°59'59.5"、CCW測定 40°00'17.5"
        row = self.doc["rows"]["wheel"][4]
        self.assertEqual(row[0], 40.0)
        self.assertEqual((row[1], row[2], row[3]), (39.0, 59.0, 59.5))
        self.assertEqual((row[4], row[5], row[6]), (40.0, 0.0, 17.5))

    def test_closing_point_wraps_to_zero(self):
        # 360°の行: CCW測定値はカウンタ表示どおり 0°00'15.5"
        row = self.doc["rows"]["wheel"][36]
        self.assertEqual(row[0], 360.0)
        self.assertEqual((row[4], row[5], row[6]), (0.0, 0.0, 15.5))

    def test_roundtrip_byte_identical(self):
        """読み込み→書き出しで実物と一字一句一致すること（完全互換の要）"""
        regenerated = format_bs(self.doc, newline="\n")
        self.assertEqual(regenerated, self.text)


class TestFullRealFile(unittest.TestCase):
    """実物の完全な 260976K.BS（回転分割・全61行）がバイト一致で往復すること"""

    FULL = Path(__file__).parent / "fixtures" / "260976K.bs"

    @classmethod
    def setUpClass(cls):
        cls.text = cls.FULL.read_text(encoding="utf-8")
        cls.doc = parse_bs(cls.text)

    def test_header(self):
        self.assertEqual(self.doc["model"], "RW-250R")
        self.assertEqual(self.doc["spec_min"], 10.0)
        self.assertEqual(self.doc["spec_max"], 24.0)

    def test_roundtrip_byte_identical(self):
        # 読み込み→書き出しで実物と完全一致（ロード→セーブで崩れない）
        self.assertEqual(format_bs(self.doc, newline="\n"), self.text)

    def test_measure_save_byte_identical(self):
        # 測定→セーブ(data_to_doc)で旧アプリ実物と完全バイト一致すること。
        # 主点グリッド(n/主点数/間隔=DDMMSSパック)・傾き・精度1/2 まで含む。
        # 2行目 interval: ホイール30°→300000、ウォーム0.5°=30'00"→3000。
        data = doc_to_data(self.doc)
        rebuilt = data_to_doc(
            data, summarize(data, 0.0), model="RW-250R", date="2026/06/11",
            operator="ODA", temperature="26", spec_min=10.0, spec_max=24.0,
            wheel_n=3, worm_n=1)
        self.assertEqual(format_bs(rebuilt, newline="\n"), self.text)
        lines = format_bs(rebuilt, newline="\n").splitlines()
        self.assertEqual(lines[2], "300000,3000,3000,300000")  # 主点間隔(DDMMSS)
        self.assertEqual(lines[3], "3,1,1,3")                  # 主点ステップ
        self.assertEqual(lines[4], "12,10,10,12")              # 主点数


class TestConversion(unittest.TestCase):
    """アプリの測定データ形式との相互変換"""

    @classmethod
    def setUpClass(cls):
        cls.text = FIXTURE.read_text(encoding="utf-8")
        cls.doc = parse_bs(cls.text)
        cls.data = doc_to_data(cls.doc)

    def test_series_lengths_and_order(self):
        self.assertEqual(len(self.data["wheel_cw"][0]), 37)
        self.assertEqual(len(self.data["wheel_ccw"][0]), 37)
        self.assertEqual(len(self.data["worm_cw"][0]), 11)
        # CCWは測定順（降順）
        self.assertEqual(self.data["wheel_ccw"][0][0], 360.0)
        self.assertEqual(self.data["wheel_ccw"][0][-1], 0.0)

    def test_summary_matches_old_app(self):
        summary, _ = summarize(self.data)
        # 旧アプリのヘッダ: HR傾=-4（CW偏差の360°-0°差）→ こちらの定義では昇順なので同じ
        self.assertAlmostEqual(summary["wheel_cw"]["slope"], -4.0, places=6)
        # バックラッシ（CCW-CW）はファイル実データの13.0〜20.0の範囲
        # （最小は210°: +2.0→+15.0、最大は70°: -2.0→+18.0）
        self.assertAlmostEqual(summary["wheel_backlash"]["min"], 13.0, places=6)
        self.assertAlmostEqual(summary["wheel_backlash"]["max"], 20.0, places=6)
        # 閉じ点の巻き戻り（360°でCCW=0°00'15.5"）が偏差+15.5"として扱われる
        # （±180°正規化が無いと-129万秒になる）
        self.assertLess(abs(summary["wheel_ccw"]["pp"]), 100.0)

    def test_data_rows_roundtrip(self):
        """変換→逆変換でデータ行（13行目以降）が実物と完全一致すること"""
        summary, _ = summarize(self.data)
        doc2 = data_to_doc(
            self.data,
            summary,
            model=self.doc["model"],
            date=self.doc["date"],
            operator=self.doc["operator"],
            temperature=self.doc["temperature"],
            spec_min=self.doc["spec_min"],
            spec_max=self.doc["spec_max"],
        )
        original_data_lines = self.text.splitlines()[13:]
        regenerated_data_lines = format_bs(doc2, newline="\n").splitlines()[13:]
        self.assertEqual(regenerated_data_lines, original_data_lines)

    def test_header_slopes_match_old_app(self):
        summary, _ = summarize(self.data)
        doc2 = data_to_doc(self.data, summary, model="x", date="d", operator="o",
                           temperature="26")
        # 旧アプリの傾: HR=-4, WR=1, WL=0, HL=1
        self.assertEqual(doc2["series"]["HR"]["slope"], -4)
        self.assertEqual(doc2["series"]["WR"]["slope"], 1)
        self.assertEqual(doc2["series"]["WL"]["slope"], 0)
        self.assertEqual(doc2["series"]["HL"]["slope"], 1)

    def test_closed_measure_does_not_correct_slope(self):
        """クローズ（フルクロ）は傾き補正をしない（作業標準「出た値をそのまま使う」2026-12-14 利用者）: 精度2は素のPP。"""
        summary, _ = summarize(self.data)
        kw = dict(model="x", date="d", operator="o", temperature="26", wheel_n=3, worm_n=1)
        semi = data_to_doc(self.data, summary, **kw)
        closed = data_to_doc(self.data, summary, closed=True, **kw)
        diff = 0
        for sec in ("HR", "WR", "WL", "HL"):
            self.assertGreaterEqual(closed["series"][sec]["acc2"], semi["series"][sec]["acc2"], sec)
            self.assertEqual(closed["series"][sec]["acc1"], semi["series"][sec]["acc1"], sec)   # 主点精度は同じ
            diff += closed["series"][sec]["acc2"] != semi["series"][sec]["acc2"]
        self.assertGreater(diff, 0)          # 補正で小さくなる系列が、補正なしでは大きいまま

    def test_old_app_parity_all_12_values(self):
        """260976K.BS: 傾・精度1・精度2の全12値が旧アプリの計算結果と一致すること

        精度1 = 主点（間隔グリッド）のPP、
        精度2 = min(素のPP, 傾き補正後PP) を0.5"刻みに丸め
        """
        summary, _ = summarize(self.data)
        doc2 = data_to_doc(self.data, summary, model="x", date="d", operator="o",
                           temperature="26", wheel_n=3, worm_n=1)
        expected = {
            "HR": (-4, 7.5, 6.5),
            "WR": (1, 6.0, 5.5),
            "WL": (0, 2.5, 2.5),
            "HL": (1, 5.0, 6.0),
        }
        for section, (slope, acc1, acc2) in expected.items():
            series = doc2["series"][section]
            self.assertEqual(series["slope"], slope, section)
            self.assertAlmostEqual(series["acc1"], acc1, places=6, msg=section)
            self.assertAlmostEqual(series["acc2"], acc2, places=6, msg=section)


if __name__ == "__main__":
    unittest.main()
