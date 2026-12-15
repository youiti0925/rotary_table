# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from nd287_app import drive_programs as DP


class TestCheckAndDiff(unittest.TestCase):
    def test_check_gives_reasons(self):
        rows = [{"area": "中間分割縦", "number": "9001", "cond": "a"}, {"area": "ほげ", "number": "1", "cond": ""},
                {"area": "中間分割1", "number": "abc", "cond": ""}, {"area": "中間分割1", "number": "20000", "cond": ""},
                {"area": "中間分割縦", "number": "O9001", "cond": "b"}, {"area": "", "number": "", "cond": ""}]
        keep, probs = DP.check(rows)
        self.assertEqual(keep, [{"area": "中間分割縦", "number": 9001, "cond": "b"}])
        self.assertEqual(len(probs), 4)                      # 空の行は理由に出ない
        self.assertTrue(any("エリア「ほげ」" in p for p in probs))
        self.assertTrue(any("同じです" in p for p in probs))

    def test_parse_paste_tab_and_csv(self):
        t = "エリア\tプログラム番号\t測定条件（中身）\n中間分割1\t9001\t10度ごと\n中間分割縦,9002,5度\n\n"
        rows = DP.parse_paste(t)
        self.assertEqual([r["number"] for r in rows], ["9001", "9002"])
        self.assertEqual(rows[0]["cond"], "10度ごと")

    def test_diff_and_history(self):
        old = [{"area": "中間分割1", "number": 1, "cond": "a"}, {"area": "中間分割1", "number": 2, "cond": "b"}]
        new = [{"area": "中間分割1", "number": 1, "cond": "A"}, {"area": "中間分割縦", "number": 3, "cond": "c"}]
        a, c, r = DP.diff(old, new)
        self.assertEqual((len(a), len(c), len(r)), (1, 1, 1))
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.csv"
            self.assertEqual(DP.append_history(h, old, new, "管理", "PC", "t"), 3)
            self.assertEqual(DP.append_history(h, new, new, "管理", "PC", "t"), 0)
            self.assertEqual(len(h.read_text(encoding="utf-8-sig").splitlines()), 4)     # 見出し＋3行


class TestDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_read_only_until_admin_and_save_writes_history(self):
        from nd287_app.drive_programs_ui import DriveProgramsDialog
        with tempfile.TemporaryDirectory() as d:
            st = {"drive_programs_csv": str(Path(d) / "マスタ" / "駆動装置プログラム.csv"), "admin_password": "pw"}
            dlg = DriveProgramsDialog(st, Path(d), "", None)
            self.assertFalse(dlg.b_save.isEnabled())
            dlg.who = "管理"
            dlg._apply_enabled()
            self.assertTrue(dlg.b_save.isEnabled())
            dlg.load_text("中間分割縦\t9001\t5度ごと\nほげ\t1\t")
            self.assertTrue(dlg.save(confirm=False))
            self.assertEqual(DP.load(dlg.file), [{"area": "中間分割縦", "number": 9001, "cond": "5度ごと"}])
            self.assertTrue(DP.history_path(st, Path(d)).exists())
            self.assertFalse(dlg.save(confirm=False))        # 変えていない
            dlg.close()


if __name__ == "__main__":
    unittest.main()
