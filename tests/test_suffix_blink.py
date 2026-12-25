# -*- coding: utf-8 -*-
"""機番の末尾は機番の下。選ぶまで点滅し、取込開始の前にも聞く。末尾なしを選べば止まる（2026-12-05 利用者）。"""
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
from nd287_app.serial_suffix_ui import SuffixDialog  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestSuffixBlink(unittest.TestCase):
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
                  last_operator="", user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def fill(self):
        w = self.w
        w.e_model.setText("RWE-200"); w.e_machine.setText("M1"); w.e_operator.setText("a"); w.e_temp.setText("20")

    def test_suffix_button_sits_under_the_machine_number(self):
        g = self.w.info_group.layout()
        r_machine = g.getItemPosition(g.indexOf(self.w.e_machine))[0]
        r_suffix = g.getItemPosition(g.indexOf(self.w.b_suffix_form))[0]
        self.assertEqual(r_suffix, r_machine + 1)

    def test_empty_fields_and_unchosen_suffix_blink_until_done(self):
        w = self.w
        need = w.needs_input()
        for x in (w.e_model, w.e_machine, w.e_operator, w.e_temp, w.b_suffix_form):
            self.assertIn(x, need)
        w._blink_on = False
        w._blink_tick()
        self.assertIn("background", w.e_machine.styleSheet())
        w._blink_tick()
        self.assertNotIn("background", w.e_machine.styleSheet())   # 点いたり消えたり
        self.fill()
        self.assertEqual(w.needs_input(), [w.b_suffix_form])
        w._blink_tick(); w._blink_tick()
        self.assertEqual(w.e_machine.styleSheet(), "")         # 入れた欄は止まる
        self.assertNotEqual(w.b_suffix_form.styleSheet(), "")  # 末尾はまだ

    def test_choosing_none_in_the_table_window_stops_the_blink(self):
        w = self.w
        self.fill()

        def run(dlg):
            dlg.b_none.click()
            return QtWidgets.QDialog.Accepted
        with mock.patch.object(SuffixDialog, "exec", run):
            self.assertTrue(w._open_suffix_dialog(True))
        self.assertEqual(w.suffix_sel.suffix(), "")
        self.assertEqual(w.needs_input(), [])
        self.assertIn("末尾 なし", w.b_suffix_form.text())
        w._blink_tick()
        self.assertEqual(w.b_suffix_form.styleSheet(), "")

    def test_start_asks_the_suffix_first_and_cancel_means_no_start(self):
        w = self.w
        self.fill()
        with mock.patch.object(SuffixDialog, "exec", lambda dlg: QtWidgets.QDialog.Rejected) as _m:
            w.b_start.click()
        self.assertFalse(w.is_capturing())
        with mock.patch.object(SuffixDialog, "exec", lambda dlg: QtWidgets.QDialog.Accepted):
            w.b_start.click()
        self.assertTrue(w.is_capturing())
        w.b_start.click()                                      # 中止（もう聞かない）
        self.assertFalse(w.is_capturing())

    def test_new_model_asks_the_suffix_again(self):
        w = self.w
        w._suffix_confirmed = True
        w.e_model.setText("RWE-300")
        w.on_model_entered()
        self.assertFalse(w._suffix_confirmed)


class TestSuffixDialogSize(unittest.TestCase):
    def test_opens_wide_enough_to_show_every_column(self):
        d = SuffixDialog(None, serial="266492")
        d.show()
        app.processEvents()
        tbl = d.picker.findChildren(QtWidgets.QTableWidget)
        if tbl:
            t = tbl[0]
            need = sum(t.columnWidth(c) for c in range(t.columnCount())) + t.verticalHeader().width()
            self.assertLessEqual(need, t.viewport().width() + t.verticalHeader().width() + 4)
        d.close()


if __name__ == "__main__":
    unittest.main()


class TestSuffixDialogOneClick(unittest.TestCase):
    """別窓の機番末尾の表: マスを1回押したらその末尾で決定（2026-12-24 ゆうさん）。"""

    def _dlg(self, sel=None):
        return SuffixDialog(None, "117073", sel)

    def test_one_click_decides(self):
        from nd287_app import serial_suffix_ui as U
        d = self._dlg()
        r = [i for i, x in enumerate(U.ROWS) if x[0] == "driver" and not x[1]][0]
        c = [i for i, x in enumerate(U.COLUMNS) if x[0] == "rotary"][0]
        d.picker._clicked(r, c)
        self.assertEqual(d.result(), QtWidgets.QDialog.Accepted)
        self.assertEqual(d.result_name(), "117073KR")

    def test_gray_cell_does_not_decide(self):
        from nd287_app import serial_suffix_ui as U
        d = self._dlg()
        r = 1
        c = [i for i, x in enumerate(U.COLUMNS) if x[0] == "tilt_set"][0]
        d.picker._clicked(r, c)
        self.assertNotEqual(d.result(), QtWidgets.QDialog.Accepted)

    def test_already_on_cell_keeps_and_decides(self):
        from nd287_app import serial_suffix_ui as U
        d = self._dlg()
        r = [i for i, x in enumerate(U.ROWS) if x[0] == "driver" and not x[1]][0]
        c = [i for i, x in enumerate(U.COLUMNS) if x[0] == "rotary"][0]
        d.picker.sel.press("driver", False, "rotary", 1)
        d.picker._refresh()
        d.picker._clicked(r, c)
        self.assertEqual(d.result_name(), "117073KR")
        self.assertEqual(d.result(), QtWidgets.QDialog.Accepted)

    def test_none_button_same_size_as_others(self):
        d = self._dlg()
        self.assertGreaterEqual(d.b_none.minimumHeight(), 36)
        self.assertGreaterEqual(d.b_none.minimumWidth(), 120)
