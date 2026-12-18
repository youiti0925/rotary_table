"""傾斜の成績表: 秒は小数点1位・上に測り方の1行・末尾が付いていれば点滅しない（2026-12-18 利用者）。"""
import copy
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
FIXTURE = Path(__file__).parent / "fixtures" / "261166ITY.ks"


class TestTiltSheetHeader(unittest.TestCase):
    def setUp(self):
        from nd287_app import settings as S
        from nd287_app.nd287 import DummyDevice
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        orig = S.settings_path
        self.addCleanup(setattr, S, "settings_path", orig)
        S.settings_path = lambda: t / "settings.json"
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.addCleanup(self.w.close)
        self.w.load_ks_file(str(FIXTURE))

    def test_header_digits_and_suffix(self):
        w = self.w
        self.assertIn("【傾斜】", w.tilt_type_text())
        self.assertIn("仮モーター", w.tilt_type_text())          # 261166ITY
        self.assertIn(w.tilt_type_text(), w._meta_html())
        summary = gui.summarize(w.data, w.applied_blcorr)[0]
        self.assertIsNone(re.search(r"\d\.\d\d+\"", w._results_html(summary)))
        self.assertEqual(w.attached_suffix(), "ITY")
        self.assertNotIn(w.b_suffix_form, w.needs_input())
        self.assertEqual(w.save_file_no(), "261166ITY")
        self.assertIn("末尾 ITY は機番に付いています", w.lbl_save_name.text())
        w.e_machine.setText("261166")
        self.assertIn(w.b_suffix_form, w.needs_input())
