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
        w._suffix_confirmed = True
        self.assertEqual(w.b_start.text(), "取込開始")
        w.b_start.click()
        self.assertTrue(w.is_capturing())
        self.assertEqual(w.b_start.text(), "中止")
        w.b_start.click()
        self.assertFalse(w.is_capturing())
        self.assertEqual(w.b_start.text(), "取込開始")

    def test_eval_ranges_are_registered_and_come_back_with_the_model(self):
        # 2026-12-05 TWA-160: 評価範囲 0〜90 と -30〜90 を型式ごとに登録して、型式を入れたら戻る
        from nd287_app import masters as M
        w = self.w
        w.e_model.setText("TWA-160")
        w.e_wheel.setValue(6); w.e_wstart.setValue(-180); w.e_wend.setValue(180)
        w.e_worm.setValue(0.6); w.e_range.setValue(6); w.e_start.setValue(0)
        w.c_r1.setChecked(True); w.e_r1s.setValue(0); w.e_r1e.setValue(90)
        w.c_r2.setChecked(True); w.e_r2s.setValue(-30); w.e_r2e.setValue(90)
        spec = gui.condition_targets()["傾斜分割"]
        rec = gui.condition_record(w, spec)
        path = Path(self._tmp) / "t.csv"
        M.upsert_user_condition(path, spec["fields"], rec)
        loaded = M.load_user_conditions(path, spec["fields"])["TWA-160"]
        p = M.user_condition_params(loaded, tilt=True)
        self.assertEqual(p["eval_ranges"], [(0.0, 90.0), (-30.0, 90.0)])
        self.assertEqual((p["wheel_start"], p["wheel_end"], p["wheel_pitch"]), (-180.0, 180.0, 6.0))
        self.assertAlmostEqual(p["worm_pitch"], 0.6)
        # 範囲の登録が無い行は None（チェックを外す）
        self.assertEqual(M.user_condition_params({"型式": "X"}, tilt=True)["eval_ranges"], [None, None])
        # 画面に戻す: 型式を入れ直すと評価範囲と傾斜の範囲が入り、仮の数字ではなくなる
        w.c_r1.setChecked(False); w.c_r2.setChecked(False); w.e_wstart.setValue(-30)
        w.masters.setdefault("user_tilt", {})["TWA-160"] = loaded
        w._tilt_range_ok = False
        w.e_evald.setValue(30)                             # 回転で入った主点評価（1/N）
        w._apply_division_conditions("TWA-160", "TWA-160")
        self.assertEqual(w.e_evald.value(), 0)             # 傾斜には回転の主点評価を残さない（2026-12-12 29号機）
        self.assertTrue(w.c_r1.isChecked() and w.c_r2.isChecked())
        self.assertEqual((w.e_r2s.value(), w.e_r2e.value()), (-30.0, 90.0))
        self.assertEqual(w.e_wstart.value(), -180.0)
        self.assertFalse(w.tilt_range_unconfirmed())

    def test_two_axis_caution_is_shown_for_tilt_and_registered_tilt_models(self):
        # 2026-12-05 利用者: 2軸は測らない軸を必ず外す。画面でも注意を出す
        w = self.w
        self.assertFalse(w.axis_box.isHidden())            # 傾斜分割
        w.mode_combo.setCurrentText("回転分割")
        self.assertTrue(w.axis_box.isHidden())             # ふつうの回転テーブル
        w.masters.setdefault("user_tilt", {})["TWA-160"] = {"型式": "TWA-160"}
        w.e_model.setText("TWA-160")
        self.assertFalse(w.axis_box.isHidden())            # 2軸の回転軸を測るときも出す


    def test_choosing_the_mode_again_brings_that_modes_registration(self):
        # 2026-12-05: 回転で TWA-160 を入れてから 傾斜分割+再現 に選び直すと、仮の −30〜110 のままだった
        w = self.w
        w.masters.setdefault("user_tilt", {})["TWA-160"] = {
            "型式": "TWA-160", "開始角度": "-180", "終了角度": "180", "刻み": "6",
            "ウォーム刻み": "0.6", "ウォーム範囲": "6", "ウォーム開始": "0"}
        w.mode_combo.setCurrentText("回転分割")
        w.e_model.setText("TWA-160")
        w.on_model_entered()
        i = w.mode_combo.findText("傾斜分割+再現")
        w.mode_combo.setCurrentIndex(i)
        w.mode_combo.activated.emit(i)                 # 人が選んだときだけ出る合図
        self.assertEqual((w.e_wstart.value(), w.e_wend.value(), w.e_wheel.value()), (-180.0, 180.0, 6.0))
        self.assertFalse(w.tilt_range_unconfirmed())


if __name__ == "__main__":
    unittest.main()
