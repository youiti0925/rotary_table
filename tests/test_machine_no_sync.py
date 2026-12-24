"""機番（と型式）は、人が最後に打った方を使う。窓で 261699 に変えたのに 261398 へ戻った不具合（2026-12-24 RBS-250）。"""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PySide6 import QtWidgets

from nd287_app import carto_app
from tests.test_carto_offline import OfflineCarto
from tests.test_carto_whole import Clock, patch_time


class TestMachineNoSync(unittest.TestCase):
    def make_main(self, t):
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"),
                  carto_offline=True)
        win = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.addCleanup(win.close)
        win.e_model.setText("RBS-250")
        win.e_machine.setText("261398")
        return win

    def test_window_typed_last_wins_on_start_and_main_follows(self):
        with tempfile.TemporaryDirectory() as d:
            win = self.make_main(Path(d))
            win.show_carto_run()
            dlg = win._carto_run
            self.assertEqual(dlg.e_machine.text(), "261398")
            dlg.e_machine.setText("261699")                       # 窓で変えた
            win._carto_pull_main()                                # 始める時に呼ばれる
            self.assertEqual(dlg.e_machine.text(), "261699")
            self.assertEqual(win.e_machine.text(), "261699")      # 主画面（保存・取り込み）も同じ
            win.show_carto_run()                                  # 窓を開き直しても戻らない
            self.assertEqual((dlg.e_machine.text(), win.e_machine.text()), ("261699", "261699"))

    def test_main_typed_last_wins(self):
        with tempfile.TemporaryDirectory() as d:
            win = self.make_main(Path(d))
            win.show_carto_run()
            dlg = win._carto_run
            dlg.e_machine.setText("261699")
            win.e_machine.setText("261700")                       # そのあと主画面で変えた
            win._carto_pull_main()
            self.assertEqual((dlg.e_machine.text(), win.e_machine.text()), ("261700", "261700"))

    def test_tail_in_window_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            win = self.make_main(Path(d))
            win.show_carto_run()
            win.e_machine.setText("266493")
            win._carto_run.e_machine.setText("266493CRY")
            win._carto_pull_main()
            self.assertEqual((win._carto_run.e_machine.text(), win.e_machine.text()), ("266493CRY", "266493"))

    def test_start_twice_with_only_the_machine_changed(self):
        """1台目を測り終え、窓の機番だけ変えて2台目を始める（段ごとの起動でも）。窓・主画面・始めたあとの値が2台目のもの。"""
        for each in (False, True):
            with self.subTest(each=each), tempfile.TemporaryDirectory() as d:
                win = self.make_main(Path(d))
                win.show_carto_run()
                dlg = win._carto_run
                dlg.c_kind.setCurrentText("回転")
                dlg.c_loop.setCurrentText("セミクロ")
                dlg.e_axis.setText("A")
                dlg.x_no_repeat.setChecked(True)
                dlg.x_offline.setChecked(True)
                dlg.x_each.setChecked(each)
                dlg.settings["carto_wait"] = "dwell"
                dlg._run = lambda work, hands_off=False: work()
                dlg._confirm = lambda text: True
                dlg._offline_failed = lambda *a: None
                dlg._connect = mock.Mock(side_effect=AssertionError("つながった"))
                dlg._export_work = lambda: None
                dlg._send_data = mock.Mock(side_effect=AssertionError("送った"))
                seen = []
                for serial in ("261398", "261699", "261700"):
                    clk = Clock()
                    cap = OfflineCarto(clk)
                    dlg._capture = lambda settle, cap=cap: cap
                    if serial != "261398":
                        dlg.e_machine.setText(serial)             # 機番だけ変える
                    restore = patch_time(clk)
                    cwd, tmp = os.getcwd(), tempfile.mkdtemp()
                    os.chdir(tmp)
                    try:
                        with mock.patch.object(carto_app, "open_explore", lambda **k: None), \
                                mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                                mock.patch.object(carto_app, "close_all", lambda **k: None):
                            dlg.start()
                    finally:
                        restore()
                        os.chdir(cwd)
                    seen.append((serial, dlg.e_machine.text(), win.e_machine.text()))
                self.assertEqual(seen, [(s, s, s) for s in ("261398", "261699", "261700")])

    def test_easy_mode_entry_keeps_window_value(self):
        with tempfile.TemporaryDirectory() as d:
            win = self.make_main(Path(d))
            dlg = win._carto_run_dialog()
            dlg.e_machine.setText("261699")
            win.easy_carto_subs("A", False)
            self.assertEqual((dlg.e_machine.text(), win.e_machine.text()), ("261699", "261699"))


if __name__ == "__main__":
    unittest.main()
