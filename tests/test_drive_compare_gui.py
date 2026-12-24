# -*- coding: utf-8 -*-
"""RBS-250 の駆動装置との差が、結果の表に出る（drive_compare を画面につなぐ所）。"""
import copy
import shutil
import tempfile
import unittest
from pathlib import Path

FIX = Path(__file__).parent / "fixtures" / "260976K.bs"


class TestDriveCompareGui(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _win(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app.bs_format import doc_to_data, load_bs
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(self.tmp / "save"), bs_save_root=str(self.tmp / "bs"),
                  webapp_sync_enabled=False)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.data = doc_to_data(load_bs(FIX))          # 総合バックラッシ MIN 13.0"
        return w

    def _rows(self, w, model, machine):
        w.e_model.setText(model)
        w.e_machine.setText(machine)
        from nd287_app import drive_compare as DC
        DC._cache.clear()
        return dict(w.compact_misc_rows({}))

    def test_rows(self):
        from PySide6 import QtCore
        w = self._win()
        try:
            r = self._rows(w, "RBS-250", "261398")                 # 駆動装置の測定が無い → 合格にしない
            self.assertIn("比べる測定が無い", r["駆動装置との差 MIN"])
            (self.tmp / "bs" / "RBS").mkdir(parents=True)
            shutil.copy(FIX, self.tmp / "bs" / "RBS" / "261398K.BS")
            r = self._rows(w, "RBS-250", "261398")                 # 同じ中身 → 差 0
            self.assertTrue(r["駆動装置との差 MIN"].endswith("OK"), r)
            self.assertNotIn("駆動装置との差 MIN", self._rows(w, "RWE-200", "261398"))   # 決まりの無い型式は出さない
        finally:
            w.close()
            w.deleteLater()
            self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def test_machine_change_redoes_the_comparison(self):
        """2026-12-24: 主画面の機番を 261699 に直しても「駆動装置との差」が 261398K のままだった。機番が変われば表を作り直し、相手も選び直す。"""
        from unittest import mock
        from PySide6 import QtCore, QtTest
        w = self._win()
        try:
            (self.tmp / "bs" / "RBS").mkdir(parents=True)
            shutil.copy(FIX, self.tmp / "bs" / "RBS" / "261398K.BS")
            w.e_model.setText("RBS-250")
            w.e_machine.setText("261398")
            QtTest.QTest.qWait(600)
            with mock.patch.object(w, "finish_indexing") as fi:
                w.e_machine.setText("261699")
                QtTest.QTest.qWait(700)
                self.assertTrue(fi.called)
            r = self._rows(w, "RBS-250", "261699")
            self.assertIn("比べる測定が無い", r["駆動装置との差 MIN"])        # 261398K を相手にしない
            self.assertNotIn("261398K", r["駆動装置との差 MIN"])
        finally:
            w.close()
            w.deleteLater()
            self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
