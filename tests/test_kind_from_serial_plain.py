"""機番が数字だけ（末尾なし）なら、登録のある種類の「セミ・モーター」を先に選ぶ。人が選んだ種類は上書きしない（2026-12-24 RBS-250 261700）。"""
import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from nd287_app import kind_runtime as KR

XLSX = Path("/mnt/project-files/マスタ直し_RBS再現_20261223/元_PCの測定条件_種類別.xlsx")


class TestKindFromPlainSerial(unittest.TestCase):
    def test_rule(self):
        both = ["セミ・駆動装置", "セミ・モーター"]
        f = KR.kind_from_serial_registered
        self.assertEqual(f("261700", both), "セミ・モーター")
        self.assertEqual(f("261700K", both), "セミ・駆動装置")
        self.assertEqual(f("261700CRY", both + ["フル・スケール付き"]), "フル・スケール付き")
        self.assertEqual(f("261700", ["セミ・駆動装置"]), "")                 # 登録に無い種類は選ばない
        self.assertEqual(f("261700", both, "フル"), "")                      # 機械がフルクロと読めている時は選ばない
        self.assertEqual(f("", both), "")

    @unittest.skipUnless(XLSX.exists(), "会社PCのマスタの写しが無い")
    def test_main_screen_picks_motor_but_keeps_human_choice(self):
        from PySide6 import QtWidgets
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        shutil.copy(XLSX, t / "k.xlsx")
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  **{KR.SETTING_KEY: str(t / "k.xlsx")})
        w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.addCleanup(w.close)
        w.flow_timer.stop()
        w.e_machine.setText("261700")
        w.e_model.setText("RBS-250")
        w.on_model_entered()
        self.assertEqual(w.chosen_kind(), "セミ・モーター")
        w2 = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, copy.deepcopy(st))
        self.addCleanup(w2.close)
        w2.flow_timer.stop()
        w2.e_machine.setText("261700")
        w2.e_model.setText("RBS-250")
        w2.on_model_entered()
        self.assertEqual(w2.chosen_kind(), "セミ・モーター")
        w2._on_kind_button("セミ・駆動装置")                                     # 人がボタンで選んだ
        w2.e_machine.setText("261701")
        w2._kind_from_serial_text("261701")
        w2.on_model_entered()
        self.assertEqual(w2.chosen_kind(), "セミ・駆動装置")


if __name__ == "__main__":
    unittest.main()
