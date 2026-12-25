"""はじめてモードの機番の頁: 末尾の表は全部の列が見え、字が列に入る（2026-12-25 ゆうさん「見えない」）。
前は表が右半分（1列 28px）に出て、見出し・マスの字が切れ、右の2列（…慣らし後）は横に動かさないと見えなかった。"""
import sys
import unittest
from pathlib import Path

from PySide6 import QtGui

sys.path.insert(0, str(Path(__file__).parent))
import test_measure_kind_choice as M


class TestSuffixTableVisible(M.TestEasyMode):
    locals().update({k: None for k in dir(M.TestEasyMode) if k.startswith("test_")})     # 親の試験は、親のファイルで回す

    def _open(self, w, h):
        from nd287_app import easy_mode
        self.w._on_loop_read("セミ")
        dlg = self.open_step("TK-1")
        dlg._enter(easy_mode.INDEX["fields"])
        dlg.resize(w, h)
        dlg.show()
        self.app.processEvents()
        dlg._extra_widgets["suffix_toggle"].click()
        for _ in range(5):
            self.app.processEvents()
        return dlg

    def test_all_columns_and_texts_fit(self):
        for size in ((1280, 672), (1024, 728), (900, 580)):
            with self.subTest(size=size):
                dlg = self._open(*size)
                pk = dlg._fields_suffix_panel.picker
                t = pk.tbl
                hh = t.horizontalHeader()
                n = t.columnCount()
                self.assertFalse(t.horizontalScrollBar().isVisible())
                self.assertLessEqual(hh.sectionViewportPosition(n - 1) + hh.sectionSize(n - 1), t.viewport().width())
                self.assertFalse(pk.fit_cut)
                f = QtGui.QFont(t.font()); f.setBold(True)
                fm = QtGui.QFontMetricsF(f)
                for c in range(n):
                    texts = t.horizontalHeaderItem(c).text().split("\n") + [t.item(r, c).text() for r in range(t.rowCount())]
                    for s in texts:
                        self.assertLessEqual(fm.horizontalAdvance(s), t.columnWidth(c), (s, t.columnWidth(c)))
                self.assertFalse(dlg.art_wrap.isVisible())            # 開いている間は、左の札を外して横いっぱい
                dlg._extra_widgets["suffix_toggle"].click()
                self.app.processEvents()
                self.assertTrue(dlg.art_wrap.isVisible())             # 閉じたら元の並び
                dlg.close()

    def test_far_right_cell_can_be_undone_without_scrolling(self):
        dlg = self._open(1280, 672)
        pk = dlg._fields_suffix_panel.picker
        pk._clicked(2, 15)                                           # 正規モータ・アンクランプ × 回転完組 慣らし後
        self.assertEqual(self.w.suffix_sel.suffix()[-3:], "DRY")
        pk._clicked(2, 15)
        self.assertNotIn("DRY", self.w.suffix_sel.suffix())

    def test_fields_are_tall_enough_for_their_text(self):
        dlg = self._open(1280, 672)
        f = QtGui.QFont(dlg.font()); f.setPixelSize(21); f.setBold(True)
        need = QtGui.QFontMetrics(f).height()
        for e in dlg._edits:
            self.assertGreaterEqual(e.height(), need + 6, e.text())


if __name__ == "__main__":
    unittest.main()
