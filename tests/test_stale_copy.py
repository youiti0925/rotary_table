# -*- coding: utf-8 -*-
"""古い写し（Packages\\…\\LocalCache の下）から開いたら止まる・版が主画面に見える・赤い帯の見出しの折り返し（2026-12-23）。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nd287_app import stale_copy as S, axis_gate       # noqa: E402

STALE = r"C:\Users\AA4344\AppData\Local\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\ND287分割測定\nd287_bunkatsu.exe"
REAL = r"C:\Users\AA4344\AppData\Local\ND287分割測定\nd287_bunkatsu.exe"


class TestStale(unittest.TestCase):
    def test_path_rule(self):
        self.assertTrue(S.is_stale_path(STALE))
        self.assertTrue(S.is_stale_path(STALE.replace("\\", "/").upper()))      # 区切り・大文字小文字の違い
        self.assertFalse(S.is_stale_path(REAL))
        self.assertFalse(S.is_stale_path(r"C:\Packages\x\ND287\a.exe"))        # LocalCache が無ければ違う
        self.assertFalse(S.is_stale_path(""))

    def test_redirected_copy_is_found_by_the_real_path(self):
        """見かけの道は本物のように見えても、本当の道（回された先）が写しなら古い写し。"""
        self.assertEqual(S.check([REAL], resolver=lambda p: STALE), STALE)
        self.assertEqual(S.check([STALE], resolver=lambda p: p), STALE)
        self.assertEqual(S.check([REAL], resolver=lambda p: p), "")
        self.assertEqual(S.check([], resolver=lambda p: p), "")

    def test_real_path_falls_back_off_windows(self):
        self.assertEqual(S.real_path(""), "")
        self.assertTrue(S.real_path(__file__))

    def test_main_stops_before_the_machine(self):
        """古い写しなら、機械（表示器）を作る前に知らせて終わる。"""
        from nd287_app import __main__ as M, gui, nd287
        shown, made = [], []
        old = (S.check, gui.show_stale_copy, nd287.ND287Device, sys.argv)
        try:
            S.check = lambda *a, **k: STALE
            gui.show_stale_copy = lambda p: shown.append(p)
            M.ND287Device = lambda *a, **k: made.append(1)
            sys.argv = ["x", "--dummy"]
            with self.assertRaises(SystemExit) as cm:
                M.main()
            self.assertEqual(cm.exception.code, 2)
            self.assertEqual(shown, [STALE])
            self.assertEqual(made, [])
        finally:
            S.check, gui.show_stale_copy, nd287.ND287Device, sys.argv = old

    def test_message_is_big_and_says_what_to_do(self):
        from nd287_app import gui
        t = gui.stale_copy_text(STALE)
        self.assertIn("古い写しです", t)
        self.assertIn("デスクトップのアイコンから開いてください", t)
        self.assertIn(STALE, t)


class TestWindow(unittest.TestCase):
    def test_version_label_and_headline_lines(self):
        from PySide6 import QtWidgets
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import load_settings
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        w = gui.MainWindow(DummyDevice(), 10, 0.5, 5, 0, load_settings())
        try:
            self.assertTrue(w.lbl_build.text().startswith("版 "))
            self.assertIs(w.lbl_build.parent() is not None, True)
            w._show_axis_state({"state": axis_gate.LEFT_ON, "left": ["Y"], "enabled": ["X", "Y"]})
            t = w.lbl_axis_caution.text()
            self.assertEqual(t.count("\n"), 1)                       # 「　」でつなげて1行にしない（最後の「い」だけ落ちた）
            self.assertTrue(t.endswith("操作盤で取り外してください"))
            self.assertEqual(w.lbl_axis_caution.sizePolicy().horizontalPolicy(), QtWidgets.QSizePolicy.Ignored)
        finally:
            w.close()
            w.deleteLater()
            app.sendPostedEvents(None, 16)


if __name__ == "__main__":
    unittest.main()
