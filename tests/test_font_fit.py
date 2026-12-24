"""字を大きくしても画面が崩れない（2026-12-24 現場「字が小さくて見えない」→字12ptにしたら欄・ボタン・帯が切れた）。

起動時の字(7pt)から、設定と同じ手順で12ptへ変えた形で確かめる（寸法を起動時に1回だけ測っていたのが原因の1つ）。"""
import copy
import tempfile
import unittest
from pathlib import Path

from PySide6 import QtWidgets

from nd287_app import gui as G, settings as S
from nd287_app.nd287 import DummyDevice
from nd287_app.settings import DEFAULTS


class TestFontFit(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self._sp = S.settings_path
        S.settings_path = lambda: Path(self.tmp.name) / "s.json"
        self._font = self.app.font()
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=self.tmp.name, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7)
        G.apply_font(self.app, 7)
        G.apply_theme(self.app, "ネイビー・コーポレート")
        self.w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.app.setFont(self._font)
        S.settings_path = self._sp
        self.tmp.cleanup()

    def change_font(self, pt):
        G.apply_font(self.app, pt)
        G.apply_theme(self.app, "ネイビー・コーポレート")
        self.w.apply_ui_fonts()
        for _ in range(5):
            self.app.processEvents()

    def test_12pt_after_change_fits_1280(self):
        w = self.w
        w.e_model.setText("TEST-1"); w.e_machine.setText("266492CRYK")
        self.change_font(12)
        for i in range(w.mode_combo.count()):
            w.mode_combo.setCurrentIndex(i)
            for _ in range(5):
                self.app.processEvents()
            name = w.mode_combo.currentText()
            self.assertLessEqual(w.minimumSizeHint().width(), 1280, name)
            self.assertLessEqual(w.minimumSizeHint().height(), 640, name)
            for sp in w.cond_group.findChildren(QtWidgets.QAbstractSpinBox):
                if sp.isVisibleTo(w):
                    self.assertGreaterEqual(sp.maximumWidth(), sp.minimumSizeHint().width(), (name, sp.text()))
            self.assertGreaterEqual(w.e_temp.minimumWidth(), w.e_temp.fontMetrics().horizontalAdvance("23.5") + 20)
            self.assertGreaterEqual(w.top_scroll.height(), w.top_left.minimumSizeHint().height(), name)

    def test_group_title_clears_content(self):
        self.change_font(12)
        qss = self.app.styleSheet()
        import re
        m = re.search(r"margin-top: (\d+)px; padding: (\d+)px", qss)
        self.assertIsNotNone(m)
        fh = self.app.fontMetrics().height()
        self.assertGreaterEqual(int(m.group(1)) + int(m.group(2)), fh)      # 題の高さぶん、中身は下から始まる


if __name__ == "__main__":
    unittest.main()


class BigDesignTest(unittest.TestCase):
    """字11pt以上の主画面（Fable設計）: 受信・点検の札が重ならず、10pt以下は今までどおり。"""

    def _win(self, pt):
        import copy, tempfile
        from pathlib import Path
        from PySide6 import QtWidgets
        from nd287_app import settings as S, gui as G
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = tempfile.mkdtemp(); S.settings_path = lambda: Path(t) / "s.json"
        G.apply_font(app, pt)
        st = copy.deepcopy(DEFAULTS); st.update(focas_auto_find=False, save_root=t, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=pt)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st); w.flow_timer.stop()
        w.resize(1280, 672); w.show(); app.processEvents()
        return w

    def test_big_hides_right_column_before_measure_and_small_unchanged(self):
        w = self._win(12)
        self.assertTrue(w._big_on)
        self.assertFalse(w.right_scroll.isVisible())
        self.assertFalse(w.who_group.isVisible())          # 測る人は製品の枠へ
        w.close()
        w = self._win(9)
        self.assertFalse(w._big_on)
        self.assertTrue(w.right_scroll.isVisible())
        self.assertTrue(w.who_group.isVisible())
        w.close()
