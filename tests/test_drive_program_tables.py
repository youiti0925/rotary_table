# -*- coding: utf-8 -*-
"""駆動装置の測定プログラム番号の表（写真3枚の読み起こし。2026-12-20）の試験。"""
import tempfile
import unittest
from pathlib import Path

from nd287_app import drive_program_tables as T
from nd287_app import drive_programs as DP


class TestTables(unittest.TestCase):
    def test_vertical_lookup_matches_the_photo(self):
        self.assertEqual(T.vertical(40, 1, False, "CW"), 100)
        self.assertEqual(T.vertical(40, 1, False, "CCW"), 110)
        self.assertEqual(T.vertical(40, 1, True, "CW"), 200)
        self.assertEqual(T.vertical(180, 1, True, "CCW"), 218)
        self.assertEqual(T.vertical(72, 2, False, "CW"), 301)
        self.assertEqual(T.vertical(90, 2, True, "CCW"), 412)
        self.assertIsNone(T.vertical(45, 2, True, "CW"))          # 「−」（2枚毎測定は無い）
        self.assertIsNone(T.vertical(99, 1))                     # 表に無い歯数は推測しない

    def test_mid2_and_mid1_lookup(self):
        self.assertEqual(T.mid2(36, 1, 36, "A"), 101)
        self.assertEqual(T.mid2(36, 1, 36, "B"), 105)
        self.assertEqual(T.mid2(72, 2, 36, "B"), 63)
        self.assertIsNone(T.mid2(120, 1, 120, "A"))              # 手書きで読めない行は入れていない
        self.assertEqual(T.mid1("RBA-250", "A"), 72)
        self.assertEqual(T.mid1("RBA-250", "B"), 27)
        self.assertEqual(T.mid1("RN-100", "A"), 101)
        self.assertIsNone(T.mid1("RZ-161"))                      # ワークNo が「***」
        self.assertIsNone(T.mid1("XYZ-1"))

    def test_the_photos_agree_with_each_other(self):
        """写真1（型式→A・B）と写真2（歯数・乗数・枚数→A・B）で、同じ組み合わせは同じ番号。"""
        pairs = {(a, b) for t, m, c, a, b in T.MID2 if b is not None}
        for model, (a, b, _t) in T.MID1.items():
            self.assertIn((a, b), pairs | {(72, 27), (60, 6)}, model)

    def test_seed_rows_are_valid_and_unique(self):
        rows = T.seed_rows()
        keys = [(r["area"], r["number"]) for r in rows]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(r["area"] in DP.AREAS for r in rows))
        self.assertEqual({r["area"] for r in rows}, set(DP.AREAS))
        self.assertEqual(DP.clean(rows)[0:0], [])
        self.assertEqual(len(DP.clean(rows)), len(rows))          # 画面の表の整え（番号 1〜9999）を通る

    def test_load_adds_builtin_rows_but_keeps_edited_ones(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            self.assertEqual(DP.load(p), [])
            self.assertTrue(DP.load(p, builtin=True))
            DP.save(p, [{"area": "中間分割縦", "number": 103, "cond": "直した文"}])
            rows = DP.load(p, builtin=True)
            self.assertEqual([r["cond"] for r in rows if r["area"] == "中間分割縦" and r["number"] == 103], ["直した文"])

    def test_unsure_teeth_are_never_chosen_automatically(self):
        """ウォーム2条の歯数 44・45 は写真で読み切れない（ゆうさん待ち）: 自動では選ばず、画面には「要確認」と出す。"""
        self.assertIsNone(T.vertical(44, 2, False, "CW"))
        self.assertIsNone(T.vertical(45, 2, False, "CCW"))
        rows = [r for r in T.seed_rows() if r["area"] == "中間分割縦" and r["cond"].startswith("ウォーム2条 歯数4")]
        self.assertTrue(rows)
        self.assertTrue(all("要確認" in r["cond"] for r in rows), rows)
        self.assertEqual(T.vertical(120, 1, False, "CW"), 106)    # 120歯は早見表から（手書きの3000は使わない）
        self.assertEqual(T.vertical(120, 1, False, "CCW"), 116)

    def test_teeth_of(self):
        self.assertEqual(T.teeth_of("ウォーム1条 歯数72 全歯測定 CW"), 72)
        self.assertIsNone(T.teeth_of("ウォーム1条 編集用 全歯測定 CW"))


if __name__ == "__main__":
    unittest.main()
