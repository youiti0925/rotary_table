# -*- coding: utf-8 -*-
"""傾斜と回転の絵（2026-12-08 利用者）: 傾斜＝2軸テーブル（両持ち）を正面から見た絵＋横から見た小窓に傾く向きの矢印、回転＝1軸の円テーブルを正面から見た絵に回る向きの矢印。
2軸の製品では、動かす軸＝橙の矢印・取り外す軸＝灰色の点線と ✕。"""
import os
import unittest
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import easy_art as A

ORANGE, GREY, CROSS = A.HERE, A.OFF_GREY, "#DC2626"


def ok_svg(s):
    ET.fromstring(s)                    # 形が壊れていない
    return s


class TestPictures(unittest.TestCase):
    def test_rotation_is_one_axis_table(self):
        s = ok_svg(A.choice_tilt(False))
        self.assertIn(ORANGE, s)                       # 回る向きの矢印
        self.assertNotIn('rotate(', s)                 # 傾ける台（回して描く）は無い

    def test_tilt_is_two_axis_table(self):
        s = ok_svg(A.choice_tilt(True))
        self.assertIn(A.DRIVE, s)                      # 正面の2軸テーブル（駆動側の濃い色の箱）
        self.assertIn('rotate(-30 0 0)', s)            # 横から見た小窓（傾いたボディ）
        self.assertEqual(s.count(f'fill="{ORANGE}"/>'), 4)   # 正面と小窓の傾く矢印は両方の端に矢じり（どちらへも傾く）

    def test_kinds_use_same_pictures(self):
        s = ok_svg(A.kinds([("傾斜", "80A 200V"), ("回転", "40A 200V")]))
        self.assertIn(A.DRIVE, s)
        self.assertIn("横から見ると", s)
        self.assertIn("傾斜", s)
        self.assertIn("回転", s)
        ok_svg(A.table_picture())

    def test_two_axis_which_marks_the_axis_to_move(self):
        s = ok_svg(A.two_axis_which(True, "X", "Y")).split("</title>")[1]
        self.assertIn("傾斜（X軸）", s)
        self.assertIn("回転（Y軸）", s)
        self.assertLess(s.index("動かす（測る）"), s.index("傾斜（X軸）"))
        self.assertLess(s.index("取り外す（動かさない）"), s.index("回転（Y軸）"))
        self.assertIn(CROSS, s)                        # 取り外す軸に ✕
        self.assertIn(GREY, s)
        r = ok_svg(A.two_axis_which(False, "X", "Y")).split("</title>")[1]
        self.assertLess(r.index("動かす（測る）"), r.index("回転（Y軸）"))
        self.assertLess(r.index("取り外す（動かさない）"), r.index("傾斜（X軸）"))

    def test_detach_switch_tags_and_which(self):
        s = ok_svg(A.axis_detach("Y", False, 0.0, off="X", kinds={"X": "傾斜", "Y": "回転"}))
        self.assertIn(">傾斜<", s)
        self.assertIn(">回転<", s)
        tall = ok_svg(A.axis_detach("Y", False, 0.0, off="X", kinds={"X": "傾斜", "Y": "回転"}, which=(False, "X", "Y")))
        self.assertIn('viewBox="0 0 520 500"', tall)
        self.assertIn("回転（Y軸）", tall)
        # 札なし（今までの呼び方）は今までどおり
        self.assertNotIn(">傾斜<", A.axis_detach("Y", False, 0.0, off="X"))

    def test_icons(self):
        ok_svg(A.kind_icon(True))
        ok_svg(A.kind_icon(False))
        ok_svg(A.two_axis_icon(True))
        ok_svg(A.two_axis_icon(False))


class TestQt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_render_and_combo_icons(self):
        from PySide6 import QtWidgets
        from nd287_app import gui, main_top
        pm = main_top.svg_pixmap(A.two_axis_which(True, "X", "Y"), 260, 125)
        self.assertFalse(pm.isNull())
        cb = QtWidgets.QComboBox()
        cb.addItems(["回転分割", "傾斜分割"])
        gui.set_kind_icons(cb, lambda i: cb.itemText(i).startswith("傾斜"))
        self.assertFalse(cb.itemIcon(0).isNull())
        self.assertFalse(cb.itemIcon(1).isNull())

    def test_gate_dialog_picture(self):
        from nd287_app import axis_gate
        g = {"state": axis_gate.LEFT_ON, "left": ["X"], "enabled": ["X", "Y"]}
        d = axis_gate.AxisGateDialog(None, g, None, which=(False, "X", "Y"))
        self.assertIsNotNone(d.pic)
        d2 = axis_gate.AxisGateDialog(None, g, None)
        self.assertIsNone(d2.pic)
        d.deleteLater()
        d2.deleteLater()


if __name__ == "__main__":
    unittest.main()
