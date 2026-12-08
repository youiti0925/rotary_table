# -*- coding: utf-8 -*-
"""分割+再現で、再現のグラフが画面・拡大・成績書に出る（2026-12-05 TWA-160 で再現のグラフが無かった）。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pyqtgraph as pg  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestCombinedRepGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig_path
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        st = copy.deepcopy(DEFAULTS)
        t = Path(self._tmp)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def measure(self, mode):
        w = self.w
        w.mode_combo.setCurrentText(mode)
        w.e_model.setText("RWE-200"); w.e_machine.setText("M1"); w.e_operator.setText("a"); w.e_temp.setText("20")
        w.e_wheel.setValue(30); w.e_worm.setValue(1.0); w.e_range.setValue(5)
        w.e_blocks.setValue(3); w.e_repeats.setValue(2)
        w.start()
        n = 0
        while not w.seq.done() and n < 3000:
            w.take_manual()
            n += 1
        self.assertTrue(w.seq.done())

    def test_screen_zoom_and_report_show_the_repeat(self):
        w = self.w
        self.measure("回転分割+再現")
        self.assertFalse(w.rep_box.isHidden())
        xs, ys = w.rep_curves["cw"].getData()
        self.assertEqual(len(xs), 3 * 2)                       # 3箇所 × 2回
        dlg = gui.GraphZoomDialog(w)
        self.assertEqual(len(dlg.findChildren(pg.PlotWidget)), 3)
        doc = w.build_report_document()
        self.assertIn("rep.png", doc.toHtml())
        self.assertIn("再現性 総合", doc.toPlainText())
        dlg.deleteLater()

    def test_wheel_and_worm_share_the_vertical_numbers_in_zoom_and_report(self):
        # 2026-12-05 利用者: 拡大・印刷・PDF はホイールとウォームの縦軸の数字をそろえる
        w = self.w
        self.measure("回転分割")
        yr = gui.common_y_range(w.display_series_devs())
        self.assertIsNotNone(yr)
        dlg = gui.GraphZoomDialog(w)
        plots = (dlg.wheel, dlg.worm)
        ranges = [tuple(round(v, 6) for v in p.getViewBox().viewRange()[1]) for p in plots]
        self.assertEqual(len(set(ranges)), 1, ranges)
        dlg.deleteLater()
        seen = []
        orig = w._plot_image
        w._plot_image = lambda plot, size=None, yrange=None: (seen.append((plot, yrange)), orig(plot, size, yrange))[1]
        w.build_report_document()
        self.assertTrue(all(r == yr for _p, r in seen if _p in (w.plot_wheel, w.plot_worm)))
        self.assertTrue(any(p is w.plot_worm for p, _r in seen))

    def test_zoom_updates_while_measuring(self):
        # 2026-12-05 利用者: 測っているときはグラフ拡大もその場で描き直す
        w = self.w
        w.mode_combo.setCurrentText("回転分割+再現")
        w.e_model.setText("RWE-200"); w.e_machine.setText("M1"); w.e_operator.setText("a"); w.e_temp.setText("20")
        w.e_wheel.setValue(30); w.e_worm.setValue(1.0); w.e_range.setValue(5)
        w.e_blocks.setValue(3); w.e_repeats.setValue(2)
        w.start()
        w.take_manual(); w.take_manual()
        w.show_graph_zoom()
        dlg = w._zoom_dlg
        self.assertTrue(dlg.isVisible())
        self.assertFalse(dlg.isModal())                       # 開いたままでも本体（中止）を使える
        n0 = len(dlg._curves["wheel_cw"].getData()[0])
        w.take_manual(); w.take_manual()
        self.assertGreater(len(dlg._curves["wheel_cw"].getData()[0]), n0)
        n = 0
        while not w.seq.done() and n < 3000:
            w.take_manual()
            n += 1
        self.assertFalse(dlg.rep_box.isHidden())
        self.assertEqual(len(dlg._rep_curves["cw"].getData()[0]), 3 * 2)
        dlg.close()

    def test_division_only_has_no_repeat_graph(self):
        w = self.w
        self.measure("回転分割")
        self.assertTrue(w.rep_box.isHidden())
        self.assertEqual(w.rep_curves, {})
        self.assertNotIn("rep.png", w.build_report_document().toHtml())

    def test_combined_report_is_one_page(self):
        # 2026-12-05 利用者: 印刷したら再現性のデータが2枚目になっていた。グラフも再現性の値も1枚目に収める
        from PySide6 import QtGui
        from PySide6.QtPrintSupport import QPrinter
        from PySide6.QtPdf import QPdfDocument
        for mode, extra in (("傾斜分割+再現", 0), ("回転分割+再現", 0), ("傾斜分割+再現", 15)):
            with self.subTest(mode=mode, extra=extra):
                w = self.w
                w._tilt_range_ok = True
                w.main_grid_rows = (lambda n: (lambda: [(f"行{i}", '1.0"') for i in range(n)]))(extra)
                w.mode_combo.setCurrentText(mode)
                w.e_model.setText("TWA-160"); w.e_machine.setText("M1"); w.e_operator.setText("a")
                w.e_temp.setText("20")
                w.e_wheel.setValue(6.0); w.e_worm.setValue(0.6); w.e_range.setValue(6.0)
                w.e_blocks.setValue(5); w.e_repeats.setValue(7)          # 2026-12-05 の TWA-160 と同じ 5箇所×7回
                w.start()
                n = 0
                while not w.seq.done() and n < 5000:
                    w.take_manual()
                    n += 1
                pdf = str(Path(self._tmp) / f"r{extra}{len(mode)}.pdf")
                printer = QPrinter(QPrinter.HighResolution)
                printer.setOutputFormat(QPrinter.PdfFormat)
                printer.setOutputFileName(pdf)
                printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
                printer.setPageOrientation(QtGui.QPageLayout.Landscape)
                doc = w.build_report_document(printer)
                self.assertIn("再現性 総合", doc.toPlainText())
                self.assertIn("rep.png", doc.toHtml())
                doc.print_(printer)
                pd = QPdfDocument(None)
                pd.load(pdf)
                self.assertEqual(pd.pageCount(), 1)
                self.assertEqual(gui.report_pages(doc, printer), 1)
                pd.close()


if __name__ == "__main__":
    unittest.main()
