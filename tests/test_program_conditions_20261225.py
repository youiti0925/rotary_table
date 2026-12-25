# -*- coding: utf-8 -*-
"""測定プログラム作成の窓の中で測定条件を変える（2026-12-25 ゆうさん「今だったら測定条件かえれないんでしょ？」）。
窓で変えた値は主画面の同じ欄にも入り、プログラムは主画面の値から作り直す（取り込みとプログラムが食い違わない）。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestProgramConditions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _window(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(Path(self._tmp) / "save"), bs_save_root="",
                  webapp_sync_enabled=False)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        self.addCleanup(lambda: (w.flow_timer.stop(), w.close(), w.deleteLater()))
        return w

    def test_changing_in_dialog_changes_main_and_program(self):
        from nd287_app import gui as G
        w = self._window()
        d = G.ProgramDialog(w, w.settings, w.current_program_params(), host=w)
        self.addCleanup(d.deleteLater)
        self.assertTrue(d._cond, "条件の欄が窓の中に無い")
        before = d.preview.toPlainText()
        spin = next(sp for sp, hw in d._cond if hw is w.e_wheel)
        self.assertEqual(spin.value(), w.e_wheel.value())
        spin.setValue(30.0)
        self.assertEqual(w.e_wheel.value(), 30.0)                      # 主画面も同じ値
        self.assertEqual(d.params["wheel_pitch"], 30.0)
        self.assertNotEqual(d.preview.toPlainText(), before)           # プログラムが作り直された
        self.assertEqual(w.current_program_params()["wheel_pitch"], 30.0)

    def test_no_host_has_no_conditions(self):
        from nd287_app import gui as G
        d = G.ProgramDialog(None, {}, dict(rotary=True, include_division=True, include_repeat=False, wheel_pitch=90.0,
                                           wheel_start=0.0, wheel_end=360.0, worm_pitch=1.0, worm_range=2.0,
                                           worm_start=0.0, blocks=[], repeats=1))
        self.addCleanup(d.deleteLater)
        self.assertFalse(hasattr(d, "_cond"))


if __name__ == "__main__":
    unittest.main()
