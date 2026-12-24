# -*- coding: utf-8 -*-
import shutil
import tempfile
import unittest
from pathlib import Path

from nd287_app import drive_compare as DC

FIX = Path(__file__).parent / "fixtures" / "260976K.bs"      # 総合バックラッシ MIN 13.0"


class TestDriveCompare(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.lim = {"RBS-250": 10.0}

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def put(self, name):
        shutil.copy(FIX, self.d / name)

    def test_ok_ng_edge(self):
        self.put("260976K.BS")
        self.assertEqual(DC.compare("RBS-250", "260976", 20.0, self.d, limits=self.lim)["status"], "ok")
        self.assertEqual(DC.compare("RBS-250", "260976", 23.0, self.d, limits=self.lim)["status"], "ok")   # 差10ちょうどは合格
        self.assertEqual(DC.compare("RBS-250", "260976", 23.5, self.d, limits=self.lim)["status"], "ng")
        self.assertEqual(DC.compare("rbs-250", "260976I", 3.0, self.d, limits=self.lim)["status"], "ok")

    def test_no_drive_measurement_is_not_pass(self):
        r = DC.compare("RBS-250", "261398", 10.0, self.d, limits=self.lim)
        self.assertEqual(r["status"], "none")
        self.assertIn("比べる測定が無い", r["text"])
        self.assertEqual(DC.compare("RBS-250", "261398", 10.0, None, limits=self.lim)["status"], "none")

    def test_other_serial_and_tilt_not_used(self):
        self.put("260977K.BS")
        self.put("260976KT.BS")
        self.assertEqual(DC.compare("RBS-250", "260976", 10.0, self.d, limits=self.lim)["status"], "none")

    def test_model_without_rule_and_drive_itself(self):
        self.put("260976K.BS")
        self.assertEqual(DC.compare("RWE-200", "260976", 20.0, self.d, limits=self.lim)["status"], "na")
        self.assertEqual(DC.compare("RBS-250", "260976K", 20.0, self.d, limits=self.lim)["status"], "na")
        self.assertIsNone(DC.row({"status": "na"}))

    def test_broken_file_not_pass(self):
        (self.d / "260976K.BS").write_text("x", encoding="utf-8")
        self.assertEqual(DC.compare("RBS-250", "260976", 10.0, self.d, limits=self.lim)["status"], "error")

    def test_limits_csv(self):
        p = self.d / "駆動装置比較.csv"
        p.write_text("型式,差の上限(秒)\nRBS-300,8\nRBS-250,12\n", encoding="utf-8")
        lim = DC.load_limits(p)
        self.assertEqual(lim["RBS-300"], 8.0)
        self.assertEqual(lim["RBS-250"], 12.0)
        self.assertEqual(DC.load_limits(self.d / "無い.csv")["RBS-250"], 10.0)


if __name__ == "__main__":
    unittest.main()


class TestPick(unittest.TestCase):
    """実物(12-24): 261398K-X001.BS(古い・NG印)と 261398K-1117.BS(新しい)があり、-1117 が読めず古いNG印を選んだ。"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.lim = {"RBS-250": 10.0}

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def put(self, name, mtime):
        import os
        p = self.d / name
        shutil.copy(FIX, p)
        os.utime(p, (mtime, mtime))

    def test_names(self):
        self.assertFalse(DC.is_ng_name("261398K-1117"))
        self.assertTrue(DC.is_ng_name("261398K-X001"))
        self.assertTrue(DC.is_ng_name("261398K_20261117-X2"))

    def test_prefers_non_ng_even_if_older_is_ng(self):
        self.put("261398K-X001.BS", 1000)
        self.put("261398K-1117.BS", 2000)
        r = DC.compare("RBS-250", "261398", 20.0, self.d, limits=self.lim)
        self.assertTrue(r["file"].endswith("261398K-1117.BS"), r)
        self.assertIn("相手が2つ", r["text"])
        self.assertIn("261398K-X001.BS", r["text"])

    def test_non_ng_beats_newer_ng(self):
        self.put("261398K.BS", 1000)
        self.put("261398K-X002.BS", 5000)          # 新しくてもNG印は後
        r = DC.compare("RBS-250", "261398", 20.0, self.d, limits=self.lim)
        self.assertTrue(r["file"].endswith("261398K.BS"), r)

    def test_only_ng_is_said(self):
        self.put("261398K-X001.BS", 1000)
        r = DC.compare("RBS-250", "261398", 20.0, self.d, limits=self.lim)
        self.assertIn("精度NGの印", r["text"])
