"""アプリが書き出させた RTA を、デスクトップ等に置きっぱなしにせず測定データの下へ移す（2026-12-24 ゆうさん「移動か消せよ」）。"""
import os
import tempfile
import unittest
from pathlib import Path

from nd287_app import carto_export


class TestArchive(unittest.TestCase):
    def test_moves_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as t:
            desk, root = Path(t, "Desktop"), Path(t, "測定データ")
            desk.mkdir()
            a = desk / "RBS-250_261398_ホイール.rta"
            a.write_text("1", encoding="utf-8")
            d1 = carto_export.archive_rta(a, root)
            self.assertFalse(a.exists())
            self.assertEqual(d1.parent, root / carto_export.ARCHIVE_DIR)
            self.assertIn("RBS-250_261398_ホイール", d1.name)
            self.assertEqual(d1.read_text(encoding="utf-8"), "1")
            a.write_text("2", encoding="utf-8")                      # 同じ名前・同じ分に、もう一度
            os.utime(a, (os.path.getmtime(d1), os.path.getmtime(d1)))
            d2 = carto_export.archive_rta(a, root)
            self.assertNotEqual(d1, d2)
            self.assertEqual(d1.read_text(encoding="utf-8"), "1")    # 前の物は上書きされない
            self.assertEqual(d2.read_text(encoding="utf-8"), "2")

    def test_missing_file_is_left_alone(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(carto_export.archive_rta(Path(t, "無い.rta"), Path(t, "測定データ")))


if __name__ == "__main__":
    unittest.main()
