# -*- coding: utf-8 -*-
"""傾斜の測る範囲が表に無いときは、仮の −30〜110 で黙って測らず、取込開始で人に聞く（2026-12-05 TWA-160）。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestTiltRange(unittest.TestCase):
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
        self.w.mode_combo.setCurrentText("傾斜分割")

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def test_default_numbers_are_not_a_decided_range(self):
        self.assertTrue(self.w.tilt_range_unconfirmed())

    def test_no_means_do_not_start(self):
        with mock.patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.No) as q:
            self.assertFalse(self.w._confirm_tilt_range())
        self.assertIn("仮に入っている数字", q.call_args[0][2])
        self.assertTrue(self.w.tilt_range_unconfirmed())

    def test_yes_once_is_remembered(self):
        with mock.patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes):
            self.assertTrue(self.w._confirm_tilt_range())
        with mock.patch.object(QtWidgets.QMessageBox, "question") as q:
            self.assertTrue(self.w._confirm_tilt_range())
            q.assert_not_called()

    def test_rotary_is_never_asked(self):
        self.w.mode_combo.setCurrentText("回転分割")
        self.assertFalse(self.w.tilt_range_unconfirmed())

    def test_typing_a_range_counts_as_decided(self):
        with mock.patch.object(self.w.e_wstart, "hasFocus", return_value=True):
            self.w.e_wstart.setValue(0.0)
        self.assertFalse(self.w.tilt_range_unconfirmed())

    def test_start_button_becomes_stop_while_capturing(self):
        # 2026-12-05 利用者: 取込開始を押したら同じボタンが中止になり、中止のあとは取込開始に戻ってほしい
        w = self.w
        w.mode_combo.setCurrentText("回転分割")
        w.e_model.setText("RWE-200"); w.e_machine.setText("M1"); w.e_operator.setText("a"); w.e_temp.setText("20")
        self.assertEqual(w.b_start.text(), "取込開始")
        w.b_start.click()
        self.assertTrue(w.is_capturing())
        self.assertEqual(w.b_start.text(), "中止")
        w.b_start.click()
        self.assertFalse(w.is_capturing())
        self.assertEqual(w.b_start.text(), "取込開始")


if __name__ == "__main__":
    unittest.main()
