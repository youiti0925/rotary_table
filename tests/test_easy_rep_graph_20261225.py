"""はじめてモードの再現性のグラフは、通常画面と同じ部品（rep_graph）で描く。

2026-12-25 ゆうさん「前 再現のグラフ変更してって言ったやつ 更新されてないね」。
12-23 に通常画面だけ直し（横=測った順の通し番号・CW ○・CCW ×）、はじめてモードは
横=指令角度のまま残っていた。片方だけ古いまま残らないよう、同じ部品を使う事を見る。
"""
import copy
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets
from PySide6.QtCore import QEvent

from nd287_app import easy_live as EL
from nd287_app import easy_measure_ui as EMU
from nd287_app import gui as G
from nd287_app import rep_graph as RG
from nd287_app import sequence as SQ


def _app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestSamePart(unittest.TestCase):
    def test_normal_screen_uses_the_same_functions(self):
        for name in ("rep_axis", "rep_axis_off", "rep_scatter_xy", "rep_curve_style", "rep_per_block"):
            self.assertIs(getattr(G, name), getattr(RG, name), name)

    def test_easy_graph_does_not_plot_by_angle(self):
        src = Path(EMU.__file__).read_text(encoding="utf-8")
        self.assertIn("rep_scatter_xy", src)
        self.assertIn("rep_axis(", src)
        self.assertNotIn("repeat_points(", src)


class TestLiveGraphRep(unittest.TestCase):
    def setUp(self):
        self.app = _app()
        self.g = EMU.LiveGraph()

    def tearDown(self):
        self.g.close()
        self.g.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def _seq(self, n):
        seq = SQ.RepeatabilitySequence([0.0, 90.0, 180.0, 270.0], 7)
        for i in range(n):
            seq.record(seq.current()[1] + (i % 5 - 2) / 3600.0)
        return seq

    def _host(self, n):
        seq = self._seq(n)

        class Host:
            view_kind = "repeat"
            rep_points = seq.points
            rep_data = seq.data
        Host.seq = seq
        return Host

    def _shown(self, key):
        x, y = self.g.curves["rep_" + key].getData()
        return [] if x is None else list(x)

    def test_x_is_the_running_number_not_the_angle(self):
        self.g.refresh(self._host(56), True)
        self.assertEqual(sorted(self._shown("cw")), list(range(1, 29)))
        self.assertEqual(sorted(self._shown("ccw")), list(range(1, 29)))
        opts_cw = self.g.curves["rep_cw"].opts
        opts_ccw = self.g.curves["rep_ccw"].opts
        self.assertEqual(opts_cw["symbol"], "o")
        self.assertEqual(opts_ccw["symbol"], "x")
        p = self.g.plots["rep"]
        self.assertTrue(p.getAxis("top").isVisible())
        self.assertEqual(len(p._rep_lines), 3)

    def test_points_do_not_slide_while_measuring(self):
        self.g.refresh(self._host(20), True)          # 2か所目の途中
        xs = sorted(set(self._shown("cw") + self._shown("ccw")))
        self.assertTrue(all(1 <= x <= 14 for x in xs), xs)
        self.assertIn(8, xs)          # 2か所目は 8 から（1か所 7回）
        self.assertEqual([round(v, 1) for v in self.g.plots["rep"].viewRange()[0]], [0.0, 29.0])

    def test_help_text_matches_what_is_shown(self):
        self.g.refresh(self._host(10), True)
        t = self.g.help_text(True)
        self.assertIn("測った順", t)
        self.assertNotIn("横が角度、縦がずれ", t)


if __name__ == "__main__":
    unittest.main()
