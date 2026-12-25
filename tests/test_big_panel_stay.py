"""「大きく開く」の板は、中を触っても・外を押しても消えない。閉じるのは「閉じる」・「大きく開く」をもう一度・Esc だけ（12-25 現場「触ったらすぐ消える」）。"""
import copy
import tempfile
import unittest
from pathlib import Path

from PySide6 import QtCore, QtTest, QtWidgets

from nd287_app import gui as G, main_big_b, settings as S
from nd287_app.nd287 import DummyDevice
from nd287_app.settings import DEFAULTS


class TestBigPanelStay(unittest.TestCase):
    def _win(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = tempfile.mkdtemp()
        S.settings_path = lambda: Path(t) / "s.json"
        G.apply_font(app, 12)
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=t, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=12)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.resize(1280, 672)
        w.show()
        app.processEvents()
        return app, w

    def _pump(self, app, n=4):
        for _ in range(n):
            app.processEvents()

    def test_inside_and_outside_do_not_close(self):
        app, w = self._win()
        for mode in ("回転分割", "傾斜分割+再現"):
            w.mode_combo.setCurrentText(mode)
            self._pump(app, 5)
            QtTest.QTest.mouseClick(w._b_open, QtCore.Qt.LeftButton)
            self._pump(app)
            p = w._b_panel
            self.assertTrue(p.isVisible(), mode)
            for c in p.findChildren(QtWidgets.QWidget):
                if not c.isVisibleTo(p) or c.width() < 6 or c.objectName() == "bPanel":
                    continue
                if not isinstance(c, (QtWidgets.QAbstractSpinBox, QtWidgets.QLineEdit, QtWidgets.QListWidget, QtWidgets.QCheckBox)) and not (
                        isinstance(c, QtWidgets.QPushButton) and "閉じる" not in c.text()):
                    continue
                QtTest.QTest.mouseClick(c, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, c.rect().center())
                self._pump(app, 3)
                pop = app.activePopupWidget()
                if pop is not None:
                    pop.close()
                    self._pump(app, 2)
                self.assertTrue(p.isVisible(), (mode, type(c).__name__, c.objectName()))
            # 板の外（グラフ側・主画面の余白）を押しても消えない
            QtTest.QTest.mouseClick(w.centralWidget(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(5, 560))
            self._pump(app, 3)
            self.assertTrue(p.isVisible(), mode)
            main_big_b.close_panel(w)
        w.close()

    def test_close_only_by_close_button_reopen_button_esc(self):
        app, w = self._win()
        p = w._b_panel
        QtTest.QTest.mouseClick(w._b_open, QtCore.Qt.LeftButton); self._pump(app)
        self.assertTrue(p.isVisible())
        QtTest.QTest.mouseClick(w._b_open, QtCore.Qt.LeftButton); self._pump(app)       # もう一度で閉じる
        self.assertFalse(p.isVisible())
        QtTest.QTest.mouseClick(w._b_open, QtCore.Qt.LeftButton); self._pump(app)
        QtTest.QTest.keyClick(w, QtCore.Qt.Key_Escape); self._pump(app)                  # Esc で閉じる
        self.assertFalse(p.isVisible())
        main_big_b.open_panel(w); self._pump(app)
        btn = [b for b in p.findChildren(QtWidgets.QPushButton) if "閉じる" in b.text()][0]
        QtTest.QTest.mouseClick(btn, QtCore.Qt.LeftButton); self._pump(app)
        self.assertFalse(p.isVisible())
        w.close()


if __name__ == "__main__":
    unittest.main()
