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

    def test_accuracy_table_shows_wheel_plus_worm(self):
        w = self.w
        entries = w.tilt_accuracy_entries()
        self.assertTrue(entries)
        for _label, _jp, e in entries:
            self.assertAlmostEqual(e["h"] + e["w"], e["total"])
        summary = gui.summarize(w.data, w.applied_blcorr)[0]
        html = w._results_html(summary)
        self.assertEqual(html.count(">任意誤差</th>"), 1)
        for label, jp, e in entries:
            self.assertIn(f'{jp}（{label}）', html)
            self.assertIn(f'<b>{e["total"]:.1f}"</b>', html)
        self.assertNotIn("任意誤差 正", html)          # 同じ値を2か所に出さない
        for key in ("worm_cw", "worm_ccw"):
            w.data[key] = ([], [])
        self.assertEqual(w.tilt_accuracy_html(), "")    # ウォームが無ければ出さない

    def test_tilt_worm_has_its_own_scale(self):
        devs = {"wheel_cw": ([0, 1], [-100.0, 50.0]), "wheel_ccw": ([0, 1], [-90.0, 40.0]),
                "worm_cw": ([0, 1], [-5.0, 3.0]), "worm_ccw": ([0, 1], [30.0, 40.0])}
        wheel, worm = gui.graph_y_ranges(devs, True)
        self.assertEqual(worm, gui.common_y_range(devs, ("worm_cw", "worm_ccw")))
        self.assertLess(wheel[0], -100)
        self.assertGreater(worm[0], -20)
        self.assertEqual(*gui.graph_y_ranges(devs, False))     # 回転は同じ数字のまま

    def test_sheet_hides_date_in_machine_and_unmeasured_worm(self):
        w = self.w
        w.e_machine.setText("266492CTY_20261218")
        html = w._meta_html()
        self.assertIn("<b>機番</b>: 266492CTY<", html)
        self.assertNotIn("20261218", html)
        self.assertEqual(w.save_file_no(), "266492CTY_20261218")     # 保存の名前は変えない
        self.assertIn("<b>ウォーム</b>", html)
        for key in ("worm_cw", "worm_ccw"):
            w.data[key] = ([], [])
        self.assertNotIn("<b>ウォーム</b>", w._meta_html())
