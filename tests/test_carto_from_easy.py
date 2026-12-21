# -*- coding: utf-8 -*-
"""はじめてモード「レニショーで測る」から通しの窓を開いたときも、型式・機番・末尾・範囲が正しく渡る（2026-12-21 ゆうさん「はじめてモードもいけるんだよね」）。"""
import unittest

from tests.test_easy_cond_host import TestEasyCondHost as Base


class TestCartoFromEasy(Base):
    def test_conditions_reach_the_window(self):
        w = self.w
        w.e_model.setText("RT-283,F")
        w.e_machine.setText("117073")
        w.easy_cond_mode("division", True)                 # 傾斜・分割
        w.easy_cond_set("wstart", -40)
        w.easy_cond_set("wend", 130)
        w.easy_cond_set("wheel", 5)
        w.easy_cond_set("blocks", 5)
        w.easy_cond_set("repeats", 7)
        self.assertTrue(w.is_tilt())
        w.easy_open_carto_run(axis="Z")
        d = w._carto_run
        self.assertEqual(d.e_model.text(), "RT-283,F")
        self.assertEqual(d.e_machine.text(), "117073")
        self.assertEqual(d.e_axis.text(), "Z")
        self.assertEqual((d.s_start.value(), d.s_end.value(), d.s_wheel.value()), (-40, 130, 5))
        self.assertEqual((d.s_points.value(), d.s_runs.value()), (5, 7))
        self.assertEqual(d.c_loop.currentText(), "指定なし")      # 種類がまだ決まっていなければ指定なしのまま（勝手に決めない）
        d.close()
        w._carto_run = None
        w.kind_by_axis[True] = "セミ・モーター"
        w.easy_open_carto_run(axis="Z")
        d = w._carto_run
        self.assertEqual(d.c_loop.currentText(), "セミクロ")        # 主画面で決まった種類を窓に入れる
        self.assertEqual(d.current_suffix(), "TY")
        self.assertEqual(d.titles()[0], "RT-283,F_117073TY_傾斜_セミクロ_ホイール")
        self.assertEqual(len(d.titles()), 3)
        d.c_loop.setCurrentText("フルクロ")
        self.assertEqual(d.current_suffix(), "CTY")
        self.assertEqual(len(d.titles()), 2)                # フルクロはウォームを測らない
        d.close()
        d.deleteLater()


if __name__ == "__main__":
    unittest.main()
