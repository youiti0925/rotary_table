# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from nd287_app import drive_programs as DP


class TestDrivePrograms(unittest.TestCase):
    def test_missing_file_is_empty(self):
        self.assertEqual(DP.load(Path(tempfile.mkdtemp()) / "none.csv"), [])

    def test_clean_save_load_roundtrip(self):
        rows = DP.clean([{"area": "中間分割縦", "number": "O9003", "cond": "10°"}, {"area": "中間分割1", "number": "9001", "cond": ""},
                         {"area": "どこか", "number": "1"}, {"area": "中間分割1", "number": "x"}, {"area": "中間分割1", "number": "9001", "cond": "後勝ち"}])
        self.assertEqual([(r["area"], r["number"]) for r in rows], [("中間分割1", 9001), ("中間分割縦", 9003)])
        self.assertEqual(rows[0]["cond"], "後勝ち")
        p = Path(tempfile.mkdtemp()) / "m" / "d.csv"
        DP.save(p, rows)
        self.assertEqual(DP.load(p), rows)
        self.assertEqual([r["number"] for r in DP.programs_for(rows, "中間分割縦")], [9003])


if __name__ == "__main__":
    unittest.main()
