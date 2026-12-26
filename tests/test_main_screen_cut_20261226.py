"""通常画面の切れ（2026-12-26）: 総合バックラッシの規格が読める・上の帯の知らせが途中で切れない。"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtGui, QtWidgets                                         # noqa: E402

from nd287_app import gui, main_big                                       # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class ValueColumn(unittest.TestCase):
    def test_backlash_value_is_not_cut(self):
        for pt in (7, 12):
            t = QtWidgets.QTableWidget(2, 2)
            f = t.font(); f.setPointSize(pt); t.setFont(f)
            t.resize(260, 100)
            for r, (name, value) in enumerate((("MAX", '25.0" 規格 ≦46.2" OK'), ("平均", '19.0" 規格 ≦27.3" OK'))):
                t.setItem(r, 0, QtWidgets.QTableWidgetItem(name))
                t.setItem(r, 1, QtWidgets.QTableWidgetItem(value))
            w = main_big._value_width(t, 72)
            need = max(t.fontMetrics().horizontalAdvance(t.item(r, 1).text()) for r in range(2))
            self.assertGreaterEqual(w, min(need, t.viewport().width() - 60), pt)


class RealTable(unittest.TestCase):
    """本番の形（FORCE_BIG）の結果の表。値の列が3列目まである表でも、規格まで読める。"""

    def test_backlash_in_main_window_table(self):
        for pt in (7, 12):
            t = QtWidgets.QTableWidget(2, 3)
            f = t.font(); f.setPointSize(pt); t.setFont(f)
            t.resize(230, 100)
            for r, (name, value) in enumerate((("MAX", '25.0" 規格 ≦46.2" OK'), ("平均", '19.0" 規格 ≦27.3" OK'))):
                t.setItem(r, 0, QtWidgets.QTableWidgetItem(name))
                t.setItem(r, 1, QtWidgets.QTableWidgetItem(value))
                t.setSpan(r, 1, 1, 2)
            win = type("Win", (), {})()
            win._big_on = True
            empty = QtWidgets.QTableWidget(0, 3)
            win.table_series, win.table_series2, win.table_misc, win.table_rep5 = empty, empty, t, None
            with mock.patch.object(main_big, "_merge_pairs", lambda w: None):
                main_big.tidy_tables(win)
            need = max(QtGui.QFontMetrics(t.item(r, 1).font().resolve(t.font())).horizontalAdvance(t.item(r, 1).text()) for r in range(2))
            room = sum(t.columnWidth(c) for c in (1, 2))
            self.assertGreaterEqual(room, min(need, t.viewport().width() - 60), pt)


class GuideText(unittest.TestCase):
    def test_load_and_done_messages_are_not_cut_midway(self):
        self.assertEqual(gui._guide_short_forms("ロード(.BS): 260976K.bs")[-1], "")
        self.assertEqual(gui._guide_short_forms("測定が完了しました。セーブで保存してください。")[-1], "測定完了")


if __name__ == "__main__":
    unittest.main()
